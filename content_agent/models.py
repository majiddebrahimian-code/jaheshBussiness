from django.db import models


class SourceAccount(models.Model):
    """An X account monitored by the content agent."""

    username = models.CharField(max_length=100)
    external_id = models.CharField(
        max_length=100,
        unique=True,
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=True)
    initial_fetch_count = models.PositiveIntegerField(default=10)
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

