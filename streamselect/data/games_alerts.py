"""Event alerts: "tell me before this event / every Wild event / whenever these two meet".

Stored in the ONE watch-rule table (``alert_patterns``, the settled "one list"
rule and its guard) under their own ``pattern_type`` so the two dozen EPG/VOD
readers of keyword rules never see them (Sports Desk rev 4, SV-Q42):

* ``pattern_value`` — the side(s), joined by :data:`SEP`
* ``match_mode`` — ``"any"`` for one side, ``"all"`` for both sides
* ``description`` — a ``game_key`` for a one-event alert (it expires with that
  event), empty for a standing rule
* ``applies_to`` — ``"events"``, then what a team rule is limited to, if anything:
  ``"events hockey"``, ``"events hockey/NHL"`` (owner, 2026-12-31)

A limited rule leaves a game out only when it is KNOWN to be another sport's or league's:
many listings name the teams and nothing else. Matching reads stored games, and the events
no game was made of (``other_events.load_alert_events``).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Iterable, Mapping, Optional

from sqlalchemy import select

from streamselect.core import app_tuning, sports_catalog
from streamselect.core.database import AlertPatternDB
from streamselect.core.epg_utils import to_local
from streamselect.core.games.finder import SportSettings
from streamselect.data.event_placing import team_side
from streamselect.data.games_broadcasts import BroadcastDTO
from streamselect.data.games_read import OVER, GameDTO, game_key, game_state
from streamselect.core.playback_models import PlaybackEventDB
from streamselect.core.sports_catalog import team_name
from streamselect.core.watchlist_matching import ALL_WORDS, ANY_WORD, NOTIFY, RECORD

PATTERN_TYPE = "event"
SEP = " | "
#: The three kinds the bell offers (owner, SV-Q26), and a whole league (record rules).
THIS_EVENT, EITHER_SIDE, THESE_TWO, WHOLE_LEAGUE = "this_event", "either_side", "these_two", "league"
#: A rule's match mode for a whole league: ``sides`` is ``("hockey/NHL",)``.
LEAGUE = "league"
_APPLIES_TO = "events"


@dataclass(frozen=True)
class EventAlert:
    """One stored event-alert rule."""

    id: str
    sides: tuple[str, ...]
    mode: str                     # ALL_WORDS, ANY_WORD or LEAGUE
    event: str                    # a game_key for a one-event alert, else ""
    #: NOTIFY (an alert) or RECORD (record every match): two separate rules, two switches.
    action: str = NOTIFY
    #: What a team rule is limited to: "" (any sport), "hockey" or "hockey/NHL".
    scope: str = ""

    def like(self, other: EventAlert) -> bool:
        """The same rule, whatever each is limited to."""
        return (self.sides, self.mode, self.event) == (other.sides, other.mode, other.event)

    @property
    def label(self) -> str:
        if self.mode == LEAGUE:
            return sports_catalog.league_with_sport(*self.sides[0].split("/", 1))
        if self.mode == ANY_WORD and not self.event:
            return team_name(self.sides[0])
        return " vs ".join(map(team_name, self.sides))

    @property
    def detail(self) -> str:
        """The "Watching for" line's tail: what the rule covers."""
        if self.event:
            return "this event"
        return "every event" if self.mode in (ANY_WORD, LEAGUE) else "whenever they meet"

    def matches(self, game: GameDTO) -> bool:
        if self.event:
            return self.event == game_key(game) or self._is_that_event(game)
        if self.mode == LEAGUE:
            return game.league_key == self.sides[0]
        sport, _, league = self.scope.partition("/")
        if (sport and game.sport and game.sport != sport) or (league and game.league and game.league != league):
            return False
        named = [any(same_team(s, t) for t in (game.team_a, game.team_b)) for s in self.sides]
        return any(named) if self.mode == ANY_WORD else all(named)

    def _is_that_event(self, game: GameDTO) -> bool:
        """An alert set while its league was not known still holds once it is."""
        place, _, rest = self.event.partition("|")
        return (place.endswith("/") and rest.rsplit("|", 1)[-1] == game.start_utc.isoformat()
                and all(any(same_team(s, t) for t in (game.team_a, game.team_b)) for s in self.sides))


