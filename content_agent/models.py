from django.db import models
from django.conf import settings

class SourceAccount(models.Model):
    """An X account monitored by the content agent."""

    username = models.CharField(max_length=15)
    external_id = models.CharField(
        max_length=100,
        unique=True,
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=False)
    initial_fetch_count = models.PositiveIntegerField(default=10)
    last_fetched_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"@{self.username}"


class SourcePost(models.Model):
    """A source post collected from X."""

    account = models.ForeignKey(
        SourceAccount,
        on_delete=models.PROTECT,
        related_name="posts",
    )
    external_id = models.CharField(
        max_length=100,
        unique=True,
    )
    content = models.TextField()
    url = models.URLField(max_length=500)
    published_at = models.DateTimeField()
    collected_at = models.DateTimeField(auto_now_add=True)
    raw_data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-published_at"]

    def __str__(self):
        return f"{self.account.username} - {self.external_id}"

class ContentAnalysis(models.Model):
    """AI analysis result for a source post."""

    class Decision(models.TextChoices):
        RESEARCH = "RESEARCH", "Research"
        REJECT = "REJECT", "Reject"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    source_post = models.OneToOneField(
        SourcePost,
        on_delete=models.CASCADE,
        related_name="analysis",
    )

    decision = models.CharField(
        max_length=20,
        choices=Decision.choices,
        blank=True,
        default="",
    )

    topic = models.TextField(
        blank=True,
        default="",
    )

    content_value = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
    )

    reason = models.TextField(
        blank=True,
        default="",
    )

    raw_result = models.JSONField(
        default=dict,
        blank=True,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )

    error_message = models.TextField(
        blank=True,
        default="",
    )

    analyzed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Post #{self.source_post_id} - {self.status}"

class ContentJob(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        AWAITING_APPROVAL = "awaiting_approval", "Awaiting Approval"
        PUBLISHED = "published", "Published"
        FAILED = "failed", "Failed"

    class Stage(models.TextChoices):
        COLLECTING = "collecting", "Collecting"
        RESEARCHING = "researching", "Researching"
        VERIFYING_SOURCES = "verifying_sources", "Verifying Sources"
        WRITING = "writing", "Writing"
        REVIEWING = "reviewing", "Reviewing"
        SEO = "seo", "SEO"
        LLMO = "llmo", "LLMO"
        BANNER = "banner", "Banner Generation"
        FINAL_ASSESSMENT = "final_assessment", "Final Assessment"
        DRAFT_CREATION = "draft_creation", "Draft Creation"
        APPROVAL = "approval", "Approval"
        PUBLISHING = "publishing", "Publishing"
        COMPLETED = "completed", "Completed"

    source_post = models.OneToOneField(
        SourcePost,
        on_delete=models.PROTECT,
        related_name="content_job",
    )

    post = models.OneToOneField(
        "blog.Post",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="content_job",
    )

    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.PENDING,
    )

    current_stage = models.CharField(
        max_length=30,
        choices=Stage.choices,
        default=Stage.COLLECTING,
    )

    error_message = models.TextField(
        blank=True,
        default="",
    )

    started_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Job #{self.pk} - {self.status}"

