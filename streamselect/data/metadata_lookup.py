"""What a metadata provider needs to know about one channel before it looks it up.

One read for the three providers that start from the stored row (the provider's
own ``raw_data``, TMDb, OMDb). Each returns BEFORE any network call, so no
session is held across one.
"""

from __future__ import annotations

from types import SimpleNamespace

from streamselect.core.database import ChannelDB, MetadataDB


def lookup_fields(db, channel_id: str) -> "SimpleNamespace | None":
    """The channel's identity fields as plain data, or None when it is gone.

    Attributes: ``name``, ``detected_title``, ``detected_year``,
    ``detected_tmdb_id``, ``media_type``, ``logo_url``, ``raw_data`` and
    ``imdb_id`` (from its cached metadata row, else None).
    """
    with db.session_scope(commit=False) as session:
        channel = session.get(ChannelDB, channel_id)
        if channel is None:
            return None
        imdb_id = None
        if channel.metadata_id:
            meta = session.get(MetadataDB, channel.metadata_id)
            if meta is not None and meta.imdb_id:
                imdb_id = meta.imdb_id
        return SimpleNamespace(
            name=channel.name, detected_title=channel.detected_title,
            detected_year=channel.detected_year, detected_tmdb_id=channel.detected_tmdb_id,
            media_type=channel.media_type, logo_url=channel.logo_url,
            raw_data=channel.raw_data, imdb_id=imdb_id)
