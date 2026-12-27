"""The order of the Sports view's sports and leagues: most watched, A to Z, or your own.

Mixed into :class:`~streamselect.gui.sports_view.SportsView`. In the first two, those with a
game on now or to come are always first (owner, 2026-11-18). **My order** is what you
dragged in the side list while editing (SX-Q8), kept exactly as placed; whatever you never
placed follows, most watched first (SX-Q9). A league moves only within its sport.
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable

from PyQt6.QtCore import QPoint, QTimer
from PyQt6.QtGui import QActionGroup
from PyQt6.QtWidgets import QMenu, QPushButton

from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme

#: The orders (owner, 2026-11-18, and 2026-12-26 for your own).
RANK_WATCHED, RANK_AZ, RANK_OWN = "watched", "az", "own"
_LABELS = {RANK_WATCHED: "Most watched first", RANK_AZ: "A to Z", RANK_OWN: "My order"}
#: ``Config.sports_view_state``: every sport ("hockey") and league ("hockey/NHL") you placed.
OWN_ORDER = "own_order"


def placed(old: list[str], moved: list[str]) -> list[str]:
    """*old* with the entries of *moved* in their new order. One that is not in *moved*
    (a league with nothing listed today) stays right after what it followed."""
    out, anchor = list(moved), None
    for name in old:
        if name not in moved:
            out.insert(out.index(anchor) + 1 if anchor in out else 0, name)
        anchor = name
    return out


class SportsOrderMixin:
    """See the module docstring. The host supplies ``_state``, ``_save``, ``_render``,
    ``_split``, ``_clock`` and ``_watch``."""

    _watch: dict

    @property
    def rank(self) -> str:
        return self._state().get("rank", RANK_WATCHED)

    def _league_watch(self, sport: str, league: str) -> tuple:
        return self._watch.get(f"{sport}/{league}", (frozenset(), 0))

    def _sport_watch(self, sport: str) -> tuple:
        mine = [v for k, v in self._watch.items() if k.split("/", 1)[0] == sport]
        return frozenset().union(*(d for d, _ in mine)), sum(s for _, s in mine)

    def _ranked(self, names: list, watch: Callable, stored: Callable = str) -> list:
        """*names* most-watched first (days watched, then time), never-watched after,
        A–Z; or all A–Z; or as you placed them. *stored* gives a name's key in your order."""
        if self.rank == RANK_AZ:
            return sorted(names, key=str.lower)
        own = {name: i for i, name in enumerate(self._state().get(OWN_ORDER, []))} if self.rank == RANK_OWN else {}

        def key(name):
            days, secs = watch(name)
            mine = stored(name)
            return (own.get(mine.partition("/")[0], len(own)), own.get(mine, len(own)),
                    -len(days), -secs, name.lower())
        return sorted(names, key=key)

    def _ranked_leagues(self, sport: str, leagues: list) -> list:
        return self._ranked(leagues, lambda lg: self._league_watch(sport, lg), lambda lg: f"{sport}/{lg}")

    def _active_first(self, names: list, games_of: Callable, now: datetime, stored: Callable = str) -> list:
        """*names* (already in the chosen order) with those that have a game on now or
        still to come first; those with only finished games after (owner, 2026-11-18).
        What you placed yourself stays where you put it."""
        own = set(self._state().get(OWN_ORDER, [])) if self.rank == RANK_OWN else set()
        kept = [n for n in names if stored(n) in own]
        names = [n for n in names if stored(n) not in own]

        def active(name) -> bool:
            on_now, later, _ = self._split(games_of(name), now)
            return bool(on_now or later)
        flags = {n: active(n) for n in names}
        return kept + [n for n in names if flags[n]] + [n for n in names if not flags[n]]

    def _league_order(self, sport: str, games: list) -> list:
        ranked = self._ranked_leagues(sport, sorted({g.league for g in games}))
        return self._active_first(ranked, lambda lg: [g for g in games if g.league == lg], self._clock(),
                                  lambda lg: f"{sport}/{lg}")

    # ── choosing ───────────────────────────────────────────────────────────

    def _make_rank_button(self) -> QPushButton:
        button = self.rank_button = QPushButton(_LABELS[self.rank])
        button.setFlat(True)
        _icon_utils.set_button_icon(button, "dropdown_caret", trailing=True)
        _theme.style(button, "LINK_BTN_SM")
        button.setToolTip({
            RANK_WATCHED: "Sports and leagues you watched on the most days in the last 30 come first, then the rest A to Z",
            RANK_AZ: "Sports and leagues in A to Z order",
            RANK_OWN: "Sports and leagues in the order you dragged them into",
        }[self.rank] + ". Click to change")
        button.clicked.connect(lambda: self._rank_menu().exec(button.mapToGlobal(QPoint(0, button.height()))))
        return button

    def _rank_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        group = QActionGroup(menu)
        for rank, label in _LABELS.items():
            act = menu.addAction(label, lambda r=rank: self._set_rank(r))
            act.setCheckable(True)
            act.setChecked(rank == self.rank)
            group.addAction(act)
        act.setToolTip("Click the sliders button beside the search box, then drag a sport or league by its handle")
        return menu

    def _set_rank(self, rank: str) -> None:
        self._state()["rank"] = rank
        self._save()
        QTimer.singleShot(0, self._render)

    def _on_moved(self, keys: list) -> None:
        """A sport or league was dragged; *keys* are it and its neighbours, in their new order.
        The first time, everything listed is placed where it was, so nothing else moves."""
        own = self._state().get(OWN_ORDER) or ["/".join(k[1:]) for k, r in self.picker.rows.items() if r.spec.drag]
        self._state()[OWN_ORDER] = placed(own, ["/".join(k[1:]) for k in keys])
        self._set_rank(RANK_OWN)
