"""Which view the app opens on: Settings → Startup & Updates → "Open on startup".

"Last view used", the default (owner, 2026-12-29), reopens the main view that was
showing when the app closed. Automatic opens on Discover once Watch Alerts,
Continue Watching or Up Next has something in it (Discover's top rows), and on
Browse before that.

Its own module, like ``settings_text_size``, so the pinned settings and window
files each gain a call, not a block.
"""
from __future__ import annotations

from loguru import logger
from PyQt6.QtWidgets import QComboBox, QFormLayout, QGroupBox, QVBoxLayout

LAST = "last"
AUTOMATIC = "your_lists"

#: (stored value, label), the default first.
START_VIEW_CHOICES: tuple[tuple[str, str], ...] = (
    (LAST, "Last view used"),
    ("browse", "Browse"),
    ("discover", "Discover"),
    ("epg", "EPG"),
    ("sports", "Sports"),
    ("recipe", "Recipe"),
    (AUTOMATIC, "Automatic"),
)

#: ``MainWindow.view_mode`` → the navigation name that reopens it.
_REMEMBERED = {"list": "browse", "discover": "discover", "epg": "epg", "sports": "sports", "recipe": "recipe"}


def chosen(config) -> str:
    """The stored choice. "auto" was the old default, saved whether or not anyone
    picked it, so it means the default now; Automatic has a value of its own."""
    value = getattr(config, "start_view", LAST)
    return value if value in dict(START_VIEW_CHOICES) else LAST


def add_startup_group(layout: QVBoxLayout) -> QComboBox:
    """Add the "Startup" group to a settings page and return its combo."""
    group = QGroupBox("Startup")
    form = QFormLayout(group)
    form.setSpacing(8)
    combo = add_start_view_row(form)
    layout.addWidget(group)
    return combo


def add_start_view_row(form: QFormLayout) -> QComboBox:
    """Add the "Open on startup:" row to *form* and return its combo."""
    combo = QComboBox()
    for value, label in START_VIEW_CHOICES:
        combo.addItem(label, value)
    combo.setToolTip(
        "The view StreamSelect opens on.\n"
        "\n"
        "• Last view used — Browse, Discover, the EPG, Sports or Recipe,\n"
        "  whichever was showing when you closed the app (default).\n"
        "• Automatic — Discover once your watch queue or Watch Alerts have\n"
        "  titles in them, Browse until then.")
    form.addRow("Open on startup:", combo)
    return combo


def load_start_view(combo: QComboBox, config) -> None:
    """Select the stored choice in *combo*."""
    combo.setCurrentIndex(max(0, combo.findData(chosen(config))))


def save_start_view(combo: QComboBox, config) -> None:
    """Write the selected choice back to ``config.start_view``."""
    config.start_view = combo.currentData() or LAST


def remember(window) -> None:
    """Record the showing view for "Last view used" (no save: the caller saves).

    A series page counts as the view it was opened from. Any other page (Sources,
    Preferences, a full list) leaves the last main view as it was."""
    mode = getattr(window, "view_mode", "")
    if mode == "series":
        mode = window.__dict__.get("_series_return_view", "list")
    if name := _REMEMBERED.get(mode):
        window.config.last_view = name


def apply(window) -> None:
    """Open the view the setting names. Called once, just after the window shows."""
    if "_first_source_pending" in window.__dict__:
        return                      # first run: the add-a-source hand-off decides
    choice = chosen(window.config)
    if choice == LAST:
        choice = getattr(window.config, "last_view", "browse")
    if choice != "browse" and choice in _REMEMBERED.values():
        window._navigate_to_view(choice)
        return
    if choice != AUTOMATIC:
        return                      # Browse: already showing

    def opened(has_titles: bool) -> None:
        # Only if the user has not gone somewhere in the meantime.
        if has_titles and window.view_mode == "list":
            window._navigate_to_view("discover")

    def failed(exc: Exception) -> None:
        logger.warning("Open on startup: could not check your lists, staying on Browse: {}", exc)

    window._run_data(lambda data: data.discover.has_your_lists(window.config), opened,
                     on_error=failed)
