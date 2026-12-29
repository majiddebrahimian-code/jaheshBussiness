
from unittest.mock import Mock, patch
from django.test import TestCase, override_settings
from django.utils import timezone

from content_agent.models import (
    ContentAnalysis, ContentJob, ContentJobRevision, SourceAccount, SourcePost,
)
from content_agent.services.content_orchestrator import ContentOrchestrator


@override_settings(CONTENT_ARTICLE_REVIEW_MAX_ROUNDS=2)
class ContentOrchestratorTests(TestCase):
    def setUp(self):
        self.account = SourceAccount.objects.create(username="testaccount")
        self.job = self.make_job()
        self.orchestrator = ContentOrchestrator()
        self.writer_p = patch("content_agent.services.content_orchestrator.Writer")
        self.reviewer_p = patch("content_agent.services.content_orchestrator.ArticleReviewer")
        self.writer = self.writer_p.start().return_value
        self.reviewer = self.reviewer_p.start().return_value
        self.addCleanup(self.writer_p.stop)
        self.addCleanup(self.reviewer_p.stop)
        self.writer.write_job.side_effect = self.write
        self.writer.revise_job.side_effect = self.revise
        self.reviewer.review_job.side_effect = self.review
        self.decisions = {}
        self.calls = []

    def make_job(self, stage=None, status=None, account=None, decision=None):
        account = account or self.account
        post = SourcePost.objects.create(
            account=account, external_id=f"post-{SourcePost.objects.count()+1}",
            content="test", url="https://example.com/post",
            published_at=timezone.now(),
        )
        if decision:
            ContentAnalysis.objects.create(
                source_post=post, status=ContentAnalysis.Status.COMPLETED,
                decision=decision,
            )
        return ContentJob.objects.create(
            source_post=post, current_stage=stage or ContentJob.Stage.WRITING,
            status=status or ContentJob.Status.PENDING,
        )

    def save_revision(self, job, stage, iteration, output):
        return ContentJobRevision.objects.create(
            job=job, stage=stage, iteration=iteration, output_data=output,
        )

    def write(self, job, model=None):
        self.calls.append(("write", 1, model))
        existing = self.orchestrator._article_revision(job, ContentJob.Stage.WRITING, 1)
        if existing:
            return existing
        rev = self.save_revision(job, ContentJob.Stage.WRITING, 1, {"draft": "v1"})
        job.current_stage = ContentJob.Stage.REVIEWING
        job.save(update_fields=["current_stage"])
        return rev

    def revise(self, job, iteration, model=None):
        self.calls.append(("revise", iteration, model))
        return self.save_revision(
            job, ContentJob.Stage.WRITING, iteration, {"draft": f"v{iteration}"}
        )

    def review(self, job, iteration=1, model=None):
        self.calls.append(("review", iteration, model))
        return self.save_revision(
            job, ContentJob.Stage.REVIEWING, iteration,
            {"approved": self.decisions.get(iteration, False), "score": 70},
        )

    def assert_state(self, stage, status=ContentJob.Status.PENDING, error=None):
        self.job.refresh_from_db()
        self.assertEqual(self.job.current_stage, stage)
        self.assertEqual(self.job.status, status)
        if error is not None:
            self.assertIn(error, self.job.error_message)

    def test_approved_first_round_advances_without_rewrite(self):
        self.decisions[1] = True
        self.assertEqual(self.orchestrator.process_article_job(self.job.pk), "completed")
        self.assertEqual(self.calls, [("write", 1, None), ("review", 1, None)])
        self.assert_state(ContentJob.Stage.SEO, error="")

    def test_rejected_then_approved_advances(self):
        self.decisions[2] = True
        self.assertEqual(self.orchestrator.process_article_job(self.job.pk), "completed")
        self.assertEqual([x[:2] for x in self.calls], [
            ("write", 1), ("review", 1), ("revise", 2), ("review", 2),
        ])
        self.assert_state(ContentJob.Stage.SEO)

    def test_rejected_at_limit_still_advances_to_seo(self):
        self.assertEqual(self.orchestrator.process_article_job(self.job.pk), "completed")
        self.assertEqual([x[:2] for x in self.calls], [
            ("write", 1), ("review", 1), ("revise", 2), ("review", 2),
        ])
        self.assert_state(ContentJob.Stage.SEO)
        self.assertFalse(self.orchestrator._article_revision(
            self.job, ContentJob.Stage.REVIEWING, 2
        ).output_data["approved"])

    def test_one_round_limit_does_not_rewrite(self):
        self.assertEqual(self.orchestrator.process_article_job(
            self.job.pk, max_review_rounds=1
        ), "completed")
        self.assertEqual([x[0] for x in self.calls], ["write", "review"])
        self.assert_state(ContentJob.Stage.SEO)

    def test_three_rounds_are_configurable(self):
        self.assertEqual(self.orchestrator.process_article_job(
            self.job.pk, max_review_rounds=3
        ), "completed")
        self.assertEqual([x[:2] for x in self.calls], [
            ("write", 1), ("review", 1), ("revise", 2), ("review", 2),
            ("revise", 3), ("review", 3),
        ])
        self.assert_state(ContentJob.Stage.SEO)

    def test_models_are_passed_to_correct_agents(self):
        self.decisions[2] = True
        self.orchestrator.process_article_job(
            self.job.pk, writer_model="writer-model", reviewer_model="reviewer-model"
        )
        self.assertEqual(self.calls, [
            ("write", 1, "writer-model"), ("review", 1, "reviewer-model"),
            ("revise", 2, "writer-model"), ("review", 2, "reviewer-model"),
        ])

    @override_settings(
        CONTENT_ARTICLE_WRITER_MODEL="default-writer",
        CONTENT_ARTICLE_REVIEWER_MODEL="default-reviewer",
    )
    def test_settings_supply_default_models(self):
        self.decisions[1] = True
        self.orchestrator.process_article_job(self.job.pk)
        self.assertEqual(self.calls, [
            ("write", 1, "default-writer"), ("review", 1, "default-reviewer"),
        ])

    def test_resume_existing_initial_draft(self):
        self.job.current_stage = ContentJob.Stage.REVIEWING
        self.job.save(update_fields=["current_stage"])
        self.save_revision(self.job, ContentJob.Stage.WRITING, 1, {"draft": "v1"})
        self.decisions[1] = True
        self.assertEqual(self.orchestrator.process_article_job(self.job.pk), "completed")
        self.assertEqual(self.calls, [("review", 1, None)])
        self.assert_state(ContentJob.Stage.SEO)

    def test_resume_existing_rejected_review_without_repeating_it(self):
        self.job.current_stage = ContentJob.Stage.REVIEWING
        self.job.save(update_fields=["current_stage"])
        self.save_revision(self.job, ContentJob.Stage.WRITING, 1, {"draft": "v1"})
        self.save_revision(self.job, ContentJob.Stage.REVIEWING, 1, {"approved": False})
        self.decisions[2] = True
        self.assertEqual(self.orchestrator.process_article_job(self.job.pk), "completed")
        self.assertEqual([x[:2] for x in self.calls], [("revise", 2), ("review", 2)])
        self.assert_state(ContentJob.Stage.SEO)

    def test_resume_existing_approved_review_without_model_calls(self):
        self.job.current_stage = ContentJob.Stage.REVIEWING
        self.job.save(update_fields=["current_stage"])
        self.save_revision(self.job, ContentJob.Stage.WRITING, 1, {"draft": "v1"})
        self.save_revision(self.job, ContentJob.Stage.REVIEWING, 1, {"approved": True})
        self.assertEqual(self.orchestrator.process_article_job(self.job.pk), "completed")
        self.assertEqual(self.calls, [])
        self.assert_state(ContentJob.Stage.SEO)

    def test_resume_second_draft_reviews_only_second_iteration(self):
        self.job.current_stage = ContentJob.Stage.REVIEWING
        self.job.save(update_fields=["current_stage"])
        self.save_revision(self.job, ContentJob.Stage.WRITING, 1, {"draft": "v1"})
        self.save_revision(self.job, ContentJob.Stage.REVIEWING, 1, {"approved": False})
        self.save_revision(self.job, ContentJob.Stage.WRITING, 2, {"draft": "v2"})
        self.assertEqual(self.orchestrator.process_article_job(self.job.pk), "completed")
        self.assertEqual(self.calls, [("review", 2, None)])
        self.assert_state(ContentJob.Stage.SEO)

    def test_existing_initial_revision_recovers_stage(self):
        self.save_revision(self.job, ContentJob.Stage.WRITING, 1, {"draft": "v1"})
        self.decisions[1] = True
        self.assertEqual(self.orchestrator.process_article_job(self.job.pk), "completed")
        self.assertEqual(self.calls, [("write", 1, None), ("review", 1, None)])
        self.assert_state(ContentJob.Stage.SEO)

    def test_review_failure_preserves_draft_and_retry_does_not_rewrite(self):
        self.reviewer.review_job.side_effect = RuntimeError("API unavailable")
        self.assertEqual(self.orchestrator.process_article_job(self.job.pk), "failed")
        self.assert_state(ContentJob.Stage.REVIEWING, error="API unavailable")
        self.assertEqual(self.job.revisions.filter(stage=ContentJob.Stage.WRITING).count(), 1)
        self.reviewer.review_job.side_effect = self.review
        self.decisions[1] = True
        self.calls.clear()
        self.assertEqual(self.orchestrator.process_article_job(self.job.pk), "completed")
        self.assertEqual(self.calls, [("review", 1, None)])
        self.assert_state(ContentJob.Stage.SEO, error="")

    def test_rewrite_failure_reuses_review_on_retry(self):
        self.writer.revise_job.side_effect = RuntimeError("rewrite failed")
        self.assertEqual(self.orchestrator.process_article_job(self.job.pk), "failed")
        self.assert_state(ContentJob.Stage.REVIEWING, error="rewrite failed")
        self.writer.revise_job.side_effect = self.revise
        self.decisions[2] = True
        self.calls.clear()
        self.assertEqual(self.orchestrator.process_article_job(self.job.pk), "completed")
        self.assertEqual([x[:2] for x in self.calls], [("revise", 2), ("review", 2)])

    def test_invalid_review_does_not_advance(self):
        self.reviewer.review_job.side_effect = lambda job, iteration, model: self.save_revision(
            job, ContentJob.Stage.REVIEWING, iteration, {"approved": "yes"}
        )
        self.assertEqual(self.orchestrator.process_article_job(self.job.pk), "failed")
        self.assert_state(ContentJob.Stage.REVIEWING, error="valid approval")

    def test_missing_draft_does_not_advance(self):
        self.job.current_stage = ContentJob.Stage.REVIEWING
        self.job.save(update_fields=["current_stage"])
        self.assertEqual(self.orchestrator.process_article_job(self.job.pk), "failed")
        self.assert_state(ContentJob.Stage.REVIEWING, error="Writing revision is missing")

    def test_processing_or_wrong_stage_is_skipped(self):
        self.job.status = ContentJob.Status.PROCESSING
        self.job.save(update_fields=["status"])
        self.assertEqual(self.orchestrator.process_article_job(self.job.pk), "skipped")
        self.job.status = ContentJob.Status.PENDING
        self.job.current_stage = ContentJob.Stage.SEO
        self.job.save(update_fields=["status", "current_stage"])
        self.assertEqual(self.orchestrator.process_article_job(self.job.pk), "skipped")
        self.assertEqual(self.calls, [])

    def test_invalid_options_are_rejected_before_claim(self):
        for value in (0, -1, True, 1.5, "2"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.orchestrator.process_article_job(self.job.pk, max_review_rounds=value)
        self.assert_state(ContentJob.Stage.WRITING)

    def test_batch_filters_account_and_stage(self):
        other = SourceAccount.objects.create(username="other")
        other_job = self.make_job(account=other)
        self.make_job(stage=ContentJob.Stage.SEO)
        self.decisions[1] = True
        result = self.orchestrator.process_pending_articles(account=self.account, limit=1)
        self.assertEqual(result, {"selected": 1, "completed": 1, "skipped": 0, "failed": 0})
        other_job.refresh_from_db()
        self.assertEqual(other_job.current_stage, ContentJob.Stage.WRITING)

    def test_batch_counts_failures_and_continues(self):
        second = self.make_job()
        attempts = 0
        def write_second(job, model=None):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise RuntimeError("first failed")
            return self.write(job, model=model)
        self.writer.write_job.side_effect = write_second
        self.decisions[1] = True
        result = self.orchestrator.process_pending_articles(account=self.account)
        self.assertEqual(result, {"selected": 2, "completed": 1, "skipped": 0, "failed": 1})
        self.job.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(
            {self.job.current_stage, second.current_stage},
            {ContentJob.Stage.WRITING, ContentJob.Stage.SEO},
        )

    def test_run_calls_article_batch_after_verification(self):
        with patch("content_agent.services.content_orchestrator.Collector") as collector, \
             patch.object(self.orchestrator, "process_pending_research") as research, \
             patch.object(self.orchestrator, "process_pending_source_verification") as verification, \
             patch.object(self.orchestrator, "process_pending_articles") as articles:
            result = self.orchestrator.run(
                self.account, research_limit=3, article_limit=4,
                writer_model="w", reviewer_model="r", max_review_rounds=2,
            )
        collector.return_value.collect.assert_called_once_with(self.account)
        research.assert_called_once_with(account=self.account, limit=3)
        verification.assert_called_once_with(account=self.account, limit=3)
        articles.assert_called_once_with(
            account=self.account, limit=4, writer_model="w", reviewer_model="r",
            max_review_rounds=2,
        )
        self.assertEqual(result["articles"], articles.return_value)

    def test_run_uses_research_limit_for_articles_by_default(self):
        with patch("content_agent.services.content_orchestrator.Collector"), \
             patch.object(self.orchestrator, "process_pending_research"), \
             patch.object(self.orchestrator, "process_pending_source_verification"), \
             patch.object(self.orchestrator, "process_pending_articles") as articles:
            self.orchestrator.run(self.account, research_limit=7)
        self.assertEqual(articles.call_args.kwargs["limit"], 7)

    def test_research_job_claims_and_releases(self):
        self.job.current_stage = ContentJob.Stage.COLLECTING
        self.job.save(update_fields=["current_stage"])
        ContentAnalysis.objects.create(
            source_post=self.job.source_post, status=ContentAnalysis.Status.COMPLETED,
            decision=ContentAnalysis.Decision.RESEARCH,
        )
        with patch("content_agent.services.content_orchestrator.Researcher") as researcher:
            def research(job):
                self.assertEqual(job.status, ContentJob.Status.PROCESSING)
                job.current_stage = ContentJob.Stage.VERIFYING_SOURCES
                job.save(update_fields=["current_stage"])
            researcher.return_value.research_job.side_effect = research
            self.assertEqual(self.orchestrator.process_research_job(self.job.pk), "completed")
        self.assert_state(ContentJob.Stage.VERIFYING_SOURCES, error="")

    def test_research_failure_returns_to_pending(self):
        self.job.current_stage = ContentJob.Stage.COLLECTING
        self.job.save(update_fields=["current_stage"])
        ContentAnalysis.objects.create(
            source_post=self.job.source_post, status=ContentAnalysis.Status.COMPLETED,
            decision=ContentAnalysis.Decision.RESEARCH,
        )
        with patch("content_agent.services.content_orchestrator.Researcher") as researcher:
            researcher.return_value.research_job.side_effect = RuntimeError("research failed")
            self.assertEqual(self.orchestrator.process_research_job(self.job.pk), "failed")
        self.assert_state(ContentJob.Stage.COLLECTING, error="research failed")

    def test_source_verification_claims_and_releases(self):
        self.job.current_stage = ContentJob.Stage.VERIFYING_SOURCES
        self.job.save(update_fields=["current_stage"])
        with patch("content_agent.services.content_orchestrator.SourceVerifier") as verifier:
            def verify(job):
                self.assertEqual(job.status, ContentJob.Status.PROCESSING)
                job.current_stage = ContentJob.Stage.WRITING
                job.save(update_fields=["current_stage"])
            verifier.return_value.verify_job.side_effect = verify
            self.assertEqual(self.orchestrator.process_source_verification_job(self.job.pk), "completed")
        self.assert_state(ContentJob.Stage.WRITING, error="")

    def test_source_verification_failure_returns_to_pending(self):
        self.job.current_stage = ContentJob.Stage.VERIFYING_SOURCES
        self.job.save(update_fields=["current_stage"])
        with patch("content_agent.services.content_orchestrator.SourceVerifier") as verifier:
            verifier.return_value.verify_job.side_effect = RuntimeError("verification failed")
            self.assertEqual(self.orchestrator.process_source_verification_job(self.job.pk), "failed")
        self.assert_state(ContentJob.Stage.VERIFYING_SOURCES, error="verification failed")

    def test_seo_job_claims_and_releases_to_llmo(self):
        self.job.current_stage = ContentJob.Stage.SEO
        self.job.error_message = "old error"
        self.job.save(update_fields=["current_stage", "error_message"])
        with patch("content_agent.services.content_orchestrator.SEOService") as service:
            def optimize(job, model=None):
                self.assertEqual(job.status, ContentJob.Status.PROCESSING)
                self.assertEqual(job.error_message, "")
                self.assertEqual(model, "seo-model")
                revision = self.save_revision(
                    job, ContentJob.Stage.SEO, 1, {"seo_report": {"seo_score": 90}}
                )
                job.current_stage = ContentJob.Stage.LLMO
                job.save(update_fields=["current_stage"])
                return revision
            service.return_value.optimize_job.side_effect = optimize
            self.assertEqual(self.orchestrator.process_seo_job(
                self.job.pk, model="seo-model"
            ), "completed")
        self.assert_state(ContentJob.Stage.LLMO, error="")
        service.return_value.optimize_job.assert_called_once()

    @override_settings(CONTENT_SEO_MODEL="configured-seo")
    def test_seo_model_defaults_to_settings(self):
        self.job.current_stage = ContentJob.Stage.SEO
        self.job.save(update_fields=["current_stage"])
        with patch("content_agent.services.content_orchestrator.SEOService") as service:
            def optimize(job, model=None):
                self.assertEqual(model, "configured-seo")
                return self.save_revision(job, ContentJob.Stage.SEO, 1, {})
            service.return_value.optimize_job.side_effect = optimize
            self.assertEqual(self.orchestrator.process_seo_job(self.job.pk), "completed")
        self.assert_state(ContentJob.Stage.LLMO)

    def test_seo_failure_releases_job_and_preserves_error(self):
        self.job.current_stage = ContentJob.Stage.SEO
        self.job.save(update_fields=["current_stage"])
        with patch("content_agent.services.content_orchestrator.SEOService") as service:
            service.return_value.optimize_job.side_effect = RuntimeError("SEO API failed")
            self.assertEqual(self.orchestrator.process_seo_job(self.job.pk), "failed")
        self.assert_state(ContentJob.Stage.SEO, error="SEO API failed")
        self.assertFalse(self.job.revisions.filter(stage=ContentJob.Stage.SEO).exists())

    def test_seo_skips_wrong_stage_and_processing_jobs(self):
        with patch("content_agent.services.content_orchestrator.SEOService") as service:
            self.assertEqual(self.orchestrator.process_seo_job(self.job.pk), "skipped")
            self.job.current_stage = ContentJob.Stage.SEO
            self.job.status = ContentJob.Status.PROCESSING
            self.job.save(update_fields=["current_stage", "status"])
            self.assertEqual(self.orchestrator.process_seo_job(self.job.pk), "skipped")
            self.job.status = ContentJob.Status.FAILED
            self.job.save(update_fields=["status"])
            self.assertEqual(self.orchestrator.process_seo_job(self.job.pk), "skipped")
            service.assert_not_called()

    def test_seo_recovers_existing_revision_without_creating_duplicate(self):
        self.job.current_stage = ContentJob.Stage.SEO
        self.job.save(update_fields=["current_stage"])
        existing = self.save_revision(self.job, ContentJob.Stage.SEO, 1, {"existing": True})
        with patch("content_agent.services.content_orchestrator.SEOService") as service:
            service.return_value.optimize_job.return_value = existing
            self.assertEqual(self.orchestrator.process_seo_job(self.job.pk), "completed")
        self.assert_state(ContentJob.Stage.LLMO)
        self.assertEqual(self.job.revisions.filter(stage=ContentJob.Stage.SEO).count(), 1)

    def test_seo_requires_persisted_revision(self):
        self.job.current_stage = ContentJob.Stage.SEO
        self.job.save(update_fields=["current_stage"])
        with patch("content_agent.services.content_orchestrator.SEOService") as service:
            service.return_value.optimize_job.return_value = Mock(pk=999999)
            self.assertEqual(self.orchestrator.process_seo_job(self.job.pk), "failed")
        self.assert_state(ContentJob.Stage.SEO, error="SEO revision was not persisted")

    def test_seo_batch_filters_account_and_stage(self):
        self.job.current_stage = ContentJob.Stage.SEO
        self.job.save(update_fields=["current_stage"])
        other_account = SourceAccount.objects.create(username="seo-other-account")
        self.make_job(stage=ContentJob.Stage.SEO, account=other_account)
        self.make_job(stage=ContentJob.Stage.LLMO)
        self.make_job(stage=ContentJob.Stage.SEO, status=ContentJob.Status.PROCESSING)
        with patch.object(self.orchestrator, "process_seo_job", return_value="completed") as process:
            result = self.orchestrator.process_pending_seo(
                account=self.account, limit=1, model="batch-seo"
            )
        self.assertEqual(result, {"selected": 1, "completed": 1, "skipped": 0, "failed": 0})
        process.assert_called_once_with(self.job.pk, model="batch-seo")

    def test_seo_batch_continues_after_failure(self):
        self.job.current_stage = ContentJob.Stage.SEO
        self.job.save(update_fields=["current_stage"])
        second = self.make_job(stage=ContentJob.Stage.SEO)
        def process(job_id, model=None):
            return "failed" if job_id == self.job.pk else "completed"
        with patch.object(self.orchestrator, "process_seo_job", side_effect=process):
            result = self.orchestrator.process_pending_seo(account=self.account, limit=10)
        self.assertEqual(result, {"selected": 2, "completed": 1, "skipped": 0, "failed": 1})

    def test_seo_batch_rejects_invalid_limit(self):
        for limit in (0, -1, True, 1.5, "2", None):
            with self.subTest(limit=limit):
                with self.assertRaisesRegex(ValueError, "positive integer"):
                    self.orchestrator.process_pending_seo(limit=limit)

    def test_run_calls_seo_after_articles_with_independent_options(self):
        with patch("content_agent.services.content_orchestrator.Collector"), \
             patch.object(self.orchestrator, "process_pending_research"), \
             patch.object(self.orchestrator, "process_pending_source_verification"), \
             patch.object(self.orchestrator, "process_pending_articles") as articles, \
             patch.object(self.orchestrator, "process_pending_seo") as seo:
            result = self.orchestrator.run(
                self.account, research_limit=3, article_limit=4,
                seo_limit=5, seo_model="seo-model",
            )
        seo.assert_called_once_with(account=self.account, limit=5, model="seo-model")
        self.assertEqual(result["seo"], seo.return_value)
        self.assertEqual(result["articles"], articles.return_value)

    def test_run_defaults_seo_limit_to_research_limit(self):
        with patch("content_agent.services.content_orchestrator.Collector"), \
             patch.object(self.orchestrator, "process_pending_research"), \
             patch.object(self.orchestrator, "process_pending_source_verification"), \
             patch.object(self.orchestrator, "process_pending_articles"), \
             patch.object(self.orchestrator, "process_pending_seo") as seo:
            self.orchestrator.run(self.account, research_limit=7)
        seo.assert_called_once_with(account=self.account, limit=7, model=None)


    def test_llmo_job_claims_and_releases_to_banner(self):
        self.job.current_stage = ContentJob.Stage.LLMO
        self.job.error_message = "old error"
        self.job.save(update_fields=["current_stage", "error_message"])
        with patch("content_agent.services.content_orchestrator.LLMOService") as service:
            def optimize(job, model=None):
                self.assertEqual(job.status, ContentJob.Status.PROCESSING)
                self.assertEqual(job.error_message, "")
                self.assertEqual(model, "llmo-model")
                revision = self.save_revision(
                    job, ContentJob.Stage.LLMO, 1,
                    {"optimized_article": {"title": "optimized"}},
                )
                job.current_stage = ContentJob.Stage.BANNER
                job.save(update_fields=["current_stage"])
                return revision
            service.return_value.optimize_job.side_effect = optimize
            self.assertEqual(
                self.orchestrator.process_llmo_job(self.job.pk, model="llmo-model"),
                "completed",
            )
        self.assert_state(ContentJob.Stage.BANNER, error="")
        service.return_value.optimize_job.assert_called_once()

    @override_settings(CONTENT_LLMO_MODEL="configured-llmo")
    def test_llmo_model_defaults_to_settings(self):
        self.job.current_stage = ContentJob.Stage.LLMO
        self.job.save(update_fields=["current_stage"])
        with patch("content_agent.services.content_orchestrator.LLMOService") as service:
            def optimize(job, model=None):
                self.assertEqual(model, "configured-llmo")
                return self.save_revision(job, ContentJob.Stage.LLMO, 1, {})
            service.return_value.optimize_job.side_effect = optimize
            self.assertEqual(self.orchestrator.process_llmo_job(self.job.pk), "completed")
        self.assert_state(ContentJob.Stage.BANNER)

    def test_llmo_failure_releases_job_and_preserves_error(self):
        self.job.current_stage = ContentJob.Stage.LLMO
        self.job.save(update_fields=["current_stage"])
        with patch("content_agent.services.content_orchestrator.LLMOService") as service:
            service.return_value.optimize_job.side_effect = RuntimeError("LLMO API failed")
            self.assertEqual(self.orchestrator.process_llmo_job(self.job.pk), "failed")
        self.assert_state(ContentJob.Stage.LLMO, error="LLMO API failed")
        self.assertFalse(self.job.revisions.filter(stage=ContentJob.Stage.LLMO).exists())

    def test_llmo_skips_wrong_stage_and_processing_jobs(self):
        with patch("content_agent.services.content_orchestrator.LLMOService") as service:
            self.assertEqual(self.orchestrator.process_llmo_job(self.job.pk), "skipped")
            self.job.current_stage = ContentJob.Stage.LLMO
            self.job.status = ContentJob.Status.PROCESSING
            self.job.save(update_fields=["current_stage", "status"])
            self.assertEqual(self.orchestrator.process_llmo_job(self.job.pk), "skipped")
            self.job.status = ContentJob.Status.FAILED
            self.job.save(update_fields=["status"])
            self.assertEqual(self.orchestrator.process_llmo_job(self.job.pk), "skipped")
            service.assert_not_called()

    def test_llmo_recovers_existing_revision_without_duplicate(self):
        self.job.current_stage = ContentJob.Stage.LLMO
        self.job.save(update_fields=["current_stage"])
        existing = self.save_revision(self.job, ContentJob.Stage.LLMO, 1, {"existing": True})
        with patch("content_agent.services.content_orchestrator.LLMOService") as service:
            service.return_value.optimize_job.return_value = existing
            self.assertEqual(self.orchestrator.process_llmo_job(self.job.pk), "completed")
        self.assert_state(ContentJob.Stage.BANNER)
        self.assertEqual(self.job.revisions.filter(stage=ContentJob.Stage.LLMO).count(), 1)

    def test_llmo_requires_persisted_revision(self):
        self.job.current_stage = ContentJob.Stage.LLMO
        self.job.save(update_fields=["current_stage"])
        with patch("content_agent.services.content_orchestrator.LLMOService") as service:
            service.return_value.optimize_job.return_value = Mock(pk=999999)
            self.assertEqual(self.orchestrator.process_llmo_job(self.job.pk), "failed")
        self.assert_state(ContentJob.Stage.LLMO, error="LLMO revision was not persisted")

    def test_llmo_batch_filters_account_and_stage(self):
        self.job.current_stage = ContentJob.Stage.LLMO
        self.job.save(update_fields=["current_stage"])
        other_account = SourceAccount.objects.create(username="llmo-other-account")
        self.make_job(stage=ContentJob.Stage.LLMO, account=other_account)
        self.make_job(stage=ContentJob.Stage.BANNER)
        self.make_job(stage=ContentJob.Stage.LLMO, status=ContentJob.Status.PROCESSING)
        with patch.object(self.orchestrator, "process_llmo_job", return_value="completed") as process:
            result = self.orchestrator.process_pending_llmo(
                account=self.account, limit=1, model="batch-llmo"
            )
        self.assertEqual(result, {"selected": 1, "completed": 1, "skipped": 0, "failed": 0})
        process.assert_called_once_with(self.job.pk, model="batch-llmo")

    def test_llmo_batch_continues_after_failure(self):
        self.job.current_stage = ContentJob.Stage.LLMO
        self.job.save(update_fields=["current_stage"])
        second = self.make_job(stage=ContentJob.Stage.LLMO)
        def process(job_id, model=None):
            return "failed" if job_id == self.job.pk else "completed"
        with patch.object(self.orchestrator, "process_llmo_job", side_effect=process):
            result = self.orchestrator.process_pending_llmo(account=self.account, limit=10)
        self.assertEqual(result, {"selected": 2, "completed": 1, "skipped": 0, "failed": 1})

    def test_llmo_batch_rejects_invalid_limit(self):
        for limit in (0, -1, True, 1.5, "2", None):
            with self.subTest(limit=limit):
                with self.assertRaisesRegex(ValueError, "positive integer"):
                    self.orchestrator.process_pending_llmo(limit=limit)

    def test_run_calls_llmo_after_seo_with_independent_options(self):
        with patch("content_agent.services.content_orchestrator.Collector"), \
             patch.object(self.orchestrator, "process_pending_research"), \
             patch.object(self.orchestrator, "process_pending_source_verification"), \
             patch.object(self.orchestrator, "process_pending_articles"), \
             patch.object(self.orchestrator, "process_pending_seo") as seo, \
             patch.object(self.orchestrator, "process_pending_llmo") as llmo:
            result = self.orchestrator.run(
                self.account, research_limit=3, seo_limit=5, seo_model="seo-model",
                llmo_limit=6, llmo_model="llmo-model",
            )
        seo.assert_called_once_with(account=self.account, limit=5, model="seo-model")
        llmo.assert_called_once_with(account=self.account, limit=6, model="llmo-model")
        self.assertEqual(result["llmo"], llmo.return_value)

    def test_run_defaults_llmo_limit_to_research_limit(self):
        with patch("content_agent.services.content_orchestrator.Collector"), \
             patch.object(self.orchestrator, "process_pending_research"), \
             patch.object(self.orchestrator, "process_pending_source_verification"), \
             patch.object(self.orchestrator, "process_pending_articles"), \
             patch.object(self.orchestrator, "process_pending_seo"), \
             patch.object(self.orchestrator, "process_pending_llmo") as llmo:
            self.orchestrator.run(self.account, research_limit=7)
        llmo.assert_called_once_with(account=self.account, limit=7, model=None)

    def test_llmo_accepts_second_iteration_after_fallback_retry(self):
        self.job.current_stage = ContentJob.Stage.LLMO
        self.job.save(update_fields=["current_stage"])
        self.save_revision(
            self.job, ContentJob.Stage.LLMO, 1,
            {"llmo_status": "fallback", "optimized_article": {"title": "v1"}},
        )

        with patch("content_agent.services.content_orchestrator.LLMOService") as service:
            def optimize(job, model=None):
                revision = self.save_revision(
                    job, ContentJob.Stage.LLMO, 2,
                    {"llmo_status": "optimized", "optimized_article": {"title": "v2"}},
                )
                job.current_stage = ContentJob.Stage.BANNER
                job.save(update_fields=["current_stage"])
                return revision

            service.return_value.optimize_job.side_effect = optimize
            self.assertEqual(self.orchestrator.process_llmo_job(self.job.pk), "completed")

        self.assert_state(ContentJob.Stage.BANNER, error="")
        self.assertEqual(
            self.job.revisions.filter(stage=ContentJob.Stage.LLMO).count(), 2
        )
