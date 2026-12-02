"""Discovery engine — shelf data queries for the Discover view.

Builds ContentCard lists for horizontal shelves (Recently Added, Top Rated,
Genre, Decade, Featured Actor) using data already in the source's raw_data
field — no TMDb API key required.

Rating/added-date sorting reads the indexed ``ChannelDB.detected_rating``/
``detected_added`` columns (DB-4); genre/cast/releaseDate still json_extract()
raw_data directly via SQLAlchemy text() to avoid pulling 300K+ rows into Python.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import NamedTuple

from sqlalchemy import func, literal_column, text
from loguru import logger

from streamselect.core import channel_visibility
from streamselect.core.content_identity import title_key


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class ContentCard:
    """A single content item for display in a discovery shelf or browse grid."""
    channel_id: str
    title: str           # prefix-stripped, year retained
    media_type: str      # "movie" | "series"
    thumbnail_url: str | None
    rating: float | None
    year: int | None
    is_favorite: bool = False
    in_queue: bool = False
    already_watched: bool = False
    is_liked: bool = False
    detected_prefix: str | None = None  # provider category label (e.g. "DE", "KU")
    progress_fraction: float = 0.0      # 0.0 = none or completed; 0–1 = partial resume
    variant_count: int = 1              # number of same-production variants collapsed into this card (≥ 1)
    content_key: str | None = None      # stored identity key (computed at ingestion); None on pre-migration rows
    user_rating: int = 0                # your like (+1) / dislike (-1) of the TITLE (card_judgments)
    is_rec_suppressed: bool = False     # you marked the title Not Interested (card_judgments)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def poster_url_from_raw(raw_data) -> str | None:
    """Resolve the poster URL a provider shipped, from its raw stream record.

    THE canonical resolver, and the only place that knows which raw keys carry a
    poster. Movies put it in ``stream_icon``; series put it in ``cover``, which
    is why reading one key covers only part of a library — measured on the
    a user's: 97.2% of movies had a stored poster and 0% of series did, because
    ingestion mapped ``stream_icon`` alone.

    Called at INGESTION (``XtreamProvider`` stores the result on
    ``ChannelDB.logo_url``) so render and query code can read the stored column
    instead of scanning ``raw_data`` JSON per row (compute once at ingestion).

    Args:
        raw_data: The provider's stream record, or None.

    Returns:
        A normalised URL, or None when the provider shipped no poster.
    """
    rd = raw_data or {}
    url = (rd.get("stream_icon") or rd.get("cover") or "").strip()
    if not url:
        return None
    # Collapse double slashes in path from provider data quality issues (e.g. /movies//file.jpg).
    # Negative lookbehind preserves the :// in http:// / https://.
    return re.sub(r"(?<!:)/+", "/", url)


def channel_thumbnail(channel) -> str | None:
    """Resolve a channel's poster, preferring the value stored at ingestion.

    Reads ``logo_url`` — computed once by :func:`poster_url_from_raw` when the
    channel was ingested — and falls back to a raw_data scan only for rows that
    predate that, which the poster backfill migration clears.
    """
    stored = (getattr(channel, "logo_url", "") or "").strip()
    if stored:
        return stored
    return poster_url_from_raw(getattr(channel, "raw_data", None))


def _to_card(channel, meta=None, fav_ids=None, queue_ids=None,
             watched_ids=None, liked_ids=None,
             progress_map: "dict[str, float] | None" = None) -> ContentCard:
    # Read the stored clean title (computed at ingestion by update_detected_prefixes).
    # Using detected_title is the the project rules canonical rule: "compute once at ingestion,
    # read everywhere else." A runtime regex re-parse of channel.name (the module's
    # former display_title(), deleted as dead code — What's New an earlier change, zero callers)
    # missed leading-pipe prefixes like "|EN|"/"| MULTI|" (whose first char is "|",
    # not "[A-Z]"), causing dirty titles in Show-All / Discover / Recommendations.
    title = channel.detected_title or channel.name
    # Fallback to MetadataDB title when the stored title is still a non-alpha string
    # (e.g. "2013" — an edge case where the channel name is just a year).
    if meta and meta.title and not any(c.isalpha() for c in title):
        title = meta.title
    # Ingestion-computed stored field (DB-4) — never re-parse raw_data here.
    _r = getattr(channel, "detected_rating", None)
    already_watched = channel.id in (watched_ids or set())
    # progress_fraction: non-zero only when partially watched (not completed).
    # Completed items show the ✓ badge instead; a completed channel has watch_progress=0
    # (cleared by record_watch_progress), so we read it from the progress_map only.
    frac = (progress_map or {}).get(channel.id, 0.0) if not already_watched else 0.0
    return ContentCard(
        channel_id=channel.id,
        title=title,
        media_type=channel.media_type,
        thumbnail_url=channel_thumbnail(channel),
        rating=_r if _r is not None and 0 < _r < 10 else None,
        year=getattr(channel, "detected_release_year", None),   # the one year, stored at ingestion
        is_favorite=channel.id in (fav_ids or set()),
        in_queue=channel.id in (queue_ids or set()),
        already_watched=already_watched,
        is_liked=channel.id in (liked_ids or set()),
        detected_prefix=channel.detected_prefix or None,
        progress_fraction=frac,
        content_key=getattr(channel, "content_key", None) or None,
    )


def _dedup_cards(cards: list[ContentCard]) -> list[ContentCard]:
    """Collapse cross-source duplicates on stored content_key; keep highest-rated representative.

    Grouping rules
    --------------
    - Primary key: ``card.content_key`` when set (the indexed ingestion-time identity key).
    - Fallback for un-backfilled rows (content_key is None): each card is its own group
      keyed by ``f"id:{card.channel_id}"`` — prevents all null-key cards from collapsing
      into one.

    Representative selection (deterministic tiebreakers in priority order):
    1. Higher rating wins (None treated as -1 so any real rating beats no rating).
    2. Lower channel_id string wins as a stable alphabetical tiebreaker.

    Shelf ordering is preserved: when a later card outranks the stored representative
    the value is replaced but the group's original insertion position is kept.
    ``variant_count`` on the representative is set to the size of its group.
    """
    # group_key → (slot_index, representative)
    slots: dict[str, tuple[int, ContentCard]] = {}
    groups: dict[str, list[ContentCard]] = {}
    for card in cards:
        gk = title_key(card.content_key, card.channel_id)
        if gk not in slots:
            slots[gk] = (len(slots), card)
            groups[gk] = [card]
        else:
            groups[gk].append(card)
            idx, rep = slots[gk]
            # Replace representative only when the challenger is strictly better.
            # Tiebreaker 1: higher rating (None → -1)
            # Tiebreaker 2: lower channel_id (stable alphabetical order)
            card_rating = card.rating if card.rating is not None else -1.0
            rep_rating  = rep.rating  if rep.rating  is not None else -1.0
            better = (
                card_rating > rep_rating
                or (card_rating == rep_rating and card.channel_id < rep.channel_id)
            )
            if better:
                slots[gk] = (idx, card)   # keep original slot index

    # Build result in original insertion order, updating variant_count.
    ordered = sorted(slots.values(), key=lambda t: t[0])
    result = []
    for _idx, rep in ordered:
        gk = title_key(rep.content_key, rep.channel_id)
        rep.variant_count = len(groups[gk])
        result.append(rep)
    return result


def _apply_prefix_filter(query, excluded_prefixes, include_uncategorized,
                         excluded_content_types=None, excluded_keywords=None,
                         excluded_categories=None):
    """Apply global category exclusion filter to a SQLAlchemy query on ChannelDB.

    Routes through the single visibility chokepoint,
    :func:`~streamselect.core.channel_visibility.apply` — the prefix axis is now the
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
        # (every shelf query filters ChannelDB.is_hidden == False) — this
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

    A channel is restricted if ``is_adult`` (provider-supplied flag) OR
    ``detected_restricted`` (ingestion-computed XXX/ADULT/X-prefix naming
    detection — catches channels the provider flag misses, user-reported gap;
    see ``channel_name_utils.is_restricted_name``) OR its provider is force_adult.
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


