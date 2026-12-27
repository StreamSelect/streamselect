"""The titles you have engaged with, normalized for cross-source dedup (the read behind core/content_dedup.py)."""

from __future__ import annotations

from loguru import logger

from streamselect.core.content_dedup import _CK_TAG, director_key, extract_year, normalize_title
from streamselect.data.conditions.user_state import played
from streamselect.data.conditions.kind import is_title


def build_engaged_normalized(
    session,
    all_engaged_ids: set[str],
    overrides: set[str],
) -> set[tuple]:
    """Build the set of content fingerprints for already-engaged content.

    Covers rated (liked/disliked), favorited, queued, and already-watched
    channels. When a recommendation candidate matches one of these
    fingerprints, it is suppressed — the user has already engaged with this
    production (possibly from a different source).

    Channels in ``overrides`` are excluded from the engaged set so their
    counterparts are not suppressed by the fingerprint match.
    """
    from streamselect.core.database import ChannelDB, MetadataDB
    from streamselect.data.credits import director_column

    engaged: set[tuple] = set()

    # Explicitly engaged channels (rated, favorited, queued)
    # Batch-fetch all engaged channels in one IN query instead of per-id session.get()
    engaged_ids_list = list(all_engaged_ids - overrides)
    engaged_channel_map: dict[str, ChannelDB] = {}
    if engaged_ids_list:
        for ch in session.query(ChannelDB).filter(ChannelDB.id.in_(engaged_ids_list)).all():
            engaged_channel_map[ch.id] = ch

    # Batch-fetch metadata for engaged channels that have metadata_id
    engaged_meta_ids = [ch.metadata_id for ch in engaged_channel_map.values() if ch.metadata_id]
    engaged_meta_map: dict[str, MetadataDB] = {}
    if engaged_meta_ids:
        for meta in session.query(MetadataDB).filter(MetadataDB.id.in_(engaged_meta_ids)).all():
            engaged_meta_map[meta.id] = meta

    for ch in engaged_channel_map.values():
        # Prefer the stored content_key so an engaged localized/MULTI variant
        # suppresses its siblings exactly as it collapses elsewhere.
        content_key = getattr(ch, "content_key", None) or None
        if content_key:
            engaged.add((_CK_TAG, content_key))
            continue
        norm = normalize_title(ch.name, getattr(ch, "detected_prefix", None))
        if not norm:
            continue
        meta = engaged_meta_map.get(ch.metadata_id) if ch.metadata_id else None
        engaged.add((
            norm,
            ch.media_type or "",
            extract_year(ch.name, meta),
            director_key(meta),
        ))

    # Watched channels — column-only query to avoid loading raw_data JSON.
    # Columns needed: id, name, detected_prefix, media_type, metadata_id, content_key
    # (channel); director, year (metadata via outerjoin on nullable metadata_id).
    for (ch_id, ch_name, ch_prefix, ch_media_type, _ch_meta_id, ch_content_key,
         meta_director, meta_year) in (
        session.query(
            ChannelDB.id,
            ChannelDB.name,
            ChannelDB.detected_prefix,
            ChannelDB.media_type,
            ChannelDB.metadata_id,
            ChannelDB.content_key,
            director_column(ChannelDB, MetadataDB),    # core.credits — the one credits reader
            MetadataDB.year,
        )
        .outerjoin(MetadataDB, ChannelDB.metadata_id == MetadataDB.id)
        .filter(
            played(ChannelDB),
            is_title(),
        )
        .all()
    ):
        if ch_id in overrides:
            continue
        if ch_content_key:
            engaged.add((_CK_TAG, ch_content_key))
            continue
        norm = normalize_title(ch_name, ch_prefix)
        if norm:
            # Build a lightweight proxy for extract_year / director_key helpers
            # which only read .year and .director from the MetadataDB side.
            class _MetaProxy:
                __slots__ = ("year", "director")
                def __init__(self, y, d):
                    self.year = y
                    self.director = d
            meta_proxy = _MetaProxy(meta_year, meta_director) if (meta_director is not None or meta_year is not None) else None
            engaged.add((
                norm,
                ch_media_type or "",
                extract_year(ch_name, meta_proxy),
                director_key(meta_proxy),
            ))

    logger.debug(f"Content dedup: {len(engaged)} engaged content fingerprints")
    return engaged
