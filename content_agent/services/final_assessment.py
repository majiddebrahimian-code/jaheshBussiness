"""Prepare and validate inputs for the final article assessment.

F1: Collect the article, SEO, LLMO, references, and banner.
F2: Run deterministic presence checks.
F3: Independently assess the article with AI.
F4: Merge deterministic and AI decisions.
F5: Persist versioned assessment revisions without changing the job stage.
F6: Apply deterministic review gates after the AI assessment.
"""

import hashlib
import json
import re
import unicodedata
from copy import deepcopy
from pathlib import Path

from django.db import transaction

from content_agent.models import ContentJob, ContentJobRevision, GeneratedAsset
from content_agent.services.gapgpt_client import GapGPTClient


class FinalAssessment:
    POLICY_VERSION = "f6-focus-keyword-v3"
    MAX_TOKENS = 4000
    DIMENSIONS = (
        "content_quality", "factual_integrity", "persian_writing",
        "seo", "llmo", "banner_relevance",
    )
    DECISIONS = {"ready_for_review", "needs_revision"}

    def __init__(self, client=None):
        self.client = client if client is not None else GapGPTClient()

    @staticmethod
    def load_prompt():
        path = (
            Path(__file__).resolve().parent.parent
            / "prompts" / "final_assessment.txt"
        )
        return path.read_text(encoding="utf-8").strip()

    @staticmethod
    def _latest_revision(job, stage):
        return (
            ContentJobRevision.objects.filter(job=job, stage=stage)
            .order_by("-iteration")
            .first()
        )

    def build_input(self, job):
        seo = self._latest_revision(job, ContentJob.Stage.SEO)
        llmo = self._latest_revision(job, ContentJob.Stage.LLMO)

        if seo is None:
            raise ValueError("SEO revision is missing for final assessment.")
        if llmo is None:
            raise ValueError("LLMO revision is missing for final assessment.")

        seo_output = seo.output_data
        llmo_output = llmo.output_data

        if not isinstance(seo_output, dict):
            raise ValueError("Invalid SEO revision output.")
        if not isinstance(llmo_output, dict):
            raise ValueError("Invalid LLMO revision output.")

        article = llmo_output.get("optimized_article")
        if not isinstance(article, dict):
            raise ValueError("Final article is missing or invalid.")
        if not isinstance(article.get("blocks"), list):
            raise ValueError("Final article blocks are missing or invalid.")

        # Do not assess a banner or article against a different revision.
        if llmo_output.get("source_seo_iteration") != seo.iteration:
            raise ValueError(
                "The latest LLMO revision does not match the latest SEO revision."
            )

        asset = GeneratedAsset.objects.filter(job=job).first()
        if asset is None:
            raise ValueError("Generated banner is missing for final assessment.")
        if not asset.image:
            raise ValueError("Generated banner has no image.")

        metadata = asset.metadata
        if not isinstance(metadata, dict):
            raise ValueError("Generated banner metadata is invalid.")
        if metadata.get("llmo_revision_id") != llmo.pk:
            raise ValueError(
                "The generated banner does not match the latest LLMO revision."
            )

        return {
            "assessment_input": {
                "article": deepcopy(article),
                "article_text": llmo_output.get("article_text"),
                "seo": {
                    "status": seo_output.get("seo_status"),
                    "report": deepcopy(seo_output.get("seo_report")),
                    "validation": deepcopy(seo_output.get("validation")),
                },
                "llmo": {
                    "status": llmo_output.get("llmo_status"),
                    "report": deepcopy(llmo_output.get("llmo_report")),
                    "validation": deepcopy(llmo_output.get("validation")),
                },
                "sources": {
                    "verified_claim_ids": deepcopy(
                        llmo_output.get("verified_claim_ids")
                    ),
                    "citations": deepcopy(llmo_output.get("citations")),
                    "further_reading": deepcopy(
                        llmo_output.get("further_reading")
                    ),
                },
                "banner": {
                    "image": asset.image.name,
                    "prompt": asset.prompt,
                    "alt_text": metadata.get("alt_text"),
                    "status": asset.status,
                    "width": metadata.get("width"),
                    "height": metadata.get("height"),
                },
            },
            "provenance": {
                "job_id": job.pk,
                "seo_revision_id": seo.pk,
                "seo_iteration": seo.iteration,
                "llmo_revision_id": llmo.pk,
                "llmo_iteration": llmo.iteration,
                "banner_asset_id": asset.pk,
            },
        }

    @staticmethod
    def _has_text(value):
        return isinstance(value, str) and bool(value.strip())

    @staticmethod
    def _normalize_keyword_text(value):
        """Match the SEO service's Persian/Arabic normalization."""
        if not isinstance(value, str):
            return ""
        value = unicodedata.normalize("NFKC", value).translate(
            str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه", "\u200c": " "})
        )
        value = "".join(char for char in value if not unicodedata.combining(char))
        return " ".join(value.casefold().split())

    @classmethod
    def _contains_keyword(cls, text, keyword):
        text = cls._normalize_keyword_text(text)
        keyword = cls._normalize_keyword_text(keyword)
        if not keyword:
            return False
        # Do not match a short keyword inside an unrelated word.
        # Persian compounds are often written with a space, ZWNJ, or no
        # separator (e.g. کسب و کار / کسب‌وکار / کسبوکار).
        parts = keyword.split()
        pattern = r"(?<!\w)" + r"\s*".join(map(re.escape, parts)) + r"(?!\w)"
        return re.search(pattern, text) is not None

    @classmethod
    def review_gates(cls, data):
        article = data["article"]
        seo = data["seo"]
        llmo = data["llmo"]
        banner = data["banner"]
        report = seo.get("report") if isinstance(seo.get("report"), dict) else {}
        keyword = report.get("focus_keyword")
        blocks = article.get("blocks") if isinstance(article.get("blocks"), list) else []
        body_paragraphs = [
            paragraph.get("text", "")
            for block in blocks if isinstance(block, dict)
            for paragraph in block.get("paragraphs", []) if isinstance(paragraph, dict)
            and isinstance(paragraph.get("text"), str)
        ]
        checks = {
            "focus_keyword_defined": bool(cls._normalize_keyword_text(keyword)),
            "focus_keyword_in_title": cls._contains_keyword(article.get("title"), keyword),
            "focus_keyword_in_body": any(
                cls._contains_keyword(text, keyword) for text in body_paragraphs
            ),
            "seo_optimized": seo.get("status") == "optimized",
            "llmo_optimized": llmo.get("status") == "optimized",
            "banner_available": banner.get("status") in {
                GeneratedAsset.Status.GENERATED, GeneratedAsset.Status.APPROVED,
            },
        }
        issues = []
        if not checks["focus_keyword_defined"]:
            issues.append("SEO focus keyword is missing; it cannot be verified in the article.")
        else:
            if not checks["focus_keyword_in_title"]:
                issues.append(f"Focus keyword is missing from the article title: {keyword}")
            if not checks["focus_keyword_in_body"]:
                issues.append(f"Focus keyword is missing from the article body: {keyword}")
        if not checks["seo_optimized"]:
            issues.append("SEO optimization was not completed successfully.")
        if not checks["llmo_optimized"]:
            issues.append("LLMO optimization was not completed successfully.")
        if not checks["banner_available"]:
            issues.append("Banner is not available for review.")
        return {"passed": all(checks.values()), "checks": checks, "issues": issues}

    def validate_input(self, result):
        data = result["assessment_input"]

        article = data["article"]
        seo = data["seo"]
        llmo = data["llmo"]
        banner = data["banner"]

        checks = {
            "article_title_exists": self._has_text(article.get("title")),
            "article_body_exists": bool(article.get("blocks")),
            "seo_report_exists": isinstance(seo.get("report"), dict)
            and bool(seo["report"]),
            "llmo_report_exists": isinstance(llmo.get("report"), dict)
            and bool(llmo["report"]),
            "banner_image_exists": self._has_text(banner.get("image")),
            "banner_prompt_exists": self._has_text(banner.get("prompt")),
            "banner_alt_text_exists": self._has_text(banner.get("alt_text")),
        }

        warnings = []

        if seo.get("status") != "optimized":
            warnings.append(
                "SEO optimization was not completed successfully."
            )

        if llmo.get("status") != "optimized":
            warnings.append(
                "LLMO optimization was not completed successfully."
            )

        if banner.get("status") != GeneratedAsset.Status.GENERATED:
            warnings.append(
                "Banner is not in generated status."
            )

        return {
            "passed": all(checks.values()),
            "checks": checks,
            "warnings": warnings,
            "review_gates": self.review_gates(data),
        }

    @classmethod
    def validate_report(cls, report):
        if not isinstance(report, dict):
            raise ValueError("Final assessment report must be an object.")

        score = report.get("overall_score")
        if type(score) is not int or not 0 <= score <= 100:
            raise ValueError("overall_score must be an integer from 0 to 100.")

        decision = report.get("decision")
        if decision not in cls.DECISIONS:
            raise ValueError("Invalid final assessment decision.")

        summary = report.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            raise ValueError("Final assessment summary is required.")

        dimensions = report.get("dimensions")
        if not isinstance(dimensions, dict) or set(dimensions) != set(cls.DIMENSIONS):
            raise ValueError("Invalid final assessment dimensions.")

        clean_dimensions = {}
        for name in cls.DIMENSIONS:
            item = dimensions[name]
            if not isinstance(item, dict):
                raise ValueError(f"Invalid dimension: {name}.")
            value = item.get("score")
            reason = item.get("reason")
            if type(value) is not int or not 0 <= value <= 100:
                raise ValueError(f"Invalid score for {name}.")
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError(f"Missing reason for {name}.")
            clean_dimensions[name] = {"score": value, "reason": reason.strip()}

        lists = {}
        for field in ("strengths", "issues", "recommendations"):
            values = report.get(field)
            if not isinstance(values, list):
                raise ValueError(f"{field} must be a list.")
            if any(not isinstance(v, str) or not v.strip() for v in values):
                raise ValueError(f"Invalid item in {field}.")
            lists[field] = [v.strip() for v in values]

        if decision == "ready_for_review" and lists["issues"]:
            raise ValueError("An article with unresolved issues cannot be ready for review.")
        if decision == "needs_revision" and not lists["issues"]:
            raise ValueError("A revision decision must include at least one issue.")

        return {
            "overall_score": score,
            "decision": decision,
            "summary": summary.strip(),
            "dimensions": clean_dimensions,
            **lists,
        }

    def generate(self, result, validation, model=None):
        payload = {
            "assessment_input": result["assessment_input"],
            "deterministic_validation": validation,
        }
        response = self.client.chat(
            agent_type="final_assessment",
            model=model,
            messages=[
                {"role": "system", "content": self.load_prompt()},
                {
                    "role": "user",
                    "content": json.dumps(payload, ensure_ascii=False),
                },
            ],
            response_format={"type": "json_object"},
            max_tokens=self.MAX_TOKENS,
        )
        try:
            report = json.loads(response.choices[0].message.content)
        except (AttributeError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("Malformed final assessment response.") from exc
        return self.validate_report(report)

    def assess(self, job, model=None):
        """Assess a job without saving anything or advancing its stage."""
        result = self.build_input(job)
        validation = self.validate_input(result)

        if not validation["passed"]:
            return self.merge_results(result, validation, report=None)

        report = self.generate(result, validation, model=model)
        return self.merge_results(result, validation, report)

    @staticmethod
    def merge_results(result, validation, report):
        """Keep the AI opinion, but never let it bypass deterministic review gates."""
        gates = validation.get("review_gates", {"passed": True, "checks": {}, "issues": []})
        if not validation["passed"]:
            if report is not None:
                raise ValueError("Blocked input cannot have an AI report.")
            decision = "blocked"
            status = "blocked"
        else:
            if report is None:
                raise ValueError("A passed assessment requires an AI report.")
            report = FinalAssessment.validate_report(report)
            decision = report["decision"] if gates["passed"] else "needs_revision"
            status = "assessed"

        return {
            "status": status,
            "decision": decision,
            "provenance": deepcopy(result["provenance"]),
            "validation": deepcopy(validation),
            "policy_issues": deepcopy(gates["issues"]),
            "report": deepcopy(report),
        }

    @staticmethod
    def input_fingerprint(result):
        """Fingerprint actual inputs, including banner path, not just revision IDs."""
        raw = json.dumps(
            {"policy_version": FinalAssessment.POLICY_VERSION,
             "assessment_input": result["assessment_input"]},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @staticmethod
    def _latest_assessment(job):
        return (
            ContentJobRevision.objects.filter(
                job=job, stage=ContentJob.Stage.FINAL_ASSESSMENT
            )
            .order_by("-iteration")
            .first()
        )

    def assess_job(self, job_id, model=None, force=False):
        """Assess and save one version. Never change ContentJob status or stage.

        Reuse an existing assessment for unchanged inputs unless force=True.
        API calls occur outside the DB lock. Recheck inputs before persisting.
        Blocked deterministic checks are returned without creating a revision.
        """
        job = ContentJob.objects.get(pk=job_id)
        source = self.build_input(job)
        validation = self.validate_input(source)
        fingerprint = self.input_fingerprint(source)

        if not validation["passed"]:
            return {
                "revision": None,
                "created": False,
                "result": self.merge_results(source, validation, None),
            }

        existing = self._latest_assessment(job)
        if (
            not force
            and existing is not None
            and existing.output_data.get("input_fingerprint") == fingerprint
        ):
            return {
                "revision": existing,
                "created": False,
                "result": deepcopy(existing.output_data),
            }

        report = self.generate(source, validation, model=model)
        result = self.merge_results(source, validation, report)
        result["input_fingerprint"] = fingerprint
        result["assessment_model"] = model

        with transaction.atomic():
            locked_job = ContentJob.objects.select_for_update().get(pk=job_id)
            current_source = self.build_input(locked_job)
            if (
                current_source["provenance"] != source["provenance"]
                or self.input_fingerprint(current_source) != fingerprint
            ):
                raise ValueError(
                    "Assessment inputs changed during the AI call; retry with current data."
                )

            latest = self._latest_assessment(locked_job)
            if (
                not force
                and latest is not None
                and latest.output_data.get("input_fingerprint") == fingerprint
            ):
                return {
                    "revision": latest,
                    "created": False,
                    "result": deepcopy(latest.output_data),
                }

            iteration = (latest.iteration if latest else 0) + 1
            revision = ContentJobRevision.objects.create(
                job=locked_job,
                stage=ContentJob.Stage.FINAL_ASSESSMENT,
                iteration=iteration,
                output_data=result,
            )

        return {"revision": revision, "created": True, "result": result}
