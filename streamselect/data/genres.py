"""A title's genres: the one reader, over the one store (the genre tags).

Genre used to live in four places: two name-derived columns
(``detected_genre`` / ``detected_genres``), ``metadata.genres`` and the tags.
They disagreed, and each screen showed whichever one it happened to read:
Similar Content read only the metadata list, the rows read the name-derived
columns, Browse read the tags. Now the tags are the only store: the old
columns' genres and the metadata genres were folded in by
``genre_tags_backfill``, which then dropped the columns and emptied
``metadata.genres``; every writer writes tags and every read goes through here.

Order: a link's ``ord`` is the position the source listed the genre in (its
genre field, then its category), so the FIRST genre is the one the source led
with, as the rows have always shown. Genres no source ordered (a metadata-only
extra) follow, alphabetically.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Iterable

from sqlalchemy import case, exists, select

from streamselect.core.database import ChannelDB, ContentTagDB, TagDB
from streamselect.core.filter_utils import normalize_genre

if TYPE_CHECKING:  # pragma: no cover - typing only
    from sqlalchemy.orm import Session

GENRE = "genre"

#: Movies and series only: a live channel's genre is a bouquet label, not a
#: production genre (genre_predicate's long-standing rule).
GENRE_MEDIA_TYPES = ("movie", "series")

_CHUNK = 900   # SQLite's bound-parameter ceiling, with room to spare


def _ordering():
    return (case((ContentTagDB.ord.is_(None), 1), else_=0), ContentTagDB.ord, TagDB.value)


def genres_by_key(session: "Session", channel_keys: Iterable[int]) -> dict[int, tuple[str, ...]]:
    """Every genre of each channel, first genre first; one query per 900 keys.

    Args:
        session: An open session.
        channel_keys: ``ChannelDB.channel_key`` values.

    Returns:
        ``{channel_key: (genre, ...)}``; a channel with no genre is absent.
    """
    keys = [k for k in dict.fromkeys(channel_keys) if k is not None]
    out: dict[int, list[str]] = {}
    for i in range(0, len(keys), _CHUNK):
        rows = session.execute(
            select(ContentTagDB.channel_key, TagDB.value)
            .join(TagDB, TagDB.id == ContentTagDB.tag_id)
            .where(TagDB.type == GENRE, ContentTagDB.channel_key.in_(keys[i:i + _CHUNK]))
            .order_by(ContentTagDB.channel_key, *_ordering())
        ).all()
        for key, value in rows:
            bucket = out.setdefault(key, [])
            if value not in bucket:
                bucket.append(value)
    return {k: tuple(v) for k, v in out.items()}


def genres_by_id(session: "Session", channel_ids: Iterable[str]) -> dict[str, tuple[str, ...]]:
    """:func:`genres_by_key` addressed by ``ChannelDB.id``."""
    ids = [c for c in dict.fromkeys(channel_ids) if c]
    key_of: dict[int, str] = {}
    for i in range(0, len(ids), _CHUNK):
        key_of.update({k: c for c, k in session.execute(
            select(ChannelDB.id, ChannelDB.channel_key).where(ChannelDB.id.in_(ids[i:i + _CHUNK]))).all()})
    by_key = genres_by_key(session, key_of)
    return {key_of[k]: g for k, g in by_key.items()}


def genres_of(session: "Session", channel_id: str) -> tuple[str, ...]:
    """One channel's genres, first genre first."""
    return genres_by_id(session, [channel_id]).get(channel_id, ())


def has_genre(genres, channel_key_col=None):
    """SQL: the channel carries one of *genres* (canonicalised here).

    A correlated ``EXISTS`` on the tag index, never a JOIN: a JOIN fans out one
    row per matching link (measured 16x slower than ``IN``/``EXISTS`` on the
    tag graph).

    Args:
        genres: One genre or several, as displayed.
        channel_key_col: The column to correlate on; ``ChannelDB.channel_key``
            by default.
    """
    values = [genres] if isinstance(genres, str) else list(genres)
    canon = sorted({normalize_genre(g) for g in values if g})
    key_col = ChannelDB.channel_key if channel_key_col is None else channel_key_col
    return exists(
        select(ContentTagDB.tag_id)
        .join(TagDB, TagDB.id == ContentTagDB.tag_id)
        .where(ContentTagDB.channel_key == key_col, TagDB.type == GENRE, TagDB.value.in_(canon))
    )


def has_any_genre(channel_key_col=None):
    """SQL: the channel carries at least one genre tag."""
    key_col = ChannelDB.channel_key if channel_key_col is None else channel_key_col
    return exists(
        select(ContentTagDB.tag_id)
        .join(TagDB, TagDB.id == ContentTagDB.tag_id)
        .where(ContentTagDB.channel_key == key_col, TagDB.type == GENRE)
    )


def genre_counts(session: "Session", channel_query) -> dict[str, int]:
    """How many of the channels *channel_query* selects carry each genre.

    Args:
        channel_query: A query whose rows are channels (already scoped by the
            caller's visibility filters); only its ``channel_key`` is used.
    """
    from sqlalchemy import func
    keys = channel_query.with_entities(ChannelDB.channel_key).subquery()
    # Count per tag id first, then name them: a (channel, tag) link is unique,
    # so COUNT(*) is exact, and grouping on the id skips a join per link
    # (0.30 s against 1.02 s for COUNT(DISTINCT) over a joined value, on a
    # 499k-channel library; the old detected_genres scan took 0.41 s).
    genre_ids = select(TagDB.id).where(TagDB.type == GENRE)
    per_tag = (select(ContentTagDB.tag_id, func.count().label("n"))
               .where(ContentTagDB.tag_id.in_(genre_ids),
                      ContentTagDB.channel_key.in_(select(keys.c.channel_key)))
               .group_by(ContentTagDB.tag_id)
               .subquery())
    rows = session.execute(
        select(TagDB.value, per_tag.c.n).join(per_tag, per_tag.c.tag_id == TagDB.id)
    ).all()
    return dict(rows)


_SEP = "\x1f"   # unit separator: no genre name contains it


def genre_column(channel_cls=None, label: str = "genres"):
    """SQL column: the channel's genres, first first, for column-only feeds.

    Read the value back with :func:`genre_names`. The credits reader's
    ``cast_column`` is the same shape, for the same reason: a candidate feed of
    100k rows cannot afford a second query per row.
    """
    from sqlalchemy import func
    channel_cls = ChannelDB if channel_cls is None else channel_cls
    inner = (select(TagDB.value)
             .join(ContentTagDB, ContentTagDB.tag_id == TagDB.id)
             .where(ContentTagDB.channel_key == channel_cls.channel_key, TagDB.type == GENRE)
             .order_by(*_ordering())
             .correlate(channel_cls)
             .subquery())
    return select(func.group_concat(inner.c.value, _SEP)).scalar_subquery().label(label)


def genre_names(value) -> list[str]:
    """Genres from a :func:`genre_column` value."""
    return list(dict.fromkeys(v for v in (value or "").split(_SEP) if v))
