"""The library's own shape: what is in it, sport by sport and by what is left over."""

from __future__ import annotations

from streamselect.core import library_breakdown as lb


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
