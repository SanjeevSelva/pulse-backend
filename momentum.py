"""Momentum rules.

A team "has momentum" when at least 2 of these happen within the last 10 minutes:
  - 5 or more shots
  - 3 or more corners
  - 70% or more possession

API-Football only reports running totals for the whole match, so each rule
compares the latest snapshot with the one from about 10 minutes earlier.
Possession over the window is estimated from the match-long percentages
(API-Football has no final-third possession stat).
"""

from dataclasses import dataclass, field

WINDOW_SECONDS = 10 * 60
SHOTS_THRESHOLD = 5
CORNERS_THRESHOLD = 3
POSSESSION_THRESHOLD = 70.0
# Possession estimated over a very short span is too noisy to trust.
MIN_POSSESSION_WINDOW_SECONDS = 5 * 60
SIGNALS_NEEDED = 2
# After alerting for a team, wait this long before alerting for it again.
COOLDOWN_SECONDS = 10 * 60

SIDES = ("home", "away")


@dataclass
class TeamStats:
    shots: int
    corners: int
    possession: float | None  # match-long percentage, e.g. 55.0


@dataclass
class Snapshot:
    played_seconds: float  # time played so far, half-time excluded
    minute_label: str  # e.g. "67'" or "45+2'"
    home: TeamStats
    away: TeamStats


@dataclass
class Signals:
    shots: int
    corners: int
    possession: float | None
    window_seconds: float
    triggered: list[str] = field(default_factory=list)


@dataclass
class Alert:
    side: str
    minute_label: str
    signals: Signals


def parse_team_stats(statistics):
    """Turn API-Football's [{"type": ..., "value": ...}] list into TeamStats."""
    values = {s["type"]: s["value"] for s in statistics}

    def as_int(value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    possession = values.get("Ball Possession")
    try:
        possession = float(str(possession).rstrip("%"))
    except ValueError:
        possession = None

    return TeamStats(
        shots=as_int(values.get("Total Shots")),
        corners=as_int(values.get("Corner Kicks")),
        possession=possession,
    )


def window_signals(history, side):
    """Measure one team's last-10-minutes stats and which rules they meet."""
    now = history[-1]
    window_start = now.played_seconds - WINDOW_SECONDS
    base = next(s for s in history if s.played_seconds >= window_start)
    span = now.played_seconds - base.played_seconds

    now_stats = getattr(now, side)
    base_stats = getattr(base, side)
    signals = Signals(
        shots=now_stats.shots - base_stats.shots,
        corners=now_stats.corners - base_stats.corners,
        possession=None,
        window_seconds=span,
    )

    if (
        span >= MIN_POSSESSION_WINDOW_SECONDS
        and now_stats.possession is not None
        and base_stats.possession is not None
    ):
        # Possession time so far = percentage x time played, so the
        # difference between two snapshots is possession time in between.
        held = (
            now_stats.possession * now.played_seconds
            - base_stats.possession * base.played_seconds
        )
        signals.possession = max(0.0, min(100.0, held / span))

    if signals.shots >= SHOTS_THRESHOLD:
        signals.triggered.append("shots")
    if signals.corners >= CORNERS_THRESHOLD:
        signals.triggered.append("corners")
    if signals.possession is not None and signals.possession >= POSSESSION_THRESHOLD:
        signals.triggered.append("possession")
    return signals


class MomentumTracker:
    def __init__(self):
        self.history = []
        self.last_alert_at = {}  # side -> played_seconds of last alert

    def add_snapshot(self, snapshot):
        """Record a snapshot and return the alerts it triggers."""
        self.history.append(snapshot)
        # Keep only what the window needs.
        cutoff = snapshot.played_seconds - WINDOW_SECONDS - 60
        while len(self.history) > 2 and self.history[1].played_seconds <= cutoff:
            self.history.pop(0)

        alerts = []
        for side in SIDES:
            signals = window_signals(self.history, side)
            if len(signals.triggered) < SIGNALS_NEEDED:
                continue
            last = self.last_alert_at.get(side)
            if last is not None and snapshot.played_seconds - last < COOLDOWN_SECONDS:
                continue
            self.last_alert_at[side] = snapshot.played_seconds
            alerts.append(Alert(side, snapshot.minute_label, signals))
        return alerts


def wants_alert(preference, side):
    """preference is "home", "away" or "both"."""
    return preference == "both" or preference == side


def describe(alert, team_name):
    s = alert.signals
    parts = []
    if "shots" in s.triggered:
        parts.append(f"{s.shots} shots")
    if "corners" in s.triggered:
        parts.append(f"{s.corners} corners")
    if "possession" in s.triggered:
        parts.append(f"{s.possession:.0f}% possession")
    minutes = round(s.window_seconds / 60)
    return f"{team_name} have momentum ({alert.minute_label}): {', '.join(parts)} in the last {minutes} min"
