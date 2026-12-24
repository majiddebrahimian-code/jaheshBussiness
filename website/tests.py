from django.test import TestCase
from django.urls import reverse

from .models import ContactUs, Service


class PublicHomepageTests(TestCase):
    def test_homepage_renders_the_new_public_design_and_services(self):
        Service.objects.create(title="استراتژی رشد", desc="توضیح کوتاه", body="متن کامل")
        response = self.client.get(reverse("index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "سه محور برای رشد پایدار")
        self.assertContains(response, "استراتژی رشد")

    def test_homepage_contact_form_creates_a_contact_message(self):
        response = self.client.post(reverse("index"), {
            "name": "نمونه کاربر",
            "phone": "09120000000",
            "subject": "درخواست مشاوره",
            "body": "برای رشد کسب‌وکارم راهنمایی می‌خواهم.",
        })
        self.assertRedirects(response, reverse("index"))
        self.assertTrue(ContactUs.objects.filter(subject="درخواست مشاوره").exists())
