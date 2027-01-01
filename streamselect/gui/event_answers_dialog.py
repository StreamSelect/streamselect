"""\"Your answers\": every Sports event the user set or marked finished, each with an undo.

Opened from Settings ▸ Sports. A searchable history (owner, 2026-12-31): entries stay after
the game is over, so a team or league can be looked up months later and one or all of the
results undone. An undo works at once, and until the window closes it can be put back.
"""

from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget

from streamselect.core.epg_utils import to_local, when_text
from streamselect.core.games.listing_text import norm
from streamselect.core.time_display import short_date_text
from streamselect.data.event_answers import FINISHED, EventAnswer
from streamselect.gui import theme as _theme
from streamselect.gui.dialog_chrome import dialog_buttons

UNDO, PUT_BACK = "Undo", "Put back"


def _label(text: str, role: str) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    _theme.style(label, role)
    return label


class _AnswerRow(QWidget):
    """One answer: what was said, about which event, and its undo."""

    def __init__(self, answer: EventAnswer, toggled: Callable) -> None:
        super().__init__()
        self.answer, self.undone = answer, False
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(12)
        kind = _label("Finished" if answer.kind == FINISHED else "You set", "TEXT_MD")
        kind.setFixedWidth(kind.fontMetrics().horizontalAdvance("Finished") + 6)
        row.addWidget(kind)
        words = QVBoxLayout()
        words.setSpacing(1)
        said = answer.label if answer.kind != FINISHED else ""
        self.text = _label(f"{answer.name}: {said}" if said else answer.name, "TEXT_MD")
        words.addWidget(self.text)
        n = answer.channels
        self.note = _label("", "TEXT_SM_MUTED")
        self._about = (f"Answered {short_date_text(to_local(answer.answered_at))} · starts {when_text(answer.start_utc)}"
                       f" · {n} channel{'' if n == 1 else 's'}")
        words.addWidget(self.note)
        row.addLayout(words, 1)
        self.button = QPushButton()
        self.button.clicked.connect(lambda _=False: toggled([self]))
        row.addWidget(self.button)
        self.show_state(False)

    def show_state(self, undone: bool) -> None:
        self.undone = undone
        self.button.setText(PUT_BACK if undone else UNDO)
        self.button.setToolTip("Use this answer again" if undone else "Go back to what the app worked out by itself")
        self.note.setText("Undone. " + self._about if undone else self._about)

    def found(self, words: list[str]) -> bool:
        a = self.answer
        text = norm(" ".join((a.name, a.title, a.label, a.also_a, a.also_b)))
        return all(w in text for w in words)


class EventAnswersDialog(QDialog):
    """See the module docstring. *run_data* is the host's ``_run_data``."""

    changed = pyqtSignal()                  # an answer was undone or put back

    def __init__(self, run_data: Callable, parent=None) -> None:
        super().__init__(parent)
        self._run_data = run_data
        self.rows: list[_AnswerRow] = []
        self.setWindowTitle("Your answers")
        self.setMinimumSize(620, 420)
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 16, 16, 16)
        col.setSpacing(9)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search teams, leagues, tournaments or games")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        col.addWidget(self.search)
        self.message = _label("Loading…", "TEXT_MD")
        col.addWidget(self.message)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        self._list = QVBoxLayout(host)
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setSpacing(2)
        self._list.addStretch(1)
        scroll.setWidget(host)
        col.addWidget(scroll, 1)
        foot = QHBoxLayout()
        self.undo_all = QPushButton()
        self.undo_all.setToolTip("Undo every answer listed above")
        self.undo_all.clicked.connect(lambda _=False: self._toggle([r for r in self._listed() if not r.undone]))
        foot.addWidget(self.undo_all)
        foot.addWidget(dialog_buttons(self, ok="Close", cancel=False), 1)
        col.addLayout(foot)
        self.undo_all.hide()
        run_data(lambda data: data.sports.answers(), self._on_answers, on_error=self._on_error)

    def _on_error(self, _exc: Exception) -> None:
        self.message.setText("Your answers could not be loaded. Close this window and try again.")
        self.message.show()

    def _on_answers(self, answers: list) -> None:
        for answer in answers or []:
            row = _AnswerRow(answer, self._toggle)
            self.rows.append(row)
            self._list.insertWidget(self._list.count() - 1, row)
        self._filter()

    def _listed(self) -> list[_AnswerRow]:
        words = norm(self.search.text()).split()
        return [r for r in self.rows if r.found(words)]

    def _filter(self, *_args) -> None:
        listed = self._listed()
        for row in self.rows:
            row.setVisible(row in listed)
        left = sum(1 for r in listed if not r.undone)
        self.undo_all.setText(f"Undo all {left}")
        self.undo_all.setVisible(left > 1)
        self.message.setText("Nothing matches your search." if self.rows else
                             "Nothing here yet. Right-click a game in Sports and choose What game is this? "
                             "or Mark as finished.")
        self.message.setVisible(not listed)

    def _toggle(self, rows: list[_AnswerRow]) -> None:
        """Undo *rows*, or put back those already undone."""
        gone = [r for r in rows if not r.undone]
        back = [r.answer for r in rows if r.undone]
        keys = [(r.answer.kind, r.answer.key, r.answer.start_utc) for r in gone]

        def write(data) -> None:
            if keys:            # by event, not id: one put back earlier has a new id
                data.sports.remove_answers([a.id for a in data.sports.answers()
                                            if (a.kind, a.key, a.start_utc) in keys])
            if back:
                data.sports.save_answers(back)

        def done(_r) -> None:
            for row in rows:
                row.show_state(not row.undone)
            self._filter()
            self.changed.emit()
        self._run_data(write, done, on_error=self._on_error)
