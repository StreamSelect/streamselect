"""The Global Exclusions dialog's counts: how many channels or titles each prefix,
region, tag and excluded collection covers.

Moved out of ``gui/global_filter_dialog.py`` and ``gui/exclusion_sections.py``
(the data-layer move, E5). Each takes an open session (``Data.exclusions`` opens
it) and returns plain tuples.
"""

from __future__ import annotations

from sqlalchemy import and_, func, or_

from streamselect.core.database import ChannelDB, ContentTagDB, ProviderDB, TagDB
from streamselect.data.conditions.user_state import outside_user_categories
from streamselect.data.conditions.kind import is_listed


def prefix_counts(session, excluded_user_categories: "set[str] | None" = None) -> tuple[list[tuple[str, int]], set[str]]:
    """Return ([(prefix, count)], {region_only_tokens}) for all prefixes and region
    tokens in the DB.

    Region-only tokens are region codes that appear on channels with no language
    prefix. The returned set contains only those region codes that are NOT already
    present as detected_prefix in the DB (no double-counting).
    """
    # Query all detected_prefix values
    q = (
        session.query(ChannelDB.detected_prefix, func.count())
        .filter(
            ChannelDB.detected_prefix.isnot(None),
            is_listed(),
        )
    )
    if excluded_user_categories:
        q = q.filter(outside_user_categories(excluded_user_categories, ChannelDB))
    prefix_rows = (
        q.group_by(ChannelDB.detected_prefix)
        .order_by(ChannelDB.detected_prefix)
        .all()
    )
    prefix_counts = [(row[0], row[1]) for row in prefix_rows if row[0]]
    prefix_set = {p.upper() for p, _ in prefix_counts}

    # Query detected_region for rows with NO prefix (None or empty string)
    region_q = (
        session.query(ChannelDB.detected_region, func.count())
        .filter(
            and_(
                or_(ChannelDB.detected_prefix.is_(None),
                    ChannelDB.detected_prefix == ""),
                ChannelDB.detected_region.isnot(None),
            ),
            is_listed(),
        )
    )
    if excluded_user_categories:
        region_q = region_q.filter(outside_user_categories(excluded_user_categories, ChannelDB))
    region_rows = (
        region_q.group_by(ChannelDB.detected_region)
        .order_by(ChannelDB.detected_region)
        .all()
    )

    # Merge region tokens into prefix_counts, tracking region-only ones
    region_only = set()
    region_dict = {r.upper(): (r, c) for r, c in region_rows if r}
    prefix_dict = {p.upper(): (p, c) for p, c in prefix_counts}

    for region_upper, (region_orig, region_count) in region_dict.items():
        if region_upper in prefix_set:
            # This region code already exists as a prefix; merge counts
            orig_prefix, orig_count = prefix_dict[region_upper]
            # Replace the prefix entry with merged count
            prefix_dict[region_upper] = (orig_prefix, orig_count + region_count)
            # NOT region-only: this code is also somebody's detected_prefix, so
            # the "carries no language prefix" tooltip would be false for it.
        else:
            # This region code is NOT already a prefix; add it and mark as region-only
            prefix_dict[region_upper] = (region_orig, region_count)
            region_only.add(region_upper)

    # Convert back to list and re-sort
    prefix_counts = list(prefix_dict.values())
    prefix_counts.sort(key=lambda x: x[0])

    return (prefix_counts, region_only)


def tag_counts(session, tag_type: str, *, by_title: bool = False,
               values: "list[str] | None" = None) -> list[tuple[str, int]]:
    """``[(value, count)]`` for one tag type, largest first.

    Counts channels, or with *by_title* distinct titles (``content_key``,
    falling back to the channel id), so a film on four sources counts once.
    An indexed join over the tag population — about a third of a second for
    the genre tags of a 300k-channel library — so it loads with the dialog.
    """
    if by_title:
        from streamselect.data.conditions.identity import title_key_expr
        unit = func.count(func.distinct(title_key_expr(ChannelDB.content_key, ChannelDB.id)))
    else:
        unit = func.count(func.distinct(ContentTagDB.channel_key))
    q = (session.query(TagDB.value, unit)
         .join(ContentTagDB, ContentTagDB.tag_id == TagDB.id)
         .filter(TagDB.type == tag_type))
    if by_title:
        q = q.join(ChannelDB, ChannelDB.channel_key == ContentTagDB.channel_key)
    if values is not None:
        q = q.filter(TagDB.value.in_(values))
    rows = q.group_by(TagDB.value).order_by(unit.desc()).all()
    return [(v, int(n)) for v, n in rows if v]


def collection_counts(session, pairs, *, gone: str = "removed source") -> list[tuple[str, str, str, int]]:
    """``(provider_id, collection value, source name, channels)`` for each
    ``(provider_id, value)`` pair, in the order given; a deleted source reads *gone*."""
    pairs = list(pairs)
    if not pairs:
        return []
    sources = {pid for pid, _value in pairs}
    sizes = {(pid, value): n for pid, value, n in (
        session.query(ChannelDB.provider_id, TagDB.value, func.count(func.distinct(ChannelDB.id)))
        .join(ContentTagDB, ContentTagDB.channel_key == ChannelDB.channel_key)
        .join(TagDB, TagDB.id == ContentTagDB.tag_id)
        .filter(TagDB.type == "collection", TagDB.value.in_({value for _pid, value in pairs}),
                ChannelDB.provider_id.in_(sources))
        .group_by(ChannelDB.provider_id, TagDB.value))}
    names = dict(session.query(ProviderDB.id, ProviderDB.name).filter(ProviderDB.id.in_(sources)).all())
    return [(pid, value, names.get(pid) or gone, int(sizes.get((pid, value), 0))) for pid, value in pairs]
