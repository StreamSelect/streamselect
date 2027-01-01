"""Which game a programme shows when only its description says so.

Many guides title every game alike ("Live: NFL Football") and put what is on in the
description, in one of two ways (measured 2026-12-27, one Sunday's NFL listings):

* the teams: "The Baltimore Ravens host the Cleveland Browns … at M&T Bank Stadium";
* only the place: "From Acrisure Stadium in Pittsburgh."

:func:`join_described` puts such a programme with its game: by both teams, else by the
city of the team at home, else by a stadium another programme's description tied to a
game. No team, city or stadium is typed here; they come from the listings
(:class:`~streamselect.core.games.teams.TeamBook`). A programme that says neither
("Football action from around the National Football League") is left for the league's
"game not listed" entry.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Iterable, NamedTuple, Optional

from streamselect.core import sports_catalog
from streamselect.core.games.listing_text import norm
from streamselect.core.games.teams import Side, TeamBook

#: What a sport is called in a title that names no game.
SPORT_WORDS = frozenset({"FOOTBALL", "BASKETBALL", "HOCKEY", "SOCCER", "CRICKET", "BASEBALL"})
#: What a title says when the guide does not know the game yet.
UNDECIDED = frozenset({"TBA", "TBC", "TBD"})
_FROM_RE = re.compile(r"^FROM (?:THE )?(?P<venue>[^.]+?) IN (?:THE )?(?P<city>[^,.]+(?:\. [^,.]+)?)")
_AT_RE = re.compile(r"(?<![A-Z])AT (?:THE )?(?P<venue>(?:[A-Z0-9&'.-]+ ){1,4}?"
                    r"(?:STADIUM|ARENA|CENTER|CENTRE|FIELD|GARDEN|PARK|DOME|SUPERDOME|COLISEUM))(?![A-Z])")
_MARKED_LIVE = re.compile(r"\s*LIVE\s*:")
#: A nickname shorter than this ("SKY") is too common a word to stand for its team.
_NICKNAME = 4


class Programme(NamedTuple):
    """One guide programme that names its league and no teams."""

    title: str                  # normalised (listing_text.norm)
    about: str                  # its description, as the guide has it
    start: datetime


def names_no_game(title: str, league: re.Pattern[str]) -> bool:
    """Whether a normalised *title* is only its league and sport ("LIVE: NFL FOOTBALL"),
    or its league and "TBC": a game, but not which. So is a league or tournament alone that
    the guide marks as live in front ("LIVE: 2027 IIHF WORLD JUNIOR CHAMPIONSHIP"). "NFL
    LIVE" says neither, and is a show."""
    words = set(re.findall(r"[A-Z]+", title))
    left = set(re.findall(r"[A-Z]+", league.sub(" ", title)))
    if _MARKED_LIVE.match(title) and left == {"LIVE"}:
        return True
    return bool(words & SPORT_WORDS or left & UNDECIDED) and left <= SPORT_WORDS | UNDECIDED | {"LIVE"}


def undecided(title: str, league: re.Pattern[str]) -> bool:
    """Whether a normalised *title* is a game the guide has yet to name ("TBC - NFL")."""
    return names_no_game(title, league) and bool(UNDECIDED & set(re.findall(r"[A-Z]+", title)))


def unlisted_title(sport: str, league: str) -> str:
    """What a league's games that nothing names are listed as, one entry per start time:
    "NFL football, game not listed"."""
    return f"{sports_catalog.league_label(sport, league)} {sports_catalog.sport_label(sport).split()[-1].lower()}, game not listed"


def _plain(text: str) -> str:
    """The words of *text*, a space each side; "Saint Louis" and "St. Louis" are one city."""
    return " " + " ".join("ST" if w == "SAINT" else w for w in re.findall(r"[A-Z0-9&]+", text)) + " "


def _named(plain: str, book: TeamBook) -> set[Side]:
    """The teams a text names: in full, or by a last word only that team has."""
    return {t for t in book.teams if f" {' '.join(t)} " in plain
            or (len(t[-1]) >= _NICKNAME and book.only_team_with(t[-1]) == t and f" {t[-1]} " in plain)}


def _is_at(city: str, game: dict, home: Optional[Side], book: TeamBook) -> bool:
    """Whether *game* is played in *city*: its home side's, or either side's when no
    listing says who is at home."""
    words = tuple(_plain(city).split())
    return bool(words) and any(
        f" {' '.join(words)} " in f" {' '.join(t)} " or t in book.cities.get(words, ())
        for t in ([home] if home else game["pair"]))


def join_described(programmes: Iterable[Programme], games: list[dict], homes: dict[int, Optional[Side]],
                   book: TeamBook, league: re.Pattern[str], within: timedelta) -> list:
    """For each programme, in order: the game its description is about, ``False`` when it
    names teams of some other game, or None when it does not say.

    Args:
        games: the finder's working games (``pair``, ``utc``).
        homes: ``id(game)`` -> its home side, when a listing says.
        within: how far a programme's start may be from its game's.
    """
    programmes = list(programmes)
    out: list = [None] * len(programmes)
    venues: list[tuple[str, dict]] = []

    def near(p: Programme) -> list[dict]:
        return [g for g in games if abs(g["utc"] - p.start) <= within]

    places: list[tuple[int, str]] = []
    for i, p in enumerate(programmes):
        about = norm(p.about)
        named = _named(_plain(about), book) if about else set()
        fits = [g for g in near(p) if g["pair"] <= named]
        if not names_no_game(p.title, league):
            # A show about the league may name the teams it talks about: never its game.
            out[i] = False if len(named) >= 2 and not fits else None
        elif len(fits) == 1:
            out[i] = fits[0]
            venues += [(_plain(m.group("venue")), fits[0]) for m in _AT_RE.finditer(about)]
        elif len(named) >= 2:
            out[i] = False
        elif about:
            places.append((i, about))
    left = []
    for i, about in places:
        m = _FROM_RE.match(about)
        here = [g for g in near(programmes[i]) if _is_at(m.group("city"), g, homes.get(id(g)), book)] if m else []
        if len(here) == 1:
            out[i] = here[0]
            venues.append((_plain(m.group("venue")), here[0]))
        else:
            left.append((i, about, bool(m) and any(
                _is_at(m.group("city"), g, None, book) for g in games)))
    for i, about, somewhere in left:
        text, close = _plain(about), near(programmes[i])
        there = {id(g): g for venue, g in venues if venue in text and any(g is c for c in close)}
        # A team of that city has a game listed, and it is none of these: another game.
        # (A bowl game is played in the city of a team that is not in it.)
        out[i] = next(iter(there.values())) if len(there) == 1 else False if somewhere else None
    return out
