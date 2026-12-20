"""Alert rules, measured over a window of 5, 10 or 15 minutes.

The 10-minute rules are the originals:

Momentum (per team): at least 2 of
  - 5 or more shots
  - 3 or more corners
  - 70% or more possession
  The alert gets louder when shots and possession are both high, up to
  "must watch" (7+ shots AND 75%+ possession).
Spicy (whole match, both teams added together): any of
  - 4 or more fouls
  - 2 or more yellow cards
  - 1 or more red cards
Not locked in (per team):
  - caught offside 2 or more times

The 5- and 15-minute rules scale each count in proportion to the window
(rounded up), but a rule that needs 2+ events in 10 minutes never drops
below 2, because one event on its own isn't a pattern. A red card is always
1. Possession percentages stay the same for every window.

  window       5    10   15
  shots        3     5    8
  corners      2     3    5
  fouls        2     4    6
  yellows      2     2    3
  offsides     2     2    3
  must-watch   4     7   11 shots (+75% possession)

API-Football only reports running totals for the whole match, so each rule
compares the latest snapshot with the one from one window earlier.
Possession over the window is estimated from the match-long percentages
(API-Football has no final-third possession stat).
"""

import math
from dataclasses import dataclass, field

BASE_MINUTES = 10
WINDOW_CHOICES = (5, 10, 15)
DEFAULT_WINDOW = 10

# The original 10-minute thresholds.
SHOTS_THRESHOLD = 5
CORNERS_THRESHOLD = 3
POSSESSION_THRESHOLD = 70.0
SIGNALS_NEEDED = 2
MUST_WATCH_SHOTS = 7
MUST_WATCH_POSSESSION = 75.0
FOULS_THRESHOLD = 4
YELLOWS_THRESHOLD = 2
REDS_THRESHOLD = 1
OFFSIDES_THRESHOLD = 2

SIDES = ("home", "away")
MOMENTUM = "momentum"
SPICY = "spicy"
NOT_LOCKED_IN = "not_locked_in"


@dataclass(frozen=True)
class Rules:
    minutes: int
    shots: int
    corners: int
    possession: float
    must_watch_shots: int
    must_watch_possession: float
    fouls: int
    yellows: int
    reds: int
    offsides: int

    @property
    def window_seconds(self):
        return self.minutes * 60

    @property
    def min_possession_seconds(self):
        # Possession estimated over a very short span is too noisy to trust.
        return self.window_seconds / 2

    @property
    def cooldown_seconds(self):
        # After an alert, wait one window before sending the same kind again.
        return self.window_seconds


def scale(count, minutes):
    """Scale a 10-minute count to another window."""
    scaled = math.ceil(count * minutes / BASE_MINUTES)
    return max(scaled, 2) if count >= 2 else scaled


def rules_for(minutes):
    if minutes not in WINDOW_CHOICES:
        raise ValueError(f"Window must be one of {WINDOW_CHOICES}, not {minutes}")
    return Rules(
        minutes=minutes,
        shots=scale(SHOTS_THRESHOLD, minutes),
        corners=scale(CORNERS_THRESHOLD, minutes),
        possession=POSSESSION_THRESHOLD,
        must_watch_shots=scale(MUST_WATCH_SHOTS, minutes),
        must_watch_possession=MUST_WATCH_POSSESSION,
        fouls=scale(FOULS_THRESHOLD, minutes),
        yellows=scale(YELLOWS_THRESHOLD, minutes),
        reds=REDS_THRESHOLD,
        offsides=scale(OFFSIDES_THRESHOLD, minutes),
    )


DEFAULT_RULES = rules_for(DEFAULT_WINDOW)


@dataclass
class TeamStats:
    shots: int = 0
    corners: int = 0
    possession: float | None = None  # match-long percentage, e.g. 55.0
    fouls: int = 0
    yellow_cards: int = 0
    red_cards: int = 0
    offsides: int = 0


@dataclass
class Snapshot:
    played_seconds: float  # time played so far, half-time excluded
    minute_label: str  # e.g. "67'" or "45+2'"
    home: TeamStats
    away: TeamStats


@dataclass
class Window:
    """What one team did in the last window."""
    shots: int
    corners: int
    possession: float | None
    fouls: int
    yellow_cards: int
    red_cards: int
    offsides: int
    seconds: float


@dataclass
class Alert:
    kind: str  # MOMENTUM, SPICY or NOT_LOCKED_IN
    side: str | None  # "home"/"away", or None for whole-match alerts
    minute_label: str
    windows: dict  # side -> Window
    triggered: list[str] = field(default_factory=list)
    rules: Rules = DEFAULT_RULES


