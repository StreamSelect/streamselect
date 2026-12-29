"""Settings → Startup & Updates: what the app opens on, and the update check it makes then.

A page of its own (owner, 2026-12-29: "that setting really shouldn't be under
discover shelves"): Interface, the other candidate, is at its height limit.
"""

from __future__ import annotations

from PyQt6.QtWidgets import QCheckBox, QGroupBox, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from streamselect.gui.start_view import add_startup_group


class SettingsStartupTabMixin:
    """The Startup & Updates page builder, mixed into ``SettingsDialog``."""

    def _build_startup_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(16)
        layout.setContentsMargins(12, 12, 12, 12)
        self._start_view_combo = add_startup_group(layout)

        updates_group = QGroupBox("Updates")
        updates_layout = QVBoxLayout(updates_group)
        updates_layout.setSpacing(8)

        self._update_check_enabled_check = QCheckBox("Automatically check for updates")
        self._update_check_enabled_check.setToolTip(
            "When on, the packaged app checks GitHub for a newer release on startup\n"
            "(at most once a day) and offers to download it. Running from source is\n"
            "never auto-checked — use the button below to check on demand."
        )
        updates_layout.addWidget(self._update_check_enabled_check)

        check_now_row = QHBoxLayout()
        self._check_updates_btn = QPushButton("Check for updates now")
        self._check_updates_btn.setToolTip("Check GitHub Releases for a newer version right now.")
        self._check_updates_btn.clicked.connect(self.check_updates_requested.emit)
        check_now_row.addWidget(self._check_updates_btn)
        check_now_row.addStretch()
        updates_layout.addLayout(check_now_row)

        layout.addWidget(updates_group)
        layout.addStretch()
        return tab
