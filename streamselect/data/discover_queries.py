"""The Discover shelf queries: what fills each shelf, and its counts.

Moved from ``core/discovery_engine.py`` (which keeps the card shapes) so only
the data layer queries the library. Each function takes an open session; the
caller is a data area (``data.discover``) or another data module
(``discover_shelves``). Every card shelf routes its scope through
``channel_visibility.apply`` and collapses on the stored ``content_key``.

Rating and added-date ordering read the indexed ``detected_rating`` /
``detected_added`` columns, computed once at ingestion, never raw_data.
"""

from __future__ import annotations

from collections import Counter, defaultdict

from loguru import logger
from sqlalchemy import func, literal_column, text

from streamselect.data.conditions import channel_visibility
from streamselect.core.content_identity import title_key
from streamselect.core.discovery_engine import (
    MIN_COLLECTION_SHELF_MEMBERS,
    CollectionShelf,
    ContentCard,
    StatusSets,
    _dedup_cards,
    _to_card,
)
from streamselect.data.conditions.user_state import (
    favorite,
    finished,
    has_user_category,
    in_progress,
    in_user_category,
    not_hidden,
)


def _apply_prefix_filter(query, excluded_prefixes, include_uncategorized,
                         excluded_content_types=None, excluded_keywords=None,
                         excluded_categories=None):
    """Apply global category exclusion filter to a SQLAlchemy query on ChannelDB.

    Routes through the single visibility chokepoint,
    :func:`~streamselect.data.conditions.channel_visibility.apply` — the prefix axis is now the
    **canonical, region-aware** predicate (``filter_utils.channel_exclusion_
    criterion``, "language wins over region"), matching the channel list /
    tag-facet counts / EPG On-Now.  This is a deliberate behavior change from
    the pre-migration flat ``detected_prefix NOT IN (...)`` check: a channel
    with NO ``detected_prefix`` but a ``detected_region`` in *excluded_prefixes*
    is now ALSO excluded here (previously it was always shown — see PR
    description for the full rationale/impact).  Blacklist model: empty =
    hide nothing.  Untagged (no prefix, no region) channels are always shown
    unless *include_uncategorized* is False.

    Also applies the content-provenance layer (``excluded_content_types`` —
    ``content_type`` tag values to hide), the keyword layer
    (``excluded_keywords`` — user free-text terms matched against the title),
    and the user-category layer (``excluded_categories`` — ``user_category``
    values the user has globally excluded, e.g. "Sports") in the SAME
    chokepoint call — ``channel_visibility.apply()``'s axes are
    order-independent, so combining them here produces the identical result
    set as applying each separately — so every shelf that scopes prefixes
    also drops globally-excluded AI content / keyword matches / user
    categories in one call.  All axes are paused-aware at the control layer
    (the caller passes empty sets/lists when Global Exclusions are paused).

    Every card-returning/counting shelf function in this module threads its
    own ``excluded_categories`` parameter through to here (What's New an earlier change) —
    before that, a channel in an excluded user category was hidden from the
    categories index (``get_all_user_categories``) but still surfaced on
    Recently Added / Top Rated / genre / decade / actor / collection shelves,
    because this was the only place the axis was actually applied to a query
    and nothing upstream passed it in.
    """
    from streamselect.core.database import ChannelDB
    scope = channel_visibility.VisibilityScope(
        excluded_prefixes=set(excluded_prefixes or []),
        include_uncategorized=include_uncategorized,
        excluded_content_types=set(excluded_content_types or []),
        excluded_keywords=set(excluded_keywords or []),
        excluded_categories=set(excluded_categories or []),
        # The base query already applies its own is_hidden gate directly
        # (every shelf query filters not_hidden(ChannelDB)) — this
        # helper only owns the prefix/content-type/keyword/category axes, so
        # it must not re-derive (or accidentally narrow) the hidden gate itself.
        include_hidden=True,
    )
    return channel_visibility.apply(query, scope, channel_cls=ChannelDB)


