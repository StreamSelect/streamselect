"""Run the game finder over the database and store what it finds.

The one entry point is :func:`refresh_games`: read the live channels of the
visible sources and the guide programmes in the window, find each enabled
league's games, and replace that league's stored games. The app runs it in a
process of its own (``games/worker.py``); the finder itself never touches the database,
and the reads and writes go through the data layer (``data.games``).
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Mapping, Optional

from loguru import logger

from streamselect.core import sports_catalog
from streamselect.core.epg_utils import now_utc
from streamselect.core.games import tuning
from streamselect.core.games.finder import SportSettings, _learn_clocks, find_games, learn_teams
from streamselect.core.games.listing_text import league_matcher, norm
from streamselect.core.games.memory_json import finder_key, memory_from_json, memory_to_json
from streamselect.core.games.teams import team_display
from streamselect.data.layer import Data

if TYPE_CHECKING:                                    # pragma: no cover
    from streamselect.core.database import Database


def _league_words() -> tuple[sports_catalog.League, ...]:
    """Every league the finder runs (the one sports list, ``finder: listed`` or
    ``trial``) that has words."""
    return tuple(lg for lg in sports_catalog.finder_leagues() if lg.words)


def enabled_leagues(overrides: Optional[Mapping] = None) -> tuple[SportSettings, ...]:
    """The leagues the finder runs for (``finder: listed | trial`` in the one
    sports list, core/sports_catalog.py), each with its sport's numbers: the sport's defaults, then the
    user's own choices (*overrides*, ``Config.sport_settings_overrides``; the core
    never reads Config itself)."""
    leagues = _league_words()
    per_sport = {sport: tuning.settings_kwargs(tuning.values(sport, overrides)) for sport in {lg.sport for lg in leagues}}
    return tuple(_settings(lg, per_sport[lg.sport]) for lg in leagues)


def _settings(lg: sports_catalog.League, numbers: dict) -> SportSettings:
    return SportSettings(lg.sport, lg.name, lg.words, **numbers, renamed=lg.renamed, capitals=lg.capitals,
                         rest=timedelta(days=lg.rest_days), not_words=lg.not_words, not_teams=lg.not_teams)


def league_settings(lg: sports_catalog.League, overrides: Optional[Mapping] = None) -> SportSettings:
    """One league with its sport's numbers, enabled or not."""
    return _settings(lg, tuning.settings_kwargs(tuning.values(lg.sport, overrides)))


def known_clocks(memories) -> tuple:
    """Every league's learned clocks, so a collection one league never learned can
    borrow what another's run did (finder._with_borrowed). Re-learned from the
    stored samples: a clock is a property of the collection, not the league."""
    return tuple(c for m in memories for c in _learn_clocks(memory_from_json(m).clock_samples).values())


def sport_settings(overrides: Optional[Mapping] = None) -> dict[str, SportSettings]:
    """sport -> its settings, in listed order.

    The one place a reader gets "the sports there are": the Sports view, the
    Watch Alerts Sports group and the event-alert notifier all loop over this.
    """
    out: dict[str, SportSettings] = {}
    for league in enabled_leagues(overrides):
        out.setdefault(league.sport, league)
    return out


def refresh_games(db: Database, now: datetime | None = None,
                  overrides: Optional[Mapping] = None) -> dict[str, int]:
    """Find every enabled league's games and replace them in the database.

    *overrides*: the user's Sports settings (``Config.sport_settings_overrides``).

    Returns:
        league key -> number of Level 1 games stored (for the log line).
    """
    games_data = Data(db).games
    now = now or now_utc()
    leagues = enabled_leagues(overrides)
    memories, plays, named, stored = games_data.start(
        leagues, now, max((s.most_watched_days for s in leagues), default=0))
    known = known_clocks(memories)
    # A league the user removed while a run was storing it.
    for key in stored - {finder_key(s) for s in leagues}:
        games_data.forget_league(key)
    # A league nothing names and nothing of which is stored has no change to make.
    counts = {finder_key(s): 0 for s in leagues}
    leagues = [s for s in leagues if finder_key(s) in named or finder_key(s) in stored]
    everything = games_data.listings(leagues, now) if leagues else None
    for settings in leagues:
        t0 = time.monotonic()
        key = finder_key(settings)
        listings = everything.of(settings)
        memory = memory_from_json(games_data.memory(key))
        book = learn_teams(listings, settings)
        broadcasts: list = []
        games, memory, clocks = find_games(listings, settings, now, memory, known, plays, book, broadcasts)
        games_data.replace_league(
            settings, key, games, broadcasts, memory_to_json(memory), now,
            [team_display(t) for t in book.teams],
            frozenset(team_display(tuple(norm(old).split()))
                      for old in [*(o for o, _ in settings.renamed), *settings.not_teams]),
            league_matcher(settings.words))
        counts[key] = sum(g.level == 1 for g in games)
        logger.info("Games {}: {} found ({} at level 1) from {:,} listings, {} clocks learned, {:.1f}s",
                    key, len(games), counts[key], len(listings),
                    sum(c.learned and not c.borrowed_from for c in clocks), time.monotonic() - t0)
        for c in clocks:
            if c.borrowed_from and any(g.feeds and any(f.collection == c.collection and f.time_from == "borrowed"
                                                          for f in g.feeds) for g in games):
                logger.info("Games {}: {} has no clock of its own; borrowed {:+d} min from {}",
                            key, c.collection, c.offset_min, c.borrowed_from)
    # The team book and the learned clocks just grew: games nothing identified may now
    # be named by their teams (Library Breakdown BV-Q10), and event times corrected.
    games_data.settle_events()
    return counts
