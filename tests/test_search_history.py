"""The searches you made, listed under the box you made them in."""

from __future__ import annotations

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from streamselect.core import app_tuning
from streamselect.core.config import Config
from streamselect.core.search_history import GUIDE, MOST_USED, SEARCH, SPORTS, SearchHistory
from streamselect.gui.scoped_filter_box import ScopedFilterBox
from streamselect.gui.search_history_list import _ENTRY, _LABEL, attach
from tests.test_whats_on import library, view  # noqa: F401  (fixtures)


@pytest.fixture(autouse=True)
def shipped_limits():
    app_tuning.use({})
    yield
    app_tuning.use({})


@pytest.fixture
def config(tmp_path):
    return Config(config_dir=tmp_path)


def make(config, place=SEARCH, words=()):
    history = SearchHistory(config, place, lambda: None)
    for w in words:
        history.used(w)
    return history


def said(entries):
    return [e["words"] for e in entries]


def test_recent_ones_lead_and_no_search_is_listed_twice(config):
    history = make(config, words=["a1", "b", "b", "b", "c", "d", "e", "f", "g", "A1 "])
    recent, rest = history.lists()
    assert said(recent) == ["A1", "g", "f", "e", "d"] and said(rest) == ["c", "b"]
    assert recent[0]["uses"] == 2, "the same search in other capitals is the same search"
    history.set_order(MOST_USED)
    recent, rest = history.lists()
    assert said(recent) == ["A1", "g", "f", "e", "d"] and said(rest) == ["b", "c"]


def test_the_user_says_how_many(config):
    app_tuning.use({"search_recent": [3, 5], "search_earlier": [2, 50]})
    recent, rest = make(config, words="abcdefg").lists()
    assert (said(recent), said(rest)) == (["g", "f", "e"], ["d", "c"])
    assert len(config.search_history[SEARCH]) == 5, "and older ones are not kept"


def test_each_place_has_its_own(config):
    make(config, SPORTS, ["nhl"])
    make(config, GUIDE, ["hook"])
    assert said(make(config, SPORTS).lists()[0]) == ["nhl"] and make(config, SEARCH).lists() == ([], [])


def test_they_are_there_after_a_restart():
    config, _recovered = Config.load()
    make(config, words=["hook"])
    config.save()
    assert said(make(Config.load()[0]).lists()[0]) == ["hook"]


@pytest.fixture
def page(qtbot, config):
    window = QWidget()
    window.config = config
    column = QVBoxLayout(window)
    window.box = ScopedFilterBox("Search…", debounce_ms=0)
    column.addWidget(window.box)
    column.addStretch(1)
    window.listed = attach(window.box, window, SEARCH)
    window.resize(500, 600)
    qtbot.addWidget(window)
    window.show()
    window.box.setFocus()
    return window


def rows(page):
    items = [page.listed.rows.item(i) for i in range(page.listed.rows.count())]
    return [i.data(_ENTRY)["words"] if i.data(_ENTRY) else f"[{i.data(_LABEL)}]" for i in items]


def click(page, qtbot, text, *, right=None):
    row = page.listed.rows.visualItemRect(page.listed.rows.item(rows(page).index(text)))
    at = QPoint(row.right() - right, row.center().y()) if right else QPoint(row.left() + 20, row.center().y())
    qtbot.mouseClick(page.listed.rows.viewport(), Qt.MouseButton.LeftButton, pos=at)


def test_a_click_into_the_box_lists_them_and_picking_one_runs_it(page, qtbot):
    make(page.config, words="abcdefg")
    entered = []
    page.box.returnPressed.connect(lambda: entered.append(page.box.text()))
    qtbot.mouseClick(page.box, Qt.MouseButton.LeftButton)
    assert page.listed.isVisible() and rows(page) == ["[Recent]", *"gfedc", "[Earlier]", "b", "a"]
    assert page.listed.y() >= page.box.geometry().bottom(), "under the box, not over it"
    click(page, qtbot, "b")
    assert entered == ["b"] and page.listed.isHidden()
    assert make(page.config).lists()[0][0]["words"] == "b" and make(page.config).lists()[0][0]["uses"] == 2


