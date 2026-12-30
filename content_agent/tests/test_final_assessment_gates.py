from copy import deepcopy
from unittest.mock import MagicMock

from django.test import SimpleTestCase

from content_agent.models import GeneratedAsset
from content_agent.services.final_assessment import FinalAssessment


class FinalAssessmentGateTests(SimpleTestCase):
    def setUp(self):
        self.service = FinalAssessment(client=MagicMock())
        self.data = {
            "article": {"title": "پرسش در مذاکره", "blocks": [
                {"paragraphs": [{"text": "پرسش در مذاکره اهمیت دارد."}]}
            ]},
            "seo": {"status": "optimized", "report": {"focus_keyword": "پرسش در مذاکره"}},
            "llmo": {"status": "optimized"},
            "banner": {"status": GeneratedAsset.Status.GENERATED},
        }
        self.source = {"assessment_input": self.data, "provenance": {"job_id": 24}}
        self.report = {
            "overall_score": 89, "decision": "ready_for_review", "summary": "مقاله آماده است.",
            "dimensions": {k: {"score": 85, "reason": "بررسی شد."} for k in self.service.DIMENSIONS},
            "strengths": [], "issues": [], "recommendations": [],
        }

    def merged(self):
        gates = self.service.review_gates(self.data)
        return self.service.merge_results(self.source, {"passed": True, "review_gates": gates}, self.report)

    def test_valid_article_preserves_ready(self):
        self.assertEqual(self.merged()["decision"], "ready_for_review")

    def test_missing_keyword_in_title_overrides_ai(self):
        self.data["article"]["title"] = "هنر گفت‌وگو"
        result = self.merged()
        self.assertEqual(result["decision"], "needs_revision")
        self.assertEqual(result["report"]["decision"], "ready_for_review")
        self.assertEqual(len(result["policy_issues"]), 1)
        self.assertIn("article title", result["policy_issues"][0])

    def test_missing_keyword_in_body_overrides_ai(self):
        self.data["article"]["blocks"][0]["paragraphs"][0]["text"] = "گفت‌وگو اهمیت دارد."
        self.assertIn("article body", self.merged()["policy_issues"][0])

    def test_persian_arabic_variants_and_zwnj(self):
        self.data["seo"]["report"]["focus_keyword"] = "يادگيري کسب و کار"
        self.data["article"]["title"] = "یادگیری کسب‌وکار"
        self.data["article"]["blocks"][0]["paragraphs"][0]["text"] = "یادگیری کسب‌وکار مفید است."
        self.assertTrue(self.service.review_gates(self.data)["passed"])

    def test_keyword_matches_spaced_and_joined_compounds(self):
        keyword = "کسب و کار"
        for text in ("کسب و کار", "کسب‌وکار", "کسبوکار"):
            with self.subTest(text=text):
                self.assertTrue(self.service._contains_keyword(text, keyword))

    def test_keyword_does_not_match_inside_longer_compound(self):
        self.assertFalse(self.service._contains_keyword("کسبوکارها", "کسب و کار"))
        self.assertFalse(self.service._contains_keyword("کسبوکار", "کسب و کارها"))

    def test_no_partial_word_match(self):
        self.assertFalse(self.service._contains_keyword("مذاکرات", "مذاکره"))
        self.assertFalse(self.service._contains_keyword("مذاکره", "مذاکرات"))

    def test_missing_keyword_fails_closed(self):
        self.data["seo"]["report"]["focus_keyword"] = None
        result = self.merged()
        self.assertEqual(result["decision"], "needs_revision")
        self.assertEqual(len(result["policy_issues"]), 1)

    def test_fallback_and_rejected_banner_override_ai(self):
        self.data["seo"]["status"] = "fallback"
        self.data["llmo"]["status"] = "fallback"
        self.data["banner"]["status"] = GeneratedAsset.Status.REJECTED
        result = self.merged()
        self.assertEqual(result["decision"], "needs_revision")
        self.assertEqual(len(result["policy_issues"]), 3)

    def test_approved_banner_is_available(self):
        self.data["banner"]["status"] = GeneratedAsset.Status.APPROVED
        self.assertTrue(self.service.review_gates(self.data)["passed"])

    def test_policy_version_invalidates_old_fingerprint(self):
        old = self.service.input_fingerprint(self.source)
        with self.subTest("new policy"):
            original = self.service.POLICY_VERSION
            try:
                FinalAssessment.POLICY_VERSION = "future-policy"
                self.assertNotEqual(old, self.service.input_fingerprint(self.source))
            finally:
                FinalAssessment.POLICY_VERSION = original
