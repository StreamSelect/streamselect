"""Which of a source's titles a refresh has to read again.

A title's stored fields (``detected_*``, ``content_key``) come from its row and from a
few things outside it: the prefix separators, the user's prefix groups and restricted
words, the source's continent headings, and the app's own parser. Each source keeps a
mark of those (``ProviderDB.titles_read_with``). While it still matches, only new and
changed rows need reading; when it does not, every title is read, as on a first refresh.

The mark is taken off before a refresh stores anything and put back once its titles are
read, so a refresh that stopped in between leaves none, and the next one reads them all.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any, Collection, NamedTuple

from sqlalchemy import update

from streamselect import __version__
from streamselect.core.database import ChannelDB, MetadataDB, ProviderDB
from streamselect.core.db_lock import retry_on_lock
from streamselect.data.category_headings import headings_by_provider


class ReadingMark(NamedTuple):
    """What a source's titles were last read with, and when."""

    inputs: str
    at: datetime


def reading_inputs(session, provider_id: str, separators, config) -> str:
    """Everything outside a row that its stored title fields depend on, as one short text."""
    headings = headings_by_provider(session, provider_id).get(provider_id, frozenset())
    text = json.dumps([
        __version__, list(separators or ()), sorted(headings), config.filter_language_groups,
        config.filter_quality_groups, config.filter_platform_groups, config.filter_regional_groups,
        list(config.restricted_keywords or ()),
    ], sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def take_mark(session, provider_id: str) -> ReadingMark | None:
    """The source's mark, taken off it and committed; None when it has none."""
    stored = session.query(ProviderDB.titles_read_with).filter(ProviderDB.id == provider_id).scalar()
    if not stored:
        return None
    _write(session, provider_id, None)
    inputs, _sep, at = stored.partition("@")
    return ReadingMark(inputs, datetime.fromisoformat(at))


def put_mark(session, provider_id: str, mark: ReadingMark) -> None:
    """Every title the source has is read, with *mark*'s inputs."""
    _write(session, provider_id, f"{mark.inputs}@{mark.at.isoformat()}")


def _write(session, provider_id: str, value: str | None) -> None:
    def write() -> None:
        session.execute(update(ProviderDB).where(ProviderDB.id == provider_id)
                        .values(titles_read_with=value, updated_at=ProviderDB.updated_at))
        session.commit()
    retry_on_lock("titles read mark", write, before_retry=session.rollback)


def titles_to_read(session, provider_id: str, stored: Collection[str], since: datetime) -> list[str]:
    """The *stored* (new or changed) rows, and those whose fetched details gave them a
    year after *since*: a title with no year in its name takes the details' year."""
    dated: Any = (session.query(ChannelDB.id).join(MetadataDB, ChannelDB.metadata_id == MetadataDB.id)
                  .filter(ChannelDB.provider_id == provider_id, MetadataDB.year.isnot(None),
                          MetadataDB.fetched_at >= since))
    return sorted({*stored, *(cid for (cid,) in dated)})
