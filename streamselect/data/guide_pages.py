"""The Guide view's reads: its Watchlist, On Now and Browse pages.

Moved out of the ``gui/epg_*`` mixins (the data-layer move, E5). Every guide
programme crosses as a plain row (``plain_row``: its columns, no session), and
the channels the rows name come back as one batched ``channel_fields`` map
instead of a query per programme. Channels on hidden sources are left out the
way each page always left them out (``get_hidden_provider_ids``, DR-0007).
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import func, select

from streamselect.core.database import ChannelDB, ContentTagDB, EpgProgramDB, TagDB
from streamselect.core.repositories import RepositoryFactory
from streamselect.core.repositories.stream_info import StreamInfoRepository
from streamselect.core.guide_hidden import GuideHidden
from streamselect.core.guide_shows import once
from streamselect.core.sql_batching import fetch_in_chunks
from streamselect.core.stream_info import measured_picture
from streamselect.data.conditions.user_state import favorite, most_played_first, not_hidden, played
from streamselect.data.plain import plain_row

#: Programmes read at once while paging past hidden ones.
_MOST_READ = 5_000


def channel_fields(session, channel_ids) -> dict:
    """``{channel_id: {name, provider_id, detected_quality/prefix/title/region/year,
    play_count, last_played, measured, height, frame_rate}}``: the stored fields the
    guide shows beside a programme, and what playing the channel measured."""
    ids = sorted({cid for cid in channel_ids if cid})
    rows = fetch_in_chunks(
        lambda chunk: session.query(ChannelDB).filter(ChannelDB.id.in_(chunk)).all(), ids)
    seen = StreamInfoRepository(session).get_many(ids)
    return {ch.id: {
        "name": ch.name, "provider_id": ch.provider_id,
        "detected_quality": ch.detected_quality, "detected_prefix": ch.detected_prefix,
        "detected_title": ch.detected_title, "detected_region": ch.detected_region,
        "detected_year": ch.detected_year,
        "play_count": ch.play_count, "last_played": ch.last_played,
        **measured_picture(seen.get(ch.id)),
    } for ch in rows}


def _plain_groups(by_key: dict) -> dict:
    return {k: [plain_row(p) for p in progs] for k, progs in by_key.items()}


def watchlist_page(session, rules, provider_ids) -> dict:
    """The Watchlist tab's shows: what each watch rule finds on now and in two days."""
    repos = RepositoryFactory(session)
    # One read of the guide for the lists and the rule-row counts together.
    upcoming, live, rule_counts = repos.epg.watchlist_snapshot(
        rules, upcoming_hours=48, count_hours=168, provider_ids=provider_ids,
        excluded_channel_provider_ids=set(repos.providers.get_hidden_provider_ids()))
    upcoming, live = _plain_groups(upcoming), _plain_groups(live)
    return {
        "watchlist_data": upcoming, "live_data": live, "rule_counts": rule_counts,
        "channel_fields": channel_fields(session, [p.channel_db_id for group in (upcoming, live)
                                                   for progs in group.values() for p in progs]),
    }


#: My Channels' groups, in the order they are listed.
PINNED, FAVOURITES, OFTEN, SUGGESTED = "pinned", "favourites", "often", "suggested"


