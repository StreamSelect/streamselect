"""Record every game a record rule covers (owner, 2026-12-01: AR1-AR10, defaults).

A record rule is an event rule with ``action=RECORD`` (``games.alerts``): a team, two
teams meeting, or a whole league. A game is due when a rule covers it, it is a
certain game (level 1) and not a replay, it starts within the horizon and is not
over, and no recording of it exists in ANY state: a cancelled one is the user saying
"not this one", so it is never re-created (the per-event exemption).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Iterable, Mapping

from streamselect.core.games.recorded import game_recording
from streamselect.data.games_alerts import EventAlert
from streamselect.data.games_read import GameDTO

#: How far ahead games are scheduled: far enough to show RECORD ON early.
HORIZON = timedelta(days=2)
#: A sport with no settings: long enough for most games; the recording can be extended.
_FALLBACK_LENGTH = timedelta(hours=3)


def usual_length(sport_settings) -> timedelta:
    """How long a game of a sport with *sport_settings* (or None) usually lasts."""
    return getattr(sport_settings, "usual_length", None) or _FALLBACK_LENGTH


def length_of(game: GameDTO, settings: Mapping) -> timedelta:
    return usual_length(settings.get(game.sport))


def games_to_record(games: Iterable[GameDTO], rules: Iterable[EventAlert], recordings: list,
                    now: datetime, settings: Mapping) -> list[GameDTO]:
    """The games to schedule now (*recordings*: ``RecordingManager.history()``)."""
    rules = list(rules)
    out = []
    for g in games:
        end = g.start_utc + length_of(g, settings)
        if g.replay or g.level != 1 or not (now < end and g.start_utc < now + HORIZON):
            continue
        if not any(r.matches(g) for r in rules):
            continue
        ids = [f.channel_id for f in g.feeds]
        claimed = [r for r in recordings if r.channel_id in set(ids)
                   and g.start_utc < r.ends_at and r.starts_at < end]
        if claimed or game_recording(ids, g.start_utc, end, recordings) is not None:
            continue
        out.append(g)
    return out
