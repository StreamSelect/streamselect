"""Alerts for movies and series have the TV guide's editor: how the words combine, words
that rule a title out, and which of the two kinds (owner, 2026-12-27). An alert made before
that keeps matching as it did until it is edited."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from streamselect.core.config import Config
from streamselect.core.database import ChannelDB, Database
from streamselect.core.vod_watch_alert_manager import VodWatchAlertManager, _matches_rule, one_search
from streamselect.gui.vod_watch_alert_dialog import ManageVodAlertsDialog, WatchForDialog
from tests.library_builder import seed

OLD = {"text": "Love, Actually", "match_type": "any", "created": "old", "alerted_ids": [], "viewed_ids": []}


def _new(**over) -> dict:
    return {"text": "Evil Dead", "match_type": "any", "created": "r1", "whole_word": True, "exclude": [],
            "match_mode": "phrase", "alerted_ids": [], "viewed_ids": [], **over}


def test_an_alert_made_before_matches_as_it_did():
    assert _matches_rule("", "Love, Actually (2003)", "movie", OLD)
    assert _matches_rule("", "Dragonfly", "movie", {**OLD, "text": "Dragon"}), "anywhere in the title"
    assert one_search(OLD)


@pytest.mark.parametrize("title,kind,over,hit", [
    ("Evil Dead Rise", "movie", {}, True),
    ("Making of Evil Dead", "movie", {"exclude": ["making of"]}, False),
    ("Medieval Deadline", "movie", {}, False),
    ("Dune", "movie", {"text": "Evil Dead, Dune", "match_mode": "any"}, True),
    ("Evil Dead Rise", "movie", {"match_type": "series"}, False),
    ("Evil Dead Rise", "live", {}, False),
])
def test_a_new_alert_matches_as_its_editor_says(title, kind, over, hit):
    assert _matches_rule("", title, kind, _new(**over)) is hit


def test_the_window_makes_the_alert_it_shows(qtbot):
    dlg = WatchForDialog()
    qtbot.addWidget(dlg)
    dlg.show()
    ed, made = dlg.editor, []
    dlg.rule_added.connect(made.append)
    assert not ed.add_btn.isEnabled()
    assert ed.kind_chips["movie"].isVisible() and not ed.description_chip.isVisible()
    assert "counting" not in ed.summary_label.text() and "movies and series" in ed.summary_label.text()
    ed.include_input.setText("Dune, Severance")
    ed.exclude_input.setText("trailer")
    ed.mode_chips["any"].click()
    ed.kind_chips["movie"].click()                 # off: series only
    assert ed.kind() == "series" and "series only" in ed.summary_label.text()
    ed.kind_chips["series"].click()                # the last one off turns the other on
    assert ed.kind() == "movie"
    ed.add_btn.click()
    assert {k: made[0][k] for k in ("text", "match_type", "match_mode", "whole_word", "exclude")} == {
        "text": "Dune, Severance", "match_type": "movie", "match_mode": "any", "whole_word": True,
        "exclude": ["trailer"]}


def test_edit_opens_the_alert_and_saves_over_it(qtbot, tmp_path, monkeypatch):
    config = Config(config_dir=tmp_path)
    config.add_vod_watch_alert({**OLD, "text": "Dune", "alerted_ids": ["a"]})
    manage = ManageVodAlertsDialog(config)
    qtbot.addWidget(manage)
    edited = []
    manage.rule_edited.connect(edited.append)

    def _use(dialog):
        qtbot.addWidget(dialog)
        assert dialog.editor.include_input.text() == "Dune" and not dialog.editor.whole_word_chip.is_enabled()
        dialog.editor.exclude_input.setText("trailer")
        dialog.editor.add_btn.click()
    monkeypatch.setattr(WatchForDialog, "exec", _use)
    from PyQt6.QtWidgets import QPushButton
    next(b for b in manage.findChildren(QPushButton) if b.text() == "Edit").click()
    rule, = config.get_vod_watch_alerts()
    assert rule["created"] == "old" and rule["exclude"] == ["trailer"] and rule["alerted_ids"] == ["a"]
    assert edited and edited[0]["created"] == "old"


def test_after_an_edit_the_matches_are_the_new_ones_and_unseen_ones_stay_new(qtbot, tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'a.db'}")
    db.create_tables()
    with seed(db) as lib:
        lib.source("p1")
    with db.session_scope() as s:
        for i, title in (("seen", "Dune"), ("fresh", "Dune Part Two"), ("other", "Severance"), ("gone", "Dune trailer")):
            s.add(ChannelDB(id=i, channel_key=i, source_id=i, provider_id="p1", name=title, detected_title=title,
                            media_type="movie", category=""))
    config = Config(config_dir=tmp_path)
    config.add_vod_watch_alert(_new(text="Dune, Severance", match_mode="any", exclude=["trailer"],
                                    alerted_ids=["seen", "fresh", "gone"], viewed_ids=["seen"]))
    said = MagicMock()
    manager = VodWatchAlertManager(db=db, config=config, notifications=said)
    with qtbot.waitSignal(manager.new_matches_found, timeout=3000):
        manager.rebase_rule(config.get_vod_watch_alerts()[0])
    rule, = config.get_vod_watch_alerts()
    assert set(rule["alerted_ids"]) == {"seen", "fresh", "other"} and set(rule["viewed_ids"]) == {"seen", "other"}
    said.show.assert_not_called()
    manager.shutdown()
    db.close()


def test_view_lists_what_an_alert_found_when_no_search_would():
    from streamselect.gui import main_window_alerts as mod
    mixin = next(c for c in vars(mod).values() if isinstance(c, type) and "_show_found_by" in vars(c))
    rules = [_new(exclude=["trailer"], alerted_ids=["a", "b"]), {**OLD, "created": "old"}]
    host = SimpleNamespace(config=SimpleNamespace(get_vod_watch_alerts=lambda: rules), _activate_context_filter=MagicMock())
    assert mixin._show_found_by(host, "r1") is True
    host._activate_context_filter.assert_called_once_with("Alert: Evil Dead", _details_id_filter={"a", "b"})
    assert mixin._show_found_by(host, "old") is False
