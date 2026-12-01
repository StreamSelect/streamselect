"""Recordings on the Sports view (owner, 2026-11-29, "Recording round 2").

A game you record says so where you look for it: "RECORD ON" while it is scheduled,
a red "● REC" while it records, and "SAVED" once it is done, on its card or its row.
SAVED is a button: it plays the file (``MainWindow._watch_recording``, the
Recordings section's own Watch). Fed by the one recordings tick
(``_refresh_transfer_sections``) like every other recording indicator; a game is
matched by ``recording_indicators.game_recording``. Also the game's right-click
menu ("Record this game", ``sports_game_record``).
"""

from __future__ import annotations

from datetime import timedelta

from PyQt6.QtWidgets import QLabel, QMenu, QPushButton

from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.recording_indicators import game_recording


class SportsRecordingsMixin:
    """SportsView's recording tags and the game menu."""

    _recordings: tuple = ()

    def refresh_recording_indicators(self, rows) -> None:
        """The recordings tick: active and finished recordings. Redraw when they change."""
        snapshot = tuple((r.recording_id, r.state) for r in rows)
        if snapshot == tuple((r.recording_id, r.state) for r in self._recordings):
            self._recordings = tuple(rows)
            return
        self._recordings = tuple(rows)
        if self.isVisible():
            self._render()

    def _recording_of(self, game):
        length = getattr(self.sports.get(game.sport), "usual_length", None) or timedelta(hours=3)
        return game_recording((f.channel_id for f in game.feeds), game.start_utc,
                              game.start_utc + length, list(self._recordings))

    def _recording_tag(self, game):
        """The tag for *game*'s recording, or None."""
        rec = self._recording_of(game)
        if rec is None:
            return None
        if rec.state == "completed":
            btn = QPushButton("SAVED")
            _icon_utils.set_button_icon(btn, "play")
            _theme.style(btn, "GAME_SAVED_BTN")
            btn.setToolTip("Recorded: play the recording")
            btn.clicked.connect(lambda _=False, rid=rec.recording_id: self.recordingPlayRequested.emit(rid))
            return btn
        recording = rec.state == "recording"
        tag = QLabel("● REC" if recording else "RECORD ON")
        _theme.style(tag, "GAME_REC_TAG" if recording else "GAME_LIVE_TAG")
        tag.setToolTip("Recording now" if recording else "This game will be recorded")
        return tag

    def _game_menu(self, game, at) -> None:
        """Right-click on an upcoming or live game: "Record this game"."""
        from streamselect.gui.sports_game_record import add_record_action
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        add_record_action(menu, self, game)
        if not menu.isEmpty():
            menu.exec(at)