def _apply_provider_exclusion(query, excluded_provider_ids: list[str] | None,
                              dead_signal_streak_floor: int | None = None):
    """Exclude expired/excluded providers and (VE-1) dead-signal channels."""
    from streamselect.core.database import ChannelDB
    scope = channel_visibility.VisibilityScope(
        excluded_provider_ids=list(excluded_provider_ids or []),
        dead_signal_streak_floor=dead_signal_streak_floor,
        include_hidden=True,  # owned by the base query, see _apply_prefix_filter
    )
    return channel_visibility.apply(query, scope, channel_cls=ChannelDB)


def _apply_adult_filter(query, adult_mode: str, force_adult_provider_ids: list[str] | None):
    """Apply adult content filter to a SQLAlchemy query on ChannelDB.

    A channel is restricted if ``detected_restricted`` (the one value: the
    provider's is_adult flag OR the XXX/ADULT/X-prefix naming detection, folded
    at ingestion) OR its provider is force_adult.
    """
    from streamselect.core.database import ChannelDB
    scope = channel_visibility.VisibilityScope(
        adult_mode=adult_mode,
        force_adult_provider_ids=list(force_adult_provider_ids or []),
        include_hidden=True,  # owned by the base query, see _apply_prefix_filter
    )
    return channel_visibility.apply(query, scope, channel_cls=ChannelDB)


def build_adult_filter(session, config) -> tuple[str, list[str]]:
    """Return (adult_mode, force_adult_provider_ids) from config + DB.

    Call once per worker run and pass results into all discovery functions.
    """
    from streamselect.core.database import ProviderDB
    adult_mode = getattr(config, "filter_adult_mode", "hide")
    force_ids = [p.id for p in session.query(ProviderDB).all() if getattr(p, "force_adult", False)]
    return adult_mode, force_ids


def build_status_sets(session) -> StatusSets:
    """Build per-user status sets in a single pass. Call once per worker run."""
    from streamselect.core.database import ChannelDB
    from streamselect.data.conditions.user_state import ratings_map
    from streamselect.core.repositories import RepositoryFactory
    repos = RepositoryFactory(session)
    # Column-only queries: only need ids, not full ORM objects (avoids loading raw_data JSON)
    fav_ids     = {cid for (cid,) in session.query(ChannelDB.id).filter(favorite(ChannelDB)).all()}
    queue_ids   = repos.queue.get_queued_ids()
    # watched_ids: channels that have been fully watched (watch_completed=True).
    # This is intentionally different from "ever played" (last_played) — the Discover
    # view shows a ✓ badge only on genuinely completed titles, not merely started ones.
    watched_ids = {
        cid for (cid,) in session.query(ChannelDB.id)
        .filter(finished(ChannelDB))
        .all()
    }
    # progress_map: partially-watched channels (watch_progress > 0, not completed).
    # Duration comes from MetadataDB.runtime (minutes→seconds) or raw_data["info"]["duration"].
    # Rows with watch_completed=True already have watch_progress cleared to 0, so they
    # never appear here.
    from streamselect.core.database import MetadataDB
    partial_rows = (
        session.query(ChannelDB.id, ChannelDB.watch_progress, ChannelDB.metadata_id)
        .filter(
            in_progress(ChannelDB),
            ChannelDB.media_type == "movie",
        )
        .all()
    )
    # Batch-fetch runtimes for partial channels that have metadata
    meta_ids = {mid for _, _, mid in partial_rows if mid}
    runtime_by_meta_id: dict[str, int] = {}
    if meta_ids:
        for row in session.query(MetadataDB.id, MetadataDB.runtime).filter(MetadataDB.id.in_(meta_ids)).all():
            if row.runtime:
                runtime_by_meta_id[row.id] = row.runtime * 60  # minutes → seconds
    progress_map: dict[str, float] = {}
    for cid, progress_s, meta_id in partial_rows:
        duration_s = runtime_by_meta_id.get(meta_id or "", 0)
        if duration_s > 0 and progress_s > 0:
            progress_map[cid] = min(1.0, progress_s / duration_s)
    liked_ids   = set(ratings_map(session, 1))
    return StatusSets(fav_ids, queue_ids, watched_ids, liked_ids, progress_map)


