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
from content_agent.services.draft_creator import ArticlePublisher
from content_agent.services.content_orchestrator import ContentOrchestrator


class AutoPublicationTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="مقاله", slug="maghale")
        self.user = get_user_model().objects.create_user(username="auto_author")
        self.config = override_settings(CONTENT_AGENT_AUTHOR_ID=self.user.pk)
        self.config.enable()
        self.addCleanup(self.config.disable)
        self.account = SourceAccount.objects.create(username="source", external_id="100")
        self.job = self.new_job("101")
        self.article = {"title": "مقاله مذاکره", "blocks": [
            {"section": "introduction", "paragraphs": [
                {"text": "متن مقاله", "citation_numbers": []}
            ]}
        ]}
        self.llmo = ContentJobRevision.objects.create(
            job=self.job, stage=ContentJob.Stage.LLMO, iteration=1,
            output_data={"llmo_status": "optimized", "optimized_article": self.article,
                "seo_report": {"slug": "مقاله-مذاکره", "seo_title": "عنوان",
                    "seo_description": "توضیحات", "focus_keyword": "مذاکره"},
                "citations": [], "further_reading": []},
        )
        self.asset = GeneratedAsset(job=self.job, metadata={})
        self.asset.image.save("auto_test.png", ContentFile(b"test"), save=False)
        self.asset.save()
        self.addCleanup(self.asset.image.delete, False)
        self.final = ContentJobRevision.objects.create(
            job=self.job, stage=ContentJob.Stage.FINAL_ASSESSMENT, iteration=1,
            output_data={"status": "assessed", "decision": "needs_revision",
                "validation": {"passed": True}, "policy_issues": ["Keyword missing"],
                "provenance": {"llmo_revision_id": self.llmo.pk,
                               "banner_asset_id": self.asset.pk}},
        )

    def new_job(self, external_id):
        source = SourcePost.objects.create(account=self.account, external_id=external_id,
            content="source", url="https://example.com/post", published_at=timezone.now())
        return ContentJob.objects.create(source_post=source)

    def test_needs_revision_publishes_with_snapshot_and_is_idempotent(self):
        service = ArticlePublisher()
        first = service.publish_for_job(self.job.pk)
        second = service.publish_for_job(self.job.pk)
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        post = first["post"]
        self.assertEqual(post.status, Post.Status.PUBLISHED)
        self.assertEqual(post.author, self.user)
        self.assertEqual(post.category, self.category)
        self.assertEqual(post.image.name, self.asset.image.name)
        self.assertLessEqual(post.publish, timezone.now())
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, ContentJob.Status.PUBLISHED)
        self.assertEqual(self.job.current_stage, ContentJob.Stage.COMPLETED)
        self.assertIsNotNone(self.job.completed_at)
        self.assertEqual(self.job.post_id, post.pk)
        snapshot = ArticleRevision.objects.get(post=post).snapshot
        self.assertEqual(snapshot["category_id"], self.category.pk)
        self.assertEqual(snapshot["assessment_decision"], "needs_revision")
        self.assertEqual(snapshot["policy_issues"], ["Keyword missing"])
        self.assertEqual(Post.objects.count(), 1)

    def test_missing_category_does_not_publish(self):
        self.category.delete()
        with self.assertRaises(Category.DoesNotExist):
            ArticlePublisher().publish_for_job(self.job.pk)
        self.assertFalse(Post.objects.exists())
        self.job.refresh_from_db()
        self.assertIsNone(self.job.post_id)

    def test_invalid_assessment_does_not_publish(self):
        self.final.output_data["validation"]["passed"] = False
        self.final.save()
        with self.assertRaisesMessage(ValueError, "validation did not pass"):
            ArticlePublisher().publish_for_job(self.job.pk)
        self.assertFalse(Post.objects.exists())

    def test_duplicate_title_does_not_publish(self):
        Post.objects.create(title=self.article["title"], slug="different-slug",
                            body="existing", author=self.user)
        with self.assertRaisesMessage(ValueError, "Possible duplicate"):
            ArticlePublisher().publish_for_job(self.job.pk)
        self.assertEqual(Post.objects.count(), 1)
        self.job.refresh_from_db()
        self.assertIsNone(self.job.post_id)

    def test_duplicate_slug_does_not_publish(self):
        Post.objects.create(title="different title", slug="مقاله-مذاکره",
                            body="existing", author=self.user)
        with self.assertRaisesMessage(ValueError, "Possible duplicate"):
            ArticlePublisher().publish_for_job(self.job.pk)
        self.assertEqual(Post.objects.count(), 1)

    def test_snapshot_failure_rolls_back_publication(self):
        with patch("content_agent.services.draft_creator.ArticleRevision.objects.create",
                   side_effect=RuntimeError("snapshot failed")):
            with self.assertRaises(RuntimeError):
                ArticlePublisher().publish_for_job(self.job.pk)
        self.assertFalse(Post.objects.exists())
        self.job.refresh_from_db()
        self.assertIsNone(self.job.post_id)

    def test_orchestrator_advances_needs_revision(self):
        self.job.current_stage = ContentJob.Stage.FINAL_ASSESSMENT
        self.job.save()
        with patch("content_agent.services.content_orchestrator.FinalAssessment") as cls:
            cls.return_value.assess_job.return_value = {"revision": self.final}
            self.assertEqual(ContentOrchestrator().process_final_assessment_job(self.job.pk),
                             "completed")
        self.job.refresh_from_db()
        self.assertEqual(self.job.current_stage, ContentJob.Stage.DRAFT_CREATION)
        self.assertEqual(self.job.status, ContentJob.Status.PENDING)

    def test_orchestrator_publishes_and_completes(self):
        self.job.current_stage = ContentJob.Stage.DRAFT_CREATION
        self.job.save()
        self.assertEqual(ContentOrchestrator().process_publication_job(self.job.pk), "completed")
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, ContentJob.Status.PUBLISHED)
        self.assertEqual(self.job.post.status, Post.Status.PUBLISHED)
        self.assertEqual(ContentOrchestrator().process_publication_job(self.job.pk), "skipped")
