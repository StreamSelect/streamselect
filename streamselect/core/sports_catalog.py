"""The one sports list: sport ▸ league ▸ words, and every rule that reads it.

``streamselect/data/sports_definitions.yaml`` is the only definition of the sports
the app knows (design "One Sports List", 2026-11-27). Everything that asks "what
sport is this?" comes here:

- :func:`is_sports` — whether a live channel belongs in Sports at all;
- :func:`classify` — the sport, league and provenance stored on a channel at
  ingestion (``special_content.update_channel_special_content``);
- :func:`finder_leagues` — the leagues the game finder runs (``games/store.py``);
- :func:`all_words` — the guide's "Sports" content type (``epg_channel_classify``);
- :func:`sport_label` — how a stored ``sport_type`` reads on screen.

Before this module there were five vocabularies (the sports gate, the sport words,
the league words, PPV's own map and the finder's leagues) plus a Python mirror of
two of them, and they disagreed: a league could sit under another sport (UFC
under boxing), and PPV wrote ``'football'`` for American football.

The bundled file is read once per process. There is no user override file: the
leagues a user adds live in their profile (``core/own_leagues.py``) and reach the
game finder through :func:`use_own`. They do not change how channels are sorted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Mapping, Optional

import yaml

#: The bundled definitions (also the home of ``sport_defaults``, core/games/tuning.py).
BUNDLED_DEFINITIONS = Path(__file__).parent.parent / "data" / "sports_definitions.yaml"

#: Stored ``sport_type`` values that are not a sport.
NETWORK = "network"     # a sports channel that carries many sports
SLOT = "slot"           # a numbered event slot: empty, or with nothing naming its sport
UNKNOWN = "unknown"     # a sports listing nothing identified (the catch-all's rows)

#: Stored ``sport_from`` values: where a row's sport came from.
FROM_WORD = "word"                  # a word that says the sport
FROM_LEAGUE = "league"              # a league's name
FROM_LEAGUE_GUESS = "league_guess"  # a shared league name, nothing else naming the sport
FROM_LABEL = "label"                # only the slot's own name ("SOCCER PPV 80"): a guess
FROM_TEAMS = "teams"                # both sides are confirmed teams of one league (games/identify.py)
#: How each ``sport_from`` reads (Library breakdown, "Decided by").
FROM_WORDS = {FROM_WORD: "its name", FROM_LEAGUE: "a league", FROM_LEAGUE_GUESS: "a shared league (guess)",
              FROM_LABEL: "slot name (guess)", FROM_TEAMS: "its teams"}

FINDER_LISTED, FINDER_TRIAL, FINDER_OFF = "listed", "trial", "off"

_KIND_LABELS = {NETWORK: "Many sports", SLOT: "Event slot", UNKNOWN: "Unknown"}
#: The stored kinds, in the order they are listed.
KINDS = tuple(_KIND_LABELS)


def is_kind(sport_type: Optional[str]) -> bool:
    """Whether a stored ``sport_type`` is a kind (network, slot, unknown), not a sport."""
    return sport_type in _KIND_LABELS


@dataclass(frozen=True)
class League:
    """One league of one sport."""

    sport: str
    name: str
    words: tuple[str, ...]
    gates: bool = False
    shared: bool = False
    finder: str = FINDER_OFF
    #: (a team's former name, its name now), from the list's ``renamed:``.
    renamed: tuple[tuple[str, str], ...] = ()
    #: An all-capitals word ("AHL") names the league only where a listing writes it
    #: in capitals, from the list's ``capitals: true``.
    capitals: bool = False
    #: Days in which no team plays twice, from the list's ``rest_days:`` (0: not stated).
    rest_days: int = 0
    #: Whether its clubs are known by the end of their name ("Dallas Stars"), and the
    #: nicknames of two words, from the list's ``nicknames:``.
    nicknamed: bool = False
    long_nicknames: tuple[str, ...] = ()
    #: Words that make the same name another country's league, from ``not_words:``.
    not_words: tuple[str, ...] = ()
    #: Names in its listings the user said are no team (leagues they added only).
    not_teams: tuple[str, ...] = ()
    #: Its teams are schools, which also meet in other leagues (men's, women's, other
    #: sports): two of them never name the league. From the list's ``schools:``: "men's" or
    #: "women's" where the same schools have both, else "yes"; "" for a league of clubs.
    schools: str = ""
    #: What the app shows for it when that is not its name, which is stored and never
    #: changes (``label:``): "NCAA (Women's)" for NCAAW.
    label: str = ""


@dataclass(frozen=True)
class Sport:
    """One sport: the words that say it, and its leagues."""

    key: str
    name: str
    words: tuple[str, ...]
    leagues: tuple[League, ...]


@dataclass(frozen=True)
class SportTag:
    """What :func:`classify` decided for one listing."""

    sport_type: str
    league_name: Optional[str] = None
    sport_from: Optional[str] = None


@dataclass(frozen=True)
class _Entry:
    order: int              # file order, for ties
    sport: str
    league: Optional[League]


class _Matcher:
    """One regex over many words; each word has its own capture group.

    ``word*`` matches at the start of a word, any other word matches whole. The
    guards are on letters and digits, not ``\\b``: several words end in a digit
    ("f1", "ligue 1") or contain spaces and punctuation ("sm-liiga", "b.league").
    """

    def __init__(self, words: list[str]):
        #: token -> the words as written that spell it ("f1*" and "F1" share "f1").
        self.forms: dict[str, list[str]] = {}
        for w in words:
            token = w.rstrip("*").strip().lower()
            if token and w not in self.forms.setdefault(token, []):
                self.forms[token].append(w)
        # Longest first, so at one position the longer word is the one matched. A
        # token written both ways is matched as a stem; whole-word forms are then
        # credited only where the match ends a word.
        self.words = sorted(self.forms, key=lambda t: (-len(t), t))
        alts = []
        for t in self.words:
            stem = any(w.endswith("*") for w in self.forms[t])
            alts.append(f"(?<![a-z0-9])({re.escape(t)})" + ("" if stem else "(?![a-z0-9])"))
        self._re = re.compile("|".join(alts)) if alts else None

    def find(self, text: str) -> list[tuple[str, int]]:
        """Every (word as written in the file, matched length) in *text* (lower case)."""
        if self._re is None or not text:
            return []
        out = []
        for m in self._re.finditer(text):
            end = m.end()
            whole = end == len(text) or not text[end].isalnum()
            out += [(w, end - m.start()) for w in self.forms[self.words[m.lastindex - 1]]
                    if whole or w.endswith("*")]
        return out

    def search(self, text: str) -> bool:
        return bool(self._re and text and self._re.search(text))


@dataclass(frozen=True)
class Catalog:
    """The parsed file and the matchers built from it."""

    sports: tuple[Sport, ...]
    by_word: dict              # word as written -> tuple[_Entry, ...]
    tag: _Matcher              # sport words + league words
    gate: _Matcher             # sport words + gating league words + network words
    network: _Matcher
    labels: tuple[re.Pattern, ...]
    numbered: tuple[re.Pattern, ...]
    empty: _Matcher


def _strs(items) -> tuple[str, ...]:
    return tuple(str(w) for w in (items or ()) if str(w).strip())


def _parse(data: dict) -> Catalog:
    sports: list[Sport] = []
    by_word: dict[str, list[_Entry]] = {}
    tag_words: list[str] = []
    gate_words: list[str] = []
    order = 0
    for key, body in (data.get("sports") or {}).items():
        body = body or {}
        words = _strs(body.get("words"))
        leagues = []
        for name, lb in (body.get("leagues") or {}).items():
            lb = lb or {}
            finder = str(lb.get("finder") or FINDER_OFF)
            if finder not in (FINDER_LISTED, FINDER_TRIAL, FINDER_OFF):
                raise ValueError(f"sports.{key}.leagues.{name}: finder must be listed, trial or off")
            renamed = tuple((str(old), str(new)) for old, new in (lb.get("renamed") or {}).items())
            if any(not old.strip() or not new.strip() for old, new in renamed):
                raise ValueError(f"sports.{key}.leagues.{name}: renamed needs a former and a current name")
            leagues.append(League(key, str(name), _strs(lb.get("words")), bool(lb.get("gates")),
                                  bool(lb.get("shared")), finder, renamed, bool(lb.get("capitals")), int(lb.get("rest_days") or 0),
                                  "nicknames" in lb, tuple(map(str, lb.get("nicknames") or ())), _strs(lb.get("not_words")),
                                  schools=str(lb.get("schools") or ""), label=str(lb.get("label") or "")))
        sports.append(Sport(str(key), str(body.get("name") or key), words, tuple(leagues)))
        for w in words:
            by_word.setdefault(w, []).append(_Entry(order, key, None))
            order += 1
        tag_words += words
        gate_words += words
        for lg in leagues:
            for w in lg.words:
                by_word.setdefault(w, []).append(_Entry(order, key, lg))
                order += 1
            tag_words += lg.words
            if lg.gates:
                gate_words += lg.words
    network_words = list(_strs((data.get("networks") or {}).get("words")))
    slots = data.get("slots") or {}
    return Catalog(
        sports=tuple(sports),
        by_word={w: tuple(e) for w, e in by_word.items()},
        tag=_Matcher(tag_words),
        gate=_Matcher(gate_words + network_words),
        network=_Matcher(network_words),
        labels=tuple(re.compile(p, re.IGNORECASE) for p in _strs(slots.get("labels"))),
        numbered=tuple(re.compile(p, re.IGNORECASE) for p in _strs(slots.get("numbered"))),
        empty=_Matcher(list(_strs(slots.get("empty")))),
    )


@lru_cache(maxsize=1)
def raw() -> dict:
    """The bundled file as read (``sport_defaults`` is read from here too)."""
    with open(BUNDLED_DEFINITIONS) as f:
        return yaml.safe_load(f) or {}


@lru_cache(maxsize=1)
def catalog() -> Catalog:
    """The one list. A missing or broken bundled file is a packaging error and raises."""
    return _parse(raw())


def sports() -> tuple[Sport, ...]:
    return catalog().sports


def built_in_finder_leagues() -> tuple[League, ...]:
    """The app's own leagues the game finder runs (finder: listed or trial), in file order."""
    return tuple(lg for s in sports() for lg in s.leagues if lg.finder != FINDER_OFF)


