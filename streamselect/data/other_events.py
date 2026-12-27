"""Timed events no sport's games claimed: the Sports view's "Everything else".

An event channel's name says what is on and when ("Cyclocross World Cup, 23:30"). The
game finder takes the ones that are a game, and "Other broadcasts" the ones that name a
league; this reads what neither took. Each is a :class:`BroadcastDTO` with no sport and
its network as the league, so it is drawn by the same card.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import select

from streamselect.core.database import ChannelDB
from streamselect.core.games.listing_text import norm
from streamselect.core.games.models import GameBroadcastDB, GameFeedDB
from streamselect.data.conditions.user_state import not_hidden
from streamselect.data.games_broadcasts import BroadcastChannel, BroadcastDTO
from streamselect.data.games_read import GameFeedDTO


def _title(text: str) -> str:
    """The event alone: "NFL Primetime (NFL Primetime)" says itself once, and what follows
    a bar is its date, clock and channel again."""
    text = " ".join(text.split()).partition(" | ")[0].strip(" •")
    head, _, tail = text.partition(" (")
    again = tail.rstrip(") ").strip()
    return head if again and again in head else text


def load_other_events(session, hidden_provider_ids: set[str], now: datetime, *, length: timedelta,
                      ahead: timedelta) -> list[BroadcastDTO]:
    """The events on at *now* (UTC-naive; each runs *length* unless its name says when it
    ends) or starting within *ahead*, earliest first. One listed on several channels is
    one event. An event with no start time has nothing to be listed by and is left out."""
    taken = [select(t.channel_id).where(t.channel_id.is_not(None)) for t in (GameFeedDB, GameBroadcastDB)]
    query = (select(ChannelDB.id, ChannelDB.name, ChannelDB.detected_title, ChannelDB.detected_region,
                    ChannelDB.detected_collection, ChannelDB.category, ChannelDB.event_metadata,
                    ChannelDB.event_start_time, ChannelDB.event_stop_time)
             .where(ChannelDB.special_view.in_(("live_event", "ppv")), not_hidden(ChannelDB),
                    ChannelDB.event_start_time > now - length, ChannelDB.event_start_time <= now + ahead,
                    *(ChannelDB.id.not_in(ids) for ids in taken))
             .order_by(ChannelDB.event_start_time, ChannelDB.name))
    if hidden_provider_ids:
        query = query.where(ChannelDB.provider_id.not_in(hidden_provider_ids))
    channels: dict[tuple, list] = defaultdict(list)
    first: dict[tuple, tuple] = {}
    for cid, name, detected, region, package, category, said, start, stop in session.execute(query):
        if stop is not None and stop <= now:
            continue
        start = start.replace(second=0, microsecond=0)      # some feeds number their slots in the seconds
        title = _title(detected or name or "")
        station = GameFeedDTO(cid, name or "", category or "", False, channel_collection=category or "",
                              region=region or "", own_name=detected or "", package=package or "").title
        key = (norm(title), start)
        first.setdefault(key, ((said or {}).get("network") or station, title, start, stop))
        channels[key].append(BroadcastChannel(cid, region or "", station or name or "", name or "", category or ""))
    return [BroadcastDTO("", network, title, start, stop, False, tuple(channels[key]))
            for key, (network, title, start, stop) in first.items()]
