"""Which title an id stands for today, for choices kept per id (subtitles, audio languages):
sources reuse their ids, and a choice must not follow one to another title."""
from __future__ import annotations

from sqlalchemy import select

from streamselect.core.database import ChannelDB, EpisodeDB


def title_fingerprint(session, content_id: str) -> str | None:
    """The title an id stands for; None when the library no longer has it."""
    channel = session.execute(select(ChannelDB.detected_title, ChannelDB.name)
                              .where(ChannelDB.id == content_id)).first()
    if channel is not None:
        return (channel.detected_title or channel.name or "").casefold()
    episode = session.execute(select(EpisodeDB.series_id, EpisodeDB.season_num, EpisodeDB.episode_num)
                              .where(EpisodeDB.id == content_id)).first()
    return "|".join(str(part) for part in episode) if episode is not None else None
