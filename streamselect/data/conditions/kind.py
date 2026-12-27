"""What kind of thing a channel row is, said once: tests/test_one_way_to_ask.py keeps the
lists of kinds out of the queries themselves."""

from __future__ import annotations

from streamselect.core.database import ChannelDB

#: Titles you watch from the start: what is rated, enriched, recommended and put on shelves.
TITLES = ("movie", "series")
#: Every kind the library lists.
LISTED = (*TITLES, "live")


def is_title(model=ChannelDB):
    """A movie or a series."""
    return model.media_type.in_(TITLES)


def is_listed(model=ChannelDB):
    """A movie, a series or a live channel."""
    return model.media_type.in_(LISTED)
