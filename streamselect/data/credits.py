"""Cast and directors read from their one store (the reads behind core/credits.py)."""

from __future__ import annotations

from sqlalchemy import func, select

from streamselect.core.credits import _SEP, Credits
from streamselect.core.tag_source import PERSON_TYPE, ROLE_BITS, facet_match


def credits_for(session, channel_ids) -> dict:
    """``{channel_id: Credits}`` for *channel_ids*; channels with none are absent."""
    from streamselect.core.database import ChannelDB, ContentTagDB, TagDB

    ids = list(dict.fromkeys(channel_ids or []))
    if not ids:
        return {}
    rows = (session.query(ChannelDB.id, ContentTagDB.qualifier, TagDB.value, ContentTagDB.detail,
                          ContentTagDB.ord)
            .join(ContentTagDB, ContentTagDB.channel_key == ChannelDB.channel_key)
            .join(TagDB, TagDB.id == ContentTagDB.tag_id)
            .filter(ChannelDB.id.in_(ids), TagDB.type == PERSON_TYPE,
                    ContentTagDB.qualifier.isnot(None))
            .all())
    cast: dict = {}
    directors: dict = {}
    for cid, bits, value, detail, ord_ in rows:
        order = ord_ if ord_ is not None else 1 << 30
        if bits & ROLE_BITS["cast"]:
            cast.setdefault(cid, []).append((order, value, detail))
        if bits & ROLE_BITS["director"]:
            directors.setdefault(cid, []).append((order, value))
    out = {}
    for cid in ids:
        if cid in cast or cid in directors:
            people = tuple((name, detail) for _o, name, detail in sorted(cast.get(cid, [])))
            out[cid] = Credits(people, tuple(name for _o, name in sorted(directors.get(cid, []))))
    return out


def _tag_names(kind: str, sep: str, channel_cls):
    from streamselect.core.database import ContentTagDB, TagDB
    inner = (select(TagDB.value)
             .join(ContentTagDB, ContentTagDB.tag_id == TagDB.id)
             .where(ContentTagDB.channel_key == channel_cls.channel_key,
                    facet_match(TagDB.type, ContentTagDB.qualifier, kind))
             .order_by(ContentTagDB.ord)
             .correlate(channel_cls)
             .subquery())
    return select(func.group_concat(inner.c.value, sep)).scalar_subquery()


def cast_column(channel_cls, metadata_cls, label: str = "cast"):
    """SQL column: the channel's cast names (tags, else the old metadata JSON)."""
    return _tag_names("cast", _SEP, channel_cls).label(label)


def director_column(channel_cls, metadata_cls, label: str = "director"):
    """SQL column: the channel's directing credits, comma-separated."""
    return _tag_names("director", ", ", channel_cls).label(label)
