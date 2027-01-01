"""The user's own word on a Sports event: what game it is, or that it is over.

"What game is this?" (owner, 2026-12-31). An answer is for one event, on all its listings:
the same two teams (or title) starting within ``events_same_start``. One with a league and
both teams makes a normal game (:func:`with_set_games`, read by ``load_games``, so alerts
and recording work), standing in for the finder's own game of the same teams and start.
One with less only labels the event (``event_placing.place``).

The user's answer always beats the app's, and removing it brings the app's back.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, fields
from datetime import datetime, timedelta
from functools import cached_property
from typing import NamedTuple, Optional

from sqlalchemy import delete, or_, select

from streamselect.core import app_tuning, sports_catalog
from streamselect.core.games.models import EventAnswerDB, GameDB, GameFeedDB
from streamselect.data.event_placing import event_key, sides_of, team_side

SET, FINISHED = "set", "finished"
#: The answers read for the page and the alert check: the latest starts. Older ones are
#: about games long over and only listed in Settings.
RECENT = 200


@dataclass(frozen=True)
class EventAnswer:
    """One stored answer (fields: ``EventAnswerDB``)."""

    kind: str
    title: str
    start_utc: datetime
    answered_at: datetime
    key: str = ""
    sport: str = ""
    league: str = ""
    detail: str = ""
    team_a: str = ""
    team_b: str = ""
    also_a: str = ""
    also_b: str = ""
    was: str = ""
    channels: int = 1
    id: int = 0

    @property
    def is_game(self) -> bool:
        """Enough for a normal game: a league of a sport the page has, and two teams."""
        return bool(self.kind == SET and self.league and self.team_a and self.team_b
                    and self.sport in {lg.sport for lg in sports_catalog.finder_leagues()})

    @property
    def label(self) -> str:
        """"Basketball · NCAA (Women's) · Horizon League"."""
        return " · ".join(t for t in (sports_catalog.sport_label(self.sport),
                                       sports_catalog.league_label(self.sport, self.league), self.detail) if t)

    @property
    def name(self) -> str:
        return f"{self.team_a} vs. {self.team_b}" if self.team_a and self.team_b else self.title

    @cached_property
    def _teams(self) -> tuple[tuple[set, set], ...]:
        """For each team: (its names, the "also called" ones). A nickname is shared by many
        schools, so it counts only beside the other team's own name."""
        out = []
        for said, team, also in zip(sides_of(self.title), (self.team_a, self.team_b), (self.also_a, self.also_b)):
            out.append(({s for s in (team_side(said), team_side(team)) if s}, {s for s in (team_side(also),) if s}))
        return tuple(out)

    def fits(self, title: str, start: datetime, within: timedelta) -> bool:
        """Whether a listing with this title and start is the event answered."""
        if abs(start - self.start_utc) > within:
            return False
        if event_key(title) == self.key:
            return True
        one, two = (team_side(s) for s in sides_of(title))
        if self.kind != SET or not one or not two:
            return False
        (a, a_also), (b, b_also) = self._teams
        return any((x in a and y in b | b_also) or (x in a | a_also and y in b) for x, y in ((one, two), (two, one)))


_COLUMNS = tuple(f.name for f in fields(EventAnswer))


def load_answers(session, kind: Optional[str] = None, limit: Optional[int] = None) -> list[EventAnswer]:
    """The answers, the latest start first."""
    query = select(EventAnswerDB).order_by(EventAnswerDB.start_utc.desc(), EventAnswerDB.id.desc()).limit(limit)
    if kind:
        query = query.where(EventAnswerDB.kind == kind)
    return [EventAnswer(**{c: getattr(row, c) for c in _COLUMNS}) for row in session.scalars(query)]


def save_answer(session, answer: EventAnswer) -> None:
    """Store *answer* in place of the same event's earlier one of its kind."""
    key = answer.key or event_key(answer.title)
    session.execute(delete(EventAnswerDB).where(EventAnswerDB.kind == answer.kind, EventAnswerDB.key == key,
                                                EventAnswerDB.start_utc == answer.start_utc))
    values = {c: getattr(answer, c) for c in _COLUMNS if c != "id"}
    session.add(EventAnswerDB(**{**values, "key": key}))


def remove_answers(session, ids: Iterable[int]) -> None:
    session.execute(delete(EventAnswerDB).where(EventAnswerDB.id.in_(list(ids))))


def near(column, answers: Iterable[EventAnswer], within: timedelta, late: timedelta = timedelta()):
    """SQL: *column* within reach of an answer's start (*late*: a start stored that much after it)."""
    return or_(*(column.between(start - within, start + within + late) for start in {a.start_utc for a in answers}))


class SetGame(NamedTuple):
    """A game the user set, with the columns ``load_games`` reads of a ``GameDB`` row. Its
    id is the answer's, negative: never a stored game's."""

    id: int
    sport: str
    league: str
    team_a: str
    team_b: str
    start_utc: datetime
    collections: int
    detail: str
    level: int = 1
    replay: bool = False
    home_team: str = ""


class SetFeed(NamedTuple):
    """One of its channels, with the columns ``load_games`` reads of a ``GameFeedDB`` row."""

    game_id: int
    channel_id: Optional[str]
    source: str
    collection: str
    name: str
    from_guide: bool = False
    time_from: str = ""


def with_set_games(session, sport: str, rows: list, hidden_provider_ids: set[str], *, add: bool) -> tuple[list, list]:
    """``(the finder's games of *sport* without those the user set as another, plus the
    games they set (when *add*); the channels of those)``."""
    answers = [a for a in load_answers(session, SET, RECENT) if a.is_game]
    if not answers:
        return rows, []
    from streamselect.data.other_events import SLOT_STEP, event_rows

    within = app_tuning.span("events_same_start")
    replaced: dict[int, int] = {}                 # the finder's game id -> the answer's
    for g in session.scalars(select(GameDB).where(near(GameDB.start_utc, answers, within))):
        mine = next((a for a in answers if a.fits(f"{g.team_a} vs. {g.team_b}", g.start_utc, within)), None)
        if mine is not None:
            replaced[g.id] = mine.id
    rows = [g for g in rows if g.id not in replaced]
    answers = [a for a in answers if a.sport == sport] if add else []
    if not answers:
        return rows, []
    from streamselect.core.database import ChannelDB

    feeds: dict[int, dict[str, SetFeed]] = {a.id: {} for a in answers}
    for row in event_rows(session, hidden_provider_ids, near(ChannelDB.event_start_time, answers, within, SLOT_STEP)):
        mine = next((a for a in answers if a.fits(row.title, row.start, within)), None)
        if mine is not None:
            ch = row.channel
            feeds[mine.id][ch.channel_id] = SetFeed(-mine.id, ch.channel_id, ch.provider_id, ch.collection, ch.name)
    theirs = [gid for gid, aid in replaced.items() if aid in feeds]
    for f in session.scalars(select(GameFeedDB).where(GameFeedDB.game_id.in_(theirs))) if theirs else ():
        aid = replaced[f.game_id]
        feeds[aid].setdefault(f.channel_id or f.name, SetFeed(-aid, f.channel_id, f.source, f.collection, f.name,
                                                              f.from_guide, f.time_from))
    for a in answers:
        if mine := feeds[a.id]:
            one, two = sorted((a.team_a, a.team_b))
            rows.append(SetGame(-a.id, a.sport, a.league, one, two, a.start_utc,
                                len({f.collection for f in mine.values()}), a.detail))
    return sorted(rows, key=lambda g: (g.start_utc, g.team_a)), [f for mine in feeds.values() for f in mine.values()]