@lru_cache(maxsize=4096)
def _name_words(team: str):
    return team_side(team) or team


def same_team(a: str, b: str) -> bool:
    """Whether two names are one team's: "Bemidji St" and "Bemidji State"."""
    return a == b or _name_words(a) == _name_words(b)


def default_scope(sport: str, league: str) -> str:
    """What a team alert set on a game is limited to unless the user says otherwise: its
    sport, and for a school its league too, since its men's and women's teams share a name."""
    return f"{sport}/{league}" if sports_catalog.of_schools(sport, league) else sport


def scopes_for(sport: str, league: str) -> list[str]:
    """Every choice for a game's teams, the usual one first."""
    return list(dict.fromkeys([default_scope(sport, league), *([f"{sport}/{league}"] if sport and league else []), sport, ""]))


def scope_words(scope: str) -> str:
    """"hockey", "NHL", "NCAA (Women's) hockey"; "" for any sport."""
    sport, _, league = scope.partition("/")
    return sports_catalog.league_with_sport(sport, league) if league else sports_catalog.sport_label(sport).lower()


def rule_for(kind: str, game: GameDTO, side: str = "", scope: Optional[str] = None) -> EventAlert:
    """The rule a bell choice makes (id empty until stored); *scope* None is the usual one."""
    if scope is None:
        scope = default_scope(game.sport, game.league)
    if kind == THIS_EVENT:
        return EventAlert("", (game.team_a, game.team_b), ALL_WORDS, game_key(game))
    if kind == EITHER_SIDE:
        return EventAlert("", (side,), ANY_WORD, "", scope=scope)
    if kind == WHOLE_LEAGUE:
        return league_rule(game.league_key)
    return EventAlert("", (game.team_a, game.team_b), ALL_WORDS, "", scope=scope)


def league_rule(league_key: str) -> EventAlert:
    """Every game of one league ("hockey/NHL")."""
    return EventAlert("", (league_key,), LEAGUE, "")


def by_scope(alerts: Iterable[EventAlert]) -> tuple[list[EventAlert], set[str]]:
    """``(the rules on games and teams, the leagues with an alert)``. A league counts once
    and is told about once per start time, so its rule never marks a single game."""
    alerts = list(alerts)
    return [a for a in alerts if a.mode != LEAGUE], {a.sides[0] for a in alerts if a.mode == LEAGUE}


def load_alerts(session, action: Optional[str] = NOTIFY) -> list[EventAlert]:
    """The event rules with *action* (alerts by default; RECORD for record rules; None: all)."""
    rows = session.execute(select(AlertPatternDB).where(AlertPatternDB.pattern_type == PATTERN_TYPE)
                           .order_by(AlertPatternDB.created_at)).scalars()
    out = [EventAlert(r.id, tuple((r.pattern_value or "").split(SEP)), r.match_mode or ALL_WORDS,
                      r.description or "", RECORD if r.action == RECORD else NOTIFY,
                      (r.applies_to or "").partition(" ")[2]) for r in rows]
    return [a for a in out if action is None or a.action == action]


def add_alert(session, rule: EventAlert, action: str = NOTIFY) -> str:
    """Store *rule* (an alert, or with RECORD a record rule) unless an identical one exists."""
    value = SEP.join(rule.sides)
    for existing in load_alerts(session, action):
        if existing.like(rule) and existing.scope == rule.scope:
            return existing.id
    new_id = str(uuid.uuid4())
    session.add(AlertPatternDB(id=new_id, name=rule.label, pattern_type=PATTERN_TYPE,
                               pattern_value=value, match_mode=rule.mode, description=rule.event,
                               applies_to=f"{_APPLIES_TO} {rule.scope}".strip(), action=action, is_enabled=True))
    return new_id


def remove_alerts(session, ids: Iterable[str]) -> None:
    for row in session.execute(select(AlertPatternDB).where(AlertPatternDB.id.in_(list(ids)))).scalars():
        session.delete(row)


def alerts_for(game: GameDTO, alerts: Iterable[EventAlert]) -> list[EventAlert]:
    """The rules that cover *game* (one bell can be lit by several)."""
    return [a for a in alerts if a.matches(game)]


#: The bundled defaults, for a caller that passes no sport's settings.
_BASE = SportSettings("", "", ())


