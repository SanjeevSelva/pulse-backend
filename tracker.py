"""Follow one live match and send alerts (momentum, spicy, not locked in).

Usage:
    python tracker.py --fixture 1557517 --team both

It makes no requests while waiting for kickoff, checks every minute during
play (or a bit less often if the daily request limit would run out before
full time), and stops at full time.
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from main import ApiFootballError, get_fixture
from messages import MessageWriter
from momentum import (
    DEFAULT_WINDOW,
    MOMENTUM,
    NOT_LOCKED_IN,
    SPICY,
    Alert,
    MomentumTracker,
    Snapshot,
    TeamStats,
    Window,
    parse_team_stats,
    rules_for,
    wants_alert,
)

NOT_STARTED = {"TBD", "NS"}
LIVE = {"1H", "2H", "ET"}
BREAK = {"HT", "BT", "P", "INT", "SUSP"}  # paused but may resume (P = penalties)
OVER = {"FT", "AET", "PEN", "PST", "CANC", "ABD", "AWD", "WO"}

HALF_TIME_FIRST_WAIT = 13 * 60
BREAK_CHECK_SECONDS = 2 * 60
MAX_INTERVAL_SECONDS = 3 * 60
DATA_DIR = Path(__file__).parent / "data"


USE_COLOR = sys.stdout.isatty()
ALERT_COLORS = {MOMENTUM: "38;5;208", SPICY: "38;5;196"}  # orange, red
NOT_LOCKED_IN_COLOR = "38;5;111"  # soft blue


def paint(text, code):
    return f"\033[{code}m{text}\033[0m" if USE_COLOR else text


def show_card(n):
    """Print an alert as a colored card in the terminal."""
    color = ALERT_COLORS.get(n.kind, NOT_LOCKED_IN_COLOR)
    bar = paint("┃", color)
    print(f"\n  {bar} {paint(n.title, '1;' + color)}\n"
          f"  {bar} {n.subtitle}\n"
          f"  {bar} {paint(n.body, '2')}\n", flush=True)


def notify(n):
    """Show the alert in the terminal and as a Mac notification."""
    show_card(n)
    if sys.platform == "darwin":
        try:
            subprocess.run(
                [
                    "osascript",
                    "-e", "on run argv",
                    "-e", "display notification (item 3 of argv) with title (item 1 of argv) "
                          "subtitle (item 2 of argv) sound name (item 4 of argv)",
                    "-e", "end run",
                    n.title, n.subtitle, n.body, n.sound,
                ],
                check=False,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            pass


def status_line(minute_label, names, h, a, left):
    def team(name, s):
        poss = f"{s.possession:.0f}%" if s.possession is not None else "–"
        return (f"{paint(name, '1')} {s.shots} sh · {s.corners} cor · {poss} · "
                f"{s.fouls} fls · {s.offsides} off")
    return (f"{paint(minute_label.rjust(6), '1;38;5;114')}  {team(names['home'], h)}  "
            f"{paint('│', '2')}  {team(names['away'], a)}  {paint(left, '2')}")


def minutes_of_play_left(status, elapsed):
    """Rough minutes of play left, including stoppage time."""
    elapsed = elapsed or 0
    if status == "1H":
        return max(0, 45 - elapsed) + 3 + 50
    if status == "2H":
        return max(0, 90 - elapsed) + 5
    if status == "ET":
        return max(0, 120 - elapsed) + 3
    return 0


def next_interval(status, elapsed, remaining, min_interval, reserve):
    """Check every min_interval seconds, unless that would use up the
    daily request limit before the match ends."""
    if remaining is None:
        return min_interval
    budget = remaining - reserve - (3 if status == "1H" else 0)  # 3 for half-time checks
    if budget <= 0:
        return MAX_INTERVAL_SECONDS
    stretched = minutes_of_play_left(status, elapsed) * 60 / budget
    return min(MAX_INTERVAL_SECONDS, max(min_interval, stretched))


def stats_by_side(fixture):
    """Map API-Football's statistics list onto home/away by team id."""
    home_id = fixture["teams"]["home"]["id"]
    away_id = fixture["teams"]["away"]["id"]
    found = {}
    for team in fixture.get("statistics") or []:
        team_id = team["team"]["id"]
        if team_id == home_id:
            found["home"] = parse_team_stats(team["statistics"])
        elif team_id == away_id:
            found["away"] = parse_team_stats(team["statistics"])
    return found.get("home"), found.get("away")


