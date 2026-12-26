from datetime import datetime
from email.utils import parsedate_to_datetime

from django.db import transaction

from content_agent.models import (
    SourceAccount,
    SourcePost,
    ContentJob,
)
from content_agent.services.one_api_client import OneAPIClient
from content_agent.services.content_analyzer import ContentAnalyzer

class Collector:

    def __init__(self):
        self.client = OneAPIClient()

    def collect(self, account: SourceAccount):
        if not account.is_active:
            raise ValueError("Source account is not active.")

        if not account.external_id:
            raise ValueError("Source account has no external ID.")

        response = self.client.get_user_tweets(account.external_id)
        raw_tweets = response.get("result") or []
        valid_tweets = []
        
        for tweet in raw_tweets:
            if not isinstance(tweet, dict):
                continue

            if not all(
                tweet.get(field)
                for field in ("id_str", "created_at", "full_text")
            ):
                continue

            try:
                published_at = parsedate_to_datetime(tweet["created_at"])
            except (TypeError, ValueError, OverflowError):
                continue

            if published_at is None:
                continue

            valid_tweets.append((tweet, published_at))

        # مرتب‌سازی از جدیدترین توییت به قدیمی‌ترین
        valid_tweets.sort(key=lambda item: item[1], reverse=True)

        tweets = [
            tweet
            for tweet, _ in valid_tweets[:account.initial_fetch_count]
        ]

        created_count = 0
        analyzed_count = 0
        skipped_count = 0
        failed_count = 0
        for tweet in tweets:
            tweet_id = str(tweet["id_str"])

            with transaction.atomic():

                source_post, created = SourcePost.objects.get_or_create(
                    external_id=tweet_id,
                    defaults={
                        "account": account,
                        "content": tweet.get("full_text", ""),
                        "url": (
                            f"https://x.com/"
                            f"{account.username}/status/{tweet_id}"
                        ),
                        "published_at": parsedate_to_datetime(
                            tweet["created_at"]
                        ),
                        "raw_data": tweet,
                    },
                )


                if created:
                    created_count += 1
            try:
                analyzer = ContentAnalyzer()

                analysis, processed = analyzer.analyze_post(
                    source_post
                )

                if processed:
                    analyzed_count += 1
                else:
                    skipped_count += 1

            except Exception:
                failed_count += 1

        return {
                "received": len(raw_tweets),
                "invalid": len(raw_tweets) - len(valid_tweets),
                "selected": len(tweets),
                "created": created_count,
                "analyzed": analyzed_count,
                "skipped": skipped_count,
                "failed": failed_count,
          }