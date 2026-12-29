"""The "Wrong audio language?" window: one drop-down per audio track of one copy.

The language the title's own code names comes first and is chosen to begin with, since
that is nearly always the answer ("FR - …" whose file says English); "As the file says"
is there for a track that is right, and takes a correction back.
"""
from __future__ import annotations

from PyQt6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QVBoxLayout, QWidget

from streamselect.core.audio_corrections import AudioLanguages
from streamselect.core.stream_info import language_name, track_format
from streamselect.core.subtitle_defaults import languages_to_pick
from streamselect.gui import theme as _theme
from streamselect.gui.dialog_chrome import dialog_buttons


class AudioLanguageDialog(QDialog):
    """Pick each track's real language; :meth:`languages` is the answer."""

    def __init__(self, audio: AudioLanguages, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Wrong audio language?")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        title = QLabel(audio.title)
        title.setWordWrap(True)
        _theme.style(title, "PANEL_BODY")
        layout.addWidget(title)

        fixed = any(t.get("corrected") for t in audio.tracks)
        form = QFormLayout()
        form.setSpacing(8)
        self.combos: list[QComboBox] = []
        for number, track in enumerate(audio.tracks, start=1):
            said = language_name(track["lang"]) if track.get("lang") else ""
            combo = QComboBox()
            combo.addItem(f"As the file says ({said or 'nothing'})", None)
            for name in dict.fromkeys(n for n in (audio.suggested, *languages_to_pick()) if n):
                combo.addItem(name, name)
            wanted = track.get("corrected") if fixed else (audio.suggested if audio.suggested != said else None)
            combo.setCurrentIndex(max(0, combo.findData(wanted)) if wanted else 0)
            combo.setToolTip("The language this track is really in")
            self.combos.append(combo)
            form.addRow(f"Track {number} · {track_format(track)}:", combo)
        layout.addLayout(form)

        self.whole_series = QCheckBox("Every episode of this series from this source")
        self.whole_series.setToolTip("Off: only this episode")
        self.whole_series.setChecked(audio.whole_series)
        self.whole_series.setVisible(audio.episode)
        layout.addWidget(self.whole_series)

        hint = QLabel("Only this copy changes. Copies on other sources keep their own languages.")
        hint.setWordWrap(True)
        _theme.style(hint, "META_HINT")
        layout.addWidget(hint)
        extra = (("Use the file's languages", self._undo),) if fixed else ()
        layout.addWidget(dialog_buttons(self, ok="Save", extra=extra))

    def _undo(self) -> None:
        for combo in self.combos:
            combo.setCurrentIndex(0)
        self.accept()

    def languages(self) -> list:
        """A language name per track, None where the file is right."""
        return [combo.currentData() for combo in self.combos]