def get_recently_added(session, limit: int = 30, fav_ids=None, queue_ids=None,
                       watched_ids=None, liked_ids=None, progress_map=None,
                       excluded_prefixes=None, excluded_categories=None, include_uncategorized: bool = True,
                       excluded_content_types=None,
                       excluded_keywords=None,
                       adult_mode: str = "all", force_adult_provider_ids: list[str] | None = None,
                       excluded_provider_ids: list[str] | None = None, dead_signal_streak_floor: int | None = None,
                       ) -> list[ContentCard]:
    """Movies and series sorted by provider-added timestamp, newest first."""
    from streamselect.core.database import ChannelDB, MetadataDB
    q = (
        session.query(ChannelDB, MetadataDB)
        .outerjoin(MetadataDB, ChannelDB.metadata_id == MetadataDB.id)
        .filter(
            # The added-date index, newest first, stopping at the limit. A bare
            # media_type lets SQLite pick that index instead, and it then checks
            # every movie and series before sorting: 3.5 s against 0.08 s.
            ChannelDB.media_type.concat("").in_(["movie", "series"]),
            not_hidden(ChannelDB),
            ChannelDB.raw_data.isnot(None),
        )
    )
    q = _apply_prefix_filter(q, excluded_prefixes, include_uncategorized, excluded_content_types, excluded_keywords, excluded_categories)
    q = _apply_adult_filter(q, adult_mode, force_adult_provider_ids)
    q = _apply_provider_exclusion(q, excluded_provider_ids, dead_signal_streak_floor)
    rows = q.order_by(
        ChannelDB.detected_added.desc()
    ).limit(limit * 5).all()
    cards = [_to_card(ch, meta, fav_ids, queue_ids, watched_ids, liked_ids, progress_map)
             for ch, meta in rows]
    return _dedup_cards(cards)[:limit]


def get_top_rated(session, media_type: str = "movie", limit: int = 30,
                  min_rating: float = 5.0, fav_ids=None, queue_ids=None,
                  watched_ids=None, liked_ids=None, progress_map=None,
                  excluded_prefixes=None, excluded_categories=None, include_uncategorized: bool = True,
                       excluded_content_types=None,
                       excluded_keywords=None,
                  adult_mode: str = "all", force_adult_provider_ids: list[str] | None = None,
                  excluded_provider_ids: list[str] | None = None, dead_signal_streak_floor: int | None = None,
                  ) -> list[ContentCard]:
    """Top-rated content of the given media_type by provider rating."""
    from streamselect.core.database import ChannelDB, MetadataDB
    q = (
        session.query(ChannelDB, MetadataDB)
        .outerjoin(MetadataDB, ChannelDB.metadata_id == MetadataDB.id)
        .filter(
            ChannelDB.media_type == media_type,
            not_hidden(ChannelDB),
            ChannelDB.raw_data.isnot(None),
            ChannelDB.detected_rating >= min_rating,
            ChannelDB.detected_rating < 10,
        )
    )
    q = _apply_prefix_filter(q, excluded_prefixes, include_uncategorized, excluded_content_types, excluded_keywords, excluded_categories)
    q = _apply_adult_filter(q, adult_mode, force_adult_provider_ids)
    q = _apply_provider_exclusion(q, excluded_provider_ids, dead_signal_streak_floor)
    rows = q.order_by(
        ChannelDB.detected_rating.desc()
    ).limit(limit * 5).all()
    cards = [_to_card(ch, meta, fav_ids, queue_ids, watched_ids, liked_ids, progress_map)
             for ch, meta in rows]
    return _dedup_cards(cards)[:limit]


