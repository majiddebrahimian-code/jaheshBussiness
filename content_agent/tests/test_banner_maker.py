import json
from types import SimpleNamespace
from unittest.mock import Mock

from django.test import SimpleTestCase

from content_agent.services.banner_maker import BannerMaker


class BannerMakerTests(SimpleTestCase):
    def setUp(self):
        self.client = Mock()
        self.client.DEFAULT_MODEL = "test-model"
        self.service = BannerMaker(client=self.client)
        self.article = {"title": "تفویض اختیار", "blocks": [
            {"heading": "", "paragraphs": [{"text": "اعتماد به تیم و واگذاری مسئولیت."}]}
        ]}
        self.result = {"central_concept": "اعتماد به تیم", "visual_metaphor": "سپردن مسئولیت",
                       "image_prompt": "A conceptual editorial scene of passing responsibility.",
                       "alt_text": "صحنه‌ای مفهومی از سپردن مسئولیت"}

    def response(self, value):
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=value))])

    def test_design_uses_article_and_adds_text_free_constraint(self):
        self.client.chat.return_value = self.response(json.dumps(self.result))
        output = self.service.design(self.article)
        self.assertIn(BannerMaker.TEXT_FREE_CONSTRAINT, output["image_prompt"])
        self.assertEqual(output["alt_text"], self.result["alt_text"])
        call = self.client.chat.call_args.kwargs
        self.assertEqual(json.loads(call["messages"][1]["content"])["title"], self.article["title"])
        self.assertEqual(call["response_format"], {"type": "json_object"})

    def test_rejects_missing_or_extra_fields(self):
        for value in ({}, {**self.result, "extra": "x"}):
            with self.assertRaises(ValueError):
                self.service.validate_result(value)

    def test_rejects_empty_field(self):
        with self.assertRaises(ValueError):
            self.service.validate_result({**self.result, "alt_text": "  "})

    def test_rejects_malformed_model_response(self):
        self.client.chat.return_value = self.response("not json")
        with self.assertRaisesRegex(ValueError, "Malformed"):
            self.service.design(self.article)

    def test_rejects_empty_article_before_calling_model(self):
        with self.assertRaises(ValueError):
            self.service.design({"title": "عنوان", "blocks": []})
        self.client.chat.assert_not_called()
