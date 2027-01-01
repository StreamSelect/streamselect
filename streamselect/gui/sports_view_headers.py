"""The Sports view's headers: a sport's header and a league's banner.

Which sports and leagues are listed is the side list's (``sports_view_picking``).
"""

from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from streamselect.core import sports_catalog
from streamselect.core.epg_utils import fmt_time
from streamselect.data.games_alerts import alerts_for, league_rule
from streamselect.gui import cursor_affordance
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.chip_row import CHIP_COUNT, chip_widget, labeled_chip
from streamselect.gui.clickable import ClickableFrame

def _bell(px: int = 11) -> QLabel:
    """The bell of a set alert, in its colour (SIDEBAR_CHIP_GROUP's chipAlert)."""
    bell = QLabel()
    bell.setProperty("chipAlert", "true")
    _icon_utils.set_label_icon(bell, "alert", px)
    return bell


def add_alert_mark(chip: QWidget, alerted: int) -> QLabel:
    """Append a bell and how many have an alert set to a ``labeled_chip``; returns
    that count (the chip's own live mark and count, if any, stay as they are)."""
    bell = _bell()
    count = QLabel(str(alerted))
    count.setProperty("chipCount", "true")
    lay = chip.layout()
    lay.addWidget(bell)
    lay.addWidget(count)
    count.bell = bell
    return count


def alert_count_chip(total: int, alerted: int) -> QWidget:
    """A collapsed list's count when some of its games have an alert set:
    "12 (bell) 1", the bell in a set alert's colour (owner, 2026-11-18)."""
    chip = labeled_chip(str(total))
    chip.count_label = add_alert_mark(chip, alerted)
    chip.icon_label = chip.count_label.bell
    chip.setToolTip(f"{total} game{'s' if total != 1 else ''}, {alerted} with an alert set")
    return chip


