"""Features that are built but not yet offered to everyone.

Recording live channels is offered to everyone (owner, 2026-11-29: "plug in the
recording feature"). Downloading titles works but is not finished, so every way
into it stays out of sight unless STREAMSELECT_DEV is set. Nothing is removed:
existing downloads stay in the database, and the download manager still starts,
so anything already queued finishes.

Each surface asks about ITS feature by name (:func:`offered`): a sidebar section
id, a settings page id or a right-click action id. The one table below says which
feature each name belongs to.
"""
from __future__ import annotations

from streamselect.core.config import dev_mode_enabled

#: Sidebar sections that belong to downloading and recording.
CAPTURE_SIDEBAR_SECTIONS = ("downloads", "recordings")
#: Settings pages that belong to downloading and recording.
CAPTURE_SETTINGS_PAGES = ("downloads", "recording")
#: Right-click menu entries that start a download or a recording.
CAPTURE_MENU_ACTIONS = ("download", "record", "record_window", "record_programme")

#: Names (sections, pages, actions) that are RECORDING; every other capture name is a download.
_RECORDING = frozenset({"recordings", "recording", "record", "record_window", "record_programme"})


def capture_enabled() -> bool:
    """True when DOWNLOADING is offered in the interface (developer mode for now)."""
    return dev_mode_enabled()


def offered(name: str) -> bool:
    """Whether the capture feature *name* belongs to is offered.

    Args:
        name: A section, settings page or menu action id from the tables above.

    Returns:
        True for anything recording; for a download, :func:`capture_enabled`.
    """
    return True if name in _RECORDING else capture_enabled()
