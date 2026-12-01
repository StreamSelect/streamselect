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
    _record_rules: list = []          # record rules (games.alerts, action=RECORD), read with the games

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
        """Right-click on an upcoming or live game: record this game, or every game a rule
        covers (a team, these two meeting, the whole league), or not this one."""
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        self._add_record_actions(menu, game)
        if not menu.isEmpty():
            menu.exec(at)

    def _add_record_actions(self, menu: QMenu, game) -> None:
        from streamselect.core.games.alerts import EITHER_SIDE, THESE_TWO, WHOLE_LEAGUE, rule_for
        from streamselect.core.watchlist_matching import RECORD
        from streamselect.gui.sports_game_record import add_record_action

        rec = self._recording_of(game)
        if rec is not None and rec.state in ("scheduled", "recording"):
            act = menu.addAction("Don't record this game")
            act.setToolTip("Cancels this recording. A record rule won't schedule it again.")
            act.triggered.connect(lambda _=False, rid=rec.recording_id: self.recordingCancelRequested.emit(rid))
        elif rec is None:
            add_record_action(menu, self, game)
        menu.addSeparator()
        have = {(r.sides, r.mode, r.event) for r in self._record_rules}
        for kind, side, label in ((EITHER_SIDE, game.team_a, f"Record every {game.team_a} game"),
                                  (EITHER_SIDE, game.team_b, f"Record every {game.team_b} game"),
                                  (THESE_TWO, "", f"Record whenever {game.team_a} meet {game.team_b}"),
                                  (WHOLE_LEAGUE, "", f"Record every {game.league} game")):
            if not side and kind == EITHER_SIDE:
                continue
            rule = rule_for(kind, game, side)
            act = menu.addAction(label)
            act.setCheckable(True)
            act.setChecked((rule.sides, rule.mode, rule.event) in have)
            act.setToolTip("Schedules each matching game when it is found, up to two days "
                           "ahead. Cancel one to skip just that game.")
            act.triggered.connect(lambda on, k=kind, s=side: self._set_alert(game, k, s, on, RECORD))
