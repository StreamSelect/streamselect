"""Team names learned from the listings themselves — never a typed list.

Every side of every matchup in the league's seed listings is a candidate; the
longest form of a name wins and shorter forms, initials and prefixes match it
("TBL", "NYI", "CALGARY" -> "CALGARY FLAMES"). A side that names a team this
book has never seen stays unknown, which is what keeps another sport's
"Florida vs Boston" from joining a hockey game on city names alone.
"""

from __future__ import annotations

import collections
import re
from typing import Iterable, Literal, Optional

from streamselect.core.games.listing_text import Side, clean_side, matchups, norm, segments

Match = Literal["exact", "abbrev"]
Resolution = Literal["exact", "abbrev", "ambiguous", "unknown"]


#: A word in front of this many different name segments may be a station (TeamBook).
STATION_TAILS = 5


def _initials_runs(team: Side) -> set[str]:
    return {"".join(w[0] for w in team[i:j])
            for i in range(len(team)) for j in range(i + 1, len(team) + 1)}


def _subsequence(abbr: str, word: str) -> bool:
    it = iter(word)
    return word[:1] == abbr[:1] and all(c in it for c in abbr)


def _same(word: str, team_word: str) -> bool:
    """The same word, or a 5+-letter word with its letters swapped ("PHANTERS" for
    "PANTHERS"): one guide's typo is not another team."""
    return word == team_word or (len(word) >= 5 and sorted(word) == sorted(team_word))


def _as_team(side: Side, team: Side) -> Side:
    """*side* with each word that is a typo of a team word spelt as the team spells it."""
    return tuple(next((t for t in team if _same(w, t)), w) for w in side)


def match(side: Side, team: Side, allow_abbrev: bool = True) -> Optional[Match]:
    """'exact' if every side word is a team word; 'abbrev' via initials or a prefix."""
    side = _as_team(side, team)
    if len(side) != len(team) and "".join(side) == "".join(team):
        return "exact"   # one listing's "BORO/VETLANDA" is another's "BOROVETLANDA"
    if set(side) <= set(team):
        pos = [team.index(w) for w in side]
        if len(pos) >= 2 and pos == sorted(pos) and pos[-1] - pos[0] > len(pos) - 1:
            return None   # a word inserted between: a different team (BUFFALO JR SABRES)
        return "exact"
    if not allow_abbrev:
        return None
    runs = _initials_runs(team)
    if len(side) == 1 and 2 <= len(side[0]) <= 4:
        w = side[0]
        if w in runs or (len(w) >= 3 and (team[0].startswith(w) or _subsequence(w, "".join(team)))):
            return "abbrev"
        return None
    if all(w in team or (len(w) <= 2 and w in runs) for w in side):
        return "abbrev"
    return None


def _gapped(side: Side, team: Side) -> bool:
    """Every side word is a team word, in order, with a team word left out between."""
    side = _as_team(side, team)
    if not set(side) <= set(team):
        return False
    pos = [team.index(w) for w in side]
    return pos == sorted(pos) and pos[-1] - pos[0] > len(pos) - 1


def renamed_sides(pairs: Iterable[tuple[str, str]]) -> dict[Side, Side]:
    """The one list's ``renamed:`` pairs as sides: former team -> the team now."""
    return {tuple(norm(old).split()): tuple(norm(new).split()) for old, new in pairs}


