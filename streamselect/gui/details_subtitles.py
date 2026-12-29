"""The details pane's Subtitles section: find subtitles for the movie or episode shown.

Drawn only while Settings ▸ Subtitles is on (owner, 2026-12-29). It holds what each
search found and draws it; ``gui/subtitle_actions.py`` does the searching, the saving and
the player. The pick itself is read from ``core/subtitle_choices.py``.
"""

from __future__ import annotations

import html
from collections import Counter, OrderedDict

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QRadioButton, QVBoxLayout, QWidget

from streamselect.core import app_tuning, subtitle_choices
from streamselect.core.subtitle_ranking import FoundSubtitle
from streamselect.core.subtitle_search import SearchResult
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.detail_chips import SECTION_INDENT, make_chip
from streamselect.gui.details_section_header import CollapsibleHeader, CollapsibleMixin
from streamselect.gui.qt_size_utils import no_width_force
from streamselect.gui.qt_text_utils import escape_mnemonic

#: Titles whose results are kept while you browse: each holds the files it compared.
_KEPT_SEARCHES = 5
_REASON_INDENT = 24


def shift_text(delay_ms: int) -> str:
    """"Shown 0.5 s later", or "" when nothing is shifted."""
    if not delay_ms:
        return ""
    return f"Shown {abs(delay_ms) / 1000:g} s {'later' if delay_ms > 0 else 'earlier'}"


