"""The programme guide as the app asks about it outside the Guide view: how much
is stored, and what a watch rule finds on now and coming up."""

from __future__ import annotations

from streamselect.core.repositories import RepositoryFactory
from streamselect.data.areas.base import Area
from streamselect.data.plain import plain_row


class GuideArea(Area):
    def airing_now(self, channel_id: str) -> "tuple | None":
        """``(start_time, stop_time, title)`` of what this channel's guide has on
        now (UTC-naive, as stored), or None."""
        def read(r):
            row = r.epg.get_now_for_channel(channel_id)
            return (row.start_time, row.stop_time, row.title or "") if row is not None else None
        return self._read(read)

    def watch_programmes(self, rules) -> "tuple | None":
        """What the watch *rules* match on guide-active sources, channels on hidden
        sources left out: ``(live, upcoming, channels)``. *live* and *upcoming*
        (the next 24 hours) map each rule to its programmes as plain rows;
        *channels* maps each matched channel id to its stored name fields
        (``name``, ``detected_title/year/region/quality``). None when no source
        has an active guide."""
        from streamselect.core.database import ChannelDB

        with self._db.session_scope(commit=False) as session:
            r = RepositoryFactory(session)
            provider_ids = r.providers.get_epg_active_provider_ids()
            if not provider_ids:
                return None
            hidden = set(r.providers.get_hidden_provider_ids())
            live = r.epg.get_live_for_watchlist(
                rules, provider_ids=provider_ids, excluded_channel_provider_ids=hidden)
            upcoming = r.epg.get_upcoming_for_watchlist(
                rules, hours_ahead=24, provider_ids=provider_ids,
                excluded_channel_provider_ids=hidden)
            live = {k: [plain_row(p) for p in progs] for k, progs in live.items()}
            upcoming = {k: [plain_row(p) for p in progs] for k, progs in upcoming.items()}
            ids = {p.channel_db_id for found in (live, upcoming)
                   for progs in found.values() for p in progs if p.channel_db_id}
            channels = {}
            if ids:
                channels = {
                    row[0]: {"name": row[1], "detected_title": row[2], "detected_year": row[3],
                             "detected_region": row[4], "detected_quality": row[5]}
                    for row in session.query(
                        ChannelDB.id, ChannelDB.name, ChannelDB.detected_title,
                        ChannelDB.detected_year, ChannelDB.detected_region,
                        ChannelDB.detected_quality).filter(ChannelDB.id.in_(ids)).all()}
            return live, upcoming, channels

    def anything_still_to_start(self) -> bool:
        """Whether any guide-active source's guide has a programme yet to START,
        channels on hidden sources left out (``has_future_programmes``)."""
        def read(r):
            providers = r.providers.get_epg_active_provider_ids()
            return bool(providers) and r.epg.has_future_programmes(
                providers, excluded_channel_provider_ids=set(r.providers.get_hidden_provider_ids()))
        return self._read(read)

    def agenda(self, channel_id: str, hours_ahead: int = 12) -> tuple:
        """``(on now, [coming up])`` for one channel as plain rows; what is on now
        is not repeated in the list."""
        def read(r):
            now = r.epg.get_now_for_channel(channel_id)
            upcoming = r.epg.get_schedule_for_channel(channel_id, hours_ahead=hours_ahead)
            now_id = now.id if now else None
            return (plain_row(now) if now else None,
                    [plain_row(p) for p in upcoming if p.id != now_id])
        return self._read(read)

    def listed_as(self, channel_id: str) -> str:
        """The station this channel's listings name, when they may not be meant for it; else ""."""
        from streamselect.core.guide_copies import GuideCopyDB
        return self._read_session(lambda s: s.query(GuideCopyDB.listed_as).filter(
            GuideCopyDB.channel_id == channel_id, GuideCopyDB.unsure).limit(1).scalar() or "")

    # ── the Guide view (data/guide_pages.py) ───────────────────────────────

    def watchlist_page(self, rules, provider_ids) -> dict:
        from streamselect.data.guide_pages import watchlist_page
        return self._read_session(watchlist_page, rules, provider_ids)

    def your_channels(self, provider_ids, **which) -> dict:
        from streamselect.data.guide_pages import your_channels
        return self._read_session(your_channels, provider_ids, **which)

    def channel_titles(self, channel_ids) -> dict:
        from streamselect.data.guide_pages import channel_titles
        return self._read_session(channel_titles, channel_ids)

    def whats_on_page(self, provider_ids, **filters) -> dict:
        from streamselect.data.guide_pages import whats_on_page
        return self._read_session(whats_on_page, provider_ids, **filters)

    def later_page(self, provider_ids, channel_ids, **query) -> dict:
        from streamselect.data.guide_pages import later_page
        return self._read_session(later_page, provider_ids, channel_ids, **query)

    def channels_saying(self, provider_ids, channel_ids, words, named, starting=None) -> dict:
        from streamselect.data.guide_pages import channels_saying
        return self._read_session(channels_saying, provider_ids, channel_ids, words, named, starting)

    def programmes_on(self, provider_ids, channel_ids, start, end, within) -> dict:
        from streamselect.data.guide_pages import programmes_on
        return self._read_session(programmes_on, provider_ids, channel_ids, start, end, within)

    def always_on_page(self, config) -> dict:
        from streamselect.data.guide_pages import always_on_page
        return self._read_session(always_on_page, config)

    def guide_sources(self) -> tuple[list, dict]:
        """``(guide-active source ids, readiness counts)``: the readiness says why
        the list is empty when it is (``get_epg_readiness``)."""
        return self._read(lambda r: (r.providers.get_epg_active_provider_ids(),
                                     r.providers.get_epg_readiness()))

    def stale_sources(self) -> list:
        """``(id, name, guide end)`` for active sources whose guide is stale."""
        return self._read(lambda r: r.providers.get_stale_epg_providers())

    def guide_ends(self, provider_ids) -> dict:
        """``{provider_id: (name, epg_data_end)}`` for these sources."""
        ids = set(provider_ids)
        return self._read(lambda r: {p.id: (p.name, p.epg_data_end)
                                     for p in r.providers.get_all() if p.id in ids})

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
