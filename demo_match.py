"""A simulated match for building and testing the app without API requests.

It produces fixture data shaped like API-Football's, on a fast clock:
one match minute takes 2 real seconds, so a whole game (with a shortened
half-time) plays out in about 4 minutes. Some stretches are scripted so
every kind of alert shows up.
"""

import random

SPEED = 30  # match seconds per real second
FIRST_HALF_MINUTES = 48  # 45 + 3 stoppage
HALF_TIME_MINUTES = 15
SECOND_HALF_MINUTES = 49  # 45 + 4 stoppage

# Real API-Football team ids, so the demo shows the clubs' logos.
HOME = {"id": 42, "name": "Arsenal", "logo": "https://media.api-sports.io/football/teams/42.png"}
AWAY = {"id": 33, "name": "Manchester United", "logo": "https://media.api-sports.io/football/teams/33.png"}

# (played minute, side, stat, count). Played minutes run 0-97, half-time excluded;
# second-half match minute = played minute - 3.
SCRIPT = [
    # Arsenal momentum, first level: shots + corners
    *[(m, "home", "shots", 1) for m in (18, 19, 21, 22, 24)],
    *[(m, "home", "corners", 1) for m in (19, 22, 25)],
    # Spicy: a burst of fouls and two yellows
    *[(m, side, "fouls", 1) for m, side in ((32, "home"), (33, "away"), (35, "away"), (36, "home"))],
    (34, "away", "yellow_cards", 1), (37, "home", "yellow_cards", 1),
    # United not locked in: two offsides
    (40, "away", "offsides", 1), (43, "away", "offsides", 1),
    # Arsenal must-watch siege early in the second half: shots + possession
    *[(m, "home", "shots", 1) for m in (61, 62, 63, 64, 66, 67, 68, 69)],
    *[(m, "home", "corners", 1) for m in (62, 65)],
    # A red card for United
    (80, "away", "red_cards", 1), (80, "away", "fouls", 1),
]
GOALS = [(27, "away"), (70, "home"), (88, "home")]
SIEGE = range(59, 71)  # played minutes where Arsenal dominate the ball


class DemoMatch:
    def __init__(self, seed=7):
        self.t = -10.0  # match clock in seconds; kickoff is 0
        self.timeline = build_timeline(random.Random(seed))

    def clock(self):
        return self.t

    def sleep_with(self, real_sleep):
        """Advance the match clock, sleeping 1/SPEED as long in real time."""
        def sleep(seconds):
            self.t += seconds
            real_sleep(seconds / SPEED)
        return sleep

    def fetch(self, _fixture_id):
        return self.fixture_at(self.t), None

    def fixture_at(self, t):
        minute = t / 60
        second_half_start = FIRST_HALF_MINUTES + HALF_TIME_MINUTES
        if t < 0:
            short, long, elapsed, extra, played = "NS", "Not Started", None, None, None
        elif minute < FIRST_HALF_MINUTES:
            short, long, played = "1H", "First Half", int(minute)
            elapsed, extra = split_minute(played + 1, 45)
        elif minute < second_half_start:
            short, long, elapsed, extra, played = "HT", "Halftime", 45, None, FIRST_HALF_MINUTES - 1
        elif minute < second_half_start + SECOND_HALF_MINUTES:
            into = int(minute - second_half_start)
            short, long, played = "2H", "Second Half", FIRST_HALF_MINUTES + into
            elapsed, extra = split_minute(46 + into, 90)
        else:
            short, long, elapsed, extra = "FT", "Match Finished", 90, None
            played = FIRST_HALF_MINUTES + SECOND_HALF_MINUTES - 1

        stats = self.timeline[played] if played is not None else None
        goals = {"home": None, "away": None}
        if played is not None:
            goals = {side: sum(1 for m, s in GOALS if s == side and m <= played) for side in ("home", "away")}
        return {
            "fixture": {"id": 0, "timestamp": 0,
                        "status": {"short": short, "long": long, "elapsed": elapsed, "extra": extra}},
            "league": {"id": 0, "name": "Pulse Demo", "country": "Demo", "logo": None, "round": "Simulated match"},
            "teams": {"home": HOME, "away": AWAY},
            "goals": goals,
            "statistics": [] if stats is None else [
                {"team": {"id": HOME["id"]}, "statistics": api_stats(stats["home"])},
                {"team": {"id": AWAY["id"]}, "statistics": api_stats(stats["away"])},
            ],
        }


def split_minute(minute, half_end):
    return (minute, None) if minute <= half_end else (half_end, minute - half_end)


def build_timeline(rng):
    """Running totals for every played minute."""
    total_minutes = FIRST_HALF_MINUTES + SECOND_HALF_MINUTES
    events = list(SCRIPT)
    # Quiet background play outside the scripted stretches.
    for m in range(total_minutes):
        for side in ("home", "away"):
            if rng.random() < 0.06:
                events.append((m, side, "shots", 1))
            if rng.random() < 0.05:
                events.append((m, side, "fouls", 1))
            if rng.random() < 0.02:
                events.append((m, side, "corners", 1))

    keys = ("shots", "corners", "fouls", "yellow_cards", "red_cards", "offsides")
    totals = {side: dict.fromkeys(keys, 0) for side in ("home", "away")}
    home_ball_seconds = 0.0
    timeline = []
    for m in range(total_minutes):
        for em, side, stat, count in events:
            if em == m:
                totals[side][stat] += count
        share = 0.86 if m in SIEGE else min(0.65, max(0.35, rng.gauss(0.52, 0.08)))
        home_ball_seconds += share * 60
        home_possession = round(100 * home_ball_seconds / ((m + 1) * 60))
        timeline.append({
            "home": {**totals["home"], "possession": home_possession},
            "away": {**totals["away"], "possession": 100 - home_possession},
        })
    return timeline


def api_stats(s):
    return [
        {"type": "Total Shots", "value": s["shots"]},
        {"type": "Corner Kicks", "value": s["corners"]},
        {"type": "Ball Possession", "value": f"{s['possession']}%"},
        {"type": "Fouls", "value": s["fouls"]},
        {"type": "Yellow Cards", "value": s["yellow_cards"] or None},
        {"type": "Red Cards", "value": s["red_cards"] or None},
        {"type": "Offsides", "value": s["offsides"]},
    ]
