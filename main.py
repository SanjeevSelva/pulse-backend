import os
import requests
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("API_FOOTBALL_KEY")
BASE_URL = "https://v3.football.api-sports.io"


class ApiFootballError(Exception):
    pass


def get_live_fixtures():
    if not API_KEY:
        raise ApiFootballError("API_FOOTBALL_KEY is not set (check your .env file)")

    headers = {"x-apisports-key": API_KEY}
    try:
        response = requests.get(
            f"{BASE_URL}/fixtures",
            params={"live": "all"},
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
    return data.get("response", [])


if __name__ == "__main__":
    print(get_live_fixtures())