def test_only_a_search_that_led_somewhere_is_kept(page, qtbot):
    qtbot.keyClicks(page.box, "hoo")
    assert page.config.search_history == {}
    qtbot.keyClicks(page.box, "k")
    page.listed.used("a result was opened")
    page.listed.used("and another")
    assert [(e["words"], e["uses"]) for e in page.config.search_history[SEARCH]] == [("hook", 1)]


def test_typing_narrows_and_the_keyboard_picks(page, qtbot):
    make(page.config, words=["Hook", "Hockey", "Taxi"])
    qtbot.keyClicks(page.box, "ho")
    assert rows(page) == ["Hockey", "Hook"] and page.listed.clear_btn.isHidden()
    qtbot.keyClick(page.box, Qt.Key.Key_Down)
    qtbot.keyClick(page.box, Qt.Key.Key_Down)
    qtbot.keyClick(page.box, Qt.Key.Key_Return)
    assert page.box.text() == "Hook" and page.listed.isHidden()
    page.box.clear()
    qtbot.keyClick(page.box, Qt.Key.Key_Down)
    assert page.listed.isVisible()
    qtbot.keyClick(page.box, Qt.Key.Key_Escape)
    assert page.listed.isHidden()


def test_the_order_the_cross_and_clear(page, qtbot):
    make(page.config, words=["a", "a", "b", *"cdefg"])
    page.listed.open_for()
    assert rows(page)[-2:] == ["b", "a"]
    click(page, qtbot, "[Earlier]")
    assert rows(page)[-2:] == ["a", "b"] and page.config.search_history_order == MOST_USED
    click(page, qtbot, "g", right=16)
    assert "g" not in rows(page) and page.listed.isVisible() and page.box.text() == ""
    page.listed.clear_btn.click()
    assert page.config.search_history[SEARCH] == [] and page.listed.isHidden()


def test_a_click_elsewhere_closes_it(page, qtbot):
    make(page.config, words=["a"])
    page.listed.open_for()
    qtbot.mouseClick(page, Qt.MouseButton.LeftButton, pos=QPoint(400, 580))
    assert page.listed.isHidden()


def test_turned_off_nothing_is_kept_or_shown(page, qtbot):
    make(page.config, words=["a"])
    page.config.search_history_enabled = False
    qtbot.mouseClick(page.box, Qt.MouseButton.LeftButton)
    assert page.listed.isHidden()
    make(page.config, words=["b"])
    assert said(page.config.search_history[SEARCH]) == ["a"]


def test_what_is_painted(page, qtbot):
    """The letters typed are marked, the remove button shows only on the row pointed at."""
    make(page.config, words=["Hook", "Shook"])
    page.box.setText("ook")
    page.listed.open_for("ook")
    listed = page.listed.rows

    def painted(i, x_from, x_to):
        area, image = listed.visualItemRect(listed.item(i)), listed.viewport().grab().toImage()
        return {image.pixelColor(x, y).rgb() for x in range(area.left() + x_from, area.left() + x_to)
                for y in range(area.top() + 2, area.bottom() - 1)}
    width = listed.viewport().width()
    assert len(painted(0, width - 26, width - 8)) == 1, "no remove button on a row you don't point at"
    marked = painted(0, 10, 60)
    listed.setCurrentRow(0)
    assert len(painted(0, width - 26, width - 8)) > 1
    page.listed.open_for("")
    listed.clearSelection()
    assert marked - painted(1, 10, 60), "a mark behind the letters"


def test_opening_what_the_guide_found_keeps_the_search(view, qtbot):  # noqa: F811
    view.on_now_search.setText("hockey")
    qtbot.waitUntil(lambda: any(r.title == "Hockey" for r in view.on_now_list.rows))
    assert GUIDE not in view.config.search_history
    view.on_now_list.picked.emit(next(r for r in view.on_now_list.rows if r.title == "Hockey"))
    assert said(view.config.search_history[GUIDE]) == ["hockey"]
