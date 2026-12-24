from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from datetime import timedelta

from .models import Post


class PostLifecycleTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("author", password="test-pass")

    def make_post(self, **kwargs):
        defaults = {
            "title": "A post",
            "slug": "a-post",
            "author": self.user,
            "body": "Body",
        }
        defaults.update(kwargs)
        return Post.objects.create(**defaults)

    def test_trash_and_restore_preserves_the_original_status(self):
        post = self.make_post(status=Post.Status.DRAFT)

        post.move_to_trash(self.user)
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.TRASHED)
        self.assertEqual(post.status_before_trash, Post.Status.DRAFT)
        self.assertEqual(post.deleted_by, self.user)

        post.restore_from_trash()
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.DRAFT)
        self.assertIsNone(post.deleted_at)
        self.assertIsNone(post.deleted_by)

    def test_visible_to_visitors_excludes_future_and_trashed_posts(self):
        visible = self.make_post(
            title="Visible", slug="visible", status=Post.Status.PUBLISHED, publish=timezone.now()
        )
        scheduled_past = self.make_post(
            title="Scheduled past", slug="scheduled-past", status=Post.Status.SCHEDULED,
            publish=timezone.now() - timedelta(minutes=1),
        )
        future = self.make_post(
            title="Future", slug="future", status=Post.Status.SCHEDULED,
            publish=timezone.now() + timedelta(days=1),
        )
        trashed = self.make_post(
            title="Trashed", slug="trashed", status=Post.Status.PUBLISHED, publish=timezone.now()
        )
        trashed.move_to_trash(self.user)

        self.assertEqual(
            set(Post.objects.visible_to_visitors()),
            {visible, scheduled_past},
        )
        self.assertNotIn(future, Post.objects.visible_to_visitors())
