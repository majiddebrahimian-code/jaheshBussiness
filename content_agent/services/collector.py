from datetime import datetime
from email.utils import parsedate_to_datetime

from django.db import transaction

from content_agent.models import (
    SourceAccount,
    SourcePost,
    ContentJob,
)
from content_agent.services.one_api_client import OneAPIClient


class Collector:

    def __init__(self):
        self.client = OneAPIClient()

    def collect(self, account: SourceAccount):
        if not account.is_active:
            raise ValueError("Source account is not active.")

        if not account.external_id:
            raise ValueError("Source account has no external ID.")

        response = self.client.get_user_tweets(account.external_id)
        tweets = response.get("result", [])

        # مرتب‌سازی از جدیدترین توییت به قدیمی‌ترین
        tweets = sorted(
            tweets,
            key=lambda tweet: parsedate_to_datetime(
                tweet["created_at"]
            ),
            reverse=True,
        )

        tweets = tweets[:account.initial_fetch_count]

        created_count = 0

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

                ContentJob.objects.get_or_create(
                    source_post=source_post
                )

                if created:
                    created_count += 1

        return {
            "received": len(response.get("result", [])),
            "selected": len(tweets),
            "created": created_count,
        }