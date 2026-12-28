from copy import deepcopy
from unittest.mock import Mock

from django.test import TestCase
from django.utils import timezone

from content_agent.models import (
    ContentAnalysis, ContentJob, ContentJobRevision, SourceAccount, SourcePost,
)
from content_agent.services.writer import Writer


class WriterTests(TestCase):
    def setUp(self):
        account = SourceAccount.objects.create(username="test_writer")
        post = SourcePost.objects.create(
            account=account, external_id="writer-test-1",
            content="سوال بهتر در مذاکره", url="https://example.com/post",
            published_at=timezone.now(),
        )
        ContentAnalysis.objects.create(
            source_post=post, status=ContentAnalysis.Status.COMPLETED,
            decision=ContentAnalysis.Decision.RESEARCH, topic="مذاکره",
        )
        self.job = ContentJob.objects.create(
            source_post=post, current_stage=ContentJob.Stage.WRITING,
        )
        self.claim_id = "key_findings:0"
        self.report = {
            "key_findings": [{
                "finding": "سوال باز اطلاعات بیشتری می‌دهد",
                "evidence": "در متن منبع توضیح داده شده است",
                "source_ids": ["S1"],
            }],
            "practical_applications": [],
            "sources": [
                {"id": "S1", "title": "منبع تاییدشده", "publisher": "ناشر"},
                {"id": "S2", "title": "مطالعه بیشتر", "publisher": "ناشر دیگر"},
            ],
        }
        self.verification = {
            "verified_claim_ids": [self.claim_id],
            "sources": [{
                "source_id": "S1",
                "claims": [{
                    "claim_id": self.claim_id, "verdict": "supported",
                    "evidence_quote": "open questions",
                }],
            }],
            "citation_sources": [{"source_id": "S1", "url": "https://example.com/verified"}],
            "further_reading": [],
            "unverified_sources": [{"source_id": "S2", "url": "https://example.com/reading"}],
        }
        self.revision(ContentJob.Stage.RESEARCHING, {"report": self.report})
        self.revision(ContentJob.Stage.VERIFYING_SOURCES, self.verification)
        self.draft = {
            "title": "چطور بهتر سوال بپرسیم؟",
            "blocks": [
                {"section": "introduction", "heading": "", "paragraphs": [
                    {"text": "آیا تا به حال مذاکره کرده‌اید؟", "kind": "source_post", "claim_ids": []},
                ]},
                {"section": "body", "heading": "هنر پرسیدن", "paragraphs": [
                    {"text": "سوال باز اطلاعات بیشتری می‌دهد.", "kind": "verified_claim", "claim_ids": [self.claim_id]},
                    {"text": "در یک مثال فرضی می‌توان این روش را تمرین کرد.", "kind": "hypothetical", "claim_ids": []},
                ]},
                {"section": "conclusion", "heading": "", "paragraphs": [
                    {"text": "سوال بعدی را با دقت انتخاب کنید.", "kind": "recommendation", "claim_ids": []},
                ]},
            ],
        }
        self.writer = Writer(client=Mock())

    def revision(self, stage, output, iteration=1):
        return ContentJobRevision.objects.create(
            job=self.job, stage=stage, iteration=iteration, output_data=output,
        )

    def assert_invalid(self, draft):
        with self.assertRaises(ValueError):
            self.writer.validate_draft(draft, {self.claim_id})

    def test_valid_draft(self):
        self.assertEqual(self.writer.validate_draft(self.draft, {self.claim_id}), {self.claim_id})

    def test_missing_introduction(self):
        draft = deepcopy(self.draft)
        draft["blocks"].pop(0)
        self.assert_invalid(draft)

    def test_body_requires_two_paragraphs(self):
        draft = deepcopy(self.draft)
        draft["blocks"][1]["paragraphs"].pop()
        self.assert_invalid(draft)

    def test_introduction_and_conclusion_must_be_unheaded(self):
        for index in (0, 2):
            with self.subTest(index=index):
                draft = deepcopy(self.draft)
                draft["blocks"][index]["heading"] = "عنوان نامناسب"
                self.assert_invalid(draft)

    def test_unknown_claim_is_rejected(self):
        draft = deepcopy(self.draft)
        draft["blocks"][1]["paragraphs"][0]["claim_ids"] = ["fake:0"]
        self.assert_invalid(draft)

    def test_verified_claim_requires_claim_ids(self):
        draft = deepcopy(self.draft)
        draft["blocks"][1]["paragraphs"][0]["claim_ids"] = []
        self.assert_invalid(draft)

    def test_article_without_verified_claim_is_rejected(self):
        draft = deepcopy(self.draft)
        draft["blocks"][1]["paragraphs"][0] = {
            "text": "تحلیل مستقل", "kind": "analysis", "claim_ids": [],
        }
        self.assert_invalid(draft)

    def test_unverified_source_is_not_citation_or_model_evidence(self):
        payload, citations, reading = self.writer.build_input(self.job)
        self.assertEqual(set(citations), {"S1"})
        self.assertEqual(reading, [])
        self.assertNotIn("unverified_sources", payload)
        self.assertEqual(payload["verified_claims"][0]["claim_id"], self.claim_id)

    def test_successful_write_saves_and_advances(self):
        self.writer.generate = Mock(return_value=self.draft)
        revision = self.writer.write_job(self.job)
        self.job.refresh_from_db()
        self.assertEqual(self.job.current_stage, ContentJob.Stage.REVIEWING)
        saved_draft = revision.output_data["draft"]
        for original_block, saved_block in zip(self.draft["blocks"], saved_draft["blocks"], strict=True):
            for original, saved in zip(original_block["paragraphs"], saved_block["paragraphs"], strict=True):
                expected_numbers = [1] if original["claim_ids"] else []
                self.assertEqual(saved, {**original, "citation_numbers": expected_numbers})
        self.assertEqual([s["source_id"] for s in revision.output_data["citations"]], ["S1"])
        self.assertEqual(revision.output_data["citations"][0]["number"], 1)
        self.assertEqual(revision.output_data["further_reading"], [])
        article_text = revision.output_data["article_text"]
        self.assertIn("سوال باز اطلاعات بیشتری می‌دهد. [1]", article_text)
        self.assertIn("[1] منبع تاییدشده", article_text)
        self.assertIn("https://example.com/verified", article_text)
        self.assertNotIn("https://example.com/reading", article_text)
        self.assertNotIn("مطالعه بیشتر", article_text)
        self.assertNotIn("citation_numbers", self.draft["blocks"][1]["paragraphs"][0])

    def test_same_claim_in_multiple_paragraphs_reuses_citation_number(self):
        draft = deepcopy(self.draft)
        draft["blocks"][1]["paragraphs"][1] = {
            "text": "سوال باز را تمرین کنید.", "kind": "verified_claim",
            "claim_ids": [self.claim_id],
        }
        self.writer.generate = Mock(return_value=draft)
        output = self.writer.write_job(self.job).output_data
        paragraphs = output["draft"]["blocks"][1]["paragraphs"]
        self.assertEqual([p["citation_numbers"] for p in paragraphs], [[1], [1]])
        self.assertEqual(len(output["citations"]), 1)
        self.assertIn("سوال باز را تمرین کنید. [1]", output["article_text"])

    def test_invalid_write_does_not_save_or_advance(self):
        draft = deepcopy(self.draft)
        draft["blocks"].pop(0)
        self.writer.generate = Mock(return_value=draft)
        with self.assertRaises(ValueError):
            self.writer.write_job(self.job)
        self.job.refresh_from_db()
        self.assertEqual(self.job.current_stage, ContentJob.Stage.WRITING)
        self.assertFalse(self.job.revisions.filter(stage=ContentJob.Stage.WRITING).exists())

    def test_repeat_does_not_create_duplicate(self):
        self.writer.generate = Mock(return_value=self.draft)
        first = self.writer.write_job(self.job)
        second = self.writer.write_job(self.job)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(self.writer.generate.call_count, 1)
        self.assertEqual(self.job.revisions.filter(stage=ContentJob.Stage.WRITING).count(), 1)

    def prepare_revision(self, approved=False, iteration=1):
        self.writer.generate = Mock(return_value=deepcopy(self.draft))
        writing = self.writer.write_job(self.job)
        review = self.revision(ContentJob.Stage.REVIEWING, {
            "score": 70 if not approved else 90,
            "approved": approved,
            "summary": "مقاله نیاز به اصلاح دارد.",
            "issues": [{
                "category": "writing", "severity": "major",
                "location": "body:0", "feedback": "مثال را واضح‌تر توضیح بده.",
            }],
        }, iteration=iteration)
        self.writer.generate.reset_mock()
        return writing, review

    def test_revision_saves_second_iteration_and_passes_review(self):
        first, review = self.prepare_revision()
        revised = deepcopy(self.draft)
        revised["blocks"][1]["paragraphs"][1]["text"] = "در یک مثال فرضی، تمرین کنید."
        self.writer.generate.return_value = revised
        result = self.writer.revise_job(self.job, iteration=2, model="revision-model")
        self.job.refresh_from_db()
        self.assertEqual(result.iteration, 2)
        self.assertEqual(result.output_data["draft"]["blocks"][1]["paragraphs"][1]["text"], "در یک مثال فرضی، تمرین کنید.")
        self.assertEqual(self.job.current_stage, ContentJob.Stage.REVIEWING)
        payload = self.writer.generate.call_args.args[0]
        self.assertEqual(payload["article_review"]["score"], 70)
        self.assertEqual(payload["article_review"]["issues"], review.output_data["issues"])
        self.assertEqual(payload["previous_draft"]["title"], first.output_data["draft"]["title"])
        self.assertNotIn("citation_numbers", payload["previous_draft"]["blocks"][1]["paragraphs"][0])
        self.assertEqual(payload["verified_claims"][0]["claim_id"], self.claim_id)
        self.assertEqual(self.writer.generate.call_args.kwargs, {"model": "revision-model", "revision": True})

    def test_revision_rebuilds_citations(self):
        self.prepare_revision()
        result = self.writer.revise_job(self.job, iteration=2)
        self.assertEqual(result.output_data["citations"][0]["source_id"], "S1")
        self.assertEqual(result.output_data["citations"][0]["number"], 1)
        self.assertEqual(result.output_data["draft"]["blocks"][1]["paragraphs"][0]["citation_numbers"], [1])
        self.assertEqual(result.output_data["further_reading"], [])
        self.assertIn("[1]", result.output_data["article_text"])

    def test_revision_is_idempotent(self):
        self.prepare_revision()
        first = self.writer.revise_job(self.job, iteration=2)
        second = self.writer.revise_job(self.job, iteration=2)
        self.assertEqual(first.pk, second.pk)
        self.writer.generate.assert_called_once()
        self.assertEqual(self.job.revisions.filter(stage=ContentJob.Stage.WRITING, iteration=2).count(), 1)

    def test_approved_review_blocks_revision(self):
        self.prepare_revision(approved=True)
        with self.assertRaisesMessage(ValueError, "approved article"):
            self.writer.revise_job(self.job, iteration=2)
        self.writer.generate.assert_not_called()
        self.assertFalse(self.job.revisions.filter(stage=ContentJob.Stage.WRITING, iteration=2).exists())

    def test_missing_review_blocks_revision(self):
        self.writer.generate = Mock(return_value=deepcopy(self.draft))
        self.writer.write_job(self.job)
        self.writer.generate.reset_mock()
        with self.assertRaisesMessage(ValueError, "Previous writing and review"):
            self.writer.revise_job(self.job, iteration=2)
        self.writer.generate.assert_not_called()

    def test_invalid_revision_iteration(self):
        self.prepare_revision()
        for iteration in (0, 1, -1, True, 2.5, "2", None):
            with self.subTest(iteration=iteration):
                with self.assertRaises(ValueError):
                    self.writer.revise_job(self.job, iteration=iteration)
        self.writer.generate.assert_not_called()

    def test_wrong_stage_blocks_revision(self):
        self.prepare_revision()
        self.job.current_stage = ContentJob.Stage.VERIFYING_SOURCES
        self.job.save(update_fields=["current_stage"])
        with self.assertRaisesMessage(ValueError, "not waiting"):
            self.writer.revise_job(self.job, iteration=2)
        self.writer.generate.assert_not_called()

    def test_invalid_revised_draft_does_not_save(self):
        self.prepare_revision()
        invalid = deepcopy(self.draft)
        invalid["blocks"][1]["paragraphs"][0]["claim_ids"] = ["unknown:0"]
        self.writer.generate.return_value = invalid
        with self.assertRaises(ValueError):
            self.writer.revise_job(self.job, iteration=2)
        self.assertFalse(self.job.revisions.filter(stage=ContentJob.Stage.WRITING, iteration=2).exists())

    def test_generation_failure_can_be_retried(self):
        self.prepare_revision()
        self.writer.generate.side_effect = [RuntimeError("LLM unavailable"), deepcopy(self.draft)]
        with self.assertRaises(RuntimeError):
            self.writer.revise_job(self.job, iteration=2)
        self.assertFalse(self.job.revisions.filter(stage=ContentJob.Stage.WRITING, iteration=2).exists())
        result = self.writer.revise_job(self.job, iteration=2)
        self.assertEqual(result.iteration, 2)

    def test_third_iteration_uses_second_review(self):
        self.prepare_revision()
        second = self.writer.revise_job(self.job, iteration=2)
        self.revision(ContentJob.Stage.REVIEWING, {
            "score": 75, "approved": False, "summary": "جمع‌بندی بهتر شود.",
            "issues": [],
        }, iteration=2)
        self.writer.generate.reset_mock()
        third = self.writer.revise_job(self.job, iteration=3)
        self.assertEqual(third.iteration, 3)
        payload = self.writer.generate.call_args.args[0]
        self.assertEqual(payload["article_review"]["score"], 75)
        self.assertEqual(payload["previous_draft"]["title"], second.output_data["draft"]["title"])

    def test_initial_writer_accepts_explicit_model(self):
        self.writer.generate = Mock(return_value=deepcopy(self.draft))
        self.writer.write_job(self.job, model="initial-model")
        self.assertEqual(self.writer.generate.call_args.kwargs, {"model": "initial-model"})

    def test_revision_rejects_unverified_source_as_evidence(self):
        self.prepare_revision()
        invalid = deepcopy(self.draft)
        invalid["blocks"][1]["paragraphs"][0]["claim_ids"] = ["S2"]
        self.writer.generate.return_value = invalid
        with self.assertRaises(ValueError):
            self.writer.revise_job(self.job, iteration=2)
        self.assertFalse(self.job.revisions.filter(stage=ContentJob.Stage.WRITING, iteration=2).exists())
