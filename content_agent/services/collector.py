from email.utils import parsedate_to_datetime

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from content_agent.models import ContentAnalysis, SourceAccount, SourcePost
from content_agent.services.one_api_client import OneAPIClient
from content_agent.services.content_analyzer import ContentAnalyzer


class IncompleteTimelineError(RuntimeError):
    """The provider's bounded response cannot cover the checkpoint."""


class Collector:
    def __init__(self):
        self.client = OneAPIClient()

    @staticmethod
    def _parse_tweets(response):
        if not isinstance(response, dict) or response.get("status") != 200:
            raise ValueError("One-API did not return a successful response.")
        raw_tweets = response.get("result")
        if not isinstance(raw_tweets, list):
            raise ValueError("One-API returned an invalid tweets result.")

        valid_tweets = []
        seen_ids = set()
        for tweet in raw_tweets:
            if not isinstance(tweet, dict) or not all(
                tweet.get(field) for field in ("id_str", "created_at", "full_text")
            ):
                raise ValueError("One-API returned a malformed tweet.")
            try:
                published_at = parsedate_to_datetime(tweet["created_at"])
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("One-API returned an invalid tweet date.") from exc
            if published_at is None or timezone.is_naive(published_at):
                raise ValueError("One-API returned a tweet without an aware date.")
            tweet_id = str(tweet["id_str"])
            if tweet_id not in seen_ids:
                seen_ids.add(tweet_id)
                valid_tweets.append((tweet, published_at))
        valid_tweets.sort(key=lambda item: item[1], reverse=True)
        return raw_tweets, valid_tweets

    def collect(self, account: SourceAccount, guard=None):
        if not account.is_active:
            raise ValueError("Source account is not active.")
        if not account.external_id:
            raise ValueError("Source account has no external ID.")

        account = SourceAccount.objects.get(pk=account.pk)
        previous_fetch = account.last_fetched_at
        # Capture before the API call, so posts published during it are not lost.
        fetch_started_at = timezone.now()
        response = self.client.get_user_tweets(account.external_id)
        raw_tweets, valid_tweets = self._parse_tweets(response)

        if previous_fetch is None:
            selected = valid_tweets[:account.initial_fetch_count]
        else:
            selected = [
                (tweet, published_at) for tweet, published_at in valid_tweets
                if previous_fetch < published_at <= fetch_started_at
            ]

        # OneAPI exposes only a bounded latest-tweets response in this client.
        # Never advance over a gap that we can detect. A full response whose
        # oldest post is newer than the checkpoint may have omitted older posts.
        window = getattr(settings, "CONTENT_AGENT_TIMELINE_WINDOW", 100)
        if not isinstance(window, int) or window < 1:
            raise ValueError("CONTENT_AGENT_TIMELINE_WINDOW must be positive.")
        if len(raw_tweets) >= window:
            if previous_fetch is not None and valid_tweets[-1][1] > previous_fetch:
                raise IncompleteTimelineError(
                    "OneAPI response does not reach the last successful checkpoint; "
                    "checkpoint unchanged. Recover the missing posts before retrying."
                )
            if previous_fetch is None and account.initial_fetch_count > len(valid_tweets):
                raise IncompleteTimelineError("Initial fetch count exceeds the returned timeline.")

        if guard:
            guard()
        created_count = 0
        with transaction.atomic():
            current = SourceAccount.objects.select_for_update().get(pk=account.pk)
            if current.last_fetched_at != previous_fetch:
                raise RuntimeError("Collection checkpoint changed during fetch; retry required.")
            for tweet, published_at in selected:
                tweet_id = str(tweet["id_str"])
                _, created = SourcePost.objects.get_or_create(
                    external_id=tweet_id,
                    defaults={
                        "account": account,
                        "content": tweet["full_text"],
                        "url": f"https://x.com/{account.username}/status/{tweet_id}",
                        "published_at": published_at,
                        "raw_data": tweet,
                    },
                )
                created_count += int(created)

            # Concurrent older runs cannot move the checkpoint backwards.
            SourceAccount.objects.filter(pk=account.pk).filter(
                Q(last_fetched_at__isnull=True) | Q(last_fetched_at__lt=fetch_started_at)
            ).update(last_fetched_at=fetch_started_at, updated_at=timezone.now())

        # Retry failed/pending analyses and recover posts saved before a crash.
        # Completed analyses are not called again.
        pending_posts = SourcePost.objects.filter(account=account).filter(
            Q(analysis__isnull=True)
            | Q(analysis__status__in=[ContentAnalysis.Status.PENDING, ContentAnalysis.Status.FAILED])
        ).order_by("published_at", "pk")
        analyzed_count = skipped_count = failed_count = 0
        for source_post in pending_posts:
            if guard:
                guard()
            try:
                _, processed = ContentAnalyzer().analyze_post(source_post)
                if processed:
                    analyzed_count += 1
                else:
                    skipped_count += 1
            except Exception:
                failed_count += 1

        account.refresh_from_db(fields=["last_fetched_at", "updated_at"])
        return {
            "received": len(raw_tweets),
            "invalid": len(raw_tweets) - len(valid_tweets),
            "selected": len(selected),
            "created": created_count,
            "analyzed": analyzed_count,
            "skipped": skipped_count,
            "failed": failed_count,
        }
