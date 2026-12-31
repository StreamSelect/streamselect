"""The game finder's reads and writes: listings, plays, memory, games, teams.

Moved from ``core/games/store.py`` (which keeps the run: the finder's logic
and the order of its phases) so only the data layer queries the library. Each
function takes an open session; the caller is ``data.games``.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import delete, or_, select

from streamselect.core.database import ChannelDB, EpgProgramDB
from streamselect.core.epg_utils import to_local
from streamselect.core.event_datetime import event_duration
from streamselect.core.guide_copies import sure
from streamselect.core.games.finder import GUIDE, ListingIn, PlayIn, SportSettings
from streamselect.core.games.described import unlisted_title
from streamselect.core.games.listing_text import (
    MATCHUP_LIKE_PATTERNS, NOT_PLAIN_GLOB, acronyms_of, broadcast_title, clean_side, league_matcher, norm, state_side,
)
from streamselect.core.games.memory_json import finder_key, memory_from_json
from streamselect.core.games.teams import team_display
from streamselect.core.games.models import GameBroadcastDB, GameFinderMemoryDB, SportTeamDB
from streamselect.core.playback_models import PlaybackEventDB
from streamselect.data.conditions.text import like_ci


def _recent_plays(session, now: datetime, days: int) -> list[PlayIn]:
    """Plays that showed a picture in the last *days*, each under the channel name
    it had then, on the viewer's local day."""
    since = now - timedelta(days=days)
    rows = session.execute(
        select(PlaybackEventDB.id, PlaybackEventDB.title, PlaybackEventDB.started_at,
               PlaybackEventDB.seconds_watched)
        .where(PlaybackEventDB.started_at >= since,
               PlaybackEventDB.outcome.in_(("started", "dropped")))).all()
    cap = int(event_duration().total_seconds())      # one play counts at most one event
    return [PlayIn(pid, title or "", to_local(at).date().isoformat(), min(int(secs or 0), cap))
            for pid, title, at, secs in rows]


def load_league_watch(session) -> dict[str, tuple[frozenset[str], int]]:
    """league key ("hockey/NHL") -> (the local days it was watched, seconds watched),
    from each league's stored memory: the "Most watched" order's input."""
    out = {}
    for row in session.query(GameFinderMemoryDB).all():
        watched = memory_from_json(row.memory).watched.values()
        out[row.finder] = (frozenset(day for day, _ in watched), sum(secs for _, secs in watched))
    return out


def _always_read():
    """SQL for the channels every league reads: a name that states a matchup, or one LIKE
    cannot judge (anything beyond printable ASCII)."""
    return or_(ChannelDB.name.op("GLOB")(NOT_PLAIN_GLOB), *(ChannelDB.name.like(p) for p in MATCHUP_LIKE_PATTERNS))


def _could_name_a_game(leagues, categories: dict[str, set[str]]):
    """SQL for the live channels the finder can use: one in a category naming one of
    *leagues*, or one whose name names a league or states a matchup. Every other
    channel is dropped by the finder unread, so leaving it in the database
    changes no game; it was 60% of 54,000 rows read and normalised on every run,
    under a UI thread building widgets (2026-11-17).

    *categories* (finder key -> the categories naming that league) went through the
    finder's own whole-word rule. For names this is only a necessary condition: LIKE is
    a substring test the finder narrows again. Returns None (read every live channel)
    when a league word is itself beyond plain ASCII.
    """
    words = sorted({w for settings in leagues for w in settings.words})
    if not all(w.isascii() and w.isprintable() for w in words):
        return None
    return or_(ChannelDB.category.in_(sorted(set().union(*categories.values()))), _always_read(),
               *(_name_like(w) for w in words))


def _name_like(word: str):
    """A channel name containing *word* (LIKE, so a substring the finder narrows again)."""
    escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return ChannelDB.name.like(f"%{escaped}%", escape="\\")


