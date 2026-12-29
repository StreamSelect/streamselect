"""The details pane's "Other Versions" and "Similar Titles" reads.

Moved out of ``gui/main_window_metadata.py`` (the data-layer move, E5). Each
returns plain rows: dicts keyed by ``gui.details_versions.ChannelVersion``'s field
names, so the window builds its dataclass from them and the layer imports no GUI.
*config* is read, never written (the exclusion settings and version preferences).
"""

from __future__ import annotations

import asyncio
import re

from streamselect.core.database import ChannelDB
from streamselect.data.conditions.user_state import ratings_map
from streamselect.core.repositories import RepositoryFactory
from streamselect.data.conditions.text import like_ci

_YEAR_IN_NAME = re.compile(r'\b(19[5-9]\d|20[0-2]\d)\b')

#: The most rows "Other Versions" shows.
VERSIONS_SHOWN = 20


def _name_year(name: str) -> int | None:
    """Year explicitly in the channel name (not from metadata)."""
    m = _YEAR_IN_NAME.search(name)
    return int(m.group(1)) if m else None


def version_years_compatible(name_a: str, name_b: str) -> bool:
    """Return False only when BOTH names carry explicit, differing years.

    If either name lacks a year the match is accepted — a no-year channel is
    assumed to be the same production. Only when both names have distinct years
    (e.g. (1979) vs (1985)) are they treated as different productions.
    """
    yr_a = _name_year(name_a)
    yr_b = _name_year(name_b)
    return yr_a is None or yr_b is None or yr_a == yr_b


def _first_significant_word(text: str) -> str:
    for w in text.split():
        if len(w) >= 3:
            return w
    return text.split()[0] if text.split() else ""


def _candidates(session, channel) -> list:
    """Every other copy of *channel*, from any source (the caller gates them)."""
    from streamselect.core.content_dedup import normalize_title

    channel_id = channel.id
    if channel.media_type == "live":
        # Live channels: always normalize_title matching (no content_key path).
        norm = normalize_title(channel.name, channel.detected_prefix)
        if not norm:
            return []
        first_word = _first_significant_word(norm)
        rows = (session.query(ChannelDB)
                .filter(ChannelDB.media_type == "live", ChannelDB.id != channel_id,
                        like_ci(ChannelDB.name, f"%{first_word}%", escaped=False))
                .all())
        return [ch for ch in rows if normalize_title(ch.name, ch.detected_prefix) == norm]
    if channel.content_key:
        # VOD/series — primary path: group by stored content_key (indexed).
        return (session.query(ChannelDB)
                .filter(ChannelDB.content_key == channel.content_key, ChannelDB.id != channel_id)
                .all())
    # VOD/series fallback: content_key not yet populated (pre-backfill row);
    # normalize_title matching with the explicit-year guard.
    current_norm = normalize_title(channel.name, channel.detected_prefix)
    if not current_norm:
        return []
    first_word = _first_significant_word(current_norm)
    if not first_word:
        return []
    rows = (session.query(ChannelDB)
            .filter(ChannelDB.media_type == channel.media_type, ChannelDB.id != channel_id,
                    like_ci(ChannelDB.name, f"%{first_word}%", escaped=False))
            .all())
    return [ch for ch in rows
            if normalize_title(ch.name, ch.detected_prefix) == current_norm
            and version_years_compatible(ch.name, channel.name)]


