"""What the listings themselves prove about an event no game was made of.

The Sports view's "Everything else" (owner, 2026-12-31, "Sorting everything else"). The
listings of one event are put together (the same two teams, or the same title, at about
the same start), then its sport and league are decided from the strongest evidence there
is. Unsure beats confidently wrong: when it allows two answers the event carries the
question, not a pick.

1. A listing's own words name them. Listings that disagree settle nothing.
2. Both teams are known in just one league: that league.
3. Both teams are known in several leagues of one sport: that sport, likely, and which
   league is the question. Two schools always ask, since each has a men's and a women's
   team and the app may have met only one. Known from college football alone they prove
   nothing at all: every such school plays basketball too.
4. Teams known in two sports, or in none, prove nothing.

A group's name ("SOCCER PPV") is no evidence. ``stated`` says whether a listing's OWN
words named the league: only then may the view file an event under a league the user has
unticked (:func:`home_of`). Nothing here is stored, or read outside the Sports page.
"""

from __future__ import annotations

import re
from collections.abc import Container, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import NamedTuple, Optional

from streamselect.core import sports_catalog
from streamselect.core.fixture_titles import parse_fixture_opponents
from streamselect.core.games.listing_text import Side, clean_side, norm
from streamselect.data.games_broadcasts import BroadcastChannel, BroadcastDTO
from streamselect.data.games_identify import LeagueTeams, fitting_leagues

_NO_LEAGUE = re.compile(r"(?!x)x")
_VERSUS = re.compile(r"\s(?:vs?\.?|@)\s", re.IGNORECASE)
#: "NCAA Football: SkyCast+: " in front of a title.
_LABEL = re.compile(r"^(?:[^:|]{2,40}:\s+)+")
#: How a listing's own words can name its sport (``ChannelDB.sport_from``).
_OWN_WORDS = (sports_catalog.FROM_LEAGUE, sports_catalog.FROM_WORD, sports_catalog.FROM_LEAGUE_GUESS)


class Row(NamedTuple):
    """One listing as stored."""

    channel: BroadcastChannel
    title: str
    network: str
    start: datetime
    stop: Optional[datetime]
    sport: str                      # ChannelDB.sport_type / league_name / sport_from
    league: str
    sport_from: str


@dataclass(frozen=True)
class Listing:
    """One listing of an event, for "Why is this here?"."""

    channel: str
    title: str
    says: str                       # the sport or league its own words name, or ""


@dataclass(frozen=True)
class Fact:
    """One answer and what it rests on."""

    what: str
    answer: str
    why: str = ""


@dataclass(frozen=True)
class EventDTO(BroadcastDTO):
    """An event with what is known of it. ``sport`` and ``league`` are "" when unknown."""

    network: str = ""
    stated: bool = False            # a listing's own words name the league
    likely: bool = False            # the sport is taken from the teams, not said
    question: str = ""              # what is not known, short enough for a card
    facts: tuple[Fact, ...] = ()
    listings: tuple[Listing, ...] = ()
    #: The games a channel showing several at once names; empty for an ordinary event.
    games: tuple[str, ...] = ()
    several: bool = False

    @property
    def label(self) -> str:
        """What is known of it, for a card's second line: "Basketball · men's or women's?"."""
        if not self.sport:
            return ""
        sport = sports_catalog.sport_label(self.sport)
        return " · ".join(t for t in (f"Likely {sport.lower()}" if self.likely else sport,
                                      self.league or self.question) if t)

    @property
    def reason(self) -> str:
        """The same with what it rests on, for a tooltip."""
        return "\n".join(f"{f.what}: {f.answer}. {f.why}".rstrip() for f in self.facts if f.what in ("Sport", "League"))


def games_named(title: str) -> tuple[str, ...]:
    """The games a title names, as written: "UCI vs. LBSU • PRST vs. MTST" is two. A
    repeat in brackets after them is the first one again."""
    parts = _LABEL.sub("", title.partition(" (")[0]).split("•")
    return tuple(dict.fromkeys(" ".join(p.split()) for p in parts if _VERSUS.search(p)))


def shows_several(title: str) -> bool:
    return len(games_named(title)) > 1 or "MULTIVIEW" in norm(title).replace("-", "").replace("MULTI VIEW", "MULTIVIEW")


def _sides(title: str) -> tuple[Optional[str], Optional[str]]:
    """The two teams as the title writes them."""
    return parse_fixture_opponents(_LABEL.sub("", title))


