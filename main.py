import os
import requests
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("API_FOOTBALL_KEY")
BASE_URL = "https://v3.football.api-sports.io"


class ApiFootballError(Exception):
    pass


def api_get(path, params):
    """Call API-Football. Returns (response list, requests remaining today or None)."""
    if not API_KEY:
        raise ApiFootballError("API_FOOTBALL_KEY is not set (check your .env file)")

    headers = {"x-apisports-key": API_KEY}
    try:
        response = requests.get(
            f"{BASE_URL}{path}",
            params=params,
            headers=headers,
            timeout=10,
        )
        response.raise_for_status()
    except requests.RequestException as e:
        raise ApiFootballError(f"Request to API-Football failed: {e}") from e

    data = response.json()
    # API-Football returns HTTP 200 even for auth/rate-limit problems,
    # reporting them in the "errors" field instead.
    if data.get("errors"):
        raise ApiFootballError(f"API-Football returned errors: {data['errors']}")

    remaining = response.headers.get("x-ratelimit-requests-remaining")
    remaining = int(remaining) if remaining and remaining.isdigit() else None
    return data.get("response", []), remaining


def get_live_fixtures():
    fixtures, _ = api_get("/fixtures", {"live": "all"})
    return fixtures


def get_fixture(fixture_id):
    """One match, including its live statistics. Costs one request.
    Returns (fixture, requests remaining today or None)."""
    fixtures, remaining = api_get("/fixtures", {"id": fixture_id})
    if not fixtures:
        raise ApiFootballError(f"No fixture found with id {fixture_id}")
    return fixtures[0], remaining


if __name__ == "__main__":
    print(get_live_fixtures())