class TeamBook:
    """The teams of one sport, learned from its seed names and guide titles."""

    def __init__(self, seed_names: Iterable[str], guide_titles: Iterable[str],
                 league: re.Pattern[str], renamed: Iterable[tuple[str, str]] = (),
                 not_teams: Iterable[str] = ()):
        """Learn from normalised names (see :func:`listing_text.norm`). A team's
        former name (*renamed*, the one list's ``renamed:``) is read as the team now, and
        one of *not_teams* as nobody."""
        self._renamed = renamed_sides(renamed)
        self._nobody = {tuple(norm(t).split()) for t in not_teams}
        seed_names = list(seed_names)
        side_count: collections.Counter[Side] = collections.Counter()
        seed_sides: set[Side] = set()
        for i, u in enumerate([*seed_names, *guide_titles]):
            for a, b in matchups(u, league):
                side_count[a] += 1
                side_count[b] += 1
                if i < len(seed_names):
                    seed_sides.update((a, b))
        # A 2-4-word name segment that contains a known side is a longer form of
        # that team ("CALGARY" -> "CALGARY FLAMES").
        longer: collections.Counter[Side] = collections.Counter()
        for u in seed_names:
            for seg in segments(u):
                if matchups(seg, league):
                    continue
                w = clean_side(seg, league)
                if w and 2 <= len(w) <= 4 and any(set(sd) < set(w) for sd in side_count):
                    longer[w] += 1
        # One word in front of many segments that never opens a matchup side is a
        # station, not a team: "CBS BRONCOS DENVER CO", "FOX BEARS CHICAGO IL" name
        # local channels (2026-12-25). Places ("NEW", "SAN") open matchup sides too.
        tails: dict[str, set[Side]] = collections.defaultdict(set)
        for w in longer:
            tails[w[0]].add(w[1:])
        opens = {sd[0] for sd in side_count}
        stations = {head for head, ts in tails.items() if len(ts) >= STATION_TAILS and head not in opens}
        side_count.update({w: n for w, n in longer.items() if w[0] not in stations})
        station_tails = {t for head in stations for t in tails[head]}
        # A two-word prefix in front of 3+ different sides is a label ("NHL TEAM"),
        # not part of a name. One-word prefixes are usually places ("NEW", "SAN").
        rest: dict[Side, set[Side]] = collections.defaultdict(set)
        for sd in side_count:
            if len(sd) > 2:
                rest[sd[:2]].add(sd[2:])
        self._labels = {pre for pre, tails in rest.items() if len(tails) >= 3 and pre not in side_count}
        merged: collections.Counter[Side] = collections.Counter()
        for sd, n in side_count.items():
            side = self._unlabel(sd)
            merged[self._renamed.get(side, side)] += n
        for side in self._nobody:
            merged.pop(side, None)
        ordered = sorted(merged, key=lambda s: (-len(s), -sum(map(len, s)), -merged[s]))
        self.teams: list[Side] = []
        #: A guide's short form with a word dropped from the middle ("VEGAS
        #: KNIGHTS" for "VEGAS GOLDEN KNIGHTS"). Only a side no seed listing uses:
        #: a seed side with an extra word is a different team (BUFFALO JR SABRES).
        self._short: dict[Side, Side] = {}
        for s in ordered:
            if any(match(s, t) for t in self.teams):
                continue
            gapped = [t for t in self.teams if len(s) >= 2 and _gapped(s, t)]
            if s not in seed_sides and len(gapped) == 1:
                self._short[s] = gapped[0]
                continue
            self.teams.append(s)
        #: city -> the teams a local station's name puts there ("CBS STEELERS PITTSBURGH PA").
        self.cities: dict[Side, set[Side]] = collections.defaultdict(set)
        for tail in station_tails:
            team = self._ending_in(tail[0])
            place = tuple(w for w in tail if team and w not in team)
            place = place[:-1] if place and len(place[-1]) == 2 else place
            # "BILLS GIANTS JETS NEW YORK" shows three teams, and says where none of them is.
            if place and all(self._ending_in(w) in (None, place) for w in place):
                self.cities[place].add(team)
        # A side that is only a city is that city's team, when it has one: "NFL:
        # Pittsburgh – Carolina" is the Steelers' game, not another one.
        for city, of in self.cities.items():
            if len(of) == 1 and city in self.teams:
                self.teams.remove(city)
                self._short[city] = next(iter(of))
        #: What each side read so far means: the same names come round in every source.
        self._resolved: dict[tuple[Side, bool], tuple[list[Side], Resolution]] = {}

    def _ending_in(self, word: str) -> Optional[Side]:
        team = self.only_team_with(word)
        return team if team and team[-1] == word else None

    def only_team_with(self, word: str) -> Optional[Side]:
        """The team *word* is part of, when it is part of one team's name alone."""
        found = [t for t in self.teams if word in t]
        return found[0] if len(found) == 1 else None

    def _unlabel(self, side: Side) -> Side:
        return side[2:] if len(side) > 2 and side[:2] in self._labels else side

    def resolve(self, side: Side, allow_abbrev: bool = True) -> tuple[list[Side], Resolution]:
        """The team(s) a side can mean, and how sure that is."""
        known = self._resolved.get((side, allow_abbrev))
        if known is None:
            known = self._resolved[side, allow_abbrev] = self._resolve(side, allow_abbrev)
        return list(known[0]), known[1]

    def _resolve(self, side: Side, allow_abbrev: bool) -> tuple[list[Side], Resolution]:
        side = self._unlabel(side)
        side = self._renamed.get(side, side)
        if side in self._nobody:
            return [], "unknown"
        if side in self._short:
            return [self._short[side]], "exact"
        hits = [(t, k) for t in self.teams if (k := match(side, t, allow_abbrev))]
        exact = [t for t, k in hits if k == "exact"]
        if len(exact) == 1:
            return [exact[0]], "exact"
        if exact:
            return exact, "ambiguous"
        if len(hits) == 1:
            return [hits[0][0]], "abbrev"
        return [t for t, _ in hits], ("ambiguous" if hits else "unknown")


def team_display(team: Side) -> str:
    """"BUFFALO SABRES" -> "Buffalo Sabres", "TEXAS A&M" -> "Texas A&M"."""
    return " ".join("&".join(p.capitalize() for p in w.split("&")) for w in team)
