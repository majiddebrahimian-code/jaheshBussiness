from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from blog.models import Comment, Post
from website.models import Career, ContactUs, Newsletter, SiteSetting
from .models import AuditLog


class BlogDashboardTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            "editor", password="test-pass", is_staff=True
        )
        blog_group, _ = Group.objects.get_or_create(name="blog_access")
        self.user.groups.add(blog_group)
        self.client.force_login(self.user)
        self.post = Post.objects.create(
            title="Dashboard post",
            slug="dashboard-post",
            author=self.user,
            body="Body",
            status=Post.Status.PUBLISHED,
            publish=timezone.now(),
        )

    def test_post_delete_moves_the_post_to_trash_and_creates_an_audit_entry(self):
        response = self.client.post(reverse("dashboard:post_delete", args=[self.post.pk]))
        self.assertRedirects(response, reverse("dashboard:post_list"))

        self.post.refresh_from_db()
        self.assertEqual(self.post.status, Post.Status.TRASHED)
        self.assertIsNotNone(self.post.deleted_at)
        self.assertTrue(
            AuditLog.objects.filter(action="blog.post.trashed", object_id=self.post.pk).exists()
        )

    def test_restore_requires_post_and_restores_a_trashed_post(self):
        self.post.move_to_trash(self.user)
        url = reverse("dashboard:post_restore", args=[self.post.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        response = self.client.post(url)
        self.assertRedirects(response, reverse("dashboard:post_trash"))

        self.post.refresh_from_db()
        self.assertEqual(self.post.status, Post.Status.PUBLISHED)
        self.assertTrue(
            AuditLog.objects.filter(action="blog.post.restored", object_id=self.post.pk).exists()
        )

    def test_comment_status_changes_require_post_and_are_audited(self):
        comment = Comment.objects.create(post=self.post, name="Reader", email="reader@example.com", body="Hello")
        url = reverse("dashboard:comment_approve", args=[comment.pk])
        self.assertEqual(self.client.get(url).status_code, 405)

        response = self.client.post(url)
        self.assertRedirects(response, reverse("dashboard:comment_list"))
        comment.refresh_from_db()
        self.assertEqual(comment.status, "approved")
        self.assertTrue(
            AuditLog.objects.filter(action="blog.comment.approved", object_id=comment.pk).exists()
        )

    def test_staff_viewers_can_read_posts_but_cannot_manage_them(self):
        viewer = get_user_model().objects.create_user(
            "viewer", password="test-pass", is_staff=True
        )
        self.client.force_login(viewer)

        self.assertEqual(self.client.get(reverse("dashboard:post_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:post_create")).status_code, 403)
        self.assertEqual(
            self.client.post(reverse("dashboard:post_delete", args=[self.post.pk])).status_code,
            403,
        )

    def test_website_settings_require_website_access_and_are_audited(self):
        url = reverse("dashboard:site_setting")
        self.assertEqual(self.client.get(url).status_code, 403)

        website_group, _ = Group.objects.get_or_create(name="website_access")
        self.user.groups.add(website_group)
        get_response = self.client.get(url)
        self.assertEqual(get_response.status_code, 200)

        # A browser submits the form's populated default fields as well.
        form = get_response.context["form"]
        post_data = {}
        for name, field in form.fields.items():
            value = form[name].value()
            if value is not None and not field.disabled:
                post_data[name] = value

        post_data.update({
            "footer_email": "site@example.com",
            "video_intro_body": "Introduction",
        })
        response = self.client.post(url, post_data)
        if response.status_code != 302:
            bound_form = response.context.get("form") if response.context else None
            self.fail(
                f"Website settings POST returned HTTP {response.status_code} "
                f"instead of 302. Form errors: "
                f"{bound_form.errors.as_json() if bound_form is not None else 'No form in response context'}"
            )
        self.assertRedirects(response, url)
        self.assertTrue(SiteSetting.objects.filter(footer_email="site@example.com").exists())
        self.assertTrue(AuditLog.objects.filter(action="website.settings.created").exists())

    def test_all_website_content_sections_require_access_and_record_changes(self):
        section_urls = [
            reverse("dashboard:counter"),
            reverse("dashboard:team_list"),
            reverse("dashboard:service_list"),
            reverse("dashboard:customer_list"),
            reverse("dashboard:aboutus_list"),
            reverse("dashboard:milestone_list"),
            reverse("dashboard:whyjoinus_list"),
        ]
        for url in section_urls:
            self.assertEqual(self.client.get(url).status_code, 403)

        website_group, _ = Group.objects.get_or_create(name="website_access")
        self.user.groups.add(website_group)
        for url in section_urls:
            self.assertEqual(self.client.get(url).status_code, 200)

        response = self.client.post(
            reverse("dashboard:team_create"),
            {"name": "Team Member", "role": "Designer"},
        )
        self.assertRedirects(response, reverse("dashboard:team_list"))
        self.assertTrue(AuditLog.objects.filter(action="website.team_member.created").exists())

    def test_messages_management_requires_access_and_audits_workflow_updates(self):
        contact = ContactUs.objects.create(
            name="Contact Sender", phone="09120000000", subject="Question", body="Message body"
        )
        contact_url = reverse("dashboard:contact_detail", args=[contact.pk])
        self.assertEqual(self.client.get(contact_url).status_code, 403)

        messages_group, _ = Group.objects.get_or_create(name="messages_access")
        self.user.groups.add(messages_group)
        self.assertEqual(self.client.get(reverse("dashboard:contact_list")).status_code, 200)
        self.assertEqual(self.client.get(contact_url).status_code, 200)

        response = self.client.post(contact_url, {
            "status": ContactUs.Status.ANSWERED,
            "assigned_to": self.user.pk,
            "internal_note": "Handled by support",
        })
        self.assertRedirects(response, reverse("dashboard:contact_list"))
        contact.refresh_from_db()
        self.assertEqual(contact.status, ContactUs.Status.ANSWERED)
        self.assertEqual(contact.assigned_to, self.user)
        self.assertTrue(AuditLog.objects.filter(action="messages.contact.updated", object_id=contact.pk).exists())

        career = Career.objects.create(
            name="Candidate", last_name="One", email="candidate@example.com", phone="09120000001", resume="resume.pdf"
        )
        career_url = reverse("dashboard:career_detail", args=[career.pk])
        response = self.client.post(career_url, {
            "status": Career.Status.INTERVIEW,
            "assigned_to": self.user.pk,
            "internal_note": "Invite to interview",
        })
        self.assertRedirects(response, reverse("dashboard:career_list"))
        self.assertTrue(AuditLog.objects.filter(action="messages.career.updated", object_id=career.pk).exists())

        newsletter = Newsletter.objects.create(email="member@example.com")
        toggle_url = reverse("dashboard:newsletter_toggle", args=[newsletter.pk])
        self.assertEqual(self.client.get(toggle_url).status_code, 405)
        self.assertRedirects(self.client.post(toggle_url), reverse("dashboard:newsletter_list"))
        newsletter.refresh_from_db()
        self.assertFalse(newsletter.is_active)
        self.assertTrue(AuditLog.objects.filter(action="messages.newsletter.deactivated", object_id=newsletter.pk).exists())
        export_response = self.client.get(reverse("dashboard:newsletter_export"))
        self.assertEqual(export_response.status_code, 200)
        self.assertIn(b"member@example.com", export_response.content)

    def test_user_management_requires_access_and_audits_user_creation(self):
        self.assertEqual(self.client.get(reverse("dashboard:user_list")).status_code, 403)
        users_group, _ = Group.objects.get_or_create(name="users_access")
        self.user.groups.add(users_group)
        self.assertEqual(self.client.get(reverse("dashboard:user_list")).status_code, 200)

        response = self.client.post(reverse("dashboard:user_create"), {
            "username": "new-manager",
            "email": "new-manager@example.com",
            "first_name": "New",
            "last_name": "Manager",
            "password1": "safe-test-pass-123",
            "password2": "safe-test-pass-123",
            "is_active": "on",
            "is_staff": "on",
            "access_messages_access": "on",
        })
        self.assertRedirects(response, reverse("dashboard:user_list"))
        created_user = get_user_model().objects.get(username="new-manager")
        self.assertTrue(AuditLog.objects.filter(action="users.user.created", object_id=created_user.pk).exists())
        response = self.client.post(reverse("dashboard:user_password_reset", args=[created_user.pk]), {
            "new_password1": "new-safe-pass-456",
            "new_password2": "new-safe-pass-456",
        })
        self.assertRedirects(response, reverse("dashboard:user_list"))
        created_user.refresh_from_db()
        self.assertTrue(created_user.check_password("new-safe-pass-456"))
        self.assertTrue(AuditLog.objects.filter(action="users.user.password_reset", object_id=created_user.pk).exists())