#: The leagues the user added (``Config.own_leagues``), as this process uses them.
_own: tuple[dict, ...] = ()


def use_own(entries) -> None:
    """Run the finder for the leagues the user added too: at launch, in the finder's own
    process, and whenever they change."""
    global _own
    _own = tuple(dict(e) for e in entries or ())


def own_in_use() -> tuple[dict, ...]:
    return _own


def own_league(entry: Mapping) -> League:
    """An added league as the finder takes it. The reader folds accents, so its words are too."""
    return League(entry["sport"], entry["name"], tuple(w if w.isascii() else norm_word(w) for w in entry["words"]),
                  finder=FINDER_LISTED, renamed=tuple((a, b) for a, b in entry.get("renamed", ())),
                  not_teams=tuple(entry.get("not_teams", ())))


def norm_word(word: str) -> str:
    from streamselect.core.games.listing_text import norm

    return norm(word)


def same_league(a: League, b: League) -> bool:
    """Whether two entries are one league: one sport, and the same name or a shared word."""
    return a.sport == b.sport and (a.name.casefold() == b.name.casefold()
                                   or bool({w.casefold() for w in a.words} & {w.casefold() for w in b.words}))


def finder_leagues() -> tuple[League, ...]:
    """The leagues the game finder runs: the app's, then those the user added. One they
    added stands in for the app's own version of it."""
    mine = tuple(own_league(e) for e in _own)
    return tuple(lg for lg in built_in_finder_leagues() if not any(same_league(m, lg) for m in mine)) + mine


