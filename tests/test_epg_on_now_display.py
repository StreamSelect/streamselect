"""The Guide's On Now tab: one row per show under its country.

Covers what the tab must keep doing: channel fields come from what ingestion
stored (never parsed at draw time), countries collapse and stay collapsed, the
"All Types" choice is remembered, hidden and excluded channels are left out,
and each row's buttons act on that row's own channel and window.
"""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QStyle, QStyleOptionViewItem, QTreeWidget, QTreeWidgetItem

from streamselect.core.epg_utils import now_utc
from streamselect.gui import theme as _theme
from streamselect.gui.guide_rows import HEADER, SHOW
from tests.conftest import add_guide_channel, destroy_widget, make_on_now_host, with_programme_render_fields

_PARSER = "streamselect.core.channel_name_utils.parse_channel_name"


@with_programme_render_fields
class _Prog:
    def __init__(self, channel_db_id="ch1", title="Test Show", is_live=False):
        now = now_utc()
        self.channel_db_id = channel_db_id
        self.channel_epg_id = channel_db_id
        self.title = title
        self.start_time = now - timedelta(minutes=10)
        self.stop_time = now + timedelta(minutes=50)
        self.is_live = is_live
        self.is_new = False


@pytest.fixture
def make_host(qapp):
    made = []

    def _make(**config_fields):
        host = make_on_now_host(**config_fields)
        made.append(host)
        return host

    yield _make
    destroy_widget(*made)


def _headings(host):
    return [(r.label, r.count) for r in host.on_now_list.rows if r.kind == HEADER]


def _shows(host):
    return [r for r in host.on_now_list.rows if r.kind == SHOW]


def _us(host, *channels):
    for cid, title in channels:
        add_guide_channel(host, cid, title, name=f"US ★ {title}", prefix="US")


def _row_of(host, kind):
    return next(i for i, r in enumerate(host.on_now_list.rows) if r.kind == kind)


def _shown(host):
    host.resize(1000, 600)
    host.on_now_list.resize(900, 500)
    host.stack.resize(1000, 600)
    host.show()
    host.stack.show()
    return host.on_now_list


def _box(view, i):
    index = view.model().index(i)
    return view.rows_delegate.box(view.visualRect(index), index, view.font())


# ── stored channel fields ────────────────────────────────────────────────


def test_the_country_and_channel_come_from_the_stored_fields(make_host):
    host = make_host()
    _us(host, ("ch1", "CNN International"))
    with patch(_PARSER, side_effect=AssertionError("parsed at draw time")):
        host._render_on_now([_Prog("ch1", "Breaking News")])
    assert _headings(host) == [("United States", 1)]
    assert _shows(host)[0].channel.title == "CNN International"


def test_a_channel_with_nothing_stored_is_listed_by_its_name_under_other(make_host):
    host = make_host()
    host._channel_name_map["ch2"] = "Mystery Channel"
    with patch(_PARSER, side_effect=AssertionError("parsed at draw time")):
        host._render_on_now([_Prog("ch2", "Episode 1")])
    assert _headings(host) == [("Other", 1)]
    assert _shows(host)[0].channel.title == "Mystery Channel"


def test_a_category_you_set_wins_over_the_stored_prefix(make_host):
    host = make_host(epg_category_overrides={"ch3": "ESPN"})
    _us(host, ("ch3", "ESPN SportsCenter"))
    host._render_on_now([_Prog("ch3", "SportsCenter")])
    assert _headings(host) == [("ESPN", 1)]


def test_category_full_names_class_attr_deleted():
    from streamselect.gui.epg_view import EpgView
    assert not hasattr(EpgView, "_CATEGORY_FULL_NAMES")


# ── countries ────────────────────────────────────────────────────────────


def test_each_country_is_a_heading_with_its_count_a_to_z(make_host):
    host = make_host()
    _us(host, ("ch1", "CNN"), ("ch2", "Fox News"))
    add_guide_channel(host, "ch3", "BBC One", prefix="UK")
    host._render_on_now([_Prog("ch1", "One"), _Prog("ch2", "Two"), _Prog("ch3", "Three")])
    assert _headings(host) == [("United Kingdom", 1), ("United States", 2)]


def test_headings_are_not_among_the_selected_rows(make_host):
    host = make_host()
    _us(host, ("ch1", "CNN"))
    host._render_on_now([_Prog("ch1")])
    host.on_now_list.selectAll()
    assert [r.kind for r in host.on_now_list.selected_rows()] == [SHOW]


def test_a_collapsed_country_is_remembered(make_host):
    host = make_host()
    _us(host, ("ch1", "CNN"))
    host._render_on_now([_Prog("ch1")])
    assert _shows(host), "countries start expanded"

    host._on_now_toggled(host.on_now_list.rows[0])
    assert host.config.epg_filter_state["on_now_group_collapsed"] == {"US": True}

    host._render_on_now([_Prog("ch1")])
    assert not _shows(host), "the next reload keeps it collapsed"


