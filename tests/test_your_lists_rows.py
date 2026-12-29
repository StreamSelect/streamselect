"""Discover's top rows: Watch Alerts, Continue Watching, Up Next, and "Open on startup".

Design "Opening on Your Lists" (HQ1-HQ13): the one Watch Queue shelf split into
the titles you have started (most recent first) and the ones you have not (queue
order), under a row of alerted titles; an empty row is not drawn; the app opens
on Discover once these have titles.
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from streamselect.core.database import Database
from streamselect.data.discover_queue_shelf import (
    ALERTS, CONTINUE, UP_NEXT, get_list_cards, split_queue,
)
from tests.library_builder import seed


def _cfg(series=(), films=()):
    return SimpleNamespace(get_monitored_series=lambda: list(series),
                           get_unviewed_vod_match_ids=lambda: set(films))


@pytest.fixture
def lib_db(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'l.db'}")
    db.create_tables()
    with seed(db) as lib:
        old, new = datetime(2026, 12, 1), datetime(2026, 12, 14)
        part = lib.channel("Part Watched")
        done = lib.channel("Finished Film")
        fresh = lib.channel("Never Started")
        show = lib.series("Show Started")
        later = lib.series("Show Later")
        alerted = lib.series("Show With New")
        hidden = lib.channel("On A Switched Off Source", source="off")
        lib.source("off", active=False)
        for ch in (fresh, part, done, show, later, alerted, hidden):
            lib.queue(ch)
        lib.played(part, at=old, progress=900)
        lib.played(done, at=new, completed=True)
        lib.episode_played(lib.episode(show), at=new)
        lib.episode_played(lib.episode(alerted), at=old)
        lib.played(hidden, at=new, progress=60)
        ids = {c.name: c.id for c in (part, done, fresh, show, later, alerted, hidden)}
    return db, ids


def _titles(db, cfg, key):
    with db.session_scope(commit=False) as s:
        return [c.title for c in get_list_cards(s, cfg, key, 30, {}, ["off"])]


def test_continue_watching_is_the_started_titles_most_recent_first(lib_db):
    db, ids = lib_db
    assert _titles(db, _cfg(), CONTINUE) == ["Show Started", "Part Watched", "Show With New"]


def test_up_next_is_the_rest_in_queue_order_finished_films_included(lib_db):
    db, ids = lib_db
    # A finished film is not "started": HQ10 takes it off Continue Watching and it
    # stays in the queue, so it reads as not begun again.
    assert _titles(db, _cfg(), UP_NEXT) == ["Never Started", "Finished Film", "Show Later"]


def test_watch_alerts_holds_new_episodes_and_matches_and_continue_drops_them(lib_db):
    db, ids = lib_db
    cfg = _cfg(series=[{"series_channel_id": ids["Show With New"], "unseen_new": 3},
                       {"series_channel_id": ids["Show Later"], "unseen_new": 0}],
               films=[ids["Never Started"], ids["On A Switched Off Source"]])
    assert _titles(db, cfg, ALERTS) == ["Show With New", "Never Started"]
    assert "Show With New" not in _titles(db, cfg, CONTINUE)          # HQ8: one row, not two


def test_a_switched_off_source_is_on_no_row(lib_db):
    db, ids = lib_db
    with db.session_scope(commit=False) as s:
        started, fresh = split_queue(s, ["off"])
    assert ids["On A Switched Off Source"] not in started + fresh


def test_an_empty_row_is_not_drawn(tmp_path):
    from streamselect.core.config import Config
    from streamselect.gui.discover_workers import _LoaderWorker, _ZoneSnapshot

    db = Database(f"sqlite:///{tmp_path / 'e.db'}")
    db.create_tables()
    with seed(db) as lib:
        lib.queue(lib.channel("Only One"))
    cfg = Config(config_dir=tmp_path)
    from streamselect.gui.discover_groups import DEFAULT_EXPANDED
    worker = _LoaderWorker(db, cfg, _ZoneSnapshot(default_expanded=DEFAULT_EXPANDED,
                                                  first_launch=True))
    sent, cards = [], {}
    worker.shelfReady.connect(lambda d: sent.append(d.shelf_key))
    worker.cardsReady.connect(lambda k, c: cards.__setitem__(k, c))
    worker.run()
    assert UP_NEXT in sent and ALERTS not in sent and CONTINUE not in sent
    assert sent.index(UP_NEXT) < sent.index("recommended")
    assert [c.title for c in cards[UP_NEXT]] == ["Only One"]


def test_a_profile_with_the_old_queue_shelf_gets_the_three_rows_in_its_place(tmp_path):
    from streamselect.core.config import Config
    from streamselect.gui.discover_groups import seed_dashboard_defaults

    cfg = Config(config_dir=tmp_path)
    cfg.discover_pinned_shelves = ["genre:Drama", "queue"]
    cfg.discover_hidden_shelves = ["queue"]
    seed_dashboard_defaults(cfg)
    assert cfg.discover_pinned_shelves == ["genre:Drama", ALERTS, CONTINUE, UP_NEXT]
    assert cfg.discover_hidden_shelves == [ALERTS, CONTINUE, UP_NEXT]
    seed_dashboard_defaults(cfg)                                       # idempotent
    assert cfg.discover_pinned_shelves == ["genre:Drama", ALERTS, CONTINUE, UP_NEXT]


# ── Open on startup ─────────────────────────────────────────────────────────────


def _window(choice, *, last="browse", has_titles=True):
    w = SimpleNamespace(config=SimpleNamespace(start_view=choice, last_view=last),
                        view_mode="list", _navigate_to_view=MagicMock())
    w._run_data = lambda fn, on_result, on_error=None: on_result(has_titles)
    return w


@pytest.mark.parametrize("choice,last,has_titles,expected", [
    ("your_lists", "browse", True, "discover"),
    ("your_lists", "browse", False, None),
    ("auto", "sports", True, "sports"),             # the old default means the new one
    ("auto", "browse", True, None),
    ("sports", "browse", True, "sports"),
    ("last", "recipe", True, "recipe"),
    ("discover", "browse", False, "discover"),
    ("epg", "browse", False, "epg"),
    ("browse", "browse", True, None),
    ("last", "epg", True, "epg"),
    ("last", "browse", True, None),
])
def test_start_in_opens_the_chosen_view(choice, last, has_titles, expected):
    from streamselect.gui import start_view

    w = _window(choice, last=last, has_titles=has_titles)
    start_view.apply(w)
    if expected is None:
        w._navigate_to_view.assert_not_called()
    else:
        w._navigate_to_view.assert_called_once_with(expected)


def test_automatic_stays_put_when_the_user_already_moved():
    from streamselect.gui import start_view

    w = _window("your_lists")
    w._run_data = lambda fn, on_result, on_error=None: (setattr(w, "view_mode", "epg"),
                                                         on_result(True))
    start_view.apply(w)
    w._navigate_to_view.assert_not_called()


def test_the_view_showing_at_close_is_remembered():
    from streamselect.gui import start_view

    w = _window("last")
    w.view_mode = "discover"
    start_view.remember(w)
    assert w.config.last_view == "discover"
    w.view_mode = "sources_manager"         # not a main view: kept as it was
    start_view.remember(w)
    assert w.config.last_view == "discover"
    w.view_mode, w._series_return_view = "series", "recipe"     # a series opened from Recipe
    start_view.remember(w)
    assert w.config.last_view == "recipe"


def test_has_your_lists_reads_the_rows(lib_db, tmp_path):
    from streamselect.core.config import Config
    from streamselect.data.layer import Data

    db, _ids = lib_db
    assert Data(db).discover.has_your_lists(Config(config_dir=tmp_path)) is True
    empty = Database(f"sqlite:///{tmp_path / 'none.db'}")
    empty.create_tables()
    assert Data(empty).discover.has_your_lists(Config(config_dir=tmp_path)) is False


def test_the_start_in_row_is_drawn_in_the_form(qtbot):
    from PyQt6.QtWidgets import QFormLayout, QWidget

    from streamselect.gui import start_view

    host = QWidget()
    qtbot.addWidget(host)
    form = QFormLayout(host)
    combo = start_view.add_start_view_row(form)
    host.resize(500, 80)
    host.show()
    qtbot.waitExposed(host)
    label = form.labelForField(combo)
    assert label.text() == "Open on startup:" and combo.isVisible()
    assert combo.width() > 0 and combo.geometry().left() > label.geometry().right()
    assert [combo.itemText(i) for i in range(combo.count())][0] == "Last view used"
    for stored, shown in (("last", "Last view used"), ("auto", "Last view used"), ("your_lists", "Automatic"),
                          ("epg", "EPG")):
        start_view.load_start_view(combo, SimpleNamespace(start_view=stored))
        assert combo.currentText() == shown


def test_a_new_profile_opens_on_the_last_view_used(tmp_path):
    from streamselect.core.config import Config
    from streamselect.gui import start_view

    assert start_view.chosen(Config(config_dir=tmp_path)) == "last"
