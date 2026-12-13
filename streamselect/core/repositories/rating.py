"""The user's like (+1) / dislike (-1) per channel: a field of its user state."""

from datetime import datetime
from typing import Optional

from loguru import logger
from sqlalchemy.orm import Session

from streamselect.core.database import ChannelDB
from streamselect.core.user_state import UserChannelStateDB
from streamselect.data.conditions.user_state import ratings_map


class RatingRepository:
    """Like/dislike on ``user_channel_state`` — one per channel_id, setting replaces."""

    def __init__(self, session: Session):
        self.session = session

    def get(self, channel_id: str) -> Optional[int]:
        """Return +1, -1, or None if unrated."""
        state = self.session.get(UserChannelStateDB, channel_id)
        return state.user_rating if state else None

    def set(self, channel_id: str, rating: int) -> None:
        """Set a rating (+1 or -1). A channel with no row and no state is skipped."""
        now = datetime.utcnow()
        state = self.session.get(UserChannelStateDB, channel_id)
        if state is not None:
            state.user_rating, state.rated_at = rating, now
            return
        channel = self.session.get(ChannelDB, channel_id)
        if channel is None:
            logger.debug("rating: no channel {} to rate", channel_id)
            return
        channel.user_rating, channel.rated_at = rating, now

    def clear(self, channel_id: str) -> None:
        """Remove the rating if there is one."""
        state = self.session.get(UserChannelStateDB, channel_id)
        if state is not None:
            state.user_rating = state.rated_at = None

    def get_all_map(self) -> dict[str, int]:
        """``{channel_id: +1/-1}`` for every rated channel; unrated ones are absent."""
        return ratings_map(self.session)
