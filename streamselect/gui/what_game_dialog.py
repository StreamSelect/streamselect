"""\"What game is this?\": the user says what an event of the Sports page is.

Opened from the right-click menu of any Sports card or line, with everything the app
worked out filled in. It is about that one game, on all its listings. The line under the
form says what saving will do, from what is filled in at the moment.

The window only collects the answer (:meth:`WhatGameDialog.answer`); the view stores it.
"""

from __future__ import annotations

from collections.abc import Container, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QComboBox, QCompleter, QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout

from streamselect.core import sports_catalog
from streamselect.core.epg_utils import when_text
from streamselect.core.games.listing_text import norm
from streamselect.data.event_answers import SET, EventAnswer
from streamselect.data.event_placing import LEAGUE
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.dialog_chrome import action_button, dialog_buttons

NOT_SURE = "Not sure"
UNDO = "Undo my answer"


@dataclass(frozen=True)
class PageFacts:
    """What the window needs to know of the Sports page."""

    sections: Container[str]                       # the sports with a place on it
    hidden: Container[str]                         # the leagues hidden from it ("basketball/NCAAW")
    leagues: Mapping[str, list]                    # sport -> its leagues' names
    teams: Mapping[str, list] = field(default_factory=dict)    # league key -> the teams known there
    details: Mapping[str, list] = field(default_factory=dict)  # league key -> the conferences given before
    #: (league key, a team's normalised name) -> what else the user said it is called.
    also: Mapping[tuple[str, str], str] = field(default_factory=dict)


