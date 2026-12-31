import json
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from content_agent.models import ContentJob, ContentJobRevision, SourceAccount, SourcePost
from content_agent.services.final_assessment import FinalAssessment


def report(service, decision="ready_for_review"):
    return {
        "overall_score": 85,
        "decision": decision,
        "summary": "ارزیابی مقاله",
        "dimensions": {
            name: {"score": 85, "reason": "بررسی انجام شد."}
            for name in service.DIMENSIONS
        },
        "strengths": ["ساختار روشن"],
        "issues": [] if decision == "ready_for_review" else ["ادعای مشخص نیاز به بررسی دارد."],
        "recommendations": [],
    }


class FinalAssessmentMergeTests(SimpleTestCase):
    def setUp(self):
        self.service = FinalAssessment(client=MagicMock())
        self.source = {"provenance": {"job_id": 24}}
        self.validation = {"passed": True, "checks": {}, "warnings": []}

    def test_assembly_does_not_repeat_ai_review(self):
        result = self.service.merge_results(
            self.source, self.validation, report(self.service, "needs_revision")
        )
        self.assertEqual(result["decision"], "ready_for_review")
        self.assertEqual(result["status"], "assessed")
        self.assertIsNone(result["report"])

    def test_blocked_input_has_no_report(self):
        self.validation["passed"] = False
        result = self.service.merge_results(self.source, self.validation, None)
        self.assertEqual(result["decision"], "blocked")
        self.assertIsNone(result["report"])

    def test_warnings_do_not_silently_override_ai_decision(self):
        self.validation["warnings"] = ["SEO warning"]
        result = self.service.merge_results(
            self.source, self.validation, report(self.service)
        )
        self.assertEqual(result["decision"], "ready_for_review")
        self.assertEqual(result["validation"]["warnings"], ["SEO warning"])


class FinalAssessmentPersistenceTests(TestCase):
    def setUp(self):
        account = SourceAccount.objects.create(username="assessment_test")
        post = SourcePost.objects.create(
            account=account,
            external_id="assessment-test-1",
            content="مذاکره",
            url="https://example.com/post",
            published_at=timezone.now(),
        )
        self.job = ContentJob.objects.create(
            source_post=post,
            current_stage=ContentJob.Stage.FINAL_ASSESSMENT,
        )
        self.service = FinalAssessment(client=MagicMock())
        self.source = {
            "assessment_input": {"article": {"title": "مذاکره"}},
            "provenance": {"job_id": self.job.pk},
        }
        self.validation = {"passed": True, "checks": {}, "warnings": []}
        self.patches = [
            patch.object(self.service, "build_input", return_value=self.source),
            patch.object(self.service, "validate_input", return_value=self.validation),
            patch.object(self.service, "generate", return_value=report(self.service)),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)

    def test_saves_revision_without_changing_job(self):
        original_status = self.job.status
        result = self.service.assess_job(self.job.pk)
        self.job.refresh_from_db()
        self.assertTrue(result["created"])
        self.assertEqual(result["revision"].iteration, 1)
        self.assertEqual(result["revision"].stage, ContentJob.Stage.FINAL_ASSESSMENT)
        self.assertEqual(self.job.status, original_status)
        self.assertEqual(self.job.current_stage, ContentJob.Stage.FINAL_ASSESSMENT)

    def test_same_input_reuses_revision(self):
        first = self.service.assess_job(self.job.pk)
        second = self.service.assess_job(self.job.pk)
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(first["revision"].pk, second["revision"].pk)
        self.service.generate.assert_not_called()

    def test_force_creates_new_iteration(self):
        first = self.service.assess_job(self.job.pk)
        second = self.service.assess_job(self.job.pk, force=True)
        self.assertEqual(first["revision"].iteration, 1)
        self.assertEqual(second["revision"].iteration, 2)

    def test_changed_input_creates_new_iteration(self):
        self.service.assess_job(self.job.pk)
        self.source["assessment_input"]["article"]["title"] = "مذاکره مؤثر"
        result = self.service.assess_job(self.job.pk)
        self.assertEqual(result["revision"].iteration, 2)

    def test_blocked_input_is_not_saved_or_sent_to_ai(self):
        self.validation["passed"] = False
        result = self.service.assess_job(self.job.pk)
        self.assertIsNone(result["revision"])
        self.assertEqual(result["result"]["decision"], "blocked")
        self.assertFalse(ContentJobRevision.objects.filter(job=self.job).exists())
        self.service.generate.assert_not_called()

    def test_assembly_does_not_call_ai_even_if_client_would_fail(self):
        self.service.generate.side_effect = ValueError("API failure")
        result = self.service.assess_job(self.job.pk)
        self.assertTrue(result["created"])
        self.assertTrue(ContentJobRevision.objects.filter(job=self.job).exists())
        self.service.generate.assert_not_called()

    def test_stale_input_is_not_saved(self):
        changed = {
            "assessment_input": {"article": {"title": "نسخه جدید"}},
            "provenance": {"job_id": self.job.pk},
        }
        self.service.build_input.side_effect = [self.source, changed]
        with self.assertRaisesRegex(ValueError, "inputs changed"):
            self.service.assess_job(self.job.pk)
        self.assertFalse(ContentJobRevision.objects.filter(job=self.job).exists())
