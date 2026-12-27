"""What the app does behind the screen must not hold up the screen (owner, 2026-12-26:
"pretty slow start up and opening of sports", "the Browse in EPG took 10-20 seconds")."""

from __future__ import annotations

import os
import threading
from datetime import datetime, timedelta

import pytest
from sqlalchemy import event

from streamselect.core.database import Database, EpgProgramDB
from streamselect.core.games.finder import GUIDE, SportSettings
from streamselect.core.games.models import GameDB
from streamselect.core.games.worker import refresh_games_apart
from streamselect.core.repositories.epg import EpgRepository
from streamselect.data.games_store import Listings
from streamselect.gui import game_tracker
from streamselect.gui.channel_list_model import ChannelListModel
from streamselect.gui.channel_list_view import ChannelListView
from tests.library_builder import seed

NOW = datetime(2026, 12, 26, 20, 0)


@pytest.fixture
def db(tmp_path):
    database = Database(f"sqlite:///{tmp_path / 'library.db'}")
    database.create_tables()
    return database


# ── the game finder ─────────────────────────────────────────────────────────

def test_the_finder_runs_in_another_process_and_stores_its_games(db):
    from streamselect.core.epg_utils import now_utc
    start = now_utc() + timedelta(hours=2)
    with seed(db) as lib:
        for n in range(3):
            channel = lib.channel(f"US| NHL {n}", media_type="live", category="US| NHL")
            lib.session.add(EpgProgramDB(
                provider_id="p", channel_epg_id=f"e{n}", channel_db_id=channel.id, channel_name=f"NHL {n}",
                title="NHL: Boston Bruins at Montreal Canadiens", start_time=start,
                stop_time=start + timedelta(hours=3)))
    seen = []
    counts = refresh_games_apart(db, started=seen.append)
    assert seen[0].pid not in (None, os.getpid()) and seen[0].exitcode == 0
    assert "hockey/NHL" in counts
    with db.session_scope(commit=False) as session:
        assert session.query(GameDB).filter_by(league="NHL").count() == 1


def test_a_run_that_fails_is_reported_not_swallowed(tmp_path):
    class _Broken:
        class engine:
            url = f"sqlite:///{tmp_path / 'no' / 'such' / 'folder.db'}"
    with pytest.raises(RuntimeError):
        refresh_games_apart(_Broken)


def test_closing_the_app_ends_a_run_in_flight(qapp, monkeypatch):
    ended, started = threading.Event(), threading.Event()

    class _Process:
        def terminate(self):
            ended.set()

    def run(_db, *, overrides, started: object, _s=started):
        started(_Process())
        _s.set()
        ended.wait(5)
        raise RuntimeError("its process ended early")

    monkeypatch.setattr(game_tracker, "refresh_games_apart", run)
    tracker = game_tracker.GameTracker(db=None)
    tracker.request()
    assert started.wait(5)
    tracker.shutdown()
    assert ended.is_set()


def test_one_read_gives_each_league_what_it_would_have_read_alone(db):
    leagues = [SportSettings("hockey", "NHL", ("NHL",)), SportSettings("basketball", "NBA", ("NBA",))]
    with seed(db) as lib:
        for name, category in (("Bruins vs Canadiens", "ZONE"), ("NHL Network", "ZONE"), ("NBA TV", "ZONE"),
                               ("Studio", "US| NBA"), ("Cooking", "FOOD")):
            lib.channel(name, media_type="live", category=category)
        for title, back in (("NHL Tonight", 1), ("nba courtside", 1), ("NBA long ago", 24 * 30)):
            lib.session.add(EpgProgramDB(provider_id="p", channel_epg_id="e", title=title,
                                         start_time=NOW - timedelta(hours=back), stop_time=NOW))

    def names(listings, league):
        return sorted((li.source == GUIDE, li.name) for li in listings.of(league))
    with db.session_scope(commit=False) as session:
        together = Listings(session, leagues, NOW, set())
        for league in leagues:
            assert names(together, league) == names(Listings(session, [league], NOW, set()), league)
        assert names(together, leagues[1]) == [(False, "Bruins vs Canadiens"), (False, "NBA TV"), (False, "Studio"),
                                               (True, "nba courtside")]
        assert not Listings(session, leagues, NOW, {"p"}).of(leagues[0]), "a hidden source is never read"


# ── the channel list ────────────────────────────────────────────────────────

def test_a_list_that_is_not_on_screen_does_not_read_on(qtbot):
    model, view = ChannelListModel(), ChannelListView()
    qtbot.addWidget(view)
    view.setModel(model)
    asked = []
    model.page_requested.connect(lambda _params, offset, _size: asked.append(offset))
    model.set_channels([], provider_icon_map={}, show_provider_icon=False, has_more=True, query_params={},
                       next_offset=1000)
    qtbot.wait(20)
    assert not model.canFetchMore() and asked == []
    view.show()
    qtbot.waitUntil(lambda: asked == [1000])


# ── the guide ───────────────────────────────────────────────────────────────

def test_browse_reads_its_first_page_and_its_reach_from_the_index(db):
    with seed(db) as lib:
        channel = lib.channel("Chan", media_type="live").id
        for hour in range(-30, 30):
            lib.session.add(EpgProgramDB(
                provider_id="p", channel_epg_id="e", channel_db_id=channel, title=f"Show {hour}",
                start_time=NOW + timedelta(hours=hour), stop_time=NOW + timedelta(hours=hour + 1)))
        lib.session.add(EpgProgramDB(provider_id="p", channel_epg_id="x", title="No channel",
                                     start_time=NOW - timedelta(days=9), stop_time=NOW))
    asked = []
    event.listen(db.engine, "before_cursor_execute", lambda _c, _cur, sql, args, *_: asked.append((sql, args)))
    with db.session_scope(commit=False) as session:
        guide = EpgRepository(session)
        assert guide.get_guide_bounds(["p", "nobody"]) == (NOW - timedelta(hours=30), NOW + timedelta(hours=29))
        assert guide.get_oldest_airing_start(["p"], _now=NOW) == NOW
        assert guide.get_contiguous_guide_end(["p"], _now=NOW) == NOW + timedelta(hours=30)
        page = guide.get_schedule_forward(["p"], limit=3, _now=NOW)
        assert [p.title for p in page] == ["Show 0", "Show 1", "Show 2"]
        for sql, args in list(asked):
            plan = [row[3] for row in session.connection().exec_driver_sql("EXPLAIN QUERY PLAN " + sql, args)]
            assert any("ix_epg_programmes_airing" in step for step in plan), (sql, plan)
