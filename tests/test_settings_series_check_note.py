"""Settings > Watch Alerts explains when monitored series are checked.

The interval spin box was removed; a note replaces it. Assert it is actually
rendered (visible, wrapped, non-zero width) and that no spin box remains.
"""
from __future__ import annotations

from PyQt6.QtWidgets import QLabel, QSpinBox

from streamselect.core.config import Config
from streamselect.gui.settings_dialog import SettingsDialog

NOTE = "New episodes of monitored series are checked after each catalog refresh."


def test_alerts_page_shows_series_check_note_and_no_spinbox(
        tmp_path, qapp, owned_widgets):
    dlg = SettingsDialog(Config(config_dir=tmp_path), None)
    owned_widgets.own(dlg)
    page = dlg._build_alerts_tab()
    owned_widgets.own(page)
    page.resize(600, 400)
    page.show()
    qapp.processEvents()

    labels = [lb for lb in page.findChildren(QLabel) if lb.text() == NOTE]
    assert len(labels) == 1
    note = labels[0]
    assert note.wordWrap()
    assert note.isVisible()
    assert note.width() > 0
    assert page.findChildren(QSpinBox) == []