def get_by_genre(session, genre: str, limit: int = 30, fav_ids=None,
                 queue_ids=None, watched_ids=None, liked_ids=None, progress_map=None,
                 excluded_prefixes=None, excluded_categories=None, include_uncategorized: bool = True,
                       excluded_content_types=None,
                       excluded_keywords=None,
                 adult_mode: str = "all", force_adult_provider_ids: list[str] | None = None,
                 excluded_provider_ids: list[str] | None = None, dead_signal_streak_floor: int | None = None,
                 ) -> list[ContentCard]:
    """Content matching a genre, sorted by rating.

    *genre* is the **canonical** label (from ``get_all_genres``), matched on
    the genre tags (``core.genres``, the one home of genre): canonicalised at
    ingestion, so a "Drama" shelf still pulls in rows whose raw provider genre
    was "Drame" / "Dramma" / "دراما", and a multi-genre row appears on each of
    its genres' shelves. An indexed EXISTS, never a raw_data scan (#genre-perf:
    that took 15-20 s per shelf).
    """
    from streamselect.core.database import ChannelDB, MetadataDB
    from streamselect.data.genres import has_genre
    q = (
        session.query(ChannelDB, MetadataDB)
        .outerjoin(MetadataDB, ChannelDB.metadata_id == MetadataDB.id)
        .filter(
            ChannelDB.media_type.in_(["movie", "series"]),
            not_hidden(ChannelDB),
            has_genre(genre),
        )
    )
    q = _apply_prefix_filter(q, excluded_prefixes, include_uncategorized, excluded_content_types, excluded_keywords, excluded_categories)
    q = _apply_adult_filter(q, adult_mode, force_adult_provider_ids)
    q = _apply_provider_exclusion(q, excluded_provider_ids, dead_signal_streak_floor)
    rows = q.order_by(
        ChannelDB.detected_rating.desc()
    ).limit(limit * 5).all()
    cards = [_to_card(ch, meta, fav_ids, queue_ids, watched_ids, liked_ids, progress_map)
             for ch, meta in rows]
    return _dedup_cards(cards)[:limit]


def get_by_decade(session, decade: int, limit: int = 30, fav_ids=None, years: int = 10,
                  queue_ids=None, watched_ids=None, liked_ids=None, progress_map=None,
                  excluded_prefixes=None, excluded_categories=None, include_uncategorized: bool = True,
                       excluded_content_types=None,
                       excluded_keywords=None,
                  adult_mode: str = "all", force_adult_provider_ids: list[str] | None = None,
                  excluded_provider_ids: list[str] | None = None, dead_signal_streak_floor: int | None = None,
                  ) -> list[ContentCard]:
    """Movies and series from a decade (e.g. decade=1990 → 1990–1999); a year
    shelf passes ``years=1`` (``decade=2026`` → 2026 only). A title is on the shelf
    when any year of its stored span falls in the window (title_years.overlaps)."""
    from streamselect.core.database import ChannelDB, MetadataDB
    from streamselect.data.title_years import overlaps
    q = (
        session.query(ChannelDB, MetadataDB)
        .outerjoin(MetadataDB, ChannelDB.metadata_id == MetadataDB.id)
        .filter(
            ChannelDB.media_type.in_(["movie", "series"]),
            not_hidden(ChannelDB),
            overlaps(ChannelDB, decade, decade + years - 1),   # any year of its span
            ChannelDB.detected_rating >= 5,
            ChannelDB.detected_rating < 10,
        )
    )
    q = _apply_prefix_filter(q, excluded_prefixes, include_uncategorized, excluded_content_types, excluded_keywords, excluded_categories)
    q = _apply_adult_filter(q, adult_mode, force_adult_provider_ids)
    q = _apply_provider_exclusion(q, excluded_provider_ids, dead_signal_streak_floor)
    rows = q.order_by(ChannelDB.detected_rating.desc()).limit(limit * 5).all()
    cards = [_to_card(ch, meta, fav_ids, queue_ids, watched_ids, liked_ids, progress_map) for ch, meta in rows]
    return _dedup_cards(cards)[:limit]


