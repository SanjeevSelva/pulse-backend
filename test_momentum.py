"""Run with: python -m unittest -v
Uses made-up match data only; makes no API requests."""

import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import tracker
from messages import MOMENTUM_LEVELS, MessageWriter, PhrasePicker
from momentum import (
    MOMENTUM,
    NOT_LOCKED_IN,
    SPICY,
    Alert,
    MomentumTracker,
    Snapshot,
    TeamStats,
    Window,
    momentum_level,
    parse_team_stats,
    team_window,
    wants_alert,
)

NAMES = {"home": "Arsenal", "away": "Manchester United"}


def snap(minute, home=None, away=None):
    return Snapshot(minute * 60.0, f"{minute}'",
                    TeamStats(**(home or {})), TeamStats(**(away or {})))


def kinds(alerts):
    return sorted((a.kind, a.side or "match") for a in alerts)


def run_pair(start, end):
    t = MomentumTracker()
    t.add_snapshot(start)
    return t.add_snapshot(end)


class ParseTests(unittest.TestCase):
    def test_parses_api_football_stats(self):
        stats = parse_team_stats([
            {"type": "Total Shots", "value": 7},
            {"type": "Corner Kicks", "value": None},
            {"type": "Ball Possession", "value": "61%"},
            {"type": "Fouls", "value": 9},
            {"type": "Yellow Cards", "value": 2},
            {"type": "Red Cards", "value": None},
            {"type": "Offsides", "value": 3},
        ])
        self.assertEqual(stats, TeamStats(shots=7, corners=0, possession=61.0, fouls=9,
                                          yellow_cards=2, red_cards=0, offsides=3))

    def test_missing_possession(self):
        self.assertIsNone(parse_team_stats([]).possession)


