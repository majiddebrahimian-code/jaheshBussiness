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
    MAX_ATTEMPTS = 2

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
    def validate_report(cls, report, article, original_article=None):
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

        identified_gaps = report.get("identified_gaps")
        applied_changes = report.get("applied_changes")
        no_change_reason = report.get("no_change_reason")
        suggestions = report.get("optimization_suggestions")
        warnings = report.get("warnings")

        for field_name, value in (
            ("identified_gaps", identified_gaps),
            ("applied_changes", applied_changes),
            ("optimization_suggestions", suggestions),
            ("warnings", warnings),
        ):
            if not isinstance(value, list):
                raise ValueError(f"{field_name} must be a list.")

        clean_changes = []
        for item in applied_changes:
            if not isinstance(item, dict):
                raise ValueError("Each applied change must be an object.")
            clean_changes.append({
                "location": cls._nonempty_string(
                    item.get("location"), "applied change location", 300
                ),
                "change": cls._nonempty_string(
                    item.get("change"), "applied change description", 600
                ),
            })

        clean_gaps = [
            cls._nonempty_string(item, "identified gap", 600)
            for item in identified_gaps
        ]

        if original_article is not None:
            article_changed = article != original_article
            if article_changed:
                if not clean_changes:
                    raise ValueError(
                        "applied_changes must describe every non-empty optimization result."
                    )
                if no_change_reason is not None:
                    raise ValueError(
                        "no_change_reason must be null when article changes were applied."
                    )
                clean_no_change_reason = None
            else:
                if clean_changes:
                    raise ValueError(
                        "applied_changes must be empty when the article is unchanged."
                    )
                clean_no_change_reason = cls._nonempty_string(
                    no_change_reason, "no_change_reason", 800
                )
        else:
            if no_change_reason is not None:
                clean_no_change_reason = cls._nonempty_string(
                    no_change_reason, "no_change_reason", 800
                )
            else:
                clean_no_change_reason = None

        return {
            "llmo_score": score,
            "direct_answer": direct_answer,
            "key_entities": clean_entities,
            "key_definitions": clean_definitions,
            "extractable_sections": clean_extractable,
            "identified_gaps": clean_gaps,
            "applied_changes": clean_changes,
            "no_change_reason": clean_no_change_reason,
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
            "identified_gaps": [],
            "applied_changes": [],
            "no_change_reason": None,
            "optimization_suggestions": [],
            "warnings": [],
        }

    def optimize_job(self, job, model=None):
        # A completed optimization is idempotent. A fallback can be retried only
        # after an operator explicitly moves the job back to the LLMO stage.
        latest_llmo = self._revision(job, ContentJob.Stage.LLMO)
        if latest_llmo and (
            latest_llmo.output_data.get("llmo_status") == "optimized"
            or job.current_stage != ContentJob.Stage.LLMO
        ):
            return latest_llmo

        if job.current_stage != ContentJob.Stage.LLMO:
            raise ValueError("Job is not waiting for LLMO.")

        expected_previous_id = latest_llmo.pk if latest_llmo else None
        next_iteration = (latest_llmo.iteration + 1) if latest_llmo else 1

        payload, seo_revision = self.build_input(job)
        original_article = payload["article"]

        last_error = None

        for attempt in range(self.MAX_ATTEMPTS):
            try:
                result = self.generate(payload, model=model)
                optimized = self.validate_article(
                    result.get("optimized_article"), original_article
                )
                report = self.validate_report(
                    result.get("llmo_report"),
                    optimized,
                    original_article=original_article,
                )
                article_changed = optimized != original_article
                llmo_status = "optimized"
                validation = {
                    "passed": True,
                    "warnings": [],
                    "article_changed": article_changed,
                    "attempts": attempt + 1,
                }
                break
            except Exception as exc:
                last_error = exc
        else:
            # LLMO is advisory: preserve the SEO article and continue the pipeline.
            optimized = deepcopy(original_article)
            report = self._fallback_report()
            llmo_status = "fallback"
            article_changed = False
            validation = {
                "passed": False,
                "warnings": [
                    f"LLMO output rejected: {type(last_error).__name__}: {last_error}"
                ],
                "article_changed": False,
                "attempts": self.MAX_ATTEMPTS,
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
            "article_changed": article_changed,
            "validation": validation,
            "seo_report": source["seo_report"],
            "verified_claim_ids": source["verified_claim_ids"],
            "citations": source["citations"],
            "further_reading": source["further_reading"],
        }

        with transaction.atomic():
            locked_job = ContentJob.objects.select_for_update().get(pk=job.pk)
            latest_locked_llmo = self._revision(locked_job, ContentJob.Stage.LLMO)

            # Do not overwrite or race with another LLMO execution.
            latest_locked_id = latest_locked_llmo.pk if latest_locked_llmo else None
            if latest_locked_id != expected_previous_id:
                if (
                    latest_locked_llmo
                    and latest_locked_llmo.output_data.get("llmo_status") == "optimized"
                ):
                    return latest_locked_llmo
                raise ValueError("LLMO revision changed during optimization.")

            if locked_job.current_stage != ContentJob.Stage.LLMO:
                raise ValueError("Job stage changed during LLMO.")

            latest_seo = self._revision(locked_job, ContentJob.Stage.SEO, 1)
            if latest_seo is None or latest_seo.pk != seo_revision.pk:
                raise ValueError("SEO revision changed during LLMO.")

            revision = ContentJobRevision.objects.create(
                job=locked_job,
                stage=ContentJob.Stage.LLMO,
                iteration=next_iteration,
                output_data=output,
            )
            locked_job.current_stage = ContentJob.Stage.BANNER
            locked_job.error_message = ""
            locked_job.save(
                update_fields=["current_stage", "error_message", "updated_at"]
            )

        job.current_stage = ContentJob.Stage.BANNER
        return revision
