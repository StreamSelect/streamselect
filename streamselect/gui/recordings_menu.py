"""The Recordings section's right-click menu (owner, 2026-11-29).

Groups, separated: Watch | Stop recording, Extend +N | Open recordings folder |
Delete this recording (last, and it asks first: it removes the file). Keyed on
the row's ``recording_id`` and state, not the channel registry.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import QMenu, QMessageBox

from streamselect.core import file_ops
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme


def build_recordings_menu(host, recording_id: str, state: str, dest_path: str) -> QMenu:
    """The menu for one recording row; *host* is MainWindow."""
    exists = bool(dest_path) and Path(dest_path).exists()
    menu = QMenu(host)
    menu.setToolTipsVisible(True)

    def add(icon, text, tip, slot):
        act = menu.addAction(_icon_utils.role_icon(icon, _theme.COLOR_MUTED), text)
        act.setToolTip(tip)
        act.triggered.connect(slot)

    if state == "recording" or (state == "completed" and exists):
        add("play", "Watch", "Play this recording", lambda: host._watch_recording(recording_id))
    if state == "recording":
        menu.addSeparator()
        add("enrich_cancel", "Stop recording", "Stop recording now — what's already recorded is kept",
            lambda: host._cancel_recording(recording_id))
        minutes = int(getattr(host.config, "recording_extend_minutes", 15) or 15)
        add("record_window", f"Extend +{minutes} min", f"Push this recording's end time out by {minutes} minutes",
            lambda: host._extend_recording(recording_id))
    if exists:
        menu.addSeparator()
        add("folder_open", "Open recordings folder", "Show this recording's file in its folder",
            lambda: host._reveal_in_file_manager(dest_path))
        if state != "recording":
            menu.addSeparator()
            add("delete", "Delete this recording…", "Delete the recorded file from disk",
                lambda: delete_recording_file(host, dest_path))
    return menu


def delete_recording_file(host, dest_path: str) -> None:
    """Delete a finished recording's file, after asking; its row leaves the section."""
    name = Path(dest_path).name
    reply = QMessageBox.question(host, "Delete Recording", f'Delete "{name}" from disk?\n\nThis cannot be undone.',
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                 QMessageBox.StandardButton.No)
    if reply != QMessageBox.StandardButton.Yes:
        return
    if file_ops.remove(dest_path):
        host.status(f"Deleted {name}", ms=4000)
    else:
        host.status(f"Could not delete {name}: it may be open in the player", ms=6000, level="error")
    host._refresh_transfer_sections()
