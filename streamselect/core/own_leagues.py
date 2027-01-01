"""Leagues the user added to Sports (design "Sports additions", 2026-12-26).

Kept in the profile (``Config.own_leagues``) as plain dicts, and handed to
``sports_catalog.use_own``; from there the game finder runs them like the app's own,
with the same "less certain" rule (SX-Q10). One entry::

    {"sport": "hockey", "name": "ECHL", "words": ["ECHL"],
     "renamed": [["Hudson", "Hudson Valley"]], "not_teams": ["Tonight"], "kept": "ECHL"}

``renamed`` and ``not_teams`` are the user's corrections of the teams found. ``kept`` is
the app's own league they chose to keep theirs over (SX-Q11), so they are asked once.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Mapping, Optional

from streamselect.core import sports_catalog
from streamselect.core.games.finder import find_games, learn_teams
from streamselect.core.games.listing_text import norm
from streamselect.core.games.store import known_clocks, league_settings
from streamselect.core.games.teams import team_display


@dataclass(frozen=True)
class Found:
    """What the finder makes of a league before it is added."""

    games: int
    certain: int                                    # listed by more than one collection
    examples: tuple[tuple[str, str, datetime, int], ...]   # team, team, start (UTC), channels
    teams: tuple[str, ...]


def words_of(text: str) -> list[str]:
    """The words typed, separated by commas; each once."""
    return list({w.casefold(): w for w in (" ".join(p.split()) for p in text.split(",")) if w}.values())


def problem(entry: Mapping, others: list) -> str:
    """Why *entry* cannot be added, in words, or "". *others*: the leagues already added."""
    name = entry["name"]
    if not name:
        return "Give it a name."
    if "/" in name or ":" in name:
        return "The name of a league or tournament cannot have a slash or a colon in it."
    if not entry["words"]:
        return "Type at least one word your channel lists use for it."
    if any(len(norm(w).strip()) < 2 for w in entry["words"]):
        return "Each word needs at least two letters."
    mine = sports_catalog.own_league(entry)
    for lg in [*(sports_catalog.own_league(o) for o in others), *sports_catalog.built_in_finder_leagues()]:
        if sports_catalog.same_league(mine, lg) and lg.name != entry.get("kept"):
            return f"Sports already has this league, as {lg.name}."
    return ""


def preview(data, entry: Mapping, now: datetime, overrides: Optional[Mapping], examples: int) -> Found:
    """Run the finder for *entry* on the library as it is, storing nothing."""
    settings = league_settings(sports_catalog.own_league(entry), overrides)
    memories, plays, _named, _stored = data.games.start((), now, 0)
    listings = data.games.listings([settings], now).of(settings)
    book = learn_teams(listings, settings)
    games, _memory, _clocks = find_games(listings, settings, now, None, known_clocks(memories), plays, book)
    games = [g for g in games if g.level <= 2 and not g.replay]
    # What is on or to come first, the certain ones before the rest.
    shown = sorted(games, key=lambda g: (g.start_utc + settings.usual_length < now, g.level, g.start_utc))[:examples]
    return Found(len(games), sum(g.level == 1 for g in games),
                 tuple((g.team_a, g.team_b, g.start_utc, len({f.channel_id for f in g.feeds})) for g in shown),
                 tuple(sorted(team_display(t) for t in book.teams)))


# ── correcting its teams ────────────────────────────────────────────────────

def rename_team(entry: dict, old: str, new: str) -> None:
    """Read *old* as *new*: a better name, or another team it is a spelling of."""
    new = team_display(tuple(norm(new).split()))
    if not new or norm(old) == norm(new):
        return
    # A pair always ends at a team's present name, so an earlier correction follows this one.
    pairs = {a: (new if norm(b) == norm(old) else b) for a, b in entry.get("renamed", [])}
    pairs[old] = new
    entry["renamed"] = [[a, b] for a, b in pairs.items() if norm(a) != norm(b) and norm(a) != norm(new)]


def not_a_team(entry: dict, name: str) -> None:
    entry["not_teams"] = [*(t for t in entry.get("not_teams", []) if t != name), name]


def corrections(entry: Mapping) -> list[tuple[str, str]]:
    """``(name in the listings, what it is read as)``; "" where it is not a team."""
    return [(a, b) for a, b in entry.get("renamed", [])] + [(t, "") for t in entry.get("not_teams", [])]


def undo_correction(entry: dict, name: str) -> None:
    entry["renamed"] = [p for p in entry.get("renamed", []) if p[0] != name]
    entry["not_teams"] = [t for t in entry.get("not_teams", []) if t != name]


# ── when the app ships one of them ──────────────────────────────────────────

def now_built_in(entries: list) -> list[tuple[dict, sports_catalog.League]]:
    """The added leagues the app now has itself, not yet asked about."""
    out = []
    for entry in entries:
        mine = sports_catalog.own_league(entry)
        theirs = next((lg for lg in sports_catalog.built_in_finder_leagues()
                       if sports_catalog.same_league(mine, lg)), None)
        if theirs is not None and entry.get("kept") != theirs.name:
            out.append((entry, theirs))
    return out


def key_of(entry: Mapping) -> str:
    """The league's finder key, "hockey/ECHL"."""
    return f"{entry['sport']}/{entry['name']}"
