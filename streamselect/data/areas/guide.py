"""The programme guide as the app asks about it outside the Guide view: how much
is stored, and what a watch rule finds on now and coming up."""

from __future__ import annotations

from streamselect.core.repositories import RepositoryFactory


class GuideArea:
    def __init__(self, db) -> None:
        self._db = db

    def _read(self, fn):
        with self._db.session_scope(commit=False) as session:
            return fn(RepositoryFactory(session))

    def airing_now(self, channel_id: str) -> "tuple | None":
        """``(start_time, stop_time, title)`` of what this channel's guide has on
        now (UTC-naive, as stored), or None."""
        def read(r):
            row = r.epg.get_now_for_channel(channel_id)
            return (row.start_time, row.stop_time, row.title or "") if row is not None else None
        return self._read(read)

    def programme_count(self, provider_ids: list) -> int:
        """How many guide programmes these sources have stored."""
        return self._read(lambda r: r.epg.count_by_providers(provider_ids))

    def watch_matches(self, rules, hours_ahead: int) -> list[tuple]:
        """What the watch *rules* match, on now and in the next *hours_ahead*, on
        guide-active sources whose channels are not hidden:
        ``(live, title, start_time, channel_id, channel_title)`` per programme."""
        def read(r):
            providers = r.providers.get_epg_active_provider_ids()
            if not providers:
                return []
            hidden = set(r.providers.get_hidden_provider_ids())
            found = []
            for live, by_rule in (
                (True, r.epg.get_live_for_watchlist(
                    rules, provider_ids=providers, excluded_channel_provider_ids=hidden)),
                (False, r.epg.get_upcoming_for_watchlist(
                    rules, hours_ahead=hours_ahead, provider_ids=providers,
                    excluded_channel_provider_ids=hidden)),
            ):
                for progs in by_rule.values():
                    found.extend((live, p.title, p.start_time, p.channel_db_id) for p in progs)
            ids = {cid for *_, cid in found if cid}
            names = r.channels.detected_titles(ids) if ids else {}
            return [(live, title, start, cid, names.get(cid) or "")
                    for live, title, start, cid in found]
        return self._read(read)
