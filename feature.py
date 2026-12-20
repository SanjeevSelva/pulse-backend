"""Choose which match gets alerts.

    python feature.py 1557517          cover a match (by API-Football fixture id)
    python feature.py --remove 1557517 stop covering it
    python feature.py --list           show covered matches

The running server picks changes up within 2 minutes; no restart needed.
Each covered match uses about 90-100 API requests on match day.
"""

import argparse

import featured


def main():
    parser = argparse.ArgumentParser(description="Choose which match gets alerts.")
    parser.add_argument("fixture", type=int, nargs="?", help="API-Football fixture id to cover")
    parser.add_argument("--remove", type=int, metavar="ID", help="stop covering this fixture")
    parser.add_argument("--list", action="store_true", help="show covered matches")
    args = parser.parse_args()

    if args.remove is not None:
        print("Removed." if featured.remove(args.remove) else "That match wasn't covered.")
    elif args.fixture is not None:
        if featured.add(args.fixture):
            print(f"Covering fixture {args.fixture}. The server starts tracking it within 2 minutes.")
        else:
            print("Already covered.")
    if args.list or (args.fixture is None and args.remove is None):
        items = featured.entries()
        if not items:
            print("No covered matches.")
        for e in items:
            state = "finished" if e.get("finished_at") else "covered"
            print(f"  {e['fixture_id']}  ({state})")


if __name__ == "__main__":
    main()