_VOWELS = frozenset("aeiouy")


@lru_cache(maxsize=4096)
def team_name(team: str) -> str:
    """How a stored team name reads. The game finder reads names in capitals, so they are
    stored "Bodens Hf", "Tps"; initials get their capitals back: a word of up to four
    letters without a vowel, or one in the list's ``team_words``. Shown only: alerts and
    a game's own key use the stored name."""
    words = raw().get("team_words") or {}
    initials, plain = ({str(w).lower() for w in words.get(k) or ()} for k in ("initials", "plain"))

    def read(word: str) -> str:
        low = word.lower()
        if low in plain:
            return word
        return word.upper() if low in initials or (len(low) <= 4 and low.isalpha() and not _VOWELS & set(low)) else word
    return " ".join(read(w) for w in team.split())


def short_team(sport: str, league: str, team: str) -> str:
    """*team* as short as its league's fans say it: "Stars", "Maple Leafs". The whole name
    in a league whose clubs have no nickname."""
    lg = next((lg for lg in finder_leagues() if (lg.sport, lg.name) == (sport, league)), None)
    if lg is None or not lg.nicknamed:
        return team
    return next((n for n in lg.long_nicknames if team.endswith(n)), team.split()[-1] if team.split() else team)


def all_words() -> tuple[str, ...]:
    """Every sport and league word, lower case, without the ``*`` marker."""
    return tuple(w.rstrip("*").strip().lower() for w in catalog().tag.words)


