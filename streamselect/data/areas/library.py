"""The library's own shape: what is in it, sport by sport and by what is left over."""

from __future__ import annotations

from streamselect.data import library_breakdown as lb
from streamselect.data import library_copies, library_exclusions, library_facets, library_labels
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

    def _read(self, fn, *args, **kwargs):
        with self._db.session_scope(commit=False) as session:
            return fn(session, *args, **kwargs)

    def facet(self, kind: str, media=None):
        """One tag type: every value, its channels, and what decided them."""
        return self._read(library_facets.facet, kind, media)

    def facet_collections(self, kind: str, value=None, media=None) -> tuple:
        """The collections one value sits in; value None: what has no such tag."""
        return self._read(library_facets.collections, kind, value, media)

    def facet_ids(self, **where) -> list:
        return self._read(library_facets.facet_ids, **where)

    def media_counts(self) -> dict:
        return self._read(library_facets.media_counts)

    def copies(self, shown: int):
        return self._read(library_copies.copies, shown)

    def copy_ids(self, **where) -> list:
        return self._read(library_copies.copy_ids, **where)

    def quality_labels(self) -> tuple:
        """Per source: how many quality labels match what played."""
        return self._read(library_labels.quality_labels)

    def quality_label_ids(self, **where) -> list:
        return self._read(library_labels.quality_label_ids, **where)

    def exclusions(self, config):
        """What each exclusion rule that is on hides."""
        return self._read(library_exclusions.exclusions, config)

    def exclusion_parts(self, config, key: str):
        """What one exclusion rule is made of."""
        return self._read(library_exclusions.rule_parts, config, key)

    def exclusion_ids(self, *, config, **where) -> list:
        return self._read(library_exclusions.exclusion_ids, config, **where)

    def adopt_sibling_tmdb_ids(self) -> int:
        """Let an idless movie or series take the TMDb id a same-title sibling has
        (``propagate_tmdb_from_title_siblings``); how many adopted one."""
        with self._db.session_scope() as session:
            return RepositoryFactory(session).channels.propagate_tmdb_from_title_siblings()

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
