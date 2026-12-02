"""Recording round 2 (owner, 2026-11-29/12-01): a game says RECORD ON / ● REC / SAVED,
SAVED plays the file, playing a recording channel plays the recording, and the
Recording settings page says where recordings go."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QLabel, QPushButton, QWidget

START = datetime(2026, 11, 29, 19, 0)


def _rec(rid, state, channel="ch1", start=START - timedelta(minutes=2), hours=3, path=""):
    return SimpleNamespace(recording_id=rid, channel_id=channel, state=state, starts_at=start,
                           ends_at=start + timedelta(hours=hours), dest_path=path,
                           programme_title="Game", channel_name="C")


def test_a_games_recording_is_found_across_its_channels_recording_first():
    from streamselect.gui.recording_indicators import game_recording
    end = START + timedelta(hours=3)
    rows = [_rec("done", "completed", "ch2"), _rec("sched", "scheduled", "ch3"), _rec("live", "recording", "ch1")]
    assert game_recording(["ch1", "ch2", "ch3"], START, end, rows).recording_id == "live"
    assert game_recording(["ch2"], START, end, rows).recording_id == "done"
    assert game_recording(["ch9"], START, end, rows) is None, "another channel"
    later = [_rec("x", "recording", start=START + timedelta(hours=4))]
    assert game_recording(["ch1"], START, end, later) is None, "another window"


@pytest.fixture()
def view(qapp, owned_widgets):
    from streamselect.gui.sports_view_recordings import SportsRecordingsMixin

    class _View(SportsRecordingsMixin, QWidget):
        recordingPlayRequested = pyqtSignal(str)
        sports = {"hockey": SimpleNamespace(usual_length=timedelta(minutes=165))}
        renders = 0

        def _render(self):
            self.renders += 1

    return owned_widgets.own(_View())


def _game():
    return SimpleNamespace(sport="hockey", start_utc=START, feeds=(SimpleNamespace(channel_id="ch1"),))


@pytest.mark.parametrize("state, text, kind", [("scheduled", "RECORD ON", QLabel), ("recording", "● REC", QLabel),
                                               ("completed", "SAVED", QPushButton)])
def test_a_game_says_whether_it_records(view, state, text, kind):
    view.refresh_recording_indicators([_rec("r1", state)])
    tag = view._recording_tag(_game())
    assert isinstance(tag, kind) and tag.text() == text
    tag.deleteLater()


def test_saved_plays_the_recording_and_a_change_redraws(view):
    view.show()
    view.refresh_recording_indicators([_rec("r1", "recording")])
    assert view.renders == 1
    view.refresh_recording_indicators([_rec("r1", "recording")])
    assert view.renders == 1, "nothing changed: no redraw"
    view.refresh_recording_indicators([_rec("r1", "completed")])
    got = []
    view.recordingPlayRequested.connect(got.append)
    tag = view._recording_tag(_game())
    tag.click()
    assert view.renders == 2 and got == ["r1"]
    tag.deleteLater()


def test_playing_a_channel_that_is_recording_plays_its_file(tmp_path):
    from streamselect.gui.recording_playback import play_recording_instead
    f = tmp_path / "game.ts"
    f.write_bytes(b"x")
    host = SimpleNamespace(recording_manager=MagicMock(), _watch_recording=MagicMock(), status=MagicMock())
    host.recording_manager.progress.return_value = [_rec("r1", "recording", path=str(f))]
    assert play_recording_instead(host, SimpleNamespace(id="ch1")) is True
    host._watch_recording.assert_called_once_with("r1")
    assert play_recording_instead(host, SimpleNamespace(id="other")) is False


def test_the_recording_page_says_where_recordings_go(qapp):
    from streamselect.gui.settings_dialog import SettingsDialog
    from tests.test_settings_tab_layout import _FakeConfig
    dlg = SettingsDialog(_FakeConfig(), parent=None)
    assert dlg._rec_folder_label.text().endswith("Recordings")
    dlg.close()


def test_a_host_without_a_recording_manager_just_plays():
    from streamselect.gui.recording_playback import play_recording_instead
    assert play_recording_instead(object(), SimpleNamespace(id="ch1")) is False


def test_the_recording_page_opens_when_the_folder_cannot_be_made(qapp, tmp_path):
    """v1.6.0's Mac suite: showing the path created it, so an unwritable folder broke Settings."""
    from streamselect.gui.settings_dialog import SettingsDialog
    from tests.test_settings_tab_layout import _FakeConfig
    blocker = tmp_path / "a_file"
    blocker.write_text("")
    cfg = _FakeConfig()
    cfg.download_dir = str(blocker / "lib")          # under a file: mkdir must fail
    dlg = SettingsDialog(cfg, parent=None)
    assert dlg._rec_folder_label.text() == str(blocker / "lib" / "Recordings")
    assert not (blocker / "lib").exists()
    dlg.close()
