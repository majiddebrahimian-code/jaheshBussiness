import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

from django.test import TestCase, override_settings
from django.utils import timezone

from content_agent.models import (
    ContentJob, ContentJobRevision, GeneratedAsset, SourceAccount, SourcePost,
)
from content_agent.services.banner_maker import BannerMaker


class BannerMakerPersistenceTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.temp_media = tempfile.TemporaryDirectory()
        cls.media_override = override_settings(MEDIA_ROOT=cls.temp_media.name)
        cls.media_override.enable()
        cls.addClassCleanup(cls.temp_media.cleanup)
        cls.addClassCleanup(cls.media_override.disable)

    def setUp(self):
        account = SourceAccount.objects.create(username="banner_test")
        source = SourcePost.objects.create(
            account=account, external_id="banner-test-1", content="test",
            url="https://example.com/post", published_at=timezone.now(),
        )
        self.job = ContentJob.objects.create(
            source_post=source, current_stage=ContentJob.Stage.BANNER,
        )
        self.article = {
            "title": "عنوان مقاله",
            "blocks": [{"heading": "", "paragraphs": [{"text": "متن مقاله"}]}],
        }
        self.brief = {
            "central_concept": "مذاکره", "visual_metaphor": "گفت‌وگو",
            "image_prompt": "Business discussion. No text.",
            "alt_text": "دو مدیر در حال مذاکره",
        }
        self.generated = {
            "image_bytes": b"fake-image-bytes", "format": "PNG",
            "width": 1536, "height": 1024, "model": "image-model",
            "requested_size": "1536x1024", "quality": "high",
            "usage": {"input_tokens": 200, "output_tokens": 5000},
        }
        self.client = Mock()
        self.client.DEFAULT_MODEL = "designer-model"
        self.generator = Mock()
        self.generator.generate.return_value = self.generated
        self.maker = BannerMaker(client=self.client, image_generator=self.generator)

    def add_revision(self, article=None, iteration=1):
        return ContentJobRevision.objects.create(
            job=self.job, stage=ContentJob.Stage.LLMO, iteration=iteration,
            output_data={"optimized_article": self.article if article is None else article},
        )

    def test_generates_and_persists_banner_without_changing_job(self):
        revision = self.add_revision()
        with patch.object(self.maker, "design", return_value=self.brief) as design:
            result = self.maker.generate_for_job(self.job.pk)
        asset = result["asset"]
        self.assertTrue(result["created"])
        self.assertTrue(asset.image.storage.exists(asset.image.name))
        self.assertEqual(asset.status, GeneratedAsset.Status.GENERATED)
        self.assertEqual(asset.prompt, self.brief["image_prompt"])
        self.assertEqual(asset.metadata["alt_text"], self.brief["alt_text"])
        self.assertEqual(asset.metadata["llmo_revision_id"], revision.pk)
        self.assertEqual(asset.metadata["usage"], self.generated["usage"])
        self.assertEqual(asset.metadata["width"], 1536)
        design.assert_called_once_with(self.article, model="designer-model")
        self.generator.generate.assert_called_once_with(
            self.brief["image_prompt"], model=None, size=None, quality=None,
        )
        self.job.refresh_from_db()
        self.assertEqual(self.job.current_stage, ContentJob.Stage.BANNER)
        self.assertIsNone(self.job.post_id)

    def test_existing_asset_is_reused_without_api_calls(self):
        self.add_revision()
        with patch.object(self.maker, "design", return_value=self.brief):
            first = self.maker.generate_for_job(self.job.pk)
        self.generator.reset_mock()
        with patch.object(self.maker, "design") as design:
            second = self.maker.generate_for_job(self.job.pk)
        self.assertFalse(second["created"])
        self.assertEqual(first["asset"].pk, second["asset"].pk)
        design.assert_not_called()
        self.generator.generate.assert_not_called()
        self.assertEqual(GeneratedAsset.objects.count(), 1)

    def test_missing_revision_stops_before_api(self):
        with patch.object(self.maker, "design") as design:
            with self.assertRaisesRegex(ValueError, "no LLMO revision"):
                self.maker.generate_for_job(self.job.pk)
        design.assert_not_called()
        self.generator.generate.assert_not_called()

    def test_latest_revision_is_used(self):
        self.add_revision(iteration=1)
        latest_article = {**self.article, "title": "آخرین عنوان"}
        latest = self.add_revision(latest_article, iteration=2)
        with patch.object(self.maker, "design", return_value=self.brief) as design:
            result = self.maker.generate_for_job(self.job.pk)
        design.assert_called_once_with(latest_article, model="designer-model")
        self.assertEqual(result["asset"].metadata["llmo_revision_id"], latest.pk)

    def test_image_failure_does_not_persist_and_can_be_retried(self):
        self.add_revision()
        self.generator.generate.side_effect = RuntimeError("API failure")
        with patch.object(self.maker, "design", return_value=self.brief):
            with self.assertRaisesRegex(RuntimeError, "API failure"):
                self.maker.generate_for_job(self.job.pk)
        self.assertFalse(GeneratedAsset.objects.exists())
        self.generator.generate.side_effect = None
        with patch.object(self.maker, "design", return_value=self.brief):
            result = self.maker.generate_for_job(self.job.pk)
        self.assertTrue(result["created"])

    def test_database_failure_cleans_up_written_file(self):
        self.add_revision()
        with patch.object(self.maker, "design", return_value=self.brief), patch.object(
            GeneratedAsset, "save", side_effect=RuntimeError("DB failure")
        ):
            with self.assertRaisesRegex(RuntimeError, "DB failure"):
                self.maker.generate_for_job(self.job.pk)
        self.assertFalse(GeneratedAsset.objects.exists())
        self.assertEqual(list(Path(self.temp_media.name).rglob("*.png")), [])

    def test_missing_existing_image_is_not_silently_regenerated(self):
        self.add_revision()
        with patch.object(self.maker, "design", return_value=self.brief):
            result = self.maker.generate_for_job(self.job.pk)
        asset = result["asset"]
        asset.image.storage.delete(asset.image.name)
        self.generator.reset_mock()
        with patch.object(self.maker, "design") as design:
            with self.assertRaisesRegex(ValueError, "image is missing"):
                self.maker.generate_for_job(self.job.pk)
        design.assert_not_called()
        self.generator.generate.assert_not_called()

    def test_sdk_usage_is_converted_to_json(self):
        usage = Mock()
        usage.model_dump.return_value = {"input_tokens": 100, "output_tokens": 5000}
        self.assertEqual(
            self.maker._serialize_usage(usage),
            {"input_tokens": 100, "output_tokens": 5000},
        )
        usage.model_dump.assert_called_once_with(mode="json")
        self.assertIsNone(self.maker._serialize_usage(None))
