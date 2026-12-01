"""The Sports view: the games on now, then later, then finished — from stored games.

Design: The Sports Desk rev 3 (SV-Q17-Q36, all answered 2026-11-12) and rev 5
(SV-Q44-Q52, 2026-11-14). Every game on now is a card (``game_card.GameCard``);
later and finished games are rows under day / Finished headings, grouped by
start time with the time shown once, and any game opens the same channel list.
Two orderings: By sport (Sport ▸ League ▸ day) or By time (every sport in one
list, each row naming its sport · league).
Section headers sit on the sidebar's header band and fold (Finished starts
folded); the grouping, the "Less certain games" toggle and the folds are
remembered (``Config.sports_view_state``). The user's preferred channel and
hidden channels are kept per league (``Config.game_channel_prefs``).

Reads only what the game finder stored (``core/games``) through the host's
``_run_query`` seam; it never parses a channel name.
"""

from __future__ import annotations

from collections import deque
from dataclasses import replace
from datetime import datetime
from typing import Callable, Optional

from PyQt6 import sip
from PyQt6.QtCore import QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from loguru import logger

from streamselect.core import sports_catalog
from streamselect.core.epg_utils import browse_day_separator_label, fmt_time, now_utc, past_day_label, to_local
from streamselect.core.games.broadcasts import load_broadcasts
from streamselect.core.games.read import (
    CHANNEL_REPORTS, ENDING, ON_NOW, UPCOMING, WRONG_CONTENT, GameDTO, arrange_feeds, best_feed, game_key, game_state,
    can_mark_not_finished, load_games, load_watch_history, mark_finished,
    mark_not_finished, watched_game,
)
from streamselect.core.games.alerts import add_alert, alerts_for, load_alerts, remove_alerts, rule_for
from streamselect.core.watchlist_matching import NOTIFY, RECORD
from streamselect.core.games.store import load_league_watch, sport_settings
from streamselect.core.repositories.provider import ProviderRepository
from streamselect.gui import cursor_affordance
from streamselect.gui import deferred_config_save as _cfgsave
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.chips import ToggleChip
from streamselect.gui.sports_freshness import build_freshness_row, listings_text
from streamselect.gui.content_view import ContentView
from streamselect.gui.flow_layout import FlowLayout
from streamselect.gui.game_card import (
    HIDE_CHANNEL, HIDE_COLLECTION, HIDE_EVERYWHERE, AlertBell, ChannelList, GameCard, GameLine,
    preferred_feed_id,
)
from streamselect.gui.sidebar.base import GroupHeading, _ClickableHeader
from streamselect.gui.similar_lightbox_card import _ClickableFrame
from streamselect.gui.sports_view_headers import SportsHeadersMixin, alert_count_chip
from streamselect.gui.sports_view_recordings import SportsRecordingsMixin
from streamselect.gui.sports_view_broadcasts import SportsBroadcastsMixin

#: Sports are not named here: every sport with a finder league in the one sports list
#: gets its own section (owner, 2026-11-13: hockey is one segment, not the view).
#: Re-render this often while open: progress bars and on-now/finished move with the clock.
TICK_MS = 60_000
ORDER_SPORT, ORDER_TIME = "sport", "time"
#: The order of sports and leagues (owner, 2026-11-18): the ones you watch on the most
#: days come first, or A–Z. Never-watched ones always follow, A–Z.
RANK_WATCHED, RANK_AZ = "watched", "az"
FINISHED = "finished"
#: How long a redraw holds the scroll position while the old widgets are deleted
#: and the scroll area resizes the new ones (two event-loop passes; generous).
RESTORE_SCROLL_MS = 250
#: Live bitrate readings averaged for the WATCHING chip (one per player poll).
BITRATE_SAMPLES = 5
#: The section-key prefix for By time, where one list holds every sport.
ALL = "all"


def sub_indent() -> int:
    """How far a sub-heading, and the rows under it, sit in from a section heading."""
    return _theme.space_px(_theme.SPACE_LG)


def _game_key(g: GameDTO) -> tuple:
    return (g.league, g.team_a, g.team_b, g.start_utc)



#: Day names that read as a possessive ("Tomorrow's games list"); a date reads
#: "the games list for Sat Nov 15".
_RELATIVE_DAYS = ("Tonight", "Today", "Tomorrow", "Yesterday")


def _games_list_name(label: str) -> str:
    """A section's day label as the list a fold tooltip names (owner, 2026-11-13:
    "Fold these games" said nothing about which games)."""
    name = label.split(" · ")[0]
    return f"{name}'s games list" if name in _RELATIVE_DAYS else f"the games list for {name}"