def version_rows(session, channel_id: str, config) -> "list[dict] | None":
    """"Other Versions" of *channel_id*, best first, at most ``VERSIONS_SHOWN``.

    None when the channel is gone. Every source's copy is included except a
    disabled one's (DETAILS-3c: the user's own toggle, or a deleted source's
    leftovers, never reachable); an expired source's copy stays, marked
    ``is_inactive`` so the chip renders it dimmed.
    """
    from streamselect.core.filter_utils import global_exclusion_set, is_channel_excluded
    from streamselect.core.preference_engine import version_score
    from streamselect.core.stream_info import summarize
    from streamselect.data.tag_exclusions import excluded_tags

    channel = session.get(ChannelDB, channel_id)
    if channel is None:
        return None
    repos = RepositoryFactory(session)
    queue_ids = repos.queue.get_queued_ids()
    ratings = ratings_map(session)
    provider_names = {p.id: p.name for p in repos.providers.get_all()}
    hidden_provider_ids = set(repos.providers.get_hidden_provider_ids())
    # "Offline" (is_inactive) means an ENABLED source whose account has merely
    # expired. inactive_provider_ids is the user's own toggle; the orphaned
    # remainder (a deleted source's leftover channels) can never be reactivated
    # either, so it is disabled too rather than shown as a false "offline".
    inactive_provider_ids = set(repos.providers.get_inactive_provider_ids())
    expired_provider_ids = set(repos.providers.get_expired_provider_ids())
    orphaned_provider_ids = hidden_provider_ids - inactive_provider_ids - expired_provider_ids
    disabled_provider_ids = inactive_provider_ids | orphaned_provider_ids
    # Canonical Global-Exclusion set (paused-aware, group→leaf-expanded).
    all_excluded = global_exclusion_set(config)
    blocked_prefixes = set() if config.global_filter_paused else set(
        config.global_filter_excluded_prefixes)
    # Content-provenance layer (paused-aware): a variant carrying a globally
    # excluded content_type tag (AI Generated / AI Voiceover) is greyed out too,
    # matching the channel list.
    ct_slugs = excluded_tags(config)
    excluded_ct_ids = repos.tags.channel_ids_for_content_types(ct_slugs) if ct_slugs else set()
    # Measured audio contradicting an excluded prefix outranks it.
    heard_keep = repos.stream_info.prefix_exempt_ids(all_excluded)

    def is_filtered(ch) -> bool:
        # Prefix wins, region is the no-prefix fallback — the channel list's own
        # predicate (P1-6) — plus the content_type id-set.
        if ch.id not in heard_keep and is_channel_excluded(
                ch.detected_prefix, ch.detected_region, all_excluded):
            return True
        return ch.id in excluded_ct_ids

    rows = [ch for ch in _candidates(session, channel)
            if ch.provider_id not in disabled_provider_ids]
    # How each source files its copy (stored collection tag, never re-decomposed),
    # and what each copy's stream really is where it was measured (PLAYED-3).
    collections = repos.tags.collections_for([ch.id for ch in rows])
    measured = {cid: summarize(rec) for cid, rec in
                repos.stream_info.get_many([ch.id for ch in rows]).items()}

    # Only an active source's copy can be "preferred".
    scores = {ch.id: version_score(ch, config) for ch in rows}
    best_score, best_id = version_score(channel, config), None
    for ch in rows:
        if ch.provider_id not in hidden_provider_ids and scores[ch.id] > best_score:
            best_score, best_id = scores[ch.id], ch.id

    out = [{
        "channel_id": ch.id,
        "name": ch.name,
        "in_queue": ch.id in queue_ids,
        "detected_prefix": ch.detected_prefix,
        "detected_title": ch.detected_title,
        "detected_year": ch.detected_year,
        "detected_quality": ch.detected_quality,
        "detected_region": ch.detected_region,
        "is_preferred": ch.id == best_id,
        "is_filtered": is_filtered(ch) if not ch.is_hidden else False,
        "is_hidden": bool(ch.is_hidden),
        "is_hidden_category": bool(ch.detected_prefix and ch.detected_prefix in blocked_prefixes),
        "is_favorite": bool(ch.is_favorite),
        "in_history": bool(ch.play_count),
        "media_type": ch.media_type or "",
        "user_rating": ratings.get(ch.id, 0),
        "is_rec_suppressed": bool(ch.is_rec_suppressed),
        "watch_progress": int(ch.watch_progress or 0),
        "watch_percent": int(ch.watch_percent or 0),
        "watch_completed": bool(ch.watch_completed),
        "provider_name": provider_names.get(ch.provider_id),
        "provider_id": ch.provider_id,
        "is_inactive": ch.provider_id in hidden_provider_ids,
        "collection": collections.get(ch.id),
        "measured": measured.get(ch.id),
    } for ch in rows]
    out.sort(key=lambda v: (v["is_inactive"],          # active providers first
                            v["is_hidden"], v["is_filtered"],
                            -scores[v["channel_id"]], v["name"]))
    return out[:VERSIONS_SHOWN]