def due_notices(games: Iterable[GameDTO], alerts: list[EventAlert], now, lead_minutes: int,
                sent: set[str], settings: Optional[Mapping[str, SportSettings]] = None,
                ) -> list[tuple[str, GameDTO, str]]:
    """The notices to send now: ``(notice key, game, title)``, each once (SV-Q43).

    One ``lead_minutes`` before an alerted event starts ("Starting in 15 minutes"),
    then again at its start ("Starting now"). ``sent`` holds the keys already
    sent; a lead of 0 sends only the start notice. A league's games have their own
    notices (:func:`due_league_notices`).
    """
    out = []
    alerts, _leagues = by_scope(alerts)
    for g in games:
        if not alerts_for(g, alerts):
            continue
        key = game_key(g)
        since_start = (now - g.start_utc).total_seconds()
        # "Starting now" may still go out a little late (a poll can be): the sport's start_grace.
        grace = (settings or {}).get(g.sport, _BASE).start_grace.total_seconds()
        if 0 <= since_start <= grace and f"start|{key}" not in sent:
            out.append((f"start|{key}", g, "Starting now"))
        elif (lead_minutes > 0 and g.start_utc - timedelta(minutes=lead_minutes) <= now < g.start_utc
              and f"lead|{key}" not in sent):
            mins = max(1, round((g.start_utc - now).total_seconds() / 60))
            out.append((f"lead|{key}", g, f"Starting in {mins} minute{'' if mins == 1 else 's'}"))
    return out


def unnamed(games: Iterable[GameDTO], unlisted: Iterable[BroadcastDTO]) -> list[BroadcastDTO]:
    """The games nothing names (*unlisted*) at a time their league has no named game: with
    one, they are most likely that game. A tournament's listings often name no team at all."""
    near, named = app_tuning.span("events_same_start"), defaultdict(list)
    for g in games:
        if g.level == 1 and not g.replay:
            named[g.league_key].append(g.start_utc)
    return [b for b in unlisted if not any(abs(b.start_utc - at) <= near for at in named[b.league_key])]


@dataclass(frozen=True)
class LeagueNotice:
    """A league's games that start together; no *games* when no listing names the teams."""

    key: str
    league_key: str
    title: str                    # "Starting in 15 minutes" / "Starting now"
    start_utc: datetime
    games: tuple[GameDTO, ...]


