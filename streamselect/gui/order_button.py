"""The "Order: …" button and its menu: one look and one set of words for every list that
can be put in more than one order (the guide's What's On and Always On, and Sports).

A view says which orders its list has, by key; what each is called is said here once, so
the same order never goes by two names. A new order gets its words in :data:`WORDS`.
"""

from __future__ import annotations

from typing import Callable, NamedTuple, Sequence

from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QActionGroup
from PyQt6.QtWidgets import QMenu, QPushButton

from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme

#: What each order is called, by the key a view stores.
WORDS = {
    "watched": "Most watched",
    "recent": "Last watched",
    "name": "A to Z",
    "az": "A to Z",               # what Sports has always stored for it
    "own": "My order",
    "size": "Biggest first",
    "none": "Not grouped",
    "ending": "Ends soonest",
    "started": "Just started",
    "start": "Start time",
    "channel": "Channel",
    "quality": "Quality",
    "by_sport": "By sport",
    "by_time": "By start time",
}


class OrderPart(NamedTuple):
    """One thing the menu orders."""

    heading: str                       # "Regions"; "" for a menu with one part
    choices: Sequence[str]             # keys of WORDS
    now: str
    pick: Callable[[str], None]
    tips: dict = {}                    # key -> what it does in this list


class OrderButton(QPushButton):
    """Says the order in use; a click opens the menu. *parts* is asked each time."""

    def __init__(self, parts: Callable[[], Sequence[OrderPart]], tip: str = "") -> None:
        super().__init__("")
        self._parts = parts
        _theme.style(self, "FILTER_CONTROL_BTN")
        _icon_utils.set_button_icon(self, "dropdown_caret", trailing=True)
        self.setToolTip(tip)
        self.clicked.connect(lambda: self.order_menu().exec(self.mapToGlobal(QPoint(0, self.height()))))

    def say(self, order: str) -> None:
        self.setText(f"Order: {WORDS[order]}")

    def order_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        for heading, choices, now, pick, tips in self._parts():
            if heading:
                menu.addSection(heading)
            group = QActionGroup(menu)
            for key in choices:
                action = menu.addAction(WORDS[key], lambda k=key, p=pick: p(k))
                action.setCheckable(True)
                action.setChecked(key == now)
                if key in tips:
                    action.setToolTip(tips[key])
                group.addAction(action)
        return menu
