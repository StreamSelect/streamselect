"""What a collapsed Discover shelf shows as a tile: four posters and a title count.

Design "Discover's Collapsed Shelves" (A, Tiles): a tile shows the shelf's NEWEST
additions (SQ3), so it also says what is new in it, and how many titles it holds
after the user's exclusions, one per title however many copies (SQ6). Asked for
only when a tile scrolls into view (SQ4).

Genre, year, decade and category shelves have a newest-first query here. Every
other shelf (Top Rated, a featured person, a service, your lists) previews its
own first four, through the one card dispatcher, with no count.
"""

from __future__ import annotations

import heapq
from streamselect.data.conditions.user_state import not_hidden

from sqlalchemy import func

from streamselect.core.discovery_engine import ContentCard, _dedup_cards, _to_card
from streamselect.data.discover_queries import (
    _apply_adult_filter,
    _apply_prefix_filter,
    _apply_provider_exclusion,
)
from streamselect.data.conditions.kind import is_title

_NEWEST_POOL = 40      # rows read to find four distinct titles after the cross-source collapse


def _predicate(shelf_key: str, include_live: bool):
    """The row filter for a shelf with a newest-first preview, else ``None``."""
    from streamselect.core.database import ChannelDB
    from streamselect.core.platform_shelves import PLATFORM_SHELF_MEDIA_TYPES

    kind, _, value = shelf_key.partition(":")
    films = is_title()
    if kind == "genre":
        from streamselect.data.genres import has_genre
        return [films, has_genre(value)]
    if kind in ("year", "decade"):
        from streamselect.data.title_years import overlaps
        start = int(value)
        return [films, overlaps(ChannelDB, start, start + (0 if kind == "year" else 9))]
    if kind == "collection":
        group = func.coalesce(ChannelDB.detected_collection_group, ChannelDB.detected_collection)
        return [group == value] + ([] if include_live else [ChannelDB.media_type.in_(PLATFORM_SHELF_MEDIA_TYPES)])
    return None


def shelf_preview(session, config, shelf_key: str, *, fk: dict, af: dict, ek: dict,
                  n: int = 4) -> tuple[list[ContentCard], int | None]:
    """A tile's posters and size.

    Args:
        session: An open session.
        config: The application ``Config``.
        shelf_key: The shelf's key.
        fk, af, ek: The scoping kwargs every Discover shelf query takes.
        n: How many cards.

    Returns:
        ``(cards, count)``: the newest *n* titles and the shelf's title count, or the
        shelf's own first *n* and ``None`` where there is no newest-first query.
    """
    from streamselect.core.database import ChannelDB, MetadataDB
    from streamselect.data.discover_shelves import fetch_cards_for_key

    pred = _predicate(shelf_key, bool(config.discover_show_live_collections))
    if pred is None:
        return fetch_cards_for_key(session, config, shelf_key, n, sk={}, fk=fk, af=af, ek=ek)[:n], None

    def scoped(q):
        q = q.filter(not_hidden(ChannelDB), *pred)
        q = _apply_prefix_filter(q, fk.get("excluded_prefixes"), fk.get("include_uncategorized", True),
                                 fk.get("excluded_content_types"), fk.get("excluded_keywords"),
                                 fk.get("excluded_categories"))
        q = _apply_adult_filter(q, af.get("adult_mode", "all"), af.get("force_adult_provider_ids"))
        return _apply_provider_exclusion(q, ek.get("excluded_provider_ids"), ek.get("dead_signal_streak_floor"))

    # One pass over the shelf's rows, three narrow columns, gives both the count
    # and the newest ids; only those few rows are then read whole. Two scans
    # (newest rows, then the count) took 0.5 s each per tile (owner's log,
    # 2026-12-15), and the first sorted every matching row at full width.
    keyed = scoped(session.query(ChannelDB.id, func.coalesce(ChannelDB.content_key, ChannelDB.id),
                                 ChannelDB.detected_added)).all()
    newest = [cid for cid, _key, _added in heapq.nlargest(
        _NEWEST_POOL, keyed, key=lambda r: (r[2] is not None, r[2]))]
    by_id = {ch.id: (ch, meta) for ch, meta in (
        session.query(ChannelDB, MetadataDB)
        .outerjoin(MetadataDB, ChannelDB.metadata_id == MetadataDB.id)
        .filter(ChannelDB.id.in_(newest)).all())} if newest else {}
    rows = [by_id[cid] for cid in newest if cid in by_id]
    count = len({key for _cid, key, _added in keyed})
    return _dedup_cards([_to_card(ch, meta) for ch, meta in rows])[:n], count