def run(fixture_id, preference, min_interval=60, reserve=3,
        fetch=get_fixture, sleep=time.sleep, clock=time.time, log_dir=DATA_DIR,
        desktop=True, on_update=None, on_alert=None, windows=(DEFAULT_WINDOW,)):
    """Follow a match until it ends.

    windows: alert windows in minutes (5, 10, 15). All are worked out from the
        same checks, so extra windows cost no extra requests.
    desktop: show alerts for `preference` (first window only) in the terminal
        and as Mac notifications.
    on_update(fixture, remaining, stats): called after every check; stats is
        {minutes: {side: Window}}, or None before stats are available.
    on_alert(alert, notification): called for every alert, whatever the preference.
    """
    trackers = {m: MomentumTracker(rules_for(m)) for m in windows}
    writers = {m: MessageWriter() for m in windows}
    desktop_window = windows[0]
    log_dir.mkdir(exist_ok=True)
    log_path = log_dir / f"{fixture_id}.jsonl"

    played_seconds = None
    last_poll_at = None
    last_status = None
    seen_half_time = False

    while True:
        try:
            fixture, remaining = fetch(fixture_id)
        except ApiFootballError as e:
            print(f"Request failed: {e}. Retrying in 60s.", flush=True)
            sleep(60)
            continue
        if on_update:
            on_update(fixture, remaining, None)

        now = clock()
        status_info = fixture["fixture"]["status"]
        status = status_info["short"]
        elapsed = status_info["elapsed"] or 0
        extra = status_info.get("extra") or 0
        home_name = fixture["teams"]["home"]["name"]
        away_name = fixture["teams"]["away"]["name"]
        names = {"home": home_name, "away": away_name}
        left = f"{remaining} requests left today" if remaining is not None else ""

        if status in NOT_STARTED:
            kickoff = fixture["fixture"]["timestamp"]
            wait = kickoff - now
            if wait > 0:
                print(f"{home_name} vs {away_name} kicks off in {wait / 60:.0f} min. "
                      f"Waiting without using requests. {left}", flush=True)
                sleep(wait + 30)
            else:
                print("Past kickoff time but not started yet. Checking again in 60s.", flush=True)
                sleep(60)
            last_status = status
            continue

        if status in OVER:
            print(f"Match over ({status_info['long']}). Stopping. {left}", flush=True)
            return

        if remaining is not None and remaining <= reserve:
            print(f"Only {remaining} requests left today. Stopping so the limit isn't hit.", flush=True)
            return

        if status in BREAK:
            if status == "HT" and not seen_half_time:
                seen_half_time = True
                print(f"Half-time. Next check in {HALF_TIME_FIRST_WAIT // 60} min. {left}", flush=True)
                wait = HALF_TIME_FIRST_WAIT
            else:
                print(f"{status_info['long']}. Next check in {BREAK_CHECK_SECONDS // 60} min. {left}", flush=True)
                wait = BREAK_CHECK_SECONDS
            last_status, last_poll_at = status, now
            sleep(wait)
            continue

        if status not in LIVE:
            print(f"Unexpected status {status}. Checking again in 60s.", flush=True)
            sleep(60)
            continue

        # Track time played, leaving out half-time.
        if played_seconds is None:
            played_seconds = (elapsed + extra) * 60.0
        elif last_status in LIVE:
            played_seconds += now - last_poll_at
        else:
            # Back from a break: add the minutes played since the restart.
            restart_minute = 45 if status == "2H" else 90
            played_seconds += max(0, elapsed - restart_minute) * 60.0
        last_status, last_poll_at = status, now

        minute_label = f"{elapsed}+{extra}'" if extra else f"{elapsed}'"
        home_stats, away_stats = stats_by_side(fixture)
        if home_stats is None or away_stats is None:
            print(f"{minute_label} No stats from API-Football yet. {left}", flush=True)
        else:
            snapshot = Snapshot(played_seconds, minute_label, home_stats, away_stats)
            h, a = home_stats, away_stats
            print(status_line(minute_label, names, h, a, left), flush=True)

            alerts = []
            for m, t in trackers.items():
                alerts += [(m, a) for a in t.add_snapshot(snapshot)]
            if on_update:
                on_update(fixture, remaining, {m: t.windows() for m, t in trackers.items()})
            for m, alert in alerts:
                n = writers[m].write(alert, names)
                if on_alert:
                    on_alert(alert, n)
                if desktop and m == desktop_window and wants_alert(preference, alert):
                    notify(n)
                with log_path.open("a") as f:
                    f.write(json.dumps({"alert": n.kind, "window": m, "side": alert.side,
                                        "title": n.title, "subtitle": n.subtitle, "body": n.body,
                                        "minute": minute_label}) + "\n")
            with log_path.open("a") as f:
                f.write(json.dumps({
                    "minute": minute_label,
                    "played_seconds": round(played_seconds),
                    "home": vars(h),
                    "away": vars(a),
                    "remaining_requests": remaining,
                }) + "\n")

        sleep(next_interval(status, elapsed, remaining, min_interval, reserve))


