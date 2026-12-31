"""Timed events no sport's games claimed: the Sports view's "Everything else".

An event channel's name says what is on and when ("Cyclocross World Cup, 23:30"). The
game finder takes the ones that are a game, and "Other broadcasts" the ones that name a
league; this reads what neither took. :mod:`~streamselect.data.event_placing` then puts the
listings of each event together and decides what is known of it.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import select

from streamselect.core.database import ChannelDB
from streamselect.core.games.models import GameBroadcastDB, GameFeedDB
from streamselect.data.conditions.user_state import not_hidden
from streamselect.data.event_placing import EventDTO, Row, place
from streamselect.data.games_broadcasts import BroadcastChannel
from streamselect.data.games_identify import load_leagues
from streamselect.data.games_read import GameFeedDTO


#: "… Dec 31 2:00PM ET" at the end of a title: its start again.
_WHEN = re.compile(r"\s+[A-Z][a-z]{2} \d{1,2} \d{1,2}:\d{2} ?[AP]M(?: [A-Z]{1,4})?$")


#: "(2026-12-31 13:01:20)": a stated start with seconds.
_SECONDS = re.compile(r"\d:\d{2}:(?!00)\d{2}\)")


def _title(text: str, network: str = "") -> str:
    """The event alone: "NFL Primetime (NFL Primetime)" says itself once, what follows a
    bar is its date, clock and channel again, and "ESPN+: " in front is its network."""
    text = _WHEN.sub("", " ".join(text.split()).partition(" | ")[0].strip(" •"))
    if network:
        text = text.removeprefix(f"{network}: ")
    head, _, tail = text.partition(" (")
    again = tail.rstrip(") ").strip()
    return head if again and again in head else text


def _real_starts(rows: list[Row]) -> list[Row]:
    """Some groups number their slots in the start time, five seconds each: "13:01:20" is
    1 PM, slot 16. Where a group's names state seconds, the start is the five minutes
    before; elsewhere it is taken as given."""
    numbered: dict[str, bool] = defaultdict(bool)
    for row in rows:
        numbered[row.channel.collection] |= _SECONDS.search(row.channel.name) is not None
    return sorted((row._replace(start=row.start.replace(
        minute=row.start.minute - (row.start.minute % 5 if numbered[row.channel.collection] else 0),
        second=0, microsecond=0)) for row in rows), key=lambda r: r.start)


def load_other_events(session, hidden_provider_ids: set[str], now: datetime, *, length: timedelta,
                      ahead: timedelta, same_start: timedelta) -> list[EventDTO]:
    """The events on at *now* (UTC-naive; each runs *length* unless its name says when it
    ends) or starting within *ahead*, earliest first. One listed on several channels,
    starting within *same_start* of each other, is one event. An event with no start time
    has nothing to be listed by and is left out."""
    taken = [select(t.channel_id).where(t.channel_id.is_not(None)) for t in (GameFeedDB, GameBroadcastDB)]
    query = (select(ChannelDB.id, ChannelDB.name, ChannelDB.detected_title, ChannelDB.detected_region,
                    ChannelDB.detected_collection, ChannelDB.category, ChannelDB.event_metadata,
                    ChannelDB.event_start_time, ChannelDB.event_stop_time, ChannelDB.sport_type,
                    ChannelDB.league_name, ChannelDB.sport_from)
             .where(ChannelDB.special_view.in_(("live_event", "ppv")), not_hidden(ChannelDB),
                    ChannelDB.event_start_time > now - length, ChannelDB.event_start_time <= now + ahead,
                    *(ChannelDB.id.not_in(ids) for ids in taken))
             .order_by(ChannelDB.event_start_time, ChannelDB.name))
    if hidden_provider_ids:
        query = query.where(ChannelDB.provider_id.not_in(hidden_provider_ids))
    rows = []
    for (cid, name, detected, region, package, category, said, start, stop,
         sport, league, sport_from) in session.execute(query):
        if stop is not None and stop <= now:
            continue
        name, category = name or "", category or ""
        station = GameFeedDTO(cid, name, category, False, channel_collection=category, region=region or "",
                              own_name=detected or "", package=package or "").title
        network = (said or {}).get("network") or station
        rows.append(Row(BroadcastChannel(cid, region or "", station or name, name, category),
                        _title(detected or name, network), network,
                        start, stop, sport or "", league or "", sport_from or ""))
    return place(_real_starts(rows), load_leagues(session), same_start) if rows else []
