"""The app's own timings and limits (core/app_tuning.py) and their Settings rows."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QApplication, QGroupBox

from streamselect.gui.advanced_toggle import AdvancedToggle
from streamselect.core import app_tuning, epg_utils, tray_state
from streamselect.core.source_staleness import is_probably_stale

NOW = datetime(2026, 12, 25, 12, 0)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _shipped_defaults():
    app_tuning.use({})
    yield
    app_tuning.use({})


@pytest.fixture
def dialog(qapp):
    from streamselect.core.config import Config
    from streamselect.gui.settings_dialog import SettingsDialog
    from tests.conftest import destroy_widget

    dlg = SettingsDialog(Config())
    dlg.resize(dlg.minimumWidth(), 600)
    dlg.show()
    qapp.processEvents()
    yield dlg
    destroy_widget(dlg)


def test_every_default_is_in_its_own_range_and_on_a_real_page():
    from streamselect.gui.settings_dialog import SECTIONS
    pages = {s[0] for s in SECTIONS}
    for spec in app_tuning.SPECS:
        assert spec.lo <= spec.default <= spec.hi and spec.group in pages, spec.key


def test_a_choice_counts_where_the_value_is_used():
    hours = lambda n: NOW + timedelta(hours=n)  # noqa: E731
    items = [tray_state.TrayItem(hours(n), f"Show {n}", "", "view:epg") for n in range(1, 21)]
    assert epg_utils.epg_status("x", hours(30), NOW) == "current"
    assert is_probably_stale(hours(-30), NOW)
    assert len(tray_state.menu_items(items, NOW)) == 5
    app_tuning.use({"guide_ending_soon": [48, 24], "source_stale": [48, 24],
                    "tray_items": [20, 5], "tray_ahead": [3, 12]})
    assert epg_utils.epg_status("x", hours(30), NOW) == "soon"
    assert not is_probably_stale(hours(-30), NOW)
    assert [i.title for i in tray_state.menu_items(items, NOW)] == ["Show 1", "Show 2", "Show 3"]


def test_the_end_of_play_margin_follows_the_setting():
    from streamselect.gui.playback_start_watch import dropped_mid_stream
    assert dropped_mid_stream(5310, 5400)
    app_tuning.use({"play_end_margin": [120, 60]})
    assert not dropped_mid_stream(5310, 5400)


def test_only_what_was_set_is_stored_and_a_key_from_another_version_is_ignored():
    stored = {"gone_since": [1, 2]}
    app_tuning.set_choice(stored, "tray_items", 5)
    assert stored["tray_items"] == [5, 5], "set to today's default is still the user's choice"
    app_tuning.use(stored)
    assert app_tuning.value("tray_items") == 5 and app_tuning.value("tray_ahead") == 12


def test_the_rows_edit_reset_save_and_take_effect(dialog):
    rows = dialog._app_tuning_rows
    row = rows.rows["tray_items"]
    row.editor.setValue(9)
    assert row.note.text() == "default 5 of each kind"
    dialog._save_values()
    assert dialog.config.app_tuning_overrides == {"tray_items": [9, 5]}
    assert app_tuning.value("tray_items") == 9
    row.reset.click()
    assert row.editor.value() == 5 and row.extra.isHidden()
    dialog._save_values()
    assert dialog.config.app_tuning_overrides == {} and app_tuning.value("tray_items") == 5


def test_each_page_draws_its_rows_whole_and_in_order(dialog, qapp):
    """Painted places: every value inside its box, below the row before it, not cut off."""
    rows = dialog._app_tuning_rows
    for row in range(dialog._nav.count()):
        dialog._nav.set_current_row(row)
        for _ in range(5):
            qapp.processEvents()
        page = dialog._nav.page(row)
        for toggle in page.findChildren(AdvancedToggle):
            toggle.click()
        for _ in range(5):
            qapp.processEvents()
        mine = [r for r in rows.rows.values() if page.isAncestorOf(r.box)]
        boxes = [b for b in page.findChildren(QGroupBox) if b.title() == "Timings and limits"]
        assert len(boxes) == bool(mine)
        bottom = 0
        for r in mine:
            top = r.box.mapTo(boxes[0], QPoint(0, 0)).y()
            assert top >= bottom and r.editor.width() >= r.editor.minimumSizeHint().width()
            assert boxes[0].rect().contains(r.editor.mapTo(boxes[0], r.editor.rect().bottomRight()))
            bottom = top + r.box.height()


def test_technical_values_wait_behind_advanced_and_find_opens_it(dialog, qapp):
    nav = dialog._nav
    page = nav.page(nav.index_of("playback"))
    box = next(b for b in page.findChildren(QGroupBox) if b.title() == "Timings and limits")
    everyday, technical = (dialog._app_tuning_rows.rows[k] for k in ("wait_give_up", "reconnect_wait"))
    assert not everyday.box.isHidden() and box.advanced_box.isHidden()
    nav.reveal(nav.index_of("playback"), technical.editor)
    qapp.processEvents()
    assert technical.editor.isVisible()
    assert technical.box.mapTo(box, QPoint(0, 0)).y() > everyday.box.mapTo(box, QPoint(0, 0)).y()
    box.advanced_toggle.click()
    assert not technical.editor.isVisible()


def test_a_length_in_hours_and_minutes_is_edited_as_one(dialog):
    row = dialog._app_tuning_rows.rows["event_length"]
    assert row.editor.text() == "4 h 00 min"
    row.editor.setTime(row.editor.time().addSecs(90 * 60))
    dialog._save_values()
    assert dialog.config.app_tuning_overrides == {"event_length": [330, 240]}


def test_a_running_timer_takes_its_new_interval_when_settings_saves(dialog, qapp):
    from streamselect.gui.tuned_timer import TunedTimer
    changed, same = TunedTimer("sports_repaint", dialog), TunedTimer("tray_refresh", dialog)
    changed.start()
    assert changed.interval() == 60_000 and same.interval() == 300_000
    dialog._app_tuning_rows.rows["sports_repaint"].editor.setValue(20)
    dialog._save_values()
    assert changed.interval() == 20_000 and changed.isActive() and same.interval() == 300_000


def test_the_event_length_moves_every_place_that_asks():
    from types import SimpleNamespace
    from streamselect.core.event_datetime import event_is_on_now
    from streamselect.gui.epg_events_mixin import _classify_event
    start = NOW - timedelta(hours=5)
    dto = SimpleNamespace(always_available=False, start_time=start)
    assert not event_is_on_now(start, None, NOW) and _classify_event(dto, NOW) == "passed"
    app_tuning.use({"event_length": [360, 240]})
    assert event_is_on_now(start, None, NOW) and _classify_event(dto, NOW) == "active"


def test_the_player_and_its_failure_message_follow_the_reconnect_setting():
    from streamselect.core.players.mpv_args import stream_args
    from streamselect.gui.playback_start_watch import opening_after_ticks
    before = opening_after_ticks()
    app_tuning.use({"reconnect_wait": [200, 60]})
    assert any("reconnect_delay_max=200," in a for a in stream_args())
    assert opening_after_ticks() > before, "the failure is told only after the player gave up"


def test_a_short_cap_never_shows_more_than_the_section_has():
    from streamselect.gui.filter_group_row import capped_rows
    assert (capped_rows(40), capped_rows(41)) == (40, 30)
    app_tuning.use({"filter_capped_past": [10, 40], "filter_capped_to": [500, 30]})
    assert capped_rows(20) == 20


def test_the_improved_defaults_prompt_covers_both_kinds(qapp, owned_widgets):
    from streamselect.core.games import tuning
    from streamselect.gui.improved_defaults_dialog import ImprovedDefaultsDialog
    sports = {"hockey": {"usual_length": [180, 170]}}
    app = {"tray_items": [9, 4], "tray_ahead": [6, 10], "source_stale": [48, 24]}
    items = [*tuning.improved(sports), *app_tuning.improved(app)]
    assert [i.heading for i in items] == ["Hockey", "App", "App"]
    dlg = owned_widgets.own(ImprovedDefaultsDialog(items))
    dlg.take[1].setChecked(True)
    dlg.apply_to(sports, True, app)
    assert "tray_ahead" not in app, "taken: follows the default again"
    assert app["tray_items"] == [9, 5] and app["source_stale"] == [48, 24]
    assert not tuning.improved(sports) and not app_tuning.improved(app), "nothing asked twice"
