"""Discover's first-time tour for the 1.5 layout (owner, 2026-11-28: "the next urgent thing").

Starts on its own the first time Discover finishes loading after the update, once per
profile (``Config.tips_seen``; Tools ▸ Show tips again shows it again). Like the Sports
tour it runs through ``guided_tour.offer_view_tour``: the guided tour's overlay with stops for what is on
screen now: a stop whose control is not there (no pins, no open shelf) is left out.
"""

from __future__ import annotations

#: ``tips_seen`` key: new in 1.5, so every profile sees the reworked Discover explained once.
DISCOVER_TOUR_KEY = "discover_tour_1_5"


def _stops(view) -> list:
    """The stops for what *view* shows now."""
    from streamselect.gui.discover_groups import LISTS, PINNED
    from streamselect.gui.guided_tour import TourStop

    def on_screen(w):
        return w is not None and w.isVisible()

    out = []
    lists = view._groups.get(LISTS)
    if on_screen(lists):
        out.append(TourStop(
            "Discover", "Discover is in sections: your shelves (Watch Later, Recommended, your "
            "Watch Queue), Discover's own, every genre, the years and decades, and the "
            "provider's categories. Click a section's heading to fold it away; it stays the "
            "way you leave it.", lambda _h, w=lists.heading: w))
    pinned = view._groups.get(PINNED)
    if on_screen(pinned):
        out.append(TourStop(
            "Pinned", "Shelves you pin stay at the very top. Pin any shelf, a genre or a year "
            "included, with its pin or from its right-click menu.", lambda _h, w=pinned: w))
    row = next((s for s in view._shelf_widgets.values() if not s._collapsed and on_screen(s)), None)
    if row is not None:
        out.append(TourStop(
            "An open shelf", "Swipe sideways, hold Shift while turning the wheel, or drag its "
            "bar to see more; arrows show while you point at it. Point at a poster for a "
            "Watch Later button; your like, dislike or not-interested mark shows in the "
            "corner. Click the shelf's name to collapse it; right-click it for pin, hide, "
            "see all, and delete for your own lists and recipes.", lambda _h, w=row: w))
    tile = next((s.tile for s in view._shelf_widgets.values()
                 if s._collapsed and on_screen(getattr(s, "tile", None))), None)
    if tile is not None:
        out.append(TourStop(
            "A collapsed shelf", "Each collapsed shelf is a tile with its four newest titles; "
            "point at a poster for its name. Click the tile to open the shelf right there; "
            "the next time Discover opens, open shelves come first. Right-click for its "
            "actions.", lambda _h, w=tile: w))
    if on_screen(view._shelf_filter):
        out.append(TourStop(
            "Find a shelf", "Type a shelf's name to show only the shelves that match. Manage "
            "puts your shelves in order and brings back hidden ones.",
            lambda _h, w=view._shelf_filter: w))
    return out


def offer_discover_tour(view) -> bool:
    """The first time Discover has loaded, start its tour. Returns True when scheduled."""
    from streamselect.gui.guided_tour import offer_view_tour
    host = view.window()
    if host is view or getattr(host, "config", None) is None:
        return False
    return offer_view_tour(host, view, DISCOVER_TOUR_KEY, _stops)
