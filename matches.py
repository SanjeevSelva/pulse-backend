"""Matches the web app is tracking.

Each tracked match runs tracker.run() in a background thread and keeps its
latest state (score, minute, stats, last-10-minute stats, alerts) in memory
for the API to serve. Fixture id 0 is a simulated demo match that uses no
API requests.
"""

import threading
import time
from dataclasses import asdict

import demo_match
import featured
import tracker
from main import get_fixture
from momentum import MOMENTUM, WINDOW_CHOICES, momentum_level

DEMO_FIXTURE_ID = 0


class StopTracking(Exception):
    pass


class TrackedMatch:
    def __init__(self, fixture_id, on_finish=None):
        self.fixture_id = fixture_id
        self.on_finish = on_finish
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.state = {
            "fixture_id": fixture_id,
            "tracking": "starting",  # starting | tracking | finished | stopped | error
            "fixture": None,
            "stats": None,
            "windows": None,  # {"5": {"home": ..., "away": ...}, "10": ..., "15": ...}
            "alerts": [],
            "remaining_requests": None,
            "updated_at": None,
        }
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stop_event.set()

    def snapshot(self):
        with self.lock:
            return {**self.state, "alerts": list(self.state["alerts"])}

    # Called from the tracker thread -------------------------------------

    def _on_update(self, fixture, remaining, windows):
        home, away = tracker.stats_by_side(fixture)
        with self.lock:
            self.state["tracking"] = "tracking"
            self.state["fixture"] = summarize_fixture(fixture)
            self.state["remaining_requests"] = remaining
            self.state["updated_at"] = time.time()
            if home and away:
                self.state["stats"] = {"home": asdict(home), "away": asdict(away)}
            if windows:
                self.state["windows"] = {
                    str(m): {side: asdict(w) for side, w in by_side.items()}
                    for m, by_side in windows.items()
                }

    def _on_alert(self, alert, n):
        level = momentum_level(alert.windows[alert.side], alert.rules) if alert.kind == MOMENTUM else None
        with self.lock:
            self.state["alerts"].append({
                "id": len(self.state["alerts"]) + 1,
                "kind": alert.kind,
                "side": alert.side,
                "window": alert.rules.minutes,
                "level": level,
                "must_watch": level == 3,
                "minute": alert.minute_label,
                "title": n.title,
                "subtitle": n.subtitle,
                "body": n.body,
                "created_at": time.time(),
            })

    def _sleep(self, seconds):
        if self.stop_event.wait(seconds):
            raise StopTracking

    def _run(self):
        if self.fixture_id == DEMO_FIXTURE_ID:
            sim = demo_match.DemoMatch()
            options = dict(fetch=sim.fetch, sleep=sim.sleep_with(self._sleep), clock=sim.clock)
        else:
            options = dict(fetch=get_fixture, sleep=self._sleep)
        try:
            tracker.run(self.fixture_id, "both", desktop=False, windows=WINDOW_CHOICES,
                        on_update=self._on_update, on_alert=self._on_alert, **options)
            outcome = "finished"
        except StopTracking:
            outcome = "stopped"
        except Exception as e:  # keep the server up; show the problem in the app
            print(f"Tracker for {self.fixture_id} crashed: {e!r}", flush=True)
            outcome = "error"
        with self.lock:
            self.state["tracking"] = outcome
        if outcome == "finished" and self.on_finish:
            self.on_finish(self.fixture_id)


def summarize_fixture(fx):
    """Only what the web app needs from API-Football's fixture object."""
    return {
        "id": fx["fixture"]["id"],
        "kickoff": fx["fixture"]["timestamp"],
        "status": fx["fixture"]["status"],
        "league": {k: fx["league"].get(k) for k in ("id", "name", "country", "logo", "round")},
        "teams": {side: {k: fx["teams"][side].get(k) for k in ("id", "name", "logo")}
                  for side in ("home", "away")},
        "goals": fx.get("goals"),
    }


class MatchRegistry:
    def __init__(self):
        self.lock = threading.Lock()
        self.matches = {}

    def track(self, fixture_id):
        with self.lock:
            match = self.matches.get(fixture_id)
            running = match and match.thread.is_alive()
            # Restart the demo once it has finished, so it can be replayed.
            if not running and (match is None or fixture_id == DEMO_FIXTURE_ID):
                match = TrackedMatch(fixture_id, on_finish=featured.mark_finished)
                self.matches[fixture_id] = match
                match.start()
            return match.snapshot()

    def sync_featured(self):
        """Track covered matches, and stop tracking ones no longer covered."""
        covered = featured.entries()
        for entry in covered:
            if not entry.get("finished_at"):
                self.track(entry["fixture_id"])
        covered_ids = {e["fixture_id"] for e in covered}
        with self.lock:
            dropped = [fid for fid in self.matches if fid != DEMO_FIXTURE_ID and fid not in covered_ids]
        for fid in dropped:
            self.stop(fid)

    def start_featured_watcher(self, every_seconds=120):
        """Pick up matches added with feature.py while the server runs."""
        def loop():
            while True:
                try:
                    self.sync_featured()
                except Exception as e:
                    print(f"Couldn't sync covered matches: {e!r}", flush=True)
                time.sleep(every_seconds)
        threading.Thread(target=loop, daemon=True).start()

    def get(self, fixture_id):
        with self.lock:
            match = self.matches.get(fixture_id)
        return match.snapshot() if match else None

    def stop(self, fixture_id):
        with self.lock:
            match = self.matches.pop(fixture_id, None)
        if match:
            match.stop()
        return match is not None

    def all(self):
        with self.lock:
            matches = list(self.matches.values())
        return [m.snapshot() for m in matches]
