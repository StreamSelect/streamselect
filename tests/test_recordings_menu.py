"""The Recordings section's menu: Watch | Stop, Extend | Open folder | Delete (owner, 2026-11-29)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QMessageBox, QWidget


@pytest.fixture()
def host(qapp, owned_widgets, tmp_path):
    h = owned_widgets.own(QWidget())
    h.config = MagicMock(recording_extend_minutes=15)
    for name in ("_watch_recording", "_cancel_recording", "_extend_recording", "_reveal_in_file_manager",
                 "status", "_refresh_transfer_sections"):
        setattr(h, name, MagicMock())
    return h


def _texts(menu):
    return ["—" if a.isSeparator() else a.text() for a in menu.actions()]


def test_a_finished_recording_offers_watch_folder_and_delete_last(host, tmp_path):
    from streamselect.gui.recordings_menu import build_recordings_menu
    f = tmp_path / "show.ts"
    f.write_bytes(b"x")
    menu = build_recordings_menu(host, "r1", "completed", str(f))
    assert _texts(menu) == ["Watch", "—", "Open recordings folder", "—", "Delete this recording…"]
    menu.actions()[2].trigger()
    host._reveal_in_file_manager.assert_called_once_with(str(f))


def test_a_running_recording_cannot_be_deleted(host, tmp_path):
    from streamselect.gui.recordings_menu import build_recordings_menu
    f = tmp_path / "live.ts"
    f.write_bytes(b"x")
    texts = _texts(build_recordings_menu(host, "r1", "recording", str(f)))
    assert texts == ["Watch", "—", "Stop recording", "Extend +15 min", "—", "Open recordings folder"]


@pytest.mark.parametrize("answer, kept", [(QMessageBox.StandardButton.Yes, False), (QMessageBox.StandardButton.No, True)])
def test_delete_asks_then_removes_the_file(host, tmp_path, monkeypatch, answer, kept):
    from streamselect.gui.recordings_menu import delete_recording_file
    f = tmp_path / "show.ts"
    f.write_bytes(b"x")
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: answer)
    delete_recording_file(host, str(f))
    assert f.exists() is kept