class WhatGameDialog(QDialog):
    """See the module docstring.

    Args:
        start: the answer to begin from: the app's own values, or the user's earlier answer.
        page: what the Sports page shows and knows.
        why: why the app wasn't sure, "" when it was.
        full: the app already has a game of it, so a league and both teams are needed, and
            only leagues on the page are offered: it must not disappear.
        changing: *start* is an earlier answer, which can be undone.
    """

    def __init__(self, start: EventAnswer, page: PageFacts, *, why: str = "", full: bool = False,
                 changing: bool = False, parent=None):
        super().__init__(parent)
        self._start, self._page, self._full = start, page, full
        self.undone = False
        self.setWindowTitle("What game is this?")
        self.setMinimumWidth(580)
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 16, 16, 16)
        col.setSpacing(9)
        col.addWidget(self._words(start.title, "PANEL_BODY"))
        n = start.channels
        col.addWidget(self._words(f"{when_text(start.start_utc)} · {n} listing{'' if n == 1 else 's'} "
                                  f"{'carries' if n == 1 else 'carry'} this", "TEXT_SM_MUTED"))
        col.addLayout(self._build_form())
        if why:
            col.addWidget(self._words(f"Why it wasn't sure: {why}", "TEXT_SM_MUTED"))
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setMaximumHeight(1)
        _theme.style(line, "SEPARATOR_LINE")
        col.addWidget(line)
        self.effect = self._words("", "TEXT_MD")
        col.addWidget(self.effect)
        self.buttons = dialog_buttons(self, ok="Save", extra=((UNDO, self._undo),) if changing else ())
        if changing:
            action_button(self.buttons, UNDO).setToolTip("Go back to what the app worked out by itself")
        col.addWidget(self.buttons)
        self._fill_leagues(start.league)
        self._fill_names()
        #: The other names this window filled in by itself. An earlier answer's stay as given.
        self._filled = ["", ""]
        if not changing:
            self._fill_also()
        self._show_effect()
        for box in self.teams:
            box.editTextChanged.connect(self._fill_also)
        self.sport.currentIndexChanged.connect(self._on_sport)
        self.league.editTextChanged.connect(self._on_league)
        for box in (*self.teams, self.detail):
            box.editTextChanged.connect(self._show_effect)

    # ── building ───────────────────────────────────────────────────────────

    @staticmethod
    def _words(text: str, role: str) -> QLabel:
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        _theme.style(label, role)
        return label

    def _build_form(self) -> QFormLayout:
        form = QFormLayout()
        form.setSpacing(8)
        self.sport = QComboBox()
        if not self._full:
            self.sport.addItem(NOT_SURE, "")
        for sp in sorted(sports_catalog.sports(), key=lambda s: s.name.lower()):
            if not self._full or sp.key in self._page.sections:
                self.sport.addItem(_icon_utils.role_icon(f"sport_{sp.key}"), sp.name, sp.key)
        self.sport.setCurrentIndex(max(0, self.sport.findData(self._start.sport)))
        self.league = self._names_box(NOT_SURE, "Pick one, or type a name that is missing, such as World Cup. "
                                                "It is then offered here next time.")
        completer = self.league.completer()      # never finish a typed name as a longer one by itself
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.detail = self._names_box("Optional", "The group within the league, such as Horizon League. "
                                                  "Shown on the card after the league.")
        self.detail.setCurrentText(self._start.detail)
        form.addRow("Sport", self.sport)
        form.addRow(LEAGUE, self.league)
        form.addRow("Conference or group", self.detail)
        self.teams, self.also = [], []
        for team, also in ((self._start.team_a, self._start.also_a), (self._start.team_b, self._start.also_b)):
            box = self._names_box("Team", "As you want it shown. Pick a known team to have your alerts for it work.")
            box.setCurrentText(team)
            other = QLineEdit(also)
            other.setPlaceholderText("Also called (optional)")
            other.setClearButtonEnabled(True)
            other.setToolTip("Another name listings use, such as a nickname. Listings of this game that use it\n"
                             "are added, when they name the other team too.")
            row = QHBoxLayout()
            row.addWidget(box, 3)
            row.addWidget(other, 2)
            form.addRow("Team", row)
            self.teams.append(box)
            self.also.append(other)
        return form

    @staticmethod
    def _names_box(hint: str, tip: str) -> QComboBox:
        """A box to type in or pick from."""
        box = QComboBox()
        box.setEditable(True)
        box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        box.lineEdit().setPlaceholderText(hint)
        box.lineEdit().setClearButtonEnabled(True)
        box.setToolTip(tip)
        return box

    # ── what is filled in ──────────────────────────────────────────────────

    @property
    def league_name(self) -> str:
        """The league picked, or the one typed: as listed when it is one of those, in any case."""
        typed = " ".join(self.league.currentText().split())
        listed = {t.casefold(): self.league.itemData(i) for i in range(self.league.count())
                  for t in (self.league.itemData(i), self.league.itemText(i))}
        for name in self._page.leagues.get(self.sport.currentData() or "", ()):       # one not offered (hidden)
            listed.setdefault(name.casefold(), name)
            listed.setdefault(sports_catalog.league_label(self.sport.currentData(), name).casefold(), name)
        return listed.get(typed.casefold(), typed)

    @property
    def league_key(self) -> str:
        return f"{self.sport.currentData()}/{self.league_name}"

    def _fill_leagues(self, chosen: str = "") -> None:
        sport = self.sport.currentData() or ""
        self.league.blockSignals(True)
        self.league.clear()
        if not self._full:
            self.league.addItem(NOT_SURE, "")
        for name in sorted({*self._page.leagues.get(sport, ()), *([chosen] if chosen else ())}, key=lambda n: sports_catalog.league_label(sport, n).casefold()):
            hidden = f"{sport}/{name}" in self._page.hidden
            if not (self._full and hidden):
                self.league.addItem(sports_catalog.league_label(sport, name) + (" · hidden in your list" if hidden else ""), name)
        self.league.setCurrentIndex(max(0, self.league.findData(chosen)))
        self.league.setEnabled(bool(sport))
        self.league.lineEdit().setCursorPosition(0)
        self.league.blockSignals(False)

    def _fill_names(self) -> None:
        """The teams and conferences known in the league chosen, keeping what is typed. A
        team typed another way ("CLEVELAND STATE") takes the known spelling."""
        self._named_for = self.league_key
        known = sorted(self._page.teams.get(self.league_key, ()), key=str.casefold)
        spelled = {norm(t): t for t in known}
        for box, names in ((*((b, known) for b in self.teams),
                            (self.detail, self._page.details.get(self.league_key, ())))):
            typed = box.currentText()
            box.blockSignals(True)
            box.clear()
            box.addItems(names)
            box.setCurrentIndex(-1)
            box.setEditText(spelled.get(norm(typed), typed) if names is known else typed)
            box.blockSignals(False)

    def _fill_also(self, *_args) -> None:
        """Each team's other name as given before in this league, unless one is typed."""
        for i, (team, box) in enumerate(zip(self.teams, self.also)):
            if box.text() == self._filled[i]:
                self._filled[i] = self._page.also.get((self.league_key, norm(team.currentText())), "")
                box.setText(self._filled[i])

    def _on_sport(self, *_args) -> None:
        self._fill_leagues()
        self._on_league()

    def _on_league(self, *_args) -> None:
        if self.league_key != self._named_for:       # not on every letter typed
            self._fill_names()
        self._fill_also()
        self._show_effect()

    def _show_effect(self, *_args) -> None:
        """Say what saving would do, and allow it only when there is something to save."""
        answer = self.answer(self._start.answered_at)
        n, shown = answer.channels, sports_catalog.league_label(answer.sport, answer.league)
        ready = bool(answer.sport)
        if self._full and not (answer.league and answer.team_a and answer.team_b):
            ready, text = False, "Give its league or tournament, and both teams."
        elif self._full and f"{answer.sport}/{answer.league}" in self._page.hidden:
            ready, text = False, f"You hid {shown}, so the game would go away. Show it in the side list first."
        elif "/" in answer.league or ":" in answer.league:
            ready, text = False, "The name of a league or tournament cannot have a slash or a colon in it."
        elif not answer.sport:
            text = "Choose at least a sport."
        else:
            text = (f"This changes this game only, on {'its listing' if n == 1 else 'both its listings' if n == 2 else f'all {n} of its listings'}. "
                    + self._where(answer))
        same = norm(answer.team_a) == norm(answer.team_b) and answer.team_a
        if ready and same:
            ready, text = False, "The two teams are the same."
        self.effect.setText(text)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(ready)

    def _where(self, answer: EventAnswer) -> str:
        sport, shown = sports_catalog.sport_label(answer.sport), sports_catalog.league_label(answer.sport, answer.league)
        if answer.league and f"{answer.sport}/{answer.league}" in self._page.hidden:
            return f"You hid {shown}, so it stays in Everything else, marked as hidden in your list."
        if answer.sport not in self._page.sections:
            return f"{sport} has no section on this page, so it stays in Everything else, with {sport} on its card."
        if answer.is_game:
            return f"It becomes a normal {shown} game, with alerts and recording."
        return (f"It is listed under More {sport.lower()}. With a league or tournament and both teams it becomes a normal game, "
                "with alerts and recording.")

    def answer(self, now: datetime) -> EventAnswer:
        """The answer as filled in, given at *now*."""
        team_a, team_b = (" ".join(b.currentText().split()) for b in self.teams)
        also_a, also_b = (" ".join(b.text().split()) for b in self.also)
        return replace(self._start, kind=SET, answered_at=now, sport=self.sport.currentData() or "",
                       league=self.league_name, detail=" ".join(self.detail.currentText().split()),
                       team_a=team_a, team_b=team_b, also_a=also_a, also_b=also_b)

    def _undo(self) -> None:
        self.undone = True
        self.accept()