class ContentJobRevision(models.Model):

    job = models.ForeignKey(
        ContentJob,
        on_delete=models.CASCADE,
        related_name="revisions",
    )

    stage = models.CharField(
        max_length=30,
        choices=ContentJob.Stage.choices,
    )

    iteration = models.PositiveIntegerField(default=1)

    output_data = models.JSONField(
        default=dict,
        blank=True,
    )

    feedback = models.TextField(
        blank=True,
        default="",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["stage", "iteration"]

        constraints = [
            models.UniqueConstraint(
                fields=["job", "stage", "iteration"],
                name="unique_job_stage_iteration",
            )
        ]

    def __str__(self):
        return (
            f"Job #{self.job_id} - "
            f"{self.stage} - "
            f"Iteration {self.iteration}"
        )

class ResearchSource(models.Model):

    class VerificationStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Rejected"

    job = models.ForeignKey(
        ContentJob,
        on_delete=models.CASCADE,
        related_name="research_sources",
    )

    title = models.CharField(max_length=500)

    url = models.URLField(max_length=500)

    publisher = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    verification_status = models.CharField(
        max_length=20,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING,
    )

    accessed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    notes = models.TextField(
        blank=True,
        default="",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

        constraints = [
            models.UniqueConstraint(
                fields=["job", "url"],
                name="unique_job_research_source",
            )
        ]

    def __str__(self):
        return f"{self.title} - {self.verification_status}"

class InternalLinkSuggestion(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        APPLIED = "applied", "Applied"

    job = models.ForeignKey(
        ContentJob,
        on_delete=models.CASCADE,
        related_name="internal_link_suggestions",
    )

    from_post = models.ForeignKey(
        "blog.Post",
        on_delete=models.PROTECT,
        related_name="outgoing_link_suggestions",
    )

    to_post = models.ForeignKey(
        "blog.Post",
        on_delete=models.PROTECT,
        related_name="incoming_link_suggestions",
    )

    anchor_text = models.CharField(max_length=255)

    rationale = models.TextField(
        blank=True,
        default="",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_link_suggestions",
    )

    reviewed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

        constraints = [
            models.UniqueConstraint(
                fields=["job", "from_post", "to_post"],
                name="unique_job_internal_link",
            ),
            models.CheckConstraint(
                condition=~models.Q(from_post=models.F("to_post")),
                name="prevent_self_internal_link",
            ),
        ]

    def __str__(self):
        return f"{self.from_post_id} → {self.to_post_id}"

class ArticleRevision(models.Model):

    class RevisionType(models.TextChoices):
        AI_GENERATED = "ai_generated", "AI Generated"
        AI_REVISED = "ai_revised", "AI Revised"
        MANAGER_EDITED = "manager_edited", "Manager Edited"
        RESTORED = "restored", "Restored"

    post = models.ForeignKey(
        "blog.Post",
        on_delete=models.CASCADE,
        related_name="revisions"
    )

    version = models.PositiveIntegerField()

    revision_type = models.CharField(
        max_length=30,
        choices=RevisionType.choices
    )

    snapshot = models.JSONField()

    change_summary = models.TextField(
        blank=True,
        default=""
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="article_revisions"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["post", "-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["post", "version"],
                name="unique_article_revision_version"
            )
        ]

    def __str__(self):
        return f"{self.post.title} - v{self.version}"

class GeneratedAsset(models.Model):

    class Status(models.TextChoices):
        GENERATED = "generated", "Generated"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    job = models.OneToOneField(
        ContentJob,
        on_delete=models.CASCADE,
        related_name="generated_asset"
    )

    image = models.ImageField(
        upload_to="content_agent/banners/"
    )

    prompt = models.TextField(
        blank=True,
        default=""
    )

    metadata = models.JSONField(
        default=dict,
        blank=True
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.GENERATED
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Banner - Job {self.job_id}"

class NotificationLog(models.Model):

    class NotificationType(models.TextChoices):
        APPROVAL_REQUEST = "approval_request", "Approval Request"
        PUBLISHED = "published", "Article Published"
        FAILED = "failed", "Workflow Failed"

    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        DASHBOARD = "dashboard", "Dashboard"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    job = models.ForeignKey(
        ContentJob,
        on_delete=models.CASCADE,
        related_name="notifications"
    )

    notification_type = models.CharField(
        max_length=30,
        choices=NotificationType.choices
    )

    channel = models.CharField(
        max_length=20,
        choices=Channel.choices
    )

    recipient = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    subject = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    message = models.TextField()

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )

    error_message = models.TextField(
        blank=True,
        default=""
    )

    sent_at = models.DateTimeField(
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.job_id} - {self.notification_type} - {self.status}"


# Registered with Django and kept separate from the existing pipeline models.
from .scheduling_models import AgentExecution, AgentScheduleLease