# ---------------------------------------------------------------------------
# Status sets
# ---------------------------------------------------------------------------

class StatusSets(NamedTuple):
    fav_ids:      set[str]
    queue_ids:    set[str]
    watched_ids:  set[str]          # channels where watch_completed is True
    liked_ids:    set[str]
    progress_map: dict[str, float]  # channel_id → fraction (0–1) for partial watches


def build_status_sets(session) -> StatusSets:
    """Build per-user status sets in a single pass. Call once per worker run."""
    from streamselect.core.database import ChannelDB, UserRatingDB
    from streamselect.core.repositories import RepositoryFactory
    repos = RepositoryFactory(session)
    # Column-only queries: only need ids, not full ORM objects (avoids loading raw_data JSON)
    fav_ids     = {cid for (cid,) in session.query(ChannelDB.id).filter(ChannelDB.is_favorite == True).all()}  # noqa: E712
    queue_ids   = repos.queue.get_queued_ids()
    # watched_ids: channels that have been fully watched (watch_completed=True).
    # This is intentionally different from "ever played" (last_played) — the Discover
    # view shows a ✓ badge only on genuinely completed titles, not merely started ones.
    watched_ids = {
        cid for (cid,) in session.query(ChannelDB.id)
        .filter(ChannelDB.watch_completed == True)  # noqa: E712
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
            ChannelDB.watch_progress > 0,
            ChannelDB.watch_completed == False,  # noqa: E712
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
    liked_ids   = {r.channel_id for r in session.query(UserRatingDB).filter(UserRatingDB.rating > 0).all()}
    return StatusSets(fav_ids, queue_ids, watched_ids, liked_ids, progress_map)


# ---------------------------------------------------------------------------
# Shelf queries
#
# Rating/added-date predicates below are plain ORM comparisons against the
# indexed ChannelDB.detected_rating/detected_added columns (DB-4) — computed
# once at ingestion (providers/xtream.py) — not json_extract() over raw_data.
# ---------------------------------------------------------------------------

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
            ChannelDB.media_type.in_(["movie", "series"]),
            ChannelDB.is_hidden == False,  # noqa: E712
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
            ChannelDB.is_hidden == False,  # noqa: E712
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
    from streamselect.core.genres import has_genre
    q = (
        session.query(ChannelDB, MetadataDB)
        .outerjoin(MetadataDB, ChannelDB.metadata_id == MetadataDB.id)
        .filter(
            ChannelDB.media_type.in_(["movie", "series"]),
            ChannelDB.is_hidden == False,  # noqa: E712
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
    from streamselect.core.title_years import overlaps
    q = (
        session.query(ChannelDB, MetadataDB)
        .outerjoin(MetadataDB, ChannelDB.metadata_id == MetadataDB.id)
        .filter(
            ChannelDB.media_type.in_(["movie", "series"]),
            ChannelDB.is_hidden == False,  # noqa: E712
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
                ChannelDB.is_hidden == False,  # noqa: E712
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
            ChannelDB.is_hidden == False,  # noqa: E712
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
    from streamselect.core.genres import genre_counts
    q = (
        session.query(ChannelDB.channel_key)
        .filter(
            ChannelDB.media_type.in_(["movie", "series"]),
            ChannelDB.is_hidden == False,  # noqa: E712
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
    from streamselect.core.title_years import last_year_column
    last = last_year_column(ChannelDB)
    q = (
        session.query(ChannelDB.detected_release_year, last, func.count(ChannelDB.id))
        .filter(
            ChannelDB.media_type.in_(["movie", "series"]),
            ChannelDB.is_hidden == False,  # noqa: E712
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


def time_shelf_keys(year_counts: Counter, this_year: int) -> list[str]:
    """The Decades group's shelf keys: this decade (and any later year the data
    holds) a year at a time, newest first, then every earlier decade that holds
    a title. No minimum and no range limit (owner: "if it's 1 show in the 1920s,
    that's fine, that's the data")."""
    this_decade = this_year // 10 * 10
    years = sorted((y for y, n in year_counts.items() if y >= this_decade and n), reverse=True)
    decades = {y // 10 * 10 for y, n in year_counts.items() if y < this_decade and n}
    return [f"year:{y}" for y in years] + [f"decade:{d}" for d in sorted(decades, reverse=True)]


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
    from streamselect.core.genres import genres_by_id
    genre_score: dict[str, int] = dict.fromkeys(genres, 0)
    q = session.query(ChannelDB.id).filter(ChannelDB.id.in_(liked_ids))
    q = _apply_prefix_filter(q, excluded_prefixes, include_uncategorized, excluded_content_types, excluded_keywords, excluded_categories)
    for dg in genres_by_id(session, [cid for (cid,) in q.all()]).values():
        for g in dg:
            if g in genre_score:
                genre_score[g] += 1
    return sorted(genres, key=lambda g: genre_score[g], reverse=True)


# ---------------------------------------------------------------------------
# User-category shelves
# ---------------------------------------------------------------------------

def get_all_user_categories(session, excluded_user_categories: list[str] | None = None,
                             ) -> list[dict]:
    """Return all user-defined categories with channel counts, sorted by count descending.

    Excludes categories that are in the global exclusion list.
    Returns [{"name": str, "count": int, "mood": str | None}, ...]
    """
    from streamselect.core.database import ChannelDB
    from sqlalchemy import func
    rows = (
        session.query(
            ChannelDB.user_category,
            ChannelDB.category_mood,
            func.count().label("cnt"),
        )
        .filter(ChannelDB.user_category.isnot(None))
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
        .filter(ChannelDB.user_category == category, ChannelDB.content_key.isnot(None))
    )
    q = (
        session.query(ChannelDB, MetadataDB)
        .outerjoin(MetadataDB, ChannelDB.metadata_id == MetadataDB.id)
        .filter(
            or_(ChannelDB.user_category == category,
                ChannelDB.content_key.in_(filed_works.scalar_subquery())),
            ChannelDB.is_hidden == False,  # noqa: E712
        )
    )
    q = _apply_prefix_filter(q, excluded_prefixes, include_uncategorized, excluded_content_types, excluded_keywords)
    q = _apply_adult_filter(q, adult_mode, force_adult_provider_ids)
    q = _apply_provider_exclusion(q, excluded_provider_ids, dead_signal_streak_floor)
    # One card per work: the copy filed under the category first, then by name.
    rows = q.order_by((ChannelDB.user_category == category).desc(), ChannelDB.name).all()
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


# ---------------------------------------------------------------------------
# Collection shelves — provider-category "Collections" (What's New an earlier change)
# ---------------------------------------------------------------------------

# A collection with only one member is noise, not a shelf — floor below which
# get_all_collections() drops it. Named constant per the project rules ("no magic
# numbers"), not inlined at each call site.
MIN_COLLECTION_SHELF_MEMBERS = 2


class CollectionShelf(NamedTuple):
    """One collection shelf: its key (``detected_collection_group``), the label it shows
    (its categories' most common), and up to three regions, most channels first."""
    key: str
    title: str
    regions: tuple[str, ...]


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
         .filter(ChannelDB.is_hidden == False, ChannelDB.detected_collection.isnot(None)))  # noqa: E712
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
         .filter(group == collection, ChannelDB.is_hidden == False))  # noqa: E712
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