def your_channels(session, provider_ids, *, pinned, removed, dismissed, terms, now: datetime,
                  back: timedelta, ahead: timedelta, most_played: int, suggestions: int,
                  within: timedelta) -> dict:
    """The My Channels tab's channels, each with its programmes from *back* before *now*
    to *ahead* after it.

    ``groups`` is ``[(group, [channel id])]``: the ones you pinned, your favourites, the
    *most_played* you play most, then up to *suggestions* that often show what you
    watch for. A channel is listed once, in the first group it belongs to; the last two
    groups also leave out another copy of a channel already listed. *removed* are the
    ones you took off the list. ``states`` says why a pinned channel has no guide:
    ``"source_off"``, ``"gone"`` or ``"ok"``. ``matches`` counts a suggestion's shows.
    """
    repos = RepositoryFactory(session)
    hidden = set(repos.providers.get_hidden_provider_ids())
    pinned, removed = list(pinned), set(removed)
    mine = [ChannelDB.id, ChannelDB.name, ChannelDB.detected_title, ChannelDB.detected_region]
    live = select(*mine).where(ChannelDB.media_type == "live", ChannelDB.provider_id.not_in(hidden),
                               not_hidden(ChannelDB))
    favourites = session.execute(live.where(favorite(ChannelDB))
                                 .order_by(most_played_first(ChannelDB), ChannelDB.name)).all()
    # Only channels with a guide: an event channel you played often is a different event
    # now, and has nothing to say here.
    listed_now = select(EpgProgramDB.id).where(
        EpgProgramDB.channel_db_id == ChannelDB.id, EpgProgramDB.stop_time > now,
        EpgProgramDB.start_time < now + ahead).exists()
    often = session.execute(live.where(played(ChannelDB), listed_now)
                            .order_by(most_played_first(ChannelDB), ChannelDB.name)
                            .limit(most_played * 4 + len(pinned) + len(favourites))).all()
    recs = repos.epg.get_recommendations(
        patterns=list(terms), dismissed_ids=set(dismissed) | removed | set(pinned), provider_ids=provider_ids,
        limit=suggestions * 4, excluded_channel_provider_ids=hidden) if terms and suggestions else []
    matches = {cid: n for cid, _name, n in recs}
    known = {r.id: r for r in session.execute(select(*mine).where(ChannelDB.id.in_([*pinned, *matches])))}

    taken: set[str] = set()
    names: set[tuple] = set()

    def copy_of(row) -> tuple:
        return (row.detected_title or row.name or "").casefold(), row.detected_region or ""

    def take(rows, limit=None, *, copies: bool) -> list[str]:
        out = []
        for row in rows:
            if limit is not None and len(out) >= limit:
                break
            if row.id in taken or row.id in removed:
                continue
            if not copies and copy_of(row) in names:
                continue
            taken.add(row.id)
            names.add(copy_of(row))
            out.append(row.id)
        return out

    taken |= set(pinned)
    names |= {copy_of(known[cid]) for cid in pinned if cid in known}
    groups = [(PINNED, pinned)]
    groups.append((FAVOURITES, take(favourites, copies=True)))
    groups.append((OFTEN, take(often, most_played, copies=False)))
    groups.append((SUGGESTED, take([known[c] for c in matches if c in known], suggestions, copies=False)))
    groups = [(name, ids) for name, ids in groups if ids]
    everyone = [cid for _name, ids in groups for cid in ids]
    fields = channel_fields(session, everyone)
    listed: dict[str, list] = {cid: [] for cid in everyone}
    for p in once([plain_row(p) for p in repos.epg.get_programmes_between(everyone, now - back, now + ahead)],
                  within):
        listed[p.channel_db_id].append(p)
    return {"groups": groups, "programmes": listed, "matches": matches, "channel_fields": fields,
            "states": {cid: ("gone" if cid not in fields else
                             "source_off" if fields[cid]["provider_id"] in hidden else "ok")
                       for cid in everyone}}


def channel_titles(session, channel_ids) -> dict:
    """``{channel id: its cleaned name}`` for a short list of channels."""
    return {cid: title or name for cid, title, name in session.execute(
        select(ChannelDB.id, ChannelDB.detected_title, ChannelDB.name).where(ChannelDB.id.in_(list(channel_ids))))}


def _plays_by_country(session) -> dict:
    """How often you have played each country's live channels, by stored region code."""
    plays: Counter = Counter()
    for region, prefix, n in session.execute(
            select(ChannelDB.detected_region, ChannelDB.detected_prefix, func.sum(ChannelDB.play_count))
            .where(ChannelDB.media_type == "live", played(ChannelDB))
            .group_by(ChannelDB.detected_region, ChannelDB.detected_prefix)):
        plays[region or prefix or ""] += n or 0
    return dict(plays)