def _pair(title: str) -> Optional[frozenset[Side]]:
    a, b = _sides(title)
    sides = [clean_side(norm(s), _NO_LEAGUE) for s in (a, b) if s]
    return frozenset(sides) if len(sides) == 2 and all(sides) and sides[0] != sides[1] else None


def _together(rows: Iterable[Row], within: timedelta) -> list[list[Row]]:
    """The listings of each event, in the order given (earliest first). The start counts
    as well as the teams: two schools' women and men often meet the same day."""
    groups: list[list[Row]] = []
    latest: dict[object, list[Row]] = {}
    for row in rows:
        key = (None if shows_several(row.title) else _pair(row.title)) or norm(row.title)
        group = latest.get(key)
        if group is None or row.start - group[0].start > within:
            group = latest[key] = []
            groups.append(group)
        group.append(row)
    return groups


def _own_words(row: Row) -> tuple[str, str]:
    """(sport, league) the listing's own words name; "" for what they don't. A league that
    came from its group's name is read again without the group."""
    if row.sport_from not in _OWN_WORDS or sports_catalog.is_kind(row.sport):
        return "", ""
    if not row.league:
        return row.sport, ""
    tag = sports_catalog.classify(row.channel.name, "", event=True)
    if sports_catalog.is_kind(tag.sport_type):
        return "", ""
    return tag.sport_type, tag.league_name or ""


def _grouped(row: Row) -> tuple[str, str]:
    """The league a listing's group is named for ("NCAAB PACKAGE"), when its own words are silent."""
    return (row.sport, row.league) if row.sport_from == sports_catalog.FROM_LEAGUE and row.league else ("", "")


def _names(leagues: Iterable[str]) -> str:
    names = list(leagues)
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def _has_a_twin(league: LeagueTeams) -> bool:
    """Whether the same schools have another team in this sport: men's and women's."""
    return league.schools.endswith("men's")


def _which(fits: list[LeagueTeams]) -> str:
    """The question several leagues leave: "men's or women's?", else "NHL or AHL?"."""
    if any(_has_a_twin(lg) for lg in fits):
        return "men's or women's?"
    return f"{' or '.join(lg.name for lg in fits)}?"


def _count(n: int, of: int) -> str:
    if of == 1:
        return "Its listing says so."
    return f"All {of} of its listings say so." if n == of else (
        f"{n} of its {of} listings {'says' if n == 1 else 'say'} so. "
        f"The other{' names' if of - n == 1 else f' {of - n} name'} none.")


def _decide(rows: list[Row], books: list[LeagueTeams]) -> dict:
    """The sport, league, question and facts of one event (rules: module docstring)."""
    said = [_own_words(r) for r in rows]
    sports, leagues = {s for s, _ in said if s}, {(s, lg) for s, lg in said if lg}
    grouped = {g for r in rows if (g := _grouped(r))[0]} - leagues
    fits = next((f for r in rows if (f := fitting_leagues(_LABEL.sub("", r.title), books))), [])
    label = sports_catalog.sport_label
    if len(sports) > 1:
        why = f"Its listings disagree: {_names(sorted(label(s) for s in sports))}."
        return {"sport": "", "league": "", "facts": (Fact("Sport", "Not known", why),)}

    sport = next(iter(sports), "")
    if sport:
        facts = [Fact("Sport", label(sport), _count(sum(1 for s, _ in said if s), len(rows)))]
        if len(leagues) == 1:
            league = next(iter(leagues))[1]
            facts.append(Fact("League", league, _count(sum(1 for _, lg in said if lg), len(rows))))
            return {"sport": sport, "league": league, "stated": True, "facts": tuple(facts)}
        if leagues:
            named = sorted(lg for _, lg in leagues)
            facts.append(Fact("League", "Not known", f"Its listings disagree: {_names(named)}."))
            return {"sport": sport, "league": "", "question": f"{' or '.join(named)}?", "facts": tuple(facts)}
    if len(grouped) == 1 and (not sport or next(iter(grouped))[0] == sport):
        (sport, league), = grouped
        why = "Its channel group is named for that league."
        return {"sport": sport, "league": league, "facts": (Fact("Sport", label(sport), why), Fact("League", league, why))}

    known = _names(f"{lg.name}" for lg in fits)
    mine = [lg for lg in fits if not sport or lg.sport == sport]
    if not sport:
        if not mine:
            return {"sport": "", "league": "", "facts": (Fact("Sport", "Not known", "No listing names a sport"
                    + (", and the app doesn't know both teams from one league." if _pair(rows[0].title) else ".")),)}
        if len({lg.sport for lg in mine}) > 1:
            return {"sport": "", "league": "", "facts": (Fact("Sport", "Not known", "No listing names a sport. "
                    f"Both teams are known in {known}, which are different sports."),)}
        if all(lg.schools and not _has_a_twin(lg) for lg in mine):
            return {"sport": "", "league": "", "facts": (Fact("Sport", "Not known", "No listing names a sport. "
                    f"Both teams are known in {known}, but schools play several sports."),)}
        sport = mine[0].sport
        facts = [Fact("Sport", f"Likely {label(sport).lower()}", f"No listing says so. Both teams are known in {known}.")]
        likely = True
    else:
        likely = False
    if not mine:
        facts.append(Fact("League", "Not known", "No listing names it, and the app doesn't know both teams from one league."))
        return {"sport": sport, "league": "", "likely": likely, "facts": tuple(facts)}
    where = _names(lg.name for lg in mine)
    if len(mine) == 1 and not mine[0].schools:
        facts.append(Fact("League", mine[0].name, "No listing says so. It is the only league where both teams are known."))
        return {"sport": sport, "league": mine[0].name, "likely": likely, "facts": tuple(facts)}
    question = "" if all(lg.schools and not _has_a_twin(lg) for lg in mine) else _which(mine)
    why = f"Both teams are known in {where}."
    if len(mine) == 1:
        why += " Schools have more than one team, so that doesn't settle it."
    facts.append(Fact("League", f"Not known: {question.rstrip('?')}" if question else "Not known", why))
    return {"sport": sport, "league": "", "question": question, "likely": likely, "facts": tuple(facts)}


