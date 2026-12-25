from unittest.mock import patch

from django.test import TestCase

from content_agent.models import (
    SourceAccount,
    SourcePost,
    ContentJob,
)
from content_agent.services.collector import Collector


class CollectorTests(TestCase):

    def setUp(self):
        self.account = SourceAccount.objects.create(
            username="testuser",
            external_id="123456",
            is_active=True,
            initial_fetch_count=2,
        )

        self.tweets = [
            {
                "id_str": "101",
                "full_text": "Older tweet",
                "created_at": "Mon Jan 01 10:00:00 +0000 2024",
            },
            {
                "id_str": "102",
                "full_text": "Newest tweet",
                "created_at": "Wed Jan 03 10:00:00 +0000 2024",
            },
            {
                "id_str": "103",
                "full_text": "Middle tweet",
                "created_at": "Tue Jan 02 10:00:00 +0000 2024",
            },
        ]

    @patch(
        "content_agent.services.collector."
        "OneAPIClient.get_user_tweets"
    )
    def test_collects_newest_tweets(self, mock_get_tweets):
        mock_get_tweets.return_value = {
            "status": 200,
            "result": self.tweets,
        }

        result = Collector().collect(self.account)

        self.assertEqual(result["received"], 3)
        self.assertEqual(result["selected"], 2)
        self.assertEqual(result["created"], 2)

        self.assertSetEqual(
            set(SourcePost.objects.values_list(
                "external_id", flat=True
            )),
            {"102", "103"},
        )

        self.assertEqual(ContentJob.objects.count(), 2)

    @patch(
        "content_agent.services.collector."
        "OneAPIClient.get_user_tweets"
    )
    def test_does_not_create_duplicates(self, mock_get_tweets):
        mock_get_tweets.return_value = {
            "status": 200,
            "result": self.tweets,
        }

        collector = Collector()

        first_result = collector.collect(self.account)
        second_result = collector.collect(self.account)

        self.assertEqual(first_result["created"], 2)
        self.assertEqual(second_result["created"], 0)

        self.assertEqual(SourcePost.objects.count(), 2)
        self.assertEqual(ContentJob.objects.count(), 2)