def due_league_notices(games: Iterable[GameDTO], alerts: list[EventAlert], now: datetime, lead_minutes: int,
                       sent: set[str], settings: Optional[Mapping[str, SportSettings]] = None,
                       unlisted: Iterable[BroadcastDTO] = ()) -> list[LeagueNotice]:
    """The notices to send now for leagues with an alert: one per start time, not one per
    game (SX-Q5), at the lead time, or at the start when that was missed or is 0. Only
    games more than one collection lists; one with an alert of its own is left to that.
    *unlisted*: the games nothing names, told about too (:func:`unnamed`)."""
    games = list(games)
    own, leagues = by_scope(alerts)
    together: dict[tuple, list[GameDTO]] = defaultdict(list)
    for g in games:
        if g.league_key in leagues and g.level == 1 and not alerts_for(g, own):
            together[g.league_key, g.start_utc].append(g)
    for b in unnamed(games, unlisted):
        if b.league_key in leagues:
            together.setdefault((b.league_key, b.start_utc), [])
    out = []
    for (league, start), mine in sorted(together.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        key = f"league|{league}|{start.isoformat()}"
        since = now - start
        grace = (settings or {}).get(league.partition("/")[0], _BASE).start_grace
        if key in sent or since > grace or since < -timedelta(minutes=lead_minutes):
            continue
        mins = max(1, round(-since.total_seconds() / 60))
        title = "Starting now" if since >= timedelta(0) else f"Starting in {mins} minute{'' if mins == 1 else 's'}"
        out.append(LeagueNotice(key, league, title, start, tuple(sorted(mine, key=lambda g: g.title))))
    return out


@dataclass(frozen=True)
class LeagueWaiting:
    """A league with an alert, as Watch Alerts and the tray list it: one line, however many games."""

    league_key: str
    today: int                    # games on now or still to come today, local time
    on_now: int
    next_start: Optional[datetime]        # UTC; None when every one listed has started

    @property
    def text(self) -> str:
        name = sports_catalog.league_with_sport(*self.league_key.split("/", 1))
        if self.today and self.today == self.on_now:
            return f"{name} · {self.on_now} game{'' if self.on_now == 1 else 's'} on now"
        return f"{name} · {self.today} game{'' if self.today == 1 else 's'} today" if self.today else name


def waiting_leagues(games: Iterable[GameDTO], alerts: Iterable[EventAlert], now: datetime,
                    settings: Mapping[str, SportSettings], unlisted: Iterable[BroadcastDTO] = ()) -> list[LeagueWaiting]:
    """The leagues with an alert that have a game on now or to come, the soonest first;
    *unlisted* are the ones nothing names (:func:`unnamed`), on now or to come."""
    _own, leagues = by_scope(alerts)
    if not leagues:
        return []
    games = list(games)
    listed: dict[str, list] = defaultdict(list)
    for b in unnamed(games, unlisted):
        if b.league_key in leagues and b.sport in settings:
            listed[b.league_key].append(b)
    for g in games:
        if (g.league_key in leagues and g.level == 1 and g.sport in settings
                and game_state(g, now, settings[g.sport]) != OVER):
            listed[g.league_key].append(g)
    today = to_local(now).date()
    out = []
    for key, mine in listed.items():
        started = sum(g.start_utc <= now for g in mine)
        out.append(LeagueWaiting(key, sum(g.start_utc <= now or to_local(g.start_utc).date() == today for g in mine),
                                 started, min((g.start_utc for g in mine if g.start_utc > now), default=None)))
    return sorted(out, key=lambda w: (not w.on_now, w.next_start or now, w.league_key))


def watched_game_ids(session, games: list[GameDTO],
                     settings: Optional[Mapping[str, SportSettings]] = None) -> set[int]:
    """Games the user has started watching: a play of one of its channels from the
    sport's ``watch_early`` before its start onward (tuning in for the warm-up)."""
    def early(g: GameDTO) -> timedelta:
        return (settings or {}).get(g.sport, _BASE).watch_early

    by_channel: dict[str, list[GameDTO]] = {}
    for g in games:
        for f in g.playable:
            by_channel.setdefault(f.channel_id, []).append(g)
    if not by_channel:
        return set()
    since = min(g.start_utc - early(g) for g in games)
    rows = session.execute(
        select(PlaybackEventDB.channel_id, PlaybackEventDB.started_at)
        .where(PlaybackEventDB.channel_id.in_(list(by_channel)),
               PlaybackEventDB.started_at >= since,
               PlaybackEventDB.outcome.in_(("started", "dropped")))).all()
    return {g.id for cid, at in rows for g in by_channel[cid] if at >= g.start_utc - early(g)}


def waiting_events(games: Iterable[GameDTO], alerts: list[EventAlert], now: datetime,
                   settings: dict[str, SportSettings], watched: set[int]) -> list[GameDTO]:
    """The alerted events Watch Alerts lists: upcoming or live, not watched yet.

    Each event is its own item (two games between the same teams on back-to-back
    days are two items). One goes by itself when it is over, marked finished, or
    watched; the rule that matched it stays. A league with an alert is one line of its
    own (:func:`waiting_leagues`).
    """
    alerts, _leagues = by_scope(alerts)
    return [g for g in games
            if g.id not in watched and alerts_for(g, alerts)
            and game_state(g, now, settings.get(g.sport, _BASE)) != OVER]


def expired_event_rules(alerts: Iterable[EventAlert], now: datetime,
                        settings: Optional[Mapping[str, SportSettings]] = None) -> list[str]:
    """Ids of one-event rules whose event started more than its sport's ``alert_keep`` ago."""
    out = []
    for a in alerts:
        if not a.event:
            continue
        try:
            start = datetime.fromisoformat(a.event.rsplit("|", 1)[1])
        except (IndexError, ValueError):
            continue
        sport = a.event.split("/", 1)[0]          # the event key starts "sport/league|"
        if now - start > (settings or {}).get(sport, _BASE).alert_keep:
            out.append(a.id)
    return out
