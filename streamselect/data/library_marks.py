"""What has changed in the library: cheap marks a cache can be keyed on.

Each value is asked on its own, in the form its index answers: together in one
query (and with ``IS 1`` for favourites) they read every channel twice, ~0.5 s per
Discover open; apart they cost a few milliseconds (2026-12-10).
"""

from __future__ import annotations

from sqlalchemy import func

from streamselect.core.database import ChannelDB, UserRatingDB
from streamselect.data.conditions.user_state import favorite, played


def library_marks(session) -> tuple:
    """``(ratings count, last rated, channels, newest added, last played, favourites)``.

    Any change a recommendation depends on moves at least one of these.
    """
    ratings = session.query(func.count(UserRatingDB.channel_id),
                            func.max(UserRatingDB.rated_at)).one()
    return (
        ratings[0], ratings[1],
        session.query(func.count()).select_from(ChannelDB).scalar(),
        session.query(func.max(ChannelDB.detected_added)).scalar(),
        session.query(func.max(ChannelDB.last_played)).filter(played(ChannelDB)).scalar(),
        session.query(func.count(ChannelDB.id)).filter(favorite(ChannelDB)).scalar(),
    )
