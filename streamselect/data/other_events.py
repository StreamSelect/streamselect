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
from streamselect.data.event_answers import RECENT, SET, load_answers, near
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


#: How far a group's slot numbers can move a start (``_real_starts``).
SLOT_STEP = timedelta(minutes=5)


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


def event_rows(session, hidden_provider_ids: set[str], *where) -> list[Row]:
    """The event channels that meet *where*, by start: what each lists, and its start."""
    query = (select(ChannelDB.id, ChannelDB.provider_id, ChannelDB.name, ChannelDB.detected_title,
                    ChannelDB.detected_region, ChannelDB.detected_collection, ChannelDB.category,
                    ChannelDB.event_metadata, ChannelDB.event_start_time, ChannelDB.event_stop_time,
                    ChannelDB.sport_type, ChannelDB.league_name, ChannelDB.sport_from)
             .where(ChannelDB.special_view.in_(("live_event", "ppv")), not_hidden(ChannelDB), *where)
             .order_by(ChannelDB.event_start_time, ChannelDB.name))
    if hidden_provider_ids:
        query = query.where(ChannelDB.provider_id.not_in(hidden_provider_ids))
    rows = []
    for (cid, pid, name, detected, region, package, category, said, start, stop,
         sport, league, sport_from) in session.execute(query):
        name, category = name or "", category or ""
        station = GameFeedDTO(cid, name, category, False, channel_collection=category, region=region or "",
                              own_name=detected or "", package=package or "").title
        network = (said or {}).get("network") or station
        rows.append(Row(BroadcastChannel(cid, region or "", station or name, name, category, pid or ""),
                        _title(detected or name, network), network,
                        start, stop, sport or "", league or "", sport_from or ""))
    return _real_starts(rows)


def load_other_events(session, hidden_provider_ids: set[str], now: datetime, *, length: timedelta,
                      ahead: timedelta, same_start: timedelta) -> list[EventDTO]:
    """The events on at *now* (UTC-naive; each runs *length* unless its name says when it
    ends) or starting within *ahead*, earliest first. One listed on several channels,
    starting within *same_start* of each other, is one event. An event with no start time
    has nothing to be listed by and is left out."""
    taken = [select(t.channel_id).where(t.channel_id.is_not(None)) for t in (GameFeedDB, GameBroadcastDB)]
    time = ChannelDB.event_start_time
    listed = (time > now - length, time <= now + ahead)
    rows = event_rows(session, hidden_provider_ids, *listed, *(ChannelDB.id.not_in(ids) for ids in taken))
    answers = load_answers(session, limit=RECENT)
    told = [a for a in answers if a.kind == SET]
    if told:
        # A listing the finder made a game of is still the event the user answered: were
        # their league hidden, it would otherwise be nowhere.
        have = {r.channel.channel_id for r in rows}
        rows += [r for r in event_rows(session, hidden_provider_ids, *listed, near(time, told, same_start, SLOT_STEP))
                 if r.channel.channel_id not in have and any(a.fits(r.title, r.start, same_start) for a in told)]
        rows.sort(key=lambda r: r.start)
    rows = [r for r in rows if r.stop is None or r.stop > now]
    return place(rows, load_leagues(session), same_start, answers) if rows else []