def _tmdb_recommended_keys(session, channel_id: str, tmdb_settings) -> list[str]:
    """TMDb's recommendations for a channel, as content keys ("Similar Content").

    Only a tmdb-keyed channel (``content_key`` = ``tmdb:{id}|{kind}``) can be
    asked about; anything else, or no API key, yields an empty list.
    """
    from streamselect.metadata_providers.tmdb import TMDbProvider

    key = session.query(ChannelDB.content_key).filter(ChannelDB.id == channel_id).scalar() or ""
    if not key.startswith("tmdb:") or tmdb_settings is None:
        return []
    tmdb_id, _, kind = key[5:].partition("|")
    return asyncio.run(TMDbProvider(tmdb_settings).recommended_content_keys(tmdb_id, kind or "movie"))


def similar_content_keys(session, channel_id: str, tmdb_settings, config) -> list[str]:
    """"Similar Content": TMDb's recommendations when a TMDb key is set, else
    StreamSelect's own — the recommendation scorer (and its exclusion scope, via
    ``recommendation_scope``) seeded with THIS title's genres, director and
    cast instead of the user's taste. Returned as content keys, best first.
    """
    keys = _tmdb_recommended_keys(session, channel_id, tmdb_settings)
    if keys:
        return keys
    from streamselect.data.credits import credits_for
    from streamselect.data.genres import genres_of
    from streamselect.core.preference_engine import AttributeWeights
    from streamselect.data.preference_scoring import recommendation_scope, score_candidates
    if session.get(ChannelDB, channel_id) is None:
        return []
    people = credits_for(session, [channel_id]).get(channel_id)
    cast = people.cast_names()[:6] if people else []
    # Genres from the tags, the one home of genre. Reading only the metadata
    # list left this empty for nearly every title (tester feedback: "Similar
    # Content doesn't do anything").
    weights = AttributeWeights(
        genres=dict.fromkeys(genres_of(session, channel_id), 1.0),
        directors=dict.fromkeys(people.directors if people else [], 1.5),
        actors=dict.fromkeys(cast, 1.0),
        # This title stands in for a rating: score_candidates returns nothing
        # for weights built from no rated title (is_empty), so without it this
        # section was always empty unless TMDb answered.
        rated_count=1,
    )
    if not (weights.genres or weights.directors or weights.actors):
        return []
    scored = score_candidates(session, weights, limit=40, **recommendation_scope(session, config))
    ids = [sc.channel_id for sc in scored if sc.channel_id != channel_id]
    by_id = dict(session.query(ChannelDB.id, ChannelDB.content_key)
                 .filter(ChannelDB.id.in_(ids)).all())
    return list(dict.fromkeys(by_id[i] for i in ids if by_id.get(i)))


def similar_rows(session, channel_id: str, mode: str, tmdb_settings, config) -> list[dict]:
    """"Similar Titles" (``mode="titles"``) or "Similar Content" (``"content"``).

    The candidate choice, content_key dedup and visibility gate (hidden, and
    inactive/expired/orphaned sources) are ``get_similar_channels``'s; this adds
    each row's queue, rating, favourite and history state.
    """
    repos = RepositoryFactory(session)
    content_keys = (similar_content_keys(session, channel_id, tmdb_settings, config)
                    if mode == "content" else None)
    rows = repos.channels.get_similar_channels(
        channel_id, excluded_provider_ids=set(repos.providers.get_hidden_provider_ids()),
        limit=20, config=config, content_keys=content_keys)
    if not rows:
        return []
    queue_ids = repos.queue.get_queued_ids()
    ratings = ratings_map(session)
    return [{
        "channel_id": ch.id,
        "name": ch.name,
        "in_queue": ch.id in queue_ids,
        "detected_prefix": ch.detected_prefix,
        "detected_title": ch.detected_title,
        "detected_year": ch.detected_year,
        "is_favorite": bool(ch.is_favorite),
        "in_history": bool(ch.play_count),
        "media_type": ch.media_type or "",
        "user_rating": ratings.get(ch.id, 0),
        "is_rec_suppressed": bool(ch.is_rec_suppressed),
        "watch_completed": bool(ch.watch_completed),
    } for ch in rows]
