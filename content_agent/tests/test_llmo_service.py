import json
from copy import deepcopy
from unittest.mock import Mock, patch

from django.test import TestCase
from django.utils import timezone

from content_agent.models import (
    ContentJob,
    ContentJobRevision,
    SourceAccount,
    SourcePost,
)
from content_agent.services.llmo_service import LLMOService


class LLMOServiceTests(TestCase):
    def setUp(self):
        account = SourceAccount.objects.create(username="test_llmo_service")
        post = SourcePost.objects.create(
            account=account,
            external_id="llmo-test-1",
            content="پرسش در مذاکره",
            url="https://example.com/post",
            published_at=timezone.now(),
        )
        self.job = ContentJob.objects.create(
            source_post=post,
            current_stage=ContentJob.Stage.LLMO,
        )
        self.claim_id = "key_findings:0"
        self.article = {
            "title": "هنر پرسیدن در مذاکره",
            "blocks": [
                {
                    "section": "introduction",
                    "heading": "",
                    "paragraphs": [
                        {
                            "text": "پرسش مناسب به روشن‌شدن موضوع مذاکره کمک می‌کند.",
                            "kind": "source_post",
                            "claim_ids": [],
                            "citation_numbers": [],
                        }
                    ],
                },
                {
                    "section": "body",
                    "heading": "پرسش‌های باز در مذاکره",
                    "heading_level": 2,
                    "paragraphs": [
                        {
                            "text": "پرسش باز می‌تواند اطلاعات بیشتری آشکار کند.",
                            "kind": "verified_claim",
                            "claim_ids": [self.claim_id],
                            "citation_numbers": [1],
                        }
                    ],
                },
                {
                    "section": "conclusion",
                    "heading": "",
                    "paragraphs": [
                        {
                            "text": "پیش از پرسش بعدی، پاسخ طرف مقابل را با دقت بشنوید.",
                            "kind": "recommendation",
                            "claim_ids": [],
                            "citation_numbers": [],
                        }
                    ],
                },
            ],
        }
        self.citations = [
            {
                "number": 1,
                "source_id": "S1",
                "title": "منبع مذاکره",
                "publisher": "ناشر",
                "url": "https://example.com/source",
            }
        ]
        self.further_reading = [
            {
                "source_id": "S2",
                "title": "مطالعه بیشتر",
                "url": "https://example.com/reading",
            }
        ]
        self.seo_report = {
            "seo_title": "هنر پرسیدن در مذاکره",
            "seo_description": "راهنمای پرسیدن سؤال‌های بهتر در مذاکره.",
            "focus_keyword": "پرسش در مذاکره",
            "slug": "هنر-پرسیدن-در-مذاکره",
            "seo_score": 85,
        }
        self.client = Mock()
        self.service = LLMOService(client=self.client)

    def seo_revision(self, output=None):
        data = {
            "optimized_article": deepcopy(self.article),
            "seo_report": deepcopy(self.seo_report),
            "citations": deepcopy(self.citations),
            "further_reading": deepcopy(self.further_reading),
            "verified_claim_ids": [self.claim_id],
        }
        if output is not None:
            data = output
        return ContentJobRevision.objects.create(
            job=self.job,
            stage=ContentJob.Stage.SEO,
            iteration=1,
            output_data=data,
        )

    def optimized_article(self):
        article = deepcopy(self.article)
        article["blocks"][1]["heading"] = "نقش پرسش‌های باز در مذاکره"
        article["blocks"][1]["paragraphs"][0]["text"] = (
            "پرسش باز به طرف مقابل فرصت می‌دهد اطلاعات بیشتری ارائه کند."
        )
        return article

    @staticmethod
    def report():
        return {
            "llmo_score": 88,
            "direct_answer": "پرسش‌های روشن و مرتبط به پیشبرد گفت‌وگوی مذاکره کمک می‌کنند.",
            "key_entities": ["مذاکره", "پرسش باز"],
            "key_definitions": [
                {
                    "term": "پرسش باز",
                    "definition": "پرسشی که پاسخ آن به توضیح بیشتر نیاز دارد.",
                }
            ],
            "extractable_sections": [
                {
                    "heading": "نقش پرسش‌های باز در مذاکره",
                    "reason": "این بخش یک روش مشخص را با توضیح مستقل بیان می‌کند.",
                }
            ],
            "identified_gaps": ["عنوان بخش می‌توانست دقیق‌تر باشد."],
            "applied_changes": [
                {
                    "location": "بخش دوم، عنوان",
                    "change": "عنوان برای بیان دقیق‌تر موضوع بخش روشن‌تر شد.",
                }
            ],
            "no_change_reason": None,
            "optimization_suggestions": ["برای افزودن مثال واقعی، منبع معتبر لازم است."],
            "warnings": ["شواهد مقاله برای تعمیم نتایج محدود است."],
        }

    def response(self, value=None, raw=None):
        content = raw if raw is not None else json.dumps(
            {
                "optimized_article": self.optimized_article(),
                "llmo_report": self.report(),
            } if value is None else value,
            ensure_ascii=False,
        )
        response = Mock(choices=[Mock(message=Mock(content=content))])
        self.client.chat.return_value = response
        return response

    def llmo_revisions(self):
        return self.job.revisions.filter(stage=ContentJob.Stage.LLMO)

    def test_build_input_reads_seo_revision_and_preserves_context(self):
        seo = self.seo_revision()
        payload, revision = self.service.build_input(self.job)
        self.assertEqual(revision.pk, seo.pk)
        self.assertEqual(payload["article"], self.article)
        self.assertEqual(payload["citations"], self.citations)
        self.assertEqual(payload["further_reading"], self.further_reading)
        self.assertEqual(payload["verified_claim_ids"], [self.claim_id])

    def test_build_input_returns_deep_copies(self):
        self.seo_revision()
        payload, _ = self.service.build_input(self.job)
        payload["article"]["blocks"][0]["paragraphs"][0]["text"] = "تغییر"
        self.assertNotEqual(
            self._seo_article()["blocks"][0]["paragraphs"][0]["text"], "تغییر"
        )

    def _seo_article(self):
        return self.job.revisions.get(stage=ContentJob.Stage.SEO).output_data[
            "optimized_article"
        ]

    def test_build_input_requires_seo_revision(self):
        with self.assertRaisesMessage(ValueError, "SEO revision is missing"):
            self.service.build_input(self.job)

    def test_build_input_rejects_missing_citations(self):
        output = {
            "optimized_article": deepcopy(self.article),
            "seo_report": deepcopy(self.seo_report),
            "further_reading": [],
            "verified_claim_ids": [self.claim_id],
        }
        self.seo_revision(output)
        with self.assertRaisesMessage(ValueError, "SEO references are invalid"):
            self.service.build_input(self.job)

    def test_build_input_rejects_duplicate_verified_claim_ids(self):
        output = {
            "optimized_article": deepcopy(self.article),
            "seo_report": deepcopy(self.seo_report),
            "citations": [],
            "further_reading": [],
            "verified_claim_ids": [self.claim_id, self.claim_id],
        }
        self.seo_revision(output)
        with self.assertRaisesMessage(ValueError, "SEO verified claim IDs are invalid"):
            self.service.build_input(self.job)

    def test_build_input_rejects_invalid_paragraph_provenance(self):
        article = deepcopy(self.article)
        article["blocks"][1]["paragraphs"][0]["citation_numbers"] = ["1"]
        output = {
            "optimized_article": article,
            "seo_report": deepcopy(self.seo_report),
            "citations": [],
            "further_reading": [],
            "verified_claim_ids": [self.claim_id],
        }
        self.seo_revision(output)
        with self.assertRaisesMessage(ValueError, "citation numbers are invalid"):
            self.service.build_input(self.job)

    def test_validate_article_allows_body_heading_clarity_edit(self):
        result = self.service.validate_article(
            self.optimized_article(), self.article
        )
        self.assertEqual(
            result["blocks"][1]["heading"], "نقش پرسش‌های باز در مذاکره"
        )

    def test_validate_article_rejects_title_change(self):
        article = self.optimized_article()
        article["title"] = "عنوان جدید"
        with self.assertRaisesMessage(ValueError, "preserve the SEO-approved article title"):
            self.service.validate_article(article, self.article)

    def test_validate_article_rejects_section_order_change(self):
        article = self.optimized_article()
        article["blocks"][0], article["blocks"][1] = (
            article["blocks"][1], article["blocks"][0]
        )
        with self.assertRaisesMessage(ValueError, "changed section"):
            self.service.validate_article(article, self.article)

    def test_validate_article_rejects_paragraph_count_change(self):
        article = self.optimized_article()
        article["blocks"][1]["paragraphs"].append(
            deepcopy(article["blocks"][1]["paragraphs"][0])
        )
        with self.assertRaisesMessage(ValueError, "paragraph count"):
            self.service.validate_article(article, self.article)

    def test_validate_article_rejects_claim_id_change(self):
        article = self.optimized_article()
        article["blocks"][1]["paragraphs"][0]["claim_ids"] = []
        with self.assertRaisesMessage(ValueError, "changed claim_ids"):
            self.service.validate_article(article, self.article)

    def test_validate_article_rejects_citation_number_change(self):
        article = self.optimized_article()
        article["blocks"][1]["paragraphs"][0]["citation_numbers"] = []
        with self.assertRaisesMessage(ValueError, "changed citation_numbers"):
            self.service.validate_article(article, self.article)

    def test_validate_article_rejects_heading_level_change(self):
        article = self.optimized_article()
        article["blocks"][1]["heading_level"] = 3
        with self.assertRaisesMessage(ValueError, "changed heading_level"):
            self.service.validate_article(article, self.article)

    def test_validate_article_rejects_heading_on_introduction(self):
        article = self.optimized_article()
        article["blocks"][0]["heading"] = "مقدمه"
        with self.assertRaisesMessage(ValueError, "keep introduction unheaded"):
            self.service.validate_article(article, self.article)

    def test_validate_report_accepts_grounded_report(self):
        article = self.optimized_article()
        clean = self.service.validate_report(
            self.report(), article, original_article=self.article
        )
        self.assertEqual(clean["llmo_score"], 88)
        self.assertEqual(clean["key_entities"], ["مذاکره", "پرسش باز"])

    def test_validate_report_rejects_invalid_score(self):
        report = self.report()
        report["llmo_score"] = True
        with self.assertRaisesMessage(ValueError, "integer from 0 to 100"):
            self.service.validate_report(
                report, self.optimized_article(), original_article=self.article
            )

    def test_validate_report_rejects_heading_not_in_article(self):
        report = self.report()
        report["extractable_sections"][0]["heading"] = "بخش ساختگی"
        with self.assertRaisesMessage(ValueError, "heading not in the article"):
            self.service.validate_report(
                report, self.optimized_article(), original_article=self.article
            )

    def test_validate_report_rejects_empty_direct_answer(self):
        report = self.report()
        report["direct_answer"] = " "
        with self.assertRaisesMessage(ValueError, "direct_answer"):
            self.service.validate_report(
                report, self.optimized_article(), original_article=self.article
            )

    def unchanged_report(self):
        report = self.report()
        report["extractable_sections"][0]["heading"] = self.article["blocks"][1]["heading"]
        report["identified_gaps"] = []
        report["applied_changes"] = []
        report["no_change_reason"] = (
            "مقاله از ابتدا پاسخ محوری، اصطلاحات اصلی و ساختار بخش‌های روشنی دارد؛ "
            "تغییر متنی معناداری لازم نبود."
        )
        return report

    def test_validate_report_accepts_unchanged_article_with_reason(self):
        clean = self.service.validate_report(
            self.unchanged_report(),
            self.article,
            original_article=self.article,
        )
        self.assertEqual(clean["applied_changes"], [])
        self.assertTrue(clean["no_change_reason"])

    def test_validate_report_rejects_unchanged_article_without_reason(self):
        report = self.unchanged_report()
        report["no_change_reason"] = None
        with self.assertRaisesMessage(ValueError, "no_change_reason"):
            self.service.validate_report(
                report, self.article, original_article=self.article
            )

    def test_validate_report_rejects_unreported_article_change(self):
        report = self.unchanged_report()
        # The article heading changes in optimized_article; remove extractable
        # section references so this test isolates the applied_changes contract.
        report["extractable_sections"] = []
        report["applied_changes"] = []
        with self.assertRaisesMessage(ValueError, "applied_changes must describe"):
            self.service.validate_report(
                report, self.optimized_article(), original_article=self.article
            )

    def test_validate_report_rejects_false_no_change_reason_when_changed(self):
        report = self.report()
        report["no_change_reason"] = "نیازی به تغییر نبود."
        with self.assertRaisesMessage(ValueError, "no_change_reason must be null"):
            self.service.validate_report(
                report, self.optimized_article(), original_article=self.article
            )

    def test_generate_passes_llmo_agent_and_requested_model(self):
        self.seo_revision()
        self.response()
        with patch.object(LLMOService, "load_prompt", return_value="LLMO prompt"):
            result = self.service.generate({"article": self.article}, model="llmo-test-model")
        self.assertIn("optimized_article", result)
        kwargs = self.client.chat.call_args.kwargs
        self.assertEqual(kwargs["agent_type"], "llmo")
        self.assertEqual(kwargs["model"], "llmo-test-model")
        self.assertEqual(kwargs["response_format"], {"type": "json_object"})

    def test_generate_rejects_malformed_json(self):
        self.response(raw="{not-json")
        with patch.object(LLMOService, "load_prompt", return_value="prompt"):
            with self.assertRaisesMessage(ValueError, "Malformed LLMO response"):
                self.service.generate({"article": self.article})

    def test_optimize_job_saves_optimized_revision_and_moves_to_banner(self):
        seo = self.seo_revision()
        self.response()
        with patch(
            "content_agent.services.llmo_service.CitationService.build_article_text",
            return_value="Rendered LLMO article",
        ) as render:
            revision = self.service.optimize_job(self.job, model="model-x")

        self.job.refresh_from_db()
        self.assertEqual(revision.stage, ContentJob.Stage.LLMO)
        self.assertEqual(revision.iteration, 1)
        self.assertEqual(revision.output_data["llmo_status"], "optimized")
        self.assertEqual(revision.output_data["llmo_report"]["llmo_score"], 88)
        self.assertTrue(revision.output_data["article_changed"])
        self.assertTrue(revision.output_data["validation"]["article_changed"])
        self.assertEqual(revision.output_data["article_text"], "Rendered LLMO article")
        self.assertEqual(revision.output_data["source_seo_iteration"], seo.iteration)
        self.assertEqual(self.job.current_stage, ContentJob.Stage.BANNER)
        self.assertEqual(self.job.status, ContentJob.Status.PENDING)
        render.assert_called_once()

    def test_optimize_job_preserves_citations_and_further_reading(self):
        self.seo_revision()
        self.response()
        with patch(
            "content_agent.services.llmo_service.CitationService.build_article_text",
            return_value="Article with references",
        ):
            revision = self.service.optimize_job(self.job)
        self.assertEqual(revision.output_data["citations"], self.citations)
        self.assertEqual(revision.output_data["further_reading"], self.further_reading)
        self.assertEqual(
            revision.output_data["optimized_article"]["blocks"][1]["paragraphs"][0]["citation_numbers"],
            [1],
        )

    def test_optimize_job_accepts_unchanged_article_and_records_reason(self):
        self.seo_revision()
        self.response({
            "optimized_article": deepcopy(self.article),
            "llmo_report": self.unchanged_report(),
        })
        with patch(
            "content_agent.services.llmo_service.CitationService.build_article_text",
            return_value="Original SEO article",
        ):
            revision = self.service.optimize_job(self.job)

        self.assertEqual(revision.output_data["llmo_status"], "optimized")
        self.assertFalse(revision.output_data["article_changed"])
        self.assertFalse(revision.output_data["validation"]["article_changed"])
        self.assertEqual(revision.output_data["optimized_article"], self.article)
        self.assertTrue(revision.output_data["llmo_report"]["no_change_reason"])
        self.assertEqual(revision.output_data["llmo_report"]["applied_changes"], [])

    def test_optimize_job_falls_back_when_model_returns_invalid_article(self):
        self.seo_revision()
        bad = self.optimized_article()
        bad["blocks"][1]["paragraphs"][0]["citation_numbers"] = []
        self.response({
            "optimized_article": bad,
            "llmo_report": self.report(),
        })
        with patch(
            "content_agent.services.llmo_service.CitationService.build_article_text",
            return_value="Original SEO article",
        ):
            revision = self.service.optimize_job(self.job)
        self.job.refresh_from_db()
        self.assertEqual(revision.output_data["llmo_status"], "fallback")
        self.assertEqual(revision.output_data["optimized_article"], self.article)
        self.assertFalse(revision.output_data["validation"]["passed"])
        self.assertIn("citation_numbers", revision.output_data["validation"]["warnings"][0])
        self.assertEqual(self.job.current_stage, ContentJob.Stage.BANNER)

    def test_optimize_job_falls_back_when_api_raises(self):
        self.seo_revision()
        self.client.chat.side_effect = RuntimeError("API unavailable")
        with patch(
            "content_agent.services.llmo_service.CitationService.build_article_text",
            return_value="Original SEO article",
        ):
            revision = self.service.optimize_job(self.job)
        self.job.refresh_from_db()
        self.assertEqual(revision.output_data["llmo_status"], "fallback")
        self.assertEqual(revision.output_data["optimized_article"], self.article)
        self.assertIn("API unavailable", revision.output_data["validation"]["warnings"][0])
        self.assertEqual(self.job.current_stage, ContentJob.Stage.BANNER)

    def test_optimize_job_falls_back_when_report_is_invalid(self):
        self.seo_revision()
        bad_report = self.report()
        bad_report["llmo_score"] = "88"
        self.response({
            "optimized_article": self.optimized_article(),
            "llmo_report": bad_report,
        })
        with patch(
            "content_agent.services.llmo_service.CitationService.build_article_text",
            return_value="Original SEO article",
        ):
            revision = self.service.optimize_job(self.job)
        self.assertEqual(revision.output_data["llmo_status"], "fallback")
        self.assertEqual(revision.output_data["optimized_article"], self.article)

    def test_optimize_job_idempotently_returns_existing_revision(self):
        existing = ContentJobRevision.objects.create(
            job=self.job,
            stage=ContentJob.Stage.LLMO,
            iteration=1,
            output_data={"llmo_status": "optimized"},
        )
        result = self.service.optimize_job(self.job)
        self.assertEqual(result.pk, existing.pk)
        self.client.chat.assert_not_called()

    def test_optimize_job_rejects_wrong_stage(self):
        self.job.current_stage = ContentJob.Stage.SEO
        self.job.save(update_fields=["current_stage"])
        with self.assertRaisesMessage(ValueError, "not waiting for LLMO"):
            self.service.optimize_job(self.job)

    def test_optimize_job_input_error_does_not_create_revision_or_advance(self):
        with self.assertRaisesMessage(ValueError, "SEO revision is missing"):
            self.service.optimize_job(self.job)
        self.job.refresh_from_db()
        self.assertFalse(self.llmo_revisions().exists())
        self.assertEqual(self.job.current_stage, ContentJob.Stage.LLMO)

    def test_retry_first_attempt_succeeds_without_second_call(self):
        self.seo_revision()
        self.response()
        with patch(
            "content_agent.services.llmo_service.CitationService.build_article_text",
            return_value="Rendered article",
        ):
            revision = self.service.optimize_job(self.job)
        self.assertEqual(self.client.chat.call_count, 1)
        self.assertEqual(revision.output_data["validation"]["attempts"], 1)
        self.assertEqual(revision.output_data["llmo_status"], "optimized")
        self.assertEqual(self.llmo_revisions().count(), 1)

    def test_retry_invalid_first_response_then_valid_second_response(self):
        self.seo_revision()
        invalid = self.optimized_article()
        invalid["blocks"][1]["paragraphs"][0]["citation_numbers"] = []
        valid_response = self.response()
        invalid_response = self.response({
            "optimized_article": invalid,
            "llmo_report": self.report(),
        })
        self.client.chat.side_effect = [invalid_response, valid_response]
        with patch(
            "content_agent.services.llmo_service.CitationService.build_article_text",
            return_value="Rendered article",
        ):
            revision = self.service.optimize_job(self.job)
        self.job.refresh_from_db()
        self.assertEqual(self.client.chat.call_count, 2)
        self.assertEqual(revision.output_data["validation"]["attempts"], 2)
        self.assertTrue(revision.output_data["validation"]["passed"])
        self.assertEqual(revision.output_data["llmo_status"], "optimized")
        self.assertEqual(revision.output_data["optimized_article"], self.optimized_article())
        self.assertEqual(self.llmo_revisions().count(), 1)
        self.assertEqual(self.job.current_stage, ContentJob.Stage.BANNER)

    def test_retry_both_attempts_fail_and_preserve_original(self):
        self.seo_revision()
        self.client.chat.side_effect = [RuntimeError("first failure"), RuntimeError("second failure")]
        with patch(
            "content_agent.services.llmo_service.CitationService.build_article_text",
            return_value="Original SEO article",
        ):
            revision = self.service.optimize_job(self.job)
        self.job.refresh_from_db()
        self.assertEqual(self.client.chat.call_count, 2)
        self.assertEqual(revision.output_data["validation"]["attempts"], 2)
        self.assertFalse(revision.output_data["validation"]["passed"])
        self.assertIn("second failure", revision.output_data["validation"]["warnings"][0])
        self.assertEqual(revision.output_data["llmo_status"], "fallback")
        self.assertFalse(revision.output_data["article_changed"])
        self.assertEqual(revision.output_data["optimized_article"], self.article)
        self.assertEqual(self.llmo_revisions().count(), 1)
        self.assertEqual(self.job.current_stage, ContentJob.Stage.BANNER)