class SportsHeadersMixin:
    """The sport header and league banner of :class:`~streamselect.gui.sports_view.SportsView`."""

    def _league_banner(self, key: str, league: str, games: list, now: datetime) -> QWidget:
        """A league's name, larger, centred between two rules, with its logo and a
        chip: how many games, and how many are on now — or, with none on, when the
        next starts ("14 (•) 7:00 PM", owner 2026-11-18). Folds the league."""
        league_key, league = f"{key.partition(':')[0]}/{league}", sports_catalog.league_label(key.partition(':')[0], league)
        band = ClickableFrame()
        cursor_affordance.set_clickable(band)
        band.setToolTip(f"{'Expand' if key in self._folded() else 'Collapse'} the {league} games list")
        band.clicked.connect(lambda k=key: self._toggle_fold(k))
        h = QHBoxLayout(band)
        h.setContentsMargins(0, 12, 0, 0)
        h.setSpacing(10)

        def rule() -> QWidget:
            line = QWidget()
            line.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            line.setFixedHeight(1)
            _theme.style(line, "FOOTER_DIVIDER")
            return line
        h.addWidget(rule(), 1, Qt.AlignmentFlag.AlignVCenter)
        caret = QLabel()
        _icon_utils.set_label_icon(caret, "expand" if key in self._folded() else "collapse", 12)
        h.addWidget(caret)
        logo = self._league_logo(next((g.league_logo for g in games if g.league_logo), ""))
        if logo is not None and not logo.isNull():
            mark = QLabel()
            mark.setPixmap(logo.scaled(24, 24, Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation))
            h.addWidget(mark)
        title = QLabel(league)
        _theme.style(title, "LEAGUE_TITLE")
        h.addWidget(title)
        # Finished games don't count: nobody cares (owner, 2026-11-18).
        on_now, later, _ = self._split(games, now)
        ahead = len(on_now) + len(later)
        nxt = fmt_time(min(g.start_utc for g in later)) if later else ""
        chip = labeled_chip(str(ahead), len(on_now) or nxt, "live")
        chip.setToolTip(f"{league}: {ahead} game{'s' if ahead != 1 else ''} on now or still to come"
                        + (f", {len(on_now)} on now" if on_now else f", next at {nxt}" if nxt else ""))
        chip.setVisible(ahead > 0)
        # Collapsed, the chip also says how many have an alert set (owner, 2026-11-18):
        # "13 (•) 1 (bell) 2".
        alerted = sum(1 for g in [g for g, _s in on_now] + later if alerts_for(g, self._alerts))
        band.alert_label = None
        if key in self._folded() and alerted:
            band.alert_label = add_alert_mark(chip, alerted)
            chip.setToolTip(chip.toolTip() + f", {alerted} with an alert set")
        h.addWidget(chip)
        band.bell = self._league_bell(league_key, league)
        h.addWidget(band.bell)
        h.addWidget(rule(), 1, Qt.AlignmentFlag.AlignVCenter)
        band.title, band.chip = title, chip
        if key in self._folded():
            self._mark_alert_on(band, games)
        self.headers[key] = band
        return band

    def _league_bell(self, league_key: str, league: str) -> QPushButton:
        """An alert for every game of the league. The games' own bells stay as they are:
        lit, they mean that game or its teams."""
        on = league_key in self._league_alerts
        bell = QPushButton()
        bell.setFlat(True)
        bell.setFixedWidth(26)
        _icon_utils.set_button_icon(bell, "alert" if on else "monitor_off", **({"color": _theme.COLOR_ACCENT} if on else {}))
        bell.setToolTip(f"Alert set for every {league} game: click to stop" if on
                        else f"Alert me for every {league} game")
        bell.clicked.connect(lambda: self._write_alert(league_rule(league_key), not on))
        return bell

    def _sport_header(self, sport: str, games: list) -> QWidget:
        """The sport's own header: its name and how many games. A click anywhere
        on the band folds the segment."""
        key = f"sport:{sport}"
        # The whole band folds, not just the name (owner report: only the word worked).
        band = ClickableFrame()
        cursor_affordance.set_clickable(band)
        band.setToolTip(f"{'Expand' if key in self._folded() else 'Collapse'} every {sports_catalog.sport_label(sport)} list")
        band.clicked.connect(lambda k=key: self._toggle_fold(k))
        h = QHBoxLayout(band)
        h.setContentsMargins(2, 10, 6, 2)
        h.setSpacing(8)
        caret = QLabel()
        _icon_utils.set_label_icon(caret, "expand" if key in self._folded() else "collapse", 14)
        h.addWidget(caret)
        glyph = QLabel()                          # the sport's own glyph (icons.VECTOR_KEYS sport_*)
        _theme.style(glyph, "PANEL_HEADLINE")
        _icon_utils.set_label_icon(glyph, f"sport_{sport}", 18)
        h.addWidget(glyph)
        name = QLabel(sports_catalog.sport_label(sport))
        _theme.style(name, "PANEL_HEADLINE")
        h.addWidget(name)
        # Every game on now or still to come, all leagues (owner, 2026-11-18): the
        # headings' outlined count chip, not clickable, so a click still folds.
        # *games* are the shown leagues' only, so the count matches the list.
        on_now, later, _ = self._split(games, self._clock()) if sport in self.sports else ([], [], [])
        count = chip_widget(CHIP_COUNT, str(len(on_now) + len(later)))
        count.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        count.setToolTip(f"{len(on_now) + len(later)} {sport} games on now or still to come")
        count.setVisible(bool(on_now or later))
        h.addWidget(count)
        band.count = count
        # Collapsed, it says how many of those have an alert set, as a collapsed
        # day does: "12 (bell) 1" (owner, 2026-11-18). Open, the rows show it.
        ahead = [g for g, _state in on_now] + later
        alerted = sum(1 for g in ahead if alerts_for(g, self._alerts))
        band.alert_chip = None
        if key in self._folded() and alerted:
            band.alert_chip = alert_count_chip(len(ahead), alerted)
            h.insertWidget(h.indexOf(count) + 1, band.alert_chip)
            count.hide()
        h.addStretch(1)
        if key in self._folded():
            self._mark_alert_on(band, games)
        self.headers[key] = band
        return band
