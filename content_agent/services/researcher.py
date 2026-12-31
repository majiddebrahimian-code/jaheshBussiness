import json
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from django.db import transaction
from django.utils import timezone

from content_agent.models import (
    ContentAnalysis,
    ContentJob,
    ContentJobRevision,
    ResearchSource,
)

from content_agent.services.gapgpt_client import GapGPTClient


class Researcher:

    def __init__(self):
        self.client = GapGPTClient()

    @staticmethod
    def normalize_url(url):
        parts = urlsplit(url.strip())

        return urlunsplit((
            parts.scheme.lower(),
            parts.netloc.lower(),
            parts.path.rstrip("/"),
            "",
            "",
        ))

    def load_prompt(self):
        prompt_path = (
            Path(__file__).resolve().parent.parent
            / "prompts"
            / "researcher.txt"
        )

        return prompt_path.read_text(encoding="utf-8")

    def generate_search_query(self, input_data):
        """
        Generate a short, focused English search query.
        """

        response = self.client.chat(
            agent_type="researcher",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a research query generator. "
                        "Create one concise English web search query "
                        "based on the original post and its analysis. "
                        "Focus on the specific business concept, not "
                        "only the broad topic. Return only the query, "
                        "without quotes, explanations or JSON."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        input_data,
                        ensure_ascii=False,
                    ),
                },
            ],
            max_tokens=100,
        )

        query = response.choices[0].message.content

        if not query or not query.strip():
            raise ValueError("Empty search query.")

        return query.strip()

    def search_web(self, query):
        """
        Perform web search and extract real URL citations.
        """

        response = self.client.research_with_web_search(
            instructions=(
                "Search the web for reliable academic and "
                "professional sources related to this query. "
                "Provide a factual summary and cite the sources. "
                "Do not invent studies, statistics or URLs. "
                "When verification feedback identifies unusable URLs, avoid them "
                "and search for independent alternative sources."
            ),
            input_text=query,
            max_output_tokens=2000,
        )

        if response.status != "completed":
            raise ValueError(
                f"Web search response status: {response.status}"
            )

        search_calls = [
            item
            for item in response.output
            if item.type == "web_search_call"
            and item.status == "completed"
        ]

        if not search_calls:
            raise ValueError("No completed web search.")

        citations = {}

        for item in response.output:

            if item.type != "message":
                continue

            for content in item.content:

                for annotation in content.annotations:

                    if annotation.type != "url_citation":
                        continue

                    url = annotation.url

                    if not url:
                        continue

                    normalized = self.normalize_url(url)

                    citations.setdefault(
                        normalized,
                        {
                            "url": url,
                            "title": annotation.title,
                        },
                    )

        if not citations:
            raise ValueError(
                "Web search returned no URL citations."
            )

        return {
            "summary": response.output_text,
            "citations": list(citations.values()),
        }

    def generate_report(self, input_data, search_result):
        """
        Generate the structured Persian research report
        using only the supplied search evidence.
        """

        allowed_sources = []

        for index, citation in enumerate(
            search_result["citations"],
            start=1,
        ):
            allowed_sources.append({
                "id": f"S{index}",
                "title": citation["title"],
                "url": citation["url"],
            })

        report_input = {
            "original_input": input_data,
            "web_search_summary": search_result["summary"],
            "allowed_sources": allowed_sources,
        }

        response = self.client.chat(
            agent_type="researcher",
            messages=[
                {
                    "role": "system",
                    "content": (
                        self.load_prompt()
                        + "\n\n"
                        + "IMPORTANT SOURCE RULES:\n"
                        + "Use only the supplied web search evidence.\n"
                        + "Use only URLs from allowed_sources.\n"
                        + "Copy source IDs and URLs exactly.\n"
                        + "Do not invent statistics or studies.\n"
                        + "Do not add unsupported factual claims.\n"
                        + "Return valid JSON only."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        report_input,
                        ensure_ascii=False,
                    ),
                },
            ],
            response_format={
                "type": "json_object",
            },
            max_tokens=2500,
        )

        content = response.choices[0].message.content

        if not content:
            raise ValueError("Empty research report.")

        report = json.loads(content)

        self.validate_report(report, allowed_sources)

        return report

    def validate_report(self, report, allowed_sources):
        """
        Validate report sources against real web citations.
        """

        required_fields = {
            "research_title",
            "research_objective",
            "summary",
            "key_findings",
            "practical_applications",
            "suggested_article_angles",
            "sources",
            "limitations",
        }

        missing_fields = required_fields - set(report)

        if missing_fields:
            raise ValueError(
                f"Missing report fields: {missing_fields}"
            )

        if not isinstance(report["sources"], list):
            raise ValueError("Invalid sources format.")

        if not report["sources"]:
            raise ValueError("Research report has no sources.")

        allowed_source_map = {
            source["id"]: self.normalize_url(source["url"])
            for source in allowed_sources
        }

        used_ids = set()

        for source in report["sources"]:

            source_id = source["id"]
            url = self.normalize_url(source["url"])

            if source_id not in allowed_source_map:
                raise ValueError(
                    f"Invalid source ID: {source_id}"
                )

            if url != allowed_source_map[source_id]:
                raise ValueError(
                    f"URL does not match source ID: {source_id}"
                )

            used_ids.add(source_id)

            # Citation confirms origin, not factual accuracy.
            source["verification_status"] = "pending"

        for section in (
            "key_findings",
            "practical_applications",
        ):
            for item in report[section]:

                source_ids = item.get("source_ids", [])

                if not source_ids:
                    raise ValueError(
                        f"Missing source_ids in {section}"
                    )

                for source_id in source_ids:

                    if source_id not in used_ids:
                        raise ValueError(
                            f"Unreferenced source ID: {source_id}"
                        )

    def research(self, input_data):
        """
        Run the complete research workflow.
        """

        if isinstance(input_data, str):
            input_data = json.loads(input_data)

        query = self.generate_search_query(input_data)
        if input_data.get("previous_verification_feedback"):
            query += " alternative independent sources " + " ".join(input_data["previous_verification_feedback"].split())[:300]

        search_result = self.search_web(query)

        report = self.generate_report(
            input_data,
            search_result,
        )

        return report, search_result["citations"]


    def research_job(self, job):
        """
        Run research for a content job and persist the result.
        """

        source_post = job.source_post
        analysis = source_post.analysis

        if analysis.status != ContentAnalysis.Status.COMPLETED:
            raise ValueError("Content analysis is not completed.")

        if analysis.decision != ContentAnalysis.Decision.RESEARCH:
            raise ValueError("This post is not eligible for research.")

        existing_revision = ContentJobRevision.objects.filter(
            job=job,
            stage=ContentJob.Stage.RESEARCHING,
            iteration=1,
        ).first()

        if existing_revision:
            return existing_revision

        input_data = {
            "post": source_post.content,
            "topic": analysis.topic,
            "analysis": analysis.reason,
            "content_value": analysis.content_value,
        }

        # External API calls must not hold a database lock.
        report, citations = self.research(input_data)

        # Save the report and its sources as one atomic operation.
        with transaction.atomic():

            job = ContentJob.objects.select_for_update().get(
                pk=job.pk
            )

            existing_revision = ContentJobRevision.objects.filter(
                job=job,
                stage=ContentJob.Stage.RESEARCHING,
                iteration=1,
            ).first()

            if existing_revision:
                return existing_revision

            for source in report["sources"]:

                url = self.normalize_url(source["url"])

                ResearchSource.objects.update_or_create(
                    job=job,
                    url=url,
                    defaults={
                        "title": source["title"],
                        "publisher": source.get("publisher", ""),
                        "verification_status": (
                            ResearchSource.VerificationStatus.PENDING
                        ),
                        "accessed_at": timezone.now(),
                        "notes": "",
                    },
                )

            revision = ContentJobRevision.objects.create(
                job=job,
                stage=ContentJob.Stage.RESEARCHING,
                iteration=1,
                output_data={
                    "report": report,
                    "citations": citations,
                },
            )

            job.current_stage = ContentJob.Stage.VERIFYING_SOURCES
            job.error_message = ""
            job.save(
                update_fields=[
                    "current_stage",
                    "error_message",
                    "updated_at",
                ]
            )

        return revision

    def replace_unverified_sources(self, job, feedback):
        """Run a fresh search and archive the previous report without changing downstream contracts."""
        analysis = job.source_post.analysis
        input_data = {
            "post": job.source_post.content,
            "topic": analysis.topic,
            "analysis": analysis.reason,
            "content_value": analysis.content_value,
            "previous_verification_feedback": feedback,
        }
        report, citations = self.research(input_data)
        with transaction.atomic():
            job = ContentJob.objects.select_for_update().get(pk=job.pk)
            if job.current_stage != ContentJob.Stage.VERIFYING_SOURCES:
                raise ValueError("Job stage changed during replacement research.")
            current = ContentJobRevision.objects.get(
                job=job, stage=ContentJob.Stage.RESEARCHING, iteration=1
            )
            # Iteration 1 remains the current report for existing Writer consumers.
            archive_iteration = 2
            while ContentJobRevision.objects.filter(
                job=job, stage=ContentJob.Stage.RESEARCHING, iteration=archive_iteration
            ).exists():
                archive_iteration += 1
            ContentJobRevision.objects.create(
                job=job, stage=ContentJob.Stage.RESEARCHING,
                iteration=archive_iteration, output_data=current.output_data,
                feedback="Archived before replacement research.",
            )
            for source in report["sources"]:
                url = self.normalize_url(source["url"])
                ResearchSource.objects.update_or_create(
                    job=job, url=url,
                    defaults={
                        "title": source["title"],
                        "publisher": source.get("publisher", ""),
                        "verification_status": ResearchSource.VerificationStatus.PENDING,
                        "accessed_at": timezone.now(), "notes": "",
                    },
                )
            current.output_data = {"report": report, "citations": citations}
            current.save(update_fields=["output_data"])
            return current
