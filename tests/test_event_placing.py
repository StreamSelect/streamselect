"""Sorting the Sports view's "Everything else" (owner, 2026-12-31).

Unsure beats confidently wrong, and a label never makes an event disappear. The rules run
on plain rows; the page is the real SportsView on a real file database.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QLabel, QPushButton

from streamselect.core import sports_catalog as sc
from streamselect.core.games.models import SportTeamDB
from streamselect.core.special_content import update_channel_special_content
from streamselect.data.event_placing import ELSEWHERE, NOWHERE, Row, by_line, games_named, home_of, place, shows_several
from streamselect.data.games_broadcasts import BroadcastChannel
from streamselect.data.games_identify import LeagueTeams
from tests.conftest import inline_run_data
from tests.library_builder import seed

NOW = datetime(2026, 12, 31, 19, 30)
START = datetime(2026, 12, 31, 19, 0)
WITHIN = timedelta(minutes=15)
SCHOOLS = ["Cleveland State", "Green Bay", "Michigan", "Nebraska"]
MEN = LeagueTeams("basketball/NCAAB", SCHOOLS[:2], (), schools="men's")
WOMEN = LeagueTeams("basketball/NCAAW", SCHOOLS[:2], (), schools="women's")
COLLEGE_FOOTBALL = LeagueTeams("american_football/NCAAF", SCHOOLS[2:], (), schools="yes")
NHL = LeagueTeams("hockey/NHL", ["Boston Bruins", "Dallas Stars"], ())
NBA = LeagueTeams("basketball/NBA", ["Boston Bruins", "Dallas Stars"], ())
SECTIONS = {"basketball", "hockey", "american_football"}


def _row(title, *, minutes=0, sport="unknown", league="", by="", cid="c", name=""):
    return Row(BroadcastChannel(cid, "US", "ESPN+", name or title, "G"), title, "ESPN+",
               START + timedelta(minutes=minutes), None, sport, league, by)


def _one(*rows, books=()):
    events = place(rows, list(books), WITHIN)
    assert len(events) == 1
    return events[0]


# ── the evidence, strongest first ────────────────────────────────────────


def test_one_listing_saying_the_sport_speaks_for_the_game():
    e = _one(_row("Cleveland State vs. Green Bay"), _row("CLEVELAND STATE vs GREEN BAY", minutes=1),
             _row("Basketball: Cleveland State vs Green Bay", sport="basketball", by=sc.FROM_WORD),
             books=[MEN, WOMEN])
    assert (e.sport, e.league, e.likely, len(e.channels)) == ("basketball", "", False, 3)
    assert e.label == "Basketball · men's or women's?"
    assert "1 of its 3 listings says so" in e.facts[0].why


@pytest.mark.parametrize("books", [[MEN], [WOMEN], [MEN, WOMEN]])
def test_two_schools_ask_even_when_only_one_of_their_teams_is_known(books):
    e = _one(_row("Cleveland State vs. Green Bay"), books=books)
    assert (e.sport, e.league, e.label) == ("basketball", "", "Likely basketball · men's or women's?")


def test_schools_known_only_from_football_prove_nothing():
    """Peacock's Michigan vs. Nebraska was basketball; the app knew them from football."""
    e = _one(_row("Michigan vs. Nebraska"), books=[COLLEGE_FOOTBALL])
    assert (e.sport, e.question) == ("", "")


def test_clubs_known_in_one_league_are_that_league_and_in_two_sports_nothing():
    title = "Boston Bruins vs. Dallas Stars"
    assert (_one(_row(title), books=[NHL]).label) == "Likely hockey · NHL"
    assert _one(_row(title), books=[NHL, NBA]).sport == ""


def test_teams_never_overrule_the_sport_a_listing_states():
    e = _one(_row("Hockey: Cleveland State vs. Green Bay", sport="hockey", by=sc.FROM_WORD), books=[MEN, WOMEN])
    assert (e.sport, e.league, e.question) == ("hockey", "", "")


def test_listings_that_disagree_settle_nothing():
    e = _one(_row("A Town vs. B Town", sport="soccer", by=sc.FROM_WORD),
             _row("A Town vs. B Town", sport="hockey", by=sc.FROM_WORD))
    assert e.sport == "" and "disagree" in e.facts[0].why


def test_the_same_schools_hours_apart_are_two_games():
    events = place([_row("Siena vs. Iona"),
                    _row("Iona vs. Siena", minutes=120, sport="basketball", league="NCAAB", by=sc.FROM_LEAGUE,
                         name="NCAA Men's Basketball: Iona vs. Siena")], [], WITHIN)
    assert [(e.sport, e.league) for e in events] == [("", ""), ("basketball", "NCAAB")]


