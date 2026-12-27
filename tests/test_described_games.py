"""Games a guide titles alike and tells apart only in the description (2026-12-27).

Every title and description shape here was seen on a real source.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from streamselect.core.database import EpgProgramDB
from streamselect.core.games.described import names_no_game, unlisted_title
from streamselect.core.games.finder import GUIDE, ListingIn, SportSettings, find_games, learn_teams
from streamselect.core.games.listing_text import league_matcher
from streamselect.core.games.models import GameBroadcastDB, GameDB
from streamselect.core.games.store import refresh_games, sport_settings
from streamselect.data.games_broadcasts import load_broadcasts, load_unlisted
from tests.library_builder import seed

NOW = datetime(2026, 12, 27, 3, 0)
ONE = datetime(2026, 12, 27, 18, 0)                       # 1 PM US Eastern
LATE = datetime(2026, 12, 27, 21, 25)
NFL = SportSettings("american_football", "NFL", ("NFL", "National Football League"), rest=timedelta(days=3))
NAMELESS = "NFL football, game not listed"

GAMES = [("Panthers at Steelers", ONE), ("Browns at Ravens", ONE), ("Buccaneers at Falcons", ONE),
         ("49ers at Chiefs", LATE)]


def _guide(cid, title, start, about=""):
    return ListingIn(GUIDE, f"CHANNEL {cid}", title, cid, start, guide_stop_utc=start + timedelta(hours=3), about=about)


def _listings():
    """Four games, each named by two packages, and the league's local stations."""
    out = [ListingIn("p1", f"PACKAGE {n}", f"NFL | {i} {game} | {when:%d-%m-%Y} | {when:%H:%M} (GMT)", f"{n}{i}")
           for n in "ab" for i, (game, when) in enumerate(GAMES)]
    stations = ("STEELERS PITTSBURGH PA", "RAVENS BALTIMORE MD", "FALCONS ATLANTA GA", "CHIEFS KANSAS CITY MO",
                "PANTHERS CHARLOTTE NC", "BROWNS CLEVELAND OH")
    return out + [ListingIn("p1", "STATIONS", f"NFL TEAMS| CBS {s}", s) for s in stations]


def _where(*guide, settings=NFL):
    """guide channel -> the game it was put with; and the broadcasts left over."""
    left: list = []
    games = find_games([*_listings(), *guide], settings, NOW, broadcasts=left)[0]
    return {f.channel_id: g for g in games for f in g.feeds if f.from_guide}, left, games


@pytest.mark.parametrize("about,home", [
    ("The Baltimore Ravens host the Cleveland Browns in NFL play at M&T Bank Stadium.", "Ravens"),
    ("The Pittsburgh Steelers host the Carolina Panthers at Acrisure Stadium.", "Steelers"),
    ("From Acrisure Stadium in Pittsburgh.", "Steelers"),
    ("From Mercedes-Benz Stadium in Atlanta.", "Falcons")])
def test_a_programme_joins_the_game_its_description_is_about(about, home):
    found, left, _ = _where(_guide("g", "Live: NFL Football", ONE, about))
    assert found["g"].home == home and left == []


def test_a_stadium_one_guide_ties_to_a_game_places_a_description_in_another_language():
    found, _, _ = _where(_guide("g", "Live: NFL Football", ONE, "The Steelers host the Panthers at Acrisure Stadium."),
                         _guide("f", "Live: Football NFL", ONE, "En provenance de l'Acrisure Stadium, à Pittsburgh."))
    assert found["f"].home == "Steelers"


def test_a_programme_that_says_neither_is_left_for_the_catch_all():
    about = "Football action from around the National Football League."
    found, left, _ = _where(_guide("g", "Live: NFL Football", ONE, about), _guide("s", "Live: The NFL Today", ONE))
    assert found == {} and {b.channel_id: b.unlisted for b in left} == {"g": True, "s": False}


def test_a_programme_about_other_teams_does_not_join_the_only_game_on():
    found, left, _ = _where(_guide("g", "Live: NFL Football", LATE, "The Steelers host the Browns."),
                            _guide("p", "Live: NFL Football", LATE, "From M&T Bank Stadium in Baltimore."),
                            _guide("n", "Live: NFL Football", LATE, "From a stadium in London."))
    assert set(found) == {"n"}, "no team is from London: the one game then is played there"
    assert {b.channel_id for b in left} == {"g", "p"}


def test_a_padded_start_is_put_right_by_the_programmes_but_never_moved_far():
    padded = [ListingIn("p2", f"PADDED {n}", f"NFL | 49ers vs Chiefs | 27-12-2026 | {t} (GMT)", f"x{n}")
              for n, t in enumerate(("21:57", "22:17", "22:25"))]
    told = [_guide("g", "Live: NFL Football", datetime(2026, 12, 27, 21, 20), "The Chiefs host the 49ers.")]
    assert [g.start_utc for g in _where(*padded, *told)[2] if g.home == "Chiefs"] == [LATE]
    early = [_guide("g", "Live: NFL Football", datetime(2026, 12, 27, 20, 0), "The Chiefs host the 49ers.")]
    assert [g.start_utc for g in _where(*early)[2] if g.home == "Chiefs"] == [LATE]


