"""User accounts, login sessions, favorite teams, match subscriptions and
votes for the next day's streamed match (SQLite).

Passwords are stored only as salted scrypt hashes. Login sessions are random
tokens; the database keeps a SHA-256 of each token, never the token itself.
"""

import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from momentum import DEFAULT_WINDOW, WINDOW_CHOICES

DB_PATH = Path(__file__).parent / "data" / "pulse.db"
SESSION_SECONDS = 30 * 24 * 3600
MIN_PASSWORD_LENGTH = 8
MAX_FAVORITE_TEAMS = 50
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TEAM_CHOICES = ("home", "away", "both")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash BLOB NOT NULL,
    salt BLOB NOT NULL,
    created_at REAL NOT NULL,
    favorite_team_id INTEGER,      -- old single favorite; moved to favorite_teams
    favorite_team_name TEXT,
    favorite_team_logo TEXT,
    auto_notify INTEGER,           -- NULL = not asked yet, 0 = no, 1 = yes
    window_minutes INTEGER NOT NULL DEFAULT 10
);
CREATE TABLE IF NOT EXISTS favorite_teams (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    team_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    logo TEXT,
    PRIMARY KEY (user_id, team_id)
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS subscriptions (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    fixture_id INTEGER NOT NULL,
    team TEXT NOT NULL,            -- home | away | both
    declined INTEGER NOT NULL DEFAULT 0,  -- 1 = user said "not now"
    created_at REAL NOT NULL,
    PRIMARY KEY (user_id, fixture_id)
);
CREATE TABLE IF NOT EXISTS votes (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    vote_date TEXT NOT NULL,       -- the day the voted match is played
    fixture_id INTEGER NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (user_id, vote_date)
);
"""


class UserError(ValueError):
    """A problem to show the user (bad email, wrong password, ...)."""


class Users:
    def __init__(self, path=DB_PATH):
        if path != ":memory:":
            Path(path).parent.mkdir(exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()
        self._migrate()

    def _migrate(self):
        columns = {r["name"] for r in self.db.execute("PRAGMA table_info(users)")}
        if "onboarded" not in columns:
            self.db.execute("ALTER TABLE users ADD COLUMN onboarded INTEGER NOT NULL DEFAULT 0")
            # Anyone who had finished the old setup counts as onboarded.
            self.db.execute("UPDATE users SET onboarded = 1 WHERE auto_notify IS NOT NULL")
        # Move old single favorites into the favorite_teams table.
        self.db.execute(
            "INSERT OR IGNORE INTO favorite_teams (user_id, team_id, name, logo) "
            "SELECT id, favorite_team_id, favorite_team_name, favorite_team_logo FROM users "
            "WHERE favorite_team_id IS NOT NULL"
        )
        self.db.execute(
            "UPDATE users SET favorite_team_id = NULL, favorite_team_name = NULL, favorite_team_logo = NULL"
        )
        self.db.commit()

    # Accounts -----------------------------------------------------------

    def sign_up(self, email, password):
        email = (email or "").strip().lower()
        if not EMAIL_RE.match(email):
            raise UserError("Enter a valid email address.")
        if len(password or "") < MIN_PASSWORD_LENGTH:
            raise UserError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
        salt = secrets.token_bytes(16)
        with self.lock:
            try:
                cur = self.db.execute(
                    "INSERT INTO users (email, password_hash, salt, created_at, window_minutes) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (email, hash_password(password, salt), salt, time.time(), DEFAULT_WINDOW),
                )
                self.db.commit()
            except sqlite3.IntegrityError:
                raise UserError("An account with that email already exists.")
        return self._new_session(cur.lastrowid)

    def log_in(self, email, password):
        email = (email or "").strip().lower()
        with self.lock:
            row = self.db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        # Same message either way, so the form doesn't reveal which emails exist.
        if row is None or not hmac.compare_digest(hash_password(password or "", row["salt"]),
                                                  row["password_hash"]):
            raise UserError("Wrong email or password.")
        return self._new_session(row["id"])

    def log_out(self, token):
        with self.lock:
            self.db.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(token),))
            self.db.commit()

    def user_for_token(self, token):
        if not token:
            return None
        with self.lock:
            row = self.db.execute(
                "SELECT users.* FROM sessions JOIN users ON users.id = sessions.user_id "
                "WHERE token_hash = ? AND expires_at > ?",
                (hash_token(token), time.time()),
            ).fetchone()
            return self._public(row) if row else None

    def _new_session(self, user_id):
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.db.execute(
                "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                (hash_token(token), user_id, time.time() + SESSION_SECONDS),
            )
            self.db.execute("DELETE FROM sessions WHERE expires_at < ?", (time.time(),))
            self.db.commit()
            row = self.db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return token, self._public(row)

    def _public(self, row):
        """What the app is allowed to see about a user (no password data).
        Call with self.lock held."""
        teams = self.db.execute(
            "SELECT team_id, name, logo FROM favorite_teams WHERE user_id = ? ORDER BY name",
            (row["id"],),
        ).fetchall()
        auto = row["auto_notify"]
        return {
            "id": row["id"],
            "email": row["email"],
            "favorite_teams": [{"id": t["team_id"], "name": t["name"], "logo": t["logo"]} for t in teams],
            "auto_notify": None if auto is None else bool(auto),
            "window_minutes": row["window_minutes"],
            "onboarded": bool(row["onboarded"]),
        }

    # Preferences --------------------------------------------------------

    def update(self, user_id, favorite_teams=None, auto_notify=None, window_minutes=None, onboarded=None):
        """favorite_teams replaces the whole list ([] = no favorites); None leaves it alone."""
        sets, values = [], []
        if auto_notify is not None:
            sets.append("auto_notify = ?")
            values.append(1 if auto_notify else 0)
        if window_minutes is not None:
            if window_minutes not in WINDOW_CHOICES:
                raise UserError(f"Window must be one of {WINDOW_CHOICES} minutes.")
            sets.append("window_minutes = ?")
            values.append(window_minutes)
        if onboarded is not None:
            sets.append("onboarded = ?")
            values.append(1 if onboarded else 0)
        if favorite_teams is not None and len(favorite_teams) > MAX_FAVORITE_TEAMS:
            raise UserError(f"Pick at most {MAX_FAVORITE_TEAMS} teams.")
        with self.lock:
            if sets:
                self.db.execute(f"UPDATE users SET {', '.join(sets)} WHERE id = ?", (*values, user_id))
            if favorite_teams is not None:
                self.db.execute("DELETE FROM favorite_teams WHERE user_id = ?", (user_id,))
                self.db.executemany(
                    "INSERT OR IGNORE INTO favorite_teams (user_id, team_id, name, logo) VALUES (?, ?, ?, ?)",
                    [(user_id, t["id"], t["name"], t.get("logo")) for t in favorite_teams],
                )
            self.db.commit()
            row = self.db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return self._public(row)

    # Subscriptions ------------------------------------------------------

    def subscribe(self, user_id, fixture_id, team="both"):
        if team not in TEAM_CHOICES:
            raise UserError("Team must be home, away or both.")
        with self.lock:
            self.db.execute(
                "INSERT INTO subscriptions (user_id, fixture_id, team, declined, created_at) "
                "VALUES (?, ?, ?, 0, ?) ON CONFLICT (user_id, fixture_id) "
                "DO UPDATE SET team = excluded.team, declined = 0",
                (user_id, fixture_id, team, time.time()),
            )
            self.db.commit()

    def decline(self, user_id, fixture_id):
        """User said "not now" (or turned alerts off) for this match."""
        with self.lock:
            self.db.execute(
                "INSERT INTO subscriptions (user_id, fixture_id, team, declined, created_at) "
                "VALUES (?, ?, 'both', 1, ?) ON CONFLICT (user_id, fixture_id) DO UPDATE SET declined = 1",
                (user_id, fixture_id, time.time()),
            )
            self.db.commit()

    def subscription(self, user_id, fixture_id):
        with self.lock:
            row = self.db.execute(
                "SELECT team, declined FROM subscriptions WHERE user_id = ? AND fixture_id = ?",
                (user_id, fixture_id),
            ).fetchone()
        return dict(row) if row else None

    # Votes for the next day's streamed match -----------------------------

    def vote(self, user_id, vote_date, fixture_id):
        """One vote per user per day; voting again changes it."""
        with self.lock:
            self.db.execute(
                "INSERT INTO votes (user_id, vote_date, fixture_id, created_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (user_id, vote_date) DO UPDATE SET fixture_id = excluded.fixture_id, "
                "created_at = excluded.created_at",
                (user_id, vote_date, fixture_id, time.time()),
            )
            self.db.commit()

    def remove_vote(self, user_id, vote_date):
        with self.lock:
            self.db.execute("DELETE FROM votes WHERE user_id = ? AND vote_date = ?", (user_id, vote_date))
            self.db.commit()

    def my_vote(self, user_id, vote_date):
        with self.lock:
            row = self.db.execute(
                "SELECT fixture_id FROM votes WHERE user_id = ? AND vote_date = ?", (user_id, vote_date)
            ).fetchone()
        return row["fixture_id"] if row else None

    def tally(self, vote_date):
        """[(fixture_id, votes)], most votes first."""
        with self.lock:
            rows = self.db.execute(
                "SELECT fixture_id, COUNT(*) AS n FROM votes WHERE vote_date = ? "
                "GROUP BY fixture_id ORDER BY n DESC, MIN(created_at)",
                (vote_date,),
            ).fetchall()
        return [(r["fixture_id"], r["n"]) for r in rows]


def favorite_side(user, fixture):
    """"home"/"away" if one favorite team plays, "both" if both do, else None."""
    ids = {t["id"] for t in user.get("favorite_teams") or []}
    if not fixture or not ids:
        return None
    sides = [side for side in ("home", "away") if fixture["teams"][side]["id"] in ids]
    if len(sides) == 2:
        return "both"
    return sides[0] if sides else None


def alert_status(user, fixture, saved):
    """Whether a user gets alerts for a streamed match, and whether to ask them.

    saved: their subscriptions row for this fixture, or None.
    Returns {"subscribed", "team", "auto", "ask"}.
    """
    fav_side = favorite_side(user, fixture)
    if saved and saved["declined"]:
        return {"subscribed": False, "team": None, "auto": False, "ask": False}
    if saved:
        return {"subscribed": True, "team": saved["team"], "auto": False, "ask": False}
    # Notify-every-time users are signed up for their teams' matches automatically.
    if user.get("auto_notify") and fav_side:
        return {"subscribed": True, "team": fav_side, "auto": True, "ask": False}
    return {"subscribed": False, "team": fav_side or "both", "auto": False, "ask": True}


def hash_password(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()
