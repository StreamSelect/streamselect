"""The "Timings and limits" group on a Settings page: that page's ``app_tuning`` values.

One object serves the whole dialog: :meth:`AppTuningRows.attach` adds a page's group
(nothing for a page with no values), ``load``/``save`` carry every row at once. The
rows are the Sports page's (value, "default …" / "set by you", Reset).
"""

from __future__ import annotations

import copy

from PyQt6.QtCore import QObject
from PyQt6.QtWidgets import QFormLayout, QGroupBox, QLabel, QWidget

from streamselect.core import app_tuning
from streamselect.gui.settings_sports_tab import _LABEL_MAX_W, _Row


class AppTuningRows(QObject):
    """Every page's rows over one working copy of ``Config.app_tuning_overrides``."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._overrides: dict = {}
        self.rows: dict[str, _Row] = {}

    def attach(self, page: QWidget, section_id: str) -> None:
        """Add *section_id*'s values to the end of *page*, above its closing stretch."""
        specs = [s for s in app_tuning.SPECS if s.group == section_id]
        if not specs:
            return
        box = QGroupBox("Timings and limits")
        form = QFormLayout(box)
        form.setSpacing(8)
        for spec in specs:
            row = self.rows[spec.key] = _Row(spec)
            row.editor.valueChanged.connect(self._on_edit)
            row.reset.clicked.connect(self._on_reset)
            label = QLabel(spec.label)
            label.setWordWrap(True)
            label.setMaximumWidth(_LABEL_MAX_W)
            form.addRow(label, row.box)
        lay = page.layout()
        last = lay.itemAt(lay.count() - 1)
        at = lay.count() - 1 if last is not None and last.spacerItem() else lay.count()
        lay.insertWidget(at, box)
        self._show()

    def load(self, config) -> None:
        self._overrides = copy.deepcopy(dict(config.app_tuning_overrides or {}))
        self._show()

    def save(self, config) -> None:
        """Store the choices and put them in force."""
        config.app_tuning_overrides = copy.deepcopy(self._overrides)
        app_tuning.use(self._overrides)

    def _show(self) -> None:
        mine = app_tuning.chosen(self._overrides)
        for key, row in self.rows.items():
            default = row.spec.default
            row.show_value(int(mine[key][0]) if key in mine else default)
            row.show_choice(mine.get(key), default)

    def _on_edit(self, *_args) -> None:
        key = self.sender().property("tuningKey")
        app_tuning.set_choice(self._overrides, key, self.rows[key].value())
        self._show()

    def _on_reset(self, *_args) -> None:
        self._overrides.pop(self.sender().property("tuningKey"), None)
        self._show()
