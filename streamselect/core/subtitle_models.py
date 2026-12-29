"""The subtitles picked for a title (``core/subtitle_search.py`` finds them)."""

from datetime import datetime

from sqlalchemy import Column, DateTime, Integer, String

from streamselect.core.db_base import Base


class SubtitleChoiceDB(Base):
    """One pick, for one copy of a movie (its channel id) or one episode (its episode id).

    ``fingerprint`` says which title it was picked for: sources reuse their ids, and a
    pick must not follow the id to another film. A pick whose title is gone or changed is
    dropped when the picks are next read (``SubtitlesArea.chosen``), which is also what
    clears them after a source is deleted.
    """
    __tablename__ = "subtitle_choices"

    content_id  = Column(String, primary_key=True)
    fingerprint = Column(String, nullable=False)
    language    = Column(String, nullable=False)
    label       = Column(String, nullable=False, default="")
    source      = Column(String, nullable=False, default="")
    url         = Column(String, nullable=False)
    path        = Column(String, nullable=False)
    delay_ms    = Column(Integer, nullable=False, default=0)   # shown this much later
    chosen_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