class SubtitlesSection(CollapsibleMixin, QWidget):
    COLLAPSE_KEY = "subtitles"

    search_requested = pyqtSignal()
    picked = pyqtSignal(object)            # the FoundSubtitle to use
    remove_requested = pyqtSignal()
    timing_reset_requested = pyqtSignal()
    #: A pick changed outside the pane; may be emitted from a worker.
    stale = pyqtSignal()

    def __init__(self, config, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self.content_id: str | None = None
        self._searches: OrderedDict[str, SearchResult | None] = OrderedDict()   # None = searching
        self._listing = False              # show the list although one is picked
        self._all = False                  # past the best matches
        self._body: QWidget | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self._header = CollapsibleHeader("Subtitles")
        layout.addWidget(self._header)
        self._find = make_chip("Find subtitles")
        self._find.clicked.connect(self.search_requested)
        self._header.add_action(self._find)
        self._content = QWidget()
        self._content_lay = QVBoxLayout(self._content)
        self._content_lay.setContentsMargins(SECTION_INDENT, 0, 0, 4)
        layout.addWidget(self._content)
        self._wire_header()
        self.stale.connect(self.refresh)
        self.hide()

    # ── What is shown ─────────────────────────────────────────────────────────

    def show_for(self, content_id: str | None) -> None:
        """Show the section for a movie's or an episode's id; None hides it."""
        if content_id != self.content_id:
            self.content_id, self._listing, self._all = content_id, False, False
        self.refresh()

    def searching(self, content_id: str) -> bool:
        return content_id in self._searches and self._searches[content_id] is None

    def set_searching(self, content_id: str) -> None:
        self._searches[content_id] = None
        self._listing = self._listing or content_id == self.content_id
        self.refresh()

    def set_result(self, content_id: str, result: SearchResult) -> None:
        self._searches[content_id] = result
        self._searches.move_to_end(content_id)
        while len(self._searches) > _KEPT_SEARCHES:
            self._searches.popitem(last=False)
        self.refresh()

    def close_list(self, content_id: str) -> None:
        """A pick was made or removed: back to the short view."""
        if content_id == self.content_id:
            self._listing = self._all = False
        self.refresh()

    def expand(self) -> None:
        """Open the section if it was collapsed, and remember that as a click would."""
        if self._header.is_collapsed():
            self._header.toggle()

    # ── Drawing ───────────────────────────────────────────────────────────────

    def refresh(self) -> None:
        shown = bool(self.content_id) and self.config.subtitle_search_enabled is True
        self.setVisible(shown)
        if not shown:
            return
        if self._body is not None:
            self._content_lay.removeWidget(self._body)
            self._body.hide()
            self._body.deleteLater()
        self._body = QWidget()
        lay = QVBoxLayout(self._body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self._content_lay.addWidget(self._body)

        pick = subtitle_choices.for_content(self.content_id)
        busy = self.searching(self.content_id)
        result = self._searches.get(self.content_id)
        self._header.set_summary("")
        self._find.setVisible(pick is None or self._listing)
        self._find.setEnabled(not busy)
        self._find.setText("Searching…" if busy else "Search again" if result else "Find subtitles")
        self._find.setToolTip("Ask your subtitle sources for this title")
        if pick is not None and not self._listing:
            self._draw_pick(lay, pick)
        elif busy:
            self._note(lay, f"Looking for {self._languages()} subtitles. You can keep browsing.")
        elif result is None:
            self._note(lay, "None chosen for this copy")
        else:
            self._draw_list(lay, result, pick)

    def _languages(self) -> str:
        return " and ".join(self.config.subtitle_languages)

    def _note(self, lay, text: str, *, warn: bool = False, indent: int = 0) -> None:
        label = QLabel(f"{_icon_utils.role_html('warning', _theme.COLOR_WARN)}&nbsp;{html.escape(text)}"
                       if warn else text)
        label.setTextFormat(Qt.TextFormat.RichText if warn else Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        label.setContentsMargins(indent, 0, 0, 0)
        _theme.style(label, "TEXT_XS")
        no_width_force(label)
        lay.addWidget(label)

    def _chips(self, lay, *chips) -> None:
        row = QHBoxLayout()
        row.setSpacing(6)
        for text, tip, do in chips:
            chip = make_chip(text)
            chip.setToolTip(tip)
            chip.clicked.connect(do)
            row.addWidget(chip)
        row.addStretch()
        lay.addLayout(row)

    def _draw_pick(self, lay, pick) -> None:
        self._header.set_summary(pick.language, "Chosen for this copy")
        name = QLabel(f"{pick.language} · {pick.label}")
        _theme.style(name, "DETAIL_TEXT")
        no_width_force(name)
        lay.addWidget(name)
        shift = shift_text(pick.delay_ms)
        self._note(lay, f"{shift} · remembered for this copy" if shift else "Used every time you play this copy")
        chips = [("Change", "Choose other subtitles for this copy", self._on_change)]
        if shift:
            chips.append(("Reset timing", "Show these subtitles at their own times again",
                          self.timing_reset_requested.emit))
        chips.append(("Remove", "Play this copy without these subtitles", self.remove_requested.emit))
        self._chips(lay, *chips)

    def _draw_list(self, lay, result: SearchResult, pick) -> None:
        for problem in result.problems:
            self._note(lay, problem, warn=True)
        if not result.found:
            if not result.problems:
                self._note(lay, f"No {self._languages()} subtitles found")
            if pick is not None:
                self._chips(lay, ("Back", "Keep the subtitles you chose", self._on_back))
            return
        counts = Counter(f.language for f in result.found)
        self._header.set_summary(f"{len(result.found)} found",
                                 ", ".join(f"{n} {language}" for language, n in counts.items()))
        best = app_tuning.value("subtitle_show")
        shown = result.found if self._all else result.found[:best]
        self._heading(lay, "Best matches")
        for i, found in enumerate(shown):
            if i == best:
                self._heading(lay, "Others")
            self._draw_found(lay, found)
        none = QRadioButton("None")
        none.setToolTip("Play this copy without subtitles from the internet")
        none.setChecked(True)
        none.clicked.connect(self._on_none)
        lay.addWidget(none)
        more = len(result.found) - best
        if more > 0:
            self._chips(lay, ("Show fewer" if self._all else f"Show {more} more",
                              "Only the best matches" if self._all else "Every file that was found",
                              self._on_more))

    def _heading(self, lay, text: str) -> None:
        label = QLabel(text.upper())
        _theme.style(label, "DETAIL_GROUP_HEADING")
        lay.addWidget(label)

    def _draw_found(self, lay, found: FoundSubtitle) -> None:
        button = QRadioButton(escape_mnemonic(f"{found.language} · {found.label}"))
        button.setToolTip("\n".join(p for p in (found.name, f"From {found.source}" if found.source else "") if p))
        no_width_force(button)
        button.clicked.connect(lambda _checked, f=found: self.picked.emit(f))
        lay.addWidget(button)
        if found.warning:
            self._note(lay, found.warning, warn=True, indent=_REASON_INDENT)
        elif found.reasons:
            self._note(lay, " · ".join(found.reasons), indent=_REASON_INDENT)

    # ── Clicks ────────────────────────────────────────────────────────────────

    def _on_change(self) -> None:
        self._listing = True
        if self._searches.get(self.content_id) is None:
            self.search_requested.emit()
        self.refresh()

    def _on_back(self) -> None:
        self._listing = False
        self.refresh()

    def _on_more(self) -> None:
        self._all = not self._all
        self.refresh()

    def _on_none(self) -> None:
        if subtitle_choices.for_content(self.content_id) is not None:
            self.remove_requested.emit()
