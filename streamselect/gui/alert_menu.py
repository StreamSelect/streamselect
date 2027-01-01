"""The alert items of a game's menu: this event, each team, these two teams.

One builder for the bell, the cards and the lines of the Sports page. A team's item says
what it covers ("every Bemidji State NCAA (Women's) hockey event"): the alert that is set,
else the usual choice (``games_alerts.default_scope``). "More team alerts" has the other
choices; one of those takes the place of the alert the team has for this game.
"""

from __future__ import annotations

from typing import Callable, Iterable

from PyQt6.QtWidgets import QMenu

from streamselect.core.sports_catalog import team_name
from streamselect.data.games_alerts import (
    EITHER_SIDE, THESE_TWO, THIS_EVENT, EventAlert, rule_for, scope_words, scopes_for,
)
from streamselect.data.games_read import GameDTO
from streamselect.gui.qt_text_utils import escape_mnemonic


def set_rule(covering: Iterable[EventAlert], game: GameDTO, kind: str, side: str = ""):
    """The rule of this kind already covering *game*, whatever it is limited to, or None."""
    want = rule_for(kind, game, side)
    return next((a for a in covering if a.like(want)), None)


def every_words(team: str, scope: str, what: str) -> str:
    """"every Bemidji State hockey event", "every Bemidji State event, in any sport"."""
    words = scope_words(scope)
    return f"every {team_name(team)} {words} {what}" if words else f"every {team_name(team)} {what}, in any sport"


def meet_words(game: GameDTO, scope: str) -> str:
    return (f"whenever {team_name(game.team_a)} meet {team_name(game.team_b)} in "
            f"{scope_words(scope) or 'any sport'}")


def add_alert_actions(menu: QMenu, game: GameDTO, covering: Iterable[EventAlert],
                      choose: Callable[[str, str, bool, str], None], *, over: bool = False) -> None:
    """*choose(kind, side, on, scope)*. ``over``: "this event" means nothing any more."""
    covering = list(covering)

    def add(into: QMenu, kind: str, side: str, scope: str, text: str, on: bool) -> None:
        act = into.addAction(escape_mnemonic(f"Alert me {text}"))
        act.setCheckable(True)
        act.setChecked(on)
        act.triggered.connect(lambda checked: choose(kind, side, checked, scope))

    if not over:
        add(menu, THIS_EVENT, "", "", "for this event", set_rule(covering, game, THIS_EVENT) is not None)
    scopes, others = scopes_for(game.sport, game.league), []
    for kind, side in ((EITHER_SIDE, game.team_a), (EITHER_SIDE, game.team_b), (THESE_TWO, "")):
        def text(scope: str, kind=kind, side=side) -> str:
            return f"for {every_words(side, scope, 'event')}" if kind == EITHER_SIDE else meet_words(game, scope)
        mine = set_rule(covering, game, kind, side)
        shown = scopes[0] if mine is None else mine.scope
        add(menu, kind, side, shown, text(shown), mine is not None)
        others += [(kind, side, scope, text(scope)) for scope in scopes if scope != shown]
    if others:
        more = menu.addMenu("More team alerts")
        for n, (kind, side, scope, words) in enumerate(others):
            if n and (kind, side) != others[n - 1][:2]:
                more.addSeparator()
            add(more, kind, side, scope, words, False)
