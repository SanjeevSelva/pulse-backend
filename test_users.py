"""Run with: python -m unittest -v
Accounts, subscriptions and alert windows. No API requests."""

import unittest

from momentum import MomentumTracker, Snapshot, TeamStats, rules_for, MOMENTUM, NOT_LOCKED_IN
from users import UserError, Users, alert_status, favorite_side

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
        user = self.users.update(user["id"], favorite_teams=[ARSENAL, CHELSEA], auto_notify=True, window_minutes=5)
        self.assertEqual([t["name"] for t in user["favorite_teams"]], ["Arsenal", "Chelsea"])
        self.assertTrue(user["auto_notify"])
        self.assertEqual(user["window_minutes"], 5)
        with self.assertRaises(UserError):
            self.users.update(user["id"], window_minutes=7)


class AlertStatusTests(unittest.TestCase):
    def user(self, favorite=None, auto=None):
        return {"favorite_teams": [favorite] if favorite else [], "auto_notify": auto}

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

    def test_both_teams_favorite(self):
        user = {"favorite_teams": [ARSENAL, {"id": 33, "name": "Manchester United"}], "auto_notify": True}
        self.assertEqual(favorite_side(user, FIXTURE), "both")
        self.assertEqual(alert_status(user, FIXTURE, None)["team"], "both")

    def test_no_favorites_is_asked(self):
        s = alert_status({"favorite_teams": [], "auto_notify": None}, FIXTURE, None)
        self.assertEqual(s, {"subscribed": False, "team": "both", "auto": False, "ask": True})

    def test_subscribe_and_decline(self):
        users = Users(":memory:")
        _, u = users.sign_up("fan@example.com", "goodpassword")
        users.subscribe(u["id"], 1557517, "away")
        self.assertEqual(users.subscription(u["id"], 1557517), {"team": "away", "declined": 0})
        users.decline(u["id"], 1557517)
        self.assertEqual(users.subscription(u["id"], 1557517)["declined"], 1)
        users.subscribe(u["id"], 1557517, "both")  # changed their mind
        self.assertEqual(users.subscription(u["id"], 1557517), {"team": "both", "declined": 0})


class FavoritesAndVotesTests(unittest.TestCase):
    def setUp(self):
        self.users = Users(":memory:")
        _, self.a = self.users.sign_up("a@example.com", "goodpassword")
        _, self.b = self.users.sign_up("b@example.com", "goodpassword")
        _, self.c = self.users.sign_up("c@example.com", "goodpassword")

    def test_no_favorites_and_clearing(self):
        u = self.users.update(self.a["id"], favorite_teams=[ARSENAL], onboarded=True)
        self.assertEqual(len(u["favorite_teams"]), 1)
        self.assertTrue(u["onboarded"])
        u = self.users.update(self.a["id"], favorite_teams=[])
        self.assertEqual(u["favorite_teams"], [])
        u = self.users.update(self.a["id"], window_minutes=15)  # leaves favorites alone
        self.assertEqual(u["favorite_teams"], [])

    def test_new_users_not_onboarded(self):
        self.assertFalse(self.a["onboarded"])

    def test_votes_tally_and_change(self):
        day = "2026-12-21"
        self.users.vote(self.a["id"], day, 100)
        self.users.vote(self.b["id"], day, 100)
        self.users.vote(self.c["id"], day, 200)
        self.assertEqual(self.users.tally(day), [(100, 2), (200, 1)])
        self.users.vote(self.a["id"], day, 200)  # changed their mind
        self.assertEqual(self.users.tally(day), [(200, 2), (100, 1)])
        self.assertEqual(self.users.my_vote(self.a["id"], day), 200)
        self.users.remove_vote(self.a["id"], day)
        self.assertIsNone(self.users.my_vote(self.a["id"], day))
        self.assertEqual(self.users.tally("2026-12-22"), [])

    def test_old_single_favorite_migrates(self):
        import os, sqlite3, tempfile
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        old = sqlite3.connect(path)
        old.executescript(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT UNIQUE, password_hash BLOB, salt BLOB,"
            " created_at REAL, favorite_team_id INTEGER, favorite_team_name TEXT, favorite_team_logo TEXT,"
            " auto_notify INTEGER, window_minutes INTEGER NOT NULL DEFAULT 10);"
            "INSERT INTO users VALUES (1, 'old@example.com', x'00', x'00', 0, 42, 'Arsenal', NULL, 1, 10);"
        )
        old.commit()
        old.close()
        users = Users(path)
        row = users.db.execute("SELECT * FROM users WHERE id = 1").fetchone()
        u = users._public(row)
        self.assertEqual([t["name"] for t in u["favorite_teams"]], ["Arsenal"])
        self.assertTrue(u["onboarded"])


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