def test_opening_a_shows_channels_does_not_collapse_anything(make_host):
    host = make_host()
    _us(host, ("ch1", "CNN"), ("ch2", "CNN 2"))
    host._render_on_now([_Prog("ch1", "News"), _Prog("ch2", "News")])
    host._on_now_toggled(_shows(host)[0])
    assert "on_now_group_collapsed" not in host.config.epg_filter_state


def test_known_categories_are_codes_not_headings(make_host):
    host = make_host()
    _us(host, ("ch1", "CNN"))
    host._render_on_now([_Prog("ch1")])
    known = host._known_categories()
    assert "US" in known and "United States" not in known


# ── the "All Types" dropdown ─────────────────────────────────────────────


def _two_types(host):
    _us(host, ("ch1", "CNN International"), ("ch2", "Disney Junior"))
    host._render_on_now([_Prog("ch1", "Breaking News"), _Prog("ch2", "Cartoon Hour")])


def test_the_type_dropdown_counts_each_channel_once(make_host):
    host = make_host()
    _us(host, ("ch1", "CNN International"), ("ch2", "Disney Junior"), ("ch3", "Local Access 12"))
    host._render_on_now([_Prog("ch1", "A"), _Prog("ch2", "B"), _Prog("ch3", "C")])
    assert host.on_now_type_dropdown.groups == {"News": 1, "Kids": 1, "Other": 1}


def test_the_type_filter_composes_with_search(make_host):
    host = make_host()
    _two_types(host)
    host.on_now_type_dropdown.selected_groups = {"News"}
    host._apply_on_now_filters()
    assert [r.channel.title for r in _shows(host)] == ["CNN International"]
    assert _headings(host) == [("United States", 1)]

    host.on_now_search.setText("cartoon")
    host._apply_on_now_filters()
    assert host.on_now_list.rows == [], "a country with nothing left has no heading"


def test_the_type_choice_is_saved(make_host):
    host = make_host()
    _two_types(host)
    host.on_now_type_dropdown.selected_groups = {"News"}
    host.on_now_type_dropdown.filter_changed.emit()
    assert host.config.epg_filter_state["on_now_type_filter"] == ["News"]


def test_the_saved_type_choice_is_restored_on_first_load(make_host):
    host = make_host(epg_filter_state={"on_now_type_filter": ["News"]})
    _two_types(host)
    assert host.on_now_type_dropdown.get_selected() == ["News"]


# ── what a row does ──────────────────────────────────────────────────────


def test_a_heading_neither_plays_nor_selects(make_host, qtbot):
    host = make_host()
    _us(host, ("ch1", "CNN"))
    host._render_on_now([_Prog("ch1")])
    view = _shown(host)
    at = view.visualRect(view.model().index(_row_of(host, HEADER))).center()
    view.setCurrentIndex(view.model().index(_row_of(host, HEADER)))
    QTest.mouseDClick(view.viewport(), Qt.MouseButton.LeftButton, pos=at)
    host._play_channel.assert_not_called()
    host._emit_channel_selected.assert_not_called()
    host._show_hide_dialog.assert_not_called()


def test_a_show_row_selects_plays_and_offers_hide(make_host, qtbot):
    host = make_host()
    _us(host, ("ch1", "CNN"))
    host._render_on_now([_Prog("ch1", "News Hour")])
    view = _shown(host)
    i = _row_of(host, SHOW)

    view.setCurrentIndex(view.model().index(i))
    host._emit_channel_selected.assert_called_once_with("ch1")

    QTest.mouseDClick(view.viewport(), Qt.MouseButton.LeftButton, pos=_box(view, i).title.center())
    host._play_channel.assert_called_once_with("ch1")

    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=_box(view, i).hide.center())
    host._show_hide_dialog.assert_called_once_with("News Hour", "ch1", "CNN", "US")


def test_the_record_button_schedules_this_rows_exact_window(make_host, qtbot):
    host = make_host()
    host.on_now_list.rows_delegate.can_record = True
    _us(host, ("ch1", "CNN"))
    prog = _Prog("ch1", "The Match", is_live=True)
    host._render_on_now([prog])
    view = _shown(host)
    at = _box(view, _row_of(host, SHOW)).record.center()
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=at)
    host._host.return_value.schedule_recording_from_programme.assert_called_once_with(
        "ch1", prog.start_time, prog.stop_time, "The Match")


def _recording(state="recording"):
    from streamselect.core.recording_manager import RecordingProgress
    now = now_utc()
    return RecordingProgress(
        recording_id="r1", channel_id="ch1", channel_name="ch1",
        programme_title="The Match", state=state,
        starts_at=now - timedelta(minutes=10), ends_at=now + timedelta(minutes=50),
        recorded_bytes=0, dest_path="", error=None, waiting_for_slot=False,
    )


def _icons_painted(view, i, monkeypatch, *, pointed):
    seen = []
    monkeypatch.setattr(view.rows_delegate, "_icon", lambda p, area, role, colour: seen.append((role, colour)))
    option = QStyleOptionViewItem()
    option.initFrom(view)
    index = view.model().index(i)
    option.rect = view.visualRect(index)
    if pointed:
        option.state |= QStyle.StateFlag.State_MouseOver
    else:
        option.state &= ~(QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected)
    surface = QPixmap(view.size())
    painter = QPainter(surface)
    view.rows_delegate.paint(painter, option, index)
    painter.end()
    return seen