def test_the_leagues_own_name_tbc_and_a_podcast_are_not_teams():
    titles = ["TBC - NFL -National Football League  - 2026/27",
              "Cleveland Browns at Baltimore Ravens - NFL -National Football League  - 2026/27",
              "TV 2 NFL Podcast: Overtime - historien om"]
    listings = [*_listings(), *(_guide(str(i), t, ONE) for i, t in enumerate(titles))]
    words = {w for team in learn_teams(listings, NFL).teams for w in team}
    assert not words & {"TBC", "LEAGUE", "OVERTIME", "HISTORIEN"}
    _, left, games = _where(*(_guide(str(i), t, ONE) for i, t in enumerate(titles)))
    assert len({frozenset((g.team_a, g.team_b)) for g in games}) == len(GAMES)
    assert [b.unlisted for b in left if b.channel_id == "0"] == [True], "a game the guide has yet to name"


def test_a_side_that_is_only_a_city_is_that_citys_team():
    _, _, games = _where(_guide("g", "NFL: Pittsburgh – Carolina", ONE))
    assert not any("Pittsburgh" in (g.team_a, g.team_b) for g in games)


def test_only_a_title_with_nothing_but_league_and_sport_is_a_nameless_game():
    lg = league_matcher(NFL.words)
    assert all(names_no_game(t, lg) for t in ("LIVE: NFL FOOTBALL", "NFL FOOTBALL", "TBC - NFL - 2026/27"))
    assert not any(names_no_game(t, lg) for t in ("NFL LIVE", "LIVE: FOX NFL SUNDAY", "LIVE: NFL PREGAME"))
    assert unlisted_title("american_football", "NFL") == NAMELESS
    assert unlisted_title("basketball", "NBA") == "NBA basketball, game not listed"


# ── stored, and in the Sports view ─────────────────────────────────────────

@pytest.fixture
def library(db):
    with seed(db) as lib:
        lib.source()
        for x in _listings():
            lib.channel(x.name, media_type="live", category=x.collection)
        for cid, title, about in (("one", "Live: NFL Football", "Football action from around the league."),
                                  ("two", "NFL TBC", ""), ("three", "Live: NFL Football", "The Ravens host the Browns.")):
            channel = lib.channel(cid, media_type="live")
            lib.session.add(EpgProgramDB(provider_id="p", channel_epg_id=cid, channel_db_id=channel.id, title=title,
                                         description=about, start_time=ONE, stop_time=ONE + timedelta(hours=3)))
    refresh_games(db, NOW)
    return db


def test_the_catch_all_is_one_entry_per_start_time_and_never_a_game(library):
    with library.session_scope(commit=False) as s:
        assert not any("listed" in t for g in s.query(GameDB) for t in (g.team_a, g.team_b))
        assert {b.title for b in s.query(GameBroadcastDB)} == {NAMELESS}
        sports = sport_settings()
        (ahead,) = load_unlisted(s, sports, set(), NOW)
        assert sorted(c.name for c in ahead.channels) == ["one", "two"] and ahead.start_utc == ONE
        assert load_broadcasts(s, sports, set(), NOW) == [], "not on yet"
        assert load_unlisted(s, sports, set(), ONE) == []
        assert [b.title for b in load_broadcasts(s, sports, set(), ONE)] == [NAMELESS]
        assert load_unlisted(s, sports, {"p"}, NOW) == [], "a source switched off"


def test_the_catch_all_is_drawn_below_the_games_of_its_time_with_no_bell(library, qapp, owned_widgets):
    from PyQt6.QtCore import QPoint
    from PyQt6.QtWidgets import QLabel

    from streamselect.gui.game_card import AlertBell
    from tests.test_other_broadcasts import _view

    view, _cfg = _view(library, qapp, owned_widgets, NOW)
    rows = [w for w in view.findChildren(QLabel) if getattr(w, "unlisted", None)]
    assert [w.text() for w in rows] == [f"{NAMELESS} · 2 channels"]
    (row,) = rows
    assert "one" in row.toolTip()

    def top(w):
        return w.mapTo(view, QPoint(0, 0)).y()
    games = {r.game.start_utc: [] for r in view.rows}
    for r in view.rows:
        games[r.game.start_utc].append(top(r))
    assert max(games[ONE]) < top(row) < min(games[LATE])
    assert row.parent().findChildren(AlertBell) == []
    left = {r.mapTo(view, QPoint(0, 0)).x() for r in view.rows if r.game.start_utc == ONE}
    assert abs(min(left) - row.mapTo(view, QPoint(0, 0)).x()) <= 8, "lined up with the games' names"
