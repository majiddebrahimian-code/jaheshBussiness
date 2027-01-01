from django.db import models


class AgentExecution(models.Model):
    account = models.ForeignKey('content_agent.SourceAccount', on_delete=models.PROTECT, related_name='executions')
    token = models.CharField(max_length=36, unique=True)
    status = models.CharField(max_length=20, default='running', db_index=True)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    report = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True, default='')

    class Meta:
        ordering = ['-started_at']


class AgentScheduleLease(models.Model):
    account = models.OneToOneField('content_agent.SourceAccount', on_delete=models.PROTECT, related_name='schedule_lease')
    token = models.CharField(max_length=36, blank=True, default='')
    expires_at = models.DateTimeField(null=True, blank=True)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