def get_featured_actor(session, weights=None, fav_ids=None, queue_ids=None,
                       watched_ids=None, liked_ids=None, progress_map=None,
                       excluded_prefixes=None, excluded_categories=None, include_uncategorized: bool = True,
                       excluded_content_types=None,
                       excluded_keywords=None,
                       adult_mode: str = "all", force_adult_provider_ids: list[str] | None = None,
                       excluded_provider_ids: list[str] | None = None, dead_signal_streak_floor: int | None = None,
                       ) -> tuple[str, list[ContentCard]]:
    """Return (actor_name, cards) for a Featured Actor shelf."""
    from streamselect.core.database import ChannelDB

    actor: str | None = None

    if weights and weights.actors:
        positive = {k: v for k, v in weights.actors.items() if v > 0}
        if positive:
            actor = max(positive, key=lambda k: positive[k])

    if not actor:
        # Perf: select only the cast string via json_extract() in SQL so we
        # don't materialise full ORM objects with the entire raw_data blob.
        _cast_col = literal_column("json_extract(channels.raw_data, '$.cast')").label("cast")
        q = (
            session.query(_cast_col)
            .select_from(ChannelDB)
            .filter(
                ChannelDB.media_type == "series",
                not_hidden(ChannelDB),
                ChannelDB.raw_data.isnot(None),
                ChannelDB.detected_rating >= 7.5,
                text("json_extract(channels.raw_data, '$.cast') IS NOT NULL"),
                text("json_extract(channels.raw_data, '$.cast') != ''"),
            )
        )
        q = _apply_prefix_filter(q, excluded_prefixes, include_uncategorized, excluded_content_types, excluded_keywords, excluded_categories)
        q = _apply_adult_filter(q, adult_mode, force_adult_provider_ids)
        q = _apply_provider_exclusion(q, excluded_provider_ids, dead_signal_streak_floor)
        counter: Counter = Counter()
        for (cast_str,) in q.yield_per(5000):
            for name in [n.strip() for n in (cast_str or "").split(",") if n.strip()]:
                counter[name] += 1
        if counter:
            actor = counter.most_common(1)[0][0]

    if not actor:
        return ("", [])

    cards = get_by_actor(session, actor, limit=30,
                         fav_ids=fav_ids, queue_ids=queue_ids,
                         watched_ids=watched_ids, liked_ids=liked_ids,
                         progress_map=progress_map,
                         excluded_prefixes=excluded_prefixes,
                         excluded_categories=excluded_categories,
                         include_uncategorized=include_uncategorized,
                         excluded_content_types=excluded_content_types,
                         excluded_keywords=excluded_keywords,
                         adult_mode=adult_mode,
                         force_adult_provider_ids=force_adult_provider_ids,
                         excluded_provider_ids=excluded_provider_ids)
    logger.debug(f"Featured actor: {actor!r} ({len(cards)} cards)")
    return (actor, cards)


def get_by_actor(session, actor: str, limit: int = 30, fav_ids=None,
                 queue_ids=None, watched_ids=None, liked_ids=None, progress_map=None,
                 excluded_prefixes=None, excluded_categories=None, include_uncategorized: bool = True,
                       excluded_content_types=None,
                       excluded_keywords=None,
                 adult_mode: str = "all", force_adult_provider_ids: list[str] | None = None,
                 excluded_provider_ids: list[str] | None = None, dead_signal_streak_floor: int | None = None,
                 ) -> list[ContentCard]:
    """Films and series featuring *actor*, through the one person predicate.

    It searched series only, by the raw provider cast (which a film's payload
    doesn't carry), so a featured actor of films showed one title: Clint
    Eastwood 1 (Rawhide) where the library has 78 (owner report).
    """
    from streamselect.core.database import ChannelDB, MetadataDB
    from streamselect.core.repositories.channel_lens import person_predicate
    q = (
        session.query(ChannelDB, MetadataDB)
        .outerjoin(MetadataDB, ChannelDB.metadata_id == MetadataDB.id)
        .filter(
            ChannelDB.media_type.in_(["movie", "series"]),
            not_hidden(ChannelDB),
            person_predicate(actor),
        )
    )
    q = _apply_prefix_filter(q, excluded_prefixes, include_uncategorized, excluded_content_types, excluded_keywords, excluded_categories)
    q = _apply_adult_filter(q, adult_mode, force_adult_provider_ids)
    q = _apply_provider_exclusion(q, excluded_provider_ids, dead_signal_streak_floor)
    rows = q.order_by(
        ChannelDB.detected_rating.desc()
    ).limit(limit * 5).all()
    cards = [_to_card(ch, meta, fav_ids, queue_ids, watched_ids, liked_ids, progress_map)
             for ch, meta in rows]
    return _dedup_cards(cards)[:limit]


