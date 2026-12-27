"""The guide's Always On tab: which channels it lists, how they read, and in what order."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import QPoint, Qt

from streamselect.core.always_on import (
    EVERY, NAME, NOT_GROUPED, SIZE, WATCHED, arrange, by_group, group_name, is_always_on, loop_title,
)
from streamselect.core.config import Config
from streamselect.core.database import Database
from streamselect.core.guide_shows import GuideChannel
from streamselect.data.layer import Data
from streamselect.gui.epg_view import ALWAYS_ON, EpgView
from streamselect.gui.guide_rows import CHANNEL, HEADER
from tests.library_builder import seed


@pytest.mark.parametrize("collection, name", [
    ("24/7 COMEDY VIP", "Comedy"), ("UK| 24/7 MOVIES & SERIES", "Movies & Series"),
    ("24/7 PRIME VIDEO ᴿᴬᵂ ⁶⁰ᶠᵖˢ", "Prime Video"), ("ASIA | 24/7 BANGAL/BANGAL", "Bangal"),
    ("24/7 KIDS/FAMILY VIP", "Kids & Family"), ("PT| 24/7", "Portugal"), ("ARABIC 24/7 4K UHD 3840P", "Arabic"),
    ("", "Other")])
def test_a_collection_reads_as_a_group(collection, name):
    assert group_name(collection) == name


@pytest.mark.parametrize("stored, title", [
    ("24/7 STAR TREK LOWER DECKS", "Star Trek Lower Decks"), ("247 SHIRLEY TEMPLE", "Shirley Temple"),
    ("24/7 CSI NY", "CSI NY"), ("24/7 MR ROBOT", "Mr Robot"), ("24/7 TYLER PERRY'S HOUSE", "Tyler Perry's House"),
    ("24/7 The IT Crowd", "The IT Crowd"), ("24/7", "24/7")])
def test_a_channel_reads_as_what_it_plays(stored, title):
    assert loop_title(stored) == title


def test_sports_networks_that_never_stop_are_not_loops():
    assert is_always_on("24/7 ALF", "KIDS") and is_always_on("ALF", "24/7 COMEDY")
    assert not is_always_on("UFC 24/7", "PPV / UFC") and not is_always_on("NEWS 1247", "NEWS")
    assert is_always_on("24/7 FORMULA 1 DRIVE TO SURVIVE", "24/7 DRAMA VIP")


def chan(cid, title, plays=0):
    return GuideChannel(cid, title, name=title, play_count=plays)


def groups():
    return by_group([("24/7 COMEDY", chan("a", "24/7 ALF")), ("24/7 COMEDY", chan("b", "24/7 CHEERS", 4)),
                     ("24/7 COMEDY", chan("c", "ALF", 1)), ("24/7 COMEDY", chan("d", "24/7 BECKER")),
                     ("24/7 DRAMA", chan("e", "24/7 HOUSE", 9)), ("24/7 DRAMA", chan("f", "24/7 ALF"))])


def listed(found):
    return [(g.name, [x.title for x in g.loops]) for g in found]


def test_the_most_watched_come_first_and_the_rest_a_to_z():
    assert listed(arrange(groups(), order=WATCHED, groups_order=WATCHED)) == [
        ("Drama", ["House", "Alf"]), ("Comedy", ["Cheers", "Alf", "Becker"])]
    assert listed(arrange(groups(), order=NAME, groups_order=SIZE)) == [
        ("Comedy", ["Alf", "Becker", "Cheers"]), ("Drama", ["Alf", "House"])]


def test_not_grouped_is_one_list_with_a_title_once():
    (every,) = arrange(groups(), order=NAME, groups_order=NOT_GROUPED)
    assert every.code == EVERY and [x.title for x in every.loops] == ["Alf", "Becker", "Cheers", "House"]
    assert {c.id for c in every.loops[0].channels} == {"a", "c", "f"}
    (only,) = arrange(groups(), order=NAME, groups_order=NOT_GROUPED, only="drama")
    assert [x.title for x in only.loops] == ["Alf", "House"]


def test_a_search_narrows_every_group_and_a_groups_name_lists_all_of_it():
    assert listed(arrange(groups(), order=NAME, groups_order=NAME, words="alf")) == [("Comedy", ["Alf"]), ("Drama", ["Alf"])]
    assert listed(arrange(groups(), order=NAME, groups_order=NAME, words="drama")) == [("Drama", ["Alf", "House"])]


@pytest.fixture
def library(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'guide.db'}")
    db.create_tables()
    with seed(db) as lib:
        lib.source("off", active=False)
        for name, category, plays, extra in (
                ("24/7 ALF", "24/7 COMEDY VIP", 0, {}), ("24/7 ALF", "24/7 COMEDY VIP", 1, {}),
                ("24/7 CHEERS", "24/7 COMEDY VIP", 5, {}), ("24/7 HOUSE", "24/7 DRAMA VIP", 0, {}),
                ("24/7 GONE", "24/7 DRAMA VIP", 0, {"source": "off"}),
                ("24/7 HIDDEN", "24/7 DRAMA VIP", 0, {"is_hidden": True}),
                ("NEWS ONE", "NEWS", 0, {}), ("UFC 24/7", "SPORT", 0, {})):
            channel = lib.channel(name, media_type="live", category=category, play_count=plays, **extra)
            channel.detected_title = name
    return db


@pytest.fixture
def view(qtbot, library, tmp_path, monkeypatch):
    config = Config(config_dir=tmp_path)
    config.epg_filter_state = {"tab": "Always On"}
    monkeypatch.setattr(EpgView, "_load_provider_ids", lambda self: setattr(self, "_provider_ids", ["p"]))
    monkeypatch.setattr(EpgView, "_recording_progress_rows", lambda self: [])
    made = EpgView(config, library, MagicMock())
    qtbot.addWidget(made)
    made.resize(1100, 640)
    made.show()
    made.on_activate()
    qtbot.waitUntil(lambda: made._loop_groups != [])
    yield made
    made.on_deactivate()


def shown(view):
    return [r.label for r in view.always_on_list.rows if r.label]


def test_the_read_leaves_out_hidden_channels_and_sources(library, tmp_path):
    page = Data(library).guide.always_on_page(Config(config_dir=tmp_path))
    names = sorted(f["name"] for f in page["channel_fields"].values())
    assert names == ["24/7 ALF", "24/7 ALF", "24/7 CHEERS", "24/7 HOUSE"]


def test_the_tab_lists_the_loops_and_remembers_the_order(view):
    assert view.tab_bar.currentIndex() == ALWAYS_ON
    assert shown(view) == ["Comedy", "Cheers", "Alf", "Drama", "House"]
    assert view.always_on_stats.text() == "3 always on"
    view._order_always_on("always_on_sort", NAME)
    assert shown(view)[:3] == ["Comedy", "Alf", "Cheers"]
    assert view.always_on_order_btn.text() == "Order: A to Z"
    assert view.config.epg_filter_state["always_on_sort"] == NAME


def test_a_search_an_unticked_group_and_a_collapsed_one(view, qtbot):
    view._tick_group("drama", False)
    qtbot.waitUntil(lambda: "Drama" not in shown(view))
    assert view.always_on_stats.text() == "2 always on, 1 group not listed"
    view._collapse_loop_groups({"comedy": True})
    assert shown(view) == ["Comedy"]
    view.always_on_search.setText("alf")
    qtbot.waitUntil(lambda: shown(view) == ["Comedy", "Alf"])


def test_clicking_the_other_channels_lists_them_and_double_click_plays(view, qtbot):
    lst = view.always_on_list
    i, row = next((i, r) for i, r in enumerate(lst.rows) if r.label == "Alf")
    assert row.count == 1
    index = lst.model().index(i)
    box = lst.rows_delegate.box(lst.visualRect(index), index, lst.font())
    qtbot.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=box.more.center())
    assert len([r for r in lst.rows if r.kind == CHANNEL and not r.label]) == 2
    played = []
    view._play_channel = played.append
    lst.played.disconnect()
    lst.played.connect(lambda r: view._play_channel(r.channel_id))
    qtbot.mouseDClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=box.title.center())
    assert played == [row.channel_id]


def test_a_row_is_painted_from_the_left_edge_with_nothing_overlapping(view):
    lst = view.always_on_list
    lst.toggled.emit(next(r for r in lst.rows if r.label == "Alf"))
    drawn = {}
    lst.rows_delegate._elided, before = (
        lambda p, rect, text, *a, **k: drawn.setdefault(text, rect), lst.rows_delegate._elided)
    try:
        view.grab()
    finally:
        lst.rows_delegate._elided = before
    assert drawn["Cheers"].left() < drawn["24/7 ALF"].left() < 60, "a title starts at the edge, its channels a step in"
    for i, row in enumerate(lst.rows):
        if row.kind == HEADER:
            continue
        index = lst.model().index(i)
        rect = lst.visualRect(index)
        box = lst.rows_delegate.box(rect, index, lst.font())
        parts = [r for r in (box.title, box.more, box.quality) if not r.isEmpty()]
        assert all(rect.contains(r) for r in parts)
        assert all(a.right() < b.left() for a, b in zip(parts, parts[1:]))
        assert lst.rows_delegate.part_at(rect, index, lst.font(), QPoint(box.title.left() + 2, rect.center().y())) not in (
            "hide", "record", "more")
