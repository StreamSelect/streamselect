""""Why is this here?": what the app decided about an event, and what each answer rests on.

Opened from a Sports event's right-click menu (owner, 2026-12-31: "a dialog of all the
way the sport or teams or whatever involved in that card get their organization"). Every
word comes from :mod:`~streamselect.data.event_placing`, which made the decisions.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QFormLayout, QFrame, QGridLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from streamselect.core import sports_catalog
from streamselect.core.epg_utils import when_text
from streamselect.data.event_placing import LEAGUE, EventDTO, Fact, Listing
from streamselect.data.games_broadcasts import BroadcastDTO
from streamselect.data.games_read import GameDTO
from streamselect.gui import theme as _theme
from streamselect.gui.dialog_chrome import action_button, dialog_buttons

CHANGE = "What game is this?…"


def _label(text: str, role: str, *, wrap: bool = True) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(wrap)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    _theme.style(label, role)
    return label


def _of_game(game: GameDTO) -> tuple[tuple[Fact, ...], tuple[Listing, ...]]:
    """A game's: put together from its listings by the finder, or by the user."""
    sport, n = sports_catalog.sport_label(game.sport), game.collections
    why = "You said so." if game.set_by_user else (
        f"The listings of {n} channel groups agree." if n > 1 else "Only one channel group lists it.")
    facts = [Fact("Sport", sport, why), Fact(LEAGUE, game.league_label, why)]
    if game.detail:
        facts.append(Fact("Conference or group", game.detail, "You said so."))
    facts.append(Fact("Teams", f"{game.sides[0]}, {game.sides[2]}",
                      "You said so." if game.set_by_user else "Read from the listings."))
    return tuple(facts), tuple(Listing(f.name, game.title, "TV listings" if f.from_guide else "channel name")
                               for f in game.feeds)


def _explained(item: BroadcastDTO | GameDTO) -> tuple[tuple[Fact, ...], tuple[Listing, ...]]:
    """The facts and listings of *item*; a broadcast's are only what it names."""
    if isinstance(item, GameDTO):
        return _of_game(item)
    if isinstance(item, EventDTO):
        return item.facts, item.listings
    why = "The TV listings say so." if item.from_guide else "The channel's name says so."
    says = f"{sports_catalog.sport_label(item.sport)} · {item.league_label}"
    return ((Fact("Sport", sports_catalog.sport_label(item.sport), why), Fact(LEAGUE, item.league_label, why)),
            tuple(Listing(c.name, item.title, says) for c in item.channels))


class EventWhyDialog(QDialog):
    """See the module docstring. *section* is where the event is listed, *why* the reason."""

    def __init__(self, item: BroadcastDTO | GameDTO, section: str, why: str, parent=None):
        super().__init__(parent)
        self.wants_change = False           # the user went on to "What game is this?"
        self.setWindowTitle("Why is this here?")
        self.setMinimumWidth(640)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(9)
        when = when_text(item.start_utc)
        outer.addWidget(_label(f"{item.matchup if isinstance(item, GameDTO) else item.title} · {when}", "PANEL_BODY"))

        facts, listings = _explained(item)
        form = QFormLayout()
        form.setSpacing(9)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.answers: dict[str, str] = {}
        for fact in (Fact("Listed in", section, why), *facts, Fact("Start", when, "Read from the listing.")):
            self.answers[fact.what] = f"{fact.answer} {fact.why}".strip()
            cell = QWidget()
            col = QVBoxLayout(cell)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(1)
            col.addWidget(_label(fact.answer, "TEXT_MD"))
            if fact.why:
                col.addWidget(_label(fact.why, "TEXT_SM_MUTED"))
            form.addRow(_label(fact.what, "TEXT_MD", wrap=False), cell)
        outer.addLayout(form)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setMaximumHeight(1)
        _theme.style(line, "SEPARATOR_LINE")
        outer.addWidget(line)
        n = len(listings)
        outer.addWidget(_label(f"{n} listings, matched by the same title or teams and start time" if n > 1
                               else "1 listing", "PANEL_BODY"))
        host = QWidget()
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(0, 1)
        for i, listing in enumerate(listings):
            grid.addWidget(_label(listing.channel, "TEXT_MD"), i, 0)
            grid.addWidget(_label(listing.says or "no sport", "TEXT_MD" if listing.says else "TEXT_SM_MUTED",
                                  wrap=False), i, 1, Qt.AlignmentFlag.AlignTop)
        grid.setRowStretch(n, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(host)
        outer.addWidget(scroll, 1)
        can_change = isinstance(item, (EventDTO, GameDTO)) and not getattr(item, "several", False) and not getattr(
            item, "replay", False)
        buttons = dialog_buttons(self, ok="Close", cancel=False, extra=((CHANGE, self._change),) if can_change else ())
        if can_change:
            action_button(buttons, CHANGE).setToolTip("Say what sport, league or tournament, and teams it is")
        outer.addWidget(buttons)

    def _change(self) -> None:
        self.wants_change = True
        self.accept()
