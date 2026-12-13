"""A title's years in queries and stored rows: the conditions and writes behind core/title_years.py."""

from __future__ import annotations

from typing import TYPE_CHECKING

from streamselect.core.title_years import (
    _SHARE_RANGES,
    EPISODES,
    RUNNING,
    combine,
    current_year,
    episode_years,
    name_range,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from sqlalchemy.orm import Session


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