def sport_label(sport_type: Optional[str]) -> str:
    """How a stored ``sport_type`` reads: the sport's name, or the kind's."""
    if not sport_type:
        return ""
    if sport_type in _KIND_LABELS:
        return _KIND_LABELS[sport_type]
    for s in sports():
        if s.key == sport_type:
            return s.name
    return str(sport_type).replace("_", " ").strip().title()


def league_label(sport: str, league: str) -> str:
    """How a league or tournament reads beside its sport: "NCAA (Women's)". One the list
    doesn't have reads as it is written."""
    return _league_labels().get((sport, league), league)


def league_with_sport(sport: str, league: str) -> str:
    """How it reads on its own, in an alert say: with its sport unless just one sport has
    that name, or the name says it: "NHL", "NCAA (Women's) hockey", "Spengler Cup hockey".
    Schools play every sport, so theirs always has it: "NCAA football"."""
    label = league_label(sport, league)
    if sum(text == label for text in _league_labels().values()) == 1 and not of_schools(sport, league):
        return label
    word = sport_label(sport).split()[-1].lower() if sport else ""
    return label if word in label.lower() else f"{label} {word}"


def place_words(sport: str, league: str) -> str:
    """Where a game is played, for one line that names it alone, or what is not known of it."""
    if league:
        return league_with_sport(sport, league)
    return f"{sport_label(sport).lower()}, league not known" if sport else "sport not listed"


def of_schools(sport: str, league: str) -> bool:
    """Whether a league's teams are schools, which have a team of the same name in others."""
    return any(lg.schools for s in sports() if s.key == sport for lg in s.leagues if lg.name == league)


@lru_cache(maxsize=1)
def _league_labels() -> dict[tuple[str, str], str]:
    return {(lg.sport, lg.name): lg.label or lg.name for s in sports() for lg in s.leagues}


def is_sports(name: str, category: str = "") -> bool:
    """Whether a live channel's name or category says Sports: a sport word, a
    gating league word or a network word."""
    gate = catalog().gate
    return gate.search((name or "").lower()) or gate.search(_category(category))


def _category(category: Optional[str]) -> str:
    return (category or "").lstrip("#").strip().lower()


