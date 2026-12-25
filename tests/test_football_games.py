"""Football in the game finder: a weekly league, listed days ahead (2026-12-25).

Every listing shape here was seen on a real source; collection names are neutral.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from streamselect.core import sports_catalog as sc
from streamselect.core.games.finder import GUIDE, Clock, ListingIn, SportSettings, find_games, learn_teams
from streamselect.core.games.listing_text import find_date, league_matcher, matchups
from streamselect.core.games.store import enabled_leagues, sport_settings

NOW = datetime(2026, 12, 25, 19, 25)            # Friday, 2:25 PM US Eastern
NFL = SportSettings("american_football", "NFL", ("NFL",), rest=timedelta(days=3))
EASTERN = Clock("p1", "US| PACKAGE", -300, 5, 5)


def _package(name: str, cid: str) -> ListingIn:
    return ListingIn("p1", "US| PACKAGE", name, cid)


def _guide(title: str, start: datetime, cid: str = "g1") -> ListingIn:
    return ListingIn(GUIDE, f"CHANNEL {cid}", title, cid, start, guide_stop_utc=start + timedelta(hours=3))


def _find(listings, settings=NFL, known=(EASTERN,)):
    return find_games(listings, settings, NOW, None, known)[0]


def test_a_month_and_day_before_an_am_pm_time_is_the_date():
    assert find_date("NFL | 03 - 12/26 4:30PM BILLS AT BRONCOS", NOW) == datetime(2026, 12, 26)
    assert find_date("NEWS 24/7 PM SHOW", NOW) is None
    assert find_date("SCORE 12/26 BILLS", NOW) is None, "no clock after it: not a date"


def test_a_dated_listing_is_placed_and_a_dateless_one_is_not_taken_for_today():
    """The package lists the whole week: "1pm Buccaneers at Falcons" on a Friday is Sunday's."""
    games = _find([_package("NFL | 05 - 12/26 4:30pm Bengals at Colts", "a"),
                   _package("NFL | 07 - 1pm Buccaneers at Falcons", "b")])
    assert [(g.team_a, g.team_b, g.start_utc) for g in games] == [
        ("Bengals", "Colts", datetime(2026, 12, 26, 21, 30))]


def test_a_dateless_listing_takes_the_day_another_listing_of_the_pair_states():
    games = _find([_package("NFL | 08 - 1pm Chargers at Dolphins", "a"),
                   ListingIn("p1", "US| EVENTS", "NFL: Chargers vs Dolphins | 27 Dec 1:00 PM ET", "b")])
    assert [(g.start_utc, g.collections) for g in games] == [(datetime(2026, 12, 27, 18, 0), 2)]


def test_a_league_that_states_no_rest_still_reads_a_dateless_time_as_today():
    nhl = SportSettings("hockey", "NHL", ("NHL",))
    games = _find([_package("NHL | 09 - 8pm Lightning @ Wild", "a")], nhl)
    assert [g.start_utc for g in games] == [datetime(2026, 12, 26, 1, 0)]


def test_last_weeks_game_on_the_guide_is_a_replay_when_its_team_plays_now():
    games = _find([_package("NFL | 03 - 12/25 4:30pm Bills at Broncos", "a"),
                   _guide("NFL: Raiders - Broncos", datetime(2026, 12, 25, 17, 5))])
    by_pair = {(g.team_a, g.team_b): (g.level, g.replay) for g in games}
    assert by_pair == {("Bills", "Broncos"): (2, False), ("Broncos", "Raiders"): (3, True)}


def test_a_highlights_programme_is_not_a_game():
    assert _find([_guide("NFL 49ers @ Chargers Highlights", datetime(2026, 12, 26, 6, 0))]) == []


def test_week_and_broadcast_words_and_bowl_names_are_not_team_names():
    lg = league_matcher(["NFL", "NCAA FOOTBALL"])
    assert matchups("NFL FOOTBALL: 2026 WEEK 16 GREEN BAY PACKERS VS. CHICAGO BEARS", lg) == [
        (("GREEN", "BAY", "PACKERS"), ("CHICAGO", "BEARS"))]
    assert matchups("NFL | 15 - SNF 8:20PM JAGUARS AT COWBOYS", lg) == [(("JAGUARS",), ("COWBOYS",))]
    assert matchups("LIVE NFL RAMS @ SEAHAWKS", lg) == [(("RAMS",), ("SEAHAWKS",))]
    assert matchups("NCAA FOOTBALL: FENWAY BOWL _ JAMES MADISON VS. PITTSBURGH", lg) == [
        (("JAMES", "MADISON"), ("PITTSBURGH",))]


def test_a_local_stations_name_is_not_a_teams_longer_name():
    """"CBS BRONCOS DENVER CO" is a Denver station; "CALGARY FLAMES" is a longer name."""
    teams = ["BRONCOS DENVER CO", "COLTS INDIANAPOLIS IN", "BENGALS CINCINNATI OH", "BILLS BUFFALO NY",
             "TITANS NASHVILLE TN"]
    listings = [_package(f"NFL TEAMS| CBS {t}", str(i)) for i, t in enumerate(teams)]
    listings += [_package("NFL TEAMS| CHICAGO BEARS", "n"),
                 _package("NFL | 1 - 12/25 4:30pm Bills at Broncos", "x"),
                 _package("NFL | 2 - 12/26 4:30pm Bengals at Colts", "y"),
                 _package("NFL | 3 - 12/26 8pm Titans at Bears", "z")]
    assert set(learn_teams(listings, NFL).teams) == {
        ("BRONCOS",), ("COLTS",), ("BENGALS",), ("BILLS",), ("TITANS",), ("CHICAGO", "BEARS")}


def test_one_game_of_its_own_and_agreeing_siblings_make_a_collections_clock():
    listings = [_package("NFL | 04 - 12/25 8:15pm Rams at Seahawks", "a"),
                _guide("Live NFL Rams @ Seahawks", datetime(2026, 12, 26, 1, 15)),
                _package("NFL | 05 - 12/26 4:30pm Bengals at Colts", "b")]

    def starts(*offsets):
        known = tuple(Clock("p1", f"US| SIBLING {i}", o, 5, 5) for i, o in enumerate(offsets))
        return {g.team_a: g.start_utc for g in _find(listings, known=known)}

    assert starts(-300, -270)["Bengals"] == datetime(2026, 12, 26, 21, 30), "its own offset, not a sibling's"
    assert "Bengals" not in starts(-300, -480), "a sibling on another clock: nothing is guessed"


def test_football_runs_on_trial_with_its_own_lengths():
    leagues = {lg.league: lg for lg in enabled_leagues() if lg.sport == "american_football"}
    assert set(leagues) == {"NFL", "NCAAF"}
    assert all(lg.rest >= timedelta(days=1) for lg in leagues.values())
    assert all(not lg.rest for lg in enabled_leagues() if lg.sport in ("hockey", "basketball"))
    sports = sport_settings()
    assert sports["american_football"].usual_length > sports["hockey"].usual_length


def test_college_football_is_american_football_not_soccer():
    tag = sc.classify("College Football: Illinois vs. North Carolina", "US| EVENTS")
    assert (tag.sport_type, tag.league_name) == ("american_football", "NCAAF")
