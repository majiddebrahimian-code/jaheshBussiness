from datetime import timedelta
from email.utils import format_datetime
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from content_agent.models import (
    AgentExecution, AgentScheduleLease, ContentAnalysis, ContentJob, SourceAccount, SourcePost,
)
from content_agent.services.collector import Collector, IncompleteTimelineError
from content_agent.services.scheduler import acquire, execute


class SchedulerTests(TestCase):
    def setUp(self):
        self.account = SourceAccount.objects.create(username='schedule', external_id='987', is_active=True)

    def test_force_does_not_override_active_lease(self):
        first = acquire(self.account, force=True)
        self.assertIsNotNone(first)
        self.assertIsNone(acquire(self.account, force=True))

    def test_interval_skips_completed_attempt(self):
        AgentScheduleLease.objects.create(account=self.account, last_attempt_at=timezone.now())
        self.assertIsNone(acquire(self.account))
        self.assertIsNotNone(acquire(self.account, force=True))

    def test_expired_execution_recovers_processing_jobs(self):
        old = timezone.now() - timedelta(hours=2)
        AgentScheduleLease.objects.create(account=self.account, token='old', expires_at=old)
        AgentExecution.objects.create(account=self.account, token='old', started_at=old)
        post = SourcePost.objects.create(account=self.account, external_id='post', content='x', url='https://x.com/s/status/1', published_at=old)
        job = ContentJob.objects.create(source_post=post, status=ContentJob.Status.PROCESSING)
        analysis = ContentAnalysis.objects.create(source_post=post, status=ContentAnalysis.Status.PROCESSING)
        new = acquire(self.account, force=True)
        self.assertIsNotNone(new)
        job.refresh_from_db(); analysis.refresh_from_db()
        self.assertEqual(job.status, ContentJob.Status.PENDING)
        self.assertEqual(analysis.status, ContentAnalysis.Status.PENDING)
        self.assertTrue(AgentExecution.objects.filter(token='old', status='interrupted').exists())

    @patch('content_agent.services.scheduler.ContentOrchestrator')
    def test_report_is_persisted_and_lease_released(self, orchestrator):
        orchestrator.return_value.run.return_value = {'collection': {'failed': 0}, 'publications': {'completed': 1, 'failed': 0}}
        result = execute(self.account, force=True)
        self.assertEqual(result['status'], 'completed')
        execution = AgentExecution.objects.get()
        self.assertEqual(execution.report['publications']['completed'], 1)
        self.assertIsNotNone(execution.finished_at)
        self.assertEqual(AgentScheduleLease.objects.get().token, '')

    @patch('content_agent.services.scheduler.ContentOrchestrator')
    def test_partial_report_is_recorded(self, orchestrator):
        orchestrator.return_value.run.return_value = {'collection': {'failed': 1}}
        self.assertEqual(execute(self.account, force=True)['status'], 'partial')

    @patch('content_agent.services.scheduler.ContentOrchestrator')
    def test_exception_is_recorded(self, orchestrator):
        orchestrator.return_value.run.side_effect = RuntimeError('temporary failure')
        result = execute(self.account, force=True)
        self.assertEqual(result['status'], 'failed')
        self.assertIn('temporary failure', AgentExecution.objects.get().error_message)

    @override_settings(CONTENT_AGENT_TIMELINE_WINDOW=3)
    @patch('content_agent.services.collector.OneAPIClient.get_user_tweets')
    def test_full_window_without_checkpoint_coverage_does_not_advance(self, fetch):
        previous = timezone.now() - timedelta(days=10)
        self.account.last_fetched_at = previous
        self.account.save()
        now = timezone.now()
        fetch.return_value = {'status': 200, 'result': [
            {'id_str': str(i), 'full_text': 'x', 'created_at': format_datetime(now - timedelta(hours=i))}
            for i in range(3)
        ]}
        with self.assertRaises(IncompleteTimelineError):
            Collector().collect(self.account)
        self.account.refresh_from_db()
        self.assertEqual(self.account.last_fetched_at, previous)
        self.assertFalse(self.account.posts.exists())

    @override_settings(CONTENT_AGENT_TIMELINE_WINDOW=3)
    @patch('content_agent.services.collector.ContentAnalyzer.analyze_post')
    @patch('content_agent.services.collector.OneAPIClient.get_user_tweets')
    def test_full_window_reaching_checkpoint_is_safe(self, fetch, analyze):
        now = timezone.now()
        previous = now - timedelta(hours=2, minutes=30)
        self.account.last_fetched_at = previous
        self.account.save()
        fetch.return_value = {'status': 200, 'result': [
            {'id_str': str(i), 'full_text': 'x', 'created_at': format_datetime(now - timedelta(hours=i))}
            for i in range(3)
        ]}
        analyze.return_value = (None, True)
        result = Collector().collect(self.account)
        self.assertEqual(result['selected'], 2)
        self.account.refresh_from_db()
        self.assertGreater(self.account.last_fetched_at, previous)
