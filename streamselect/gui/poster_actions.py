"""What a poster card's clicks and buttons do: ONE table for every poster grid.

Discover's shelves, its See-all grid and Search's poster grid show the same
card. Each used to connect the card's signals from its own hand-written list,
and Search's list missed the bookmark, so the button showed and did nothing.
Now every grid wires a card with :func:`wire_card` and hands its relays to the
window with :func:`connect_host`; both refuse a mapping that leaves an action
out, so a button added to the card cannot reach one surface and not another.
"""

from __future__ import annotations

from functools import partial
from typing import Callable, Mapping

#: Action -> the ``_ContentCard`` signal that raises it.
CARD_SIGNALS: dict[str, str] = {
    "select": "clicked",
    "play": "doubleClicked",
    "middle": "middleClicked",
    "menu": "contextMenuRequested",
    "queue": "queueToggleRequested",
    "not_interested": "notInterestedToggled",
}


def _complete(mapping: Mapping[str, object], what: str) -> None:
    missing = set(CARD_SIGNALS) - set(mapping)
    if missing:
        raise ValueError(f"{what} leaves out poster action(s): {sorted(missing)}")


def wire_card(card, handlers: Mapping[str, Callable]) -> None:
    """Connect every action of one card to *handlers* (action -> slot or signal)."""
    _complete(handlers, "wire_card")
    for action, signal in CARD_SIGNALS.items():
        getattr(card, signal).connect(handlers[action])


def relay(source: Mapping[str, object], target: Mapping[str, object]) -> None:
    """Forward each of *source*'s action signals to *target*'s (a nested grid)."""
    _complete(source, "relay source")
    _complete(target, "relay target")
    for action in CARD_SIGNALS:
        source[action].connect(target[action])


def connect_host(signals: Mapping[str, object], host) -> None:
    """Connect a grid's action signals to what the main window does for each."""
    _complete(signals, "connect_host")
    slots = {
        "select": host.show_channel_details_by_id,
        "play": host.play_channel_by_id,
        "middle": host._dispatch_middle_click,
        "menu": host._on_rec_channel_context_menu,
        "queue": partial(toggle_queued, host),
        "not_interested": partial(not_interested_with_undo, host),
    }
    for action in CARD_SIGNALS:
        signals[action].connect(slots[action])


def toggle_queued(host, channel_id: str) -> None:
    """A poster is the title: off takes whichever versions are queued off, on adds this one."""
    removed = host.data.queue.remove_title(channel_id)
    for cid in removed:
        host._remove_sidebar_row("queue", cid)
        host.channel_state_bus.publish(cid, in_queue=False)
    if not removed:
        host._on_details_queue_toggle(channel_id)


def not_interested_with_undo(host, channel_id: str, suppressed: bool) -> None:
    """Mark or clear Not interested from a poster; marking offers Undo."""
    if not suppressed:      # lit by any version, so cleared on each one that has it
        for cid in host.data.user_state.not_interested_versions(channel_id):
            host._not_interested(cid, False)
        return
    host._not_interested(channel_id, True)
    host.notification_manager.show(
        title="Marked Not interested", type="info", auto_dismiss_ms=6000,
        actions=[("Undo", lambda: host._not_interested(channel_id, False))])