def get_all_genres(session, min_count: int = 10,
                   excluded_prefixes=None, excluded_categories=None, include_uncategorized: bool = True,
                       excluded_content_types=None,
                       excluded_keywords=None,
                   adult_mode: str = "all", force_adult_provider_ids: list[str] | None = None,
                   excluded_provider_ids: list[str] | None = None, dead_signal_streak_floor: int | None = None,
                   ) -> list[str]:
    """Return individual genre names that have ≥ min_count entries.

    Counts the genre tags (``core.genres``, the one home of genre) of the
    movies and series that pass the caller's filters, in one grouped query.
    """
    from streamselect.core.database import ChannelDB
    from streamselect.data.genres import genre_counts
    q = (
        session.query(ChannelDB.channel_key)
        .filter(
            ChannelDB.media_type.in_(["movie", "series"]),
            not_hidden(ChannelDB),
        )
    )
    q = _apply_prefix_filter(q, excluded_prefixes, include_uncategorized, excluded_content_types, excluded_keywords, excluded_categories)
    q = _apply_adult_filter(q, adult_mode, force_adult_provider_ids)
    q = _apply_provider_exclusion(q, excluded_provider_ids, dead_signal_streak_floor)
    counter = Counter(genre_counts(session, q))
    return [g for g, cnt in counter.most_common() if cnt >= min_count]


def get_year_counts(session,
                    excluded_prefixes=None, excluded_categories=None, include_uncategorized: bool = True,
                       excluded_content_types=None,
                       excluded_keywords=None,
                    adult_mode: str = "all", force_adult_provider_ids: list[str] | None = None,
                    excluded_provider_ids: list[str] | None = None, dead_signal_streak_floor: int | None = None,
                    ) -> Counter:
    """How many movies and series cover each year, for the decade and year
    shelves. A title counts in every year its span covers ("House (2004-2012)"
    in each of 2004..2012; a running show through this year). One GROUP BY on
    the stored (first, last) pairs, expanded here: there are few distinct pairs.
    Every year the data holds counts: no range limit."""
    from streamselect.core.database import ChannelDB
    from streamselect.data.title_years import last_year_column
    last = last_year_column(ChannelDB)
    q = (
        session.query(ChannelDB.detected_release_year, last, func.count(ChannelDB.id))
        .filter(
            ChannelDB.media_type.in_(["movie", "series"]),
            not_hidden(ChannelDB),
            ChannelDB.detected_release_year.isnot(None),
        )
    )
    q = _apply_prefix_filter(q, excluded_prefixes, include_uncategorized, excluded_content_types, excluded_keywords, excluded_categories)
    q = _apply_adult_filter(q, adult_mode, force_adult_provider_ids)
    q = _apply_provider_exclusion(q, excluded_provider_ids, dead_signal_streak_floor)
    counts: Counter = Counter()
    for first, end, n in q.group_by(ChannelDB.detected_release_year, last).all():
        for year in range(first, max(first, end or first) + 1):
            counts[year] += n
    return counts


def _rank_genres_by_preference(genres: list[str], liked_ids: set,
                                session,
                                excluded_prefixes=None,
                                excluded_categories=None,
                                include_uncategorized: bool = True,
                                excluded_content_types=None,
                                excluded_keywords=None,
                                ) -> list[str]:
    """Sort genres so those with more liked content appear first.

    Reads the liked titles' genre tags (``core.genres``) — bounded by
    ``liked_ids`` (typically small).
    """
    if not liked_ids:
        return genres
    from streamselect.core.database import ChannelDB
    from streamselect.data.genres import genres_by_id
    genre_score: dict[str, int] = dict.fromkeys(genres, 0)
    q = session.query(ChannelDB.id).filter(ChannelDB.id.in_(liked_ids))
    q = _apply_prefix_filter(q, excluded_prefixes, include_uncategorized, excluded_content_types, excluded_keywords, excluded_categories)
    for dg in genres_by_id(session, [cid for (cid,) in q.all()]).values():
        for g in dg:
            if g in genre_score:
                genre_score[g] += 1
    return sorted(genres, key=lambda g: genre_score[g], reverse=True)


