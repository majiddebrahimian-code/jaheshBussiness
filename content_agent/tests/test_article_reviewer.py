from copy import deepcopy
from unittest.mock import Mock

from django.test import TestCase
from django.utils import timezone

from content_agent.models import (
    ContentAnalysis, ContentJob, ContentJobRevision, SourceAccount, SourcePost,
)
from content_agent.services.article_reviewer import ArticleReviewer


class ArticleReviewerTests(TestCase):
    def setUp(self):
        account = SourceAccount.objects.create(username="test_article_reviewer")
        post = SourcePost.objects.create(
            account=account,
            external_id="article-review-test-1",
            content="سوال بهتر در مذاکره",
            url="https://example.com/post",
            published_at=timezone.now(),
        )
        ContentAnalysis.objects.create(
            source_post=post,
            status=ContentAnalysis.Status.COMPLETED,
            decision=ContentAnalysis.Decision.RESEARCH,
            topic="مذاکره",
        )
        self.job = ContentJob.objects.create(
            source_post=post,
            current_stage=ContentJob.Stage.REVIEWING,
        )
        self.claim_id = "key_findings:0"
        self.report = {
            "key_findings": [{
                "finding": "سوال باز اطلاعات بیشتری می‌دهد",
                "evidence": "در متن منبع توضیح داده شده است",
                "source_ids": ["S1"],
            }],
            "practical_applications": [{
                "recommendation": "پرسش باز را تمرین کنید",
                "explanation": "توصیه‌ای با پشتوانه مستقل",
                "source_ids": ["S2"],
            }],
        }
        self.verification = {
            "verified_claim_ids": [self.claim_id],
            "sources": [
                {"source_id": "S1", "claims": [{
                    "claim_id": self.claim_id,
                    "verdict": "supported",
                    "evidence_quote": "open questions",
                }]},
                {"source_id": "S2", "claims": [{
                    "claim_id": "practical_applications:0",
                    "verdict": "unsupported",
                    "evidence_quote": "",
                }]},
            ],
        }
        self.revision(ContentJob.Stage.RESEARCHING, {"report": self.report})
        self.revision(ContentJob.Stage.VERIFYING_SOURCES, self.verification)
        self.draft = {
            "title": "چطور بهتر سوال بپرسیم؟",
            "blocks": [
                {"section": "introduction", "heading": "", "paragraphs": [
                    {"text": "آیا تا به حال مذاکره کرده‌اید؟",
                     "kind": "source_post", "claim_ids": [], "citation_numbers": []},
                ]},
                {"section": "body", "heading": "هنر پرسیدن", "paragraphs": [
                    {"text": "سوال باز اطلاعات بیشتری می‌دهد.",
                     "kind": "verified_claim", "claim_ids": [self.claim_id],
                     "citation_numbers": [1]},
                    {"text": "در یک مثال فرضی می‌توان این روش را تمرین کرد.",
                     "kind": "hypothetical", "claim_ids": [], "citation_numbers": []},
                ]},
                {"section": "conclusion", "heading": "", "paragraphs": [
                    {"text": "سوال بعدی را با دقت انتخاب کنید.",
                     "kind": "recommendation", "claim_ids": [], "citation_numbers": []},
                ]},
            ],
        }
        self.citations = [{
            "number": 1, "source_id": "S1", "title": "منبع تاییدشده",
            "publisher": "ناشر", "url": "https://example.com/verified",
        }]
        self.reading = [{
            "source_id": "S2", "title": "مطالعه بیشتر",
            "url": "https://example.com/reading",
        }]
        self.client = Mock()
        self.reviewer = ArticleReviewer(client=self.client)

    def revision(self, stage, output, iteration=1):
        return ContentJobRevision.objects.create(
            job=self.job, stage=stage, iteration=iteration, output_data=output,
        )

    def writing(self, iteration=1):
        return self.revision(ContentJob.Stage.WRITING, {
            "draft": self.draft,
            "article_text": "Rendered article",
            "verified_claim_ids": [self.claim_id],
            "citations": self.citations,
            "further_reading": self.reading,
        }, iteration=iteration)

    @staticmethod
    def result(score=90, issues=None):
        return {
            "score": score,
            "summary": "مقاله بررسی شد.",
            "issues": [] if issues is None else issues,
        }

    @staticmethod
    def issue(severity="major"):
        return {
            "category": "structure", "severity": severity,
            "location": "block:1:paragraph:0",
            "feedback": "ارتباط پاراگراف را روشن‌تر کنید.",
        }

    def mock_response(self, result):
        import json
        self.client.chat.return_value.choices = [
            Mock(message=Mock(content=json.dumps(result, ensure_ascii=False)))
        ]

    def reviews(self):
        return self.job.revisions.filter(stage=ContentJob.Stage.REVIEWING)

    def test_approved_article_is_saved_without_changing_job_stage(self):
        self.writing()
        self.mock_response(self.result())
        revision = self.reviewer.review_job(self.job)
        self.assertEqual(revision.stage, ContentJob.Stage.REVIEWING)
        self.assertEqual(revision.iteration, 1)
        self.assertTrue(revision.output_data["approved"])
        self.assertEqual(revision.output_data["score"], 90)
        self.assertEqual(revision.feedback, "مقاله بررسی شد.")
        self.assertEqual(self.reviews().count(), 1)
        self.job.refresh_from_db()
        self.assertEqual(self.job.current_stage, ContentJob.Stage.REVIEWING)

    def test_low_score_is_saved_as_rejected_with_actionable_feedback(self):
        self.writing()
        issue = self.issue()
        self.mock_response(self.result(score=72, issues=[issue]))
        revision = self.reviewer.review_job(self.job)
        self.assertFalse(revision.output_data["approved"])
        self.assertEqual(revision.output_data["issues"], [issue])
        self.assertEqual(self.reviews().count(), 1)

    def test_score_boundary_and_critical_issue(self):
        for score, issues, expected in (
            (84, [], False), (85, [], True), (100, [], True),
            (90, [self.issue("minor")], True),
            (90, [self.issue("major")], True),
            (100, [self.issue("critical")], False),
        ):
            with self.subTest(score=score, issues=issues):
                result = self.reviewer.validate_result(self.result(score, issues))
                self.assertEqual(result["approved"], expected)

    def test_custom_threshold_and_invalid_threshold(self):
        reviewer = ArticleReviewer(client=self.client, min_score=90)
        self.assertFalse(reviewer.validate_result(self.result(89))["approved"])
        self.assertTrue(reviewer.validate_result(self.result(90))["approved"])
        for value in (True, -1, 101, 85.5, "85"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ArticleReviewer(client=self.client, min_score=value)

    def test_invalid_result_is_rejected(self):
        invalid = [
            None, [], {}, self.result(True), self.result(-1), self.result(101),
            self.result(85.5), self.result("90"),
            dict(self.result(), summary=""), dict(self.result(), issues={}),
            self.result(90, [None]),
        ]
        for field, value in (
            ("category", "unknown"), ("category", []), ("severity", "urgent"),
            ("severity", {}), ("location", ""), ("feedback", ""),
        ):
            issue = self.issue()
            issue[field] = value
            invalid.append(self.result(90, [issue]))
        for result in invalid:
            with self.subTest(result=result), self.assertRaises(ValueError):
                self.reviewer.validate_result(result)

    def test_malformed_llm_response_does_not_save_revision(self):
        self.writing()
        for content in ("not json", "", None):
            with self.subTest(content=content):
                self.client.chat.return_value.choices = [
                    Mock(message=Mock(content=content))
                ]
                with self.assertRaises(ValueError):
                    self.reviewer.review_job(self.job)
                self.assertEqual(self.reviews().count(), 0)
        self.client.chat.return_value.choices = []
        with self.assertRaises(ValueError):
            self.reviewer.review_job(self.job)
        self.assertEqual(self.reviews().count(), 0)

    def test_llm_exception_does_not_save_revision(self):
        self.writing()
        self.client.chat.side_effect = RuntimeError("API unavailable")
        with self.assertRaises(RuntimeError):
            self.reviewer.review_job(self.job)
        self.assertEqual(self.reviews().count(), 0)
        self.job.refresh_from_db()
        self.assertEqual(self.job.current_stage, ContentJob.Stage.REVIEWING)

    def test_explicit_model_and_review_input(self):
        import json
        self.writing()
        self.mock_response(self.result())
        self.reviewer.review_job(self.job, model="test-model")
        kwargs = self.client.chat.call_args.kwargs
        self.assertEqual(kwargs["agent_type"], "reviewer")
        self.assertEqual(kwargs["model"], "test-model")
        self.assertEqual(kwargs["response_format"], {"type": "json_object"})
        payload = json.loads(kwargs["messages"][1]["content"])
        self.assertEqual(payload["draft"], self.draft)
        self.assertEqual(payload["citations"], self.citations)
        self.assertNotIn("further_reading", payload)
        self.assertEqual(payload["verified_claims"], [{
            "claim_id": self.claim_id,
            "claim": self.report["key_findings"][0]["finding"],
            "context": self.report["key_findings"][0]["evidence"],
            "evidence": [{"source_id": "S1", "quote": "open questions"}],
        }])

    def test_default_model_is_delegated_to_client(self):
        self.writing()
        self.mock_response(self.result())
        self.reviewer.review_job(self.job)
        self.assertIsNone(self.client.chat.call_args.kwargs["model"])

    def test_existing_revision_is_returned_without_llm_even_in_another_stage(self):
        existing = self.revision(
            ContentJob.Stage.REVIEWING,
            dict(self.result(), approved=True),
        )
        self.job.current_stage = ContentJob.Stage.VERIFYING_SOURCES
        self.job.save(update_fields=["current_stage"])
        result = self.reviewer.review_job(self.job, model="unused")
        self.assertEqual(result.pk, existing.pk)
        self.assertEqual(self.reviews().count(), 1)
        self.client.chat.assert_not_called()

    def test_wrong_stage_or_missing_writing_revision_is_rejected(self):
        with self.assertRaisesMessage(ValueError, "Writing revision is missing"):
            self.reviewer.review_job(self.job)
        self.writing()
        self.job.current_stage = ContentJob.Stage.WRITING
        self.job.save(update_fields=["current_stage"])
        with self.assertRaisesMessage(ValueError, "Job is not waiting"):
            self.reviewer.review_job(self.job)
        self.client.chat.assert_not_called()
        self.assertEqual(self.reviews().count(), 0)

    def test_second_iteration_uses_matching_writing_revision(self):
        self.writing(iteration=1)
        second = self.writing(iteration=2)
        second.output_data["draft"]["title"] = "عنوان بازنویسی شده"
        second.save(update_fields=["output_data"])
        self.mock_response(self.result())
        revision = self.reviewer.review_job(self.job, iteration=2)
        self.assertEqual(revision.iteration, 2)
        import json
        payload = json.loads(self.client.chat.call_args.kwargs["messages"][1]["content"])
        self.assertEqual(payload["draft"]["title"], "عنوان بازنویسی شده")
        self.assertEqual(self.reviews().count(), 1)
        with self.assertRaisesMessage(ValueError, "Writing revision is missing"):
            self.reviewer.review_job(self.job, iteration=3)
        self.assertEqual(self.reviews().count(), 1)

    def test_invalid_iteration_does_not_call_llm(self):
        self.writing()
        for iteration in (0, -1, True, 1.5, "1"):
            with self.subTest(iteration=iteration), self.assertRaises(ValueError):
                self.reviewer.review_job(self.job, iteration=iteration)
        self.client.chat.assert_not_called()
        self.assertEqual(self.reviews().count(), 0)

    def test_missing_research_or_verification_is_rejected(self):
        writing = self.writing()
        for stage in (ContentJob.Stage.RESEARCHING, ContentJob.Stage.VERIFYING_SOURCES):
            with self.subTest(stage=stage):
                revision = self.job.revisions.get(stage=stage)
                data = revision.output_data
                revision.delete()
                with self.assertRaisesMessage(ValueError, "Research and source verification"):
                    self.reviewer.review_job(self.job)
                self.revision(stage, data)
        self.client.chat.assert_not_called()
        self.assertEqual(self.reviews().count(), 0)

    def test_unverified_unknown_duplicate_and_empty_claim_ids_are_rejected(self):
        writing = self.writing()
        original = deepcopy(writing.output_data)
        for ids, message in (
            (["practical_applications:0"], "unverified claim IDs"),
            ([self.claim_id, "key_findings:99"], "unverified claim IDs"),
            ([self.claim_id, self.claim_id], "invalid article or claim data"),
            ([], "invalid article or claim data"),
        ):
            with self.subTest(ids=ids):
                output = deepcopy(original)
                output["verified_claim_ids"] = ids
                writing.output_data = output
                writing.save(update_fields=["output_data"])
                with self.assertRaisesMessage(ValueError, message):
                    self.reviewer.review_job(self.job)
        self.client.chat.assert_not_called()
        self.assertEqual(self.reviews().count(), 0)

    def test_unknown_research_claim_and_missing_support_are_rejected(self):
        writing = self.writing()
        original = deepcopy(writing.output_data)
        unknown = "key_findings:99"
        verification = self.job.revisions.get(stage=ContentJob.Stage.VERIFYING_SOURCES)
        verification.output_data["verified_claim_ids"].append(unknown)
        verification.save(update_fields=["output_data"])
        writing.output_data["verified_claim_ids"] = [unknown]
        writing.save(update_fields=["output_data"])
        with self.assertRaisesMessage(ValueError, "unknown research claim IDs"):
            self.reviewer.review_job(self.job)
        writing.output_data = original
        writing.save(update_fields=["output_data"])
        verification.output_data["sources"][0]["claims"][0]["verdict"] = "unsupported"
        verification.save(update_fields=["output_data"])
        with self.assertRaisesMessage(ValueError, "missing verified evidence"):
            self.reviewer.review_job(self.job)
        self.client.chat.assert_not_called()
        self.assertEqual(self.reviews().count(), 0)

    def test_retry_after_failure_saves_exactly_one_revision(self):
        self.writing()
        self.client.chat.side_effect = [
            RuntimeError("temporary error"),
            Mock(choices=[Mock(message=Mock(
                content='{"score":90,"summary":"OK","issues":[]}'
            ))]),
        ]
        with self.assertRaises(RuntimeError):
            self.reviewer.review_job(self.job)
        self.assertEqual(self.reviews().count(), 0)
        revision = self.reviewer.review_job(self.job)
        self.assertTrue(revision.output_data["approved"])
        self.assertEqual(self.reviews().count(), 1)
        self.assertEqual(self.client.chat.call_count, 2)
