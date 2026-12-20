"""Notification wording and look.

Momentum alerts come in three levels (see momentum_level in momentum.py).
The loudest, "must watch", needs lots of shots AND dominant possession
together, so it is rare. A headline is never reused until every other one
in its level has been shown.
"""

import random
from dataclasses import dataclass

from momentum import MOMENTUM, NOT_LOCKED_IN, SPICY, momentum_level

# level -> (emoji, sound, headlines). {team} is the team with momentum,
# {opponent} the other one. Level 3 headlines are shown in capitals.
MOMENTUM_LEVELS = {
    3: ("🚨", "Hero", [
        "A {team} goal is coming",
        "{team} are laying siege",
        "No mercy from {team}",
        "{team} are raining shots",
        "{opponent} need the fire brigade",
        "{team} are bombarding {opponent}",
        "Somebody stop {team}",
        "{team} in total demolition mode",
    ]),
    2: ("", "Glass", [
        "{team} are coming in waves",
        "{team} are relentless",
        "{opponent} are under the cosh",
        "{opponent} can't get out",
        "{team} smell blood",
        "{team} are camped in the {opponent} half",
        "Full siege mode for {team}",
    ]),
    1: ("", "Glass", [
        "{team} are heating up",
        "Here come {team}",
        "Something's brewing for {team}",
        "The pressure is on {opponent}",
        "{team} are getting closer",
        "{team} are knocking on the door",
        "{team} are turning the screw",
        "{team} are pinning {opponent} back",
    ]),
}
MUST_WATCH_LEVEL = 3

SPICY_STYLE = ("", "Spicy", "Funk")
NOT_LOCKED_IN_STYLE = ("", "Not locked in", "Basso")


@dataclass
class Notification:
    kind: str
    title: str
    subtitle: str
    body: str
    sound: str


class PhrasePicker:
    """Shuffle a list and hand out every item once before reshuffling."""

    def __init__(self, phrases, rng=random):
        self.phrases = list(phrases)
        self.rng = rng
        self.queue = []
        self.last = None

    def next(self):
        if not self.queue:
            self.queue = self.phrases[:]
            self.rng.shuffle(self.queue)
            # Don't repeat the last phrase across a reshuffle.
            if len(self.queue) > 1 and self.queue[0] == self.last:
                self.queue.append(self.queue.pop(0))
        self.last = self.queue.pop(0)
        return self.last


def with_emoji(emoji, text):
    return f"{emoji} {text}" if emoji else text


def other(side):
    return "away" if side == "home" else "home"


def plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


class MessageWriter:
    def __init__(self, rng=random):
        self.pickers = {level: PhrasePicker(phrases, rng)
                        for level, (_, _, phrases) in MOMENTUM_LEVELS.items()}

    def write(self, alert, names):
        """names: {"home": "Arsenal", "away": "Manchester United"}"""
        if alert.kind == MOMENTUM:
            return self._momentum(alert, names)
        if alert.kind == SPICY:
            return self._spicy(alert, names)
        if alert.kind == NOT_LOCKED_IN:
            return self._not_locked_in(alert, names)
        raise ValueError(f"Unknown alert kind {alert.kind}")

    def _momentum(self, alert, names):
        w = alert.windows[alert.side]
        level = momentum_level(w, alert.rules)
        emoji, sound, _ = MOMENTUM_LEVELS[level]
        team, opponent = names[alert.side], names[other(alert.side)]
        headline = self.pickers[level].next().format(team=team, opponent=opponent)
        if level == MUST_WATCH_LEVEL:
            headline = headline.upper()

        parts = []
        if "shots" in alert.triggered:
            parts.append(plural(w.shots, "shot"))
        if "corners" in alert.triggered:
            parts.append(plural(w.corners, "corner"))
        if "possession" in alert.triggered:
            parts.append(f"{w.possession:.0f}% of the ball")
        body = f"{' · '.join(parts)} in the last {round(w.seconds / 60)} min"
        subtitle = f"{alert.minute_label} · {names['home']} vs {names['away']}"
        if level == MUST_WATCH_LEVEL:
            subtitle = f"TUNE IN · {subtitle}"
        return Notification(
            kind=alert.kind,
            title=with_emoji(emoji, headline),
            subtitle=subtitle,
            body=body,
            sound=sound,
        )

    def _spicy(self, alert, names):
        emoji, title, sound = SPICY_STYLE
        home, away = alert.windows["home"], alert.windows["away"]
        parts = []
        if "red_cards" in alert.triggered:
            for side, w in (("home", home), ("away", away)):
                if w.red_cards:
                    parts.append(f"Red card for {names[side]}")
        if "yellow_cards" in alert.triggered:
            parts.append(plural(home.yellow_cards + away.yellow_cards, "yellow card"))
        if "fouls" in alert.triggered:
            parts.append(plural(home.fouls + away.fouls, "foul"))
        return Notification(
            kind=alert.kind,
            title=with_emoji(emoji, title),
            subtitle=f"{alert.minute_label} · {names['home']} vs {names['away']}",
            body=f"{' · '.join(parts)} in the last {round(home.seconds / 60)} min",
            sound=sound,
        )

    def _not_locked_in(self, alert, names):
        emoji, title, sound = NOT_LOCKED_IN_STYLE
        w = alert.windows[alert.side]
        return Notification(
            kind=alert.kind,
            title=with_emoji(emoji, f"{names[alert.side]} are {title.lower()}"),
            subtitle=f"{alert.minute_label} · {names['home']} vs {names['away']}",
            body=f"Caught offside {w.offsides} times in {round(w.seconds / 60)} min",
            sound=sound,
        )