def get_all_user_categories(session, excluded_user_categories: list[str] | None = None,
                             ) -> list[dict]:
    """Return all user-defined categories with channel counts, sorted by count descending.

    Excludes categories that are in the global exclusion list.
    Returns [{"name": str, "count": int, "mood": str | None}, ...]
    """
    from streamselect.core.database import ChannelDB
    rows = (
        session.query(
            ChannelDB.user_category,
            ChannelDB.category_mood,
            func.count().label("cnt"),
        )
        .filter(has_user_category(ChannelDB))
        .group_by(ChannelDB.user_category, ChannelDB.category_mood)
        .all()
    )
    seen: dict[str, dict] = {}
    excl = set(excluded_user_categories or [])
    for name, mood, cnt in rows:
        if name in excl:
            continue
        if name not in seen:
            seen[name] = {"name": name, "count": cnt, "mood": mood}
        else:
            seen[name]["count"] += cnt
    return sorted(seen.values(), key=lambda x: -x["count"])


def get_by_user_category(session, category: str, limit: int = 30,
                          fav_ids=None, queue_ids=None, watched_ids=None, liked_ids=None,
                          progress_map=None,
                          excluded_prefixes=None, excluded_categories=None, include_uncategorized: bool = True,
                       excluded_content_types=None,
                       excluded_keywords=None,
                          adult_mode: str = "all",
                          force_adult_provider_ids: list[str] | None = None,
                          excluded_provider_ids: list[str] | None = None, dead_signal_streak_floor: int | None = None,
                          ) -> list[ContentCard]:
    """Return ContentCards for all channels in a user-defined category.

    *excluded_categories* is accepted (never passed to ``_apply_prefix_filter``
    below) only so this function's signature stays compatible with the shared
    ``**fk`` kwargs every other shelf function in this module receives from
    ``discover_workers.py`` — this shelf deliberately keeps its own semantics:
    it shows the category the caller asked for, even when that same category
    is in the user's global exclusion list (matching how a hidden channel is
    still reachable when you navigate to it directly). Global category
    exclusion narrows OTHER shelves; it must never make this one contradict
    itself by hiding every row of the category it exists to display.
    """
    from sqlalchemy import or_

    from streamselect.core.database import ChannelDB, MetadataDB
    # A category names WORKS, not one source's copy: a title filed under it on
    # any source (a disabled one included) brings its copies on every active
    # source with it — joined on the stored content_key (user report).
    filed_works = (
        session.query(ChannelDB.content_key)
        .filter(in_user_category(category), ChannelDB.content_key.isnot(None))
    )
    q = (
        session.query(ChannelDB, MetadataDB)
        .outerjoin(MetadataDB, ChannelDB.metadata_id == MetadataDB.id)
        .filter(
            or_(in_user_category(category),
                ChannelDB.content_key.in_(filed_works.scalar_subquery())),
            not_hidden(ChannelDB),
        )
    )
    q = _apply_prefix_filter(q, excluded_prefixes, include_uncategorized, excluded_content_types, excluded_keywords)
    q = _apply_adult_filter(q, adult_mode, force_adult_provider_ids)
    q = _apply_provider_exclusion(q, excluded_provider_ids, dead_signal_streak_floor)
    # One card per work: the copy filed under the category first, then by name.
    rows = q.order_by((in_user_category(category)).desc(), ChannelDB.name).all()
    seen: set = set()
    cards = []
    for ch, meta in rows:
        work = title_key(ch.content_key, ch.id)
        if work in seen:
            continue
        seen.add(work)
        cards.append(_to_card(ch, meta, fav_ids, queue_ids, watched_ids, liked_ids, progress_map))
    cards.sort(key=lambda c: (c.title or "").lower())
    return cards[:limit]