def _says(sport: str, league: str) -> str:
    return " · ".join(t for t in (sports_catalog.sport_label(sport) if sport else "", league) if t)


def place(rows: Iterable[Row], books: list[LeagueTeams], within: timedelta) -> list[EventDTO]:
    """The events *rows* (earliest first) list, each with what is known of it."""
    out = []
    for group in _together(rows, within):
        # The clearest title: not in capitals, and without a label in front.
        first = min(group, key=lambda r: (r.title.isupper(), bool(_LABEL.match(r.title))))
        pair, several = _pair(first.title), shows_several(first.title)
        known = _decide(group, [] if several else books)
        facts = known.pop("facts")
        if pair and not several:
            facts += (Fact("Teams", ", ".join(s for s in _sides(first.title) if s), "Read from the title."),)
        out.append(EventDTO(
            title=first.title, start_utc=group[0].start, stop_utc=next((r.stop for r in group if r.stop), None),
            from_guide=False, channels=tuple(r.channel for r in group), network=first.network, facts=facts,
            listings=tuple(Listing(r.channel.name, r.title, _says(*_own_words(r))) for r in group),
            games=games_named(first.title) if several else (), several=several, **known))
    return out


#: Where an event goes: a sport's own section, "Everything else", or nowhere.
ELSEWHERE, NOWHERE = "", None


def home_of(event: EventDTO, sections: Container[str], hidden: Container[str]) -> tuple[Optional[str], str]:
    """``(the sport whose section it goes in, ELSEWHERE or NOWHERE; why)``.

    A label must never make something disappear: only a listing's own words can file an
    event under a league the user unticked. *sections* are the sports with a place on the
    page, *hidden* the unticked leagues ("basketball/NCAAW").
    """
    if not event.sport:
        return ELSEWHERE, "Its sport isn't known, so it can't go in a sport's section."
    sport = sports_catalog.sport_label(event.sport)
    if event.league and event.league_key in hidden:
        if event.stated:
            return NOWHERE, f"You hid {event.league}."
        return ELSEWHERE, f"You hid {event.league}, but no listing says this is {event.league}, so it stays here."
    if event.sport not in sections:
        return ELSEWHERE, f"{sport} has no section on this page, or you hid all of it."
    return event.sport, "It has a sport, but the app could not make a full game card of it."


def by_line(events: Iterable[EventDTO], within: timedelta) -> list[list[EventDTO]]:
    """The channels showing several games at once (earliest first), one list per sport,
    league and start (*within* of each other), those with the most games first."""
    lines: list[list[EventDTO]] = []
    latest: dict[tuple, list[EventDTO]] = {}
    for e in events:
        line = latest.get((e.sport, e.league))
        if line is None or e.start_utc - line[0].start_utc > within:
            line = latest[(e.sport, e.league)] = []
            lines.append(line)
        line.append(e)
    return [sorted(line, key=lambda e: -len(e.games)) for line in lines]

