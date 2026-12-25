"""The A-League and the Big Bash in the game finder (trial, 2026-12-25).

Listing shapes seen on a real source; channel names are neutral.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from streamselect.core.games.finder import GUIDE, ListingIn, find_games
from streamselect.core.games.listing_text import RECAP_RE, clean_side, league_matcher
from streamselect.core.games.store import enabled_leagues

NOW = datetime(2026, 12, 25, 20, 0)
LEAGUES = {s.league: s for s in enabled_leagues()}


def _guide(title: str, start: datetime, cid: str = "g1") -> ListingIn:
    return ListingIn(GUIDE, f"CHANNEL {cid}", title, cid, start, guide_stop_utc=start + timedelta(hours=3))


def _find(league: str, *listings):
    return [g for g in find_games(list(listings), LEAGUES[league], NOW, None, ())[0] if g.level < 3]


def test_both_leagues_run_with_their_own_sports_game_length():
    assert LEAGUES["A-League"].sport == "soccer" and LEAGUES["Big Bash"].sport == "cricket"
    assert LEAGUES["A-League"].usual_length < LEAGUES["Big Bash"].usual_length


def test_a_dot_between_two_words_separates_them():
    none = league_matcher(("BBL",))
    assert clean_side("SYDNEY.S", none) == ("SYDNEY", "S")
    assert clean_side("ST.LOUIS BLUES", none) == ("STLOUIS", "BLUES"), "as before"
    assert clean_side("N.Y. RANGERS", none) == ("NY", "RANGERS"), "as before"


def test_a_big_bash_match_is_found_under_its_teams_names():
    start = datetime(2026, 12, 26, 7, 0)
    games = _find("Big Bash", _guide("Live BBL Sydney.S v Brisbane.H", start))
    assert [({g.team_a, g.team_b}, g.start_utc) for g in games] == [({"Sydney S", "Brisbane H"}, start)]


def test_shortened_highlights_are_not_a_game():
    assert RECAP_RE.search("BBL MELBOURNE.R V HOBART.H HLTS")
    assert not _find("Big Bash", _guide("BBL Melbourne.R v Hobart.H Hlts", datetime(2026, 12, 26, 2, 0)))


def test_an_a_league_match_is_found():
    start = datetime(2026, 12, 26, 8, 35)
    games = _find("A-League", _guide("LIVE Western Sydney Wanderers - Newcastle United Jets, A-League", start))
    assert [(g.team_a, g.team_b, g.start_utc) for g in games] == [
        ("Newcastle United Jets", "Western Sydney Wanderers", start)]
