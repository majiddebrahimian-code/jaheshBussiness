"""Review Persian business articles against verified research evidence."""

import json

from pathlib import Path

from django.db import transaction

from content_agent.models import ContentJob, ContentJobRevision
from content_agent.services.gapgpt_client import GapGPTClient


class ArticleReviewer:
    MIN_SCORE = 85
    MAX_TOKENS = 3500


    def __init__(self, client=None, min_score=None):
        self.client = client if client is not None else GapGPTClient()
        self.min_score = self.MIN_SCORE if min_score is None else min_score
        if (
            isinstance(self.min_score, bool)
            or not isinstance(self.min_score, int)
            or not 0 <= self.min_score <= 100
        ):
            raise ValueError("Invalid article review minimum score.")

    @staticmethod
    def load_prompt():
        return (Path(__file__).resolve().parent.parent / "prompts" / "article_reviewer.txt").read_text(encoding="utf-8").strip()

    @staticmethod
    def _revision(job, stage, iteration=1):
        return ContentJobRevision.objects.filter(
            job=job, stage=stage, iteration=iteration
        ).first()

    @staticmethod
    def _validate_iteration(iteration):
        if (
            isinstance(iteration, bool)
            or not isinstance(iteration, int)
            or iteration < 1
        ):
            raise ValueError("Article review iteration must be a positive integer.")

    def build_input(self, job, writing):
        research = self._revision(job, ContentJob.Stage.RESEARCHING)
        verification = self._revision(job, ContentJob.Stage.VERIFYING_SOURCES)
        if research is None or verification is None:
            raise ValueError("Research and source verification must be completed.")

        output = writing.output_data
        draft = output.get("draft")
        citations = output.get("citations")
        used_ids = output.get("verified_claim_ids")
        if (
            not isinstance(draft, dict)
            or not isinstance(citations, list)
            or not isinstance(used_ids, list)
            or not used_ids
            or any(not isinstance(item, str) or not item for item in used_ids)
            or len(used_ids) != len(set(used_ids))
        ):
            raise ValueError("Writing revision has invalid article or claim data.")

        report = research.output_data["report"]
        allowed = set(verification.output_data["verified_claim_ids"])
        if not set(used_ids).issubset(allowed):
            raise ValueError("Writing revision contains unverified claim IDs.")

        claim_map = {}
        for section, fields in (
            ("key_findings", ("finding", "evidence")),
            ("practical_applications", ("recommendation", "explanation")),
        ):
            for index, item in enumerate(report[section]):
                claim_id = f"{section}:{index}"
                if claim_id in used_ids:
                    claim_map[claim_id] = {
                        "claim_id": claim_id,
                        "claim": item[fields[0]],
                        "context": item[fields[1]],
                        "evidence": [],
                    }
        if set(claim_map) != set(used_ids):
            raise ValueError("Writing revision contains unknown research claim IDs.")

        for source in verification.output_data["sources"]:
            for claim in source["claims"]:
                if (
                    claim["claim_id"] in claim_map
                    and claim["verdict"] == "supported"
                ):
                    claim_map[claim["claim_id"]]["evidence"].append({
                        "source_id": source["source_id"],
                        "quote": claim["evidence_quote"],
                    })
        if any(not item["evidence"] for item in claim_map.values()):
            raise ValueError("Article claim is missing verified evidence.")

        return {
            "draft": draft,
            "citations": citations,
            "verified_claims": [claim_map[claim_id] for claim_id in used_ids],
        }

    def validate_result(self, result):
        if not isinstance(result, dict):
            raise ValueError("Article reviewer response must be an object.")
        score = result.get("score")
        summary = result.get("summary")
        issues = result.get("issues")
        if (
            isinstance(score, bool)
            or not isinstance(score, int)
            or not 0 <= score <= 100
        ):
            raise ValueError("Invalid article review score.")
        if not isinstance(summary, str) or not summary.strip():
            raise ValueError("Invalid article review summary.")
        if not isinstance(issues, list):
            raise ValueError("Invalid article review issues.")

        categories = {
            "structure", "writing", "evidence", "citation",
            "repetition", "practical_value", "other",
        }
        severities = {"minor", "major", "critical"}
        clean_issues = []
        for issue in issues:
            if not isinstance(issue, dict):
                raise ValueError("Invalid article review issue.")
            category = issue.get("category")
            severity = issue.get("severity")
            location = issue.get("location")
            feedback = issue.get("feedback")
            if (
                not isinstance(category, str)
                or category not in categories
                or not isinstance(severity, str)
                or severity not in severities
                or not isinstance(location, str)
                or not location.strip()
                or not isinstance(feedback, str)
                or not feedback.strip()
            ):
                raise ValueError("Invalid article review issue fields.")
            clean_issues.append({
                "category": category,
                "severity": severity,
                "location": location.strip(),
                "feedback": feedback.strip(),
            })

        approved = (
            score >= self.min_score
            and not any(item["severity"] == "critical" for item in clean_issues)
        )
        return {
            "score": score,
            "approved": approved,
            "summary": summary.strip(),
            "issues": clean_issues,
        }

    def generate(self, payload, model=None):
        response = self.client.chat(
            agent_type="reviewer",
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
            result = json.loads(response.choices[0].message.content)
        except (AttributeError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("Malformed article reviewer response.") from exc
        return self.validate_result(result)

    def review_job(self, job, iteration=1, model=None):
        self._validate_iteration(iteration)
        existing = self._revision(job, ContentJob.Stage.REVIEWING, iteration)
        if existing:
            return existing
        if job.current_stage != ContentJob.Stage.REVIEWING:
            raise ValueError("Job is not waiting for article review.")

        writing = self._revision(job, ContentJob.Stage.WRITING, iteration)
        if writing is None:
            raise ValueError("Writing revision is missing for this review iteration.")
        payload = self.build_input(job, writing)
        result = self.generate(payload, model=model)

        # The orchestrator owns the next-stage decision.
        with transaction.atomic():
            locked_job = ContentJob.objects.select_for_update().get(pk=job.pk)
            existing = self._revision(
                locked_job, ContentJob.Stage.REVIEWING, iteration
            )
            if existing:
                return existing
            if locked_job.current_stage != ContentJob.Stage.REVIEWING:
                raise ValueError("Job stage changed during article review.")
            return ContentJobRevision.objects.create(
                job=locked_job,
                stage=ContentJob.Stage.REVIEWING,
                iteration=iteration,
                output_data=result,
                feedback=result["summary"],
            )
