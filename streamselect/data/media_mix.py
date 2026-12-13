"""How much you watch films against series: the reads behind core/media_mix.py."""

from __future__ import annotations

from loguru import logger

from streamselect.core.media_mix import (
    _MEDIA_TYPES,
    MEDIA_MIX_AUTOMATIC,
    clamp_share,
    damped_media_share,
    format_media_share,
)
from streamselect.data.conditions.user_state import favorite, played


def media_engagement_counts(session) -> tuple[int, int]:
    """Count positive engagement signals per media type.

    A "positive signal" is any of: an explicit like, a favorite, a Watch Queue
    entry, or a play (``last_played``).  Signals are summed, not de-duplicated —
    an item the user liked *and* queued *and* watched is three signals, which is
    exactly the strength of preference the mix should reflect.

    Args:
        session: Open SQLAlchemy session.

    Returns:
        ``(movie_count, series_count)``.
    """
    from sqlalchemy import func

    from streamselect.core.database import ChannelDB, UserRatingDB, WatchQueueDB

    counts: dict[str, int] = dict.fromkeys(_MEDIA_TYPES, 0)

    def _tally(rows) -> None:
        for media_type, n in rows:
            if media_type in counts:
                counts[media_type] += int(n or 0)

    def _base():
        return (
            session.query(ChannelDB.media_type, func.count(ChannelDB.id))
            .filter(ChannelDB.media_type.in_(_MEDIA_TYPES))
        )

    _tally(
        _base().filter(favorite(ChannelDB))
        .group_by(ChannelDB.media_type).all()
    )
    _tally(
        _base().filter(played(ChannelDB))
        .group_by(ChannelDB.media_type).all()
    )
    _tally(
        _base().join(UserRatingDB, UserRatingDB.channel_id == ChannelDB.id)
        .filter(UserRatingDB.rating > 0)
        .group_by(ChannelDB.media_type).all()
    )
    _tally(
        _base().join(WatchQueueDB, WatchQueueDB.channel_id == ChannelDB.id)
        .group_by(ChannelDB.media_type).all()
    )
    return counts["movie"], counts["series"]


def resolve_media_share(session, media_mix) -> float | None:
    """Resolve a media-mix spec to a movie share, or ``None`` for "don't mix".

    Args:
        session: Open SQLAlchemy session (only read for the automatic spec).
        media_mix: ``None`` (no mixing — rank order stands), the string
            ``MEDIA_MIX_AUTOMATIC``, or a float movie share in 0.0–1.0.

    Returns:
        The movie share to use, or ``None`` when no mixing should be applied.
    """
    if media_mix is None:
        return None
    if isinstance(media_mix, str):
        if media_mix.strip().lower() != MEDIA_MIX_AUTOMATIC:
            logger.warning(f"Unknown media_mix spec {media_mix!r} — leaving the mix unchanged")
            return None
        movies, series = media_engagement_counts(session)
        share = damped_media_share(movies, series)
        logger.debug(
            f"Automatic media mix: {movies} movie / {series} series signals → "
            f"{format_media_share(share)}"
        )
        return share
    try:
        return clamp_share(float(media_mix))
    except (TypeError, ValueError):
        logger.warning(f"Invalid media_mix value {media_mix!r} — leaving the mix unchanged")
        return None
