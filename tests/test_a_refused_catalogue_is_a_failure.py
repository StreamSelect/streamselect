"""A source that refuses its lists has failed at that address, and has dropped nothing.

A refusal was read as an empty list: the address was recorded as working, the next one was
never tried, and titles of a refused kind could be removed as "no longer listed"."""

from __future__ import annotations

import asyncio
from datetime import datetime

from aiohttp import web
from aiohttp.test_utils import TestServer

from streamselect.core.database import ChannelDB, Database
from streamselect.core.models import Provider, ProviderURL
from streamselect.core.repositories.channel import ChannelRepository
from streamselect.providers.xtream import XtreamAPI, XtreamProvider


def _source(answers: dict):
    async def handler(request):
        got = answers.get(request.query["action"], 513)
        return web.Response(status=got) if isinstance(got, int) else web.json_response(got)
    app = web.Application()
    app.router.add_get("/player_api.php", handler)
    return TestServer(app)


def _fetch(*sources: dict):
    async def go():
        servers = [_source(s) for s in sources]
        for s in servers:
            await s.start_server()
        try:
            urls = [ProviderURL(url=str(s.make_url("")).rstrip("/"), priority=i) for i, s in enumerate(servers)]
            model = Provider(id="p", name="T", type="xtream", url=urls[0].url, urls=urls, username="u", password="pw")
            return await XtreamProvider().fetch_channels(model), urls
        finally:
            for s in servers:
                await s.close()
    return asyncio.run(go())


_LIVE = {"get_live_streams": [{"stream_id": 1, "name": "One"}]}


def test_a_refusing_address_is_recorded_and_the_next_one_is_tried():
    channels, urls = _fetch({}, _LIVE)
    assert [c.name for c in channels] == ["One"]
    assert urls[0].recent_attempts[0].success is False and urls[1].recent_attempts[0].success is True


def test_a_source_that_refuses_only_some_kinds_keeps_what_came():
    channels, urls = _fetch(_LIVE)
    assert [c.name for c in channels] == ["One"] and urls[0].recent_attempts[0].success is True


def test_a_kind_that_did_not_come_is_not_removed(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 't.db'}")
    db.create_tables()
    old, now = datetime(2026, 1, 1), datetime(2026, 1, 2)
    with db.session_scope() as s:
        s.add_all([ChannelDB(id=f"{kind}{i}", source_id=f"{kind}{i}", provider_id="p", name=f"{kind}{i}",
                             media_type=kind, last_seen_at=now if kind == "live" and i else old)
                   for kind, n in (("live", 10), ("movie", 3)) for i in range(n)])
    with db.session_scope() as s:
        ChannelRepository(s).prune_vanished_channels("p", now, {"live"})
    with db.session_scope() as s:
        left = {i for i, in s.query(ChannelDB.id)}
    db.close()
    assert "live0" not in left, "a channel really dropped still goes"
    assert {"movie0", "movie1", "movie2"} <= left


def test_a_listing_with_no_name_gets_one():
    api = XtreamAPI("http://host.example", "u", "p")
    names = [api.convert_to_channel({"stream_id": 7, "name": n}, "p", "movie").name for n in ("", None, "Dune")]
    assert names == ["Untitled movie 7", "Untitled movie 7", "Dune"]
