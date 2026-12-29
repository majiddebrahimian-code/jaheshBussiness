from copy import deepcopy
import json
from unittest.mock import Mock, patch

from django.test import TestCase
from django.utils import timezone

from content_agent.models import ContentJob, ContentJobRevision, SourceAccount, SourcePost
from content_agent.services.seo_service import SEOService


class SEOServiceTests(TestCase):
    def setUp(self):
        account = SourceAccount.objects.create(username="test_seo_service")
        post = SourcePost.objects.create(
            account=account, external_id="seo-test-1",
            content="پرسش در مذاکره", url="https://example.com/post",
            published_at=timezone.now(),
        )
        self.job = ContentJob.objects.create(
            source_post=post, current_stage=ContentJob.Stage.SEO,
        )
        self.claim_id = "key_findings:0"
        self.draft = {
            "title": "پرسش در مذاکره",
            "blocks": [
                {"section": "introduction", "heading": "", "paragraphs": [
                    {"text": "مقدمه", "kind": "source_post", "claim_ids": [], "citation_numbers": []},
                ]},
                {"section": "body", "heading": "پرسش باز", "paragraphs": [
                    {"text": "پرسش باز می‌تواند اطلاعات بیشتری آشکار کند.",
                     "kind": "verified_claim", "claim_ids": [self.claim_id], "citation_numbers": [1]},
                ]},
                {"section": "body", "heading": "نمونه عملی", "paragraphs": [
                    {"text": "در یک مثال فرضی می‌توان این روش را تمرین کرد.",
                     "kind": "hypothetical", "claim_ids": [], "citation_numbers": []},
                ]},
                {"section": "conclusion", "heading": "", "paragraphs": [
                    {"text": "پرسش بعدی را با دقت انتخاب کنید.",
                     "kind": "recommendation", "claim_ids": [], "citation_numbers": []},
                ]},
            ],
        }
        self.citations = [{
            "number": 1, "source_id": "S1", "title": "منبع",
            "publisher": "ناشر", "url": "https://example.com/source",
        }]
        self.reading = [{
            "source_id": "S2", "title": "مطالعه بیشتر",
            "url": "https://example.com/reading",
        }]
        self.client = Mock()
        self.service = SEOService(client=self.client)

    def revision(self, stage, output, iteration=1):
        return ContentJobRevision.objects.create(
            job=self.job, stage=stage, iteration=iteration, output_data=output,
        )

    def writing(self, iteration=1, draft=None):
        return self.revision(ContentJob.Stage.WRITING, {
            "draft": deepcopy(self.draft if draft is None else draft),
            "article_text": "Original rendered article",
            "verified_claim_ids": [self.claim_id],
            "citations": deepcopy(self.citations),
            "further_reading": deepcopy(self.reading),
        }, iteration)

    def review(self, iteration=1, approved=True):
        return self.revision(ContentJob.Stage.REVIEWING, {
            "approved": approved, "score": 90 if approved else 75,
            "summary": "بررسی شد.", "issues": [],
        }, iteration)

    def optimized(self):
        article = deepcopy(self.draft)
        article["title"] = "چگونه در مذاکره پرسش بهتری بپرسیم؟"
        article["blocks"][1]["heading_level"] = 2
        article["blocks"][2]["heading_level"] = 3
        article["blocks"][1]["paragraphs"][0]["text"] = "پرسش باز می‌تواند اطلاعات بیشتری را آشکار کند."
        return article

    @staticmethod
    def report():
        return {
            "seo_title": "پرسش بهتر در مذاکره",
            "seo_description": "با روش‌های پرسش باز در مذاکره آشنا شوید.",
            "slug": "پرسش-بهتر-در-مذاکره",
            "focus_keyword": "پرسش در مذاکره",
            "secondary_keywords": ["پرسش باز"],
            "long_tail_keywords": ["چگونه در مذاکره پرسش بهتری بپرسیم"],
            "search_intent": "informational",
            "seo_score": 85,
            "changes_made": ["ساختار تیترها بهبود یافت."],
            "warnings": ["داده حجم جست‌وجو در دسترس نیست."],
        }

    def result(self):
        return {"optimized_article": self.optimized(), "seo_report": self.report()}

    def respond(self, value=None, raw=None):
        content = raw if raw is not None else json.dumps(
            self.result() if value is None else value, ensure_ascii=False
        )
        self.client.chat.return_value.choices = [Mock(message=Mock(content=content))]

    def seo_revisions(self):
        return self.job.revisions.filter(stage=ContentJob.Stage.SEO)

    def test_saves_optimized_article_report_and_moves_to_llmo(self):
        self.writing()
        self.review()
        self.respond()
        revision = self.service.optimize_job(self.job)
        self.job.refresh_from_db()
        self.assertEqual(self.job.current_stage, ContentJob.Stage.LLMO)
        self.assertEqual(revision.stage, ContentJob.Stage.SEO)
        self.assertEqual(revision.iteration, 1)
        self.assertEqual(revision.output_data["source_writing_iteration"], 1)
        self.assertEqual(revision.output_data["source_review_iteration"], 1)
        self.assertEqual(revision.output_data["seo_report"], self.report())
        self.assertEqual(revision.output_data["seo_status"], "optimized")
        self.assertIn("checks", revision.output_data["validation"])
        self.assertEqual(revision.output_data["citations"], self.citations)
        self.assertEqual(revision.output_data["further_reading"], self.reading)
        self.assertEqual(revision.output_data["verified_claim_ids"], [self.claim_id])
        self.assertIn("[1]", revision.output_data["article_text"])
        self.assertIn(self.citations[0]["url"], revision.output_data["article_text"])
        self.assertIn(self.reading[0]["url"], revision.output_data["article_text"])
        self.assertEqual(self.seo_revisions().count(), 1)

    def test_uses_latest_writing_and_matching_review(self):
        self.writing()
        self.review(approved=False)
        self.writing(iteration=2)
        self.review(iteration=2)
        payload, writing, review = self.service.build_input(self.job)
        self.assertEqual(writing.iteration, 2)
        self.assertEqual(review.iteration, 2)
        self.assertEqual(payload["article"], self.draft)
        self.respond()
        revision = self.service.optimize_job(self.job)
        self.assertEqual(revision.output_data["source_writing_iteration"], 2)

    def test_rejected_final_review_can_still_enter_seo(self):
        self.writing()
        self.review(approved=False)
        self.respond()
        self.service.optimize_job(self.job)
        self.job.refresh_from_db()
        self.assertEqual(self.job.current_stage, ContentJob.Stage.LLMO)

    def test_passes_explicit_model_and_original_article(self):
        self.writing()
        self.review()
        self.respond()
        self.service.optimize_job(self.job, model="test-seo-model")
        kwargs = self.client.chat.call_args.kwargs
        self.assertEqual(kwargs["model"], "test-seo-model")
        self.assertEqual(kwargs["agent_type"], "seo")
        self.assertEqual(kwargs["response_format"], {"type": "json_object"})
        self.assertEqual(json.loads(kwargs["messages"][1]["content"]), {"article": self.draft})
        self.assertEqual(kwargs["messages"][0]["content"], self.service.load_prompt())

    def test_default_model_is_none(self):
        self.writing()
        self.review()
        self.respond()
        self.service.optimize_job(self.job)
        self.assertIsNone(self.client.chat.call_args.kwargs["model"])

    def test_existing_revision_is_returned_without_second_call(self):
        existing = self.revision(ContentJob.Stage.SEO, {"existing": True})
        self.job.current_stage = ContentJob.Stage.LLMO
        self.job.save()
        self.assertEqual(self.service.optimize_job(self.job).pk, existing.pk)
        self.client.chat.assert_not_called()

    def test_wrong_stage_is_rejected(self):
        self.job.current_stage = ContentJob.Stage.WRITING
        self.job.save()
        with self.assertRaisesRegex(ValueError, "not waiting"):
            self.service.optimize_job(self.job)
        self.client.chat.assert_not_called()

    def test_missing_writing_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Writing revision"):
            self.service.optimize_job(self.job)

    def test_missing_matching_review_is_rejected(self):
        self.writing()
        with self.assertRaisesRegex(ValueError, "Matching article review"):
            self.service.optimize_job(self.job)

    def test_mismatched_latest_iterations_are_rejected(self):
        self.writing()
        self.review()
        self.writing(iteration=2)
        with self.assertRaisesRegex(ValueError, "Matching article review"):
            self.service.optimize_job(self.job)
        self.review(iteration=2)
        self.review(iteration=3)
        with self.assertRaisesRegex(ValueError, "do not match"):
            self.service.optimize_job(self.job)

    def test_invalid_review_decision_is_rejected(self):
        self.writing()
        self.revision(ContentJob.Stage.REVIEWING, {"approved": "yes"})
        with self.assertRaisesRegex(ValueError, "review decision"):
            self.service.optimize_job(self.job)

    def assert_fallback(self, revision, message):
        self.job.refresh_from_db()
        output = revision.output_data
        self.assertEqual(self.job.current_stage, ContentJob.Stage.LLMO)
        self.assertEqual(self.seo_revisions().count(), 1)
        self.assertEqual(output["seo_status"], "fallback")
        self.assertEqual(output["optimized_article"], self.draft)
        self.assertIsNot(output["optimized_article"], self.draft)
        self.assertFalse(output["validation"]["passed"])
        self.assertIsNone(output["validation"]["checks"])
        self.assertTrue(any(message in warning for warning in output["validation"]["warnings"]))
        self.assertIsNone(output["seo_report"]["seo_score"])
        self.assertIsNone(output["seo_report"]["focus_keyword"])
        self.assertIsNone(output["seo_report"]["seo_title"])
        self.assertIsNone(output["seo_report"]["seo_description"])
        self.assertIsNone(output["seo_report"]["slug"])
        self.assertEqual(output["seo_report"]["changes_made"], [])
        self.assertEqual(output["citations"], self.citations)
        self.assertEqual(output["further_reading"], self.reading)
        self.assertEqual(output["verified_claim_ids"], [self.claim_id])
        self.assertIn("[1]", output["article_text"])
        self.client.chat.assert_called_once()

    def test_malformed_json_saves_fallback_and_advances(self):
        self.writing()
        self.review()
        self.respond(raw="{invalid")
        self.assert_fallback(self.service.optimize_job(self.job), "Malformed SEO response")

    def test_llm_exception_saves_fallback_and_advances(self):
        self.writing()
        self.review()
        self.client.chat.side_effect = RuntimeError("API unavailable")
        self.assert_fallback(self.service.optimize_job(self.job), "API unavailable")

    def test_invalid_output_saves_fallback_without_second_call(self):
        self.writing()
        self.review()
        self.respond(raw="[]")
        revision = self.service.optimize_job(self.job)
        self.assert_fallback(revision, "SEO response must be an object")
        self.assertEqual(self.service.optimize_job(self.job).pk, revision.pk)
        self.client.chat.assert_called_once()

    def test_changed_citations_fall_back_to_original(self):
        self.writing()
        self.review()
        result = self.result()
        result["optimized_article"]["blocks"][1]["paragraphs"][0]["citation_numbers"] = [2]
        self.respond(result)
        self.assert_fallback(self.service.optimize_job(self.job), "citation_numbers")

    def test_missing_citations_fall_back_to_original(self):
        self.writing()
        self.review()
        result = self.result()
        del result["optimized_article"]["blocks"][1]["paragraphs"][0]["citation_numbers"]
        self.respond(result)
        self.assert_fallback(self.service.optimize_job(self.job), "citation_numbers")

    def test_invalid_metadata_falls_back_to_original(self):
        self.writing()
        self.review()
        result = self.result()
        result["seo_report"]["seo_score"] = 101
        self.respond(result)
        self.assert_fallback(self.service.optimize_job(self.job), "SEO score")

    def test_invalid_heading_structure_falls_back_to_original(self):
        self.writing()
        self.review()
        result = self.result()
        result["optimized_article"]["blocks"][1]["heading_level"] = 3
        self.respond(result)
        self.assert_fallback(self.service.optimize_job(self.job), "before an H2")

    def test_keyword_quality_failure_is_advisory(self):
        self.writing()
        self.review()
        result = self.result()
        result["seo_report"]["focus_keyword"] = "عبارت غایب"
        result["seo_report"]["secondary_keywords"] = ["کلمه غایب"]
        result["seo_report"]["long_tail_keywords"] = ["عبارت طولانی غایب"]
        self.respond(result)
        revision = self.service.optimize_job(self.job)
        output = revision.output_data
        self.job.refresh_from_db()
        self.assertEqual(self.job.current_stage, ContentJob.Stage.LLMO)
        self.assertEqual(output["seo_status"], "optimized")
        self.assertEqual(output["optimized_article"], result["optimized_article"])
        validation = output["validation"]
        self.assertFalse(validation["passed"])
        self.assertFalse(validation["checks"]["focus_in_title_or_heading"])
        self.assertFalse(validation["checks"]["focus_in_body"])
        self.assertTrue(validation["checks"]["heading_structure_valid"])
        self.assertTrue(validation["checks"]["provenance_preserved"])
        self.assertEqual(len(validation["warnings"]), 4)
        self.client.chat.assert_called_once()

    def test_all_keyword_checks_can_pass(self):
        self.writing()
        self.review()
        result = self.result()
        article = result["optimized_article"]
        article["title"] = "پرسش در مذاکره؛ راهنمای پرسیدن سؤال بهتر"
        article["blocks"][1]["paragraphs"][0]["text"] = (
            "پرسش در مذاکره اهمیت دارد. "
            "پرسش باز می‌تواند اطلاعات بیشتری را آشکار کند."
        )
        result["seo_report"]["long_tail_keywords"] = ["پرسش باز می‌تواند اطلاعات بیشتری را آشکار کند"]
        self.respond(result)
        revision = self.service.optimize_job(self.job)
        validation = revision.output_data["validation"]
        self.assertTrue(validation["passed"], validation["warnings"])
        self.assertEqual(validation["warnings"], [])
        self.assertTrue(validation["checks"]["focus_in_title_or_heading"])
        self.assertTrue(validation["checks"]["focus_in_body"])
        self.assertEqual(validation["checks"]["secondary_keywords_used"], ["پرسش باز"])
        self.assertTrue(validation["checks"]["long_tail_keywords_used"])
        self.assertEqual(revision.output_data["seo_report"]["warnings"], self.report()["warnings"])

    def test_persian_keyword_normalization(self):
        normalize = self.service._normalize_keyword_text
        self.assertEqual(normalize("سؤال‌های مؤثر"), normalize("سؤال های مؤثر"))
        self.assertEqual(normalize("كيك"), normalize("کیک"))
        self.assertEqual(normalize("پُرسش"), normalize("پرسش"))

    def test_invalid_upstream_provenance_still_blocks_seo(self):
        draft = deepcopy(self.draft)
        del draft["blocks"][1]["paragraphs"][0]["citation_numbers"]
        self.writing(draft=draft)
        self.review()
        with self.assertRaisesRegex(ValueError, "citation numbers"):
            self.service.optimize_job(self.job)
        self.client.chat.assert_not_called()
        self.job.refresh_from_db()
        self.assertEqual(self.job.current_stage, ContentJob.Stage.SEO)
        self.assertFalse(self.seo_revisions().exists())

    def test_database_failure_is_not_swallowed(self):
        self.writing()
        self.review()
        self.respond()
        with patch("content_agent.services.seo_service.ContentJobRevision.objects.create",
                   side_effect=RuntimeError("database unavailable")):
            with self.assertRaisesRegex(RuntimeError, "database unavailable"):
                self.service.optimize_job(self.job)
        self.job.refresh_from_db()
        self.assertEqual(self.job.current_stage, ContentJob.Stage.SEO)
        self.assertFalse(self.seo_revisions().exists())

    def test_valid_h2_h3_and_multiple_h2(self):
        article = self.optimized()
        self.assertEqual(self.service.validate_article(article, self.draft), article)
        article["blocks"][2]["heading_level"] = 2
        self.service.validate_article(article, self.draft)

    def test_h3_before_h2_is_rejected(self):
        article = self.optimized()
        article["blocks"][1]["heading_level"] = 3
        with self.assertRaisesRegex(ValueError, "before an H2"):
            self.service.validate_article(article, self.draft)

    def test_invalid_heading_level_is_rejected(self):
        for level in (1, 4, True, "2", None):
            with self.subTest(level=level):
                article = self.optimized()
                article["blocks"][1]["heading_level"] = level
                with self.assertRaisesRegex(ValueError, "H2 or H3"):
                    self.service.validate_article(article, self.draft)

    def test_duplicate_title_or_heading_is_rejected(self):
        article = self.optimized()
        article["blocks"][1]["heading"] = article["title"]
        with self.assertRaisesRegex(ValueError, "repeated"):
            self.service.validate_article(article, self.draft)
        article = self.optimized()
        article["blocks"][2]["heading"] = article["blocks"][1]["heading"]
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.service.validate_article(article, self.draft)

    def test_introduction_and_conclusion_must_be_unheaded(self):
        for index in (0, 3):
            with self.subTest(index=index):
                article = self.optimized()
                article["blocks"][index]["heading"] = "عنوان"
                with self.assertRaisesRegex(ValueError, "unheaded"):
                    self.service.validate_article(article, self.draft)
                article = self.optimized()
                article["blocks"][index]["heading_level"] = 2
                with self.assertRaisesRegex(ValueError, "unheaded"):
                    self.service.validate_article(article, self.draft)

    def test_section_order_and_block_count_are_preserved(self):
        article = self.optimized()
        article["blocks"][0], article["blocks"][1] = article["blocks"][1], article["blocks"][0]
        with self.assertRaisesRegex(ValueError, "section order"):
            self.service.validate_article(article, self.draft)
        article = self.optimized()
        article["blocks"].pop()
        with self.assertRaisesRegex(ValueError, "number and order"):
            self.service.validate_article(article, self.draft)

    def test_paragraph_count_is_preserved(self):
        article = self.optimized()
        article["blocks"][1]["paragraphs"].append(deepcopy(article["blocks"][1]["paragraphs"][0]))
        with self.assertRaisesRegex(ValueError, "paragraph count"):
            self.service.validate_article(article, self.draft)

    def test_claim_ids_kind_and_citation_numbers_are_preserved(self):
        for field, value in (("claim_ids", ["other"]), ("kind", "recommendation"), ("citation_numbers", [2])):
            with self.subTest(field=field):
                article = self.optimized()
                article["blocks"][1]["paragraphs"][0][field] = value
                with self.assertRaisesRegex(ValueError, "changed"):
                    self.service.validate_article(article, self.draft)

    def test_empty_paragraph_is_rejected(self):
        article = self.optimized()
        article["blocks"][1]["paragraphs"][0]["text"] = " "
        with self.assertRaisesRegex(ValueError, "paragraph text"):
            self.service.validate_article(article, self.draft)

    def test_metadata_field_limits(self):
        for field, limit in (("seo_title", 60), ("seo_description", 160), ("focus_keyword", 120)):
            with self.subTest(field=field):
                report = self.report()
                report[field] = "ا" * limit
                self.assertEqual(len(self.service.validate_report(report)[field]), limit)
                report[field] += "ا"
                with self.assertRaisesRegex(ValueError, "exceeds"):
                    self.service.validate_report(report)

    def test_invalid_search_intent_and_score_are_rejected(self):
        report = self.report()
        report["search_intent"] = "unknown"
        with self.assertRaisesRegex(ValueError, "search intent"):
            self.service.validate_report(report)
        for score in (-1, 101, True, 85.5, "85"):
            with self.subTest(score=score):
                report = self.report()
                report["seo_score"] = score
                with self.assertRaisesRegex(ValueError, "SEO score"):
                    self.service.validate_report(report)
        for score in (0, 100):
            report = self.report()
            report["seo_score"] = score
            self.assertEqual(self.service.validate_report(report)["seo_score"], score)

    def test_keyword_lists_and_report_lists_are_validated(self):
        for field in ("secondary_keywords", "long_tail_keywords", "changes_made", "warnings"):
            with self.subTest(field=field):
                report = self.report()
                report[field] = []
                self.assertEqual(self.service.validate_report(report)[field], [])
                report[field] = "invalid"
                with self.assertRaisesRegex(ValueError, "must be a list"):
                    self.service.validate_report(report)
                report[field] = [""]
                with self.assertRaisesRegex(ValueError, "Invalid or empty"):
                    self.service.validate_report(report)

    def test_persian_slug_accepts_digits_and_zwnj(self):
        for slug in ("پرسش-بهتر-در-مذاکره", "سوال-۱۲", "پرسش-نیم‌فاصله"):
            with self.subTest(slug=slug):
                self.assertEqual(self.service._validate_slug(slug), slug)

    def test_invalid_slugs_are_rejected(self):
        for slug in ("-پرسش", "پرسش-", "پرسش--بهتر", "پرسش/بهتر", "پرسش?x=1",
                     "hello-world", "پرسش بهتر", "پرسش-!", "پرسش-abc"):
            with self.subTest(slug=slug):
                with self.assertRaises(ValueError):
                    self.service._validate_slug(slug)

    def test_overlong_slug_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "exceeds"):
            self.service._validate_slug("پ" * 251)

    def test_valid_slug_is_preserved_without_repair_warning(self):
        slug, repaired = self.service._resolve_slug(
            "پرسش-در-مذاکره", "عنوان دیگر"
        )
        self.assertEqual(slug, "پرسش-در-مذاکره")
        self.assertFalse(repaired)
        report = self.service.validate_report(
            self.report(), article_title=self.optimized()["title"]
        )
        self.assertEqual(report, self.report())

    def test_slug_normalizes_arabic_letters_digits_and_punctuation(self):
        slug, repaired = self.service._resolve_slug(
            "  كیفیتِ پرسش در مذاكره، ۱۲ و ٣!  ", "عنوان دیگر"
        )
        self.assertEqual(slug, "کیفیت-پرسش-در-مذاکره-12-و-3")
        self.assertTrue(repaired)
        self.assertEqual(self.service._validate_slug(slug), slug)

    def test_slug_normalizes_repeated_separators_and_zwnj(self):
        slug, repaired = self.service._resolve_slug(
            "--سؤال‌های___مؤثر / در مذاکره--", "عنوان دیگر"
        )
        self.assertEqual(slug, "سؤال-های-مؤثر-در-مذاکره")
        self.assertTrue(repaired)

    def test_unusable_slug_uses_persian_article_title(self):
        for proposed in ("english-slug", "", None, "!!!", "پرسش-abc"):
            with self.subTest(proposed=proposed):
                slug, repaired = self.service._resolve_slug(
                    proposed, "هنر پرسیدن در مذاکره: سؤال‌های مؤثر"
                )
                self.assertEqual(slug, "هنر-پرسیدن-در-مذاکره-سؤال-های-مؤثر")
                self.assertTrue(repaired)

    def test_long_slug_is_shortened_at_word_boundary(self):
        proposed = "-".join(["پرسش"] * 100)
        slug, repaired = self.service._resolve_slug(proposed, "عنوان دیگر")
        self.assertTrue(repaired)
        self.assertLessEqual(len(slug), self.service.META_LIMITS["slug"])
        self.assertEqual(slug.split("-"), ["پرسش"] * len(slug.split("-")))
        self.assertEqual(self.service._validate_slug(slug), slug)

    def test_unusable_slug_and_title_are_rejected(self):
        for proposed, title in (
            ("english-slug", "another english title"),
            ("!!!", "!!!"),
            (None, None),
            ("پرسش-abc", "title 123"),
        ):
            with self.subTest(proposed=proposed, title=title):
                with self.assertRaisesRegex(ValueError, "Cannot derive"):
                    self.service._resolve_slug(proposed, title)

    def test_repaired_slug_keeps_metadata_and_advances_to_llmo(self):
        self.writing()
        self.review()
        result = self.result()
        result["seo_report"]["slug"] = "english-slug"
        self.respond(result)

        revision = self.service.optimize_job(self.job)
        self.job.refresh_from_db()
        output = revision.output_data
        report = output["seo_report"]
        expected = deepcopy(result["seo_report"])
        expected["slug"] = "چگونه-در-مذاکره-پرسش-بهتری-بپرسیم"
        expected["warnings"].append(
            "Slug was normalized or derived from the article title."
        )
        self.assertEqual(report, expected)
        self.assertEqual(output["seo_status"], "optimized")
        self.assertEqual(output["optimized_article"], result["optimized_article"])
        self.assertEqual(output["citations"], self.citations)
        self.assertIn("[1]", output["article_text"])
        self.assertEqual(self.job.current_stage, ContentJob.Stage.LLMO)
        self.client.chat.assert_called_once()

    def test_normalizable_slug_does_not_discard_optimized_article(self):
        self.writing()
        self.review()
        result = self.result()
        result["seo_report"]["slug"] = "  پرسش بهتر در مذاكره! "
        self.respond(result)
        revision = self.service.optimize_job(self.job)
        output = revision.output_data
        self.assertEqual(output["seo_status"], "optimized")
        self.assertEqual(output["seo_report"]["slug"], "پرسش-بهتر-در-مذاکره")
        self.assertEqual(output["optimized_article"], result["optimized_article"])
        self.assertTrue(output["seo_report"]["warnings"][-1].startswith("Slug was normalized"))

    def test_invalid_slug_and_unusable_optimized_title_save_fallback(self):
        self.writing()
        self.review()
        result = self.result()
        result["optimized_article"]["title"] = "English title"
        result["seo_report"]["slug"] = "english-slug"
        self.respond(result)
        revision = self.service.optimize_job(self.job)
        self.assert_fallback(revision, "Cannot derive")
        self.assertEqual(revision.output_data["optimized_article"], self.draft)
        self.client.chat.assert_called_once()

    def test_original_draft_is_not_mutated(self):
        self.writing()
        self.review()
        self.respond()
        before = deepcopy(self.draft)
        self.service.optimize_job(self.job)
        self.assertEqual(self.draft, before)
        self.assertNotIn("heading_level", self.draft["blocks"][1])

    def test_prompt_is_nonempty(self):
        prompt = self.service.load_prompt()
        self.assertIn("optimized_article", prompt)
        self.assertIn("seo_report", prompt)
