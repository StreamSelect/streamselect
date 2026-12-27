"""The TV guide's tour: its four tabs, then the controls of the tab on screen.

Starts on its own the first time the guide has something to show, once per profile, and
again from Tools ▸ Take the tour. It took the place of the guide's one tip (2026-12-27).
Like the other views' tours it is a row in ``tour_registry``.
"""

from __future__ import annotations

#: ``tips_seen`` key: new in 1.16, so every profile has the four tabs explained once.
GUIDE_TOUR_KEY = "guide_tour_1_16"

#: What each tab is for, in the tabs' order (``epg_view.TABS``).
_TABS = (
    ("My Channels", "The channels you pinned, like and play most, side by side along the hours."),
    ("Watchlist", "The shows you watch for, and when they are on next."),
    ("What's On", "Every channel. Look at what is on now or later, as a list of shows or as a "
     "guide along the hours."),
    ("Always On", "Channels that play one show, actor or theme all day. The ones you watch most "
     "come first; the order button changes that."),
)


def _stops(view) -> list:
    """The stops for what *view* shows now; a control that is not on screen has none."""
    from streamselect.gui.guided_tour import TourStop

    out = [TourStop(name, body, lambda _h: view.tab_bar, area=lambda bar, i=i: bar.tabRect(i))
           for i, (name, body) in enumerate(_TABS)]
    if view.on_now_search.isVisible():
        out.append(TourStop(
            "Find a show", "Finds what is on now and everything after it, by show, channel or "
            "region. Click in the box to pick one of your earlier searches.",
            lambda _h: view.on_now_search))
    if view.region_picker.isVisible():
        out.append(TourStop(
            "Regions", "Click a region to go to it. The sliders button chooses which regions are "
            "listed, and the arrow collapses this list to a strip.", lambda _h: view.region_picker))
    if view.group_picker.isVisible():
        out.append(TourStop(
            "Groups", "Click a group to go to its channels. The sliders button chooses which "
            "groups are listed, and the arrow collapses this list to a strip.",
            lambda _h: view.group_picker))
    return out


def offer_guide_tour(view) -> bool:
    """The first time the guide has something to show, start its tour. True when scheduled."""
    from streamselect.gui.tour_registry import offer

    host = view.window()
    if host is view or getattr(host, "config", None) is None:
        return False
    return offer(host, "guide", view)
