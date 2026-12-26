"""The app's own timings and limits: shipped defaults, and the user's choices.

Owner, 2026-11-18: "we should not be hardcoding ANYTHING in the app with regards to
the user experience … predefined but flexible." Sports values live in
``core/games/tuning.py`` (a value per sport); this is the same idea for the rest of
the app, with one value each. A number that shapes what the user sees is one
:class:`AppSpec` here, never a module constant; plumbing (lock waits, debounces,
network timeouts) stays a constant where it is used.

- Only what the user SET is stored (``Config.app_tuning_overrides``), as
  ``{key: [value, default_when_chosen]}``, so an improved default reaches everyone
  who never touched it and :func:`improved` can ask those who did.
- :func:`value` is read where the number is used, each time, never at import. The
  low-level code holds no ``Config``: ``__main__`` and Settings hand the stored
  choices to :func:`use` (same shape as ``core/url_policy.py``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Optional

from streamselect.core.games.tuning import Spec


@dataclass(frozen=True)
class AppSpec(Spec):
    """One value: ``group`` is the Settings page it shows on, ``default`` what ships."""

    default: int = 0


SPECS: tuple[AppSpec, ...] = (
    AppSpec("play_end_margin", "Finished if it stops within:", "playback", "s", 5, 600,
            " s of the end",
            "A movie or episode that stops this close to its end finished. One that stops "
            "earlier was cut off by the source, and you are told.", "", default=60),
    AppSpec("guide_ending_soon", "A guide is ending soon within:", "metadata", "h", 1, 168, " h",
            "A source's guide is marked as running out when its last programme ends this soon",
            "", default=24),
    AppSpec("source_stale", "A source may be out of date after:", "interface", "h", 1, 720, " h",
            "When a channel won't play and its source was last refreshed longer ago than "
            "this, the message suggests refreshing it", "", default=24),
    AppSpec("versions_grouped", "Group a title's versions past:", "interface", "n", 1, 100,
            " versions",
            "With more versions than this, the details pane groups them by region instead of "
            "listing each one", "", default=12),
    AppSpec("tray_items", "Alerts listed in the menu:", "tray", "n", 1, 20, " of each kind",
            "The most sports alerts, and the most Watch Alerts, the tray menu lists", "", default=5),
    AppSpec("tray_ahead", "The menu looks ahead:", "tray", "h", 1, 72, " h",
            "Upcoming alerts further away than this are left off the tray menu", "", default=12),
)
BY_KEY: dict[str, AppSpec] = {s.key: s for s in SPECS}

_chosen: dict[str, list] = {}


def chosen(overrides: Optional[Mapping]) -> dict[str, list]:
    """The stored choices this version knows: ``{key: [value, default_when_chosen]}``."""
    return {k: list(v) for k, v in (overrides or {}).items() if k in BY_KEY}


def use(overrides: Optional[Mapping]) -> None:
    """Take the user's stored choices; :func:`value` answers from them from now on."""
    global _chosen
    _chosen = chosen(overrides)


def value(key: str) -> int:
    """What *key* is now: the user's choice, else the shipped default."""
    mine = _chosen.get(key)
    return int(mine[0]) if mine else BY_KEY[key].default


def set_choice(overrides: dict, key: str, number: int) -> None:
    """Store the user's *number* for *key*, even when it equals today's default."""
    overrides[key] = [int(number), BY_KEY[key].default]


@dataclass(frozen=True)
class Improved:
    """A stored choice whose default has moved since the user chose."""

    key: str
    yours: int
    new: int
    was: int

    @property
    def spec(self) -> AppSpec:
        return BY_KEY[self.key]

    @property
    def heading(self) -> str:
        return "App"


def improved(overrides: Optional[Mapping]) -> list[Improved]:
    """Every stored choice whose default changed since it was chosen."""
    return [Improved(k, int(v), BY_KEY[k].default, int(was))
            for k, (v, was) in sorted(chosen(overrides).items()) if int(was) != BY_KEY[k].default]


def keep_mine(overrides: dict, item: Improved) -> None:
    """Keep the user's value; note the new default so this change is not asked again."""
    overrides[item.key] = [item.yours, item.new]


def take_new(overrides: dict, item: Improved) -> None:
    """Forget the choice: the value follows the defaults again."""
    overrides.pop(item.key, None)
