"""Run with: python -m unittest -v
Uses made-up match data only; makes no API requests."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import tracker
from momentum import (
    MomentumTracker,
    Snapshot,
    TeamStats,
    parse_team_stats,
    wants_alert,
    window_signals,
)


def snap(minute, home=(0, 0, 50), away=(0, 0, 50)):
    return Snapshot(minute * 60.0, f"{minute}'", TeamStats(*home), TeamStats(*away))


class ParseTests(unittest.TestCase):
    def test_parses_api_football_stats(self):
        stats = parse_team_stats([
            {"type": "Total Shots", "value": 7},
            {"type": "Corner Kicks", "value": None},
            {"type": "Ball Possession", "value": "61%"},
        ])
        self.assertEqual((stats.shots, stats.corners, stats.possession), (7, 0, 61.0))

    def test_missing_possession(self):
        self.assertIsNone(parse_team_stats([]).possession)


class SignalTests(unittest.TestCase):
    def test_counts_only_last_10_minutes(self):
        history = [snap(m, home=(m // 2, 0, 50)) for m in range(0, 31)]
        # 30th minute: 15 shots total, 10 at minute 20 -> 5 in window
        self.assertEqual(window_signals(history, "home").shots, 5)

    def test_possession_estimate(self):
        # 50% after 40 min, then held the ball 80% of the next 10 min:
        # (0.5*40 + 0.8*10) / 50 = 56%
        history = [snap(40, home=(0, 0, 50)), snap(50, home=(0, 0, 56))]
        self.assertAlmostEqual(window_signals(history, "home").possession, 80.0)

    def test_possession_ignored_in_short_window(self):
        history = [snap(40), snap(42, home=(0, 0, 60))]
        self.assertIsNone(window_signals(history, "home").possession)


class AlertTests(unittest.TestCase):
    def test_one_signal_is_not_enough(self):
        t = MomentumTracker()
        t.add_snapshot(snap(20))
        self.assertEqual(t.add_snapshot(snap(28, home=(6, 1, 50))), [])

    def test_two_signals_alert(self):
        t = MomentumTracker()
        t.add_snapshot(snap(20))
        alerts = t.add_snapshot(snap(28, home=(5, 3, 50)))
        self.assertEqual([a.side for a in alerts], ["home"])
        self.assertEqual(alerts[0].signals.triggered, ["shots", "corners"])

    def test_shots_and_possession_alert(self):
        t = MomentumTracker()
        t.add_snapshot(snap(40, away=(0, 0, 50)))
        alerts = t.add_snapshot(snap(50, away=(5, 0, 56)))
        self.assertEqual(alerts[0].side, "away")
        self.assertEqual(alerts[0].signals.triggered, ["shots", "possession"])

    def test_cooldown_stops_repeat_alerts(self):
        t = MomentumTracker()
        t.add_snapshot(snap(20))
        self.assertEqual(len(t.add_snapshot(snap(25, home=(5, 3, 50)))), 1)
        self.assertEqual(t.add_snapshot(snap(26, home=(6, 4, 50))), [])

    def test_old_stats_drop_out_of_window(self):
        t = MomentumTracker()
        t.add_snapshot(snap(0))
        t.add_snapshot(snap(5, home=(5, 3, 50)))  # alert at 5'
        # 20': nothing new in the last 10 minutes
        self.assertEqual(t.add_snapshot(snap(20, home=(5, 3, 50))), [])

    def test_preferences(self):
        self.assertTrue(wants_alert("home", "home"))
        self.assertFalse(wants_alert("home", "away"))
        self.assertTrue(wants_alert("both", "away"))


def fixture(status, elapsed, home=None, away=None, extra=None):
    stats = []
    if home is not None:
        for team_id, (shots, corners, poss) in ((42, home), (33, away)):
            stats.append({"team": {"id": team_id}, "statistics": [
                {"type": "Total Shots", "value": shots},
                {"type": "Corner Kicks", "value": corners},
                {"type": "Ball Possession", "value": f"{poss}%"},
            ]})
    return {
        "fixture": {"timestamp": 1000, "status": {
            "short": status, "long": status, "elapsed": elapsed, "extra": extra}},
        "teams": {"home": {"id": 42, "name": "Arsenal"}, "away": {"id": 33, "name": "Manchester United"}},
        "statistics": stats,
    }


class TrackerRunTests(unittest.TestCase):
    def simulate(self, responses, preference):
        """Run the tracker against fake API responses with a fake clock."""
        clock = {"now": 0.0}
        queue = list(responses)
        notified = []

        def fetch(_):
            return queue.pop(0), 80

        def sleep(seconds):
            clock["now"] += seconds

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(tracker, "notify", lambda t, m: notified.append(m)), \
                mock.patch("builtins.print"):
            tracker.run(1, preference, fetch=fetch, sleep=sleep,
                        clock=lambda: clock["now"], log_dir=Path(tmp))
        return notified, queue

    def match(self):
        return [
            fixture("NS", None),
            fixture("1H", 1, (0, 0, 50), (0, 0, 50)),
            fixture("1H", 2, (1, 1, 55), (0, 0, 45)),
            fixture("1H", 3, (5, 3, 60), (0, 0, 40)),  # Arsenal: 5 shots + 3 corners
            fixture("HT", 45, (5, 3, 60), (0, 0, 40)),
            fixture("FT", 90, (5, 3, 60), (0, 0, 40)),
        ]

    def test_alerts_for_chosen_team(self):
        notified, queue = self.simulate(self.match(), "home")
        self.assertEqual(len(notified), 1)
        self.assertIn("Arsenal have momentum", notified[0])
        self.assertEqual(queue, [])  # stopped at full time

    def test_no_alert_for_other_team(self):
        notified, _ = self.simulate(self.match(), "away")
        self.assertEqual(notified, [])

    def test_both(self):
        notified, _ = self.simulate(self.match(), "both")
        self.assertEqual(len(notified), 1)

    def test_interval_stretches_to_fit_request_limit(self):
        # 2H, minute 46: ~49 min of play left with 30 usable requests -> ~98s
        self.assertAlmostEqual(tracker.next_interval("2H", 46, 33, 60, 3), 49 * 60 / 30)
        self.assertEqual(tracker.next_interval("2H", 46, 500, 60, 3), 60)


if __name__ == "__main__":
    unittest.main()
