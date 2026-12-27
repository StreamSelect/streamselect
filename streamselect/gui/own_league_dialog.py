"""Add a league to Sports, or change one you added.

Design "Sports additions" (owner, 2026-12-26). A name, a sport and the words the channel
lists use for the league; the app's own finder runs on the library as the words are typed
and says what it would find before anything is saved. The teams come with the league. A
click on one lets you rename it, join it to another spelling, or say it is not a team.

The window only edits a copy of the entry (``core/own_leagues.py``) and hands it back as
:attr:`entry`; saving and finding the games is the Sports view's
(``sports_view_own_leagues.py``).
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from typing import Callable, Mapping, Optional

from loguru import logger
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QPushButton, QVBoxLayout, QWidget,
)

from streamselect.core import own_leagues, sports_catalog
from streamselect.core.epg_utils import fmt_time, to_local
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.dialog_chrome import action_button, dialog_buttons
from streamselect.gui.row_activation import connect_row_activation

#: Wait for typing to pause: each look runs the finder.
LOOK_DEBOUNCE_MS = 600
#: Games named as examples of what was found.
EXAMPLES = 4
REMOVE = "Remove league"
_NAME = Qt.ItemDataRole.UserRole


def found_words(found: own_leagues.Found) -> str:
    """What was found, said plainly; bold first words."""
    n, sure = found.games, found.certain
    games = f"{n} game" + ("" if n == 1 else "s")
    if not n:
        return ("<b>No games found.</b> Check how your channel lists write the league. "
                "You can still add it: games show up when they are listed.")
    if not sure:
        return (f"<b>{games} found, none certain.</b> Only one collection lists each of them, "
                "so they show under Less certain games.")
    return f"<b>{games} found</b>, {sure} of them listed by more than one collection."


class OwnLeagueDialog(QDialog):
    """See the module docstring.

    Args:
        run_data: the host's ``_run_data``: ``fn(data)`` off the UI thread, then a callback.
        others: the leagues already added, this one aside.
        clock: now, UTC.
        entry: the league to change; None adds one. Its name and sport are then fixed: its
            alerts, its place in the list and its ticks are kept under them.
    """

    def __init__(self, run_data: Callable, others: list, clock: Callable[[], datetime],
                 overrides: Optional[Mapping] = None, entry: Optional[dict] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._run_data, self._others, self._clock, self._overrides = run_data, others, clock, overrides
        self.changing = entry is not None
        self.removed = False
        self.entry = deepcopy(entry) if entry else {"sport": "", "name": "", "words": []}
        self._look_no = 0                     # the latest look; an earlier one's answer is dropped
        self.found: Optional[own_leagues.Found] = None
        self.setWindowTitle(f"Change {self.entry['name']}" if self.changing else "Add a league")
        self.setMinimumWidth(560)
        col = QVBoxLayout(self)
        col.setSpacing(10)
        col.addLayout(self._build_form())
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setMaximumHeight(1)
        _theme.style(line, "SEPARATOR_LINE")
        col.addWidget(line)
        self.result_label = QLabel()
        self.result_label.setWordWrap(True)
        self.result_label.setTextFormat(Qt.TextFormat.RichText)
        col.addWidget(self.result_label)
        self.examples = QLabel()
        self.examples.setTextFormat(Qt.TextFormat.PlainText)
        _theme.style(self.examples, "TEXT_MD")
        col.addWidget(self.examples)
        col.addWidget(self._build_teams(), 1)
        self.buttons = dialog_buttons(self, ok="Save" if self.changing else "Add league",
                                      extra=((REMOVE, self._remove),) if self.changing else ())
        if self.changing:
            action_button(self.buttons, REMOVE).setToolTip(
                f"Take {self.entry['name']} and its games out of Sports, and turn off its alert")
        col.addWidget(self.buttons)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(LOOK_DEBOUNCE_MS)
        self._timer.timeout.connect(self._look)
        for box in (self.name, self.words):
            box.textChanged.connect(self._typed)
        self.sport.currentIndexChanged.connect(self._typed)
        self._typed()

    # ── building ───────────────────────────────────────────────────────────

    def _build_form(self) -> QFormLayout:
        form = QFormLayout()
        form.setSpacing(8)
        self.name = QLineEdit(self.entry["name"])
        self.name.setClearButtonEnabled(True)
        self.sport = QComboBox()
        for sp in sorted(sports_catalog.sports(), key=lambda s: s.name.lower()):
            self.sport.addItem(_icon_utils.role_icon(f"sport_{sp.key}"), sp.name, sp.key)
        self.sport.setCurrentIndex(max(0, self.sport.findData(self.entry["sport"])))
        self.words = QLineEdit(", ".join(self.entry["words"]))
        self.words.setClearButtonEnabled(True)
        for box in (self.name, self.sport):
            box.setEnabled(not self.changing)
            if self.changing:
                box.setToolTip("To change this, remove the league and add it again")
        hint = QLabel("As your channel lists write it. Separate several with commas.")
        _theme.style(hint, "TEXT_SM_MUTED")
        form.addRow("Name", self.name)
        form.addRow("Sport", self.sport)
        form.addRow("Words that say it", self.words)
        form.addRow("", hint)
        return form

    def _build_teams(self) -> QWidget:
        self.teams_box = QWidget()
        col = QVBoxLayout(self.teams_box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        self.teams_label = QLabel()
        self.teams_label.setWordWrap(True)
        _theme.style(self.teams_label, "TEXT_SM_MUTED")
        col.addWidget(self.teams_label)
        self.teams = QListWidget()
        self.teams.setMinimumHeight(130)
        self.teams.setAccessibleName("Teams")
        connect_row_activation(self.teams, self._on_team)
        col.addWidget(self.teams, 1)
        self.fix = QWidget()
        row = QHBoxLayout(self.fix)
        row.setContentsMargins(0, 0, 0, 0)
        self.fix_name = QComboBox()
        self.fix_name.setEditable(True)
        self.fix_name.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.fix_name.setToolTip("Type a better name, or pick the team this is another spelling of")
        self.rename_button = QPushButton("Use this name")
        self.rename_button.setToolTip("Games under the old name are then listed under this one")
        self.rename_button.clicked.connect(self._rename)
        self.nobody_button = QPushButton("Not a team")
        self.nobody_button.setToolTip("Games with this name in them are then left out")
        self.nobody_button.clicked.connect(self._not_a_team)
        self.undo_button = QPushButton("Undo this")
        self.undo_button.setToolTip("Read this name as it stands in the listings again")
        self.undo_button.clicked.connect(self._undo)
        for b in (self.rename_button, self.nobody_button, self.undo_button):
            b.setAutoDefault(False)            # Enter in the name box is not "Add league"
        row.addWidget(self.fix_name, 1)
        row.addWidget(self.rename_button)
        row.addWidget(self.nobody_button)
        row.addWidget(self.undo_button)
        col.addWidget(self.fix)
        self.fix.hide()
        self.teams_box.hide()
        return self.teams_box

    # ── looking ────────────────────────────────────────────────────────────

    def _typed(self, *_args) -> None:
        self.entry.update(name=" ".join(self.name.text().split()), sport=self.sport.currentData(),
                          words=own_leagues.words_of(self.words.text()))
        self._start_look(self._timer.start)

    def _start_look(self, look: Callable[[], None]) -> None:
        self._look_no += 1                     # whatever is being looked up is out of date
        problem = own_leagues.problem(self.entry, self._others)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not problem)
        if problem:
            self._timer.stop()
            self._show(None, problem if self.name.text() or self.words.text() else "")
        else:
            self.result_label.setText("Looking through your channel lists…")
            look()

    def _look(self) -> None:
        number, entry, now = self._look_no, deepcopy(self.entry), self._clock()

        def done(found) -> None:
            if number == self._look_no:
                self._show(found, found_words(found))

        def failed(exc: Exception) -> None:
            logger.error("Looking for a league's games failed: {}", exc)
            if number == self._look_no:
                self._show(None, "Could not look through your channel lists. You can still add the league.")
        self._run_data(lambda data: own_leagues.preview(data, entry, now, self._overrides, EXAMPLES),
                       done, on_error=failed)

    def _show(self, found: Optional[own_leagues.Found], words: str) -> None:
        self.found = found
        self.result_label.setText(words)
        self.examples.setText("\n".join(self._example(*e) for e in found.examples) if found else "")
        self.examples.setVisible(bool(found and found.examples))
        self._fill_teams()

    def _example(self, a: str, b: str, start: datetime, channels: int) -> str:
        a, b = map(sports_catalog.team_name, (a, b))
        return (f"{a} vs {b} · {to_local(start):%a} {fmt_time(start)} · "
                f"{channels} channel{'' if channels == 1 else 's'}")

    # ── its teams ──────────────────────────────────────────────────────────

    def _fill_teams(self) -> None:
        names = self.found.teams if self.found else ()
        fixed = own_leagues.corrections(self.entry)
        self.teams.blockSignals(True)
        self.teams.clear()
        for name in names:
            item = QListWidgetItem(sports_catalog.team_name(name))
            item.setData(_NAME, (name, False))
            self.teams.addItem(item)
        for name, now in fixed:
            read = f"is {sports_catalog.team_name(now)}" if now else "is not a team"
            item = QListWidgetItem(f"{sports_catalog.team_name(name)} {read} (your correction)")
            item.setData(_NAME, (name, True))
            self.teams.addItem(item)
        self.teams.blockSignals(False)
        self.fix.hide()
        self.teams_box.setVisible(bool(names or fixed))
        count = f"{len(names)} team" + ("" if len(names) == 1 else "s")
        doubt = " Some may belong to other leagues." if self.found and not self.found.certain else ""
        self.teams_label.setText(f"{count}.{doubt} Click one to rename it, join it to another spelling, "
                                 "or say it is not a team.")

    def _on_team(self, item: Optional[QListWidgetItem], _was=None) -> None:
        self.fix.setVisible(item is not None)
        if item is None:
            return
        name, corrected = item.data(_NAME)
        for w in (self.fix_name, self.rename_button, self.nobody_button):
            w.setVisible(not corrected)
        self.undo_button.setVisible(corrected)
        self.fix_name.clear()
        self.fix_name.addItems([sports_catalog.team_name(t) for t in self.found.teams if t != name] if self.found else [])
        self.fix_name.setCurrentText(sports_catalog.team_name(name))
        self.fix_name.lineEdit().selectAll()

    def _picked(self) -> str:
        return self.teams.currentItem().data(_NAME)[0]

    def _rename(self) -> None:
        own_leagues.rename_team(self.entry, self._picked(), self.fix_name.currentText())
        self._start_look(self._look)

    def _not_a_team(self) -> None:
        own_leagues.not_a_team(self.entry, self._picked())
        self._start_look(self._look)

    def _undo(self) -> None:
        own_leagues.undo_correction(self.entry, self._picked())
        self._start_look(self._look)

    def _remove(self) -> None:
        self.removed = True
        self.accept()

    def done(self, result: int) -> None:  # noqa: D102 (Qt override)
        self._look_no += 1                     # an answer still on its way has nowhere to go
        self._timer.stop()
        super().done(result)
