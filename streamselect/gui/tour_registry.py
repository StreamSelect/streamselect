"""Every guided tour in the app, in one table (owner, 2026-12-01: "work across the entire app").

A tour is a row: an id, the menu label, its once-per-profile key (``tips_seen``), the
view it belongs to, how to open that view, the stops for what that view shows now,
and when the view is ready to be toured. Adding a tour to a view is one row here plus
its stops function; the view only says when it is ready by calling :func:`offer`.

* :func:`offer` — the first time a view is ready, its tour (once per profile).
* :func:`replay` — Tools ▸ Take the tour ▸ <tour>: open that view and tour it again.

The overlay, its cards and the "Show tips again" reset are ``guided_tour`` and
``just_in_time_tips``; this module only says which tours exist.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from PyQt6.QtCore import QTimer


@dataclass(frozen=True)
class Tour:
    """One tour."""

    id: str
    label: str                                   # Tools ▸ Take the tour ▸ <label>
    key: str                                     # tips_seen key: shown once per profile
    #: The stops for the view as it is now; None for the main tour's fixed stops.
    stops: Optional[Callable[[object], list]] = None
    #: The view this tour belongs to, on the host (MainWindow); None: the window itself.
    view: Optional[Callable[[object], object]] = None
    #: Switch the host to that view (for a replay from the menu).
    open_view: Optional[Callable[[object], None]] = None
    #: Whether the view has something to show yet (a tour of an empty view is skipped).
    ready: Callable[[object], bool] = lambda _view: True


def tours() -> tuple[Tour, ...]:
    """The table. Built on call: the stops live in their views' modules."""
    from streamselect.gui import discover_tour, guide_tour, sports_tips
    from streamselect.gui.just_in_time_tips import TOUR_KEY

    return (
        Tour("main", "The app", TOUR_KEY),
        Tour("discover", "Discover", discover_tour.DISCOVER_TOUR_KEY, stops=discover_tour._stops,
             view=lambda h: h.__dict__.get("discover_view"),
             open_view=lambda h: h.switch_to_discover_view(),
             ready=lambda v: bool(getattr(v, "_loaded", False))),
        Tour("guide", "TV guide", guide_tour.GUIDE_TOUR_KEY, stops=guide_tour._stops,
             view=lambda h: h.__dict__.get("epg_view"),
             open_view=lambda h: h.switch_to_epg_view(),
             ready=lambda v: bool(v._provider_ids)),
        Tour("sports", "Sports", sports_tips.SPORTS_TOUR_KEY, stops=sports_tips._stops,
             view=lambda h: h.__dict__.get("sports_view"),
             open_view=lambda h: h.switch_to_sports_view(),
             ready=lambda v: bool(v.cards or v.rows)),
    )


def _tour(tour_id: str) -> Tour:
    return next(t for t in tours() if t.id == tour_id)


def offer(host, tour_id: str, view) -> bool:
    """The first time *view* is ready, start its tour. Returns True when scheduled."""
    from streamselect.gui.guided_tour import offer_view_tour

    tour = _tour(tour_id)
    if tour.stops is None or not tour.ready(view):
        return False
    return offer_view_tour(host, view, tour.key, tour.stops)


def replay(host, tour_id: str) -> None:
    """Take *tour_id* again: the main tour now, a view's tour once its view is open and ready."""
    from streamselect.gui.guided_tour import start_tour

    tour = _tour(tour_id)
    if tour.stops is None:
        start_tour(host)
        return
    host.config.tips_seen = [k for k in (host.config.tips_seen or []) if k != tour.key]
    tour.open_view(host)
    view = tour.view(host)
    # Ready now: tour it. Not yet (still loading): its own offer() when it is ready does.
    if view is not None:
        QTimer.singleShot(0, lambda: offer(host, tour_id, view))
