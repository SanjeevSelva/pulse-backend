"""User accounts, login sessions and match subscriptions (SQLite).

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
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TEAM_CHOICES = ("home", "away", "both")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash BLOB NOT NULL,
    salt BLOB NOT NULL,
    created_at REAL NOT NULL,
    favorite_team_id INTEGER,
    favorite_team_name TEXT,
    favorite_team_logo TEXT,
    auto_notify INTEGER,           -- NULL = not asked yet, 0 = no, 1 = yes
    window_minutes INTEGER NOT NULL DEFAULT 10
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
        return public_user(row) if row else None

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
        return token, public_user(row)

    # Preferences --------------------------------------------------------

    def update(self, user_id, favorite_team=None, auto_notify=None, window_minutes=None):
        sets, values = [], []
        if favorite_team is not None:
            sets += ["favorite_team_id = ?", "favorite_team_name = ?", "favorite_team_logo = ?"]
            values += [favorite_team["id"], favorite_team["name"], favorite_team.get("logo")]
        if auto_notify is not None:
            sets.append("auto_notify = ?")
            values.append(1 if auto_notify else 0)
        if window_minutes is not None:
            if window_minutes not in WINDOW_CHOICES:
                raise UserError(f"Window must be one of {WINDOW_CHOICES} minutes.")
            sets.append("window_minutes = ?")
            values.append(window_minutes)
        with self.lock:
            if sets:
                self.db.execute(f"UPDATE users SET {', '.join(sets)} WHERE id = ?", (*values, user_id))
                self.db.commit()
            row = self.db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return public_user(row)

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


def alert_status(user, fixture, saved):
    """Whether a user gets alerts for a covered match, and whether to ask them.

    saved: their subscriptions row for this fixture, or None.
    Returns {"subscribed", "team", "auto", "ask"}.
    """
    fav = user.get("favorite_team") or {}
    fav_side = None
    if fixture and fav.get("id"):
        for side in ("home", "away"):
            if fixture["teams"][side]["id"] == fav["id"]:
                fav_side = side

    if saved and saved["declined"]:
        return {"subscribed": False, "team": None, "auto": False, "ask": False}
    if saved:
        return {"subscribed": True, "team": saved["team"], "auto": False, "ask": False}
    # Notify-every-time users are signed up for their team's matches automatically.
    if user.get("auto_notify") and fav_side:
        return {"subscribed": True, "team": fav_side, "auto": True, "ask": False}
    return {"subscribed": False, "team": fav_side or "both", "auto": False, "ask": True}


def hash_password(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def public_user(row):
    """What the app is allowed to see about a user (no password data)."""
    favorite = None
    if row["favorite_team_id"] is not None:
        favorite = {"id": row["favorite_team_id"], "name": row["favorite_team_name"],
                    "logo": row["favorite_team_logo"]}
    auto = row["auto_notify"]
    return {
        "id": row["id"],
        "email": row["email"],
        "favorite_team": favorite,
        "auto_notify": None if auto is None else bool(auto),
        "window_minutes": row["window_minutes"],
    }
