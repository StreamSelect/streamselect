"""Channels that are another copy of the one a source's guide is listed for.

A source sends one set of listings for a station and gives its id to every copy: HD, FHD,
SD. The programmes are stored for each copy, so whatever reads a channel's guide finds it.
This table says which channels are such copies, so what counts programmes or announces one
does so once.

The id alone does not prove two channels are the same: a source also puts it on a sister
channel or another country's edition. A copy whose name or country differs is *unsure*:
stored only when the user asks for those (``Config.epg_unsure_guides``), marked in the
guide, and never used for alerts or for finding games. ``data/epg_matching.guide_links``
decides which is which.
"""

from __future__ import annotations

from sqlalchemy import Boolean, Column, String, or_, select

from streamselect.core.db_base import Base


class GuideCopyDB(Base):
    __tablename__ = "guide_copies"

    provider_id = Column(String, primary_key=True)      # whose guide it is
    channel_id = Column(String, primary_key=True)       # the copy
    listed_as = Column(String, nullable=False, default="")  # the guide's own name for the station
    unsure = Column(Boolean, nullable=False, default=False)


def _not_among(channel_id, copies):
    return or_(channel_id.is_(None), channel_id.not_in(copies))


def once_each(channel_id):
    """The condition leaving out copies: each programme then counts once."""
    return _not_among(channel_id, select(GuideCopyDB.channel_id))


def sure(channel_id):
    """The condition leaving out channels the guide may not be meant for."""
    return _not_among(channel_id, select(GuideCopyDB.channel_id).where(GuideCopyDB.unsure))
