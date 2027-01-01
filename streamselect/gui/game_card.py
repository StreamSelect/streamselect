"""A game on the Sports view: its card, and the list of channels showing it.

Design: The Sports Desk rev 3 (SV-Q17-Q36). Built from existing parts — the
shared progress bar, the details pane's chip, the region/quality chips, the
icon button factory — so nothing here draws its own copy of something the app
already draws.

* A card: LIVE or the start time · title · progress bar (times in its tooltip)
  · the league only where the header doesn't say it · the play line "▶ [US] STATION" (one click plays) with a live-mark
  "+N" chip that opens the card. Double-click anywhere plays the same channel.
* An open card lists every channel: click a name to play it; a PREFERRED chip
  (solid on your pick, dashed on a hovered row) and an eye (hide, on hover)
  are the only controls. Hidden channels are counted, never silently gone.
* While a channel plays, the top line reads PLAYING in green and the row is
  marked where it is; the list never reorders under the cursor.
* A later or finished game is a ``GameLine`` in a start-time group: a fixed
  time cell, then the row (The Sports Desk rev 5, SV-Q44-Q52).
"""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from typing import Callable, Optional

from PyQt6.QtCore import QPoint, Qt, pyqtSignal
from PyQt6.QtGui import QFont, QFontMetrics, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)

from streamselect.core.epg_utils import fmt_time
from streamselect.core.quality_vocab import quality_tooltip
from streamselect.core.sports_catalog import team_name
from streamselect.core.stream_info import _rate as rate_text
from streamselect.data.games_read import (
    DIDNT_PLAY, ENDING, ON_NOW, UPCOMING, WRONG_CONTENT, GameDTO, GameFeedDTO, reported_before_words,
)
from streamselect.gui import cursor_affordance, icons
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.badge_utils import make_region_chip
from streamselect.gui.channel_menu import ChannelMenuContext, add_channel_action
from streamselect.gui.chip_row import CHIP_LANG, measured_chip, quality_badge
from streamselect.gui.detail_chips import make_chip
from streamselect.gui.progress_paint import ProgressBar, elapsed_pct
from streamselect.gui.qt_text_utils import escape_mnemonic

#: Width of a closed card (SV-Q22: fixed for now, revisit after use).
CARD_WIDTH = 280
#: Width of a channel row's flag column: the 12 px flag and a little air.
FLAG_COLUMN = 16
#: A channel row whose report counts now: dimmed slightly, less than a card.
REPORTED_ROW_OPACITY = 0.6
#: A card whose channel the user reported, as the sidebar dims an unavailable row.
REPORTED_OPACITY = 0.45

#: Hide scopes the eye's menu offers (SV-Q28).
HIDE_CHANNEL, HIDE_COLLECTION, HIDE_EVERYWHERE = "channel", "collection", "everywhere"


def _keep_space(*widgets: QWidget) -> None:
    """A control that appears on hover keeps its space hidden, so rows never shift."""
    for w in widgets:
        sp = w.sizePolicy()
        sp.setRetainSizeWhenHidden(True)
        w.setSizePolicy(sp)


def report_mark(feed: Optional[GameFeedDTO]) -> Optional[QLabel]:
    """The flag on a reported channel (SV-Q39), or on one reported before (Sticky
    Channel Reports Q2, Q8), its tooltip saying which; None when neither. One mark
    for a channel row and a card."""
    if feed is None or not (feed.report or feed.reported_before):
        return None
    mark = QLabel()
    _theme.style(mark, "TEXT_SM_MUTED")
    _icon_utils.set_label_icon(mark, "reported", 12)
    mark.setToolTip(feed.report or reported_before_words(feed.reported_before)[1])
    return mark


def add_report_actions(menu: QMenu, feed: GameFeedDTO, report) -> None:
    """The two channel reports, worded as what the user saw (owner, 2026-11-13).

    "Nothing showing" (``DIDNT_PLAY``): black, an empty window, or it never loaded —
    what the user saw, not why: a dead stream and a slot with no game look the same
    (owner, 2026-11-13: "No picture" read as a broken stream when there was no game). "Not this game" (``WRONG_CONTENT``): a picture, but not the game
    on the card. One wording for a card and a channel row. Each is ticked while it
    counts on ``feed`` (owner: "there's no indication I did anything"); choosing a
    ticked one takes it back. ``report(kind, on)`` emits.
    """
    for label, kind in (("Nothing showing", DIDNT_PLAY), ("Not this game", WRONG_CONTENT)):
        act = menu.addAction(escape_mnemonic(label))
        act.setCheckable(True)
        act.setChecked(kind in feed.reported)
        act.triggered.connect(lambda on, k=kind: report(k, on))


