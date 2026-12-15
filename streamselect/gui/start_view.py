"""Which view the app opens on: Settings → Content → Discover shelves → "Start in".

Design "Opening on Your Lists" (HQ2). It used to open on Browse every time.
Automatic, the default, opens on Discover once Watch Alerts, Continue Watching
or Up Next has something in it (Discover's top rows), and on Browse before
that. "Last view" reopens Browse, Discover or the Guide, whichever was showing
when the app closed.

Its own module, like ``settings_text_size``, so the pinned settings and window
files each gain a call, not a block.
"""
from __future__ import annotations

from loguru import logger
from PyQt6.QtWidgets import QComboBox, QFormLayout

#: (stored value, label).
START_VIEW_CHOICES: tuple[tuple[str, str], ...] = (
    ("auto", "Automatic"),
    ("discover", "Discover"),
    ("browse", "Browse"),
    ("epg", "Guide"),
    ("last", "Last view used"),
)

#: ``MainWindow.view_mode`` → the navigation name that reopens it.
_REMEMBERED = {"list": "browse", "discover": "discover", "epg": "epg"}


def add_start_view_row(form: QFormLayout) -> QComboBox:
    """Add the "Start in:" row to *form* and return its combo."""
    combo = QComboBox()
    for value, label in START_VIEW_CHOICES:
        combo.addItem(label, value)
    combo.setToolTip(
        "The view StreamSelect opens on.\n"
        "\n"
        "• Automatic — Discover once your watch queue or Watch Alerts have\n"
        "  titles in them, Browse until then (default).\n"
        "• Last view used — Browse, Discover or the Guide, whichever was\n"
        "  showing when you closed the app.")
    form.addRow("Start in:", combo)
    return combo


def load_start_view(combo: QComboBox, config) -> None:
    """Select ``config.start_view`` in *combo*."""
    i = combo.findData(getattr(config, "start_view", "auto") or "auto")
    combo.setCurrentIndex(i if i >= 0 else 0)


def save_start_view(combo: QComboBox, config) -> None:
    """Write the selected choice back to ``config.start_view``."""
    config.start_view = combo.currentData() or "auto"


def remember(window) -> None:
    """Record the showing view for "Last view used" (no save: the caller saves)."""
    name = _REMEMBERED.get(getattr(window, "view_mode", ""))
    if name:
        window.config.last_view = name


def apply(window) -> None:
    """Open the view the setting names. Called once, just after the window shows."""
    if "_first_source_pending" in window.__dict__:
        return                      # first run: the add-a-source hand-off decides
    choice = getattr(window.config, "start_view", "auto") or "auto"
    if choice == "last":
        choice = getattr(window.config, "last_view", "browse") or "browse"
    if choice in ("discover", "epg"):
        window._navigate_to_view(choice)
        return
    if choice != "auto":
        return                      # Browse: already showing

    def opened(has_titles: bool) -> None:
        # Only if the user has not gone somewhere in the meantime.
        if has_titles and window.view_mode == "list":
            window._navigate_to_view("discover")

    def failed(exc: Exception) -> None:
        logger.warning("Start in: could not check your lists, staying on Browse: {}", exc)

    window._run_data(lambda data: data.discover.has_your_lists(window.config), opened,
                     on_error=failed)
