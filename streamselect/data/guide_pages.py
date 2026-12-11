"""The Guide view's reads: its Watchlist, On Now and Browse pages.

Moved out of the ``gui/epg_*`` mixins (the data-layer move, E5). Every guide
programme crosses as a plain row (``plain_row``: its columns, no session), and
the channels the rows name come back as one batched ``channel_fields`` map
instead of a query per programme. Channels on hidden sources are left out the
way each page always left them out (``get_hidden_provider_ids``, DR-0007).
"""

from __future__ import annotations

from loguru import logger

from streamselect.core.database import ChannelDB
from streamselect.core.repositories import RepositoryFactory
from streamselect.core.sql_batching import fetch_in_chunks
from streamselect.data.plain import plain_row


def channel_fields(session, channel_ids) -> dict:
    """``{channel_id: {name, provider_id, detected_quality/prefix/title/region/year,
    detected_audio, play_count, last_played}}``: the stored fields the guide shows
    beside a programme, in one chunked read."""
    ids = sorted({cid for cid in channel_ids if cid})
    rows = fetch_in_chunks(
        lambda chunk: session.query(ChannelDB).filter(ChannelDB.id.in_(chunk)).all(), ids)
    return {ch.id: {
        "name": ch.name, "provider_id": ch.provider_id,
        "detected_quality": ch.detected_quality, "detected_prefix": ch.detected_prefix,
        "detected_title": ch.detected_title, "detected_region": ch.detected_region,
        "detected_year": ch.detected_year, "detected_audio": ch.detected_audio,
        "play_count": ch.play_count, "last_played": ch.last_played,
    } for ch in rows}


def _plain_groups(by_key: dict) -> dict:
    return {k: [plain_row(p) for p in progs] for k, progs in by_key.items()}


def watchlist_page(session, rules, provider_ids, pinned_ids, dismissed) -> dict:
    """The Watchlist, My Channels and Discover tabs' one fetch."""
    repos = RepositoryFactory(session)
    hidden = set(repos.providers.get_hidden_provider_ids())
    epg = repos.epg
    upcoming = _plain_groups(epg.get_upcoming_for_watchlist(
        rules, hours_ahead=48, provider_ids=provider_ids, excluded_channel_provider_ids=hidden))
    live = _plain_groups(epg.get_live_for_watchlist(
        rules, provider_ids=provider_ids, excluded_channel_provider_ids=hidden))
    # get_recommendations is still a plain ilike scan (F37): bare terms.
    recs = epg.get_recommendations(patterns=[r.key for r in rules], dismissed_ids=dismissed,
                                   provider_ids=provider_ids, limit=8,
                                   excluded_channel_provider_ids=hidden)
    pinned = list(pinned_ids)
    channel_now = {}
    for cid in pinned:
        now = epg.get_now_for_channel(cid)
        channel_now[cid] = plain_row(now) if now is not None else None
    fields = channel_fields(session, [p.channel_db_id for group in (upcoming, live)
                                      for progs in group.values() for p in progs] + pinned)
    # Why each pinned channel can or cannot produce an alert: a guide not
    # covering it now is transient; a source switched off or a channel gone
    # never fires. ``hidden`` is the canonical gate, read, never re-derived.
    channel_state = {}
    for cid in pinned:
        f = fields.get(cid)
        channel_state[cid] = ("gone" if f is None
                              else "source_off" if f["provider_id"] in hidden else "ok")
    # Rule-row counts degrade to none ("counting…"); they must never take the
    # watchlist down with them.
    try:
        rule_counts = epg.count_for_watchlist(rules, provider_ids=provider_ids,
                                              excluded_channel_provider_ids=hidden)
    except Exception:
        logger.exception("EpgView: watch-rule counts failed")
        rule_counts = {}
    return {
        "watchlist_data": upcoming, "live_data": live, "recommendations": recs,
        "channel_now": channel_now,
        "channel_names": {cid: (fields[cid]["name"] if cid in fields else cid) for cid in pinned},
        "channel_state": channel_state, "rule_counts": rule_counts, "channel_fields": fields,
    }


def on_now_page(session, provider_ids, *, hide_filler: bool, filler_patterns, dismissed,
                hidden_titles, hidden_channel_ids, excluded_content_types,
                exclusion_set) -> dict:
    """On Now: what airs now, and the two exclusion sets its render checks."""
    repos = RepositoryFactory(session)
    programs = repos.epg.get_current_programs(
        provider_ids=provider_ids, hide_filler=hide_filler, filler_patterns=filler_patterns,
        dismissed_channel_ids=dismissed, hidden_titles=hidden_titles,
        hidden_channel_ids=hidden_channel_ids,
        excluded_channel_provider_ids=set(repos.providers.get_hidden_provider_ids()))
    programs = [plain_row(p) for p in programs]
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
    }


def browse_page(session, provider_ids, *, anchor, search, hide_filler: bool, filler_patterns,
                after, limit: int, max_age, first_page: bool) -> dict:
    """One Browse page, chronological and keyset-paged; the first page also gives
    the guide's honest coverage and the scrubber's bounds."""
    repos = RepositoryFactory(session)
    epg = repos.epg
    hidden = set(repos.providers.get_hidden_provider_ids())
    # stop_time > anchor, so the "now" anchor lists what is airing plus what is
    # next; with no "browse back" window a past anchor floors to now.
    programs = [plain_row(p) for p in epg.get_schedule_forward(
        provider_ids=provider_ids, anchor=anchor, search_query=search, hide_filler=hide_filler,
        filler_patterns=filler_patterns, excluded_channel_provider_ids=hidden, after=after,
        limit=limit, max_age=max_age, floor_to_now=(max_age is None))]
    page = {"programs": programs, "guide_end": None, "guide_bounds": None,
            "oldest_airing_start": None}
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
    page["channel_fields"] = channel_fields(session, [p.channel_db_id for p in programs])
    return page