# ── a label never makes one disappear ────────────────────────────────────


def test_only_a_listings_own_words_file_an_event_under_a_hidden_league():
    said = _one(_row("NHL: Boston vs. Dallas", sport="hockey", league="NHL", by=sc.FROM_LEAGUE))
    by_teams = _one(_row("Boston Bruins vs. Dallas Stars"), books=[NHL])
    by_group = _one(_row("Boston vs. Dallas", sport="hockey", league="NHL", by=sc.FROM_LEAGUE))
    assert said.stated and not by_teams.stated and not by_group.stated
    hidden = {"hockey/NHL"}
    assert home_of(said, SECTIONS, hidden)[0] is NOWHERE
    for event in (by_teams, by_group):
        assert home_of(event, SECTIONS, hidden)[0] == ELSEWHERE, "stays in sight"
        assert home_of(event, SECTIONS, set())[0] == "hockey"


def test_a_sport_with_no_section_stays_in_everything_else():
    e = _one(_row("Tennis: Prizmic v Shevchenko", sport="tennis", by=sc.FROM_WORD))
    assert home_of(e, SECTIONS, set())[0] == ELSEWHERE and e.label


# ── several games at once ────────────────────────────────────────────────


@pytest.mark.parametrize("title,n", [
    ("NCAA Men`s Basketball: UCI vs. LBSU • PRST vs. MTST • UCSB vs. CBU (UCI vs. LBSU )", 3),
    ("NCAA Football: Texas vs. Wake • SkyCast w/ Wake Radio (Texas vs. Wake )", 1),
    ("Basketball: SMU vs. Wake Forest (SMU vs. Wake Forest)", 1),
    ("The Paul Finebaum Show", 0),
])
def test_games_are_counted_from_the_title(title, n):
    assert len(games_named(title)) == n and shows_several(title) is (n > 1)


def test_channels_showing_several_make_one_line_per_league_and_start():
    kw = {"sport": "hockey", "league": "NHL", "by": sc.FROM_LEAGUE}
    events = place([_row("NHL: A vs. B • C vs. D", cid="1", **kw), _row("NHL: A vs. B • C vs. D • E vs. F", cid="2", **kw),
                    _row("NHL: G vs. H • I vs. J", cid="3", minutes=90, **kw)], [], WITHIN)
    assert [[len(e.games) for e in line] for line in by_line(events, WITHIN)] == [[3, 2], [2]], "most games first"


# ── the page ─────────────────────────────────────────────────────────────


@pytest.fixture
def cfg():
    from streamselect.core.config import Config
    return Config()


@pytest.fixture
def make_view(db, qapp, owned_widgets, cfg):
    from streamselect.gui.sports_view import SportsView

    names = {
        "school": "US (ESPN+ 049) | Cleveland State vs. Green Bay Dec 31 7:00PM UTC (2026-12-31 19:04:05)",
        "pros": "US (ESPN+ 050) | Boston Bruins vs. Dallas Stars (2026-12-31 19:00:10)",
        "none": "US (ESPN+ 051) | Dog Show (2026-12-31 19:00:15)",
        "later": "US (ESPN+ 052) | Hockey: Yale vs. Brown (2026-12-31 21:00:15)",
        "two": "US (ESPN+ 053) | NHL: MTL vs. TB • WSH vs. CBJ (MTL vs. TB ) (2026-12-31 19:00:20)",
        "three": "US (ESPN+ 054) | NHL: MTL vs. TB • WSH vs. CBJ • CAR vs. DET (MTL vs. TB ) (2026-12-31 19:00:25)",
    }
    with seed(db) as lib:
        lib.source("p1")
        for cid, name in names.items():
            ch = lib.channel(name, media_type="live", id=cid, category="US| ESPN PLUS")
            update_channel_special_content(ch)
            ch.detected_title = name.split(" | ")[1].rsplit(" (2026", 1)[0]
        for key, teams in (("basketball/NCAAB", SCHOOLS[:2]), ("hockey/NHL", ["Boston Bruins", "Dallas Stars"])):
            for team in teams:
                lib.session.add(SportTeamDB(league_key=key, name=team, first_seen=NOW, last_seen=NOW, last_in_game=NOW))

    def make(width=1200, **state):
        view = SportsView(db, cfg, inline_run_data(db), clock=lambda: NOW)
        owned_widgets.own(view)
        view._state().update(state)
        view.resize(width, 1400)
        view.show()
        view.on_activate()
        for _ in range(4):
            qapp.processEvents()
        return view
    return make


