import logging
import threading
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, close_old_connections, transaction
from django.db.models import Q
from django.utils import timezone

from content_agent.models import (
    AgentExecution, AgentScheduleLease, ContentAnalysis, ContentJob,
)
from content_agent.services.content_orchestrator import ContentOrchestrator

logger = logging.getLogger(__name__)


def positive_setting(name, default):
    value = getattr(settings, name, default)
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f'{name} must be a positive integer.')
    return value


def acquire(account, force=False):
    now = timezone.now()
    duration = positive_setting('CONTENT_AGENT_LEASE_SECONDS', 3600)
    interval = positive_setting('CONTENT_AGENT_INTERVAL_SECONDS', 86400)
    token = str(uuid.uuid4())
    try:
        AgentScheduleLease.objects.get_or_create(account=account)
    except IntegrityError:
        pass
    with transaction.atomic():
        lease = AgentScheduleLease.objects.select_for_update().get(account=account)
        if lease.expires_at and lease.expires_at > now:
            return None
        if not force and lease.last_attempt_at and lease.last_attempt_at > now - timedelta(seconds=interval):
            return None
        changed = AgentScheduleLease.objects.filter(pk=lease.pk).filter(
            Q(expires_at__isnull=True) | Q(expires_at__lte=now)
        ).update(token=token, expires_at=now + timedelta(seconds=duration), last_attempt_at=now)
        if not changed:
            return None
        # A running record after an expired lease means the previous process
        # died. Its processing claims can be retried by the idempotent stages.
        interrupted = AgentExecution.objects.filter(account=account, status='running')
        if interrupted.exists():
            interrupted.update(status='interrupted', finished_at=now, error_message='Previous scheduler lease expired.')
            ContentAnalysis.objects.filter(source_post__account=account, status=ContentAnalysis.Status.PROCESSING).update(
                status=ContentAnalysis.Status.PENDING, error_message='Recovered after interrupted execution.', updated_at=now)
            ContentJob.objects.filter(source_post__account=account, status=ContentJob.Status.PROCESSING).update(
                status=ContentJob.Status.PENDING, error_message='Recovered after interrupted execution.', updated_at=now)
        execution = AgentExecution.objects.create(account=account, token=token, started_at=now)
    return execution


class LeaseHeartbeat:
    def __init__(self, execution):
        self.execution = execution
        self.stop_event = threading.Event()
        self.lost = threading.Event()
        self.duration = positive_setting('CONTENT_AGENT_LEASE_SECONDS', 3600)
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    def _run(self):
        close_old_connections()
        try:
            while not self.stop_event.wait(max(1, self.duration // 3)):
                try:
                    now = timezone.now()
                    count = AgentScheduleLease.objects.filter(
                        account_id=self.execution.account_id, token=self.execution.token,
                        expires_at__gt=now,
                    ).update(expires_at=now + timedelta(seconds=self.duration))
                    if count != 1:
                        self.lost.set()
                        return
                except Exception:
                    logger.exception('Could not renew content-agent lease.')
                    self.lost.set()
                    return
        finally:
            close_old_connections()

    def guard(self):
        if self.lost.is_set() or not AgentScheduleLease.objects.filter(
            account_id=self.execution.account_id, token=self.execution.token,
            expires_at__gt=timezone.now(),
        ).exists():
            raise RuntimeError('Content-agent lease lost; execution stopped.')

    def close(self):
        self.stop_event.set()
        self.thread.join()


def execute(account, force=False):
    execution = acquire(account, force=force)
    if execution is None:
        return None
    heartbeat = LeaseHeartbeat(execution)
    heartbeat.start()
    report = {}
    status = 'failed'
    error = ''
    try:
        limit = positive_setting('CONTENT_AGENT_RUN_LIMIT', 10)
        report = ContentOrchestrator().run(
            account=account, research_limit=limit, article_limit=limit,
            guard=heartbeat.guard, continue_on_collection_error=True,
        )
        heartbeat.guard()
        failed = any(isinstance(value, dict) and value.get('failed', 0) for value in report.values())
        status = 'partial' if failed else 'completed'
    except Exception as exc:
        error = str(exc)
        logger.exception('Content-agent execution failed for account %s.', account.pk)
    finally:
        heartbeat.close()
        now = timezone.now()
        AgentExecution.objects.filter(pk=execution.pk, status='running').update(
            status=status, finished_at=now, report=report, error_message=error)
        AgentScheduleLease.objects.filter(account=account, token=execution.token).update(token='', expires_at=None)
    return {'status': status, 'report': report, 'error': error}
