"""Library breakdown: what each genre, language, region, kind and format tag covers,
what decided it, and which collections hold what nothing decided.

Design "Library Breakdown", LB-Q1-Q10 (owner, 2026-12-26). Every figure is read from
the tags ingestion stored (``content_tags`` and the feeders on each link); nothing is
worked out again here. Like the Sports tab, only enabled sources count.

A link several feeders agree on counts under the strongest one (LB-Q2,
:data:`EVIDENCE`), so the shares of a row add up.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import Text, case, func, or_, select, type_coerce

from streamselect.core.content_labels import content_type_display, genre_display
from streamselect.core.database import ChannelDB, ContentTagDB, TagDB
from streamselect.core.region_codes import REGION_FULL_NAMES
from streamselect.core.repositories.provider import ProviderRepository
from streamselect.core.tag_source import decode_feeders

#: What decided a tag, strongest first: (key, words shown, the feeders it covers).
MEASURED, INFO, YOU, NAME, COLLECTION, HEADING, GUESS, OTHER = (
    "measured", "info", "you", "name", "collection", "heading", "guess", "other")
EVIDENCE: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (YOU, "you", ("user",)),
    (MEASURED, "measured from the stream", ("played_tracks", "provider_probe", "provider_detail")),
    (INFO, "title information", ("tmdb", "metadata", "genre", "metadata_credits")),
    (NAME, "its name", ("name_parse", "audio_annotation", "name_cast", "name_ai_marker")),
    (COLLECTION, "its collection", ("provider_category",)),
    (HEADING, "a heading above it", ("header",)),
    (GUESS, "guessed from its region", ("region_inference",)),
    (OTHER, "not recorded", ()),
)
EVIDENCE_WORDS = {key: words for key, words, _ in EVIDENCE}
_RANK = {feeder: i for i, (_, _, feeders) in enumerate(EVIDENCE) for feeder in feeders}
#: The media types a genre describes; None is every channel.
TITLES = ("movie", "series")
LIVE = ("live",)


@dataclass(frozen=True)
class FacetRow:
    value: str
    label: str
    channels: int
    #: (evidence key, channels), most first.
    decided_by: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class Facet:
    kind: str                       # the tag type
    total: int                      # the channels it could describe
    rows: tuple[FacetRow, ...]      # most channels first
    #: evidence key -> channels, each counted once under its strongest tag.
    decided: dict
    missing: int                    # channels with no tag of this kind


def display(kind: str, value: str) -> str:
    """A tag value as the breakdown writes it."""
    if kind == "region":
        return REGION_FULL_NAMES.get(value, value)
    if kind == "content_type":
        return "Pay-per-view" if value == "ppv" else content_type_display(value)
    return genre_display(value) if kind == "genre" else value


def on_enabled_sources(session, query):
    """*query* over ``ChannelDB``, without the disabled and expired sources."""
    hidden = list(ProviderRepository(session).get_hidden_provider_ids())
    return query.where(ChannelDB.provider_id.not_in(hidden)) if hidden else query


def _channels(session, media, *columns):
    query = on_enabled_sources(session, select(*columns))
    return query.where(ChannelDB.media_type.in_(media)) if media else query


def _rank(stored) -> int:
    return min((_RANK.get(f, len(EVIDENCE) - 1) for f in decode_feeders(stored) or ()), default=len(EVIDENCE) - 1)


def _best_per_channel(session, kind: str, media):
    """SELECT channel_key, the rank of the strongest evidence among its *kind* tags."""
    stored = type_coerce(ContentTagDB.feeders, Text)
    tags = select(TagDB.id).where(TagDB.type == kind)
    seen = session.execute(select(stored).where(ContentTagDB.tag_id.in_(tags)).distinct()).scalars().all()
    ranks = {value: _rank(value) for value in seen if value is not None}
    last = len(EVIDENCE) - 1
    rank = case(ranks, value=stored, else_=last) if ranks else func.coalesce(None, last)
    return (select(ContentTagDB.channel_key, func.min(rank).label("rank"))
            .where(ContentTagDB.tag_id.in_(tags),
                   ContentTagDB.channel_key.in_(_channels(session, media, ChannelDB.channel_key)))
            .group_by(ContentTagDB.channel_key))


def facet(session, kind: str, media: Optional[tuple[str, ...]] = None) -> Facet:
    """Every value of one tag type: its channels and what decided them."""
    keys = _channels(session, media, ChannelDB.channel_key)
    total = session.execute(select(func.count()).select_from(keys.subquery())).scalar() or 0
    stored = type_coerce(ContentTagDB.feeders, Text)
    per: dict[str, Counter] = defaultdict(Counter)
    for value, feeders, n in session.execute(
            select(TagDB.value, stored, func.count()).join(ContentTagDB, ContentTagDB.tag_id == TagDB.id)
            .where(TagDB.type == kind, ContentTagDB.channel_key.in_(keys)).group_by(TagDB.id, stored)):
        per[value][EVIDENCE[_rank(feeders)][0]] += n
    rows = tuple(FacetRow(value, display(kind, value), sum(c.values()), tuple(c.most_common()))
                 for value, c in sorted(per.items(), key=lambda kv: (-sum(kv[1].values()), kv[0])))
    best = _best_per_channel(session, kind, media).subquery()
    decided = {EVIDENCE[rank][0]: n for rank, n in session.execute(
        select(best.c.rank, func.count()).group_by(best.c.rank))}
    return Facet(kind, total, rows, decided, total - sum(decided.values()))


def _tagged(kind: str, value: Optional[str]):
    """SELECT the keys of the channels carrying *value* (None: any value) of *kind*."""
    query = (select(ContentTagDB.channel_key).join(TagDB, TagDB.id == ContentTagDB.tag_id)
             .where(TagDB.type == kind))
    return query if value is None else query.where(TagDB.value == value)


def _group(session, kind: str, value: Optional[str], media, *columns):
    """SELECT *columns* of the channels carrying *value*; value None: with no *kind* tag."""
    query = _channels(session, media, *columns)
    if value is None:
        return query.where(ChannelDB.channel_key.not_in(_tagged(kind, None)))
    return query.where(ChannelDB.channel_key.in_(_tagged(kind, value)))


def collections(session, kind: str, value: Optional[str], media=None) -> tuple[tuple[str, int], ...]:
    """(collection, channels) of one value, or with None of what has no *kind* tag."""
    name = func.coalesce(ChannelDB.category, "")
    return tuple(tuple(row) for row in session.execute(
        _group(session, kind, value, media, name, func.count())
        .group_by(name).order_by(func.count().desc(), name)))


def media_counts(session) -> dict:
    """media type -> channels."""
    return dict(session.execute(_channels(session, None, ChannelDB.media_type, func.count())
                                .group_by(ChannelDB.media_type)).all())


def facet_ids(session, *, kind: Optional[str] = None, value: Optional[str] = None, media=None,
              collection: Optional[str] = None, decided: Optional[tuple[str, ...]] = None) -> list[str]:
    """The channels behind one clicked count.

    A *value* of *kind* (None: what has no such tag), optionally in one *collection*;
    or the channels whose *kind* was *decided* by any of those evidence keys; or, with
    no *kind*, everything of *media*.
    """
    if kind is None:
        query = _channels(session, media, ChannelDB.id)
    elif decided is not None:
        ranks = [i for i, (key, _, _) in enumerate(EVIDENCE) if key in decided]
        best = _best_per_channel(session, kind, media).subquery()
        query = _channels(session, media, ChannelDB.id).where(
            ChannelDB.channel_key.in_(select(best.c.channel_key).where(best.c.rank.in_(ranks))))
    else:
        query = _group(session, kind, value, media, ChannelDB.id)
    if collection is not None:
        query = query.where(ChannelDB.category == collection if collection
                            else or_(ChannelDB.category.is_(None), ChannelDB.category == ""))
    return list(session.execute(query).scalars())
