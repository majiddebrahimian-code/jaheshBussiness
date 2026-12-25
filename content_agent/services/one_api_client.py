import os
import requests


class OneAPIClient:

    BASE_URL = "https://api.one-api.ir/twitter/v1/"

    def __init__(self):
        self.token = os.environ.get("ONE_API_TOKEN")

        if not self.token:
            raise ValueError("ONE_API_TOKEN is not configured")

        self.session = requests.Session()
        self.session.headers.update({
            "one-api-token": self.token,
            "Accept": "application/json",
        })

    def _get(self, endpoint, params=None):
        url = f"{self.BASE_URL}{endpoint}"

        try:
            response = self.session.get(
                url,
                params=params,
                timeout=60,
            )
            response.raise_for_status()
            return response.json()

        except requests.HTTPError as error:
            response = error.response
            raise RuntimeError(
                f"One-API HTTP error {response.status_code}: "
                f"{response.text}"
            ) from error

        except requests.RequestException as error:
            raise RuntimeError(
                f"Cannot connect to One-API: {error}"
            ) from error

    def get_user_tweets(self, user_id):
        return self._get(
            "user/tweets/",
            {"id": user_id},
        )
    def get_user_tweets_by_username(self, username):
        username = username.strip().lstrip("@")

        return self._get(
            "user/tweets/",
            {"username": username},
        )

    def get_tweet(self, tweet_id):
        return self._get(
            "tweet/",
            {"id": tweet_id},
        )