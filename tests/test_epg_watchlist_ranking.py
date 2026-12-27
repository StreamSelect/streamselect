"""A watch card's search button asks for the card's own term.

The channel order inside a card (yours, last played, best picture) is
``core/guide_shows.ranked``; ``tests/test_guide_shows.py`` covers it."""

from __future__ import annotations

from PyQt6.QtWidgets import QPushButton

from streamselect.core.epg_utils import now_utc
from streamselect.gui.watch_card import WatchCard


def _search_button(card: WatchCard) -> QPushButton:
    return next(b for b in card.findChildren(QPushButton) if "in Search" in b.toolTip())


def test_each_card_searches_for_its_own_term(qtbot):
    asked: list[str] = []
    for term in ("NHL", "MasterChef Canada"):
        card = WatchCard(term, [], now_utc(), preferred={})
        qtbot.addWidget(card)
        card.searchRequested.connect(asked.append)
        assert term in _search_button(card).toolTip()
        _search_button(card).click()
    assert asked == ["NHL", "MasterChef Canada"]