def _titled(words):
    """SQL for the guide programmes whose title contains one of *words*. The titles are
    searched in their own index first: testing each programme of the window read its whole
    row, 0.5 s against 0.02 s for the same rows (2026-12-27)."""
    return EpgProgramDB.id.in_(select(EpgProgramDB.id).where(
        or_(*(like_ci(EpgProgramDB.title, f"%{w}%", escaped=False) for w in words))))


def _leagues_named(session, leagues, now: datetime, plays) -> set[str]:
    """The leagues some listing, guide programme or recent play names.

    A game needs a listing that names its league (the finder's seed), so a league
    nobody names finds nothing, and its run (every matchup-shaped listing read and
    normalised, ~0.9 s on 20,000 listings) is skipped. Thirty-odd basketball
    leagues run each refresh; most name nothing most of the year (2026-11-23).
    One read for all leagues: the channels and guide titles holding any league's
    word, matched per league like the finder. Over-inclusive by design: hidden
    sources count, the widest window is used, and a name LIKE cannot judge
    (beyond plain ASCII) is read too.
    """
    if not leagues:
        return set()
    live = ChannelDB.media_type == "live"
    words = sorted({w for settings in leagues for w in settings.words})
    texts = [c for (c,) in session.execute(select(ChannelDB.category).where(live).distinct()) if c]
    texts += session.execute(select(ChannelDB.name).where(
        live, or_(ChannelDB.name.op("GLOB")(NOT_PLAIN_GLOB), *(_name_like(w) for w in words)))).scalars()
    back = max(max(st.window_back, st.replay_within) for st in leagues)
    ahead = max(st.window_ahead for st in leagues)
    texts += session.execute(select(EpgProgramDB.title).where(
        EpgProgramDB.start_time.between(now - back, now + ahead),
        _titled(words))).scalars()
    texts = [norm(t) for t in texts if t] + [norm(p.title) for p in plays]
    named = set()
    for st in leagues:
        league = league_matcher(st.words)
        if not all(w.isascii() and w.isprintable() for w in st.words) or any(map(league.search, texts)):
            named.add(finder_key(st))
    return named


class Listings:
    """What one finder run reads, once: the live channels of the visible sources that
    could name a game of any of *leagues*, and the guide programmes naming one. Each
    league then takes its own share (:meth:`of`) without asking the library again."""

    def __init__(self, session, leagues, now: datetime, hidden: set[str]):
        self._now = now
        categories = [(c, norm(c)) for (c,) in session.execute(
            select(ChannelDB.category).where(ChannelDB.media_type == "live").distinct()) if c]
        self._categories = {finder_key(s): {c for c, text in categories if league_matcher(s.words).search(text)}
                            for s in leagues}
        query = (select(ChannelDB.id, ChannelDB.provider_id, ChannelDB.category, ChannelDB.name, _always_read())
                 .where(ChannelDB.media_type == "live"))
        narrow = _could_name_a_game(leagues, self._categories)
        #: Read by every league, and the rest, which only the league they name reads.
        self._shared: list[ListingIn] = []
        self._others: list[ListingIn] = []
        for cid, pid, cat, name, shared in session.execute(query if narrow is None else query.where(narrow)):
            if pid not in hidden:
                (self._shared if shared or narrow is None else self._others).append(
                    ListingIn(pid, cat or "", name or "", cid))
        # SQL narrows by substring; the finder applies the whole-word rule itself.
        # Back as far as the replay rule looks (as much as the guide keeps): the
        # original of a rerun is then found even on a league's first run (finder).
        words = sorted({w for s in leagues for w in s.words})
        self._guide = [
            (title.casefold(), ListingIn(GUIDE, cname or epg_id or "", title, cdb, start, guide_stop_utc=stop,
                                         about=about or ""))
            for pid, cdb, epg_id, cname, title, start, stop, about in session.execute(
                select(EpgProgramDB.provider_id, EpgProgramDB.channel_db_id, EpgProgramDB.channel_epg_id,
                       EpgProgramDB.channel_name, EpgProgramDB.title, EpgProgramDB.start_time,
                       EpgProgramDB.stop_time, EpgProgramDB.description)
                .where(EpgProgramDB.start_time.between(now - max(map(_back, leagues)),
                                                       now + max(s.window_ahead for s in leagues)),
                       _titled(words), sure(EpgProgramDB.channel_db_id)))
            if pid not in hidden]

    def of(self, settings: SportSettings) -> list[ListingIn]:
        """The listings *settings*' league reads."""
        league, mine = league_matcher(settings.words), self._categories[finder_key(settings)]
        words = [w.casefold() for w in settings.words]
        first, last = self._now - _back(settings), self._now + settings.window_ahead
        return (self._shared
                + [li for li in self._others if li.collection in mine or league.search(norm(li.name))]
                + [li for title, li in self._guide
                   if first <= li.guide_utc <= last and any(w in title for w in words)])