def split_slot_label(name: str) -> tuple[str, str]:
    """(the name without its slot label parts, the label parts) — split on "|"."""
    labels = catalog().labels
    kept, dropped = [], []
    for part in (name or "").split("|"):
        (dropped if part.strip() and any(p.search(part.strip()) for p in labels) else kept).append(part)
    return "|".join(kept), "|".join(dropped)


def _tier(e: _Entry) -> int:
    """A league's name is more specific than a sport word ("Football: NFL
    Gameday" is American football; "Oakland Athletics" on an MLB channel is
    baseball), and a shared league name is the weakest evidence of all."""
    if e.league is None:
        return 1
    return 2 if e.league.shared else 0


def _best(matches: list[tuple[str, int]], by_word: dict) -> list[tuple[int, int, int, _Entry]]:
    """Every entry matched, as (tier, -length, order, entry), best first."""
    out = [(_tier(e), -length, e.order, e) for word, length in matches for e in by_word.get(word, ())]
    return sorted(out, key=lambda t: t[:3])


def _decide(ranked) -> Optional[SportTag]:
    if not ranked:
        return None
    e = ranked[0][3]
    sport = e.sport
    source = FROM_WORD if e.league is None else (FROM_LEAGUE_GUESS if e.league.shared else FROM_LEAGUE)
    league = next((x.league.name for *_k, x in ranked if x.league is not None and x.sport == sport), None)
    return SportTag(sport, league, source)


def _of_group(tag: Optional[SportTag], event: bool) -> Optional[SportTag]:
    """What a group's name says about its listing: for an event, only a league."""
    return tag if tag is None or not event or tag.sport_from == FROM_LEAGUE else None


def classify(name: str, category: str = "", names_a_matchup: bool = False, event: bool = False) -> SportTag:
    """The sport, league and provenance of one sports listing.

    The rules, in order (design "One Sports List", OL-Q4–Q10):

    1. A slot's own name ("US: SOCCER PPV 80") is set aside: the rest of the
       name and the category decide.
    2. The name decides; the category only when the name names no sport.
    3. A league's name beats a sport word, a sport word beats a shared league
       name ("Premier League", stored as a guess); within each, the longest
       word wins and ties go to the sport listed first. A league word names
       its own sport.
    4. The league is the best league word OF THAT SPORT; a league of another
       sport is never stored under it.
    5. Nothing named a sport: the slot's own name may, as a guess.
    6. Still nothing: a slot (empty, numbered, or a slot label with no event
       named), a network channel (a network word in the name or category), or
       unknown. A
       listing that names a matchup is unknown, never a network or a slot: it
       is a game nothing identified.

    An *event* (a slot that shows whatever is on) takes nothing from its group's or
    slot's name but a league: "SOCCER PPV" slots also carry basketball and ski
    jumping (owner, 2026-12-31), while "NCAAB PACKAGE" is that league's own. Nor does
    its slot's name make a named event an empty slot.
    """
    cat = catalog()
    text, label = split_slot_label(name or "")
    # The listing's own name first; its collection only when the name names no
    # sport ("FOOTBALL PPV" collections carry NFL, handball and F1).
    tag = (_decide(_best(cat.tag.find(text.lower()), cat.by_word))
           or _of_group(_decide(_best(cat.tag.find(_category(category)), cat.by_word)), event))
    if tag is not None:
        return tag
    guess = None if event else _decide(_best(cat.tag.find(label.lower()), cat.by_word))
    if guess is not None:
        return SportTag(guess.sport_type, guess.league_name, FROM_LABEL)

    if names_a_matchup:
        return SportTag(UNKNOWN)
    lower = (name or "").lower()
    if ((label and not event) or cat.empty.search(lower)
            or any(p.search((name or "").strip()) for p in cat.numbered)):
        return SportTag(SLOT)
    if cat.network.search(text.lower()) or cat.network.search(_category(category)):
        return SportTag(NETWORK)
    return SportTag(UNKNOWN)
