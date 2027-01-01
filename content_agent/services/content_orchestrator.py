import re

from django.conf import settings
from django.db import transaction

from content_agent.models import ContentAnalysis, ContentJob, ContentJobRevision
from content_agent.services.article_reviewer import ArticleReviewer
from content_agent.services.collector import Collector
from content_agent.services.researcher import Researcher
from content_agent.services.seo_service import SEOService
from content_agent.services.source_verifier import (
    SourceVerifier, TemporarySourceError, NoVerifiedClaimsError,
)
from content_agent.services.writer import Writer
from content_agent.services.llmo_service import LLMOService
from content_agent.services.banner_maker import BannerMaker
from content_agent.services.final_assessment import FinalAssessment
from content_agent.services.draft_creator import ArticlePublisher


class ContentOrchestrator:
    """Coordinate the content generation pipeline."""

    def run(
        self, account, research_limit=10, article_limit=None,
        writer_model=None, reviewer_model=None, max_review_rounds=None,
        seo_limit=None, seo_model=None, llmo_limit=None, llmo_model=None,
        banner_limit=None, final_assessment_limit=None, draft_limit=None, guard=None, continue_on_collection_error=False,
    ):
        if guard:
            guard()
        try:
            collection_result = Collector().collect(account, guard=guard) if guard else Collector().collect(account)
        except Exception as exc:
            if not continue_on_collection_error:
                raise
            collection_result = {"failed": 1, "error": str(exc)}
        if guard:
            guard()
        research_result = self.process_pending_research(
            account=account,
            limit=research_limit,
        )
        if guard:
            guard()
        verification_result = self.process_pending_source_verification(
            account=account,
            limit=research_limit,
        )
        if guard:
            guard()
        article_result = self.process_pending_articles(
            account=account,
            limit=research_limit if article_limit is None else article_limit,
            writer_model=writer_model,
            reviewer_model=reviewer_model,
            max_review_rounds=max_review_rounds,
        )
        if guard:
            guard()
        seo_result = self.process_pending_seo(
            account=account,
            limit=research_limit if seo_limit is None else seo_limit,
            model=seo_model,
        )
        if guard:
            guard()
        llmo_result = self.process_pending_llmo(
            account=account,
            limit=research_limit if llmo_limit is None else llmo_limit,
            model=llmo_model,
        )
        if guard:
            guard()
        banner_result = self.process_pending_banners(
            account=account, limit=research_limit if banner_limit is None else banner_limit,
        )
        if guard:
            guard()
        final_result = self.process_pending_final_assessments(
            account=account,
            limit=research_limit if final_assessment_limit is None else final_assessment_limit,
        )
        if guard:
            guard()
        publication_result = self.process_pending_publications(
            account=account, limit=research_limit if draft_limit is None else draft_limit,
        )
        return {
            "collection": collection_result,
            "research": research_result,
            "verification": verification_result,
            "articles": article_result,
            "seo": seo_result,
            "llmo": llmo_result,
            "banners": banner_result,
            "final_assessments": final_result,
            "publications": publication_result,
        }

    def process_pending_research(self, account=None, limit=10):
        """Process eligible jobs that have not yet entered the research stage."""

        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise ValueError("limit must be a positive integer.")

        jobs = ContentJob.objects.filter(
            status=ContentJob.Status.PENDING,
            current_stage=ContentJob.Stage.COLLECTING,
            source_post__analysis__status=ContentAnalysis.Status.COMPLETED,
            source_post__analysis__decision=ContentAnalysis.Decision.RESEARCH,
        )

        if account is not None:
            jobs = jobs.filter(source_post__account=account)

        job_ids = list(jobs.order_by("created_at", "pk").values_list("pk", flat=True)[:limit])

        result = {"selected": len(job_ids), "completed": 0, "skipped": 0, "failed": 0}

        for job_id in job_ids:
            outcome = self.process_research_job(job_id)
            result[outcome] += 1

        return result

    def process_research_job(self, job_id):
        """Claim a job, run research outside the transaction, and release it."""

        with transaction.atomic():
            job = ContentJob.objects.select_for_update().get(pk=job_id)

            if (
                job.status != ContentJob.Status.PENDING
                or job.current_stage != ContentJob.Stage.COLLECTING
            ):
                return "skipped"

            analysis = ContentAnalysis.objects.filter(
                source_post=job.source_post,
                status=ContentAnalysis.Status.COMPLETED,
                decision=ContentAnalysis.Decision.RESEARCH,
            ).exists()

            if not analysis:
                return "skipped"

            job.status = ContentJob.Status.PROCESSING
            job.error_message = ""
            job.save(update_fields=["status", "error_message", "updated_at"])

        try:
            Researcher().research_job(job)
        except Exception as exc:
            with transaction.atomic():
                job = ContentJob.objects.select_for_update().get(pk=job_id)
                if job.status == ContentJob.Status.PROCESSING:
                    job.status = ContentJob.Status.PENDING
                    job.error_message = str(exc)
                    job.save(update_fields=["status", "error_message", "updated_at"])
            return "failed"

        with transaction.atomic():
            job = ContentJob.objects.select_for_update().get(pk=job_id)
            if job.status == ContentJob.Status.PROCESSING:
                job.status = ContentJob.Status.PENDING
                job.error_message = ""
                job.save(update_fields=["status", "error_message", "updated_at"])

        return "completed"

    def process_pending_source_verification(self, account=None, limit=10):
        """Process pending jobs that are ready for source verification."""

        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise ValueError("limit must be a positive integer.")

        jobs = ContentJob.objects.filter(
            status=ContentJob.Status.PENDING,
            current_stage=ContentJob.Stage.VERIFYING_SOURCES,
        )
        if account is not None:
            jobs = jobs.filter(source_post__account=account)

        job_ids = list(
            jobs.order_by("updated_at", "pk").values_list("pk", flat=True)[:limit]
        )
        result = {"selected": len(job_ids), "completed": 0, "skipped": 0, "failed": 0}

        for job_id in job_ids:
            outcome = self.process_source_verification_job(job_id)
            result[outcome] += 1

        return result

    def process_source_verification_job(self, job_id):
        """Verify sources, retry transient errors, and replace unusable research."""
        prefix = re.compile(r"^\[source-recovery research=(\d+) temporary=(\d+)\]\s*")
        with transaction.atomic():
            job = ContentJob.objects.select_for_update().get(pk=job_id)
            if (job.status != ContentJob.Status.PENDING
                    or job.current_stage != ContentJob.Stage.VERIFYING_SOURCES):
                return "skipped"
            match = prefix.match(job.error_message or "")
            research_attempts, temporary_attempts = map(int, match.groups()) if match else (0, 0)
            job.status = ContentJob.Status.PROCESSING
            job.save(update_fields=["status", "updated_at"])

        max_research = getattr(settings, "CONTENT_SOURCE_RESEARCH_RETRIES", 2)
        max_temporary = getattr(settings, "CONTENT_SOURCE_TEMPORARY_RETRIES", 3)

        def release(status, message):
            with transaction.atomic():
                locked = ContentJob.objects.select_for_update().get(pk=job_id)
                if locked.status == ContentJob.Status.PROCESSING:
                    locked.status = status
                    locked.error_message = (
                        f"[source-recovery research={research_attempts} temporary={temporary_attempts}] {message}"
                    )
                    locked.save(update_fields=["status", "error_message", "updated_at"])

        try:
            SourceVerifier().verify_job(job)
        except TemporarySourceError as exc:
            temporary_attempts += 1
            if temporary_attempts < max_temporary:
                release(ContentJob.Status.PENDING, str(exc))
                return "failed"
            # A repeatedly inaccessible source may be replaced by a fresh search.
            verification_error = str(exc)
        except NoVerifiedClaimsError as exc:
            verification_error = str(exc)
        except Exception as exc:
            release(ContentJob.Status.PENDING, str(exc))
            return "failed"
        else:
            with transaction.atomic():
                locked = ContentJob.objects.select_for_update().get(pk=job_id)
                if locked.status == ContentJob.Status.PROCESSING:
                    locked.status = ContentJob.Status.PENDING
                    locked.error_message = ""
                    locked.save(update_fields=["status", "error_message", "updated_at"])
            return "completed"

        if research_attempts >= max_research:
            release(ContentJob.Status.FAILED, "Source recovery exhausted: " + verification_error)
            return "failed"

        research_attempts += 1
        try:
            Researcher().replace_unverified_sources(job, verification_error)
        except Exception as exc:
            release(ContentJob.Status.PENDING if research_attempts < max_research else ContentJob.Status.FAILED,
                    "Replacement research failed: " + str(exc))
            return "failed"
        temporary_attempts = 0
        release(ContentJob.Status.PENDING, "Replacement research completed; awaiting verification.")
        return "failed"

    @staticmethod
    def _article_options(writer_model=None, reviewer_model=None, max_review_rounds=None):
        if max_review_rounds is None:
            max_review_rounds = getattr(
                settings, "CONTENT_ARTICLE_REVIEW_MAX_ROUNDS", 2
            )
        if (
            not isinstance(max_review_rounds, int)
            or isinstance(max_review_rounds, bool)
            or max_review_rounds < 1
        ):
            raise ValueError("max_review_rounds must be a positive integer.")
        if writer_model is None:
            writer_model = getattr(settings, "CONTENT_ARTICLE_WRITER_MODEL", None)
        if reviewer_model is None:
            reviewer_model = getattr(settings, "CONTENT_ARTICLE_REVIEWER_MODEL", None)
        return writer_model, reviewer_model, max_review_rounds

    def process_pending_articles(
        self, account=None, limit=10, writer_model=None, reviewer_model=None,
        max_review_rounds=None,
    ):
        """Process pending writing/review jobs, including interrupted iterations."""
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise ValueError("limit must be a positive integer.")
        writer_model, reviewer_model, max_review_rounds = self._article_options(
            writer_model, reviewer_model, max_review_rounds
        )
        jobs = ContentJob.objects.filter(
            status=ContentJob.Status.PENDING,
            current_stage__in=[ContentJob.Stage.WRITING, ContentJob.Stage.REVIEWING],
        )
        if account is not None:
            jobs = jobs.filter(source_post__account=account)
        job_ids = list(
            jobs.order_by("updated_at", "pk").values_list("pk", flat=True)[:limit]
        )
        result = {"selected": len(job_ids), "completed": 0, "skipped": 0, "failed": 0}
        for job_id in job_ids:
            outcome = self.process_article_job(
                job_id, writer_model=writer_model, reviewer_model=reviewer_model,
                max_review_rounds=max_review_rounds,
            )
            result[outcome] += 1
        return result

    @staticmethod
    def _article_revision(job, stage, iteration=None):
        revisions = ContentJobRevision.objects.filter(job=job, stage=stage)
        if iteration is not None:
            return revisions.filter(iteration=iteration).first()
        return revisions.order_by("-iteration").first()

    @staticmethod
    def _release_article_job(job_id, error=""):
        with transaction.atomic():
            job = ContentJob.objects.select_for_update().get(pk=job_id)
            if job.status == ContentJob.Status.PROCESSING:
                job.status = ContentJob.Status.PENDING
                job.error_message = error
                job.save(update_fields=["status", "error_message", "updated_at"])

    def _advance_article_to_seo(self, job_id, iteration):
        """Advance only after the latest writing has its persisted review."""
        with transaction.atomic():
            job = ContentJob.objects.select_for_update().get(pk=job_id)
            if (
                job.status != ContentJob.Status.PROCESSING
                or job.current_stage != ContentJob.Stage.REVIEWING
            ):
                raise ValueError("Job is not processing an article review.")
            writing = self._article_revision(job, ContentJob.Stage.WRITING)
            review = self._article_revision(job, ContentJob.Stage.REVIEWING, iteration)
            if not writing or writing.iteration != iteration or not review:
                raise ValueError("Latest article writing/review pair is incomplete.")
            job.current_stage = ContentJob.Stage.SEO
            job.status = ContentJob.Status.PENDING
            job.error_message = ""
            job.save(update_fields=[
                "current_stage", "status", "error_message", "updated_at",
            ])

    def process_article_job(
        self, job_id, writer_model=None, reviewer_model=None, max_review_rounds=None,
    ):
        """Run a bounded write/review loop; always send a valid final draft to SEO."""
        writer_model, reviewer_model, max_review_rounds = self._article_options(
            writer_model, reviewer_model, max_review_rounds
        )
        with transaction.atomic():
            job = ContentJob.objects.select_for_update().get(pk=job_id)
            if (
                job.status != ContentJob.Status.PENDING
                or job.current_stage not in [
                    ContentJob.Stage.WRITING, ContentJob.Stage.REVIEWING,
                ]
            ):
                return "skipped"
            job.status = ContentJob.Status.PROCESSING
            job.error_message = ""
            job.save(update_fields=["status", "error_message", "updated_at"])

        try:
            writer = Writer()
            reviewer = ArticleReviewer()
            if job.current_stage == ContentJob.Stage.WRITING:
                initial = writer.write_job(job, model=writer_model)
                job.refresh_from_db(fields=["current_stage"])
                # Recover an already-persisted initial draft whose stage did not advance.
                if job.current_stage == ContentJob.Stage.WRITING:
                    if initial.iteration != 1:
                        raise ValueError("Initial writing revision must have iteration 1.")
                    updated = ContentJob.objects.filter(
                        pk=job.pk, status=ContentJob.Status.PROCESSING,
                        current_stage=ContentJob.Stage.WRITING,
                    ).update(current_stage=ContentJob.Stage.REVIEWING)
                    if updated != 1:
                        raise ValueError("Job stage changed during initial writing recovery.")
                    job.current_stage = ContentJob.Stage.REVIEWING

            while True:
                writing = self._article_revision(job, ContentJob.Stage.WRITING)
                if writing is None or writing.iteration < 1:
                    raise ValueError("Writing revision is missing for article review.")
                iteration = writing.iteration
                latest_review = self._article_revision(job, ContentJob.Stage.REVIEWING)
                if latest_review and latest_review.iteration > iteration:
                    raise ValueError("Article review exists without a matching writing revision.")
                review = self._article_revision(job, ContentJob.Stage.REVIEWING, iteration)
                if review is None:
                    # An interrupted rewrite beyond the configured bound must not
                    # silently produce an extra model call.
                    if iteration > max_review_rounds:
                        raise ValueError("Existing writing exceeds the configured review limit.")
                    review = reviewer.review_job(
                        job, iteration=iteration, model=reviewer_model
                    )
                output = review.output_data
                if not isinstance(output, dict) or type(output.get("approved")) is not bool:
                    raise ValueError("Article review has no valid approval decision.")
                if output["approved"] or iteration >= max_review_rounds:
                    self._advance_article_to_seo(job.pk, iteration)
                    return "completed"
                writer.revise_job(
                    job, iteration=iteration + 1, model=writer_model
                )
                job.refresh_from_db(fields=["current_stage"])
        except Exception as exc:
            self._release_article_job(job_id, str(exc))
            return "failed"

    def process_pending_seo(self, account=None, limit=10, model=None):
        """Process pending SEO jobs for one account or all accounts."""
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise ValueError("limit must be a positive integer.")
        if model is None:
            model = getattr(settings, "CONTENT_SEO_MODEL", None)
        jobs = ContentJob.objects.filter(
            status=ContentJob.Status.PENDING,
            current_stage=ContentJob.Stage.SEO,
        )
        if account is not None:
            jobs = jobs.filter(source_post__account=account)
        job_ids = list(
            jobs.order_by("updated_at", "pk").values_list("pk", flat=True)[:limit]
        )
        result = {"selected": len(job_ids), "completed": 0, "skipped": 0, "failed": 0}
        for job_id in job_ids:
            outcome = self.process_seo_job(job_id, model=model)
            result[outcome] += 1
        return result

    def process_seo_job(self, job_id, model=None):
        """Claim one SEO job, optimize it, and release it safely."""
        if model is None:
            model = getattr(settings, "CONTENT_SEO_MODEL", None)
        with transaction.atomic():
            job = ContentJob.objects.select_for_update().get(pk=job_id)
            if (
                job.status != ContentJob.Status.PENDING
                or job.current_stage != ContentJob.Stage.SEO
            ):
                return "skipped"
            job.status = ContentJob.Status.PROCESSING
            job.error_message = ""
            job.save(update_fields=["status", "error_message", "updated_at"])

        try:
            revision = SEOService().optimize_job(job, model=model)
            with transaction.atomic():
                locked_job = ContentJob.objects.select_for_update().get(pk=job_id)
                if locked_job.status != ContentJob.Status.PROCESSING:
                    raise ValueError("Job is no longer processing SEO.")
                if locked_job.current_stage == ContentJob.Stage.SEO:
                    # Recover a previously saved revision if the stage was not advanced.
                    persisted = ContentJobRevision.objects.filter(
                        job=locked_job, stage=ContentJob.Stage.SEO, iteration=1,
                        pk=revision.pk,
                    ).exists()
                    if not persisted:
                        raise ValueError("SEO revision was not persisted.")
                    locked_job.current_stage = ContentJob.Stage.LLMO
                elif locked_job.current_stage != ContentJob.Stage.LLMO:
                    raise ValueError("Unexpected job stage after SEO.")
                if not ContentJobRevision.objects.filter(
                    job=locked_job, stage=ContentJob.Stage.SEO, iteration=1,
                    pk=revision.pk,
                ).exists():
                    raise ValueError("SEO revision was not persisted.")
                locked_job.status = ContentJob.Status.PENDING
                locked_job.error_message = ""
                locked_job.save(update_fields=[
                    "current_stage", "status", "error_message", "updated_at",
                ])
        except Exception as exc:
            with transaction.atomic():
                locked_job = ContentJob.objects.select_for_update().get(pk=job_id)
                if locked_job.status == ContentJob.Status.PROCESSING:
                    locked_job.status = ContentJob.Status.PENDING
                    locked_job.error_message = str(exc)
                    locked_job.save(update_fields=[
                        "status", "error_message", "updated_at",
                    ])
            return "failed"
        return "completed"


    def process_pending_llmo(self, account=None, limit=10, model=None):
        """Process pending LLMO jobs for one account or all accounts."""
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise ValueError("limit must be a positive integer.")
        if model is None:
            model = getattr(settings, "CONTENT_LLMO_MODEL", None)
        jobs = ContentJob.objects.filter(
            status=ContentJob.Status.PENDING,
            current_stage=ContentJob.Stage.LLMO,
        )
        if account is not None:
            jobs = jobs.filter(source_post__account=account)
        job_ids = list(
            jobs.order_by("updated_at", "pk").values_list("pk", flat=True)[:limit]
        )
        result = {"selected": len(job_ids), "completed": 0, "skipped": 0, "failed": 0}
        for job_id in job_ids:
            outcome = self.process_llmo_job(job_id, model=model)
            result[outcome] += 1
        return result

    def process_llmo_job(self, job_id, model=None):
        """Claim one LLMO job, optimize it, and safely advance it to BANNER."""
        if model is None:
            model = getattr(settings, "CONTENT_LLMO_MODEL", None)
        with transaction.atomic():
            job = ContentJob.objects.select_for_update().get(pk=job_id)
            if (
                job.status != ContentJob.Status.PENDING
                or job.current_stage != ContentJob.Stage.LLMO
            ):
                return "skipped"
            job.status = ContentJob.Status.PROCESSING
            job.error_message = ""
            job.save(update_fields=["status", "error_message", "updated_at"])

        try:
            revision = LLMOService().optimize_job(job, model=model)
            # Do not trust a mock-like or incomplete return value from the service.
            # A real persisted revision must be returned before advancing the job.
            if not isinstance(revision, ContentJobRevision) or revision.pk is None:
                raise ValueError("LLMO revision was not persisted.")
            if (
                not isinstance(revision.iteration, int)
                or isinstance(revision.iteration, bool)
                or revision.iteration < 1
            ):
                raise ValueError("LLMO revision was not persisted.")
            with transaction.atomic():
                locked_job = ContentJob.objects.select_for_update().get(pk=job_id)
                if locked_job.status != ContentJob.Status.PROCESSING:
                    raise ValueError("Job is no longer processing LLMO.")
                persisted = ContentJobRevision.objects.filter(
                    job=locked_job,
                    stage=ContentJob.Stage.LLMO,
                    iteration=revision.iteration,
                    pk=revision.pk,
                ).exists()
                if not persisted:
                    raise ValueError("LLMO revision was not persisted.")
                if locked_job.current_stage == ContentJob.Stage.LLMO:
                    # Recover a saved LLMO revision if the service did not advance stage.
                    locked_job.current_stage = ContentJob.Stage.BANNER
                elif locked_job.current_stage != ContentJob.Stage.BANNER:
                    raise ValueError("Unexpected job stage after LLMO.")
                locked_job.status = ContentJob.Status.PENDING
                locked_job.error_message = ""
                locked_job.save(update_fields=[
                    "current_stage", "status", "error_message", "updated_at",
                ])
        except Exception as exc:
            with transaction.atomic():
                locked_job = ContentJob.objects.select_for_update().get(pk=job_id)
                if locked_job.status == ContentJob.Status.PROCESSING:
                    locked_job.status = ContentJob.Status.PENDING
                    locked_job.error_message = str(exc)
                    locked_job.save(update_fields=[
                        "status", "error_message", "updated_at",
                    ])
            return "failed"
        return "completed"


    @staticmethod
    def _claim_pipeline_job(job_id, stage):
        with transaction.atomic():
            job = ContentJob.objects.select_for_update().get(pk=job_id)
            if job.status != ContentJob.Status.PENDING or job.current_stage != stage:
                return None
            job.status = ContentJob.Status.PROCESSING
            job.error_message = ""
            job.save(update_fields=["status", "error_message", "updated_at"])
            return job

    @staticmethod
    def _finish_pipeline_job(job_id, stage, next_stage, next_status, error=""):
        with transaction.atomic():
            job = ContentJob.objects.select_for_update().get(pk=job_id)
            if job.status != ContentJob.Status.PROCESSING or job.current_stage != stage:
                raise ValueError("Job status or stage changed during processing.")
            job.current_stage = next_stage
            job.status = next_status
            job.error_message = error
            job.save(update_fields=["current_stage", "status", "error_message", "updated_at"])

    def _process_pending_pipeline_stage(self, account, limit, stage, processor):
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise ValueError("limit must be a positive integer.")
        jobs = ContentJob.objects.filter(status=ContentJob.Status.PENDING, current_stage=stage)
        if account is not None:
            jobs = jobs.filter(source_post__account=account)
        job_ids = list(jobs.order_by("updated_at", "pk").values_list("pk", flat=True)[:limit])
        result = {"selected": len(job_ids), "completed": 0, "skipped": 0, "failed": 0}
        for job_id in job_ids:
            outcome = processor(job_id)
            result[outcome] += 1
        return result

    def process_pending_banners(self, account=None, limit=10):
        return self._process_pending_pipeline_stage(
            account, limit, ContentJob.Stage.BANNER, self.process_banner_job
        )

    def process_pending_final_assessments(self, account=None, limit=10):
        return self._process_pending_pipeline_stage(
            account, limit, ContentJob.Stage.FINAL_ASSESSMENT, self.process_final_assessment_job
        )

    def process_pending_publications(self, account=None, limit=10):
        # Existing stage retained as the publication entry point; no migration required.
        return self._process_pending_pipeline_stage(
            account, limit, ContentJob.Stage.DRAFT_CREATION, self.process_publication_job
        )

    def process_pending_drafts(self, account=None, limit=10):
        return self.process_pending_publications(account, limit)

    def process_banner_job(self, job_id):
        stage = ContentJob.Stage.BANNER
        if self._claim_pipeline_job(job_id, stage) is None:
            return "skipped"
        try:
            result = BannerMaker().generate_for_job(job_id)
            asset = result["asset"]
            if asset.pk is None or not asset.image:
                raise ValueError("Banner asset was not persisted.")
            self._finish_pipeline_job(
                job_id, stage, ContentJob.Stage.FINAL_ASSESSMENT, ContentJob.Status.PENDING
            )
            return "completed"
        except Exception as exc:
            self._release_article_job(job_id, str(exc))
            return "failed"

    def process_final_assessment_job(self, job_id):
        stage = ContentJob.Stage.FINAL_ASSESSMENT
        if self._claim_pipeline_job(job_id, stage) is None:
            return "skipped"
        try:
            result = FinalAssessment().assess_job(job_id)
            revision = result["revision"]
            output = revision.output_data
            if revision.pk is None or output.get("status") != "assessed":
                raise ValueError("Final assessment was not persisted.")
            decision = output.get("decision")
            if decision in {"ready_for_review", "needs_revision"}:
                if not output.get("validation", {}).get("passed"):
                    raise ValueError("Final assessment validation did not pass.")
                self._finish_pipeline_job(
                    job_id, stage, ContentJob.Stage.DRAFT_CREATION, ContentJob.Status.PENDING
                )
                return "completed"
            raise ValueError("Unknown final assessment decision: %s" % decision)
        except Exception as exc:
            self._release_article_job(job_id, str(exc))
            return "failed"

    def process_publication_job(self, job_id):
        stage = ContentJob.Stage.DRAFT_CREATION
        if self._claim_pipeline_job(job_id, stage) is None:
            return "skipped"
        try:
            result = ArticlePublisher().publish_for_job(job_id)
            post = result["post"]
            if post.pk is None:
                raise ValueError("Published post was not persisted.")
            job = ContentJob.objects.get(pk=job_id)
            if (job.post_id != post.pk or job.status != ContentJob.Status.PUBLISHED
                    or job.current_stage != ContentJob.Stage.COMPLETED):
                raise ValueError("Article publication was not finalized.")
            return "completed"
        except Exception as exc:
            self._release_article_job(job_id, str(exc))
            return "failed"

    def process_draft_job(self, job_id):
        return self.process_publication_job(job_id)
