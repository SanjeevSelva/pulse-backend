"""Choose which match is streamed (gets alerts). Users vote; you decide.

    python feature.py --votes          see how users voted for tomorrow
    python feature.py --winner         stream tomorrow's most-voted match
    python feature.py 1557517          stream any match (by API-Football fixture id)
    python feature.py --remove 1557517 stop streaming it
    python feature.py --list           show streamed matches

The running server picks changes up within 2 minutes; no restart needed.
Each streamed match uses about 90-100 API requests on match day.
Vote standings come from the running server (uvicorn on port 8000).
"""

import argparse
import json
import urllib.error
import urllib.request
from datetime import datetime

import featured

SERVER = "http://localhost:8000"


def standings():
    try:
        with urllib.request.urlopen(f"{SERVER}/votes", timeout=15) as res:
            return json.load(res)
    except (urllib.error.URLError, TimeoutError) as e:
        raise SystemExit(f"Couldn't reach the server at {SERVER} ({e}). Start it with: uvicorn api:app")


def label(fixture):
    kickoff = datetime.fromtimestamp(fixture["kickoff"]).strftime("%a %-I:%M %p")
    t = fixture["teams"]
    return f"{t['home']['name']} vs {t['away']['name']}  ({fixture['league']['name']}, {kickoff})"


def show_votes(data):
    print(f"Votes for {data['date']}: {data['total_votes']} total")
    if not data["standings"]:
        print("  No votes yet.")
    for i, row in enumerate(data["standings"], 1):
        f = row["fixture"]
        print(f"  {i}. {row['votes']:>3}  {label(f)}  [id {f['id']}]")
    if data["decided"]:
        print(f"Streaming: {label(data['decided'])}")


def stream(fixture_id):
    if featured.add(fixture_id):
        print(f"Streaming fixture {fixture_id}. The server starts tracking it within 2 minutes.")
    else:
        print("Already streamed.")


def main():
    parser = argparse.ArgumentParser(description="Choose which match is streamed.")
    parser.add_argument("fixture", type=int, nargs="?", help="API-Football fixture id to stream")
    parser.add_argument("--votes", action="store_true", help="show tomorrow's vote standings")
    parser.add_argument("--winner", action="store_true", help="stream tomorrow's most-voted match")
    parser.add_argument("--remove", type=int, metavar="ID", help="stop streaming this fixture")
    parser.add_argument("--list", action="store_true", help="show streamed matches")
    args = parser.parse_args()

    if args.votes:
        show_votes(standings())
    if args.winner:
        data = standings()
        if not data["standings"]:
            raise SystemExit("No votes yet, so there's no winner. Pick a match by id instead.")
        top = data["standings"][0]
        print(f"Most votes ({top['votes']}): {label(top['fixture'])}")
        stream(top["fixture"]["id"])
    if args.remove is not None:
        print("Removed." if featured.remove(args.remove) else "That match wasn't streamed.")
    if args.fixture is not None:
        stream(args.fixture)
    if args.list or not any([args.votes, args.winner, args.remove is not None, args.fixture is not None]):
        items = featured.entries()
        if not items:
            print("No streamed matches.")
        for e in items:
            state = "finished" if e.get("finished_at") else "streaming"
            print(f"  {e['fixture_id']}  ({state})")


if __name__ == "__main__":
    main()
