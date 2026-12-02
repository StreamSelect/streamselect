"""A title's years: first, last, and whether it is still running.

One year was not enough: "House (2004-2012)" belongs to the 2000s AND the 2010s,
and a series still airing belongs to every year up to now. So a title stores
three things (owner, 2026-12-02):

* ``detected_release_year`` — its FIRST year (``content_identity.title_year``);
* ``detected_last_year`` — its LAST year, always filled when the first is
  (a single-year title stores the same year twice);
* ``detected_still_running`` — set when a source says it is still airing; it
  then counts through the current year, so nothing is rewritten each January.

Displayed as "1995", "2004–2012", or "1989–" for a running show. Where the last
year comes from: the episodes' own air dates (fetched when a series is opened,
in the request that already runs then) and a range in the name of any copy of
the title; which wins when they disagree is a setting (``series_years_source``:
episodes by default, the name, or whichever covers more). A series whose latest
episode aired this year is "still running" or "ended with that episode", also a
setting (``series_latest_episode_this_year``).

Every year is checked by the same rule as the first year
(``content_identity._plausible_year``) and nothing else: no decade floor, no
minimum shelf size.
"""
from __future__ import annotations

import re
from datetime import date
from typing import TYPE_CHECKING, Iterable

from streamselect.core.content_identity import _plausible_year

if TYPE_CHECKING:  # pragma: no cover - typing only
    from sqlalchemy.orm import Session

#: Two years written as a range in a name ("1999-2007", "1994–2004").
_RANGE_RE = re.compile(r"(?<!\d)(\d{4})\s*[-–]\s*(\d{4})(?!\d)")

RUNNING, ENDED = "running", "ended"
#: Settings ``series_years_source``: which wins when a series' episode air dates
#: and a year range in its name disagree.
EPISODES, NAME, WIDEST = "episodes", "name", "widest"


def current_year() -> int:
    return date.today().year


def name_range(*texts) -> tuple[int, int] | None:
    """The (first, last) of a year range written in any of *texts*, in order of
    size whatever order it was written in ("(2025-2024)" -> (2024, 2025)).

    A run cannot end in the future, so a "range" reaching past this year is a
    title number beside a year ("|AR| LX 2048 - 2020"), not a span."""
    now = current_year()
    for text in texts:
        for a, b in _RANGE_RE.findall(str(text or "")):
            ya, yb = _plausible_year(a), _plausible_year(b)
            if ya and yb and max(ya, yb) <= now:
                return (min(ya, yb), max(ya, yb))
    return None


def span(first: int | None, last: int | None, running: bool | None,
         now: int | None = None) -> tuple[int, int] | None:
    """The years a title covers, as (first, last); a running title runs to now."""
    if not first:
        return None
    end = max(first, last or first)
    if running:
        end = max(end, now or current_year())
    return (first, end)


def year_label(first: int | None, last: int | None, running: bool | None) -> str:
    """"1995", "2004–2012", or "1989–" (a running show: the dash says ongoing)."""
    if not first:
        return ""
    if running:
        return f"{first}–"
    if last and last != first:
        return f"{first}–{last}"
    return str(first)


