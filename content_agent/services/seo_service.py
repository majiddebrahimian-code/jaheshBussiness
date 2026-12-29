"""Optimize reviewed Persian articles while preserving evidence provenance."""

import json
import re
from copy import deepcopy
import unicodedata
from pathlib import Path

from django.db import transaction

from content_agent.models import ContentJob, ContentJobRevision
from content_agent.services.citation_service import CitationService
from content_agent.services.gapgpt_client import GapGPTClient


class SEOService:
    MAX_TOKENS = 8500
    SEARCH_INTENTS = {
        "informational", "commercial", "transactional", "navigational",
    }
    META_LIMITS = {
        "seo_title": 60,
        "seo_description": 160,
        "focus_keyword": 120,
        "slug": 250,
    }

    def __init__(self, client=None):
        self.client = client if client is not None else GapGPTClient()

    @staticmethod
    def load_prompt():
        path = Path(__file__).resolve().parent.parent / "prompts" / "seo.txt"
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

    @classmethod
    def _validate_slug(cls, value):
        value = cls._nonempty_string(value, "slug", cls.META_LIMITS["slug"])
        if value != unicodedata.normalize("NFC", value):
            raise ValueError("Slug must use normalized Unicode.")
        if any(not part for part in value.split("-")):
            raise ValueError("Slug must not start or end with a hyphen or contain consecutive hyphens.")
        for part in value.split("-"):
            if not any(unicodedata.category(char).startswith(("L", "N")) for char in part):
                raise ValueError("Each slug segment must contain a letter or digit.")
            for char in part:
                code = ord(char)
                if char == "\u200c":
                    continue
                if char.isascii() and char.isdigit():
                    continue
                if not (
                    0x0600 <= code <= 0x06FF
                    and unicodedata.category(char).startswith(("L", "N"))
                ):
                    raise ValueError("Slug must contain Persian letters, digits and hyphens only.")
        return value

    @classmethod
    def _normalize_slug(cls, value):
        """Return a canonical Persian slug, or None when unusable."""
        if not isinstance(value, str) or not value.strip():
            return None
        value = unicodedata.normalize("NFC", value).translate(str.maketrans({
            "ي": "ی", "ى": "ی", "ك": "ک",
            **dict(zip("۰۱۲۳۴۵۶۷۸۹", "0123456789")),
            **dict(zip("٠١٢٣٤٥٦٧٨٩", "0123456789")),
        }))
        # Reject foreign letters instead of silently transliterating them.
        if any(unicodedata.category(c).startswith("L") and not 0x0600 <= ord(c) <= 0x06FF for c in value):
            return None
        value = "".join(
            c if (0x0600 <= ord(c) <= 0x06FF and unicodedata.category(c).startswith("L"))
            or (c.isascii() and c.isdigit()) else " " for c in value
        )
        value = re.sub(r"\s+", "-", value.strip()).strip("-")
        if not value:
            return None
        limit = cls.META_LIMITS["slug"]
        if len(value) > limit:
            shortened = value[:limit]
            if value[limit] != "-":
                if "-" not in shortened:
                    return None
                shortened = shortened.rsplit("-", 1)[0]
            value = shortened.rstrip("-")
        try:
            return cls._validate_slug(value)
        except ValueError:
            return None

    @classmethod
    def _resolve_slug(cls, proposed, article_title):
        slug = cls._normalize_slug(proposed)
        if slug is not None:
            return slug, slug != proposed
        slug = cls._normalize_slug(article_title)
        if slug is None:
            raise ValueError("Cannot derive a valid Persian slug from the SEO slug or article title.")
        return slug, True

    def build_input(self, job):
        writing = self._revision(job, ContentJob.Stage.WRITING)
        if writing is None:
            raise ValueError("Writing revision is missing for SEO.")
        review = self._revision(job, ContentJob.Stage.REVIEWING, writing.iteration)
        if review is None:
            raise ValueError("Matching article review is missing for SEO.")
        if self._revision(job, ContentJob.Stage.REVIEWING).iteration != writing.iteration:
            raise ValueError("Latest writing and article review iterations do not match.")

        writing_output = writing.output_data
        review_output = review.output_data
        if not isinstance(writing_output, dict):
            raise ValueError("Invalid writing revision output.")
        if not isinstance(review_output, dict) or type(review_output.get("approved")) is not bool:
            raise ValueError("Invalid article review decision.")
        draft = writing_output.get("draft")
        citations = writing_output.get("citations")
        reading = writing_output.get("further_reading")
        claim_ids = writing_output.get("verified_claim_ids")
        if not isinstance(draft, dict) or not isinstance(draft.get("blocks"), list):
            raise ValueError("Invalid writing draft for SEO.")
        if not isinstance(citations, list) or not isinstance(reading, list):
            raise ValueError("Invalid writing references for SEO.")
        if (
            not isinstance(claim_ids, list)
            or not claim_ids
            or any(not isinstance(item, str) or not item.strip() for item in claim_ids)
            or len(claim_ids) != len(set(claim_ids))
        ):
            raise ValueError("Invalid writing claim IDs for SEO.")

        # Validate the original citation/provenance structure before sending it.
        for block in draft["blocks"]:
            if not isinstance(block, dict) or not isinstance(block.get("paragraphs"), list):
                raise ValueError("Invalid writing block for SEO.")
            for paragraph in block["paragraphs"]:
                if not isinstance(paragraph, dict):
                    raise ValueError("Invalid writing paragraph for SEO.")
                if not isinstance(paragraph.get("kind"), str) or not isinstance(paragraph.get("claim_ids"), list):
                    raise ValueError("Writing paragraph is missing provenance.")
                numbers = paragraph.get("citation_numbers")
                if not isinstance(numbers, list) or any(
                    type(number) is not int or number < 1 for number in numbers
                ):
                    raise ValueError("Writing paragraph has invalid citation numbers.")
                if len(numbers) != len(set(numbers)):
                    raise ValueError("Writing paragraph has duplicate citation numbers.")
        return {"article": draft}, writing, review

    @classmethod
    def validate_article(cls, article, original):
        if not isinstance(article, dict) or not isinstance(original, dict):
            raise ValueError("SEO article must be an object.")
        title = cls._nonempty_string(article.get("title"), "article title", 250)
        blocks = article.get("blocks")
        original_blocks = original.get("blocks")
        if not isinstance(blocks, list) or not isinstance(original_blocks, list):
            raise ValueError("SEO article blocks are invalid.")
        if not blocks or len(blocks) != len(original_blocks):
            raise ValueError("SEO must preserve the number and order of article blocks.")

        headings = set()
        seen_h2 = False
        for index, (block, source_block) in enumerate(zip(blocks, original_blocks)):
            if not isinstance(block, dict) or not isinstance(source_block, dict):
                raise ValueError("Invalid SEO article block.")
            section = block.get("section")
            if section != source_block.get("section"):
                raise ValueError(f"SEO changed the section order at block {index}.")
            heading = block.get("heading")
            if not isinstance(heading, str):
                raise ValueError(f"Invalid heading at block {index}.")
            if section == "body":
                heading = cls._nonempty_string(heading, "body heading")
                level = block.get("heading_level")
                if type(level) is not int or level not in (2, 3):
                    raise ValueError("Body headings must be H2 or H3.")
                if level == 3 and not seen_h2:
                    raise ValueError("An H3 cannot appear before an H2.")
                if level == 2:
                    seen_h2 = True
                normalized_heading = " ".join(heading.split()).casefold()
                if normalized_heading == " ".join(title.split()).casefold():
                    raise ValueError("The article title must not be repeated as a body heading.")
                if normalized_heading in headings:
                    raise ValueError("Duplicate body heading.")
                headings.add(normalized_heading)
            elif section in ("introduction", "conclusion"):
                if heading.strip() or "heading_level" in block:
                    raise ValueError("Introduction and conclusion must remain unheaded.")
            else:
                raise ValueError("Invalid SEO article section.")

            paragraphs = block.get("paragraphs")
            original_paragraphs = source_block.get("paragraphs")
            if not isinstance(paragraphs, list) or not isinstance(original_paragraphs, list):
                raise ValueError("Invalid SEO article paragraphs.")
            if not paragraphs or len(paragraphs) != len(original_paragraphs):
                raise ValueError("SEO must preserve paragraph count and provenance.")
            for paragraph_index, (paragraph, source) in enumerate(zip(paragraphs, original_paragraphs)):
                if not isinstance(paragraph, dict) or not isinstance(source, dict):
                    raise ValueError("Invalid SEO article paragraph.")
                cls._nonempty_string(paragraph.get("text"), "paragraph text")
                for field in ("kind", "claim_ids", "citation_numbers"):
                    if field not in source or field not in paragraph or paragraph[field] != source[field]:
                        raise ValueError(
                            f"SEO changed {field} at block {index}, paragraph {paragraph_index}."
                        )
                    if field != "kind" and type(paragraph[field]) is not list:
                        raise ValueError(f"Invalid {field} in SEO paragraph.")
                    if field == "citation_numbers" and any(
                        type(number) is not int or number < 1 for number in paragraph[field]
                    ):
                        raise ValueError("Invalid citation numbers in SEO paragraph.")
                    if field == "claim_ids" and any(
                        not isinstance(item, str) or not item for item in paragraph[field]
                    ):
                        raise ValueError("Invalid claim IDs in SEO paragraph.")
        if not seen_h2:
            raise ValueError("SEO article must contain at least one H2.")
        return article

    @classmethod
    def validate_report(cls, report, article_title=None):
        if not isinstance(report, dict):
            raise ValueError("SEO report must be an object.")
        clean = {}
        for field in ("seo_title", "seo_description", "focus_keyword"):
            clean[field] = cls._nonempty_string(
                report.get(field), field, cls.META_LIMITS[field]
            )
        if article_title is None:
            clean["slug"] = cls._validate_slug(report.get("slug"))
        else:
            clean["slug"], slug_repaired = cls._resolve_slug(report.get("slug"), article_title)
        intent = report.get("search_intent")
        if not isinstance(intent, str) or intent not in cls.SEARCH_INTENTS:
            raise ValueError("Invalid SEO search intent.")
        clean["search_intent"] = intent
        score = report.get("seo_score")
        if type(score) is not int or not 0 <= score <= 100:
            raise ValueError("SEO score must be an integer from 0 to 100.")
        clean["seo_score"] = score
        for field in ("secondary_keywords", "long_tail_keywords", "changes_made", "warnings"):
            values = report.get(field)
            if not isinstance(values, list):
                raise ValueError(f"SEO report {field} must be a list.")
            clean[field] = [
                cls._nonempty_string(value, field) for value in values
            ]
        if article_title is not None and slug_repaired:
            clean["warnings"].append("Slug was normalized or derived from the article title.")
        return clean

    def generate(self, payload, model=None):
        response = self.client.chat(
            agent_type="seo",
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
            raise ValueError("Malformed SEO response.") from exc
        if not isinstance(result, dict):
            raise ValueError("SEO response must be an object.")
        return result

    @staticmethod
    def _normalize_keyword_text(value):
        """Normalize common Persian/Arabic variants for deterministic checks."""
        value = unicodedata.normalize("NFKC", value).translate(
            str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه", "\u200c": " "})
        )
        value = "".join(
            char for char in value
            if not unicodedata.combining(char)
        )
        return " ".join(value.casefold().split())

    @classmethod
    def validate_quality(cls, article, report):
        """Return advisory checks; these never block a structurally valid article."""
        blocks = article["blocks"]
        title = cls._normalize_keyword_text(article["title"])
        headings = [
            cls._normalize_keyword_text(block["heading"])
            for block in blocks if block["section"] == "body"
        ]
        body = " ".join(
            cls._normalize_keyword_text(paragraph["text"])
            for block in blocks for paragraph in block["paragraphs"]
        )
        focus = cls._normalize_keyword_text(report["focus_keyword"])
        secondary = [
            keyword for keyword in report["secondary_keywords"]
            if cls._normalize_keyword_text(keyword) in body
        ]
        long_tail = [
            keyword for keyword in report["long_tail_keywords"]
            if cls._normalize_keyword_text(keyword) in body
        ]
        checks = {
            "focus_in_title_or_heading": focus in title or any(focus in h for h in headings),
            "focus_in_body": focus in body,
            "secondary_keywords_used": secondary,
            "long_tail_keywords_used": long_tail,
            "heading_structure_valid": True,
            "provenance_preserved": True,
        }
        warnings = []
        if not checks["focus_in_title_or_heading"]:
            warnings.append("Focus keyword is missing from the title and headings.")
        if not checks["focus_in_body"]:
            warnings.append("Focus keyword is missing from the article body.")
        if report["secondary_keywords"] and not secondary:
            warnings.append("None of the suggested secondary keywords appear in the article.")
        if report["long_tail_keywords"] and not long_tail:
            warnings.append("None of the suggested long-tail keywords appear in the article.")
        return {"passed": not warnings, "checks": checks, "warnings": warnings}

    @staticmethod
    def _fallback_report():
        # No metadata was produced: downstream code must not treat it as SEO-approved.
        return {
            "seo_title": None,
            "seo_description": None,
            "focus_keyword": None,
            "slug": None,
            "search_intent": None,
            "seo_score": None,
            "secondary_keywords": [],
            "long_tail_keywords": [],
            "changes_made": [],
            "warnings": [],
        }

    def optimize_job(self, job, model=None):
        existing = self._revision(job, ContentJob.Stage.SEO, 1)
        if existing:
            return existing
        if job.current_stage != ContentJob.Stage.SEO:
            raise ValueError("Job is not waiting for SEO.")

        payload, writing, review = self.build_input(job)
        # Only the optional SEO work is recoverable. Invalid upstream data,
        # database errors and stale revisions must still fail rather than advance.
        try:
            result = self.generate(payload, model=model)
        except Exception as exc:
            optimized = deepcopy(payload["article"])
            report = self._fallback_report()
            validation = {
                "passed": False,
                "checks": None,
                "warnings": [f"SEO generation failed: {type(exc).__name__}: {exc}"],
            }
            seo_status = "fallback"
        else:
            try:
                optimized = self.validate_article(
                    result.get("optimized_article"), payload["article"]
                )
                report = self.validate_report(result.get("seo_report"), article_title=optimized["title"])
            except ValueError as exc:
                optimized = deepcopy(payload["article"])
                report = self._fallback_report()
                validation = {
                    "passed": False,
                    "checks": None,
                    "warnings": [f"SEO output rejected: {exc}"],
                }
                seo_status = "fallback"
            else:
                validation = self.validate_quality(optimized, report)
                seo_status = "optimized"

        source = writing.output_data
        citations = source["citations"]
        reading = source["further_reading"]
        output = {
            "source_writing_iteration": writing.iteration,
            "source_review_iteration": review.iteration,
            "optimized_article": optimized,
            "article_text": CitationService.build_article_text(
                optimized, citations, reading
            ),
            "seo_report": report,
            "seo_status": seo_status,
            "validation": validation,
            "verified_claim_ids": source["verified_claim_ids"],
            "citations": citations,
            "further_reading": reading,
        }

        with transaction.atomic():
            locked_job = ContentJob.objects.select_for_update().get(pk=job.pk)
            existing = self._revision(locked_job, ContentJob.Stage.SEO, 1)
            if existing:
                return existing
            if locked_job.current_stage != ContentJob.Stage.SEO:
                raise ValueError("Job stage changed during SEO.")
            latest_writing = self._revision(locked_job, ContentJob.Stage.WRITING)
            latest_review = self._revision(locked_job, ContentJob.Stage.REVIEWING)
            if (
                latest_writing is None
                or latest_review is None
                or latest_writing.pk != writing.pk
                or latest_review.pk != review.pk
            ):
                raise ValueError("Article revisions changed during SEO.")
            revision = ContentJobRevision.objects.create(
                job=locked_job,
                stage=ContentJob.Stage.SEO,
                iteration=1,
                output_data=output,
            )
            locked_job.current_stage = ContentJob.Stage.LLMO
            locked_job.error_message = ""
            locked_job.save(update_fields=["current_stage", "error_message", "updated_at"])
        job.current_stage = ContentJob.Stage.LLMO
        return revision
