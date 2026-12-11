"""The user's sources as the app schedules and checks them: which are active,
when each last refreshed, and what a new one brought in.

Each method opens its own session and returns plain data.
"""

from __future__ import annotations

from datetime import datetime

from streamselect.core.repositories import RepositoryFactory


class SourcesArea:
    def __init__(self, db) -> None:
        self._db = db

    def _read(self, fn):
        with self._db.session_scope(commit=False) as session:
            return fn(RepositoryFactory(session))

    def active(self) -> list:
        """Every active source as the plain ``Provider`` model."""
        return self._read(lambda r: [r.providers.to_model(p)
                                     for p in r.providers.get_all(active_only=True)])

    def model(self, provider_id: str):
        """One source as the plain ``Provider`` model, or None."""
        def read(r):
            row = r.providers.get_by_id(provider_id)
            return r.providers.to_model(row) if row else None
        return self._read(read)

    def card(self, provider_id: str) -> "dict | None":
        """``{name, icon, max_connections}`` as stored for one source, or None."""
        def read(r):
            p = r.providers.get_by_id(provider_id)
            if p is None:
                return None
            return {"name": p.name or "", "icon": getattr(p, "icon", "") or "",
                    "max_connections": int(p.max_connections or 0)}
        return self._read(read)

    def reports_one_connection(self, provider_id: str) -> bool:
        """Whether the source says it allows one connection at a time."""
        return self._read(lambda r: r.providers.reports_one_connection(provider_id))

    def reactivate(self, provider_id: str) -> bool:
        """Turn a source back on; False when it does not exist."""
        with self._db.session_scope() as session:
            p = RepositoryFactory(session).providers.get_by_id(provider_id)
            if p is None:
                return False
            p.is_active = True
            return True

    def field_values(self, fields) -> list[dict]:
        """``{field: value}`` for every source (fresh start keeps sources this way)."""
        return self._read(lambda r: [{f: getattr(p, f, None) for f in fields}
                                     for p in r.providers.get_all()])

    def live_refresh_rows(self) -> list:
        """``(provider_id, name, last_live_refresh_at)`` for each active source."""
        return self._read(lambda r: r.providers.get_active_providers_live_refresh())

    def refresh_schedule_rows(self) -> list:
        """``(provider_id, name, schedule, effective last refresh)`` for each active source."""
        return self._read(lambda r: r.providers.get_active_providers_with_refresh_schedule())

    def first_scan_counts(self, provider_id: str) -> tuple[int, int]:
        """How many regions and languages this one source carries (every other source left out)."""
        def counts(r):
            others = [p.id for p in r.providers.get_all() if p.id != provider_id]
            return tuple(len(r.tags.get_tag_counts_for_facet(facet, excluded_provider_ids=others))
                         for facet in ("region", "language"))
        return self._read(counts)

    def record_connection_hold(self, provider_id: str, refused_at: datetime, seconds: int, *,
                               ended_at, freed_at, checks: int, plays: int) -> None:
        """Store how long a source held its one connection after our stream ended."""
        with self._db.session_scope() as session:
            RepositoryFactory(session).playback_events.record_hold(
                provider_id, refused_at, seconds, ended_at=ended_at, freed_at=freed_at,
                checks=checks, plays=plays)