def decades(first: int | None, last: int | None, running: bool | None,
            now: int | None = None) -> list[str]:
    """Every decade a title's span touches, as decade tag values ("1990s")."""
    covered = span(first, last, running, now)
    if covered is None:
        return []
    return [f"{d}s" for d in range(covered[0] // 10 * 10, covered[1] // 10 * 10 + 1, 10)]


def year_tags(first: int | None, last: int | None, running: bool | None,
              now: int | None = None) -> list[tuple[str, str]]:
    """A title's ``decade`` and ``year`` tags: every decade and every year its
    span covers. Facts, whatever the display setting: the recipe Decade tile
    shows the decades plus only the single years :func:`single_years` picks."""
    covered = span(first, last, running, now)
    if covered is None:
        return []
    return ([("decade", d) for d in decades(first, last, running, now)]
            + [("year", str(y)) for y in range(covered[0], covered[1] + 1)])


#: Settings ``recipe_single_years``: which years the recipe Decade tile also
#: offers one by one.
THIS_DECADE, LAST_N, NO_YEARS = "decade", "last", "none"


def single_years(mode: str = THIS_DECADE, count: int = 3, now: int | None = None) -> set[int]:
    """The years shown one by one: this decade so far (default), the last
    *count* years, or none."""
    now = now or current_year()
    if mode == NO_YEARS:
        return set()
    if mode == LAST_N:
        return set(range(now - max(0, count) + 1, now + 1))
    return set(range(now // 10 * 10, now + 1))


def episode_years(air_dates: Iterable[str | None]) -> tuple[int, int] | None:
    """(first, last) air year of a series' episodes, or None when none is dated."""
    years = [y for y in (_plausible_year(d) for d in air_dates) if y]
    return (min(years), max(years)) if years else None


def combine(episodes: tuple[int, int] | None, named: tuple[int, int] | None,
            source: str = EPISODES) -> tuple[int, int] | None:
    """Pick a series' (first, last) from its episodes' air dates and a range in
    its name, by Settings: the episodes (default; each episode carries its own
    date), the name, or whichever covers more years."""
    if episodes and named and source == WIDEST:
        return (min(episodes[0], named[0]), max(episodes[1], named[1]))
    if source == NAME:
        return named or episodes
    return episodes or named


def apply_episode_years(session: "Session", provider_id: str, series_source_id: str,
                        mode: str = RUNNING, source: str = EPISODES,
                        now: int | None = None) -> bool:
    """Give an opened series (and every copy of the same title) the span its
    episodes' air dates show.

    Runs right after the series' seasons and episodes are stored, in the same
    session. A latest episode from this year marks the series still running,
    unless *mode* says such a series ended with that episode.

    Returns:
        Whether the series had dated episodes.
    """
    from streamselect.core.database import ChannelDB, EpisodeDB

    dates = [d for (d,) in session.query(EpisodeDB.air_date).filter(
        EpisodeDB.provider_id == provider_id, EpisodeDB.series_id == series_source_id)]
    aired = episode_years(dates)
    if aired is None:
        return False
    channel = (session.query(ChannelDB)
               .filter(ChannelDB.provider_id == provider_id, ChannelDB.source_id == series_source_id,
                       ChannelDB.media_type == "series").first())
    if channel is None:
        return True
    first, last = combine(aired, name_range(channel.detected_year, channel.name), source)
    # "Still running" is about the episodes: the latest one aired this year.
    running = mode == RUNNING and aired[1] >= (now or current_year())
    targets = [channel]
    if channel.content_key:
        targets = session.query(ChannelDB).filter(ChannelDB.content_key == channel.content_key).all()
    for ch in targets:
        ch.detected_release_year, ch.detected_last_year = first, last
        ch.detected_still_running = running
    return True


def ingest_years(raw_data, *, metadata_year=None, name_year=None, name=None,
                 known_last: int | None = None, media_type: str | None = None,
                 ) -> tuple[int | None, int | None]:
    """(first, last) for a channel at ingestion: ``content_identity.title_year``
    for the first; the last from a range in the name, else the first. A last
    year already known (from episode air dates, applied when the series was
    opened) is kept when it is later. A LIVE channel has none: it is not a
    title, and the dates in event names are schedule times (one source writes a
    placeholder "(2098-12-31 08:00)" on its empty slots)."""
    from streamselect.core.content_identity import title_year
    if media_type == "live":
        return (None, None)
    first = title_year(raw_data, metadata_year=metadata_year, name_year=name_year, name=name)
    if first is None:
        return (None, None)
    named = name_range(name_year, name)
    last = max(first, named[1] if named else first)
    if known_last and last < known_last <= current_year():   # episodes never air in the future
        last = known_last
    return (first, last)


#: A range one copy of a title knows (its name says "1994–2004") reaches every
#: copy with the same first year: they are the same title (content_key).
_SHARE_RANGES = (
    "UPDATE channels SET detected_last_year = ("
    "  SELECT MAX(c2.detected_last_year) FROM channels c2"
    "  WHERE c2.content_key = channels.content_key"
    "    AND c2.detected_release_year = channels.detected_release_year) "
    "WHERE content_key IN (SELECT content_key FROM channels"
    "                      WHERE detected_last_year > detected_release_year) "
    "  AND detected_release_year IS NOT NULL"
)


def share_ranges_among_copies(session: "Session") -> int:
    """Give every copy of a title the widest last year any copy knows; returns rows touched."""
    from sqlalchemy import text
    return session.execute(text(_SHARE_RANGES)).rowcount or 0


def span_text_column(channel_cls):
    """SQL: a channel's span as "first-last" text (a running title ends this
    year), for the tag feeders that take a year string, so decade tags cover
    every decade the title spans."""
    from sqlalchemy import String, cast, literal
    return (cast(channel_cls.detected_release_year, String) + literal("-")
            + cast(last_year_column(channel_cls), String))


def last_year_column(channel_cls):
    """SQL: a channel's effective last year (this year while still running)."""
    from sqlalchemy import Integer, case, func, literal
    return case((channel_cls.detected_still_running.is_(True), literal(current_year(), Integer)),
                else_=func.coalesce(channel_cls.detected_last_year, channel_cls.detected_release_year))


def overlaps(channel_cls, start: int, end: int):
    """SQL: the channel's span shares at least one year with ``start..end``."""
    from sqlalchemy import and_
    return and_(channel_cls.detected_release_year <= end, last_year_column(channel_cls) >= start)
