"""Explore's reads: the ordered seed ids, their rows, and each title's similars.

Each method opens its own read session and returns plain data
(``TrailRowDTO`` lists, id lists, genre names). The row shaping lives in
``streamselect/data/explore_rows.py``.
"""

from __future__ import annotations

from streamselect.data import explore_rows as rows
from streamselect.data.explore_rows import EXPLORE_SEED_LIMIT


class ExploreArea:
    def __init__(self, db) -> None:
        self._db = db

    # Column-0 ids, one per Explore entry point.
    def history_ids(self, *, limit: int = EXPLORE_SEED_LIMIT, adult_mode: str = "all",
                    min_seconds: int = 0) -> list[str]:
        with self._db.session_scope(commit=False) as session:
            return rows.load_history_ids(
                session, limit=limit, adult_mode=adult_mode, min_seconds=min_seconds)

    def favorite_ids(self, *, limit: int = EXPLORE_SEED_LIMIT, adult_mode: str = "all") -> list[str]:
        with self._db.session_scope(commit=False) as session:
            return rows.load_favorite_ids(session, limit=limit, adult_mode=adult_mode)

    def queue_ids(self, *, limit: int = EXPLORE_SEED_LIMIT) -> list[str]:
        with self._db.session_scope(commit=False) as session:
            return rows.load_queue_ids(session, limit=limit)

    def recommended_ids(self, config) -> list[str]:
        with self._db.session_scope(commit=False) as session:
            return rows.load_recommended_ids(session, config)

    # Column-0 rows: the seed loaders a view picks between.
    def seed_rows(self, ids: list[str]) -> list:
        with self._db.session_scope(commit=False) as session:
            return rows.load_seed_rows(session, ids)

    def engaged_seed_rows(self, ids: list[str] | None = None) -> list:
        with self._db.session_scope(commit=False) as session:
            return rows.load_engaged_seed_rows(session, ids)

    def history_seed_rows(self, ids: list[str] | None = None) -> list:
        """Rows for *ids*, or for the recent history itself when *ids* is None."""
        with self._db.session_scope(commit=False) as session:
            return rows.load_history_seed_rows(session, ids)

    # Drilled columns and the detail strip.
    def similar_rows(self, parent_id: str, *, config=None, limit: int = 20) -> list:
        """Similars of *parent_id*, without titles on hidden (inactive or expired) sources."""
        from streamselect.core.repositories import RepositoryFactory

        with self._db.session_scope(commit=False) as session:
            hidden = set(RepositoryFactory(session).providers.get_hidden_provider_ids())
            return rows.load_similar_rows(
                session, parent_id, excluded_provider_ids=hidden, config=config, limit=limit)

    def genres(self, channel_id: str) -> list[str]:
        from streamselect.core.genres import genres_of

        with self._db.session_scope(commit=False) as session:
            return list(genres_of(session, channel_id))
