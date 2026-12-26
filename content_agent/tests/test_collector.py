from unittest.mock import patch

from django.test import TestCase

from content_agent.models import (
    SourceAccount,
    SourcePost,
    ContentJob,
    ContentAnalysis,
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

        self.analyzer_patcher = patch(
            "content_agent.services.content_analyzer."
            "ContentAnalyzer.analyze"
        )

        self.mock_analyze = self.analyzer_patcher.start()
        self.addCleanup(self.analyzer_patcher.stop)

        self.mock_analyze.side_effect = [
            self.analysis_result("RESEARCH"),
            self.analysis_result("RESEARCH"),
        ]

    def analysis_result(self, decision):
        is_research = decision == "RESEARCH"

        return {
            "decision": decision,
            "is_relevant": is_research,
            "topic": "فروش و بازاریابی" if is_research else "شخصی",
            "content_value": 80 if is_research else 10,
            "reason": "Mock analysis result",
            "confidence": "high",
            "review_required": False,
        }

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
        self.assertEqual(result["analyzed"], 2)

        self.assertSetEqual(
            set(
                SourcePost.objects.values_list(
                    "external_id", flat=True
                )
            ),
            {"102", "103"},
        )

        self.assertEqual(ContentAnalysis.objects.count(), 2)

        self.assertEqual(
            ContentAnalysis.objects.filter(
                decision="RESEARCH",
                status="completed",
            ).count(),
            2,
        )

        self.assertEqual(ContentJob.objects.count(), 2)
        self.assertEqual(self.mock_analyze.call_count, 2)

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

        self.assertEqual(first_result["analyzed"], 2)
        self.assertEqual(second_result["analyzed"], 0)

        self.assertEqual(SourcePost.objects.count(), 2)
        self.assertEqual(ContentAnalysis.objects.count(), 2)
        self.assertEqual(ContentJob.objects.count(), 2)

        # Duplicate posts must not trigger another AI call.
        self.assertEqual(self.mock_analyze.call_count, 2)

    @patch(
        "content_agent.services.collector."
        "OneAPIClient.get_user_tweets"
    )
    def test_rejected_posts_do_not_create_jobs(self, mock_get_tweets):
        mock_get_tweets.return_value = {
            "status": 200,
            "result": self.tweets,
        }

        self.mock_analyze.side_effect = [
            self.analysis_result("REJECT"),
            self.analysis_result("REJECT"),
        ]

        result = Collector().collect(self.account)

        self.assertEqual(result["created"], 2)
        self.assertEqual(result["analyzed"], 2)

        self.assertEqual(SourcePost.objects.count(), 2)

        self.assertEqual(
            ContentAnalysis.objects.filter(
                decision="REJECT",
                status="completed",
            ).count(),
            2,
        )

        self.assertEqual(ContentJob.objects.count(), 0)
        self.assertEqual(self.mock_analyze.call_count, 2)