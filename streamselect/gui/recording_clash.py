"""Clashes settled without asking: a record rule's, and a game when games come first.

Two recordings on one source want its one connection at once. A clash the user
made by hand is asked about (``_resolve_recording_conflict``). These two are not:

- **Games come first** (Settings ▸ Recording, owner 2026-12-09): a sports game
  replaces recordings that aren't games, and the notice offers Undo.
- **A record rule's game** otherwise loses to the one set first (AR5) and is
  cancelled with a notice; the cancelled row keeps the rule from trying again.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from streamselect.core.recording_manager import ScheduleOutcome


def settle_clash_without_asking(host, outcome: "ScheduleOutcome", name: str, *,
                                auto: bool, is_game: bool) -> bool:
    """Settle *outcome*'s clash if no question is needed; True when it was.

    Args:
        host: The main window (``recording_manager``, ``notification_manager``, ``config``).
        outcome: A scheduled recording with ``conflicts``.
        name: The new recording's title, for the notice.
        auto: A record rule scheduled it.
        is_game: It is a sports game.
    """
    manager = host.recording_manager
    others = ", ".join(n for _rid, n in outcome.conflicts)
    if (is_game and host.config.recording_clash_prefer_games
            and not outcome.game_conflicts):
        replaced = [rid for rid, _n in outcome.conflicts]
        for rid in replaced:
            manager.cancel(rid)

        def _undo() -> None:
            manager.cancel(outcome.recording_id)
            for rid in replaced:
                manager.restore(rid)

        host.notification_manager.show(
            title=f"Recording {name} instead of {others}",
            message=("This source allows one connection, and games come first "
                     "(Settings ▸ Recording)."),
            type="info", dismissible=True, actions=[("Undo", _undo)])
        return True
    if auto:
        manager.cancel(outcome.recording_id)
        host.notification_manager.show(
            title=f"Not recording {name}: it clashes",
            message=(f"This source allows one connection and {others} is recording then. "
                     f"Record it by hand to choose which one."),
            type="warning", dismissible=True)
        return True
    return False
