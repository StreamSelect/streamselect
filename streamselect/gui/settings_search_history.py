"""Settings ▸ Interface ▸ Search: whether searches are remembered.

How many are listed is with the page's other numbers (``app_tuning``).
"""

from __future__ import annotations

from PyQt6.QtWidgets import QCheckBox


def build_widget(dlg) -> QCheckBox:
    dlg._search_history_check = QCheckBox("Remember searches")
    dlg._search_history_check.setToolTip(
        "Click into the search box at the top, in What's On or in Sports to pick an\n"
        "earlier search. Each keeps its own list, on this computer.\n"
        "Turning this off forgets the searches you made.")
    return dlg._search_history_check


def load(dlg, config) -> None:
    dlg._search_history_check.setChecked(config.search_history_enabled)


def save(dlg, config) -> None:
    config.search_history_enabled = dlg._search_history_check.isChecked()
    if not config.search_history_enabled:
        config.search_history = {}
