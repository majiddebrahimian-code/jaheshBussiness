from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.utils import timezone

from blog.models import Post, Category
from content_agent.models import (
    ArticleRevision, ContentJob, ContentJobRevision, GeneratedAsset,
    SourceAccount, SourcePost,
)
from content_agent.services.draft_creator import DraftCreator


class DraftCreatorTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="مقاله", slug="maghale")
        self.user = get_user_model().objects.create_user(username="maede_author")
        self.config = override_settings(CONTENT_AGENT_AUTHOR_ID=self.user.pk)
        self.config.enable()
        self.addCleanup(self.config.disable)
        account = SourceAccount.objects.create(username="source", external_id="100")
        source = SourcePost.objects.create(
            account=account, external_id="101", content="source",
            url="https://example.com/post", published_at=timezone.now(),
        )
        self.job = ContentJob.objects.create(source_post=source)
        self.article = {
            "title": "مقاله مذاکره",
            "blocks": [
                {"section": "introduction", "heading": "", "paragraphs": [
                    {"text": "متن <script>unsafe</script>", "citation_numbers": [1]}
                ]},
                {"section": "body", "heading": "پرسش باز", "heading_level": 2,
                 "paragraphs": [{"text": "متن دوم", "citation_numbers": []}]},
                {"section": "conclusion", "heading": "", "paragraphs": [
                    {"text": "جمع‌بندی", "citation_numbers": []}]},
            ],
        }
        self.llmo = ContentJobRevision.objects.create(
            job=self.job, stage=ContentJob.Stage.LLMO, iteration=1,
            output_data={"llmo_status": "optimized", "optimized_article": self.article,
                "seo_report": {"slug": "مقاله-مذاکره", "seo_title": "عنوان SEO",
                    "seo_description": "توضیحات", "focus_keyword": "مذاکره"},
                "citations": [{"number": 1, "title": "منبع", "url": "https://example.com/source"}],
                "further_reading": [{"title": "بیشتر", "url": "https://example.com/more"}]},
        )
        self.asset = GeneratedAsset(job=self.job, metadata={})
        self.asset.image.save("test.png", ContentFile(b"test"), save=False)
        self.asset.save()
        self.addCleanup(self.asset.image.delete, False)
        self.final = ContentJobRevision.objects.create(
            job=self.job, stage=ContentJob.Stage.FINAL_ASSESSMENT, iteration=1,
            output_data={"status": "assessed", "decision": "ready_for_review",
                "validation": {"passed": True},
                "provenance": {"llmo_revision_id": self.llmo.pk, "banner_asset_id": self.asset.pk}},
        )
        self.service = DraftCreator()

    def test_publishes_with_snapshot_and_completes_job(self):
        result = self.service.create_for_job(self.job.pk)
        post = result["post"]
        self.assertTrue(result["created"])
        self.assertEqual(post.status, Post.Status.PUBLISHED)
        self.assertEqual(post.author, self.user)
        self.assertEqual(post.category, self.category)
        self.assertEqual(post.image.name, self.asset.image.name)
        self.assertEqual(post.focus_keyword, "مذاکره")
        self.assertIn("&lt;script&gt;", post.body)
        self.assertIn('<sup><a href="#reference-1">[1]</a></sup>', post.body)
        self.assertIn("مطالعه بیشتر", post.body)
        self.job.refresh_from_db()
        self.assertEqual(self.job.current_stage, ContentJob.Stage.COMPLETED)
        self.assertEqual(self.job.status, ContentJob.Status.PUBLISHED)
        self.assertEqual(self.job.post, post)
        revision = ArticleRevision.objects.get(post=post)
        self.assertEqual(revision.version, 1)
        self.assertEqual(revision.revision_type, ArticleRevision.RevisionType.AI_GENERATED)
        self.assertEqual(revision.snapshot["llmo_revision_id"], self.llmo.pk)
        self.assertEqual(revision.snapshot["category_id"], self.category.pk)

    def test_idempotent(self):
        first = self.service.create_for_job(self.job.pk)
        second = self.service.create_for_job(self.job.pk)
        self.assertFalse(second["created"])
        self.assertEqual(first["post"].pk, second["post"].pk)
        self.assertEqual(Post.objects.count(), 1)
        self.assertEqual(ArticleRevision.objects.count(), 1)

    def test_allows_needs_revision(self):
        self.final.output_data["decision"] = "needs_revision"
        self.final.save()
        result = self.service.create_for_job(self.job.pk)
        self.assertEqual(result["post"].status, Post.Status.PUBLISHED)

    def test_missing_author_rolls_back(self):
        with override_settings(CONTENT_AGENT_AUTHOR_ID=None):
            with self.assertRaisesMessage(ValueError, "not configured"):
                self.service.create_for_job(self.job.pk)
        self.assertFalse(Post.objects.exists())
        self.assertFalse(ArticleRevision.objects.exists())

    def test_slug_collision(self):
        Post.objects.create(title="other", slug="مقاله-مذاکره", body="x", author=self.user)
        with self.assertRaisesMessage(ValueError, "Possible duplicate"):
            self.service.create_for_job(self.job.pk)
        self.assertEqual(Post.objects.count(), 1)

    def test_stale_assessment_is_rejected(self):
        self.final.output_data["provenance"]["llmo_revision_id"] = 999999
        self.final.save()
        with self.assertRaisesMessage(ValueError, "latest LLMO"):
            self.service.create_for_job(self.job.pk)

    def test_missing_banner_is_rejected(self):
        with patch.object(self.asset.image.storage, "exists", return_value=False):
            with self.assertRaisesMessage(ValueError, "missing from storage"):
                self.service.create_for_job(self.job.pk)

    def test_unknown_citation_rejected(self):
        self.article["blocks"][0]["paragraphs"][0]["citation_numbers"] = [99]
        self.llmo.output_data["optimized_article"] = self.article
        self.llmo.save()
        with self.assertRaisesMessage(ValueError, "unknown citation"):
            self.service.create_for_job(self.job.pk)

    def test_snapshot_failure_rolls_back_post(self):
        with patch("content_agent.services.draft_creator.ArticleRevision.objects.create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.service.create_for_job(self.job.pk)
        self.assertFalse(Post.objects.exists())
        self.job.refresh_from_db()
        self.assertIsNone(self.job.post_id)
