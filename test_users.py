"""Run with: python -m unittest -v
Accounts, subscriptions and alert windows. No API requests."""

import unittest

from momentum import MomentumTracker, Snapshot, TeamStats, rules_for, MOMENTUM, NOT_LOCKED_IN
from users import UserError, Users, alert_status

FIXTURE = {"teams": {"home": {"id": 42, "name": "Arsenal"}, "away": {"id": 33, "name": "Manchester United"}}}
ARSENAL = {"id": 42, "name": "Arsenal", "logo": None}
CHELSEA = {"id": 49, "name": "Chelsea", "logo": None}


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.users = Users(":memory:")

    def test_sign_up_and_log_in(self):
        token, user = self.users.sign_up("Fan@Example.com ", "goodpassword")
        self.assertEqual(user["email"], "fan@example.com")
        self.assertEqual(self.users.user_for_token(token)["id"], user["id"])
        token2, _ = self.users.log_in("fan@example.com", "goodpassword")
        self.assertEqual(self.users.user_for_token(token2)["id"], user["id"])

    def test_password_not_exposed(self):
        _, user = self.users.sign_up("fan@example.com", "goodpassword")
        self.assertNotIn("password_hash", user)
        self.assertNotIn("salt", user)

    def test_wrong_password_and_unknown_email_give_same_error(self):
        self.users.sign_up("fan@example.com", "goodpassword")
        with self.assertRaisesRegex(UserError, "Wrong email or password"):
            self.users.log_in("fan@example.com", "badpassword")
        with self.assertRaisesRegex(UserError, "Wrong email or password"):
            self.users.log_in("nobody@example.com", "goodpassword")

    def test_validation(self):
        with self.assertRaises(UserError):
            self.users.sign_up("not-an-email", "goodpassword")
        with self.assertRaises(UserError):
            self.users.sign_up("fan@example.com", "short")
        self.users.sign_up("fan@example.com", "goodpassword")
        with self.assertRaisesRegex(UserError, "already exists"):
            self.users.sign_up("FAN@example.com", "goodpassword")

    def test_log_out(self):
        token, _ = self.users.sign_up("fan@example.com", "goodpassword")
        self.users.log_out(token)
        self.assertIsNone(self.users.user_for_token(token))
        self.assertIsNone(self.users.user_for_token("made-up-token"))

    def test_preferences(self):
        token, user = self.users.sign_up("fan@example.com", "goodpassword")
        self.assertIsNone(user["auto_notify"])  # not asked yet
        self.assertEqual(user["window_minutes"], 10)
        user = self.users.update(user["id"], favorite_team=ARSENAL, auto_notify=True, window_minutes=5)
        self.assertEqual(user["favorite_team"]["name"], "Arsenal")
        self.assertTrue(user["auto_notify"])
        self.assertEqual(user["window_minutes"], 5)
        with self.assertRaises(UserError):
            self.users.update(user["id"], window_minutes=7)


class AlertStatusTests(unittest.TestCase):
    def user(self, favorite=None, auto=None):
        return {"favorite_team": favorite, "auto_notify": auto}

    def test_auto_notify_signs_up_for_favorite_team(self):
        s = alert_status(self.user(ARSENAL, True), FIXTURE, None)
        self.assertEqual(s, {"subscribed": True, "team": "home", "auto": True, "ask": False})

    def test_asks_when_not_auto(self):
        s = alert_status(self.user(ARSENAL, False), FIXTURE, None)
        self.assertEqual(s, {"subscribed": False, "team": "home", "auto": False, "ask": True})

    def test_asks_when_favorite_not_playing(self):
        s = alert_status(self.user(CHELSEA, True), FIXTURE, None)
        self.assertTrue(s["ask"])
        self.assertEqual(s["team"], "both")

    def test_saved_choice_wins(self):
        s = alert_status(self.user(ARSENAL, True), FIXTURE, {"team": "both", "declined": 0})
        self.assertEqual(s["team"], "both")
        declined = alert_status(self.user(ARSENAL, True), FIXTURE, {"team": "both", "declined": 1})
        self.assertFalse(declined["subscribed"])
        self.assertFalse(declined["ask"])

    def test_subscribe_and_decline(self):
        users = Users(":memory:")
        _, u = users.sign_up("fan@example.com", "goodpassword")
        users.subscribe(u["id"], 1557517, "away")
        self.assertEqual(users.subscription(u["id"], 1557517), {"team": "away", "declined": 0})
        users.decline(u["id"], 1557517)
        self.assertEqual(users.subscription(u["id"], 1557517)["declined"], 1)
        users.subscribe(u["id"], 1557517, "both")  # changed their mind
        self.assertEqual(users.subscription(u["id"], 1557517), {"team": "both", "declined": 0})


def snap(minute, **home):
    return Snapshot(minute * 60.0, f"{minute}'", TeamStats(**home), TeamStats())


class WindowTests(unittest.TestCase):
    def test_scaled_thresholds(self):
        five, ten, fifteen = rules_for(5), rules_for(10), rules_for(15)
        self.assertEqual((five.shots, ten.shots, fifteen.shots), (3, 5, 8))
        self.assertEqual((five.corners, ten.corners, fifteen.corners), (2, 3, 5))
        self.assertEqual((five.fouls, ten.fouls, fifteen.fouls), (2, 4, 6))
        self.assertEqual((five.offsides, ten.offsides, fifteen.offsides), (2, 2, 3))
        self.assertEqual((five.reds, fifteen.reds), (1, 1))
        self.assertEqual((five.must_watch_shots, fifteen.must_watch_shots), (4, 11))
        self.assertEqual(five.possession, fifteen.possession)
        with self.assertRaises(ValueError):
            rules_for(7)

    def test_five_minute_window_fires_sooner(self):
        five, ten = MomentumTracker(rules_for(5)), MomentumTracker(rules_for(10))
        for t in (five, ten):
            t.add_snapshot(snap(20))
        burst = snap(24, shots=3, corners=2)  # 3 shots + 2 corners in 4 minutes
        self.assertEqual([a.kind for a in five.add_snapshot(burst)], [MOMENTUM])
        self.assertEqual(ten.add_snapshot(burst), [])

    def test_fifteen_minute_window_needs_more(self):
        fifteen = MomentumTracker(rules_for(15))
        fifteen.add_snapshot(snap(20))
        self.assertEqual(fifteen.add_snapshot(snap(34, shots=6, corners=4)), [])
        self.assertEqual([a.kind for a in fifteen.add_snapshot(snap(35, shots=8, corners=5))], [MOMENTUM])

    def test_window_only_looks_back_its_length(self):
        five = MomentumTracker(rules_for(5))
        five.add_snapshot(snap(20))
        five.add_snapshot(snap(21, offsides=1))
        # Second offside 6 minutes later: outside the 5-minute window
        alerts = five.add_snapshot(snap(27, offsides=2))
        self.assertNotIn(NOT_LOCKED_IN, [a.kind for a in alerts])

    def test_alert_knows_its_window(self):
        five = MomentumTracker(rules_for(5))
        five.add_snapshot(snap(20))
        alert = five.add_snapshot(snap(24, shots=3, corners=2))[0]
        self.assertEqual(alert.rules.minutes, 5)


if __name__ == "__main__":
    unittest.main()
