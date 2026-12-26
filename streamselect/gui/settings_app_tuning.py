"""The "Timings and limits" group on a Settings page: that page's ``app_tuning`` values.

One object serves the whole dialog: :meth:`AppTuningRows.attach` adds a page's group
(nothing for a page with no values), ``load``/``save`` carry every row at once. The
rows are the Sports page's (value, "default …" / "set by you", Reset), and so is the
Advanced toggle that holds the technical ones back.
"""

from __future__ import annotations

import copy

from PyQt6.QtCore import QObject
from PyQt6.QtWidgets import QFormLayout, QGroupBox, QLabel, QTimeEdit, QVBoxLayout, QWidget

from streamselect.core import app_tuning
from streamselect.gui import tuned_timer
from streamselect.gui.advanced_toggle import AdvancedToggle
from streamselect.gui.settings_sports_tab import _LABEL_MAX_W, _Row


class TuningBox(QGroupBox):
    """One page's group: its everyday rows, then the technical ones behind Advanced."""

    def __init__(self) -> None:
        super().__init__("Timings and limits")
        self._lay = QVBoxLayout(self)
        self.advanced_box: QWidget | None = None
        self.advanced_toggle: AdvancedToggle | None = None

    def form(self, *, advanced: bool) -> QFormLayout:
        """A form for the rows that follow; the advanced one starts collapsed."""
        holder = QWidget()
        form = QFormLayout(holder)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(8)
        if advanced:
            self.advanced_box = holder
            self.advanced_toggle = AdvancedToggle(holder)
            self._lay.addWidget(self.advanced_toggle)
        self._lay.addWidget(holder)
        return form

    def reveal_setting(self, widget: QWidget) -> None:
        """Settings is about to jump to *widget*: open Advanced when it is in there."""
        if self.advanced_box is not None and self.advanced_box.isAncestorOf(widget):
            self.advanced_toggle.set_open(True)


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
        box = TuningBox()
        for advanced in (False, True):
            some = [s for s in specs if s.advanced == advanced]
            if some:
                self._add_rows(box.form(advanced=advanced), some)
        lay = page.layout()
        last = lay.itemAt(lay.count() - 1)
        at = lay.count() - 1 if last is not None and last.spacerItem() else lay.count()
        lay.insertWidget(at, box)
        self._show()

    def _add_rows(self, form: QFormLayout, specs: list) -> None:
        for spec in specs:
            row = self.rows[spec.key] = _Row(spec)
            changed = row.editor.timeChanged if isinstance(row.editor, QTimeEdit) else row.editor.valueChanged
            changed.connect(self._on_edit)
            row.reset.clicked.connect(self._on_reset)
            label = QLabel(spec.label)
            label.setWordWrap(True)
            label.setMaximumWidth(_LABEL_MAX_W)
            form.addRow(label, row.box)

    def load(self, config) -> None:
        self._overrides = copy.deepcopy(dict(config.app_tuning_overrides or {}))
        self._show()

    def save(self, config) -> None:
        """Store the choices and put them in force."""
        config.app_tuning_overrides = copy.deepcopy(self._overrides)
        app_tuning.use(self._overrides)
        tuned_timer.apply_settings()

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
