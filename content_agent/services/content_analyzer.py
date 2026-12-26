import json
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from content_agent.models import ContentAnalysis, ContentJob
from content_agent.services.gapgpt_client import GapGPTClient


class ContentAnalyzer:

    def __init__(self):
        self.client = GapGPTClient()

    def analyze(
        self,
        post_text,
        prompt_name="analyzer.txt",
    ):
        prompt_path = (
            Path(__file__).resolve().parent.parent
            / "prompts"
            / prompt_name
        )

        system_prompt = prompt_path.read_text(
            encoding="utf-8"
        )

        response = self.client.chat(
            agent_type="analyzer",
            messages=[
                {
                    "role": "system",
                    "content": system_prompt,
                },
                {
                    "role": "user",
                    "content": post_text,
                },
            ],
            response_format={
                "type": "json_object",
            },
            max_tokens=500,
        )

        content = response.choices[0].message.content

        return json.loads(content)

    def needs_review(self, result):
        """
        Determine whether the initial analysis
        requires an additional review.
        """

        # Every accepted post must be reviewed.
        if result["decision"] == "RESEARCH":
            return True

        return (
            result.get("is_relevant") is True
            or result.get("review_required") is True
            or result.get("confidence") in (
                "low",
                "medium",
            )
            or 40 <= result["content_value"] < 60
        )

    def validate_result(self, result):
        """
        Validate the AI response before
        saving it to the database.
        """

        decision = result["decision"]
        content_value = result["content_value"]
        topic = result["topic"]
        reason = result["reason"]

        if decision not in ContentAnalysis.Decision.values:
            raise ValueError(
                f"Invalid decision: {decision}"
            )

        if (
            isinstance(content_value, bool)
            or not isinstance(content_value, int)
            or not 0 <= content_value <= 100
        ):
            raise ValueError(
                f"Invalid content value: {content_value}"
            )

        if not isinstance(topic, str):
            raise ValueError("Invalid topic")

        if not isinstance(reason, str):
            raise ValueError("Invalid reason")

    def analyze_post(
        self,
        source_post,
        force=False,
    ):
        analysis, _ = (
            ContentAnalysis.objects.get_or_create(
                source_post=source_post
            )
        )

        if (
            analysis.status
            == ContentAnalysis.Status.PROCESSING
        ):
            return analysis, False

        if (
            analysis.status
            == ContentAnalysis.Status.COMPLETED
            and not force
        ):
            return analysis, False

        claimed = ContentAnalysis.objects.filter(
            pk=analysis.pk,
            status=analysis.status,
        ).update(
            status=ContentAnalysis.Status.PROCESSING,
            error_message="",
            updated_at=timezone.now(),
        )

        if not claimed:
            analysis.refresh_from_db()
            return analysis, False

        try:
            # Step 1: Initial analysis

            initial_result = self.analyze(
                source_post.content
            )

            self.validate_result(initial_result)

            result = initial_result
            reviewed = False

            # Step 2: Conditional reflection

            if self.needs_review(initial_result):

                review_input = json.dumps(
                    {
                        "post": source_post.content,
                        "initial_analysis": initial_result,
                    },
                    ensure_ascii=False,
                )

                review_result = self.analyze(
                    review_input,
                    prompt_name="reviewer.txt",
                )

                self.validate_result(review_result)

                result = review_result
                reviewed = True

            # Step 3: Final decision

            decision = result["decision"]
            topic = result["topic"]
            content_value = result["content_value"]
            reason = result["reason"]

            raw_result = {
                "initial": initial_result,
                "final": result,
                "reviewed": reviewed,
            }

            # Step 4: Save analysis

            with transaction.atomic():

                analysis.decision = decision
                analysis.topic = topic
                analysis.content_value = content_value
                analysis.reason = reason
                analysis.raw_result = raw_result

                analysis.status = (
                    ContentAnalysis.Status.COMPLETED
                )

                analysis.error_message = ""
                analysis.analyzed_at = timezone.now()

                analysis.save()

                # Step 5: Create research job

                if (
                    decision
                    == ContentAnalysis.Decision.RESEARCH
                ):
                    ContentJob.objects.get_or_create(
                        source_post=source_post
                    )

            return analysis, True

        except Exception as exc:

            analysis.status = (
                ContentAnalysis.Status.FAILED
            )

            analysis.error_message = str(exc)

            analysis.save(
                update_fields=[
                    "status",
                    "error_message",
                    "updated_at",
                ]
            )

            raise