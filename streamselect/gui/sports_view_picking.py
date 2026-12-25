"""Which sports and leagues the Sports view shows: the side list's ticks and search.

Mixed into :class:`~streamselect.gui.sports_view.SportsView`; the list itself is
``sports_picker.SportsPicker``. Ticks are kept as the leagues NOT shown
(``Config.sports_view_state["hidden_leagues"]``, "sport/league"), so a sport or
league added later starts ticked. Hiding is this view only: the games are still
found, and their alerts still come.

A search looks through every sport, ticked or not, and never changes the ticks:
sports, leagues, teams (also ones with no game listed), other broadcasts and
channel names. While it runs every section is open, and what the user collapses
then is not remembered.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from PyQt6.QtCore import QTimer

from streamselect.core import sports_catalog
from streamselect.core.games.listing_text import norm
from streamselect.data.games_read import ENDING, ON_NOW, UPCOMING, game_state
from streamselect.gui.sports_picker import ALL_TICKED, NONE, SOME, PickerRow, SportsPicker, StripItem

#: ``Config.sports_view_state`` keys.
HIDDEN_LEAGUES = "hidden_leagues"         # unticked, "sport/league"
OPEN_SPORTS = "picker_open"               # sports whose leagues are listed
COLLAPSED = "picker_collapsed"
#: Under this width the list collapses to its strip by itself: it would leave the
#: games less room than a card and the toolbar need.
NARROW_PX = 700
#: Teams listed per league in a search; the rest are counted (type more to narrow).
TEAMS_SHOWN = 6


def league_key(sport: str, league: str) -> str:
    return f"{sport}/{league}"


class SportsPickingMixin:
    """See the module docstring. The host supplies ``_state``, ``_save``, ``_render``,
    ``_split``, ``_ranked``, ``_active_first``, ``_league_order``, ``sports``, ``_raw``."""

    def _init_picker(self) -> SportsPicker:
        self._search = ""
        self._search_words: list[str] = []
        self._search_pick: tuple = ()               # the row a search is narrowed to
        self._search_folds: set[str] = set()        # sections collapsed during this search
        self._quiet_open: set[str] = set()          # sports whose leagues with nothing listed show
        self._teams: dict[str, list[str]] = {}      # league key -> its known teams
        picker = self.picker = SportsPicker(bool(self._state().get(COLLAPSED, False)), self)
        picker.ticked.connect(self._on_ticked)
        picker.nameClicked.connect(self._on_name)
        picker.arrowClicked.connect(self._on_arrow)
        picker.allClicked.connect(lambda: self._set_hidden(set()))
        picker.noneClicked.connect(lambda: self._set_hidden(self._every_league()))
        picker.searchChanged.connect(self._on_search)
        picker.collapsedChanged.connect(self._on_collapsed)
        return picker

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().resizeEvent(event)
        self.picker.set_narrow(self.width() < NARROW_PX)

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
        self._redraw_from_top()

    def _redraw_from_top(self) -> None:
        self._scroll_target = None
        self._scroll.verticalScrollBar().setValue(0)
        QTimer.singleShot(0, self._render)   # not inside the clicked row's own event

    def _keys_under(self, key: tuple) -> set[str]:
        """The leagues a sport's or league's row stands for."""
        if key[0] == "league":
            return {league_key(key[1], key[2])}
        return {league_key(key[1], lg) for lg in self._leagues_of().get(key[1], [])}

    def _on_ticked(self, key: tuple, on: bool) -> None:
        mine, hidden = self._keys_under(key), self.hidden_leagues
        self._set_hidden(hidden - mine if on else hidden | mine)
        if not on:
            self.leagueHidden.emit(key[1], key[2] if key[0] == "league" else "")

    def _on_name(self, key: tuple) -> None:
        """Show only this sport or league; in a search, narrow the games to this row
        (again: back to everything found)."""
        if self._search:
            self._search_pick = () if key == self._search_pick else key
            self._redraw_from_top()
            return
        # Asked for by name, it must not turn up collapsed.
        opened = {f"sport:{key[1]}"} | ({f"{key[1]}:league:{key[2]}"} if key[0] == "league" else set())
        self._state()["folded"] = sorted(self._folded() - opened)
        self._set_hidden(self._every_league() - self._keys_under(key))

    def _on_arrow(self, key: tuple) -> None:
        if self._search:
            self._search_folds.symmetric_difference_update({key})
        elif key[0] == "quiet":
            self._quiet_open.symmetric_difference_update({key[1]})
        else:
            self._state()[OPEN_SPORTS] = sorted(set(self._state().get(OPEN_SPORTS, [])) ^ {key[1]})
            self._save()
        QTimer.singleShot(0, self._render)

    def _on_collapsed(self, on: bool) -> None:
        self._state()[COLLAPSED] = on
        self._save()

    # ── search ─────────────────────────────────────────────────────────────

    def _on_search(self, text: str) -> None:
        if text != self._search:
            self._search, self._search_words = text, norm(text).split()
            self._search_pick, self._search_folds = (), set()
            self._redraw_from_top()

    def _found(self, *texts: str) -> bool:
        """Every typed word is somewhere in *texts*, accents and case aside."""
        hay = norm(" | ".join(t for t in texts if t))
        return all(word in hay for word in self._search_words)

    def _game_found(self, g) -> bool:
        return self._found(sports_catalog.sport_label(g.sport), g.league, g.team_a, g.team_b,
                           *(t for f in g.feeds for t in (f.name, f.collection)))

    def _broadcast_found(self, b) -> bool:
        return self._found(sports_catalog.sport_label(b.sport), b.league, b.title,
                           *(t for c in b.channels for t in (c.name, c.collection, c.station)))

    def _in_pick(self, x, teams: tuple = ()) -> bool:
        pick = self._search_pick
        return (not pick or (x.sport == pick[1] and (len(pick) < 3 or x.league == pick[2])
                             and (len(pick) < 4 or norm(pick[3]) in {norm(t) for t in teams})))

    # ── what is shown ──────────────────────────────────────────────────────

    def _shown_games(self, games: list) -> list:
        if self._search:
            return [g for g in games if self._in_pick(g, (g.team_a, g.team_b)) and self._game_found(g)]
        hidden = self.hidden_leagues
        return [g for g in games if g.league_key not in hidden]

    def _shown_broadcasts(self) -> list:
        if self._search:
            return [b for b in self._broadcasts if self._in_pick(b) and self._broadcast_found(b)]
        hidden = self.hidden_leagues
        return [b for b in self._broadcasts if b.league_key not in hidden]

    def _shown_sports(self, games: list) -> list[str]:
        """The sports that get a section: ticked ones, or those a search found."""
        if self._search:
            found = {x.sport for x in [*games, *self._shown_broadcasts()]}
            return [sp for sp in self.sports if sp in found]
        hidden = self.hidden_leagues
        return [sp for sp, names in self._leagues_of().items()
                if any(league_key(sp, lg) not in hidden for lg in names)]

    def _nothing_shown(self) -> None:
        if not self._search:
            self._message("No sports selected", "Tick a sport or league on the left, or choose Select all.")
            return
        what = self._search_pick[-1] if self._search_pick else f"“{self._search}”"
        if len(self._search_pick) == 2:
            what = sports_catalog.sport_label(what)
        self._message(f"No games listed for {what} right now",
                      "Teams that match are shown on the left." if self.picker.rows else "")

    # ── the list's rows ────────────────────────────────────────────────────

    def _tally(self, games: list, now: datetime) -> dict[tuple, list[int]]:
        """How many games are [on now, on now or to come, listed at all], per
        ``(sport,)``, ``(sport, league)`` and ``(sport, league, team)``."""
        out: dict[tuple, list[int]] = defaultdict(lambda: [0, 0, 0])
        for g in games:
            state = game_state(g, now, self.sports[g.sport])
            on = state in (ON_NOW, ENDING)
            for key in ((g.sport,), (g.sport, g.league), (g.sport, g.league, norm(g.team_a)),
                        (g.sport, g.league, norm(g.team_b))):
                n = out[key]
                n[0] += on
                n[1] += on or state == UPCOMING
                n[2] += 1
        return out

    def _refresh_picker(self, games: list) -> None:
        now = self._clock()
        order = self._active_first(self._ranked(list(self.sports), self._sport_watch),
                                   lambda sp: [g for g in games if g.sport == sp], now)
        tally = self._tally(games, now)
        leagues, hidden = self._leagues_of(), self.hidden_leagues
        strip = [StripItem(sp, sports_catalog.sport_label(sp), tally[(sp,)][0], tally[(sp,)][1],
                           any(league_key(sp, lg) not in hidden for lg in leagues[sp])) for sp in order]
        rows = (self._search_rows(order, games, tally, leagues, now) if self._search
                else self._tick_rows(order, games, tally, leagues, hidden))
        self.picker.show_rows(rows, strip)

    def _tick_rows(self, order: list, games: list, tally: dict, leagues: dict, hidden: set) -> list[PickerRow]:
        rows = []
        opened = set(self._state().get(OPEN_SPORTS, []))
        for sp in order:
            label, names = sports_catalog.sport_label(sp), leagues[sp]
            off = sum(1 for lg in names if league_key(sp, lg) in hidden)
            live, ahead, listed = tally[(sp,)]
            rows.append(PickerRow(
                ("sport", sp), label, live, ahead, NONE if off == len(names) else SOME if off else ALL_TICKED,
                f"sport_{sp}", arrow="collapse" if sp in opened else "expand", dim=not listed,
                tip=f"Show only {label}"))
            if sp not in opened:
                continue
            with_games = self._league_order(sp, [g for g in games if g.sport == sp])
            quiet = sorted((lg for lg in names if lg not in with_games), key=str.lower)

            def league_row(lg: str, dim: bool, sport=sp) -> PickerRow:
                live, ahead, _ = tally[(sport, lg)]
                return PickerRow(("league", sport, lg), lg, live, ahead,
                                 NONE if league_key(sport, lg) in hidden else ALL_TICKED,
                                 level=1, arrow="", dim=dim, tip=f"Show only {lg}")
            rows += [league_row(lg, False) for lg in with_games]
            if quiet:
                shown = sp in self._quiet_open
                rows.append(PickerRow(("quiet", sp), f"{len(quiet)} with nothing listed", level=1,
                                      arrow="collapse" if shown else "expand", dim=True,
                                      tip=f"{'Collapse' if shown else 'Expand'} the leagues with no games listed now"))
                if shown:
                    rows += [league_row(lg, True) for lg in quiet]
        return rows

    def _search_rows(self, order: list, games: list, tally: dict, leagues: dict, now: datetime) -> list[PickerRow]:
        """The path to every match: sport, league, and the teams whose name matched."""
        found = self._tally([g for g in games if self._game_found(g)], now)
        airing = {b.league_key for b in self._broadcasts if self._broadcast_found(b)}
        playing: dict[str, dict] = defaultdict(dict)
        for g in games:
            playing[g.league_key].update({norm(t): t for t in (g.team_a, g.team_b)})
        rows = []
        for sp in order:
            label, under = sports_catalog.sport_label(sp), []
            names = self._ranked(leagues[sp], lambda lg, s=sp: self._league_watch(s, lg))
            for lg in names:
                key = league_key(sp, lg)
                known = {**{norm(t): t for t in self._teams.get(key, [])}, **playing[key]}
                teams = [t for n, t in known.items() if any(w in n for w in self._search_words)
                         and self._found(label, lg, t)]
                if (teams or key in airing or found[(sp, lg)][2] or self._found(label, lg)):
                    under += self._found_league_rows(sp, lg, found[(sp, lg)], teams, tally)
            if under:
                live, ahead, _ = found[(sp,)]
                shut = ("sport", sp) in self._search_folds
                rows.append(self._found_row(("sport", sp), label, live, ahead, icon=f"sport_{sp}",
                                            arrow="expand" if shut else "collapse"))
                rows += [] if shut else under
        return rows

    def _found_league_rows(self, sp: str, lg: str, n: list, teams: list, tally: dict) -> list[PickerRow]:
        key = ("league", sp, lg)
        shut = key in self._search_folds
        rows = [self._found_row(key, lg, n[0], n[1], level=1, dim=not n[2] and not teams,
                                arrow=("expand" if shut else "collapse") if teams else "")]
        if shut or not teams:
            return rows
        teams = sorted(teams, key=lambda t: (not tally[(sp, lg, norm(t))][2], t.lower()))
        for team in teams[:TEAMS_SHOWN]:
            live, ahead, listed = tally[(sp, lg, norm(team))]
            rows.append(self._found_row(("team", sp, lg, team), team, live, ahead, level=3, dim=not listed))
        more = len(teams) - TEAMS_SHOWN
        if more > 0:
            rows.append(PickerRow(("more", sp, lg), f"{more} more", level=3, dim=True,
                                  tip="Type more of the name to narrow the search"))
        return rows

    def _found_row(self, key: tuple, text: str, live: int, count: int, **more) -> PickerRow:
        picked = key == self._search_pick
        return PickerRow(key, text, live, count, picked=picked,
                         tip="Show everything found" if picked else f"Show only what was found for {text}", **more)