def parse_team_stats(statistics):
    """Turn API-Football's [{"type": ..., "value": ...}] list into TeamStats."""
    values = {s["type"]: s["value"] for s in statistics}

    def as_int(name):
        try:
            return int(values.get(name))
        except (TypeError, ValueError):
            return 0  # API-Football sends null instead of 0

    possession = values.get("Ball Possession")
    try:
        possession = float(str(possession).rstrip("%"))
    except ValueError:
        possession = None

    return TeamStats(
        shots=as_int("Total Shots"),
        corners=as_int("Corner Kicks"),
        possession=possession,
        fouls=as_int("Fouls"),
        yellow_cards=as_int("Yellow Cards"),
        red_cards=as_int("Red Cards"),
        offsides=as_int("Offsides"),
    )


def team_window(history, side, rules=DEFAULT_RULES):
    """Compare the latest snapshot with the one a window earlier."""
    now = history[-1]
    window_start = now.played_seconds - rules.window_seconds
    base = next(s for s in history if s.played_seconds >= window_start)
    span = now.played_seconds - base.played_seconds
    n, b = getattr(now, side), getattr(base, side)

    possession = None
    if span >= rules.min_possession_seconds and n.possession is not None and b.possession is not None:
        # Possession time so far = percentage x time played, so the
        # difference between two snapshots is possession time in between.
        held = n.possession * now.played_seconds - b.possession * base.played_seconds
        possession = max(0.0, min(100.0, held / span))

    return Window(
        shots=n.shots - b.shots,
        corners=n.corners - b.corners,
        possession=possession,
        fouls=n.fouls - b.fouls,
        yellow_cards=n.yellow_cards - b.yellow_cards,
        red_cards=n.red_cards - b.red_cards,
        offsides=n.offsides - b.offsides,
        seconds=span,
    )


def momentum_triggers(w, rules=DEFAULT_RULES):
    triggered = []
    if w.shots >= rules.shots:
        triggered.append("shots")
    if w.corners >= rules.corners:
        triggered.append("corners")
    if w.possession is not None and w.possession >= rules.possession:
        triggered.append("possession")
    return triggered if len(triggered) >= SIGNALS_NEEDED else []


def momentum_level(w, rules=DEFAULT_RULES):
    """3 = must watch: lots of shots AND dominant possession together.
    2 = shots and possession both over the normal thresholds, or lots of shots.
    1 = any other momentum alert."""
    possession = w.possession or 0
    if w.shots >= rules.must_watch_shots and possession >= rules.must_watch_possession:
        return 3
    if w.shots >= rules.must_watch_shots or (
        w.shots >= rules.shots and possession >= rules.possession
    ):
        return 2
    return 1


def spicy_triggers(home, away, rules=DEFAULT_RULES):
    triggered = []
    if home.fouls + away.fouls >= rules.fouls:
        triggered.append("fouls")
    if home.yellow_cards + away.yellow_cards >= rules.yellows:
        triggered.append("yellow_cards")
    if home.red_cards + away.red_cards >= rules.reds:
        triggered.append("red_cards")
    return triggered


def not_locked_in_triggers(w, rules=DEFAULT_RULES):
    return ["offsides"] if w.offsides >= rules.offsides else []


class MomentumTracker:
    def __init__(self, rules=DEFAULT_RULES):
        self.rules = rules
        self.history = []
        self.last_alert_at = {}  # (kind, side) -> played_seconds
        self.last_level = {}  # (kind, side) -> momentum level of that alert

    def windows(self):
        return {side: team_window(self.history, side, self.rules) for side in SIDES}

    def add_snapshot(self, snapshot):
        """Record a snapshot and return the alerts it triggers."""
        rules = self.rules
        self.history.append(snapshot)
        # Keep only what the window needs.
        cutoff = snapshot.played_seconds - rules.window_seconds - 60
        while len(self.history) > 2 and self.history[1].played_seconds <= cutoff:
            self.history.pop(0)

        windows = self.windows()
        candidates = [(SPICY, None, spicy_triggers(windows["home"], windows["away"], rules))]
        for side in SIDES:
            candidates.append((MOMENTUM, side, momentum_triggers(windows[side], rules)))
            candidates.append((NOT_LOCKED_IN, side, not_locked_in_triggers(windows[side], rules)))

        alerts = []
        for kind, side, triggered in candidates:
            if not triggered:
                continue
            key = (kind, side)
            level = momentum_level(windows[side], rules) if kind == MOMENTUM else 0
            last = self.last_alert_at.get(key)
            in_cooldown = last is not None and snapshot.played_seconds - last < rules.cooldown_seconds
            # A momentum alert that steps up a level gets through the cooldown,
            # so a building siege can still escalate to "must watch".
            if in_cooldown and level <= self.last_level.get(key, 0):
                continue
            self.last_alert_at[key] = snapshot.played_seconds
            self.last_level[key] = level
            alerts.append(Alert(kind, side, snapshot.minute_label, windows, triggered, rules))
        return alerts


def wants_alert(preference, alert):
    """preference is "home", "away" or "both". Whole-match alerts go to everyone."""
    return alert.side is None or preference == "both" or preference == alert.side
