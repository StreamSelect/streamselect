"""What a group's own listings prove about its events: its clock, and what it calls football.

Ingestion reads one name at a time. Two things need the whole group:

- **Its clock.** "(2026-12-31 13:00:50)" states no zone and is stored as UTC. The game
  finder learns each group's clock by comparing its games with listings that do state
  one (``finder._learn_clocks``); here the learned clock corrects the stored start.
- **"Football:".** A group that labels soccer "Soccer:" means the American game by it.

Both are worked out from the name again each time, so running twice changes nothing.
They run after every ingestion and every finder run (``data.games.settle_events``).
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta

from loguru import logger
from sqlalchemy import select, update

from streamselect.core import sports_catalog
from streamselect.core.database import ChannelDB
from streamselect.core.event_datetime import parse_event_window, states_no_zone
from streamselect.core.games.finder import _learn_clocks
from streamselect.core.games.memory_json import memory_from_json
from streamselect.core.games.models import GameFinderMemoryDB

_SOCCER_LABEL = re.compile(r"(?:^|\|)\s*soccer\s*:", re.IGNORECASE)
_FOOTBALL_LABEL = re.compile(r"(?:^|\|)\s*football\s*:", re.IGNORECASE)


def group_clocks(session) -> dict[tuple[str, str], timedelta]:
    """(source, group) -> how far its clock is from UTC, from every league's samples
    together. Only a whole hour: the half hours learned are guides that start a
    programme before the game, not a zone."""
    samples: dict[tuple[str, str], dict] = defaultdict(dict)
    for finder, memory in session.execute(select(GameFinderMemoryDB.finder, GameFinderMemoryDB.memory)):
        for group, games in memory_from_json(memory).clock_samples.items():
            samples[group].update({f"{finder}:{game}": sample for game, sample in games.items()})
    return {group: timedelta(minutes=c.offset_min) for group, c in _learn_clocks(samples).items()
            if c.learned and c.offset_min % 60 == 0}


def apply_clocks(session) -> int:
    """Correct the stored start of each event whose name states no zone and whose
    group's clock is known. Returns how many changed."""
    clocks = group_clocks(session)
    if not clocks:
        return 0
    rows = session.execute(
        select(ChannelDB.id, ChannelDB.name, ChannelDB.provider_id, ChannelDB.category, ChannelDB.event_start_time)
        .where(ChannelDB.media_type == "live", ChannelDB.event_start_time.is_not(None),
               ChannelDB.category.in_({group for _, group in clocks}))).all()
    changes = []
    for cid, name, source, group, stored in rows:
        clock = clocks.get((source, group))
        if clock is None or not states_no_zone(name or ""):
            continue
        # A name without a year is read near the start already stored, not near today.
        said: datetime | None = parse_event_window(name, reference=stored.date()).start
        if said is not None and said - clock != stored:
            changes.append({"id": cid, "event_start_time": said - clock})
    if changes:
        session.execute(update(ChannelDB), changes)
        logger.info("Events: {} start times corrected by their group's learned clock", len(changes))
    return len(changes)


def read_football_labels(session) -> int:
    """"Football:" is American football in a group that labels soccer "Soccer:".
    Returns how many changed."""
    rows = session.execute(
        select(ChannelDB.id, ChannelDB.name, ChannelDB.provider_id, ChannelDB.category, ChannelDB.sport_type,
               ChannelDB.sport_from, ChannelDB.league_name)
        .where(ChannelDB.special_view.in_(("sports", "ppv", "live_event")), ChannelDB.sport_type == "soccer")).all()
    says_soccer = {(source, group) for _, name, source, group, *_ in rows if _SOCCER_LABEL.search(name or "")}
    changes = [{"id": cid, "sport_type": "american_football"} for cid, name, source, group, _, by, league in rows
               if (source, group) in says_soccer and by == sports_catalog.FROM_WORD and not league
               and _FOOTBALL_LABEL.search(name or "")]
    if changes:
        session.execute(update(ChannelDB), changes)
        logger.info("Events: {} titles labelled Football are American football", len(changes))
    return len(changes)
