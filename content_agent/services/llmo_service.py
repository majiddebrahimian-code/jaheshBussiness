"""Optimize SEO-approved Persian articles for AI answer engines."""

import json
from copy import deepcopy
from pathlib import Path

from django.db import transaction

from content_agent.models import ContentJob, ContentJobRevision
from content_agent.services.citation_service import CitationService
from content_agent.services.gapgpt_client import GapGPTClient


class LLMOService:
    MAX_TOKENS = 8500

    def __init__(self, client=None):
        self.client = client if client is not None else GapGPTClient()

    @staticmethod
    def load_prompt():
        path = Path(__file__).resolve().parent.parent / "prompts" / "llmo.txt"
        return path.read_text(encoding="utf-8").strip()

    @staticmethod
    def _revision(job, stage, iteration=None):
        revisions = ContentJobRevision.objects.filter(job=job, stage=stage)
        if iteration is not None:
            return revisions.filter(iteration=iteration).first()
        return revisions.order_by("-iteration").first()

    @staticmethod
    def _nonempty_string(value, field, max_length=None):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Invalid or empty {field}.")
        value = value.strip()
        if max_length is not None and len(value) > max_length:
            raise ValueError(f"{field} exceeds {max_length} characters.")
        return value

    def build_input(self, job):
        seo = self._revision(job, ContentJob.Stage.SEO, 1)
        if seo is None:
            raise ValueError("SEO revision is missing for LLMO.")

        output = seo.output_data
        if not isinstance(output, dict):
            raise ValueError("Invalid SEO revision output.")

        article = output.get("optimized_article")
        citations = output.get("citations")
        further_reading = output.get("further_reading")
        verified_claim_ids = output.get("verified_claim_ids")
        seo_report = output.get("seo_report")

        if not isinstance(article, dict) or not isinstance(article.get("blocks"), list):
            raise ValueError("Invalid SEO article for LLMO.")
        if not isinstance(citations, list) or not isinstance(further_reading, list):
            raise ValueError("SEO references are invalid.")
        if (
            not isinstance(verified_claim_ids, list)
            or any(not isinstance(item, str) or not item.strip() for item in verified_claim_ids)
            or len(verified_claim_ids) != len(set(verified_claim_ids))
        ):
            raise ValueError("SEO verified claim IDs are invalid.")
        if not isinstance(seo_report, dict):
            raise ValueError("SEO report is invalid.")

        # Validate source provenance before exposing the article to the model.
        for block in article["blocks"]:
            if not isinstance(block, dict) or not isinstance(block.get("paragraphs"), list):
                raise ValueError("SEO article contains an invalid block.")
            for paragraph in block["paragraphs"]:
                if not isinstance(paragraph, dict):
                    raise ValueError("SEO article contains an invalid paragraph.")
                if not isinstance(paragraph.get("kind"), str):
                    raise ValueError("SEO paragraph kind is missing.")
                claim_ids = paragraph.get("claim_ids")
                citation_numbers = paragraph.get("citation_numbers")
                if (
                    not isinstance(claim_ids, list)
                    or any(not isinstance(item, str) or not item for item in claim_ids)
                    or len(claim_ids) != len(set(claim_ids))
                ):
                    raise ValueError("SEO paragraph claim IDs are invalid.")
                if (
                    not isinstance(citation_numbers, list)
                    or any(type(number) is not int or number < 1 for number in citation_numbers)
                    or len(citation_numbers) != len(set(citation_numbers))
                ):
                    raise ValueError("SEO paragraph citation numbers are invalid.")
                if not isinstance(paragraph.get("text"), str) or not paragraph["text"].strip():
                    raise ValueError("SEO paragraph text is empty.")

        return {
            "article": deepcopy(article),
            "seo_report": deepcopy(seo_report),
            "citations": deepcopy(citations),
            "further_reading": deepcopy(further_reading),
            "verified_claim_ids": list(verified_claim_ids),
        }, seo

    @classmethod
    def validate_article(cls, article, original):
        if not isinstance(article, dict) or not isinstance(original, dict):
            raise ValueError("LLMO article must be an object.")

        title = cls._nonempty_string(article.get("title"), "article title", 250)
        original_title = cls._nonempty_string(original.get("title"), "original article title", 250)
        if title != original_title:
            raise ValueError("LLMO must preserve the SEO-approved article title.")

        blocks = article.get("blocks")
        original_blocks = original.get("blocks")
        if (
            not isinstance(blocks, list)
            or not isinstance(original_blocks, list)
            or not blocks
            or len(blocks) != len(original_blocks)
        ):
            raise ValueError("LLMO must preserve the number and order of article blocks.")

        for block_index, (block, source_block) in enumerate(zip(blocks, original_blocks)):
            if not isinstance(block, dict) or not isinstance(source_block, dict):
                raise ValueError("Invalid LLMO article block.")
            if block.get("section") != source_block.get("section"):
                raise ValueError(f"LLMO changed section at block {block_index}.")
            section = source_block.get("section")
            heading = block.get("heading")
            if section == "body":
                cls._nonempty_string(heading, "body heading", 300)
            elif section in ("introduction", "conclusion"):
                if heading != "" or source_block.get("heading") != "":
                    raise ValueError(
                        f"LLMO must keep {section} unheaded at block {block_index}."
                    )
            else:
                raise ValueError(f"Invalid article section at block {block_index}.")
            if "heading_level" in source_block:
                if block.get("heading_level") != source_block["heading_level"]:
                    raise ValueError(f"LLMO changed heading_level at block {block_index}.")
            elif "heading_level" in block:
                raise ValueError(f"LLMO added heading_level at block {block_index}.")

            paragraphs = block.get("paragraphs")
            original_paragraphs = source_block.get("paragraphs")
            if (
                not isinstance(paragraphs, list)
                or not isinstance(original_paragraphs, list)
                or len(paragraphs) != len(original_paragraphs)
            ):
                raise ValueError(
                    f"LLMO must preserve paragraph count at block {block_index}."
                )

            for paragraph_index, (paragraph, source) in enumerate(
                zip(paragraphs, original_paragraphs)
            ):
                if not isinstance(paragraph, dict) or not isinstance(source, dict):
                    raise ValueError("Invalid LLMO paragraph.")
                cls._nonempty_string(paragraph.get("text"), "paragraph text")
                for field in ("kind", "claim_ids", "citation_numbers"):
                    if field not in paragraph or field not in source:
                        raise ValueError(f"LLMO omitted {field}.")
                    if paragraph[field] != source[field]:
                        raise ValueError(
                            f"LLMO changed {field} at block {block_index}, "
                            f"paragraph {paragraph_index}."
                        )
        return article

    @classmethod
    def validate_report(cls, report, article):
        if not isinstance(report, dict):
            raise ValueError("LLMO report must be an object.")

        score = report.get("llmo_score")
        if type(score) is not int or not 0 <= score <= 100:
            raise ValueError("LLMO score must be an integer from 0 to 100.")

        direct_answer = cls._nonempty_string(
            report.get("direct_answer"), "direct_answer", 1200
        )

        entities = report.get("key_entities")
        if not isinstance(entities, list):
            raise ValueError("key_entities must be a list.")
        clean_entities = [
            cls._nonempty_string(item, "key entity", 200) for item in entities
        ]

        definitions = report.get("key_definitions")
        if not isinstance(definitions, list):
            raise ValueError("key_definitions must be a list.")
        clean_definitions = []
        for item in definitions:
            if not isinstance(item, dict):
                raise ValueError("Each key definition must be an object.")
            clean_definitions.append({
                "term": cls._nonempty_string(item.get("term"), "definition term", 200),
                "definition": cls._nonempty_string(
                    item.get("definition"), "definition", 800
                ),
            })

        extractable = report.get("extractable_sections")
        if not isinstance(extractable, list):
            raise ValueError("extractable_sections must be a list.")
        actual_headings = {
            block.get("heading")
            for block in article["blocks"]
            if block.get("section") == "body"
        }
        clean_extractable = []
        for item in extractable:
            if not isinstance(item, dict):
                raise ValueError("Each extractable section must be an object.")
            heading = cls._nonempty_string(
                item.get("heading"), "extractable section heading", 300
            )
            if heading not in actual_headings:
                raise ValueError("LLMO report references a heading not in the article.")
            clean_extractable.append({
                "heading": heading,
                "reason": cls._nonempty_string(
                    item.get("reason"), "extractable section reason", 600
                ),
            })

        suggestions = report.get("optimization_suggestions")
        warnings = report.get("warnings")
        if not isinstance(suggestions, list) or not isinstance(warnings, list):
            raise ValueError("LLMO suggestions and warnings must be lists.")

        return {
            "llmo_score": score,
            "direct_answer": direct_answer,
            "key_entities": clean_entities,
            "key_definitions": clean_definitions,
            "extractable_sections": clean_extractable,
            "optimization_suggestions": [
                cls._nonempty_string(item, "optimization suggestion", 600)
                for item in suggestions
            ],
            "warnings": [
                cls._nonempty_string(item, "LLMO warning", 600)
                for item in warnings
            ],
        }

    def generate(self, payload, model=None):
        response = self.client.chat(
            agent_type="llmo",
            model=model,
            messages=[
                {"role": "system", "content": self.load_prompt()},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            response_format={"type": "json_object"},
            max_tokens=self.MAX_TOKENS,
        )
        try:
            result = json.loads(response.choices[0].message.content)
        except (AttributeError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("Malformed LLMO response.") from exc
        if not isinstance(result, dict):
            raise ValueError("LLMO response must be an object.")
        return result

    @staticmethod
    def _fallback_report():
        return {
            "llmo_score": None,
            "direct_answer": None,
            "key_entities": [],
            "key_definitions": [],
            "extractable_sections": [],
            "optimization_suggestions": [],
            "warnings": [],
        }

    def optimize_job(self, job, model=None):
        existing = self._revision(job, ContentJob.Stage.LLMO, 1)
        if existing:
            return existing
        if job.current_stage != ContentJob.Stage.LLMO:
            raise ValueError("Job is not waiting for LLMO.")

        payload, seo_revision = self.build_input(job)
        original_article = payload["article"]

        try:
            result = self.generate(payload, model=model)
            optimized = self.validate_article(
                result.get("optimized_article"), original_article
            )
            report = self.validate_report(result.get("llmo_report"), optimized)
            llmo_status = "optimized"
            validation = {"passed": True, "warnings": []}
        except Exception as exc:
            # LLMO is advisory: preserve the SEO article and continue the pipeline.
            optimized = deepcopy(original_article)
            report = self._fallback_report()
            llmo_status = "fallback"
            validation = {
                "passed": False,
                "warnings": [f"LLMO output rejected: {type(exc).__name__}: {exc}"],
            }

        source = seo_revision.output_data
        output = {
            "source_seo_iteration": seo_revision.iteration,
            "optimized_article": optimized,
            "article_text": CitationService.build_article_text(
                optimized, source["citations"], source["further_reading"]
            ),
            "llmo_report": report,
            "llmo_status": llmo_status,
            "validation": validation,
            "seo_report": source["seo_report"],
            "verified_claim_ids": source["verified_claim_ids"],
            "citations": source["citations"],
            "further_reading": source["further_reading"],
        }

        with transaction.atomic():
            locked_job = ContentJob.objects.select_for_update().get(pk=job.pk)
            existing = self._revision(locked_job, ContentJob.Stage.LLMO, 1)
            if existing:
                return existing
            if locked_job.current_stage != ContentJob.Stage.LLMO:
                raise ValueError("Job stage changed during LLMO.")

            latest_seo = self._revision(locked_job, ContentJob.Stage.SEO, 1)
            if latest_seo is None or latest_seo.pk != seo_revision.pk:
                raise ValueError("SEO revision changed during LLMO.")

            revision = ContentJobRevision.objects.create(
                job=locked_job,
                stage=ContentJob.Stage.LLMO,
                iteration=1,
                output_data=output,
            )
            locked_job.current_stage = ContentJob.Stage.BANNER
            locked_job.error_message = ""
            locked_job.save(
                update_fields=["current_stage", "error_message", "updated_at"]
            )

        job.current_stage = ContentJob.Stage.BANNER
        return revision
