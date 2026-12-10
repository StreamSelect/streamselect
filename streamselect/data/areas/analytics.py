"""A source's Analytics tab: what it carries, how it is watched, how it behaves.

Each method opens its own read session and returns the repositories' DTOs.
"""

from __future__ import annotations

from streamselect.core.repositories import RepositoryFactory


class AnalyticsArea:
    def __init__(self, db) -> None:
        self._db = db

    def _read(self, fn):
        with self._db.session_scope(commit=False) as session:
            return fn(RepositoryFactory(session))

    def title_overlap(self):
        """Titles each source shares with the others, across every source."""
        return self._read(lambda r: r.analytics.title_overlap())

    def viewing(self, provider_id: str):
        return self._read(lambda r: r.analytics.viewing(provider_id))

    def playback(self, provider_id: str):
        return self._read(lambda r: r.playback_events.summary(provider_id))

    def connections(self, provider_id: str):
        return self._read(lambda r: r.playback_events.connections(provider_id))

    def catalogue(self, provider_id: str):
        """``(guide coverage, account expiry date, catalogue mix)`` for one source."""
        return self._read(lambda r: (r.analytics.guide_coverage(provider_id),
                                     r.providers.get_by_id(provider_id).account_exp_date,
                                     r.analytics.catalogue_mix(provider_id)))

    def server_addresses(self, provider_id: str):
        return self._read(lambda r: r.analytics.server_addresses(provider_id))

    def unrecognized_prefixes(self, provider_id: str):
        return self._read(lambda r: r.analytics.unrecognized_prefixes(provider_id))

    def title_channel_ids(self, provider_id: str, key: str):
        return self._read(lambda r: r.analytics.title_channel_ids(provider_id, key))

    def region_channel_ids(self, provider_id: str, code: str):
        return self._read(lambda r: r.analytics.region_channel_ids(provider_id, code))
