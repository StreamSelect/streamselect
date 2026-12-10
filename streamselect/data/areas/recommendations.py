"""Recommendations: the user's taste, as the scoring engine reads it."""

from __future__ import annotations

from streamselect.core import preference_engine


class RecommendationsArea:
    def __init__(self, db) -> None:
        self._db = db

    def taste_weights(self, settings):
        """The taste weights (plain data), or None while there is no taste signal yet."""
        with self._db.session_scope(commit=False) as session:
            weights = preference_engine.compute_weights(session, settings=settings)
        return None if weights.is_empty() else weights
