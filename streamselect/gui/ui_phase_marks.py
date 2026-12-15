"""Where the main thread's slow steps are timed, in one list.

Each entry wraps a method in :func:`ui_phase.timed`, so a freeze while it runs
is reported under its name and a run slower than ``SLOW_PHASE_MS`` leaves a
log line. The entries are the steps the freeze log named most often on the
owner's machine (2026-12-13); several live in files at their size limit, which
is why they are listed here instead of decorated where they are defined.

A renamed or removed method makes :func:`install` raise at launch, which the
launch smoke test catches: the list cannot quietly stop timing something.
"""

from __future__ import annotations

import importlib

from streamselect.gui import ui_phase as _phase

#: (module, class, method, phase name)
MARKS: tuple[tuple[str, str, str, str], ...] = (
    ("streamselect.gui.discover_view", "DiscoverView", "refresh", "discover.refresh"),
    ("streamselect.gui.discover_groups", "ShelfGroup", "relayout", "discover.group_relayout"),
    ("streamselect.gui.discover_shelf", "_Shelf", "_build_ui", "discover.shelf_build"),
    ("streamselect.gui.discover_browse", "_BrowseView", "load", "discover.browse_load"),
    ("streamselect.gui.discover_browse", "_BrowseView", "_rebuild", "discover.browse_rebuild"),
    ("streamselect.gui.filter_panel", "FilterPanel", "update_data", "filter_panel.update_data"),
    ("streamselect.gui.details_pane", "DetailsPaneWidget", "_configure_for", "details.configure"),
    ("streamselect.gui.details_similar", "_SimilarSection", "load", "details.similar_load"),
    ("streamselect.gui.details_versions", "_VersionSection", "load", "details.versions_load"),
    ("streamselect.gui.sidebar.recordings", "RecordingsSection", "refresh_progress",
     "sidebar.recordings_render"),
)

_installed = False


def install() -> None:
    """Wrap every listed method once. Raises if one no longer exists."""
    global _installed
    if _installed:
        return
    for module, cls_name, method, name in MARKS:
        cls = getattr(importlib.import_module(module), cls_name)
        fn = cls.__dict__[method]          # KeyError: renamed or moved; fix the list
        setattr(cls, method, _phase.timed(name)(fn))
    _installed = True
