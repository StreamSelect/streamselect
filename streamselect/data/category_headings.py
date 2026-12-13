"""Each source's continent headings, read from its stored categories.

The detection (``core/category_headings.detect_headings``) is pure; this is the
one read that feeds it.
"""

from __future__ import annotations

from collections import defaultdict

from streamselect.core.category_headings import detect_headings


def headings_by_provider(session, provider_id: str | None = None) -> dict[str, frozenset[str]]:
    """``{provider_id: headings}`` from one query over distinct categories.

    Args:
        session: An open SQLAlchemy session.
        provider_id: Limit to one source, or None for all.

    Returns:
        Each source's headings; a source with none maps to an empty set.
    """
    from streamselect.core.database import ChannelDB

    query = session.query(ChannelDB.provider_id, ChannelDB.category).distinct()
    if provider_id:
        query = query.filter(ChannelDB.provider_id == provider_id)
    by_provider: dict[str, list[str]] = defaultdict(list)
    for pid, category in query.all():
        by_provider[pid].append(category)
    return {pid: detect_headings(cats) for pid, cats in by_provider.items()}
