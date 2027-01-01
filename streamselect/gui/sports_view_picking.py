"""The Sports view's side list: jump to a sport, league, team or game; edit what is listed.

Mixed into :class:`~streamselect.gui.sports_view.SportsView`; the list itself is
``sports_picker.SportsPicker``. Two modes (owner, 2026-12-25): normally a click
scrolls the games to what was clicked and never hides anything; **Edit** shows
every sport and league with tick boxes. Ticks are kept as the leagues NOT shown
(``Config.sports_view_state["hidden_leagues"]``, "sport/league"), so a sport or
league added later starts ticked. Hiding is this view only: the games are still
found, and their alerts still come.

A search narrows the side list, never the games. It looks through every sport,
ticked or not: sports, leagues, teams (also ones with no game listed), other
broadcasts and channel names. Going to something unticked shows its league until
the search is cleared.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Optional

from PyQt6.QtCore import QPoint, Qt, QTimer
from PyQt6.QtWidgets import QWidget

from streamselect.core import sports_catalog
from streamselect.core.epg_utils import to_local
from streamselect.core.games.listing_text import norm
from streamselect.core.search_history import SPORTS
from streamselect.data.games_alerts import alerts_for
from streamselect.data.games_read import ENDING, ON_NOW, UPCOMING, game_state
from streamselect.gui import search_history_list as _search_history
from streamselect.gui import theme as _theme
from streamselect.gui.broadcast_card import BroadcastCard
from streamselect.gui.side_list import ALL_TICKED, NONE, SOME, PickerRow
from streamselect.gui.sports_picker import SportsPicker, StripItem
from streamselect.gui.sports_view_events import KEY as EVENTS_KEY, section_key
from streamselect.gui.sports_view_guide import LIST, NARROW_PX
from streamselect.gui.sports_view_own_leagues import ADD_KEY

#: ``Config.sports_view_state`` keys.
HIDDEN_LEAGUES = "hidden_leagues"         # unticked, "sport/league"
OPEN_SPORTS = "picker_open"               # sports whose leagues are listed
COLLAPSED = "picker_collapsed"
#: How far above a row the games stop when they scroll to it.
JUMP_MARGIN = 8
#: Teams, and games and broadcasts, listed per league in a search; the rest are
#: counted (type more to narrow).
FOUND_SHOWN = 6


def league_key(sport: str, league: str) -> str:
    return f"{sport}/{league}"


class SportsPickingMixin:
    """See the module docstring. The host supplies ``_state``, ``_save``, ``_render``,
    ``_split``, ``_ranked``, ``_active_first``, ``_league_order``, ``sports``, ``_raw``."""

    def _init_picker(self) -> SportsPicker:
        self._search = ""
        self._search_words: list[str] = []
        self._search_folds: set[tuple] = set()      # results collapsed during this search
        self._revealed: set[str] = set()            # leagues a search went to: shown until it is cleared
        self._listed: list = []                     # the games last drawn from, for redrawing the list alone
        self._jump: Optional[tuple] = None                    # the row being scrolled to, while the list settles
        # One timer, restarted by every redraw: a timer per redraw let an earlier one
        # end a jump the user had just made, and the games stayed where they were.
        self._restore_timer = QTimer(self)
        self._restore_timer.setSingleShot(True)
        self._restore_timer.timeout.connect(self._end_restore_scroll)
        self._go_to: Optional[tuple] = None         # a league to show once the games are read
        self._jumped: Optional[tuple] = None                  # the row last jumped to, until the user scrolls
        self._quiet_open: set[str] = set()          # sports whose leagues with nothing listed show
        self._teams: dict[str, list[str]] = {}      # league key -> its known teams
        picker = self.picker = SportsPicker(bool(self._state().get(COLLAPSED, False)), self)
        picker.ticked.connect(self._on_ticked)
        picker.nameClicked.connect(self._on_name)
        picker.arrowClicked.connect(self._on_arrow)
        picker.allClicked.connect(lambda: self._set_hidden(set()))
        picker.noneClicked.connect(lambda: self._set_hidden(self._every_league()))
        picker.searchChanged.connect(self._on_search)
        self.search_history = _search_history.attach(picker.search, self, SPORTS)
        picker.nameClicked.connect(self.search_history.used)
        picker.collapsedChanged.connect(self._on_collapsed)
        picker.editingChanged.connect(self._redraw_list)
        picker.moved.connect(self._on_moved)
        picker.editClicked.connect(self._on_edit_row)
        return picker

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().resizeEvent(event)
        self.picker.set_narrow(self.width() < NARROW_PX)
        self._fit_toolbar()

    def on_deactivate(self) -> None:
        super().on_deactivate()
        self.picker.set_editing(False)

    def _redraw_list(self, *_args) -> None:
        """Redraw the side list alone; the games stay as they are."""
        self._refresh_picker(self._listed)
        self._mark_current()

    # ── what is ticked ─────────────────────────────────────────────────────

    @property
    def hidden_leagues(self) -> set[str]:
        """The unticked leagues ("sport/league")."""
        return set(self._state().get(HIDDEN_LEAGUES, []))

    def _leagues_of(self) -> dict[str, list[str]]:
        """sport -> every league it can list: the sports list's, and any with a stored game."""
        out: dict[str, list[str]] = {sport: [] for sport in self.sports}
        named = [(lg.sport, lg.name) for lg in sports_catalog.finder_leagues()]
        for sport, league in named + [(x.sport, x.league) for x in [*self._raw, *self._broadcasts]]:
            if sport in out and league not in out[sport]:
                out[sport].append(league)
        return out

    def _every_league(self) -> set[str]:
        return {league_key(sp, lg) for sp, names in self._leagues_of().items() for lg in names}

    def _set_hidden(self, hidden: set[str]) -> None:
        self._state()[HIDDEN_LEAGUES] = sorted(hidden)
        self._save()
        QTimer.singleShot(0, self._render)         # not inside the clicked row's own event

    def _keys_under(self, key: tuple) -> set[str]:
        """The leagues a row stands for: a sport's, or the one it is in."""
        if key[0] == EVENTS_KEY:
            return set()
        if len(key) > 2:
            return {league_key(key[1], key[2])}
        return {league_key(key[1], lg) for lg in self._leagues_of().get(key[1], [])}

    def _on_ticked(self, key: tuple, on: bool) -> None:
        mine, hidden = self._keys_under(key), self.hidden_leagues
        self._set_hidden(hidden - mine if on else hidden | mine)
        if not on:
            self.leagueHidden.emit(key[1], key[2] if key[0] == "league" else "")

    def _on_name(self, key: tuple) -> None:
        """Editing: tick or untick it. Otherwise go to it."""
        if key == ADD_KEY:
            self._open_add_league()
        elif self.picker.editing:
            self._on_ticked(key, bool(self._keys_under(key) & self.hidden_leagues))
        else:
            self._jump_to(key)

    def _on_arrow(self, key: tuple) -> None:
        if self._search:
            self._search_folds.symmetric_difference_update({key})
            QTimer.singleShot(0, self._redraw_list)
            return
        elif key[0] == "quiet":
            self._quiet_open.symmetric_difference_update({key[1]})
        else:
            self._state()[OPEN_SPORTS] = sorted(set(self._state().get(OPEN_SPORTS, [])) ^ {key[1]})
            self._save()
        QTimer.singleShot(0, self._redraw_list)

    def _on_collapsed(self, on: bool) -> None:
        self._state()[COLLAPSED] = on
        self._save()
        QTimer.singleShot(0, self._fit_toolbar)    # the games just got wider or narrower

    # ── going to a row ─────────────────────────────────────────────────────

    def _jump_to(self, key: tuple) -> None:
        """Scroll the games to *key*, opening whatever it is collapsed under; an unticked
        league is shown until the search is cleared."""
        if self._search:
            self._revealed |= self._keys_under(key)
        if self.guide_shown and not self._in_guide(key):
            self._show_view(LIST)                  # finished, or not a game: only the list has it
        folded = self._folded()
        opened = folded - self._folds_over(key)
        if opened != folded:
            self._state()["folded"] = sorted(opened)
            self._save()
        self._jump = self._jumped = key
        QTimer.singleShot(0, self._render)         # its last step scrolls to the row (_follow_jump)

    def go_to_league(self, sport: str, league: str) -> None:
        """Show *league* at the top, once the games are read; an unticked one shows until
        the next search is cleared."""
        self._go_to = (sport, league)
        if self._loaded:
            self._go_after_load()

    def _go_after_load(self) -> None:
        if self._go_to is not None:
            (sport, league), self._go_to = self._go_to, None
            self._revealed.add(league_key(sport, league))
            self._jump_to(("league", sport, league))

    def _folds_over(self, key: tuple) -> set[str]:
        """Every section key that could be hiding *key*."""
        if key[0] == EVENTS_KEY:
            return {section_key(key[1])} | ({f"sport:{key[1]}"} if key[1] else set())
        by_time = self._by_time
        prefix = "all" if by_time else ":".join(key[1:3])
        out = {f"sport:{key[1]}"} | ({f"{key[1]}:league:{key[2]}"} if len(key) > 2 else set())
        if key[0] == "broadcast":
            return out | {f"{prefix}:other_broadcasts"}
        g = self._game_of(key)
        if g is not None and (by_time or key[0] in ("team", "game")):
            day = to_local(g.start_utc).date().isoformat()
            state = game_state(g, self._clock(), self.sports[g.sport])
            out |= ({f"{prefix}:on_now"} if state in (ON_NOW, ENDING) else {f"{prefix}:day:{day}"}
                    if state == UPCOMING else {f"{prefix}:finished", f"{prefix}:finished:{day}"})
        return out

    @property
    def _by_time(self) -> bool:
        return self.ordering == "time"

    def _game_of(self, key: tuple):
        """The game a row leads to: a sport's, league's or team's first on now, else its
        next, else its latest finished one."""
        if key[0] == "game":
            return next((g for g in self._listed if g.id == key[3]), None)
        team = norm(key[3]) if key[0] == "team" else None
        mine = [g for g in self._listed if g.sport == key[1] and (len(key) < 3 or g.league == key[2])
                and (team is None or team in (norm(g.team_a), norm(g.team_b)))]
        on_now, later, finished = self._split(mine, self._clock())
        if on_now:
            return on_now[0][0]
        return (min(later, key=lambda g: g.start_utc) if later
                else max(finished, key=lambda g: g.start_utc) if finished else None)

    def _widget_of(self, key: tuple) -> Optional[QWidget]:
        """What to scroll to for *key*: its own widget, else its league's or sport's heading."""
        if key[0] == EVENTS_KEY:
            return self.headers.get(section_key(key[1]), self.headers.get(EVENTS_KEY))   # By time: one list
        if key[0] == "broadcast":
            card = next((c for c in self._body.findChildren(BroadcastCard)
                         if c.isVisibleTo(self._body) and (c.item.league_key, c.item.title)
                         == (league_key(key[1], key[2]), key[3])), None)
            if card is not None:
                return card
        elif key[0] in ("team", "game") or self._by_time:
            g = self._game_of(key)
            drawn = next((w for w in [*self.cards, *self.rows] if g is not None and w.game.id == g.id), None)
            if drawn is not None:
                return drawn
        return self.headers.get(f"{key[1]}:league:{key[2]}" if len(key) > 2 else f"sport:{key[1]}",
                                self.headers.get(f"sport:{key[1]}"))

    def _follow_jump(self) -> None:
        """While the list settles after a jump, keep aiming at the row jumped to."""
        if self._jump and self.guide is not None:
            return self._guide_jump()
        target = self._widget_of(self._jump) if self._jump else None
        if target is not None:
            self._body.layout().activate()
            self._scroll_target = max(0, target.mapTo(self._body, QPoint(0, 0)).y() - JUMP_MARGIN)

    def _user_scrolled(self, _action: int) -> None:
        self._scroll_target = self._jump = self._jumped = None

    def _mark_current(self, *_args) -> None:
        """Highlight where the games are: the row last jumped to, else the sport and
        league at the top of the screen (By time has no such sections)."""
        current = self._jumped
        if current is None:
            top = self._scroll.verticalScrollBar().value() + 2 * JUMP_MARGIN
            for name, band in self.headers.items():
                sport, _, league = name.partition(":league:")
                here = ("sport", name[6:]) if name.startswith("sport:") else ("league", sport, league)
                if not here[-1] or name.endswith(":panel"):
                    continue
                if current is None or band.mapTo(self._body, QPoint(0, 0)).y() <= top:
                    current = here
        self.picker.set_current(current)

    # ── search ─────────────────────────────────────────────────────────────

    def _on_search(self, text: str) -> None:
        if text != self._search:
            self._search, self._search_words = text, norm(text).split()
            self._search_folds = set()
            if self._revealed and not text:
                self._revealed = set()
                self._jumped = None
                self._render()
            else:
                self._redraw_list()

    def _found(self, *texts: str) -> bool:
        """Every typed word is somewhere in *texts*, accents and case aside."""
        hay = norm(" | ".join(t for t in texts if t))
        return all(word in hay for word in self._search_words)

    def _game_found(self, g) -> bool:
        return self._found(sports_catalog.sport_label(g.sport), g.league, g.league_label, g.team_a, g.team_b,
                           *(t for f in g.feeds for t in (f.name, f.collection)))

    def _broadcast_found(self, b) -> bool:
        return self._found(sports_catalog.sport_label(b.sport), b.league, b.league_label, b.title,
                           *(t for c in b.channels for t in (c.name, c.collection, c.station)))

    # ── what is shown ──────────────────────────────────────────────────────

    def _hidden_now(self) -> set[str]:
        return self.hidden_leagues - self._revealed

    def _shown_games(self, games: list) -> list:
        hidden = self._hidden_now()
        return [g for g in games if g.league_key not in hidden]

    def _shown_broadcasts(self) -> list:
        hidden = self._hidden_now()
        return [b for b in self._broadcasts if b.league_key not in hidden]

    def _shown_sports(self) -> list[str]:
        """The sports that get a section: those with a league shown."""
        hidden = self._hidden_now()
        return [sp for sp, names in self._leagues_of().items()
                if any(league_key(sp, lg) not in hidden for lg in names)]

    def _nothing_shown(self) -> None:
        self._message("No sports selected", "Click the sliders button beside the search box to choose some.")

    # ── the list's rows ────────────────────────────────────────────────────

    def _alerts_on_now(self, games: list) -> list:
        """The games on now that you have an alert set on."""
        now = self._clock()
        return [g for g in games if game_state(g, now, self.sports[g.sport]) in (ON_NOW, ENDING)
                and alerts_for(g, self._alerts)]

    def _mark_alert_on(self, band: QWidget, games: list) -> None:
        """Outline a collapsed heading in green while one of those is under it."""
        if self._alerts_on_now(games):
            band.setProperty("tinted", "true" if band.objectName() == "sectionHeader" else "false")
            m = band.layout().contentsMargins()          # the gap above a heading, shared: centred in its outline
            half = (m.top() + m.bottom() + 1) // 2
            band.layout().setContentsMargins(m.left(), half, m.right(), half)
            band.setObjectName("sportsAlertBand")
            band.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            _theme.style(band, "SPORTS_ALERT_BAND")

    def _tally(self, games: list, now: datetime) -> dict[tuple, list[int]]:
        """How many games are [on now, on now or to come, listed at all, on now with an
        alert set], per
        ``(sport,)``, ``(sport, league)`` and ``(sport, league, team)``."""
        out: dict[tuple, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
        for g in games:
            state = game_state(g, now, self.sports[g.sport])
            on = state in (ON_NOW, ENDING)
            alerted = on and bool(alerts_for(g, self._alerts))
            for key in ((g.sport,), (g.sport, g.league), (g.sport, g.league, norm(g.team_a)),
                        (g.sport, g.league, norm(g.team_b))):
                n = out[key]
                n[0] += on
                n[1] += on or state == UPCOMING
                n[2] += 1
                n[3] += alerted
        return out

    def _refresh_picker(self, games: list) -> None:
        self._listed = games
        now = self._clock()
        order = self._active_first(self._ranked(list(self.sports), self._sport_watch),
                                   lambda sp: [g for g in games if g.sport == sp], now)
        tally = self._tally(games, now)
        self._alerted_on = {g.id for g in self._alerts_on_now(games)}
        leagues, hidden = self._leagues_of(), self.hidden_leagues
        chosen = {sp for sp in order if any(league_key(sp, lg) not in hidden for lg in leagues[sp])}
        ticked = [g for g in games if g.league_key not in hidden]
        shown = self._tally(ticked, now) if hidden else tally
        strip = []
        for sp in order:
            if sp in chosen:
                live, ahead, _, alerts_on = shown[(sp,)]
                strip.append(StripItem(sp, sports_catalog.sport_label(sp), live, ahead, alerts_on))
        if self._search:
            rows = self._search_rows(order, games, tally, leagues, hidden, now)
        elif self.picker.editing:
            rows = [*self._list_rows(order, games, tally, leagues, hidden), self._add_row()]
        else:                    # only what is chosen: there is nothing to go to for the rest
            leagues = {sp: [lg for lg in names if league_key(sp, lg) not in hidden]
                       for sp, names in leagues.items()}
            rows = self._list_rows([sp for sp in order if sp in chosen], ticked, shown,
                                   leagues, hidden)
        self.picker.show_rows(rows + self._event_rows(now), strip)

    def _row(self, key: tuple, text: str, tick: int, **more) -> PickerRow:
        """A row with its tick box while editing, else one that goes there."""
        editing = self.picker.editing
        return PickerRow(key, text, tick=tick if editing else None,
                         tip=f"{'Hide' if tick == ALL_TICKED else 'Show'} {text}" if editing else f"Go to {text}",
                         **more)

    def _list_rows(self, order: list, games: list, tally: dict, leagues: dict, hidden: set) -> list[PickerRow]:
        rows = []
        opened, own = set(self._state().get(OPEN_SPORTS, [])), self._own_keys() if self.picker.editing else ()
        for sp in order:
            label, names = sports_catalog.sport_label(sp), leagues[sp]
            off = sum(1 for lg in names if league_key(sp, lg) in hidden)
            live, ahead, listed, alerts_on = tally[(sp,)]
            rows.append(self._row(
                ("sport", sp), label, NONE if off == len(names) else SOME if off else ALL_TICKED,
                live=live, count=ahead, alerts_on=alerts_on, icon=f"sport_{sp}",
                arrow="collapse" if sp in opened else "expand", dim=not listed, drag=self.picker.editing))
            if sp not in opened:
                continue
            with_games = self._league_order(sp, [g for g in games if g.sport == sp], self._unnamed_leagues(sp))
            quiet = sorted((lg for lg in names if lg not in with_games), key=str.lower)

            def league_row(lg: str, quiet: bool, sport=sp) -> PickerRow:
                live, ahead, _, alerts_on = tally[(sport, lg)]
                return self._row(("league", sport, lg), sports_catalog.league_label(sport, lg),
                                 NONE if league_key(sport, lg) in hidden else ALL_TICKED,
                                 live=live, count=ahead, alerts_on=alerts_on, level=1, arrow="",
                                 dim=quiet, drag=self.picker.editing and not quiet,
                                 edit=f"Change or remove {lg}" if league_key(sport, lg) in own else "")
            rows += [league_row(lg, False) for lg in with_games]
            if quiet:
                shown = sp in self._quiet_open
                rows.append(PickerRow(("quiet", sp), f"{len(quiet)} with nothing listed", level=1,
                                      arrow="collapse" if shown else "expand", dim=True,
                                      tip=f"{'Collapse' if shown else 'Expand'} the leagues with no games listed now"))
                if shown:
                    rows += [league_row(lg, True) for lg in quiet]
        return rows

    def _search_rows(self, order: list, games: list, tally: dict, leagues: dict, hidden: set,
                     now: datetime) -> list[PickerRow]:
        """The path to every match: sport, league, then teams whose name matched, then
        the other games and broadcasts found (a channel's name, say)."""
        ahead = [g for g in games if self._game_found(g)
                 and game_state(g, now, self.sports[g.sport]) in (ON_NOW, ENDING, UPCOMING)]
        ahead.sort(key=lambda g: g.start_utc)
        airing = [b for b in self._broadcasts if self._broadcast_found(b)]
        playing: dict[str, dict] = defaultdict(dict)
        for g in games:
            playing[g.league_key].update({norm(t): t for t in (g.team_a, g.team_b)})
        rows = []
        for sp in order:
            label, under = sports_catalog.sport_label(sp), []
            for lg in self._ranked_leagues(sp, leagues[sp]):
                key, shown = league_key(sp, lg), sports_catalog.league_label(sp, lg)
                known = {**{norm(t): t for t in self._teams.get(key, [])}, **playing[key]}
                teams = {n: t for n, t in known.items() if any(w in n for w in self._search_words)
                         and self._found(label, lg, shown, t)}
                by_name = self._found(label, lg, shown)      # then every game in it matches: list none
                others = [] if by_name else [
                    (("game", sp, lg, g.id), g.matchup) for g in ahead if g.league_key == key
                    and not {norm(g.team_a), norm(g.team_b)} & set(teams)] + [
                    (("broadcast", sp, lg, b.title), b.title) for b in airing if b.league_key == key]
                if by_name or teams or others:
                    under += self._found_league_rows(sp, lg, list(teams.values()), others, tally, key in hidden)
            if under:
                off = [league_key(sp, lg) in hidden for lg in leagues[sp]]
                live, count, _, alerts_on = tally[(sp,)]
                shut = ("sport", sp) in self._search_folds
                rows.append(self._found_row(
                    ("sport", sp), label, all(off), tick=NONE if all(off) else SOME if any(off) else ALL_TICKED,
                    live=live, count=count, alerts_on=alerts_on, icon=f"sport_{sp}", arrow="expand" if shut else "collapse"))
                rows += [] if shut else under
        return rows

    def _found_league_rows(self, sp: str, lg: str, teams: list, others: list, tally: dict,
                           off: bool) -> list[PickerRow]:
        key = ("league", sp, lg)
        shut = key in self._search_folds
        live, count, _, alerts_on = tally[(sp, lg)]
        rows = [self._found_row(key, sports_catalog.league_label(sp, lg), off, tick=NONE if off else ALL_TICKED, live=live, count=count,
                                alerts_on=alerts_on, level=1, arrow=("expand" if shut else "collapse") if teams or others else "")]
        if shut or self.picker.editing:            # only sports and leagues are chosen
            return rows
        teams = sorted(teams, key=lambda t: (not tally[(sp, lg, norm(t))][2], t.lower()))
        for team in teams[:FOUND_SHOWN]:
            live, count, listed, alerts_on = tally[(sp, lg, norm(team))]
            name = sports_catalog.team_name(team)
            rows.append(PickerRow(("team", sp, lg, team), name, live, count, level=3, dim=off or not listed,
                                  alerts_on=alerts_on,
                                  tip=f"Go to {name}" if listed else f"No {name} games are listed now"))
        rows += [PickerRow(k, text, level=3, dim=off, tip=f"Go to {text}",
                           alerts_on=int(k[0] == "game" and k[3] in self._alerted_on))
                 for k, text in dict(others[:FOUND_SHOWN]).items()]
        more = max(0, len(teams) - FOUND_SHOWN) + max(0, len(others) - FOUND_SHOWN)
        if more:
            rows.append(PickerRow(("more", sp, lg), f"{more} more", level=3, dim=True,
                                  tip="Type more to narrow the search"))
        return rows

    def _found_row(self, key: tuple, text: str, off: bool, tick: int, **more) -> PickerRow:
        """A sport or league found; one that is unticked is greyed and says so."""
        if not self.picker.editing and off:
            return PickerRow(key, text, dim=True, note="hidden",
                             tip=f"Go to {text}. It shows until you clear the search", **more)
        return self._row(key, text, tick, **more)
