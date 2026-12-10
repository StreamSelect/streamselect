"""Settings → Recording: the default start/end padding a new recording gets.

Its own module rather than one more method on ``SettingsTabsMixin``:
``settings_dialog_tabs.py`` is baselined by ``tests/code_health_baseline.json``
(the project rules — a pinned file at its ceiling means extract to a cohesive new
module, not rebaseline), and this tab is a self-contained concern the same way
``settings_downloads_tab.py`` was split out for the identical reason (DL-1).

Settled in *Catch, Keep, Record*: ``RecordingManager.schedule()``
already applies signed start/end padding, stored per row, defaulting from
``config.recording_pad_start_seconds``/``_end_seconds``. This is the page that
lets that default be changed instead of living only in ``Config``'s field
defaults.

The widgets read/write ``config.recording_pad_start_seconds``/
``_end_seconds`` directly — ``RecordingManager.schedule()`` reads those fields
fresh on every call, so nothing here needs an entry in
``settings_apply.HANDLERS``.
"""

from __future__ import annotations

from PyQt6.QtWidgets import QComboBox, QFormLayout, QGroupBox, QSpinBox, QVBoxLayout, QWidget


class SettingsRecordingTabMixin:
    """The Recording tab builder.

    Mixed into ``SettingsDialog`` alongside ``SettingsTabsMixin`` — same shape
    as ``SettingsDownloadsTabMixin``: ``self._rec_pad_start_spin`` /
    ``self._rec_pad_end_spin`` (read by ``SettingsDialog._load_values``/
    ``_save_values``) resolve exactly as if this method lived there, because
    Python attribute lookup doesn't care which file defined the method that
    set them.
    """

    def _build_recording_tab(self) -> QWidget:
        """Build the Recording tab — the global default padding a new recording gets.

        Only the DEFAULT: ``RecordingManager.schedule()`` stores the offsets
        per row (signed, per-recording, defaulting from here), so changing
        this never rewrites a recording already scheduled. Minutes on
        screen, seconds in config — nobody thinks in 900 seconds.
        """
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(16)
        layout.setContentsMargins(12, 12, 12, 12)

        pad_group = QGroupBox("Default padding")
        pad_form = QFormLayout(pad_group)
        pad_form.setSpacing(8)

        self._rec_pad_start_spin = QSpinBox()
        self._rec_pad_start_spin.setRange(-120, 120)
        self._rec_pad_start_spin.setSuffix(" min")
        self._rec_pad_start_spin.setToolTip(
            "Signed offset on a recording's start, minutes. Negative starts "
            "earlier (skip a pregame hour with -60); positive starts later."
        )
        pad_form.addRow("Start padding:", self._rec_pad_start_spin)

        self._rec_pad_end_spin = QSpinBox()
        self._rec_pad_end_spin.setRange(-120, 120)
        self._rec_pad_end_spin.setSuffix(" min")
        self._rec_pad_end_spin.setToolTip(
            "Signed offset on a recording's end, minutes. Positive runs over "
            "(sport overruns, always); negative ends earlier."
        )
        pad_form.addRow("End padding:", self._rec_pad_end_spin)

        layout.addWidget(pad_group)
        layout.addWidget(self._recording_switch_group())
        layout.addWidget(self._recordings_folder_group())
        layout.addStretch()
        return tab

    def _recording_switch_group(self) -> QGroupBox:
        """When a recording gives up on a channel that sends nothing (owner, 2026-12-03)."""
        group = QGroupBox("When a channel sends nothing")
        form = QFormLayout(group)
        self._rec_failover_spin = QSpinBox()
        self._rec_failover_spin.setRange(0, 600)
        self._rec_failover_spin.setSuffix(" s")
        self._rec_failover_spin.setSpecialValueText("Never")
        self._rec_failover_spin.setToolTip(
            "If a recording's channel sends no video for this long, the recording moves to "
            "another channel with the same game or programme and keeps the same file. "
            "A game tries its channels in the order its card lists them; anything else tries "
            "the same channel on your other sources. Never keeps waiting on the first channel."
        )
        form.addRow("Try another channel after:", self._rec_failover_spin)
        self._rec_prefer_games_combo = QComboBox()
        self._rec_prefer_games_combo.addItem("Keep the one set first", False)
        self._rec_prefer_games_combo.addItem("Prefer games", True)
        self._rec_prefer_games_combo.setToolTip(
            "Two recordings on one source at the same time: a source with one connection "
            "can record only one. Prefer games lets a sports game replace a recording that "
            "isn't a game, with an Undo on the notice."
        )
        form.addRow("When two recordings clash:", self._rec_prefer_games_combo)
        return group

    def _recordings_folder_group(self) -> QGroupBox:
        """Where recordings are saved, and a button to open it (owner: the page didn't say).

        The folder is ``recording_manager.recordings_dir``: "Recordings" under the
        library folder, beside Downloads (the folder setting itself is on the Downloads
        page while downloading is developer-only).
        """
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton

        from streamselect.core.recording_manager import recordings_dir
        from streamselect.gui.file_reveal import open_folder

        group = QGroupBox("Where recordings go")
        row = QHBoxLayout(group)
        folder = recordings_dir(self.config, create=False)   # showing a path never creates it
        self._rec_folder_label = QLabel(str(folder))
        self._rec_folder_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._rec_folder_label.setToolTip("Recordings are saved here, beside Downloads")
        row.addWidget(self._rec_folder_label, 1)
        open_btn = QPushButton("Open folder")
        open_btn.setToolTip("Open the recordings folder")
        open_btn.clicked.connect(lambda: open_folder(folder))
        row.addWidget(open_btn)
        return group
