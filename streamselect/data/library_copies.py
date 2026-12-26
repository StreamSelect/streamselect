"""Library breakdown ▸ Copies: how many of the listings are the same title again.

Two listings are copies when they share a ``content_key`` (docs/CONTENT_IDENTITY.md):
a TMDb number, else a normalised name and year. Episodes a source lists as movies
share their show's key without being copies, so they are counted apart (LB-Q7).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import and_, func, select

from streamselect.core.database import ChannelDB
from streamselect.data.conditions.identity import title_key_expr
from streamselect.data.library_facets import on_enabled_sources

#: (fewest, most, words) copies per band; None is no upper end.
BANDS: tuple[tuple[int, Optional[int], str], ...] = (
    (1, 1, "1 copy"), (2, 2, "2 copies"), (3, 4, "3–4"), (5, 9, "5–9"), (10, 19, "10–19"), (20, None, "20 or more"))
MEDIA = ("movie", "series", "live")
_TMDB = "tmdb:"


@dataclass(frozen=True)
class CopiedTitle:
    key: str
    media_type: str
    name: str
    copies: int
    by_number: bool          # matched by its TMDb number, not its name and year


@dataclass(frozen=True)
class Band:
    words: str
    fewest: int
    most: Optional[int]
    titles: dict             # media type -> different titles
    listings: int


@dataclass(frozen=True)
class Copies:
    listings: int
    titles: int
    by_number: int           # listings whose key is a TMDb number
    bands: tuple[Band, ...]
    #: media type -> its most copied titles, most first.
    most_copied: dict
    #: media type -> how many titles have copies at all.
    with_copies: dict
    #: (key, show, episodes), most first.
    episodes: tuple[tuple[str, str, int], ...]
    episode_count: int


def _key():
    return title_key_expr(ChannelDB.content_key, ChannelDB.id)


def _is_episode():
    return and_(ChannelDB.media_type == "movie", func.coalesce(ChannelDB.detected_episode, "") != "")


def _names(session, keys, episodes: bool) -> dict:
    """(key, media type) -> the name most of its listings use."""
    title = func.coalesce(ChannelDB.detected_title, ChannelDB.name)
    where = _is_episode() if episodes else ~_is_episode()
    seen: dict[tuple, Counter] = defaultdict(Counter)
    for key, media, name, n in session.execute(
            on_enabled_sources(session, select(_key(), ChannelDB.media_type, title, func.count()))
            .where(_key().in_(list(keys)), where).group_by(_key(), ChannelDB.media_type, title)):
        seen[key, media][name] += n
    return {k: min(c, key=lambda name: (-c[name], len(name), name)) for k, c in seen.items()}


def copies(session, shown: int) -> Copies:
    """The Copies tab, with the *shown* most copied titles of each media type."""
    groups = session.execute(on_enabled_sources(session, select(_key(), ChannelDB.media_type, func.count()))
                             .where(~_is_episode()).group_by(_key(), ChannelDB.media_type)).all()
    bands = []
    for fewest, most, words in BANDS:
        inside = [(m, n) for _, m, n in groups if n >= fewest and (most is None or n <= most)]
        bands.append(Band(words, fewest, most, dict(Counter(m for m, _ in inside)), sum(n for _, n in inside)))
    copied = {m: sorted((g for g in groups if g[1] == m and g[2] > 1), key=lambda g: (-g[2], g[0])) for m in MEDIA}
    names = _names(session, {g[0] for m in MEDIA for g in copied[m][:shown]}, episodes=False)
    shows = session.execute(on_enabled_sources(session, select(_key(), func.count())).where(_is_episode())
                            .group_by(_key()).order_by(func.count().desc(), _key())).all()
    show_names = _names(session, {key for key, _ in shows}, episodes=True)
    return Copies(
        sum(n for *_, n in groups), len(groups), sum(n for key, _, n in groups if key.startswith(_TMDB)),
        tuple(bands),
        {m: tuple(CopiedTitle(key, m, names.get((key, m), key), n, key.startswith(_TMDB))
                  for key, _, n in copied[m][:shown]) for m in MEDIA},
        {m: len(copied[m]) for m in MEDIA},
        tuple((key, show_names.get((key, "movie"), key), n) for key, n in shows), sum(n for _, n in shows))


def copy_ids(session, *, media: Optional[str] = None, fewest: int = 1, most: Optional[int] = None,
             key: Optional[str] = None, by_number: Optional[bool] = None, episodes: bool = False) -> list[str]:
    """The listings behind one clicked count: a title (*key*), a band, or a way of matching."""
    query = on_enabled_sources(session, select(ChannelDB.id)).where(_is_episode() if episodes else ~_is_episode())
    if media is not None:
        query = query.where(ChannelDB.media_type == media)
    if key is not None:
        query = query.where(_key() == key)
    if by_number is not None:
        matched = _key().like(_TMDB + "%")
        query = query.where(matched if by_number else ~matched)
    if fewest > 1 or most is not None:
        size = func.count()
        same = on_enabled_sources(session, select(_key())).where(~_is_episode())
        if media is not None:
            same = same.where(ChannelDB.media_type == media)
        same = same.group_by(_key(), ChannelDB.media_type).having(size >= fewest)
        query = query.where(_key().in_(same if most is None else same.having(size <= most)))
    return list(session.execute(query).scalars())
