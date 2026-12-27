"""What every area of the data layer that only opens read sessions has in common."""

from __future__ import annotations

from streamselect.core.repositories import RepositoryFactory


class Area:
    """Holds the database. Each question opens, and closes, its own session."""

    def __init__(self, db) -> None:
        self._db = db

    def _read(self, ask):
        """``ask(repositories)`` in a read session."""
        with self._db.session_scope(commit=False) as session:
            return ask(RepositoryFactory(session))

    def _read_session(self, ask, *args, **kwargs):
        """``ask(session, …)`` in a read session, for the queries that live outside a repository."""
        with self._db.session_scope(commit=False) as session:
            return ask(session, *args, **kwargs)
