"""Titles you kept that will not play show as unavailable — the same answer in
Favorites, History and the Watch Queue (owner, 2026-12-13: "do the 4").

1. a source that stopped listing a title (its latest finished listing left it out);
2. History dims them like Favorites, and a double-click searches other sources;
3. a state row parked under a reused number shows under the title you saved;
4. a deleted source's titles are unavailable, never dropped.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from streamselect.core.database import ChannelDB, ProviderDB
from streamselect.core.epg_utils import to_local_naive
from streamselect.core.repositories import RepositoryFactory
from streamselect.data.conditions.availability import delisted_ids
from streamselect.data.layer import Data
from tests.library_builder import seed

LISTED = datetime(2026, 12, 10, 19, 42)          # UTC, when the last listing started


def _source(lib, *, finished=True, live_finished=None):
    """The source, with its last catalog listing finished (or not) after LISTED."""
    lib.source(last_catalog_refresh_at=to_local_naive(
        LISTED + timedelta(minutes=5 if finished else -60)), last_live_refresh_at=live_finished)


def _channel(lib, cid, *, seen=LISTED, media_type="movie", **state):
    return lib.channel(cid, id=cid, name=f"EN - {cid} (2017)", media_type=media_type,
                       last_seen_at=seen, **state)


def _kept(db, *, finished=True):
    with seed(db) as lib:
        _source(lib, finished=finished)
        for cid, seen in (("listed", LISTED), ("dropped", LISTED - timedelta(days=30))):
            lib.queue(_channel(lib, cid, seen=seen, is_favorite=True, play_count=1,
                               last_played=datetime(2026, 12, 12)))


def test_a_title_the_last_finished_listing_left_out_is_delisted(db):
    _kept(db)
    with db.session_scope(commit=False) as session:
        assert delisted_ids(session, session.query(ChannelDB).all()) == {"dropped"}


def test_after_an_unfinished_listing_nothing_is_judged(db):
    _kept(db, finished=False)
    with db.session_scope(commit=False) as session:
        assert delisted_ids(session, session.query(ChannelDB).all()) == set()


def test_live_is_judged_by_its_own_listing(db):
    with seed(db) as lib:
        _source(lib, live_finished=to_local_naive(LISTED + timedelta(days=3, minutes=5)))
        _channel(lib, "live-now", media_type="live", seen=LISTED + timedelta(days=3))
        _channel(lib, "live-gone", media_type="live", seen=LISTED)
        _channel(lib, "film", seen=LISTED)       # its listing is the older catalog one
    with db.session_scope(commit=False) as session:
        assert delisted_ids(session, session.query(ChannelDB).all()) == {"live-gone"}


def test_favorites_history_and_queue_agree(db):
    _kept(db)
    data = Data(db)
    favorites, _episodes = data.user_state.favorites()
    assert {f.id: f.available for f in favorites} == {"listed": True, "dropped": False}
    history = data.user_state.history(limit=10, adult_mode="all", min_seconds=0)
    assert {h.id: h.available for h in history} == {"listed": True, "dropped": False}
    assert next(h for h in history if h.id == "dropped").search_title == "dropped"
    with db.session_scope(commit=False) as session:
        queue = RepositoryFactory(session).queue.get_all(hidden_provider_ids=set())
        assert {e.channel_id: e.available for e in queue} == {"listed": True, "dropped": False}


def test_a_deleted_sources_titles_are_unavailable_not_dropped(db):
    _kept(db)
    with db.session_scope() as session:
        session.query(ProviderDB).delete()
    favorites, _ = Data(db).user_state.favorites()
    assert {f.id for f in favorites} == {"listed", "dropped"}
    assert not any(f.available for f in favorites)


def test_a_parked_row_shows_under_the_title_you_saved(db):
    with seed(db) as lib:
        _source(lib)
        lib.parked("EN - Is It Wrong (2017)", media_type="series", is_favorite=True,
                   last_played=datetime(2026, 12, 1), play_count=1)
    data = Data(db)
    (fav,), _ = data.user_state.favorites()
    assert (fav.available, fav.search_title) == (False, "Is It Wrong")
    (row,) = data.user_state.history(limit=10, adult_mode="all", min_seconds=0)
    assert (row.available, row.detected_title) == (False, "Is It Wrong")


def test_an_unavailable_history_row_is_dimmed_and_double_click_searches(qapp, db, owned_widgets):
    from PyQt6.QtWidgets import QGraphicsOpacityEffect

    from streamselect.core.config import Config
    from streamselect.core.repositories.dtos import HistoryDTO
    from streamselect.gui.sidebar.history import HistorySection

    section = owned_widgets.own(HistorySection(Config(), db))
    gone = HistoryDTO(id="dropped", name="EN - Gone (2017)", media_type="movie",
                      episode_code=None, last_played=datetime(2026, 12, 12),
                      detected_title="Gone", available=False, search_title="Gone")
    here = HistoryDTO(id="listed", name="EN - Here (2017)", media_type="movie",
                      episode_code=None, last_played=datetime(2026, 12, 12), detected_title="Here")
    section._add_history_row(gone)
    section._add_history_row(here)
    items = [section.history_list.item(i) for i in range(section.history_list.count())]
    rows = {it.data(0x0100): section.history_list.itemWidget(it) for it in items}
    effect = rows["dropped"].graphicsEffect()
    assert isinstance(effect, QGraphicsOpacityEffect) and effect.opacity() < 1
    assert rows["listed"].graphicsEffect() is None
    searched, played = [], []
    section.searchRequested.connect(searched.append)
    section.historyItemClicked.connect(lambda *a: played.append(a))
    for it in items:
        section.on_history_item_clicked(it)
    assert searched == ["Gone"]
    assert played == [("listed", "")]
