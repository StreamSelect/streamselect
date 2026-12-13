"""Discovery engine: the card shapes the Discover view shows.

``ContentCard`` and the helpers that build and collapse cards: the poster
resolver, ``_to_card``, the cross-source ``_dedup_cards``, the status-set and
collection-shelf shapes, and the decade/year shelf keys. The queries that fill
the shelves live in the data layer, ``streamselect/data/discover_queries.py``.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import NamedTuple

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


# ---------------------------------------------------------------------------
# Status sets
# ---------------------------------------------------------------------------

class StatusSets(NamedTuple):
    fav_ids:      set[str]
    queue_ids:    set[str]
    watched_ids:  set[str]          # channels where watch_completed is True
    liked_ids:    set[str]
    progress_map: dict[str, float]  # channel_id → fraction (0–1) for partial watches


# ---------------------------------------------------------------------------
# Shelf keys
# ---------------------------------------------------------------------------

def time_shelf_keys(year_counts: Counter, this_year: int) -> list[str]:
    """The Decades group's shelf keys: this decade (and any later year the data
    holds) a year at a time, newest first, then every earlier decade that holds
    a title. No minimum and no range limit (owner: "if it's 1 show in the 1920s,
    that's fine, that's the data")."""
    this_decade = this_year // 10 * 10
    years = sorted((y for y, n in year_counts.items() if y >= this_decade and n), reverse=True)
    decades = {y // 10 * 10 for y, n in year_counts.items() if y < this_decade and n}
    return [f"year:{y}" for y in years] + [f"decade:{d}" for d in sorted(decades, reverse=True)]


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


