from django.core.management.base import BaseCommand
from blog.models import Post
from django.contrib.auth.models import User


class Command(BaseCommand):
    help = "Seed the database with sample posts"

    def handle(self, *args, **kwargs):
        # اطمینان از وجود یک کاربر (نویسنده)
        user, created = User.objects.get_or_create(username="admin")
        if created:
            user.set_password("admin123")
            user.save()

        # ایجاد پست‌های نمونه
        posts_data = [
            {
                "title": "اولین پست",
                "slug": "my-first-post",
                "body": "محتوا...",
                "status": "published",
            },
            {
                "title": "دومین پست",
                "slug": "my-second-post",
                "body": "محتوا...",
                "status": "published",
            },
        ]

        for post_data in posts_data:
            post, created = Post.objects.get_or_create(
                slug=post_data["slug"],
                defaults={
                    "title": post_data["title"],
                    "author": user,
                    "body": post_data["body"],
                    "status": post_data["status"],
                },
            )
            if created:
                self.stdout.write(
                    self.style.SUCCESS(f'پست "{post.title}" با موفقیت ساخته شد.')
                )
            else:
                self.stdout.write(
                    self.style.WARNING(f'پست "{post.title}" از قبل وجود داشت.')
                )