def add_state_actions(menu: QMenu, finish, feed: Optional[GameFeedDTO], report) -> None:
    """What can be said of anything on now, the same on every Sports card: it is over, or
    its channel shows nothing or something else. ``finish()``; ``report(kind, on)``."""
    menu.addAction("Mark as finished").triggered.connect(lambda: finish())
    if feed is not None and feed.channel_id:
        menu.addSeparator()
        add_report_actions(menu, feed, report)


class ChannelRow(QWidget):
    """One channel showing a game: language · title · codecs · note · PREFERRED, then the
    list's columns: region · EPG · tier · FPS · eye (The Sports Desk rev 8)."""

    play = pyqtSignal(str)                    # channel id
    prefer = pyqtSignal(object)               # GameFeedDTO, or None to clear
    hideRequested = pyqtSignal(object, str)   # GameFeedDTO, scope (never `hide`: that shadows QWidget.hide)
    unhideRequested = pyqtSignal(object)      # GameFeedDTO
    reportRequested = pyqtSignal(object, str)  # GameFeedDTO, kind (DIDNT_PLAY / WRONG_CONTENT)
    unreportRequested = pyqtSignal(object, str)  # GameFeedDTO, kind: take that report back
    clearReportsRequested = pyqtSignal(object)  # GameFeedDTO

    def __init__(self, feed: GameFeedDTO, league: str, *, preferred: bool, playing: bool,
                 hidden: bool = False, slots: Optional[dict] = None, parent=None):
        super().__init__(parent)
        self.feed = feed
        self._preferred = preferred
        self._hidden = hidden
        self._league = league
        self.setObjectName("gameChannelRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        _theme.style(self, "GAME_CHANNEL_ROW")
        if not hidden:
            cursor_affordance.set_clickable(self, True)
            self.setToolTip(f"Click to play\n{feed.name}\n{feed.channel_collection or feed.collection}")
        # The row as designed in The Sports Desk rev 8 (SV-Q68-Q80): what it is on the
        # left — language (only when measured), title, codec chips, a note when two
        # rows would read the same, PREFERRED — and what you'll get in columns on the
        # right that the whole list shares: region, EPG, tier, FPS. Widths come from
        # ChannelList (``chip_slots``), held even on a row without that chip.
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 1, 2, 1)
        row.setSpacing(4)
        slots = slots or {}
        # Language, then the report flag, each in a column held on every row and in
        # every game, so a name never moves with what its neighbours carry (owner,
        # 2026-11-23). The flag: one small icon, no chip (SV-Q39), its tooltip says why.
        _add_in_slot(row, language_chip(feed.language) if feed.language else None, slots.get("language", 0))
        self.report_icon = report_mark(feed)
        _add_in_slot(row, self.report_icon, FLAG_COLUMN)
        if feed.report:
            # A report that counts now dims the row slightly, the grey flag saying why
            # (owner, 2026-11-23); one only remembered keeps full strength and its date.
            dim = QGraphicsOpacityEffect(self)
            dim.setOpacity(REPORTED_ROW_OPACITY)
            self.setGraphicsEffect(dim)
        if playing:
            mark = QLabel()
            _theme.style(mark, "ALERT_NEW_MATCH_BADGE")
            _icon_utils.set_label_icon(mark, "play", 12)
            row.addWidget(mark)
        self.name = QLabel(feed.title)
        _theme.style(self.name, "ALERT_NEW_MATCH_BADGE" if playing else
                     "TEXT_SM_MUTED" if hidden else "CHANNEL_NAME_LIVE")
        row.addWidget(self.name)
        self.reported_on = None
        if feed.reported_before and not feed.report:
            # The date is what tells "reported before" from "reported now" (Q2, B).
            label, tip = reported_before_words(feed.reported_before)
            self.reported_on = QLabel(f"· {label}")
            _theme.style(self.reported_on, "TEXT_SM_MUTED")
            self.reported_on.setToolTip(tip)
            row.addWidget(self.reported_on)
        for word in feed.codecs:                 # HEVC / RAW right after the title (owner)
            row.addWidget(quality_chip(word))
        if feed.detail:
            note = QLabel(f"· {feed.detail}")
            _theme.style(note, "TEXT_SM_MUTED")
            row.addWidget(note)
        self.pref_chip = None
        if not hidden:
            # PREFERRED: one chip, label and button (owner, SV-Q29 follow-up), right
            # after the name (owner, 2026-11-14).
            self.pref_chip = make_chip("PREFERRED", "COLOR_TEXT_HI" if preferred else "COLOR_MUTED",
                                       dashed=not preferred, selected=preferred)
            self.pref_chip.setToolTip(f"Your preferred channel for {league} games — click to clear"
                                      if preferred else f"Make this your preferred channel for {league} games")
            self.pref_chip.clicked.connect(lambda: self.prefer.emit(None if self._preferred else self.feed))
            self.pref_chip.setVisible(preferred)
            row.addWidget(self.pref_chip)
        row.addStretch(1)
        _add_in_slot(row, make_region_chip(feed.region, self) if feed.region else None, slots.get("region", 0))
        _add_in_slot(row, guide_chip() if feed.from_guide else None, slots.get("epg", 0))
        _add_in_slot(row, quality_chip(feed.tier, feed.verified) if feed.tier else None, slots.get("tier", 0))
        _add_in_slot(row, fps_chip(feed.fps) if feed.fps else None, slots.get("fps", 0))
        if hidden:
            self.eye = _icon_utils.icon_button("visibility_toggle", f"Show this channel again in {league} games", px=13)
            self.eye.clicked.connect(lambda: self.unhideRequested.emit(self.feed))
            row.addWidget(self.eye)
            return
        self.eye = _icon_utils.icon_button("hide", f"Hide this channel from {league} games", px=13)
        self.eye.clicked.connect(lambda: self._hide_menu(league))
        self.eye.setVisible(False)
        row.addWidget(self.eye)
        _keep_space(self.pref_chip, self.eye)

    def _add_hide_actions(self, menu: QMenu, league: str) -> None:
        for label, scope in ((f"Hide this channel from {league} games", HIDE_CHANNEL),
                             (f"Hide \u201c{self.feed.station}\u201d from {league} games", HIDE_COLLECTION)):
            menu.addAction(escape_mnemonic(label)).triggered.connect(lambda _=False, s=scope: self.hideRequested.emit(self.feed, s))
        menu.addSeparator()
        add_channel_action(menu, "hide", ChannelMenuContext([self.feed.channel_id], surface="game"),
                           lambda: self.hideRequested.emit(self.feed, HIDE_EVERYWHERE))

    def _hide_menu(self, league: str) -> None:
        menu = QMenu(self)
        self._add_hide_actions(menu, league)
        menu.exec(self.eye.mapToGlobal(QPoint(0, self.eye.height())))

    def build_context_menu(self, league: str) -> QMenu:
        """Every channel action in one place: play, preferred, hide, then the two
        reports (``add_report_actions``)."""
        menu = QMenu(self)
        menu.addAction("Play").triggered.connect(lambda: self.play.emit(self.feed.channel_id))
        menu.addAction(escape_mnemonic(f"Clear PREFERRED for {league} games" if self._preferred
                       else f"Make PREFERRED for {league} games")).triggered.connect(
            lambda: self.prefer.emit(None if self._preferred else self.feed))
        self._add_hide_actions(menu.addMenu(escape_mnemonic(f"Hide from {league} games")), league)
        menu.addSeparator()
        if self.feed.reported_before and not self.feed.report:
            day = reported_before_words(self.feed.reported_before)[0].removeprefix("reported ")
            menu.addAction(f"Reported before: nothing showing, last on {day}").setEnabled(False)
        add_report_actions(menu, self.feed, lambda kind, on: (
            self.reportRequested if on else self.unreportRequested).emit(self.feed, kind))
        # Forgets the memory too, so it stays enabled while the channel is remembered (Q6).
        clear = menu.addAction("Forget reports")
        clear.setEnabled(bool(self.feed.report or self.feed.reported_before))
        clear.triggered.connect(lambda: self.clearReportsRequested.emit(self.feed))
        return menu

    def contextMenuEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._hidden:
            return
        self.build_context_menu(self._league).exec(event.globalPos())

    # Controls appear on hover only (or when active: your PREFERRED chip stays).
    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self.pref_chip is not None:
            self.pref_chip.setVisible(True)
            self.eye.setVisible(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self.pref_chip is not None:
            self.pref_chip.setVisible(self._preferred)
            self.eye.setVisible(False)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton and not self._hidden and self.feed.channel_id:
            self.play.emit(self.feed.channel_id)
        super().mousePressEvent(event)


def guide_chip() -> QLabel:
    """"EPG": this channel was found through the programme guide."""
    epg = QLabel("EPG")
    epg.setToolTip("Found in the programme guide, which is less reliable than channel names")
    _theme.style(epg, "GAME_GUIDE_CHIP")
    return epg


def quality_chip(token: str, verified: bool = False) -> QWidget:
    """The app's one quality chip — tier-coloured text on a neutral hairline, no
    fill — as the details pane and the sidebar draw it (owner report 2026-11-14:
    the solid-fill chip here broke the standard). ``verified``: the app measured
    it while playing, so it carries the measured mark."""
    chip = quality_badge(token.upper(), verified=verified)
    chip.setToolTip(("Measured while playing: " if verified else "") + quality_tooltip(token))
    return chip


def language_chip(code: str) -> QWidget:
    """The audio language playing this channel measured ("EN", with the mark). Never
    guessed from the region or the name (owner, SV-Q78): feeds from other countries
    often carry the English broadcast with only local ads."""
    chip = measured_chip(CHIP_LANG, code, verified=True)
    chip.setToolTip(f"Audio language measured while playing: {code}")
    return chip


def bitrate_chip(kbps: int) -> QWidget:
    """The video bitrate while watching, live from the player and averaged over a few
    seconds (SV-Q82): a collapsing number is a stream that stopped showing anything.
    Hidden until a reading exists."""
    chip = quality_badge(rate_text(kbps) if kbps else "", verified=True)
    chip.setToolTip("Video bitrate, live from the player, averaged over the last few seconds")
    chip.setVisible(bool(kbps))
    return chip


def fps_chip(fps: str) -> QWidget:
    """The frame rate playing this channel measured (SV-Q75), in the quality chip's style."""
    chip = quality_badge(fps, verified=True)
    chip.setToolTip(f"Frame rate measured while playing: {fps}")
    return chip


def chip_slots(feeds) -> dict:
    """Column widths for a channel list: its widest chip of each kind (0 when no row
    has one, so a list keeps no empty column), except language, held at least a
    two-letter chip wide in every list so names line up from game to game."""
    def width(make, values) -> int:
        out = 0
        for v in values:
            w = make(v)
            w.ensurePolished()
            out = max(out, w.sizeHint().width())
            w.deleteLater()
        return out
    feeds = list(feeds)
    return {
        "language": width(language_chip, {f.language for f in feeds if f.language} | {"EN"}),
        "region": width(lambda r: make_region_chip(r), {f.region for f in feeds if f.region}),
        "epg": width(lambda _v: guide_chip(), {True for f in feeds if f.from_guide}),
        "tier": width(lambda tv: quality_chip(*tv), {(f.tier, f.verified) for f in feeds if f.tier}),
        "fps": width(fps_chip, {f.fps for f in feeds if f.fps}),
    }


def _add_in_slot(row: QHBoxLayout, chip: Optional[QWidget], width: int) -> None:
    """*chip* (or nothing) in a slot *width* wide; no slot when *width* is 0."""
    if not width:
        if chip is not None:
            row.addWidget(chip)
        return
    slot = QWidget()
    slot.setFixedWidth(width)
    h = QHBoxLayout(slot)
    h.setContentsMargins(0, 0, 0, 0)
    if chip is not None:
        h.addWidget(chip)
    h.addStretch(1)
    row.addWidget(slot)


def preferred_feed_id(game: GameDTO, preferred_key: Optional[str]) -> Optional[str]:
    """The one channel a package preference stands for: the first of *game*'s
    playable feeds (in their order) from that package that is not reported."""
    return next((f.channel_id for f in game.playable
                 if f.collection_key == preferred_key and not f.report), None)


class ChannelList(QWidget):
    """Every channel showing a game, then "N hidden channels · show" when some are hidden.

    A preference is saved per package (``preferred_key``), but PREFERRED shows on ONE
    row: the channel the card plays from that package, the first not reported (owner,
    2026-11-18). ``preferred_channel`` names it when the rows are not in ranked order
    (an open list keeps its order after PREFERRED); by default it is the first such row.
    """

    play = pyqtSignal(str)
    prefer = pyqtSignal(object, object)       # GameDTO, GameFeedDTO | None
    hideRequested = pyqtSignal(object, object, str)   # GameDTO, GameFeedDTO, scope
    unhideRequested = pyqtSignal(object, object)      # GameDTO, GameFeedDTO
    reportRequested = pyqtSignal(object, object, str)  # GameDTO, GameFeedDTO, kind
    unreportRequested = pyqtSignal(object, object, str)  # GameDTO, GameFeedDTO, kind
    clearReportsRequested = pyqtSignal(object, object)  # GameDTO, GameFeedDTO

    def __init__(self, game: GameDTO, *, preferred_key: Optional[str], playing_id: Optional[str],
                 show_hidden: bool, preferred_channel: Optional[str] = None, parent=None):
        super().__init__(parent)
        self.game = game
        if preferred_channel is None and preferred_key:
            preferred_channel = preferred_feed_id(game, preferred_key)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(1)
        self.rows: list[ChannelRow] = []
        slots = chip_slots([*game.playable, *(game.hidden if show_hidden else ())])
        for f in game.playable:
            r = ChannelRow(f, game.league_label, preferred=bool(f.channel_id) and f.channel_id == preferred_channel,
                           playing=f.channel_id == playing_id, slots=slots)
            r.play.connect(self.play)
            r.prefer.connect(lambda feed: self.prefer.emit(self.game, feed))
            r.hideRequested.connect(lambda feed, scope: self.hideRequested.emit(self.game, feed, scope))
            r.reportRequested.connect(lambda feed, kind: self.reportRequested.emit(self.game, feed, kind))
            r.unreportRequested.connect(lambda feed, kind: self.unreportRequested.emit(self.game, feed, kind))
            r.clearReportsRequested.connect(lambda feed: self.clearReportsRequested.emit(self.game, feed))
            lay.addWidget(r)
            self.rows.append(r)
        hidden = [f for f in game.hidden if f.channel_id]
        self.hidden_button = None
        if hidden:
            n = len(hidden)
            self.hidden_button = QPushButton(f"{n} hidden channel{'' if n == 1 else 's'} · "
                                             f"{'hide' if show_hidden else 'show'}")
            self.hidden_button.setFlat(True)
            _theme.style(self.hidden_button, "LINK_BTN_SM")
            self.hidden_button.setToolTip("The channels you hid from these games, to bring one back"
                                          if not show_hidden else "Collapse the hidden channels")
            lay.addWidget(self.hidden_button, 0, Qt.AlignmentFlag.AlignLeft)
            if show_hidden:
                for f in hidden:
                    r = ChannelRow(f, game.league_label, preferred=False, playing=False, hidden=True,
                                   slots=slots)
                    r.unhideRequested.connect(lambda feed: self.unhideRequested.emit(self.game, feed))
                    lay.addWidget(r)


class AlertBell(QPushButton):
    """The event's alert bell (SV-Q24-Q26, look B2 — SV-Q25).

    Off: the EPG agenda's slashed bell. On (any rule covers the event): the
    ``alert`` bell in the accent. Click toggles an alert for THIS event;
    right-click offers this event / every event of either side / whenever these
    two meet, each a check item.

    ``over``: the event has finished. "This event" means nothing then, but a team or
    matchup alert does (owner, 2026-11-13), so the bell offers only those, and a
    click opens that menu.
    """

    toggled_rule = pyqtSignal(object, str, str, bool)   # GameDTO, kind, side, on

    def __init__(self, game: GameDTO, covering: list, parent=None, *, over: bool = False):
        super().__init__(parent)
        from streamselect.data.games_alerts import EITHER_SIDE, THESE_TWO, THIS_EVENT, rule_for
        self.game = game
        self._over = over
        # Over: a one-event rule still on file for it (until it expires) lights nothing.
        self.covering = [a for a in covering if not (over and a.event)]
        self.setFlat(True)
        self.setFixedWidth(26)
        on = bool(self.covering)
        if on:
            _icon_utils.set_button_icon(self, "alert", color=_theme.COLOR_ACCENT)
        else:
            _icon_utils.set_button_icon(self, "monitor_off")
        if over:
            self.setToolTip("Alerting for these teams' events — click to change" if on
                            else "Alert me for these teams' next events")
        else:
            self.setToolTip("Alert set — click to stop alerting for this event; right-click for more "
                            "alerts and recording" if on
                            else "Alert me before this event starts (right-click for more alerts and recording)")
        self._kinds = [] if over else [(THIS_EVENT, "", "Alert me for this event")]
        self._kinds += [(EITHER_SIDE, game.team_a, f"Alert me for every {team_name(game.team_a)} event"),
                       (EITHER_SIDE, game.team_b, f"Alert me for every {team_name(game.team_b)} event"),
                       (THESE_TWO, "", f"Alert me whenever {team_name(game.team_a)} meet {team_name(game.team_b)}")]
        self._rule_for = rule_for
        #: The view's part of this game's menu (Sports: recording), after the alerts. The
        #: bell's menu, the card's / row's right-click and the record tag all show it.
        self.extend_menu: Optional[Callable[[QMenu], None]] = None
        self.clicked.connect(self._toggle_this)

    def _has(self, kind: str, side: str) -> bool:
        want = self._rule_for(kind, self.game, side)
        return any(a.sides == want.sides and a.mode == want.mode and a.event == want.event
                   for a in self.covering)

    def _toggle_this(self) -> None:
        from streamselect.data.games_alerts import THIS_EVENT
        if self._over or (self.covering and not self._has(THIS_EVENT, "")):
            self.build_menu().exec(self.mapToGlobal(QPoint(0, self.height())))
            return
        self.toggled_rule.emit(self.game, THIS_EVENT, "", not self._has(THIS_EVENT, ""))

    def build_menu(self) -> QMenu:
        menu = QMenu(self)
        self.fill_menu(menu)
        return menu

    def fill_menu(self, menu: QMenu) -> None:
        """The game's alert items, then the view's (recording): the one game menu."""
        menu.setToolTipsVisible(True)
        for kind, side, label in self._kinds:
            act = menu.addAction(escape_mnemonic(label))
            act.setCheckable(True)
            act.setChecked(self._has(kind, side))
            act.triggered.connect(lambda on, k=kind, s=side: self.toggled_rule.emit(self.game, k, s, on))
        if self.extend_menu is not None:
            menu.addSeparator()
            self.extend_menu(menu)

    def contextMenuEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self.build_menu().exec(event.globalPos())


class PlayLine(QFrame):
    """The card's "▶ [US] STATION" line; ``clicked`` on a left press when playable."""

    clicked = pyqtSignal()

    def __init__(self, playable: bool, parent=None):
        super().__init__(parent)
        self._playable = playable
        self.setObjectName("gamePlayLine")
        _theme.style(self, "GAME_PLAY_LINE")
        if playable:
            cursor_affordance.set_clickable(self, True)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._playable and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            return
        super().mousePressEvent(event)


def time_column_width(label: QLabel, times: Optional[list] = None) -> int:
    """The time column's width in *label*'s font: the widest clock time of the day,
    so the column never moves with the games listed (SV-Q45) — or, given *times*,
    the widest of those (a list under a sub-heading, whose times line up under the
    heading's words)."""
    label.ensurePolished()
    return _widest(label.font().toString(), tuple(times or (fmt_time(datetime(2026, 1, 1, h, 55)) for h in range(24))))


@lru_cache(maxsize=64)
def _widest(font_key: str, texts: tuple[str, ...]) -> int:
    """Every line of a list asks for the same width: a measured one is kept."""
    font = QFont()
    font.fromString(font_key)
    fm = QFontMetrics(font)
    return max(fm.horizontalAdvance(t) for t in texts) + 4


class GameLine(QWidget):
    """One later or finished game in a start-time group: a fixed time cell, then its row.

    Only a group's first line shows the time. Hovering any other line shows its
    own time, muted, in its empty cell (SV-Q46); its tooltip carries the time too.
    """

    def __init__(self, when: str, *, first: bool, times: Optional[list] = None, parent=None):
        super().__init__(parent)
        self._when, self._first = when, first
        self.time = QLabel(when if first else "")
        self.time.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        _theme.style(self.time, "GAME_TIME" if first else "GAME_TIME_ECHO")
        self.time.setFixedWidth(time_column_width(self.time, times))
        self.row_layout = QHBoxLayout(self)
        self.row_layout.setContentsMargins(0, 0, 0, 0)
        self.row_layout.setSpacing(4)
        self.row_layout.addWidget(self.time)

    def enterEvent(self, event) -> None:
        if not self._first:
            self.time.setText(self._when)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if not self._first:
            self.time.setText("")
        super().leaveEvent(event)


class MatchupTitle(QWidget):
    """A card's title: one side, a small "—— vs ——" (or "at"), the other side, centred
    (Sports Desk SV-Q61-Q65). Each side keeps its name whole on its own line, so
    every card is the same height. An alerted game reads like a watch-list match
    in the guide (SV-Q51); the ringing bell is the signal that isn't colour.
    """

    def __init__(self, game: GameDTO, *, alerted: bool, parent=None):
        super().__init__(parent)
        first, joiner, second = game.sides
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        self.sides = []
        for text in (first, None, second):
            if text is None:
                col.addWidget(self._joiner(joiner))
                continue
            side = QLabel(text)
            side.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            # One line, never wrapped: a wrapping label asks for a second line's
            # height in its size hint even when the name fits, and the flow of cards
            # sizes each card by that hint — "Wilkes Barre Scranton Penguins" made
            # its card a line taller than the rest (owner report, 2026-11-18).
            # Ignored: a name wider than the card is cut at its edges, never widens it.
            side.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            side.setProperty("alerted", "true" if alerted else "false")
            _theme.style(side, "GAME_CARD_TITLE")
            col.addWidget(side)
            self.sides.append(side)

    @staticmethod
    def _joiner(word: str) -> QWidget:
        """"—— vs ——": the joining word between two short rules."""
        mid = QWidget()
        h = QHBoxLayout(mid)
        h.setContentsMargins(0, 1, 0, 1)
        h.setSpacing(6)
        h.addStretch(1)
        for part in ("rule", word, "rule"):
            if part == "rule":
                rule = QWidget()
                rule.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
                rule.setFixedSize(22, 1)
                _theme.style(rule, "FOOTER_DIVIDER")
                h.addWidget(rule, 0, Qt.AlignmentFlag.AlignVCenter)
            else:
                label = QLabel(part)
                _theme.style(label, "TEXT_SM_MUTED")
                h.addWidget(label)
        h.addStretch(1)
        return mid

    def text(self) -> str:
        return " ".join(s.text() for s in self.sides)


class GameCard(QFrame):
    """A game on now (or about to start): see the module docstring."""

    play = pyqtSignal(str)                    # channel id
    toggled = pyqtSignal(object)              # GameDTO: open / close the channel list
    menuRequested = pyqtSignal(object, QPoint)  # this card, where (global)
    finished = pyqtSignal(object)             # GameDTO: the user marked it over
    reportRequested = pyqtSignal(object, object, str)  # GameDTO, its top GameFeedDTO, kind
    unreportRequested = pyqtSignal(object, object, str)  # GameDTO, its top GameFeedDTO, kind

    def __init__(self, game: GameDTO, state: str, now: datetime, usual_length, *,
                 expanded: bool = False, playing_id: Optional[str] = None,
                 channels: Optional[ChannelList] = None, alerts: Optional[list] = None,
                 meta: str = "", league_logo: Optional[QPixmap] = None, parent=None):
        super().__init__(parent)
        self.game = game
        #: The league's logo, drawn barely there behind the matchup (SV-Q66/Q67).
        self.league_logo = league_logo
        self.state = state
        self.setObjectName("gameCard")
        self.setProperty("selected", "true" if expanded else "false")
        self.setProperty("certain", "true" if game.level == 1 or game.replay else "false")
        self.setProperty("playing", "true" if playing_id and any(
            f.channel_id == playing_id for f in game.playable) else "false")
        self.setProperty("alertOn", "true" if alerts and state in (ON_NOW, ENDING) and not game.replay else "false")
        _theme.style(self, "GAME_CARD")
        if expanded:
            self.setMinimumWidth(CARD_WIDTH)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        else:
            self.setFixedWidth(CARD_WIDTH)
        if game.replay:
            self.setToolTip("A replay: this game has been played already")
        elif game.level != 1:
            self.setToolTip("Only one collection lists this game, so it is less certain")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(5)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        live = state in (ON_NOW, ENDING)
        self.tag = QLabel("REPLAY" if live and game.replay
                          else f"{icons.status_dot_icon} LIVE" if state == ON_NOW
                          else "LIKELY ENDING" if state == ENDING else fmt_time(game.start_utc))
        _theme.style(self.tag, "GAME_LIVE_TAG" if state == ON_NOW and not game.replay else "TEXT_SM_MUTED")
        top.addWidget(self.tag)
        if live:
            started = QLabel(f"started {fmt_time(game.start_utc)}")
            _theme.style(started, "TEXT_SM_MUTED")
            top.addWidget(started)
        top.addStretch(1)
        # Started: an alert for THIS game can never fire, so the bell offers the teams /
        # rematch alerts and a click opens them, as a finished game's does (owner, 2026-11-14).
        self.bell = AlertBell(game, alerts or [], over=live)
        self.tags = top                        # the tag row: Sports adds REC / SAVED (sports_view_recordings)
        if self.bell.covering and state == UPCOMING:
            on = QLabel("ALERT ON")            # words with the colour, never colour alone (B2)
            _theme.style(on, "GAME_LIVE_TAG")
            top.addWidget(on)
        top.addWidget(self.bell)
        lay.addLayout(top)

        self.title = MatchupTitle(game, alerted=self.bell.covering)
        lay.addWidget(self.title)
        if live and not game.replay:       # how far a replay is along is no news
            stop = game.start_utc + usual_length
            self.bar = ProgressBar(elapsed_pct(game.start_utc, stop, now), height=6)
            self.bar.setToolTip(f"Started {fmt_time(game.start_utc)} · usually ends about {fmt_time(stop)}")
            lay.addWidget(self.bar)
        else:
            self.bar = None
        # The sport header already names a lone league (SV-Q48): ``meta`` is the
        # league only where a sport has several, or "Sport · League" in By time.
        self.meta = None
        if meta:
            self.meta = QLabel(meta)
            _theme.style(self.meta, "TEXT_SM_MUTED")
            lay.addWidget(self.meta)

        # The play line: what a click (or a double-click on the card) plays.
        playing = next((f for f in game.playable if f.channel_id == playing_id), None)
        self.top_feed = playing or (game.playable[0] if game.playable else None)
        self.watching = playing is not None
        line = self.play_line = PlayLine(live)
        line.clicked.connect(self._play_top)
        pl = QHBoxLayout(line)
        pl.setContentsMargins(4, 2, 4, 2)
        pl.setSpacing(5)
        if live:
            mark = QLabel()
            _theme.style(mark, "ALERT_NEW_MATCH_BADGE" if playing else "GAME_LIVE_TAG")
            _icon_utils.set_label_icon(mark, "play", 12)
            pl.addWidget(mark)
            if playing:
                # WATCHING, not PLAYING: under two teams and a LIVE marker "playing"
                # reads as the game (owner, SV-Q83).
                word = QLabel("WATCHING")
                _theme.style(word, "GAME_PLAYING")
                pl.addWidget(word)
            tip = ("You're watching this — click to " + ("hide" if expanded else "show")
                   + " the other channels" if playing
                   else "Click to play on this channel (double-clicking the card does the same)")
        else:
            tip = "This channel plays the game once it starts"
        if self.top_feed is not None:
            # The channel's own name, as a channel row shows it: two cards from one
            # package otherwise read the same (owner, 2026-11-13).
            f = self.top_feed
            tip += f"\n{f.name}\n{f.channel_collection or f.collection}"
        line.setToolTip(tip)
        self.station, self.bitrate_chip, self.measured_chips = None, None, []
        if playing:
            # The card you're watching answers "this one" and leaves "which channel"
            # to the open card's list, where that row is green (owner, SV-Q81). The
            # open card adds what playing measured; a closed card has no room (owner).
            if expanded:
                self.bitrate_chip = bitrate_chip(playing.bitrate_kbps)
                self.measured_chips = [c for c in (
                    self.bitrate_chip,
                    quality_chip(playing.tier, True) if playing.verified and playing.tier else None,
                    fps_chip(playing.fps) if playing.fps else None) if c is not None]
                for chip in self.measured_chips:
                    pl.addWidget(chip)
            pl.addStretch(1)
        elif self.top_feed is not None:
            if self.top_feed.region:
                pl.addWidget(make_region_chip(self.top_feed.region))
            self.station = QLabel(self.top_feed.title)
            self.station.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            _theme.style(self.station, "CHANNEL_NAME_LIVE" if live else "TEXT_SM_MUTED")
            pl.addWidget(self.station, 1)
        # The channel the card plays is reported (reported channels sort last, so every
        # other one is too): the flag says so. The card dims only when every channel
        # showed nothing showing — "Not this game" means a channel that works (owner, 2026-11-13).
        self.report_icon = report_mark(self.top_feed)
        if self.report_icon is not None:
            pl.addWidget(self.report_icon)
        if game.playable and all(DIDNT_PLAY in f.reported for f in game.playable):
            dim = QGraphicsOpacityEffect(self)
            dim.setOpacity(REPORTED_OPACITY)
            self.setGraphicsEffect(dim)
        others = len(game.playable) - 1
        self.more_chip = None
        if others > 0:
            # The live-channel mark + "+N": more channels, not a score (owner, SV-Q32).
            self.more_chip = make_chip(f"+{others}", selected=expanded)
            _icon_utils.set_button_icon(self.more_chip, "live")
            self.more_chip.setToolTip("Hide the other channels" if expanded
                                      else f"Show the {others} other channels showing this game")
            self.more_chip.clicked.connect(lambda: self.toggled.emit(self.game))
            pl.addWidget(self.more_chip)
        lay.addWidget(line)

        if expanded and channels is not None:
            sep = QFrame()
            sep.setFrameShape(QFrame.Shape.HLine)
            _theme.style(sep, "SEPARATOR_LINE")
            sep.setMaximumHeight(1)
            lay.addWidget(sep)
            lay.addWidget(channels)

    def set_live_bitrate(self, kbps: int) -> None:
        """The averaged live bitrate while watching (SportsView.set_playing); only the
        open card you're watching shows it."""
        if self.bitrate_chip is not None:
            self.bitrate_chip.setText(rate_text(kbps))
            self.bitrate_chip.setVisible(True)

    def _play_top(self) -> None:
        if self.top_feed is None or not self.top_feed.channel_id or self.state == UPCOMING:
            return
        if self.watching:
            # Already playing it: a click opens or closes the channel list instead of
            # restarting the stream (owner, 2026-11-18).
            self.toggled.emit(self.game)
            return
        self.play.emit(self.top_feed.channel_id)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        """The card itself, then the league's logo, barely there, centred on the
        matchup (SV-Q66); the children paint over it."""
        super().paintEvent(event)
        if self.league_logo is None or self.league_logo.isNull():
            return
        side = min(_theme.LEAGUE_MARK_PX, int(self.height() * 0.8))
        logo = self.league_logo.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation)
        centre = self.title.geometry().center()
        painter = QPainter(self)
        painter.setOpacity(_theme.LEAGUE_MARK_OPACITY)
        painter.drawPixmap(centre.x() - logo.width() // 2, centre.y() - logo.height() // 2, logo)
        painter.end()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._play_top()
        super().mouseDoubleClickEvent(event)

    def build_context_menu(self, menu: Optional[QMenu] = None) -> QMenu:
        """On now: mark as finished and the two reports on the card's own channel (owner,
        2026-11-13). Then, on every card, the bell's menu: alerts and recording, the same
        items the bell and the record tag show (owner, 2026-12-01: mirrored). *menu*: the
        page's one Sports menu to begin with them (``sports_view_menus``)."""
        menu = QMenu(self) if menu is None else menu
        if self.state in (ON_NOW, ENDING):
            feed = self.top_feed
            add_state_actions(menu, lambda: self.finished.emit(self.game), feed, lambda kind, on: (
                self.reportRequested if on else self.unreportRequested).emit(self.game, feed, kind))
            menu.addSeparator()
        self.bell.fill_menu(menu)
        return menu

    def contextMenuEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self.menuRequested.emit(self, event.globalPos())
