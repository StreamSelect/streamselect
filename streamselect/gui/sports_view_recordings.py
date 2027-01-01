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


from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QLabel, QMenu, QPushButton

from streamselect.core.games.auto_record import length_of
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.cursor_affordance import set_clickable
from streamselect.gui.qt_text_utils import escape_mnemonic
from streamselect.core.games.recorded import game_recording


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
        return game_recording((f.channel_id for f in game.feeds), game.start_utc,
                              game.start_utc + length_of(game, self.sports), list(self._recordings))

    def _recording_tag(self, game, bell=None):
        """The tag for *game*'s recording, or None. RECORD ON / ● REC open the game's menu
        (*bell*'s: alerts and recording); SAVED plays the recording."""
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
        tag = _MenuTag("● REC" if recording else "RECORD ON", bell)
        _theme.style(tag, "GAME_REC_TAG" if recording else "GAME_LIVE_TAG")
        tag.setToolTip(("Recording now" if recording else "This game will be recorded")
                       + (": click to change or cancel" if bell is not None else ""))
        return tag

    def _add_record_actions(self, menu: QMenu, game, *, finished: bool = False) -> None:
        """The recording half of a game's menu. A finished game offers only the rules."""
        from streamselect.data.games_alerts import EITHER_SIDE, THESE_TWO, WHOLE_LEAGUE, alerts_for, rule_for
        from streamselect.gui.alert_menu import every_words, meet_words, set_rule
        from streamselect.core.watchlist_matching import RECORD
        from streamselect.gui.sports_game_record import add_record_action

        rec = self._recording_of(game)
        if finished:
            pass
        elif rec is not None and rec.state in ("scheduled", "recording"):
            act = menu.addAction("Don't record this game")
            act.setToolTip("Cancels this recording. A record rule won't schedule it again.")
            act.triggered.connect(lambda _=False, rid=rec.recording_id: self.recordingCancelRequested.emit(rid))
        elif rec is None:
            add_record_action(menu, self, game)
        menu.addSeparator()
        covering = alerts_for(game, self._record_rules)
        for kind, side in ((EITHER_SIDE, game.team_a), (EITHER_SIDE, game.team_b), (THESE_TWO, ""), (WHOLE_LEAGUE, "")):
            if not side and kind == EITHER_SIDE:
                continue
            mine = set_rule(covering, game, kind, side)
            scope = (mine or rule_for(kind, game, side)).scope
            label = {EITHER_SIDE: every_words(side, scope, "game"), THESE_TWO: meet_words(game, scope),
                     WHOLE_LEAGUE: f"every {game.league_label} game"}[kind]
            act = menu.addAction(escape_mnemonic(f"Record {label}"))
            act.setCheckable(True)
            act.setChecked(mine is not None)
            act.setToolTip("Schedules each matching game when it is found, up to two days "
                           "ahead. Cancel one to skip just that game.")
            act.triggered.connect(lambda on, k=kind, s=side: self._set_alert(game, k, s, on, action=RECORD))


class _MenuTag(QLabel):
    """RECORD ON / ● REC: a click opens the game's menu under the tag."""

    def __init__(self, text: str, bell=None):
        super().__init__(text)
        self._bell = bell
        if bell is not None:
            set_clickable(self)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._bell is None:
            super().mousePressEvent(event)
            return
        self._bell.build_menu().exec(self.mapToGlobal(QPoint(0, self.height())))
