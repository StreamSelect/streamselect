"""Global Exclusions: what each exclusion would hide, and re-reading prefixes.

Counts come from ``data/exclusion_counts.py``; each method opens its own session.
"""

from __future__ import annotations

from streamselect.core.repositories import RepositoryFactory
from streamselect.data import exclusion_counts as counts


class ExclusionsArea:
    def __init__(self, db) -> None:
        self._db = db

    def _read(self, fn):
        with self._db.session_scope(commit=False) as session:
            return fn(session)

    def prefix_counts(self, excluded_user_categories=None) -> tuple[list, set]:
        """``([(prefix, channels)], {region-only tokens})`` (``prefix_counts``)."""
        return self._read(lambda s: counts.prefix_counts(s, excluded_user_categories))

    def tag_counts(self, tag_type: str, *, by_title: bool = False, values=None) -> list:
        """``[(value, count)]`` for one tag type, largest first (``tag_counts``)."""
        return self._read(lambda s: counts.tag_counts(s, tag_type, by_title=by_title,
                                                      values=values))

    def collection_counts(self, pairs) -> list:
        """``(provider_id, value, source name, channels)`` per excluded collection."""
        return self._read(lambda s: counts.collection_counts(s, pairs))

    def keyword_counts(self, keywords) -> dict:
        """``{keyword: channels it matches}`` (``count_keyword_matches``)."""
        return self._read(lambda s: RepositoryFactory(s).channels.count_keyword_matches(keywords))

    def next_refresh_times(self, now) -> list:
        """``(source name, when)`` for each active source's next scheduled refresh."""
        from streamselect.data.tag_exclusions import next_refresh_times
        return self._read(lambda s: next_refresh_times(s, now))

    def rescan_prefixes(self, separators, config) -> int:
        """Re-derive every channel's stored name fields with these separators and settings;
        how many changed (``update_detected_prefixes``)."""
        with self._db.session_scope() as session:
            return RepositoryFactory(session).channels.update_detected_prefixes(
                separators=separators, config=config)
