import json
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from content_agent.services.final_assessment import FinalAssessment


class FinalAssessmentF3Tests(SimpleTestCase):
    def setUp(self):
        self.client = MagicMock()
        self.service = FinalAssessment(client=self.client)
        self.result = {"assessment_input": {"article": {"title": "مذاکره"}}, "provenance": {"job_id": 24}}
        self.validation = {"passed": True, "checks": {}, "warnings": []}
        self.report = {
            "overall_score": 85,
            "decision": "ready_for_review",
            "summary": "مقاله برای بررسی انسانی آماده است.",
            "dimensions": {
                key: {"score": 85, "reason": "ارزیابی انجام شد."}
                for key in self.service.DIMENSIONS
            },
            "strengths": ["ساختار روشن"],
            "issues": [],
            "recommendations": [],
        }

    def respond(self, value):
        self.client.chat.return_value.choices[0].message.content = json.dumps(value)

    @patch.object(FinalAssessment, "load_prompt", return_value="test prompt")
    def test_generate_sends_complete_payload_and_returns_report(self, _):
        self.respond(self.report)
        report = self.service.generate(self.result, self.validation)
        kwargs = self.client.chat.call_args.kwargs
        payload = json.loads(kwargs["messages"][1]["content"])
        self.assertEqual(payload["assessment_input"], self.result["assessment_input"])
        self.assertEqual(payload["deterministic_validation"], self.validation)
        self.assertEqual(report["overall_score"], 85)

    def test_invalid_score_is_rejected(self):
        self.report["overall_score"] = True
        with self.assertRaises(ValueError):
            self.service.validate_report(self.report)

    def test_ready_with_issues_is_rejected(self):
        self.report["issues"] = ["ادعای بدون منبع"]
        with self.assertRaises(ValueError):
            self.service.validate_report(self.report)

    def test_needs_revision_requires_issue(self):
        self.report["decision"] = "needs_revision"
        with self.assertRaises(ValueError):
            self.service.validate_report(self.report)

    @patch.object(FinalAssessment, "load_prompt", return_value="test prompt")
    def test_blocked_input_does_not_call_api(self, _):
        job = MagicMock()
        with patch.object(self.service, "build_input", return_value=self.result), patch.object(
            self.service, "validate_input", return_value={"passed": False, "checks": {}, "warnings": []}
        ):
            result = self.service.assess(job)
        self.assertEqual(result["status"], "blocked")
        self.assertIsNone(result["report"])
        self.client.chat.assert_not_called()