class SportsView(SportsRecordingsMixin, SportsBroadcastsMixin, SportsHeadersMixin, ContentView):
    """Games on now as cards, later and finished games as rows; see the module docstring."""

    playRequested = pyqtSignal(str)           # channel id
    channelSelected = pyqtSignal(str)         # channel id: the details pane follows an opened game
    hideEverywhereRequested = pyqtSignal(str)  # channel id: the app's own Hide
    alertsChanged = pyqtSignal()              # a bell or a game's state changed: Watch Alerts + tray re-read
    recordGameRequested = pyqtSignal(str, object, object, str)   # channel, start, end (UTC), title
    recordingPlayRequested = pyqtSignal(str)   # recording id: a SAVED game's file
    recordingCancelRequested = pyqtSignal(str)  # recording id: "Don't record this game"
    rendered = pyqtSignal()                   # the list was rebuilt: the host may offer a tip (sports_tips)
    leagueHidden = pyqtSignal(str, str)       # sport, league: a chip hid its league
    listingsRefreshRequested = pyqtSignal()   # the listings line's Refresh (sports_freshness)

    def __init__(self, db, config, run_query: Callable, parent=None, *,
                 clock: Callable[[], datetime] = now_utc, image_cache=None):
        super().__init__(config, parent)
        self._clock = clock
        #: The app's image cache, for the league logo behind a card (None in tests: no logo).
        self._images = image_cache
        self._logo_waits: set[str] = set()
        self._db = db
        self._run_query = run_query
        self._token: list[int] = [0]
        self._raw: list[GameDTO] = []
        self._broadcasts: list = []         # other broadcasts on now (sports_view_broadcasts)
        self._history: dict = {}
        self._alerts: list = []
        #: league key -> (local days watched, seconds), for the "Most watched" order.
        self._watch: dict = {}
        self._open: Optional[tuple] = None
        self._show_hidden: set[tuple] = set()
        self._playing: Optional[str] = None
        self._watched: Optional[tuple] = None      # the game the playing channel is showing
        self._loaded = False
        self._stale = False         # a finder run finished while off screen
        self._finding = False
        self.listings_state: dict = {"when": None}   # the listings line's state (set_listings)
        self.listings_label = None
        #: sport -> its settings (the first listed league's lengths), in listed order.
        self.sports: dict = sport_settings(config.sport_settings_overrides)

        self._tick = QTimer(self)
        self._tick.setInterval(TICK_MS)
        self._tick.timeout.connect(self._render)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = self._scroll = QScrollArea(self)
        self._scroll_target: Optional[int] = None    # where a redraw must leave the list (_render)
        scroll.verticalScrollBar().rangeChanged.connect(self._restore_scroll)
        # The user scrolling (wheel, drag, arrows) ends a redraw's hold: theirs wins.
        scroll.verticalScrollBar().actionTriggered.connect(lambda _a: setattr(self, "_scroll_target", None))
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        # The centre panel never scrolls sideways: cards wrap, long names elide.
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        self._body = QWidget()
        scroll.setWidget(self._body)
        self._layout = QVBoxLayout(self._body)
        self._layout.setContentsMargins(16, 12, 16, 16)
        self._layout.setSpacing(8)
        self.cards: list[GameCard] = []
        self.rows: list[QWidget] = []          # a QPushButton, or a QLabel for an earlier day's finished game
        self.headers: dict[str, QWidget] = {}
        self.league_chips: dict[tuple[str, str], QWidget] = {}   # (sport, league) -> its chip
        self.open_list = self.toolbar = None
        self._open_order: dict = {}     # open game -> its list's order, kept after PREFERRED (_channel_list)
        self._sub_text_x = 0            # set by each sub-heading; its rows line up under its words
        #: The last few live bitrate readings (kb/s), averaged so the chip doesn't flicker.
        self._bitrates: deque = deque(maxlen=BITRATE_SAMPLES)
        self._render()          # "Loading games…" until the first read comes back

    # ── remembered state ───────────────────────────────────────────────────

    def _state(self) -> dict:
        return self.config.sports_view_state

    def _save(self) -> None:
        _cfgsave.save_soon(self)

    def _prefs(self, league_key: str) -> dict:
        return self.config.game_channel_prefs.setdefault(league_key, {})

    @property
    def rank(self) -> str:
        return self._state().get("rank", RANK_WATCHED)

    def _league_watch(self, sport: str, league: str) -> tuple:
        return self._watch.get(f"{sport}/{league}", (frozenset(), 0))

    def _sport_watch(self, sport: str) -> tuple:
        mine = [v for k, v in self._watch.items() if k.split("/", 1)[0] == sport]
        return frozenset().union(*(d for d, _ in mine)), sum(s for _, s in mine)

    def _ranked(self, names: list, watch: Callable) -> list:
        """*names* most-watched first (days watched, then time), never-watched after,
        A–Z; or all A–Z when the user picked that (owner, 2026-11-18)."""
        if self.rank == RANK_AZ:
            return sorted(names, key=str.lower)

        def key(name):
            days, secs = watch(name)
            return (-len(days), -secs, name.lower())
        return sorted(names, key=key)

    def _active_first(self, names: list, games_of: Callable, now: datetime) -> list:
        """*names* (already in the chosen order) with those that have a game on now or
        still to come first; those with only finished games after (owner, 2026-11-18)."""
        def active(name) -> bool:
            on_now, later, _ = self._split(games_of(name), now)
            return bool(on_now or later)
        flags = {n: active(n) for n in names}
        return [n for n in names if flags[n]] + [n for n in names if not flags[n]]

    def _league_order(self, sport: str, games: list) -> list:
        ranked = self._ranked(sorted({g.league for g in games}), lambda lg: self._league_watch(sport, lg))
        return self._active_first(ranked, lambda lg: [g for g in games if g.league == lg], self._clock())

    @property
    def ordering(self) -> str:
        """By sport (the default) or By time (SV-Q50)."""
        return self._state().get("order", ORDER_SPORT)

    @property
    def less_certain(self) -> bool:
        return bool(self._state().get("less_certain", False))

    def _folded(self) -> set[str]:
        """Folded section keys, each ``"<sport>:<section>"`` or ``"sport:<sport>"``."""
        st = self._state()
        if "folded" not in st:
            # Finished starts folded (SV-Q21), By time's too.
            st["folded"] = [f"{sp}:{FINISHED}" for sp in [*self.sports, ALL]]
        elif FINISHED in st["folded"]:            # remembered before sports had sections: it was hockey's
            st["folded"] = [f"hockey:{FINISHED}" if k == FINISHED else k for k in st["folded"]]
        return set(st["folded"])

    # ── lifecycle ──────────────────────────────────────────────────────────

    def on_activate(self) -> None:
        self.reload()
        self._tick.start()

    def set_listings(self, when, *, failed: bool = False, refreshing: bool = False) -> None:
        """How old the listings are (local time), or that a refresh runs / failed."""
        self.listings_state = {"when": when, "failed": failed, "refreshing": refreshing}
        if self.listings_label is not None and not sip.isdeleted(self.listings_label):
            self.listings_label.setText(listings_text(**self.listings_state))

    def on_deactivate(self) -> None:
        self._tick.stop()

    def settings_changed(self) -> None:
        """Settings ▸ Sports was saved: take the new numbers (game lengths decide
        what is on now) and re-read."""
        self.sports = sport_settings(self.config.sport_settings_overrides)
        if self._loaded:
            self.reload()

    def reload(self) -> None:
        """Re-read the stored games and the play log off the UI thread, then render."""
        top = 2 if self.less_certain else 1

        def query(repos):
            hidden = set(ProviderRepository(repos.session).get_hidden_provider_ids())
            games = [g for sp in self.sports for g in load_games(repos.session, sp, hidden, 1, top)]
            return (games, load_watch_history(repos.session, self.sports), load_alerts(repos.session),
                    load_league_watch(repos.session), load_broadcasts(repos.session, self.sports, hidden, self._clock()),
                    load_alerts(repos.session, RECORD))
        self._run_query(query, self._on_games, token_ref=self._token, on_error=self._on_error)

    def set_finding(self, on: bool) -> None:
        """The game finder has started looking (True) — say so instead of a premature count.

        ``False`` only records it; the next render shows the new state, so a view
        that is re-reading never flashes the OLD (empty) list in between.
        """
        if on != self._finding:
            self._finding = on
            if on:
                self._render()

    def finished_finding(self) -> None:
        """The finder stored its games: re-read, and drop "finding" when they arrive."""
        self._finding = False
        if self.isVisible():
            self.reload()
        else:
            # Off screen now: re-read the moment it is shown, whatever shows it — a
            # view brought back without on_activate kept the old order (owner,
            # 2026-11-18: NHL not first until "A–Z" and back).
            self._stale = True

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._stale:
            self._stale = False
            self.reload()

    def set_playing(self, channel_id: Optional[str], video_bitrate=None) -> None:
        """The channel now playing (the host's player poll), or None, and mpv's live
        ``video-bitrate`` (bits/s) for it, shown averaged on the open card (SV-Q82)."""
        if channel_id != self._playing:
            self._playing = channel_id
            self._bitrates.clear()
            if self._loaded:
                # Re-read, not just re-draw: the play log just changed, and the order
                # of each game's channels follows what was last watched.
                self.reload()
        if channel_id and isinstance(video_bitrate, (int, float)) and video_bitrate > 0:
            self._bitrates.append(video_bitrate / 1000)
            kbps = round(sum(self._bitrates) / len(self._bitrates))
            for card in self.cards:
                card.set_live_bitrate(kbps)

    def measurement_arrived(self, channel_id: str) -> None:
        """A channel's stream was just measured: re-read if one of the listed games
        carries it, so its quality chip shows what playing it measured."""
        if self._loaded and any(f.channel_id == channel_id for g in self._raw for f in g.feeds):
            self.reload()

    def _on_games(self, result) -> None:
        games, history, alerts, watch, broadcasts, records = (tuple(result or ()) + ([], {}, [], {}, [], []))[:6]
        self._record_rules = list(records or [])
        self._broadcasts = list(broadcasts or [])
        self._raw, self._history, self._alerts = list(games or []), dict(history or {}), list(alerts or [])
        self._watch = dict(watch or {})
        self._loaded = True
        self._render()

    def _write_failed(self, what: str, exc: Exception) -> None:
        """A write raised: log it, and re-read so the view shows what is really stored."""
        logger.warning("Sports: could not save {}: {}", what, exc)
        self.reload()

    def _on_error(self, _exc: Exception) -> None:
        self._raw, self._loaded = [], True
        self._render(error=True)

    # ── rendering ──────────────────────────────────────────────────────────

    def _games(self) -> list[GameDTO]:
        out = []
        for g in self._raw:
            g = arrange_feeds(g, self._prefs(g.league_key), self._history, self._clock(),
                              self.sports.get(g.sport))
            if g.playable:
                out.append(g)
        return out

    def _clear(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()            # now: deleteLater waits for the event loop
                w.deleteLater()
            elif item.layout() is not None:
                QWidget().setLayout(item.layout())
        self.cards, self.rows, self.headers, self.league_chips = [], [], {}, {}
        self.open_list = self.toolbar = None   # the open game's channel list; the toolbar

    def _render(self, error: bool = False) -> None:
        """Rebuild the list where it was scrolled to: every change (PREFERRED, a hidden
        channel, the minute tick) redraws it, and the content must not move under the
        pointer (owner report 2026-11-14: making a channel PREFERRED jumped the list)."""
        bar = self._scroll.verticalScrollBar()
        # Where the list is now — unless a redraw a moment ago left it mid-rebuild,
        # too short to show where it was: then that earlier position still stands.
        if self._scroll_target is None or bar.maximum() >= self._scroll_target:
            self._scroll_target = bar.value()
        self._build(error)
        self._restore_scroll()
        # The old widgets go on the next event-loop pass (deleteLater), which empties
        # the range for a moment and then refills it; hold the position until that
        # has settled, re-applying it on every rangeChanged meanwhile.
        QTimer.singleShot(RESTORE_SCROLL_MS, self._end_restore_scroll)

    def _restore_scroll(self, *_args) -> None:
        """Put the list back where it was (also on the bar's ``rangeChanged``)."""
        if self._scroll_target is not None:
            self._scroll.verticalScrollBar().setValue(self._scroll_target)

    def _end_restore_scroll(self) -> None:
        self._restore_scroll()
        self._scroll_target = None

    def _build(self, error: bool = False) -> None:
        self._clear()
        if not self._loaded:
            self._message("Loading games…", "")
            return
        games = self._games() if not error else []
        if self._finding and not games:
            # Never "0 games" before the finder has looked: on a fresh launch the
            # table is empty until the first run stores what it found.
            self._message("Finding games in your channel listings…",
                          "This takes a few seconds after the app starts or a source refreshes.")
            return
        if error:
            self._message("Games could not be loaded", "The game list will try again at the next refresh.")
            return
        if not self.sports:
            self._message("No sport is set up yet", "")
            return
        now = self._clock()
        watched = watched_game(games, self._playing, now)
        self._watched = _game_key(watched) if watched else None
        self._layout.addWidget(self._toolbar())
        row, self.listings_label, self.listings_refresh = build_freshness_row(
            listings_text(**self.listings_state), self.listingsRefreshRequested.emit)
        self._layout.addWidget(row)
        if self._finding:
            looking = QLabel("Looking for new games…")
            _theme.style(looking, "TEXT_SM_MUTED")
            self._layout.addWidget(looking)
        folded = self._folded()
        if self.ordering == ORDER_TIME:
            self._render_by_time(games, now, folded)        # no chips there to show a league again
        else:
            for sport in self._active_first(self._ranked(list(self.sports), self._sport_watch),
                                            lambda sp: [g for g in games if g.sport == sp], now):
                mine = [g for g in games if g.sport == sport]
                self._layout.addWidget(self._sport_header(sport, mine))
                if f"sport:{sport}" in folded:
                    continue
                shown = self.shown_games(mine)
                if mine and not shown:
                    self._message_line("All leagues hidden. Click a league to show it.")
                self._render_sport(sport, shown, now, folded)
        self._layout.addStretch(1)
        self.rendered.emit()

    def _split(self, games: list, now: datetime) -> tuple[list, list, list]:
        """(on now as (game, state), later, finished) — each game by its own sport's lengths."""
        on_now, later, finished = [], [], []
        for g in games:
            state = game_state(g, now, self.sports[g.sport])
            if state in (ON_NOW, ENDING):
                on_now.append((g, state))
            else:
                (later if state == UPCOMING else finished).append(g)
        # Always earliest first: an "Earliest / Latest first" toggle reordered only these
        # cards and read as doing nothing; removed (owner, 2026-11-18).
        on_now.sort(key=lambda gs: gs[0].start_utc)
        return on_now, later, finished

    def _render_sport(self, sport: str, games: list, now: datetime, folded: set) -> None:
        """One sport's segment: On now, the days to come, Finished (keys prefixed by sport).

        Every league gets a band, and under it that league's own On now, days and
        Finished in a frame under its centred banner (Sports Desk rev 13, C4;
        SV-Q84/Q98) — a sport with one league too, so Basketball's NBA looks like
        Hockey's leagues (owner, 2026-11-18). Cards then carry no league line.
        """
        leagues = self._league_order(sport, games)
        for league in leagues:
            mine = [g for g in games if g.league == league]
            key = f"{sport}:league:{league}"
            self._layout.addWidget(self._league_banner(key, league, mine, now))
            if key in folded:
                continue
            panel = QFrame()
            panel.setObjectName("leaguePanel")
            _theme.style(panel, "LEAGUE_PANEL")
            inner = QVBoxLayout(panel)
            inner.setContentsMargins(10, 2, 10, 10)
            inner.setSpacing(6)
            outer, self._layout = self._layout, inner     # the sections build into the frame
            try:
                self._sections(f"{sport}:{league}", mine, now, folded, sub=1)
            finally:
                self._layout = outer
            self._layout.addWidget(panel)
            self.headers[f"{key}:panel"] = panel

    def _sections(self, prefix: str, games: list, now: datetime, folded: set, *, sub: int = 0) -> None:
        """On now, the days to come and Finished for *games*; ``sub`` = how many
        levels in their headings sit (1 under a league's band)."""
        on_now, later, finished = self._split(games, now)
        self._on_now_and_broadcasts(f"{prefix}:on_now", on_now, now, self._broadcasts_of(prefix.replace(":", "/", 1)),
                                    meta=lambda g: "", sub=sub)
        self._day_sections(prefix, later, now, folded, sub=sub)
        self._finished_section(prefix, finished, now, folded, sub=sub)

    def _render_by_time(self, games: list, now: datetime, folded: set) -> None:
        """By time (SV-Q50): every sport in one list; rows and cards name sport · league."""
        on_now, later, finished = self._split(games, now)
        def label(g: GameDTO) -> str:
            return f"{sports_catalog.sport_label(g.sport)} · {g.league}"
        self._on_now_and_broadcasts(f"{ALL}:on_now", on_now, now, self._broadcasts_of(), meta=label,
                                    card_meta=self._broadcast_label)
        self._day_sections(ALL, later, now, folded, label_of=label)
        self._finished_section(ALL, finished, now, folded, label_of=label)

    def _on_now_section(self, key: str, on_now: list, now: datetime, meta: Callable,
                        sub: int = 0, controls: Optional[QWidget] = None) -> None:
        """Absent when nothing is on (owner, 2026-11-17): an "On now 0" band and a
        "Next:" line only repeated the first day's games listed right below."""
        if not on_now:
            return
        # No count: the league's chip right above says how many are on (owner, 2026-11-18).
        self._layout.addWidget(self._header(key, "On now", None, foldable=True,
                                            what="the list of games on now", sub=sub, controls=controls))
        if key in self._folded():
            return                           # folded like any other section (owner, 2026-11-13)
        opened = [gs for gs in on_now if _game_key(gs[0]) == self._open]
        for g, state in opened:              # the open game spans the full width, first (SV-Q17)
            self._layout.addWidget(self._card(g, state, now, expanded=True, meta=meta(g)))
        rest = [gs for gs in on_now if gs not in opened]
        if rest:
            grid_host = QWidget()
            grid = FlowLayout(grid_host, spacing=10, centre=True)   # SV-Q95/Q96: a centred block
            for g, state in rest:
                grid.addWidget(self._card(g, state, now, meta=meta(g)))
            self._layout.addWidget(grid_host)

    @staticmethod
    def _day_label(start_utc: datetime, now: datetime) -> str:
        return browse_day_separator_label(start_utc, now, today="Today")      # SV-Q44

    def _day_sections(self, prefix: str, later: list, now: datetime, folded: set, *,
                      sub: int = 0, label_of: Optional[Callable] = None) -> None:
        days: dict = {}
        for g in sorted(later, key=lambda g: g.start_utc):
            days.setdefault(to_local(g.start_utc).date(), []).append(g)
        for day, gs in days.items():
            key = f"{prefix}:day:{day.isoformat()}"
            band = self._header(key, self._day_label(gs[0].start_utc, now), len(gs), foldable=True, sub=sub)
            self._layout.addWidget(band)
            alerted = sum(1 for g in gs if alerts_for(g, self._alerts))
            if key in folded and alerted:
                self._alert_count(band, len(gs), alerted)
            if key not in folded:
                self._time_groups(gs, playable=False, label_of=label_of, sub=bool(sub))

    def _alert_count(self, band: QWidget, total: int, alerted: int) -> None:
        """A collapsed day with alerted games says so in its count: "12 (bell) 1", the
        bell in a set alert's colour (owner, 2026-11-18). Open, the rows show it."""
        heading = band.findChild(GroupHeading)
        chip = alert_count_chip(total, alerted)
        lay = heading.layout()
        lay.insertWidget(lay.indexOf(heading.count_label) + 1, chip)
        heading.count_label.hide()
        band.alert_chip = chip

    def _finished_section(self, prefix: str, finished: list, now: datetime, folded: set, *,
                          label_of: Optional[Callable] = None, sub: int = 0) -> None:
        if not finished:
            return
        key = f"{prefix}:{FINISHED}"
        # Finished starts folded (SV-Q21) — every league's too, the first time its
        # list appears; after that the user's fold is remembered either way.
        st = self._state()
        seen = st.setdefault("finished_seen", [])
        if key not in seen:
            seen.append(key)
            if key not in folded:
                folded.add(key)
                st["folded"] = sorted(set(st.get("folded", [])) | {key})
            self._save()
        # No count: the games are over (owner, 2026-11-18).
        self._layout.addWidget(self._header(key, "Finished", None, foldable=True,
                                            what="the finished games list", sub=sub))
        if key in folded:
            return
        done = sorted(finished, key=lambda g: g.start_utc, reverse=True)
        by_day: dict = {}
        for g in done:
            by_day.setdefault(to_local(g.start_utc).date(), []).append(g)
        today = to_local(now).date()
        if list(by_day) == [today]:
            self._time_groups(done, playable=True, label_of=label_of, sub=bool(sub))
            return
        # One sub-section per day, most recent first (owner, 2026-11-13) — also when
        # every game is from one EARLIER day: a bare "9:05 PM" under Finished read as
        # tonight's (owner, 2026-11-14).
        for day, gs in by_day.items():
            day_key = f"{key}:{day.isoformat()}"
            self._layout.addWidget(self._header(day_key, past_day_label(gs[0].start_utc, now), None,
                                                foldable=True, sub=sub + 1))
            if day_key not in folded:
                self._time_groups(gs, playable=True, label_of=label_of, sub=True)

    def _time_groups(self, games: list, *, playable: bool,
                     label_of: Optional[Callable] = None, sub: bool = False) -> None:
        """Rows grouped by start time, the time shown once per group, every other
        group on a very faint tint (SV-Q45-Q47), starting with the first, so the
        first rows stand apart from the heading above them (owner, 2026-11-18).
        *games* arrive in display order.

        ``sub``: the rows sit under a sub-heading (Finished's days, a league's days)
        and line up under its TEXT (owner report 2026-11-14), measured off the
        heading just built rather than summed from its margins."""
        host = self._layout
        times = sorted({fmt_time(g.start_utc) for g in games}) if sub else None
        if sub:
            box = QWidget()
            host = QVBoxLayout(box)
            host.setContentsMargins(self._sub_text_x, 0, 0, 0)
            host.setSpacing(0)
            self._layout.addWidget(box)
        groups: dict = {}
        for g in sorted(games, key=lambda g: (g.sport, g.league, g.title)):
            groups.setdefault(g.start_utc, []).append(g)
        for i, start in enumerate(dict.fromkeys(g.start_utc for g in games)):
            group = QWidget()
            group.setObjectName("gameTimeGroup")
            if i % 2 == 0:
                group.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
                _theme.style(group, "GAME_TIME_GROUP")
            col = QVBoxLayout(group)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(0)
            for j, g in enumerate(groups[start]):
                # A finished game is never openable: its channels have moved on to
                # whatever is on now (owner, 2026-11-13 for earlier days, 2026-11-17
                # for today's). Right-click brings one back if it is still on.
                openable = not playable
                self._game_row(g, col, first=j == 0, playable=playable, openable=openable,
                               label=label_of(g) if label_of else "", times=times)
            host.addWidget(group)

    def _message(self, headline: str, body: str) -> None:
        h = QLabel(headline)
        _theme.style(h, "PANEL_HEADLINE")
        self._layout.addWidget(h)
        if body:
            b = QLabel(body)
            b.setWordWrap(True)
            _theme.style(b, "PANEL_BODY")
            self._layout.addWidget(b)

    def _header(self, key: str, label: str, count: Optional[int], *, foldable: bool,
                controls: Optional[QWidget] = None, sub: int = 0, what: str = "") -> QWidget:
        """A section header on the sidebar's header band (SECTION_HEADER_TINT).

        A foldable one folds on a click ANYWHERE on the band — caret, label or empty
        space (owner report: only the label worked, and the caret did nothing). It is
        the sidebar's own ``_ClickableHeader``; the heading inside stays passive so
        one click is one toggle.

        ``sub`` is a heading INSIDE a section (Finished's days, a league's sections):
        indented one step per level, on no band of its own, so it reads as part of
        the heading above it.

        ``what`` names the list in the tooltip ("Collapse Tomorrow's games list");
        by default it comes from a day label (``_games_list_name``).
        """
        verb = "Expand" if key in self._folded() else "Collapse"
        tip = f"{verb} {what or _games_list_name(label)}" if foldable else ""
        if foldable:
            band = _ClickableFrame() if sub else _ClickableHeader()
            if sub:
                cursor_affordance.set_clickable(band)
            band.setToolTip(tip)
            band.clicked.connect(lambda k=key: self._toggle_fold(k))
        else:
            band = QWidget()
            band.setObjectName("sectionHeader")
            band.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            _theme.style(band, "SECTION_HEADER_TINT")
        h = QHBoxLayout(band)
        h.setContentsMargins(6 + sub_indent() * int(sub), 3, 6, 3)
        h.setSpacing(6)
        if foldable:
            caret = QLabel()
            _icon_utils.set_label_icon(caret, "expand" if key in self._folded() else "collapse", 12)
            h.addWidget(caret)
        # The count in the rows' outlined chip: not clickable, it only makes the
        # number stand out (owner, 2026-11-17).
        heading = GroupHeading(label, count, tooltip=tip, count_chip=True)
        h.addWidget(heading, 1)
        if sub:
            # Where this heading's words start: the rows beneath line up there.
            band.resize(max(band.sizeHint().width(), 400), band.sizeHint().height())
            h.activate()
            heading.layout().activate()
            self._sub_text_x = heading.x() + heading.label.x()
        if controls is not None:
            h.addWidget(controls)
        self.headers[key] = band
        return band

    def _toolbar(self) -> QWidget:
        """View-wide controls (they apply to every sport): grouping, less certain games."""
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        h.addStretch(1)
        by_time = self.ordering == ORDER_TIME
        self.order_button = QPushButton("By time" if by_time else "By sport")
        self.order_button.setFlat(True)
        _theme.style(self.order_button, "LINK_BTN_SM")
        self.order_button.setToolTip(
            "Every sport in one list, by start time — click to group by sport instead" if by_time
            else "Grouped by sport, then league — click to list every sport together by start time")
        self.order_button.clicked.connect(self._toggle_order)
        h.addWidget(self.order_button)
        watched = self.rank == RANK_WATCHED
        self.rank_button = QPushButton("Most watched" if watched else "A–Z")
        self.rank_button.setFlat(True)
        _icon_utils.set_button_icon(self.rank_button, "sort")
        _theme.style(self.rank_button, "LINK_BTN_SM")
        self.rank_button.setToolTip(
            "Sports and leagues you watched on the most days in the last 30 come first, then the "
            "rest A–Z — click to order them A–Z" if watched
            else "Sports and leagues in A–Z order — click to put the ones you watch most first")
        self.rank_button.clicked.connect(self._toggle_rank)
        h.addWidget(self.rank_button)
        self.less_certain_chip = ToggleChip("Less certain games", enabled=self.less_certain)
        self.less_certain_chip.setToolTip("Also show games only one collection lists (dashed outline)")
        self.less_certain_chip.toggled_changed.connect(self._toggle_less_certain)
        h.addWidget(self.less_certain_chip)
        self.toolbar = box
        return box

    def _card(self, g: GameDTO, state: str, now: datetime, *, expanded: bool = False,
              meta: str = "") -> GameCard:
        channels = self._channel_list(g) if expanded else None
        card = GameCard(g, state, now, self.sports[g.sport].usual_length, expanded=expanded,
                        playing_id=self._playing if _game_key(g) == self._watched else None, channels=channels,
                        alerts=alerts_for(g, self._alerts), meta=meta,
                        league_logo=self._league_logo(g.league_logo))
        card.bell.toggled_rule.connect(self._set_alert)
        if (tag := self._recording_tag(g)) is not None:
            card.tags.insertWidget(card.tags.indexOf(card.bell), tag)
        card.play.connect(self.playRequested)
        card.toggled.connect(self._toggle_open)
        card.finished.connect(self._mark_finished)
        card.reportRequested.connect(self._report)
        card.unreportRequested.connect(self._unreport)
        self.cards.append(card)
        return card

    def _league_logo(self, url: str):
        """The league logo if the cache holds it; else ask once and redraw when it lands.
        Never disk or network on this thread (``get_image_resident``)."""
        if not url or self._images is None:
            return None
        pixmap = self._images.get_image_resident(url)
        if pixmap is None and url not in self._logo_waits:
            self._logo_waits.add(url)
            self._images.subscribe(url, self._on_logo_loaded)
            self._images.get_image_async(url)
        return pixmap

    def _on_logo_loaded(self, _url: str, _pixmap) -> None:
        if self.isVisible():
            self._render()

    def _channel_list(self, g: GameDTO) -> ChannelList:
        # PREFERRED never reorders the open list under the pointer (owner report
        # 2026-11-14): _set_preferred keeps the order the list had, until it closes or
        # a report / hide re-ranks it on purpose. The card still plays the new best.
        key = _game_key(g)
        preferred = self._prefs(g.league_key).get("preferred")
        chosen = preferred_feed_id(g, preferred)      # from the ranked order: what the card plays
        order = self._open_order.get(key) if key == self._open else None
        if order:
            rank = {cid: i for i, cid in enumerate(order)}
            g = replace(g, feeds=tuple(sorted(g.feeds, key=lambda f: rank.get(f.channel_id, len(rank)))))
        lst = self.open_list = ChannelList(g, preferred_key=preferred, preferred_channel=chosen,
                          playing_id=self._playing, show_hidden=_game_key(g) in self._show_hidden)
        lst.play.connect(self.playRequested)
        lst.prefer.connect(self._set_preferred)
        lst.hideRequested.connect(self._hide)
        lst.unhideRequested.connect(self._unhide)
        lst.reportRequested.connect(self._report)
        lst.unreportRequested.connect(self._unreport)
        lst.clearReportsRequested.connect(self._clear_reports)
        if lst.hidden_button is not None:
            lst.hidden_button.clicked.connect(lambda _=False, k=_game_key(g): self._toggle_show_hidden(k))
        return lst

    def _game_row(self, g: GameDTO, into: QVBoxLayout, *, first: bool, playable: bool,
                  openable: bool = True, label: str = "", times: Optional[list] = None) -> None:
        """A later or finished game: one line in its start-time group; click opens its
        channel list beneath it (SV-Q23).

        ``openable=False`` is a game that finished on an earlier day: its channels have
        moved on, so the row is plain text with no list to open (owner, 2026-11-13).
        ``label`` is By time's "Sport · League"; By sport says it in the headers.
        """
        when = fmt_time(g.start_utc)
        is_open = openable and _game_key(g) == self._open
        # A finished game's bell offers only team and matchup alerts: "this game"
        # means nothing once it is over (owner, 2026-11-13).
        bell = AlertBell(g, alerts_for(g, self._alerts), over=playable)
        bell.toggled_rule.connect(self._set_alert)
        alerted = bell.covering and not playable
        if openable:
            row = QPushButton(g.matchup)
            row.setProperty("alerted", "true" if alerted else "false")
            row.setProperty("open", "true" if is_open else "false")
            _theme.style(row, "GAME_FEED_ROW")
            row.setToolTip(f"{when} · " + ("Collapse its channel list" if is_open
                                           else "List every channel that will show this game"))
            row.clicked.connect(lambda _=False, game=g: self._toggle_open(game))
        else:
            row = QLabel(g.matchup)
            _theme.style(row, "GAME_ROW_PAST")
            back = can_mark_not_finished(g, self._clock(), self.sports.get(g.sport))
            row.setToolTip(f"{when} · Finished" + (" · right-click if it is still on" if back else ""))
        row.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        row.finished = playable                # ("playable" marks a finished game here) for sports_tips
        row.still_on = False
        line = GameLine(when, first=first, times=times)
        if not openable and can_mark_not_finished(g, self._clock(), self.sports.get(g.sport)):
            line.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            line.customContextMenuRequested.connect(
                lambda pos, game=g, w=line: self._finished_menu(game, w.mapToGlobal(pos)))
            row.still_on = True
        elif openable:                         # upcoming or on now: record it (sports_game_record)
            line.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            line.customContextMenuRequested.connect(
                lambda pos, game=g, w=line: self._game_menu(game, w.mapToGlobal(pos)))
        h = line.row_layout
        h.addWidget(row, 1)
        if label:
            league = QLabel(label)
            _theme.style(league, "TEXT_SM_MUTED")
            h.addWidget(league)
        if alerted:
            on = QLabel("ALERT ON")            # words with the colour (B2, SV-Q51)
            _theme.style(on, "GAME_LIVE_TAG")
            h.addWidget(on)
        if (tag := self._recording_tag(g)) is not None:
            h.addWidget(tag)
        h.addWidget(bell)
        row.bell = bell
        into.addWidget(line)
        self.rows.append(row)
        if is_open:
            # Under its game, starting where the game's title does: the channels read
            # as that game's, not as more lines of the time group (owner, 2026-11-23).
            lst = self._channel_list(g)
            lst.layout().setContentsMargins(line.time.minimumWidth() + h.spacing(), 0, 0, 0)
            into.addWidget(lst)

    # ── actions ────────────────────────────────────────────────────────────

    def _toggle_open(self, game: GameDTO) -> None:
        key = _game_key(game)
        self._open = None if key == self._open else key
        self._open_order.clear()          # a list (re)opens in the current ranking
        if self._open is not None:
            feed = best_feed(game)
            if feed is not None:
                self.channelSelected.emit(feed.channel_id)
        QTimer.singleShot(0, self._render)    # not inside the clicked widget's own event

    def _toggle_fold(self, key: str) -> None:
        folded = self._folded()
        folded.symmetric_difference_update({key})
        self._state()["folded"] = sorted(folded)
        self._save()
        QTimer.singleShot(0, self._render)

    def _toggle_rank(self) -> None:
        self._state()["rank"] = RANK_AZ if self.rank == RANK_WATCHED else RANK_WATCHED
        self._save()
        self._render()

    def _toggle_order(self) -> None:
        self._state()["order"] = ORDER_SPORT if self.ordering == ORDER_TIME else ORDER_TIME
        self._save()
        self._render()

    def _toggle_less_certain(self, on: bool) -> None:
        self._state()["less_certain"] = bool(on)
        self._save()
        self.reload()

    def _toggle_show_hidden(self, key: tuple) -> None:
        self._show_hidden.symmetric_difference_update({key})
        QTimer.singleShot(0, self._render)

    def _set_preferred(self, game: GameDTO, feed) -> None:
        if self.open_list is not None and _game_key(game) == self._open:
            self._open_order[self._open] = [r.feed.channel_id for r in self.open_list.rows]
        prefs = self._prefs(game.league_key)
        if feed is None:
            prefs.pop("preferred", None)
        else:
            prefs["preferred"] = feed.collection_key
        self._save()
        QTimer.singleShot(0, self._render)

    def _hide(self, game: GameDTO, feed, scope: str) -> None:
        self._open_order.clear()          # a report / hide re-ranks the list on purpose
        if scope == HIDE_EVERYWHERE:
            self.hideEverywhereRequested.emit(feed.channel_id)
            return
        prefs = self._prefs(game.league_key)
        field, value = (("hidden_channels", feed.channel_id) if scope == HIDE_CHANNEL
                        else ("hidden_collections", feed.collection_key))
        if scope in (HIDE_CHANNEL, HIDE_COLLECTION) and value not in prefs.setdefault(field, []):
            prefs[field].append(value)
        if prefs.get("preferred") == feed.collection_key and scope == HIDE_COLLECTION:
            prefs.pop("preferred")
        self._save()
        QTimer.singleShot(0, self._render)

    def _unhide(self, game: GameDTO, feed) -> None:
        self._open_order.clear()          # a report / hide re-ranks the list on purpose
        prefs = self._prefs(game.league_key)
        for field, value in (("hidden_channels", feed.channel_id), ("hidden_collections", feed.collection_key)):
            if value in prefs.get(field, []):
                prefs[field].remove(value)
        self._save()
        QTimer.singleShot(0, self._render)

    def _set_alert(self, game: GameDTO, kind: str, side: str, on: bool, action: str = NOTIFY) -> None:
        """Add or remove one event rule (SV-Q26; ``action=RECORD``: a record rule), off-thread."""
        rule = rule_for(kind, game, side)

        def write(repos):
            if on:
                add_alert(repos.session, rule, action)
            else:
                remove_alerts(repos.session, [a.id for a in load_alerts(repos.session, action)
                                              if (a.sides, a.mode, a.event) == (rule.sides, rule.mode, rule.event)])
        def done(_r) -> None:
            self.reload()
            self.alertsChanged.emit()
        self._run_query(write, done, commit=True, on_error=lambda exc: self._write_failed("the alert", exc))

    def _report(self, game: GameDTO, feed, kind: str) -> None:
        """Record a report against the channel, for this league (``CHANNEL_REPORTS``);
        its collection and name ride along, for adding reports up later."""
        self._open_order.clear()          # a report / hide re-ranks the list on purpose
        if not feed.channel_id:
            return
        entry = {"kind": kind, "at": self._clock().isoformat(),
                 "collection": feed.collection_key, "name": feed.name}
        if kind == WRONG_CONTENT:
            entry["game"] = game_key(game)
        self._prefs(game.league_key).setdefault(CHANNEL_REPORTS, {}).setdefault(feed.channel_id, []).append(entry)
        self._save()
        QTimer.singleShot(0, self._render)

    def _unreport(self, game: GameDTO, feed, kind: str) -> None:
        """Take one report kind back for this channel: every "nothing showing", or this
        game's "not this game" — what the ticked menu item stood for."""
        self._open_order.clear()          # a report / hide re-ranks the list on purpose
        reports = self._prefs(game.league_key).get(CHANNEL_REPORTS) or {}
        mine = reports.get(feed.channel_id)
        if not mine:
            return
        key = game_key(game)
        keep = [r for r in mine if r.get("kind") != kind
                or (kind == WRONG_CONTENT and r.get("game") != key)]
        if keep:
            reports[feed.channel_id] = keep
        else:
            reports.pop(feed.channel_id)
        self._save()
        QTimer.singleShot(0, self._render)

    def _clear_reports(self, game: GameDTO, feed) -> None:
        self._open_order.clear()          # a report / hide re-ranks the list on purpose
        reports = self._prefs(game.league_key).get(CHANNEL_REPORTS) or {}
        if reports.pop(feed.channel_id, None) is not None:
            self._save()
        QTimer.singleShot(0, self._render)

    def _finished_menu(self, game: GameDTO, at) -> None:
        """Right-click on a finished game: bring it back if it went into extra time."""
        menu = QMenu(self)
        act = menu.addAction("Not finished — still on")
        adds = self.sports[game.sport].still_on_adds if game.sport in self.sports else None
        act.setToolTip("Put this game back in On now"
                       + (f" for another {int(adds.total_seconds() // 60)} minutes" if adds else ""))
        menu.setToolTipsVisible(True)
        act.triggered.connect(lambda: self._mark_not_finished(game))
        menu.exec(at)

    def _mark_not_finished(self, game: GameDTO) -> None:
        now = self._clock()
        settings = self.sports.get(game.sport)
        self._run_query(lambda repos: mark_not_finished(repos.session, game, now, settings),
                        lambda _r: self._state_written(), commit=True,
                        on_error=lambda exc: self._write_failed("Not finished", exc))

    def _mark_finished(self, game: GameDTO) -> None:
        ended = self._clock()
        self._run_query(lambda repos: mark_finished(repos.session, game, ended),
                        lambda _r: self._state_written(), commit=True,
                        on_error=lambda exc: self._write_failed("Mark as finished", exc))

    def _state_written(self) -> None:
        """A game was marked finished / still on: redraw, and tell the alert surfaces now —
        the tray's live icon otherwise waited for the notifier's 30 s poll (owner, 2026-11-22)."""
        self.reload()
        self.alertsChanged.emit()
