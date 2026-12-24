from django.db import models
from django_summernote.fields import SummernoteTextField

# Create your models here.

from django.utils import timezone
from django.contrib.auth import get_user_model
from django.urls import reverse

# برای ایجاد اسلاگ (slug) خودکار از عنوان پست، از این تابع استفاده می‌کنیم
from django.utils.text import slugify

User = get_user_model()


class PostQuerySet(models.QuerySet):
    def active(self):
        return self.filter(deleted_at__isnull=True).exclude(status=Post.Status.TRASHED)

    def visible_to_visitors(self):
        return self.active().filter(
            status__in=[Post.Status.PUBLISHED, Post.Status.SCHEDULED],
            publish__lte=timezone.now(),
        )


class Category(models.Model):
    """مدل دسته‌بندی"""

    name = models.CharField(max_length=100, unique=True, verbose_name="نام دسته")
    slug = models.SlugField(
        max_length=100, unique=True, allow_unicode=True, verbose_name="اسلاگ"
    )

    class Meta:
        verbose_name = "دسته‌بندی"
        verbose_name_plural = "دسته‌بندی‌ها"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name, allow_unicode=True)
        super().save(*args, **kwargs)


class Post(models.Model):
    """مدل اصلی پست وبلاگ"""

    class Status(models.TextChoices):
        DRAFT = "draft", "پیش‌نویس"
        SCHEDULED = "scheduled", "زمان‌بندی‌شده"
        PUBLISHED = "published", "منتشرشده"
        TRASHED = "trashed", "سطل زباله"


    # --- فیلدهای اصلی ---
    title = models.CharField(max_length=250, verbose_name="عنوان")
    slug = models.SlugField(
        max_length=250, unique=True, allow_unicode=True, verbose_name="اسلاگ"
    )
    author = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="blog_posts",
        verbose_name="نویسنده",
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="posts",
        verbose_name="دسته‌بندی",
    )
    body = SummernoteTextField(verbose_name="متن اصلی")

    # --- فیلدهای رسانه‌ای (اختیاری) ---
    image = models.ImageField(
        upload_to="blog_images/%Y/%m/%d/",
        blank=True,
        null=True,
        verbose_name="تصویر شاخص",
    )

    # SEO fields for search engines and social sharing.
    seo_title = models.CharField(max_length=60, blank=True, verbose_name="\u0639\u0646\u0648\u0627\u0646 SEO")
    seo_description = models.CharField(max_length=160, blank=True, verbose_name="\u062a\u0648\u0636\u06cc\u062d\u0627\u062a \u0645\u062a\u0627")
    focus_keyword = models.CharField(max_length=120, blank=True, verbose_name="\u06a9\u0644\u0645\u0647 \u06a9\u0644\u06cc\u062f\u06cc \u06a9\u0627\u0646\u0648\u0646\u06cc")
    canonical_url = models.URLField(blank=True, verbose_name="URL \u06a9\u0627\u0646\u0648\u0646\u06cc")
    robots_index = models.BooleanField(default=True, verbose_name="\u0627\u062c\u0627\u0632\u0647 \u0627\u06cc\u0646\u062f\u06a9\u0633 \u062a\u0648\u0633\u0637 \u0645\u0648\u062a\u0648\u0631\u0647\u0627\u06cc \u062c\u0633\u062a\u062c\u0648")
    og_image = models.ImageField(upload_to="blog_seo/%Y/%m/%d/", blank=True, null=True, verbose_name="\u062a\u0635\u0648\u06cc\u0631 \u0627\u0634\u062a\u0631\u0627\u06a9\u200c\u06af\u0630\u0627\u0631\u06cc OG")

    # --- فیلدهای وضعیت و زمان ---
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
        verbose_name="Status",
    )
    publish = models.DateTimeField(default=timezone.now, verbose_name="زمان انتشار")
    created = models.DateTimeField(auto_now_add=True, verbose_name="تاریخ ایجاد")
    updated = models.DateTimeField(auto_now=True, verbose_name="آخرین بروزرسانی")
    deleted_at = models.DateTimeField(null=True, blank=True, verbose_name="Trashed at")
    deleted_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="trashed_blog_posts",
        verbose_name="Trashed by",
    )
    status_before_trash = models.CharField(max_length=16, blank=True, verbose_name="Status before trash")

    objects = PostQuerySet.as_manager()

    class Meta:
        ordering = ("-publish",)
        verbose_name = "پست"
        verbose_name_plural = "پست‌ها"

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title, allow_unicode=True)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("blog:post_detail", args=[self.pk])


    @property
    def is_visible(self):
        return (
            self.deleted_at is None
            and self.status in {self.Status.PUBLISHED, self.Status.SCHEDULED}
            and self.publish <= timezone.now()
        )

    def move_to_trash(self, user):
        if self.deleted_at is None:
            self.status_before_trash = self.status
        self.status = self.Status.TRASHED
        self.deleted_at = timezone.now()
        self.deleted_by = user
        self.save(update_fields=["status", "status_before_trash", "deleted_at", "deleted_by", "updated"])

    def restore_from_trash(self):
        self.status = self.status_before_trash or self.Status.DRAFT
        self.deleted_at = None
        self.deleted_by = None
        self.status_before_trash = ""
        self.save(update_fields=["status", "status_before_trash", "deleted_at", "deleted_by", "updated"])


class Comment(models.Model):
    STATUS_CHOICES = (
        ("pending", "در انتظار تایید"),
        ("approved", "تایید شده"),
        ("rejected", "رد شده"),
    )

    post = models.ForeignKey(
        Post, on_delete=models.CASCADE, related_name="comments", verbose_name="پست"
    )
    name = models.CharField(max_length=100, verbose_name="نام")
    email = models.EmailField(verbose_name="ایمیل")
    body = models.TextField(verbose_name="متن دیدگاه")
    status = models.CharField(
        max_length=10, choices=STATUS_CHOICES, default="pending", verbose_name="وضعیت"
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="تاریخ ثبت")

    class Meta:
        verbose_name = "دیدگاه"
        verbose_name_plural = "دیدگاه‌ها"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} - {self.post.title}"