def test_the_record_mark_shows_on_the_pointed_row(make_host, monkeypatch):
    host = make_host()
    host.on_now_list.rows_delegate.can_record = True
    _us(host, ("ch1", "CNN"))
    host._render_on_now([_Prog("ch1", "The Match")])
    view = _shown(host)
    i = _row_of(host, SHOW)
    assert _icons_painted(view, i, monkeypatch, pointed=False) == []
    assert ("record", _theme.COLOR_ROW_META) in _icons_painted(view, i, monkeypatch, pointed=True)
    assert view.tip(view.rows[i], "record").startswith("Record this programme")


def test_a_recording_row_is_marked_without_pointing(make_host, monkeypatch):
    host = make_host()
    host.on_now_list.rows_delegate.can_record = True
    host._recording_progress_rows = lambda: [_recording()]
    _us(host, ("ch1", "CNN"))
    host._render_on_now([_Prog("ch1", "The Match")])
    view = _shown(host)
    i = _row_of(host, SHOW)
    assert _icons_painted(view, i, monkeypatch, pointed=False) == [("recording_active", _theme.COLOR_ERR)]
    assert "Recording" in view.tip(view.rows[i], "record")


def test_an_excluded_prefix_heard_in_another_language_stays(make_host):
    """Ledger D69: measured audio outranks the excluded prefix."""
    host = make_host(global_filter_excluded_prefixes=["NL"], global_filter_paused=False)
    for cid in ("heard", "guess"):
        add_guide_channel(host, cid, f"Channel {cid}", name=f"NL - Channel {cid}", prefix="NL")
    host._on_now_exempt_ids = {"heard"}
    host._render_on_now([_Prog("heard", "Film"), _Prog("guess", "Other film")])
    assert [r.channel.title for r in _shows(host)] == ["Channel heard"]


def test_a_hidden_category_is_left_out(make_host):
    host = make_host(epg_hidden_prefixes=["US"])
    _us(host, ("ch1", "CNN"))
    add_guide_channel(host, "ch3", "BBC One", prefix="UK")
    host._render_on_now([_Prog("ch1", "A"), _Prog("ch3", "B")])
    assert [r.channel.id for r in _shows(host)] == ["ch3"]


# ── the 2 s transfer tick ────────────────────────────────────────────────


def test_the_rec_tick_skips_a_hidden_list_and_unchanged_recordings(make_host, qapp):
    from streamselect.gui.epg_view import EpgView

    host = make_host()
    _us(host, ("ch1", "CNN"))
    host._render_on_now([_Prog("ch1", "The Match")])
    view = host.on_now_list
    view_host = SimpleNamespace(on_now_list=view, browse_list=QTreeWidget())
    recording = [_recording()]

    EpgView.refresh_recording_indicators(view_host, recording)
    assert view.model().recordings == [], "a list not on screen is left alone"

    _shown(host)
    qapp.processEvents()
    with patch.object(view.viewport(), "update") as redraw:
        EpgView.refresh_recording_indicators(view_host, recording)
        assert redraw.call_count == 1
        EpgView.refresh_recording_indicators(view_host, recording)
        assert redraw.call_count == 1, "nothing changed, nothing redrawn"
        EpgView.refresh_recording_indicators(view_host, [])
        assert redraw.call_count == 2
    destroy_widget(view_host.browse_list)


def test_the_browse_rec_tick_leaves_unchanged_rows_alone(qapp):
    """Re-setting every row each tick held the UI thread at ~35%."""
    from streamselect.gui.epg_widgets import _PROG_START_ROLE, _PROG_STOP_ROLE, refresh_rec_column

    now = now_utc()
    tree = QTreeWidget()
    tree.setColumnCount(2)
    item = QTreeWidgetItem(["x", ""])
    item.setData(0, Qt.ItemDataRole.UserRole, "ch1")
    item.setData(0, _PROG_START_ROLE, now - timedelta(minutes=10))
    item.setData(0, _PROG_STOP_ROLE, now + timedelta(minutes=50))
    tree.addTopLevelItem(item)
    tree.show()
    try:
        refresh_rec_column(tree, 1, [_recording()], now)
        changes = []
        tree.model().dataChanged.connect(lambda *a: changes.append(a))
        refresh_rec_column(tree, 1, [_recording()], now)
        assert changes == []
        refresh_rec_column(tree, 1, [], now)
        assert changes
    finally:
        destroy_widget(tree)


def test_a_code_that_names_no_place_is_under_other(qapp):
    host = make_on_now_host()
    try:
        add_guide_channel(host, "odd", "Odd One", region="ZZQ")
        add_guide_channel(host, "brand", "Brand", prefix="FOX")
        add_guide_channel(host, "area", "Area", prefix="LAT")
        assert [host._country_name(host._country_code(c)) for c in ("odd", "brand", "area")] == [
            "Other", "Other", "Latin America"]
    finally:
        destroy_widget(host)
