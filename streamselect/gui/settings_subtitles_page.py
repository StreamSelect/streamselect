"""Settings ▸ Subtitles: finding subtitles on the internet, in which languages, from where.

Its own page because Playback is at the height limit for a page. The numbers are in the
page's "Timings and limits" group, like every page's (``app_tuning``).
"""

from __future__ import annotations

from loguru import logger
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from streamselect.core import app_tuning, subtitle_search
from streamselect.core.subtitle_defaults import languages_to_pick
from streamselect.gui import theme as _theme
from streamselect.gui.reorder_list import ReorderList
from streamselect.gui.side_list import ALL_TICKED, NONE, PickerRow

SUBTITLES_HELP = (
    "Finds subtitles for a movie or an episode when you ask: \"Find subtitles\" in the details "
    "panel or the right-click menu. Off by default. What you pick is remembered for that copy, "
    "with any timing shift you make in the player.")

_PRIVACY = (
    "Nothing is sent until you press Find subtitles. Then the title's number, or its name and year, is "
    "sent to the sources below, and first to Wikidata or Stremio's title list, which know the number "
    "the sources go by. Like any website, they see your internet address. No accounts and no keys.")


def _note(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    _theme.style(label, "META_HINT")
    return label


class SubtitlesSettingsPage(QWidget):
    _checked = pyqtSignal(object)          # a source's settings row, or the reason it can't be used

    def __init__(self, executor=None) -> None:
        super().__init__()
        self._executor = executor
        self._sources: dict[str, dict] = {}
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(12, 12, 12, 12)

        group = QGroupBox("Subtitles from the internet")
        lay = QVBoxLayout(group)
        lay.setSpacing(8)
        self.enabled_check = QCheckBox("Find subtitles for movies and episodes")
        self.enabled_check.setToolTip(
            "Adds \"Find subtitles\" to the details panel and the right-click menus. Off: neither is\n"
            "shown, and subtitles you picked earlier are not used until you turn it on again.")
        lay.addWidget(self.enabled_check)
        lay.addWidget(_note(_PRIVACY))
        self.remember_check = QCheckBox("Remember a timing shift made in the player")
        self.remember_check.setToolTip(
            "Shift subtitles in the player (Z and Shift+Z in mpv) or from the player's menu, and the\n"
            "same shift is used the next time you play that copy with those subtitles.")
        lay.addWidget(self.remember_check)
        layout.addWidget(group)

        languages = QGroupBox("Languages, best first")
        lay = QVBoxLayout(languages)
        self.language_list = ReorderList("Subtitle languages, best first")
        self.language_list.actionClicked.connect(self._remove_language)
        lay.addWidget(self.language_list)
        self.language_combo = QComboBox()
        self.language_combo.setToolTip("Only subtitles in the languages listed here are looked for")
        self.language_combo.activated.connect(self._add_language)
        row = QHBoxLayout()
        row.addWidget(self.language_combo)
        row.addStretch()
        lay.addLayout(row)
        layout.addWidget(languages)

        sources = QGroupBox("Sources")
        lay = QVBoxLayout(sources)
        self.source_list = ReorderList("Subtitle sources")
        self.source_list.actionClicked.connect(self._remove_source)
        lay.addWidget(self.source_list)
        row = QHBoxLayout()
        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText("Address of another source")
        self.source_edit.setClearButtonEnabled(True)
        self.source_edit.setToolTip(
            "The address of a subtitle add-on in the format Stremio uses. One that needs a key or a\n"
            "login can't be added.")
        self.source_edit.returnPressed.connect(self._add_source)
        row.addWidget(self.source_edit, 1)
        self.add_button = QPushButton("Add source")
        self.add_button.setToolTip("Check the address, and add it when it can be used")
        self.add_button.clicked.connect(self._add_source)
        row.addWidget(self.add_button)
        lay.addLayout(row)
        self.source_note = _note()
        self.source_note.hide()
        lay.addWidget(self.source_note)
        layout.addWidget(sources)
        layout.addStretch()
        self._checked.connect(self._on_checked)

    # ── Languages ─────────────────────────────────────────────────────────────

    def languages(self) -> list[str]:
        return [row.key[1] for row in self.language_list.specs()]

    def _show_languages(self, names: list[str]) -> None:
        self.language_list.set_rows(
            PickerRow(key=("language", n), text=n, drag=True, actions=(("close", f"Remove {n}"),))
            for n in names)
        self.language_combo.clear()
        self.language_combo.addItem("Add a language…")
        self.language_combo.addItems([n for n in languages_to_pick() if n not in names])

    def _add_language(self, index: int) -> None:
        if index > 0:
            self._show_languages([*self.languages(), self.language_combo.itemText(index)])

    def _remove_language(self, key: tuple, _role: str) -> None:
        self._show_languages([n for n in self.languages() if n != key[1]])

    # ── Sources ───────────────────────────────────────────────────────────────

    def sources(self) -> list[dict]:
        return [{**self._sources[row.key[1]], "enabled": row.tick != NONE}
                for row in self.source_list.specs()]

    def _show_sources(self, sources: list[dict]) -> None:
        self._sources = {s["url"]: dict(s) for s in sources}
        self.source_list.set_rows(
            PickerRow(key=("source", s["url"]), text=s.get("name") or s["url"], drag=True, tip=s["url"],
                      tick=ALL_TICKED if s.get("enabled", True) else NONE,
                      actions=(("close", f"Remove {s.get('name') or s['url']}"),))
            for s in self._sources.values())

    def _remove_source(self, key: tuple, _role: str) -> None:
        self._show_sources([s for s in self.sources() if s["url"] != key[1]])

    def _say(self, text: str) -> None:
        self.source_note.setText(text)
        self.source_note.setVisible(bool(text))

    def _add_source(self) -> None:
        text = self.source_edit.text().strip()
        if not text or self._executor is None or not self.add_button.isEnabled():
            return
        self.add_button.setEnabled(False)
        self._say("Checking that address…")
        self._executor.submit(self._check, text, app_tuning.value("subtitle_wait"))

    def _check(self, text: str, wait_s: int) -> None:
        """Worker: is it a source that can be used?"""
        try:
            found = subtitle_search.check_source(text, wait_s)
        except subtitle_search.SubtitleSourceError as e:
            found = str(e)
        except Exception as e:
            logger.warning("Subtitle source not checked: {}", type(e).__name__)
            found = "That address couldn't be checked"
        try:
            self._checked.emit(found)
        except RuntimeError:                   # Settings was closed meanwhile
            pass

    def _on_checked(self, found) -> None:
        self.add_button.setEnabled(True)
        if isinstance(found, str):
            self._say(found)
            return
        if found["url"] in self._sources:
            self._say("That source is already in the list")
            return
        self._show_sources([*self.sources(), found])
        self.source_edit.clear()
        self._say("")

    # ── Settings ──────────────────────────────────────────────────────────────

    def load(self, config) -> None:
        self.enabled_check.setChecked(config.subtitle_search_enabled)
        self.remember_check.setChecked(config.subtitle_remember_shift)
        self._show_languages(list(config.subtitle_languages))
        self._show_sources(list(config.subtitle_sources))

    def save(self, config) -> None:
        config.subtitle_search_enabled = self.enabled_check.isChecked()
        config.subtitle_remember_shift = self.remember_check.isChecked()
        config.subtitle_languages = self.languages()
        config.subtitle_sources = self.sources()
