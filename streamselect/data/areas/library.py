"""The library's own shape: what is in it, sport by sport and by what is left over."""

from __future__ import annotations

from streamselect.core import library_breakdown as lb
from streamselect.core.repositories import RepositoryFactory


class LibraryArea:
    def __init__(self, db) -> None:
        self._db = db

    def sports_breakdown(self):
        with self._db.session_scope(commit=False) as session:
            return lb.sports_breakdown(session)

    def catch_all(self):
        with self._db.session_scope(commit=False) as session:
            return lb.catch_all(session)

    def channel_ids(self, **where) -> list:
        with self._db.session_scope(commit=False) as session:
            return lb.channel_ids(session, **where)

    def _visible(self, fn):
        """Run ``fn(channels repository, hidden source ids)`` in one read session."""
        with self._db.session_scope(commit=False) as session:
            repos = RepositoryFactory(session)
            return fn(repos.channels, set(repos.providers.get_hidden_provider_ids()))

    def tmdb_funnel(self):
        """How the movies and series on visible sources got (or missed) a TMDb id."""
        return self._visible(lambda channels, hidden: channels.tmdb_enrichment_funnel(hidden))

    def missing_tmdb_by_source(self) -> list:
        """Titles still without a TMDb id, per visible source."""
        return self._visible(lambda channels, hidden: channels.missing_tmdb_by_source(hidden))

    def reconnect_candidates(self) -> list:
        """Engaged titles left on a hidden source, each with its best live match."""
        return self._visible(lambda channels, hidden: channels.get_reconnect_candidates(hidden))