def _cards(view):
    from streamselect.gui.broadcast_card import BroadcastCard
    return {c.item.title: c for c in view.findChildren(BroadcastCard) if c.isVisible()}


def _y(view, widget) -> int:
    return widget.mapTo(view._body, QPoint(0, 0)).y()


def test_known_sports_leave_everything_else_for_their_own_section(make_view):
    view = make_view()
    cards = _cards(view)
    assert set(cards) == {"Cleveland State vs. Green Bay", "Boston Bruins vs. Dallas Stars", "Dog Show"}
    more, rest = view.headers["basketball:more"], view.headers["other"]
    assert _y(view, more) < _y(view, cards["Cleveland State vs. Green Bay"]) < _y(view, rest) < _y(view, cards["Dog Show"])
    texts = [w.text() for w in cards["Cleveland State vs. Green Bay"].findChildren(QLabel)]
    assert "Likely basketball · men's or women's?" in texts, "the card asks the question itself"
    assert "since" in " ".join(texts) and not any(":04" in t for t in texts), "a slot number is no start time"


def test_an_event_in_a_hidden_league_by_its_teams_alone_stays_in_sight(make_view):
    view = make_view(hidden_leagues=["hockey/NHL"])
    card = _cards(view)["Boston Bruins vs. Dallas Stars"]
    assert _y(view, card) > _y(view, view.headers["other"])
    assert any("hidden in your list" in w.text() for w in card.findChildren(QLabel))


def test_several_at_once_is_one_line_that_opens_to_its_channels(make_view, qapp, qtbot):
    view = make_view()

    def rows(start):
        return [b for b in view._body.findChildren(QPushButton) if b.isVisible() and b.text().startswith(start)]
    (line,) = rows("Several games at once")
    assert line.text() == "Several games at once: 2 channels, 3 games"
    assert not rows("MTL")
    qtbot.mouseClick(line, Qt.MouseButton.LeftButton)
    for _ in range(4):
        qapp.processEvents()
    opened = rows("MTL")
    assert [b.text().count(" vs. ") for b in sorted(opened, key=lambda b: _y(view, b))] == [3, 2]
    picked = []
    view.channelSelected.connect(picked.append)
    qtbot.mouseClick(opened[0], Qt.MouseButton.LeftButton)
    assert picked and picked[0] in ("two", "three")


def test_only_several_at_once_leaves_nothing_else_and_is_remembered(make_view, qapp, cfg):
    view = make_view()
    view.several_chip.click()
    for _ in range(4):
        qapp.processEvents()
    assert not _cards(view) and "other" not in view.headers
    assert [b for b in view._body.findChildren(QPushButton) if b.isVisible() and b.text().startswith("Several")]
    assert cfg.sports_view_state["only_several"] is True


@pytest.mark.parametrize("width", [420, 900, 1010, 1100, 1300, 1700])
def test_the_page_never_runs_past_its_right_edge(make_view, width):
    view = make_view(width)
    room = view._scroll.viewport().width()
    assert view._body.width() <= room
    chip = view.replays_chip
    assert chip.mapTo(view._body, QPoint(chip.width(), 0)).x() <= room


def test_why_is_this_here_gives_each_answer_and_every_listing(make_view, owned_widgets):
    view = make_view()
    dialog = owned_widgets.own(view.why_dialog(next(e for e in view._events if e.channels[0].channel_id == "school")))
    assert dialog.answers["Listed in"].startswith("More basketball")
    assert "men's or women's" in dialog.answers["League or tournament"] and "NCAA (Men's)" in dialog.answers["League or tournament"]
    texts = [w.text() for w in dialog.findChildren(QLabel)]
    assert any("ESPN+ 049" in t for t in texts) and "no sport" in texts


def test_a_search_finds_an_event_that_moved(make_view):
    view = make_view()
    view._on_search("green bay")
    rows = view._event_rows(NOW)
    assert [(r.key, r.text) for r in rows] == [(("other", "basketball"), "More basketball")]


def test_no_two_parts_of_the_view_define_the_same_name():
    """One mixin's ``_add_row`` once replaced another's, and the side list stopped drawing."""
    from streamselect.gui.sports_view import SportsView

    seen: dict[str, str] = {}
    for part in (c for c in SportsView.__mro__ if c.__module__.startswith("streamselect.gui.sports_view")):
        for name, value in vars(part).items():
            if name.startswith("__") or not (callable(value) or isinstance(value, (property, staticmethod))):
                continue
            assert name not in seen or name == "on_deactivate", f"{name}: {seen[name]} and {part.__name__}"
            seen[name] = part.__name__
