"""The stored profile (``ProfileDB``, one row per preference key): the reads and
writes behind ``core/profile_store.py``, which owns the binding, the writer
thread and the error policy.
"""

from __future__ import annotations

from typing import Any

from streamselect.core.database import ProfileDB


def read_all(db) -> dict[str, Any]:
    """Every stored key and its value; a key stored as None is returned as None."""
    with db.session_scope(commit=False) as session:
        return {row.key: row.value for row in session.query(ProfileDB).all()}


def write(db, values: dict[str, Any]) -> None:
    """UPSERT *values*. Gated: the writer thread holds the background write gate,
    and the gate lets the main thread (startup ``attach``) straight through."""
    with db.session_scope(background=True) as session:
        for key, value in values.items():
            row = session.get(ProfileDB, key)
            if row is None:
                session.add(ProfileDB(key=key, value=value))
            else:
                row.value = value


def delete(db, keys) -> None:
    """DELETE *keys*' rows."""
    with db.session_scope(background=True) as session:
        for key in keys:
            row = session.get(ProfileDB, key)
            if row is not None:
                session.delete(row)
