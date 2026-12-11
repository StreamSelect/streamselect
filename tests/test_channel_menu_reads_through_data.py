"""The channel menu's library fields and the category assign go through the data
layer (``Data.channels.menu_fields``, ``Data.user_state.assign_category``).

Real Database on a file; the worker and the assign run as the window runs them.
"""

from __future__ import annotations

from streamselect.core.database import ChannelDB, Database, ProviderDB
from streamselect.core.repositories import RepositoryFactory
from streamselect.data.layer import Data
from streamselect.gui.main_window_channels import _ChannelListMixin
from streamselect.gui.main_window_favorites import _FavoritesMixin
from streamselect.gui.main_window_history import _HistoryMixin


def _db(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'lib.db'}")
    db.create_tables()
    with db.session_scope() as s:
        for pid, name in (("p1", "One"), ("p2", "Two")):
            s.add(ProviderDB(id=pid, name=name, type="xtream", url="http://example.com",
                             is_active=True))
        s.add(ChannelDB(id="p1_5", provider_id="p1", source_id="5", name="EN - Heat (1995)",
                        media_type="movie", detected_title="Heat", content_key="heat|1995|movie"))
        s.add(ChannelDB(id="p2_9", provider_id="p2", source_id="9", name="EN - Heat (1995) 4K",
                        media_type="movie", detected_title="Heat", content_key="heat|1995|movie"))
    with db.session_scope() as s:
        repos = RepositoryFactory(s)
        ch = repos.channels.get_by_id("p1_5")
        ch.is_favorite, ch.watch_progress, ch.user_category = True, 900, "Weekend"
        repos.queue.add("p1_5", "EN - Heat (1995)", "movie", "5")
        repos.ratings.set("p1_5", 1)
    return db


class _Signal:
    def __init__(self):
        self.calls = []

    def emit(self, *args):
        self.calls.append(args)


class _Executor:
    def submit(self, fn, *args):
        fn(*args)


class _Host:
    _bg_fetch_ctx_data = _ChannelListMixin._bg_fetch_ctx_data
    _with_history_episode = _HistoryMixin._with_history_episode
    _quick_assign_category = _FavoritesMixin._quick_assign_category

    def __init__(self, db):
        self.data = Data(db)
        self._ctx_data_ready = _Signal()
        self._category_assigned = _Signal()
        self.executor = _Executor()
        self.said = []

    def status(self, text, **_kw):
        self.said.append(text)


def test_the_menu_shows_what_the_library_holds_for_the_channel(tmp_path):
    host = _Host(_db(tmp_path))
    host._bg_fetch_ctx_data(["p1_5"], "channel", 10, 20, "")
    [(ctx, gx, gy)] = host._ctx_data_ready.calls
    assert (gx, gy) == (10, 20) and ctx.channel_found
    assert (ctx.media_type, ctx.is_favorite, ctx.in_queue, ctx.rating) == ("movie", True, True, 1)
    assert (ctx.watch_progress, ctx.user_category, ctx.detected_title) == (900, "Weekend", "Heat")
    assert ctx.variant_count == 2 and [v["id"] for v in ctx.variant_options] == ["p2_9"]


def test_a_channel_that_is_gone_opens_no_menu_and_a_retry_row_still_does(tmp_path):
    host = _Host(_db(tmp_path))
    host._bg_fetch_ctx_data(["gone"], "channel", 0, 0, "")
    assert host._ctx_data_ready.calls == []
    host._bg_fetch_ctx_data(["gone"], "retry", 0, 0, "")
    [(ctx, _x, _y)] = host._ctx_data_ready.calls
    assert not ctx.channel_found


def test_assigning_a_category_stores_it_then_signals(tmp_path):
    db = _db(tmp_path)
    host = _Host(db)
    host._quick_assign_category(["p1_5", "p2_9"], "Classics", None, False)
    assert host._category_assigned.calls == [(False,)]
    with db.session_scope() as s:
        got = {c.id: c.user_category for c in s.query(ChannelDB).order_by(ChannelDB.id)}
    assert got == {"p1_5": "Classics", "p2_9": "Classics"}
    assert host.said and "Classics" in host.said[0]


def test_the_window_s_small_reads_answer_from_the_library(tmp_path):
    """Make-recipe's genre, a collection chip's category, the alert re-check and the
    sources fresh start keeps."""
    db = _db(tmp_path)
    with db.session_scope() as s:
        RepositoryFactory(s).tags.set_content_tags("p1_5", [("genre", "Drama", "genre")])
        s.get(ChannelDB, "p1_5").category = "Crime HD"
        s.get(ProviderDB, "p2").is_active = False
    data = Data(db)
    assert data.channels.primary_genre("p1_5") == "Drama"
    assert data.channels.source_category("p1_5") == "Crime HD"
    assert data.channels.source_category("p2_9") is None and data.channels.source_category("x") is None
    assert data.channels.available_ids({"p1_5", "p2_9", "x"}) == {"p1_5"}
    assert sorted(r["id"] for r in data.sources.field_values(("id", "name"))) == ["p1", "p2"]
