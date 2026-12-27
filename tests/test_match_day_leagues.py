"""The Premier League, the EFL and the SHL in the game finder (trial, 2026-12-26).

Listing shapes seen on real sources that match day; collection names are neutral.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from streamselect.core.games.finder import ListingIn, find_games
from streamselect.core.games.listing_text import clean_side, league_matcher
from streamselect.core.games.store import enabled_leagues
from streamselect.core.sports_catalog import classify

NOW = datetime(2026, 12, 26, 12, 0)
LEAGUES = {s.league: s for s in enabled_leagues()}


def _find(league: str, *names: str):
    listings = [ListingIn("s1", f"PPV {i}", name, f"c{i}") for i, name in enumerate(names)]
    return {frozenset((g.team_a, g.team_b)) for g in find_games(listings, LEAGUES[league], NOW, None, ())[0]}


def test_another_countrys_premier_league_is_not_the_premier_league():
    found = _find("Premier League",
                  "PREMIER LEAGUE HULL - LIVERPOOL | Sat 26 Dec 18:00 CET",
                  "Bhantal FC vs. Ports Authority FC | Premier League - Sierra Leone | Sat 26 Dec 18:00 CET",
                  "Egyptian Premier League: Al Ahly vs Zamalek | Sat 26 Dec 18:00 CET")
    assert found == {frozenset(("Hull", "Liverpool"))}


def test_the_leagues_whole_name_stays_out_of_the_teams():
    assert _find("Premier League", "Everton vs Tottenham Hotspur English Premier League | Sat 26 Dec 18:00 CET") == {
        frozenset(("Everton", "Tottenham Hotspur"))}


def test_an_efl_match_keeps_the_west_in_west_ham():
    assert _find("EFL", "EFL CHAMPIONSHIP: WEST HAM - NORWICH | Sat 26 Dec 15:52 CET") == {
        frozenset(("West Ham", "Norwich"))}


@pytest.mark.parametrize("side, words", [
    ("WEST VIRGINIA", ("WEST", "VIRGINIA")), ("WEST HAM", ("WEST", "HAM")),
    ("PORTO 17:55 WEST", ("PORTO",)), ("PORTO 17:55 WEST SAT", ("PORTO",))])
def test_west_is_a_time_zone_only_after_the_name(side, words):
    assert clean_side(side, league_matcher(("EFL",))) == words


def test_the_junior_package_is_hockey_but_not_the_shl():
    junior = "AVESTA BK VS BJÖRBO IF | Sun 27 Dec 14:25 CET"
    assert not _find("SHL", junior)
    tag = classify(junior, "SVENSK HOCKEY PPV")
    assert (tag.sport_type, tag.league_name) == ("hockey", None)
    assert _find("SHL", "HV71 - RÖGLE SHL | Sat 26 Dec 17:45 CET") == {frozenset(("Hv", "Rogle"))}
