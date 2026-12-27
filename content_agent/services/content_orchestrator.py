from django.db import transaction

from content_agent.models import ContentAnalysis, ContentJob
from content_agent.services.collector import Collector
from content_agent.services.researcher import Researcher
from content_agent.services.source_verifier import SourceVerifier


class ContentOrchestrator:
    """Coordinate collection, research, and source verification."""

    def run(self, account, research_limit=10):
        collection_result = Collector().collect(account)
        research_result = self.process_pending_research(
            account=account,
            limit=research_limit,
        )
        verification_result = self.process_pending_source_verification(
            account=account,
            limit=research_limit,
        )
        return {
            "collection": collection_result,
            "research": research_result,
            "verification": verification_result,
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
        """Claim a verification job, run verification, and release it."""

        with transaction.atomic():
            job = ContentJob.objects.select_for_update().get(pk=job_id)

            if (
                job.status != ContentJob.Status.PENDING
                or job.current_stage != ContentJob.Stage.VERIFYING_SOURCES
            ):
                return "skipped"

            job.status = ContentJob.Status.PROCESSING
            job.error_message = ""
            job.save(update_fields=["status", "error_message", "updated_at"])

        try:
            SourceVerifier().verify_job(job)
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