def _back(settings: SportSettings) -> timedelta:
    return max(settings.window_back, settings.replay_within)


def _keep_broadcasts(session, settings: SportSettings, broadcasts: list, now: datetime) -> None:
    """Replace the league's stored broadcasts with this run's (design "Other
    Broadcasts On Now"): a guide programme keeps its own title, a channel name its
    league part (``listing_text.broadcast_title``), and a game nobody names is the
    league's "game not listed" (``described.unlisted_title``)."""
    session.execute(delete(GameBroadcastDB).where(GameBroadcastDB.sport == settings.sport,
                                                 GameBroadcastDB.league == settings.league))
    league = league_matcher(settings.words)
    caps = acronyms_of(settings.words) if settings.capitals else frozenset()
    for b in broadcasts:
        title = unlisted_title(settings.sport, settings.league) if b.unlisted else (
            b.name.strip()) if b.from_guide else broadcast_title(b.name, league, caps)
        session.add(GameBroadcastDB(sport=settings.sport, league=settings.league, channel_id=b.channel_id,
                                    title=title or b.name, start_utc=b.start_utc, stop_utc=b.stop_utc,
                                    from_guide=b.from_guide, word_len=b.word_len, found_at=now))


def _keep_teams(session, key: str, names: list[str], games, now: datetime,
                former: frozenset[str] = frozenset(), league: Optional[re.Pattern[str]] = None) -> None:
    """Add this run's team book to ``sport_teams``; a team the run did not see is
    kept with its last-seen time (owner, 2026-11-27). A game's two sides are in
    the book by construction; they are added anyway, so a confirmed team is
    never missing from the table. A *former* name (the list's ``renamed:``) is
    removed: it is the current team now, not a team of its own."""
    in_game = {t for g in games if g.level <= 2 for t in (g.team_a, g.team_b)}
    stored = {r.name: r for r in session.execute(
        select(SportTeamDB).where(SportTeamDB.league_key == key)).scalars()}
    # "Cleveland St" is the State team: its row becomes, or adds its dates to, that one.
    for name in [n for n in stored if n.endswith(" St")]:
        row, full = stored.pop(name), team_display(state_side(tuple(norm(name).split())))
        kept = stored.get(full)
        if kept is None:
            row.name = full
            stored[full] = row
            continue
        kept.first_seen = min(kept.first_seen, row.first_seen)
        kept.last_in_game = max(filter(None, (kept.last_in_game, row.last_in_game)), default=None)
        session.delete(row)
    # A former name is not a team of its own, and neither is a stored name the
    # side reader no longer reads as itself: a misreading kept before the reader
    # learned better ("Herrar New York Knicks", "Mit Sky Sport", "Ta M").
    def misread(name: str) -> bool:
        return league is not None and clean_side(norm(name), league) != tuple(norm(name).split())
    for name in [n for n in stored if n in former or misread(n)]:
        session.delete(stored.pop(name))
    for name in sorted(set(names) | in_game):
        row = stored.get(name)
        if row is None:
            row = SportTeamDB(league_key=key, name=name, first_seen=now, last_seen=now, runs_seen=0)
            session.add(row)
        row.last_seen = now
        row.runs_seen = (row.runs_seen or 0) + 1
        if name in in_game:
            row.last_in_game = now