class WindowTests(unittest.TestCase):
    def test_counts_only_last_10_minutes(self):
        history = [snap(m, home={"shots": m // 2}) for m in range(0, 31)]
        # 30th minute: 15 shots total, 10 at minute 20 -> 5 in window
        self.assertEqual(team_window(history, "home").shots, 5)

    def test_possession_estimate(self):
        # 50% after 40 min, then held the ball 80% of the next 10 min:
        # (0.5*40 + 0.8*10) / 50 = 56%
        history = [snap(40, home={"possession": 50}), snap(50, home={"possession": 56})]
        self.assertAlmostEqual(team_window(history, "home").possession, 80.0)

    def test_possession_ignored_in_short_window(self):
        history = [snap(40, home={"possession": 50}), snap(42, home={"possession": 60})]
        self.assertIsNone(team_window(history, "home").possession)


class MomentumTests(unittest.TestCase):
    def test_one_signal_is_not_enough(self):
        self.assertEqual(run_pair(snap(20), snap(28, home={"shots": 6, "corners": 1})), [])

    def test_two_signals_alert(self):
        alerts = run_pair(snap(20), snap(28, home={"shots": 5, "corners": 3}))
        self.assertEqual(kinds(alerts), [(MOMENTUM, "home")])
        self.assertEqual(alerts[0].triggered, ["shots", "corners"])

    def test_shots_and_possession_alert(self):
        alerts = run_pair(snap(40, away={"possession": 50}),
                          snap(50, away={"shots": 5, "possession": 56}))
        self.assertEqual(kinds(alerts), [(MOMENTUM, "away")])
        self.assertEqual(alerts[0].triggered, ["shots", "possession"])

    def test_cooldown_stops_repeat_alerts(self):
        t = MomentumTracker()
        t.add_snapshot(snap(20))
        self.assertEqual(len(t.add_snapshot(snap(25, home={"shots": 5, "corners": 3}))), 1)
        self.assertEqual(t.add_snapshot(snap(26, home={"shots": 6, "corners": 4})), [])

    def test_escalation_gets_through_cooldown(self):
        t = MomentumTracker()
        t.add_snapshot(snap(40, home={"possession": 50}))
        # 46': 5 shots + 3 corners -> level 1
        first = t.add_snapshot(snap(46, home={"shots": 5, "corners": 3, "possession": 50}))
        self.assertEqual(len(first), 1)
        # 47': same level again -> blocked by cooldown
        self.assertEqual(t.add_snapshot(snap(47, home={"shots": 5, "corners": 3, "possession": 50})), [])
        # 50': 8 shots and ~80% of the ball over 10 min -> level 3 gets through
        must_watch = t.add_snapshot(snap(50, home={"shots": 8, "corners": 3, "possession": 56}))
        self.assertEqual(kinds(must_watch), [(MOMENTUM, "home")])
        self.assertEqual(momentum_level(must_watch[0].windows["home"]), 3)

    def test_old_stats_drop_out_of_window(self):
        t = MomentumTracker()
        t.add_snapshot(snap(0))
        t.add_snapshot(snap(5, home={"shots": 5, "corners": 3}))  # alert at 5'
        self.assertEqual(t.add_snapshot(snap(20, home={"shots": 5, "corners": 3})), [])


class SpicyTests(unittest.TestCase):
    def test_four_fouls_across_both_teams(self):
        alerts = run_pair(snap(30), snap(38, home={"fouls": 2}, away={"fouls": 2}))
        self.assertEqual(kinds(alerts), [(SPICY, "match")])

    def test_three_fouls_is_not_spicy(self):
        self.assertEqual(run_pair(snap(30), snap(38, home={"fouls": 3})), [])

    def test_two_yellows(self):
        alerts = run_pair(snap(30), snap(35, home={"yellow_cards": 1}, away={"yellow_cards": 1}))
        self.assertEqual(alerts[0].triggered, ["yellow_cards"])

    def test_one_red(self):
        alerts = run_pair(snap(30), snap(31, away={"red_cards": 1}))
        self.assertEqual(alerts[0].triggered, ["red_cards"])

    def test_spicy_goes_to_everyone(self):
        alert = Alert(SPICY, None, "30'", {}, ["fouls"])
        self.assertTrue(wants_alert("home", alert))
        self.assertTrue(wants_alert("away", alert))


class NotLockedInTests(unittest.TestCase):
    def test_two_offsides_same_team(self):
        alerts = run_pair(snap(30), snap(36, away={"offsides": 2}))
        self.assertEqual(kinds(alerts), [(NOT_LOCKED_IN, "away")])

    def test_offsides_split_between_teams_do_not_count(self):
        self.assertEqual(run_pair(snap(30), snap(36, home={"offsides": 1}, away={"offsides": 1})), [])

    def test_only_for_chosen_team(self):
        alert = Alert(NOT_LOCKED_IN, "away", "36'", {}, ["offsides"])
        self.assertFalse(wants_alert("home", alert))
        self.assertTrue(wants_alert("away", alert))
        self.assertTrue(wants_alert("both", alert))


class MessageTests(unittest.TestCase):
    def window(self, shots=0, possession=None, corners=0):
        return Window(shots=shots, corners=corners, possession=possession, fouls=0,
                      yellow_cards=0, red_cards=0, offsides=0, seconds=600)

    def test_levels(self):
        w = self.window
        self.assertEqual(momentum_level(w(shots=5, corners=3)), 1)
        self.assertEqual(momentum_level(w(possession=72, corners=3)), 1)
        self.assertEqual(momentum_level(w(shots=5, possession=71)), 2)
        self.assertEqual(momentum_level(w(shots=7, corners=3)), 2)
        # Must watch needs BOTH lots of shots and dominant possession
        self.assertEqual(momentum_level(w(shots=12, possession=74)), 2)
        self.assertEqual(momentum_level(w(shots=6, possession=90)), 2)
        self.assertEqual(momentum_level(w(shots=7, possession=75)), 3)

    def test_must_watch_notification(self):
        alert = Alert(MOMENTUM, "home", "58'",
                      {"home": self.window(shots=8, possession=78), "away": self.window()},
                      ["shots", "possession"])
        n = MessageWriter().write(alert, NAMES)
        self.assertTrue(n.title.startswith("🚨"))
        self.assertTrue(n.title.isupper())
        self.assertTrue("ARSENAL" in n.title or "MANCHESTER UNITED" in n.title)
        self.assertEqual(n.subtitle, "TUNE IN · 58' · Arsenal vs Manchester United")
        self.assertEqual(n.body, "8 shots · 78% of the ball in the last 10 min")

    def test_only_must_watch_has_an_emoji(self):
        self.assertEqual([lvl for lvl, (emoji, _, _) in MOMENTUM_LEVELS.items() if emoji], [3])

    def test_normal_alert_has_no_tune_in(self):
        alert = Alert(MOMENTUM, "home", "23'",
                      {"home": self.window(shots=5, corners=3), "away": self.window()},
                      ["shots", "corners"])
        n = MessageWriter().write(alert, NAMES)
        self.assertTrue(n.title[0].isalpha())  # no emoji
        self.assertEqual(n.subtitle, "23' · Arsenal vs Manchester United")

    def test_every_headline_names_a_team(self):
        for level, (_, _, phrases) in MOMENTUM_LEVELS.items():
            for phrase in phrases:
                filled = phrase.format(team="Arsenal", opponent="Manchester United")
                self.assertTrue("Arsenal" in filled or "Manchester United" in filled, phrase)

    def test_headline_uses_team_with_momentum(self):
        writer = MessageWriter(random.Random(3))
        for _ in range(8):
            alert = Alert(MOMENTUM, "away", "23'",
                          {"away": self.window(shots=5, corners=3), "home": self.window()},
                          ["shots", "corners"])
            title = writer.write(alert, NAMES).title
            expected = [p.format(team="Manchester United", opponent="Arsenal")
                        for p in MOMENTUM_LEVELS[1][2]]
            self.assertIn(title, expected)

    def test_headlines_never_repeat_until_all_used(self):
        phrases = ["a", "b", "c", "d"]
        picker = PhrasePicker(phrases, random.Random(7))
        picks = [picker.next() for _ in range(40)]
        for i in range(0, 40, 4):
            self.assertEqual(sorted(picks[i:i + 4]), phrases)
        self.assertTrue(all(x != y for x, y in zip(picks, picks[1:])))

    def test_spicy_wording(self):
        alert = run_pair(snap(30), snap(38, home={"fouls": 3}, away={"fouls": 2, "red_cards": 1}))[0]
        n = MessageWriter().write(alert, NAMES)
        self.assertEqual(n.title, "Spicy")
        self.assertEqual(n.subtitle, "38' · Arsenal vs Manchester United")
        self.assertEqual(n.body, "Red card for Manchester United · 5 fouls in the last 8 min")

    def test_not_locked_in_wording(self):
        alert = run_pair(snap(30), snap(36, away={"offsides": 2}))[0]
        n = MessageWriter().write(alert, NAMES)
        self.assertEqual(n.title, "Manchester United are not locked in")
        self.assertEqual(n.subtitle, "36' · Arsenal vs Manchester United")
        self.assertEqual(n.body, "Caught offside 2 times in 6 min")


def fixture(status, elapsed, home=None, away=None):
    stats = []
    if home is not None:
        for team_id, values in ((42, home), (33, away)):
            stats.append({"team": {"id": team_id}, "statistics": [
                {"type": "Total Shots", "value": values.get("shots", 0)},
                {"type": "Corner Kicks", "value": values.get("corners", 0)},
                {"type": "Ball Possession", "value": "50%"},
                {"type": "Fouls", "value": values.get("fouls", 0)},
                {"type": "Offsides", "value": values.get("offsides", 0)},
            ]})
    return {
        "fixture": {"timestamp": 1000, "status": {
            "short": status, "long": status, "elapsed": elapsed, "extra": None}},
        "teams": {"home": {"id": 42, "name": "Arsenal"}, "away": {"id": 33, "name": "Manchester United"}},
        "statistics": stats,
    }


class TrackerRunTests(unittest.TestCase):
    def simulate(self, preference):
        """Run the tracker against a fake match with a fake clock."""
        responses = [
            fixture("NS", None),
            fixture("1H", 1, {}, {}),
            fixture("1H", 2, {"shots": 1, "corners": 1}, {"offsides": 1}),
            fixture("1H", 3, {"shots": 5, "corners": 3, "fouls": 2}, {"offsides": 2, "fouls": 2}),
            fixture("HT", 45, {}, {}),
            fixture("FT", 90, {}, {}),
        ]
        clock = {"now": 0.0}
        notified = []

        def fetch(_):
            return responses.pop(0), 80

        def sleep(seconds):
            clock["now"] += seconds

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(tracker, "notify", notified.append), \
                mock.patch("builtins.print"):
            tracker.run(1, preference, fetch=fetch, sleep=sleep,
                        clock=lambda: clock["now"], log_dir=Path(tmp))
        self.assertEqual(responses, [])  # stopped at full time
        return sorted(n.kind for n in notified)

    def test_home_gets_momentum_and_spicy(self):
        self.assertEqual(self.simulate("home"), [MOMENTUM, SPICY])

    def test_away_gets_not_locked_in_and_spicy(self):
        self.assertEqual(self.simulate("away"), [NOT_LOCKED_IN, SPICY])

    def test_both_gets_everything(self):
        self.assertEqual(self.simulate("both"), [MOMENTUM, NOT_LOCKED_IN, SPICY])

    def test_interval_stretches_to_fit_request_limit(self):
        # 2H, minute 46: ~49 min of play left with 30 usable requests -> ~98s
        self.assertAlmostEqual(tracker.next_interval("2H", 46, 33, 60, 3), 49 * 60 / 30)
        self.assertEqual(tracker.next_interval("2H", 46, 500, 60, 3), 60)


if __name__ == "__main__":
    unittest.main()
