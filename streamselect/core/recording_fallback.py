"""Which channel a recording moves to when its channel sends nothing (owner, 2026-12-03).

"If the preferred channel fails like that, the app should make an intelligent
decision on the priority of other channels to try." A game's channel answered
every connection with nothing for a whole game; another channel carrying it
played fine.

The order is the one the app already uses to pick a channel, worked out when the
switch happens (so a report made during the game counts):

* a GAME (a recording whose channel and start match a stored game): the game's
  other feeds in the Sports card's order (``games.read.arrange_feeds``): the
  preferred collection, then what you watched, with channels you reported last;
* anything else: the same guide channel (``epg_channel_id``) on your other
  sources.

Only active sources are offered, and a channel already tried for this recording
is not offered again.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Iterable, Optional

from sqlalchemy import select

from streamselect.core.epg_utils import now_utc

if TYPE_CHECKING:                                    # pragma: no cover
    from sqlalchemy.orm import Session

    from streamselect.core.repositories.dtos import PlayableChannelDTO


def next_channel(session: "Session", config, channel_id: str, programme_start: datetime,
                 tried: Iterable[str]) -> "Optional[PlayableChannelDTO]":
    """The first backup for a recording on *channel_id* that is not in *tried* and can play."""
    from streamselect.core.repositories import RepositoryFactory

    repos = RepositoryFactory(session)
    skip = set(tried) | {channel_id}
    for cid in candidates(session, config, channel_id, programme_start):
        if cid in skip:
            continue
        dto = repos.channels.get_playable_dto(cid)
        if dto is not None and dto.stream_url:
            return dto
    return None


def candidates(session: "Session", config, channel_id: str, programme_start: datetime) -> list[str]:
    """Every channel that could stand in for *channel_id*, best first (see the module note)."""
    from streamselect.core.repositories.provider import ProviderRepository

    hidden = set(ProviderRepository(session).get_hidden_provider_ids())
    game = _game_of(session, config, channel_id, programme_start, hidden)
    if game is not None:
        return [f.channel_id for f in game.playable if f.channel_id]
    return _same_guide_channel(session, channel_id, hidden)


def _game_of(session, config, channel_id, programme_start, hidden):
    """The stored game this recording is of, its feeds ordered as its card orders them."""
    from streamselect.core.games.models import GameDB, GameFeedDB
    from streamselect.core.games.read import arrange_feeds, load_games, load_watch_history
    from streamselect.core.games.store import sport_settings

    row = session.execute(
        select(GameDB).join(GameFeedDB, GameFeedDB.game_id == GameDB.id)
        .where(GameFeedDB.channel_id == channel_id, GameDB.start_utc == programme_start)
    ).scalars().first()
    if row is None:
        return None
    game = next((g for g in load_games(session, row.sport, hidden, row.level, row.level)
                 if g.id == row.id), None)
    if game is None:
        return None
    settings = sport_settings(config.sport_settings_overrides)
    prefs = (config.game_channel_prefs or {}).get(game.league_key, {})
    return arrange_feeds(game, prefs, load_watch_history(session, settings), now_utc(),
                         settings.get(game.sport))


def _same_guide_channel(session, channel_id: str, hidden: set[str]) -> list[str]:
    """Live channels on active sources that carry the same guide channel."""
    from streamselect.core.database import ChannelDB

    epg_id = session.execute(select(ChannelDB.epg_channel_id)
                             .where(ChannelDB.id == channel_id)).scalar()
    if not epg_id:
        return []
    query = (select(ChannelDB.id).where(ChannelDB.epg_channel_id == epg_id,
                                        ChannelDB.media_type == "live", ChannelDB.id != channel_id)
             .order_by(ChannelDB.provider_id, ChannelDB.name))
    if hidden:
        query = query.where(ChannelDB.provider_id.notin_(hidden))
    return list(session.execute(query).scalars())