def demo():
    """Show one of each alert style with made-up numbers. Uses no requests."""
    names = {"home": "Arsenal", "away": "Manchester United"}
    writer = MessageWriter()

    def window(**kw):
        values = dict(shots=0, corners=0, possession=None, fouls=0, yellow_cards=0,
                      red_cards=0, offsides=0, seconds=600)
        values.update(kw)
        return Window(**values)

    calm = window()
    examples = [
        Alert(MOMENTUM, "home", "23'", {"home": window(shots=5, corners=3), "away": calm}, ["shots", "corners"]),
        Alert(MOMENTUM, "home", "41'", {"home": window(shots=5, possession=72), "away": calm}, ["shots", "possession"]),
        Alert(MOMENTUM, "home", "58'", {"home": window(shots=8, possession=78), "away": calm}, ["shots", "possession"]),
        Alert(SPICY, None, "64'", {"home": window(fouls=3, yellow_cards=1),
                                     "away": window(fouls=2, red_cards=1)}, ["red_cards", "fouls"]),
        Alert(NOT_LOCKED_IN, "away", "71'", {"home": calm, "away": window(offsides=2)}, ["offsides"]),
    ]
    print(status_line("58'", names, TeamStats(14, 6, 61.0, 7, 1, 0, 1),
                      TeamStats(5, 2, 39.0, 11, 2, 0, 3), "71 requests left today"))
    for alert in examples:
        notify(writer.write(alert, names))
        time.sleep(2)


def main():
    parser = argparse.ArgumentParser(description="Notify when a team gets momentum in a live match.")
    parser.add_argument("--demo", action="store_true", help="preview every alert style (no requests)")
    parser.add_argument("--fixture", type=int, help="API-Football fixture id")
    parser.add_argument("--team", choices=["home", "away", "both"], default="both",
                        help="which team to get alerts for")
    parser.add_argument("--window", type=int, choices=[5, 10, 15], default=DEFAULT_WINDOW,
                        help="minutes each rule looks back over")
    parser.add_argument("--interval", type=int, default=60,
                        help="seconds between checks during play (minimum 60)")
    args = parser.parse_args()
    if args.demo:
        demo()
        return
    if args.fixture is None:
        parser.error("--fixture is required (or use --demo)")
    try:
        run(args.fixture, args.team, min_interval=max(60, args.interval), windows=(args.window,))
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
