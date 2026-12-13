"""The user's sources as the app schedules and checks them: which are active,
when each last refreshed, and what a new one brought in.

Each method opens its own session and returns plain data.
"""

from __future__ import annotations

from datetime import datetime

from streamselect.core.repositories import RepositoryFactory
from streamselect.data.plain import plain_row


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

    @staticmethod
    def _card(p) -> dict:
        return {"name": p.name or "", "icon": getattr(p, "icon", "") or "",
                "max_connections": int(p.max_connections or 0),
                "enabled": bool(getattr(p, "is_active", True))}

    def card(self, provider_id: str) -> "dict | None":
        """``{name, icon, max_connections, enabled}`` as stored for one source, or None."""
        def read(r):
            p = r.providers.get_by_id(provider_id)
            return self._card(p) if p is not None else None
        return self._read(read)

    def cards(self) -> dict:
        """``{provider_id: card}`` for every source (see :meth:`card`)."""
        return self._read(lambda r: {p.id: self._card(p) for p in r.providers.get_all()})

    def row(self, provider_id: str):
        """A plain copy of the source's stored row (every column, as attributes), or
        None. For code that reads a source's settings by attribute, such as the
        guide's URL and refresh checks."""
        def read(r):
            p = r.providers.get_by_id(provider_id)
            return plain_row(p) if p is not None else None
        return self._read(read)

    def rows(self) -> list:
        """Every source as a plain row copy (see :meth:`row`)."""
        return self._read(lambda r: [plain_row(p) for p in r.providers.get_all()])

    def availability(self):
        """How many sources there are and why the unusable ones can't be read
        (``SourceAvailability``)."""
        return self._read(lambda r: r.providers.get_availability())

    def restore(self, sources: list[dict]) -> None:
        """Write back the sources a fresh start kept (``fresh_start.SOURCE_FIELDS``),
        each URL as a new one with no statistics, in one transaction."""
        from streamselect.core.database import ProviderDB
        from streamselect.core.models import ProviderURL
        from streamselect.core.repositories.provider import provider_url_to_raw

        with self._db.session_scope() as session:
            for src in sources:
                fields = dict(src)
                urls = [u.get("url") if isinstance(u, dict) else u
                        for u in (fields.pop("urls", None) or [])] or [fields["url"]]
                fields["urls"] = [provider_url_to_raw(ProviderURL(url=u), priority=i)
                                  for i, u in enumerate(urls)]
                session.add(ProviderDB(**fields))

    def mark_refreshed(self, provider_id: str, kind: str = "full") -> None:
        """Stamp a finished refresh: the live half always, the catalog too for a
        ``full`` one."""
        with self._db.session_scope() as session:
            providers = RepositoryFactory(session).providers
            providers.mark_live_refreshed(provider_id)
            if kind == "full":
                providers.mark_catalog_refreshed(provider_id)

    def catalog_refreshed_at(self, provider_id: str):
        """When the source's catalog was last refreshed (``effective_catalog_refresh_by_id``)."""
        return self._read(lambda r: r.providers.effective_catalog_refresh_by_id(provider_id))

    def used_icons(self) -> set:
        """Icons other sources already use (the new-source form suggests another)."""
        return self._read(lambda r: r.providers.get_used_icons())

    def add(self, fields: dict, account_info: "dict | None" = None) -> None:
        """Create a source from the Add Source form (*fields* are ``ProviderDB``
        columns), with its first account details when they were fetched."""
        from datetime import datetime as _dt

        from streamselect.core.database import ProviderDB
        from streamselect.core.repositories.provider import apply_account_info

        with self._db.session_scope() as session:
            row = ProviderDB(**fields)
            if account_info:
                apply_account_info(row, account_info)
            row.updated_at = _dt.now()
            session.add(row)

    def store_account_info(self, provider_id: str, info: dict, *,
                           touch: bool = True) -> "str | None":
        """Keep freshly fetched account details (status, expiry, connections);
        the source's name, or None when it is gone. *touch* stamps
        ``updated_at``; a catalogue refresh leaves it alone, as it always has."""
        from datetime import datetime as _dt

        from streamselect.core.repositories.provider import apply_account_info

        with self._db.session_scope() as session:
            row = RepositoryFactory(session).providers.get_by_id(provider_id)
            if row is None:
                return None
            apply_account_info(row, info)
            if touch:
                row.updated_at = _dt.now()
            return row.name

    def save_settings(self, provider_id: str, fields: dict, *, refetch_guide: bool = False,
                      account_info: "dict | None" = None, purge_guide: bool = False) -> bool:
        """Save the source editor's form in one transaction; False when the source
        is gone. *fields* are ``ProviderDB`` columns. *refetch_guide* clears the
        guide's fetch time so it is fetched again (its URL changed); *purge_guide*
        deletes the stored guide (the user switched it off) in the same commit."""
        from datetime import datetime as _dt

        from streamselect.core.repositories.provider import apply_account_info

        with self._db.session_scope() as session:
            repos = RepositoryFactory(session)
            row = repos.providers.get_by_id(provider_id)
            if row is None:
                return False
            for name, value in fields.items():
                setattr(row, name, value)
            if refetch_guide:
                row.epg_last_fetched = None
            if account_info:
                apply_account_info(row, account_info)
            if purge_guide:
                deleted = repos.epg.purge_provider(provider_id)
                from loguru import logger
                logger.info(f"EPG: purged {deleted} programmes for provider {provider_id} "
                            "(EPG disabled by user)")
            row.updated_at = _dt.now()
            return True

    def toggle_active(self, provider_id: str) -> "tuple[str, bool] | None":
        """Turn a source off or back on; ``(name, now_active)``, None when it does not exist."""
        with self._db.session_scope() as session:
            p = RepositoryFactory(session).providers.get_by_id(provider_id)
            if p is None:
                return None
            p.is_active = not p.is_active
            return p.name or "", bool(p.is_active)

    def delete(self, provider_id: str, on_stage) -> bool:
        """Delete a source and everything stored for it; *on_stage* hears each stage."""
        with self._db.session_scope() as session:
            return bool(RepositoryFactory(session).providers.delete(provider_id, on_stage))

    def refresh_targets(self, *, include_hidden: bool) -> tuple[list, list, list]:
        """``([(id, name), …] to refresh, [inactive names] skipped, [expired names] skipped)``.

        Without *include_hidden*, inactive and expired sources are left out
        (``get_hidden_provider_ids``, the one "hidden" predicate).
        """
        def read(r):
            everyone = r.providers.get_all(active_only=False)
            if include_hidden:
                return [(p.id, p.name) for p in everyone], [], []
            hidden = set(r.providers.get_hidden_provider_ids())
            expired = set(r.providers.get_expired_provider_ids())
            return ([(p.id, p.name) for p in everyone if p.id not in hidden],
                    [p.name for p in everyone if p.id in hidden - expired],
                    [p.name for p in everyone if p.id in expired])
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

    def typical_hold_after_end(self, provider_id: str):
        """How long this source usually keeps its one connection after a stream
        ends (``typical_hold_after_end``), or None with too little history."""
        return self._read(lambda r: r.playback_events.typical_hold_after_end(provider_id))

    def record_connection_hold(self, provider_id: str, refused_at: datetime, seconds: int, *,
                               ended_at, freed_at, checks: int, plays: int) -> None:
        """Store how long a source held its one connection after our stream ended."""
        with self._db.session_scope() as session:
            RepositoryFactory(session).playback_events.record_hold(
                provider_id, refused_at, seconds, ended_at=ended_at, freed_at=freed_at,
                checks=checks, plays=plays)
