"""Settings that were fixed numbers, had no screen, or had one that changed nothing (2026-12-27).

"Network timeout" and "Reconnect attempts" were loaded and saved by the dialog and read by
nothing; the age at which a recent title is looked up again was a constant beside its box.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

from streamselect.core.config import Config
from streamselect.gui.settings_dialog import SettingsDialog


def test_the_failures_that_dim_and_hide_a_channel_are_the_user_s(tuned):
    from streamselect.core.repositories.stream_retry import _reliability_state_for as state

    assert [state(n) for n in (0, 1, 3, 6)] == ["ok", "flagged", "degraded", "dead"]
    tuned({"fails_dim": [2, 3], "fails_hide": [10, 6]})
    assert [state(n) for n in (1, 2, 6, 10)] == ["flagged", "degraded", "degraded", "dead"]


def test_messages_stay_as_long_as_asked_and_alerts_keep_their_own_time(qapp, tuned):
    from streamselect.core.notifications import NotificationManager

    tuned({"message_time": [200, 100]})
    manager = NotificationManager()
    plain = manager.show(title="Saved", message="", type="info", auto_dismiss_ms=6000)
    alert = manager.show(title="Starting", message="", type="info", auto_dismiss_ms=6000, alert="watch")
    try:
        assert manager.auto_dismiss_timers[plain].interval() == 12000
        assert manager.auto_dismiss_timers[alert].interval() == 6000
    finally:
        for nid in (plain, alert):
            manager.dismiss(nid)


def test_the_recording_window_opens_at_the_length_set(qapp, tuned):
    from streamselect.gui.record_window_dialog import RecordWindowDialog

    tuned({"record_minutes": [45, 120]})
    dlg = RecordWindowDialog("News", "One", SimpleNamespace(), now=datetime(2026, 12, 27, 20, 0))
    span = dlg._end_edit.dateTime().toPyDateTime() - dlg._start_edit.dateTime().toPyDateTime()
    dlg.close()
    assert span == timedelta(minutes=45)


def test_how_long_details_are_kept_is_what_the_box_says():
    from streamselect.core.metadata_manager import MetadataManager

    manager = MetadataManager(SimpleNamespace(get_all=lambda: []), None, SimpleNamespace(
        metadata_cache_ttl_days=5, metadata_old_content_ttl_days=200))
    now = datetime.now()

    def due(days, year):
        return manager._is_stale(SimpleNamespace(fetched_at=now - timedelta(days=days), year=year))

    assert due(10, now.year) and not due(10, now.year - 10) and due(201, now.year - 10)


def test_the_new_boxes_load_and_save(qapp, tmp_path):
    config = Config(config_dir=tmp_path, max_player_instances=7, tmdb_enrichment_enabled=False,
                    restricted_keywords=["late", "xxx"])
    dlg = SettingsDialog(config, parent=None)
    try:
        # A number the list doesn't offer is shown, not changed.
        assert dlg._streams_at_once_combo.currentText() == "7"
        assert dlg._adult_words_edit.text() == "late, xxx" and not dlg._tmdb_background_check.isChecked()
        dlg._save_values()
        assert (config.max_player_instances, config.restricted_keywords) == (7, ["late", "xxx"])
        dlg._streams_at_once_combo.setCurrentIndex(dlg._streams_at_once_combo.findData(0))
        dlg._adult_words_edit.setText("late, , late,after dark ")
        dlg._tmdb_background_check.setChecked(True)
        dlg._save_values()
        assert (config.max_player_instances, config.restricted_keywords, config.tmdb_enrichment_enabled) == (
            0, ["late", "after dark"], True)
        shown = {w.text() for w in dlg.findChildren(type(dlg._tmdb_test_result))}
        assert not shown & {"Network timeout:", "Reconnect attempts:"}
    finally:
        dlg.close()


def test_a_config_still_holding_a_removed_setting_opens(tmp_path):
    assert not hasattr(Config(config_dir=tmp_path, network_timeout=9, accent_color="#000000"), "network_timeout")