def _languages(session, channel_ids) -> dict:
    """``{channel id: its languages}``, by its tags. A source states no language: it is
    read from the channel's name, or guessed from its region."""
    out: dict[str, set] = {}
    for cid, language in fetch_in_chunks(
            lambda chunk: session.query(ChannelDB.id, TagDB.value)
            .join(ContentTagDB, ContentTagDB.channel_key == ChannelDB.channel_key)
            .join(TagDB, TagDB.id == ContentTagDB.tag_id)
            .filter(TagDB.type == "language", ChannelDB.id.in_(chunk)).all(),
            sorted({cid for cid in channel_ids if cid})):
        out.setdefault(cid, set()).add(language)
    return out


def on_now_page(session, provider_ids, *, excluded_content_types, exclusion_set) -> dict:
    """On Now: everything airing now, what you hid included (``core/guide_hidden`` says
    which), and the two exclusion sets its render checks."""
    repos = RepositoryFactory(session)
    programs = [plain_row(p) for p in repos.epg.get_current_programs(
        provider_ids=provider_ids,
        excluded_channel_provider_ids=set(repos.providers.get_hidden_provider_ids()))]
    return {
        "programs": programs,
        # Content-provenance Global Exclusion (paused-aware): AI content leaves On
        # Now like the channel list.
        "excluded_ct_ids": (repos.tags.channel_ids_for_content_types(excluded_content_types)
                            if excluded_content_types else set()),
        # Measured audio contradicting an excluded prefix outranks it (D69), as
        # in the channel list.
        "exempt_ids": repos.stream_info.prefix_exempt_ids(exclusion_set),
        "channel_fields": channel_fields(session, [p.channel_db_id for p in programs]),
        "country_plays": _plays_by_country(session),
        "languages": _languages(session, [p.channel_db_id for p in programs]),
    }


def browse_page(session, provider_ids, *, anchor, search, hidden_by_you: GuideHidden,
                after, limit: int, max_age, first_page: bool) -> dict:
    """One Browse page, chronological and keyset-paged; the first page also gives
    the guide's honest coverage and the scrubber's bounds.

    *hidden_by_you* and the placeholders are left out, so one page can take several reads: it reads on, in
    growing steps, until it has a fair page or the guide ends. ``cursor`` is where the
    next page starts, ``exhausted`` whether there is none."""
    repos = RepositoryFactory(session)
    epg = repos.epg
    hidden = set(repos.providers.get_hidden_provider_ids())
    # stop_time > anchor, so the "now" anchor lists what is airing plus what is
    # next; with no "browse back" window a past anchor floors to now.
    programs: list = []
    fields: dict = {}
    cursor, size = after, limit
    while True:
        read = [plain_row(p) for p in epg.get_schedule_forward(
            provider_ids=provider_ids, anchor=anchor, search_query=search,
            excluded_channel_provider_ids=hidden, after=cursor,
            limit=size, max_age=max_age, floor_to_now=(max_age is None))]
        fields.update(channel_fields(session, {p.channel_db_id for p in read} - fields.keys()))
        programs += [p for p in read if not _left_out(hidden_by_you, p, fields)]
        exhausted = len(read) < size
        if read:
            cursor = (read[-1].start_time, read[-1].id)
        if exhausted or len(programs) >= limit // 2:
            break
        size = min(size * 2, _MOST_READ)
    page = {"programs": programs, "cursor": cursor, "exhausted": exhausted, "channel_fields": fields,
            "guide_end": None, "guide_bounds": None, "oldest_airing_start": None}
    if first_page:
        page["guide_end"] = epg.get_contiguous_guide_end(
            provider_ids, excluded_channel_provider_ids=hidden)
        page["guide_bounds"] = epg.get_guide_bounds(
            provider_ids, excluded_channel_provider_ids=hidden)
        page["oldest_airing_start"] = epg.get_oldest_airing_start(
            provider_ids, excluded_channel_provider_ids=hidden)
    everyone = repos.providers.get_all()
    page["enabled_source_count"] = len({p.id for p in everyone} - hidden)
    page["source_icons"] = {p.id: p.icon for p in everyone}
    return page


def _left_out(hidden: GuideHidden, programme, fields: dict) -> bool:
    channel = fields.get(programme.channel_db_id) or {}
    return hidden.placeholder(programme.title) or bool(hidden.why(
        programme.title, programme.channel_db_id, channel.get("detected_region") or "",
        channel.get("detected_prefix") or ""))