def get_all_collections(session, min_count: int = MIN_COLLECTION_SHELF_MEMBERS,
                        excluded_prefixes=None, excluded_categories=None, include_uncategorized: bool = True,
                        excluded_content_types=None,
                        excluded_keywords=None,
                        adult_mode: str = "all", force_adult_provider_ids: list[str] | None = None,
                        excluded_provider_ids: list[str] | None = None, dead_signal_streak_floor: int | None = None,
                        include_live: bool = False) -> list[CollectionShelf]:
    """Collection shelves with >= *min_count* member channels, largest first, then by title.

    Reads the ingestion-computed ``detected_collection`` (the provider category with
    its marker, "UK|" head or leading country taken off) and its shelf key
    ``detected_collection_group`` (near-identical spellings share one: design
    "Tidying Discover's Categories", Plans 1-2); never re-parses a name or category.
    Films and series only unless *include_live* (the "Show live categories" switch:
    1,118 of 1,857 categories were live TV packages). Same visibility chokepoints as
    every shelf: a hidden source's channel is never counted.
    """
    from streamselect.core.database import ChannelDB
    from streamselect.core.platform_shelves import PLATFORM_SHELF_MEDIA_TYPES
    group = func.coalesce(ChannelDB.detected_collection_group, ChannelDB.detected_collection)
    q = (session.query(group, ChannelDB.detected_collection, ChannelDB.detected_region)
         .filter(not_hidden(ChannelDB), ChannelDB.detected_collection.isnot(None)))
    if not include_live:
        q = q.filter(ChannelDB.media_type.in_(PLATFORM_SHELF_MEDIA_TYPES))
    q = _apply_prefix_filter(q, excluded_prefixes, include_uncategorized, excluded_content_types, excluded_keywords, excluded_categories)
    q = _apply_adult_filter(q, adult_mode, force_adult_provider_ids)
    q = _apply_provider_exclusion(q, excluded_provider_ids, dead_signal_streak_floor)
    labels: dict[str, Counter] = defaultdict(Counter)
    regions: dict[str, Counter] = defaultdict(Counter)
    for key, label, region in q.yield_per(5000):
        labels[key][label] += 1
        if region:
            regions[key][region] += 1
    shelves = [(sum(c.values()), CollectionShelf(k, min(c, key=lambda lb: (-c[lb], lb)),
                                                  tuple(r for r, _ in regions[k].most_common(3))))
               for k, c in labels.items() if sum(c.values()) >= min_count]
    return [s for _n, s in sorted(shelves, key=lambda t: (-t[0], t[1].title))]


def get_by_collection(session, collection: str, limit: int = 30, fav_ids=None,
                      queue_ids=None, watched_ids=None, liked_ids=None, progress_map=None,
                      excluded_prefixes=None, excluded_categories=None, include_uncategorized: bool = True,
                      excluded_content_types=None,
                      excluded_keywords=None,
                      adult_mode: str = "all", force_adult_provider_ids: list[str] | None = None,
                      excluded_provider_ids: list[str] | None = None, dead_signal_streak_floor: int | None = None,
                      include_live: bool = False) -> list[ContentCard]:
    """Content of the collection shelf whose key is *collection* (``CollectionShelf.key``).

    Matched by equality on the stored ``detected_collection_group`` (the label when a
    row predates it), never a re-parse of ``channel.category`` or ``channel.name``.
    Films and series only unless *include_live*, as :func:`get_all_collections`.

    Same scoping chokepoints as every other shelf query (prefix/content-type/
    keyword exclusion, adult filter, hidden-provider exclusion) and the same
    cross-source ``content_key`` dedup as the genre/decade/actor shelves.
    """
    from streamselect.core.database import ChannelDB, MetadataDB
    from streamselect.core.platform_shelves import PLATFORM_SHELF_MEDIA_TYPES
    group = func.coalesce(ChannelDB.detected_collection_group, ChannelDB.detected_collection)
    q = (session.query(ChannelDB, MetadataDB).outerjoin(MetadataDB, ChannelDB.metadata_id == MetadataDB.id)
         .filter(group == collection, not_hidden(ChannelDB)))
    if not include_live:
        q = q.filter(ChannelDB.media_type.in_(PLATFORM_SHELF_MEDIA_TYPES))
    q = _apply_prefix_filter(q, excluded_prefixes, include_uncategorized, excluded_content_types, excluded_keywords, excluded_categories)
    q = _apply_adult_filter(q, adult_mode, force_adult_provider_ids)
    q = _apply_provider_exclusion(q, excluded_provider_ids, dead_signal_streak_floor)
    rows = q.order_by(
        ChannelDB.detected_rating.desc()
    ).limit(limit * 5).all()
    cards = [_to_card(ch, meta, fav_ids, queue_ids, watched_ids, liked_ids, progress_map)
             for ch, meta in rows]
    return _dedup_cards(cards)[:limit]
