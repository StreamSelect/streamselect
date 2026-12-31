"""What a group's listings prove about its events, and the event cards' clicks (2026-12-31).

The Sports view's "Everything else": ESPN+ times were stored five hours early, "Football:"
was soccer, a school game was men's because only the men's teams matched, and a card
answered neither a click nor a right-click. Real file database, real widgets.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QContextMenuEvent
from PyQt6.QtWidgets import QApplication

from streamselect.core import sports_catalog as sc
from streamselect.core.channel_name_utils import parse_channel_name
from streamselect.core.database import ChannelDB
from streamselect.core.event_datetime import states_no_zone
from streamselect.core.games.listing_text import league_matcher, state_side
from streamselect.core.games.models import GameFinderMemoryDB, SportTeamDB
from streamselect.core.games.memory_json import memory_to_json
from streamselect.core.games.finder import Memory
from streamselect.core.special_content import update_channel_special_content
from streamselect.data.games_store import _keep_teams
from streamselect.data.layer import Data
from streamselect.data.other_events import load_other_events
from tests.library_builder import seed

NOW = datetime(2026, 12, 31, 18, 30)
PLUS = "US| ESPN PLUS"


def _listing(s, cid: str, name: str, group: str = PLUS) -> None:
    ch = ChannelDB(id=cid, source_id=cid, provider_id="p1", name=name, category=group, media_type="live",
                   stream_url="http://example.com/1")
    update_channel_special_content(ch)
    ch.detected_title = parse_channel_name(name).bare_name       # the prefix pass, which follows at ingestion
    s.add(ch)


def _clock(s, group: str, *minutes: int, finder: str = "basketball/NCAAB") -> None:
    samples = {("p1", group): {f"game {i}": (m, NOW) for i, m in enumerate(minutes)}}
    s.add(GameFinderMemoryDB(finder=finder, memory=memory_to_json(Memory(clock_samples=samples)), updated_at=NOW))


def _start(db, cid: str) -> datetime:
    with db.session_scope(commit=False) as s:
        return s.get(ChannelDB, cid).event_start_time


def _sport(db, cid: str) -> tuple:
    with db.session_scope(commit=False) as s:
        ch = s.get(ChannelDB, cid)
        return ch.sport_type, ch.league_name, ch.sport_from


# ── the clock ────────────────────────────────────────────────────────────


def test_a_learned_clock_corrects_the_start_and_twice_changes_nothing(db):
    with db.session_scope() as s:
        _listing(s, "a", "US (ESPN+ 049) | Oakland vs. Northern Kentucky (2026-12-31 13:00:05)")
        _clock(s, PLUS, -300, -300, -300)
    assert _start(db, "a").hour == 13, "ingestion alone reads it as UTC"
    for _ in range(2):
        Data(db).games.settle_events()
        assert _start(db, "a") == datetime(2026, 12, 31, 18, 0)


def test_on_now_follows_the_corrected_start(db):
    with db.session_scope() as s:
        _listing(s, "on", "US (ESPN+ 001) | Darts: Final (2026-12-31 13:00:05)")
        _listing(s, "later", "US (ESPN+ 002) | Darts: Gala (2026-12-31 15:00:05)")
        _clock(s, PLUS, -300, -300)
    Data(db).games.settle_events()
    with db.session_scope(commit=False) as s:
        got = load_other_events(s, set(), NOW, length=timedelta(hours=4), ahead=timedelta(hours=12),
                                same_start=timedelta(minutes=15))
    assert [(e.title, e.start_utc <= NOW) for e in got] == [("Darts: Final", True), ("Darts: Gala", False)]


@pytest.mark.parametrize("minutes", [(-300,), (-300, 60)])
def test_one_sample_or_a_disagreement_is_no_clock(db, minutes):
    with db.session_scope() as s:
        _listing(s, "a", "US (ESPN+ 049) | Darts: Final (2026-12-31 13:00:00)")
        _clock(s, PLUS, *minutes)
    Data(db).games.settle_events()
    assert _start(db, "a") == datetime(2026, 12, 31, 13, 0), "unsure: left as the name says it"


@pytest.mark.parametrize("name,unzoned", [
    ("US (ESPN+ 049) | Oakland vs. Siena (2026-12-31 13:00:05)", True),
    ("NCAAM: Lawrence vs Columbia @ Dec 31 1:00 PM :NCAAB  01", True),
    ("LIVE | VERMONT VS. MAINE | Thu 31 Dec 19:00 CET (DK) | DISNEY+ PPV 2", False),
    ("Next | Bucks vs. Hawks | all | 31-12-2026 | 21:00 (GMT) | US: SOCCER PPV 3", False),
    ("UFC event 00 | IFL 6 start:2026-12-30 16:25:00 stop:2026-12-30 21:30:00", False),
    ("(FLSP 001) | FloLive: India vs South Africa (2026-12-12 03:00:00)", False),
    ("(Victory+ 002) |  (2098-12-31 08:00:01)", False),
])
def test_only_a_time_without_a_zone_is_corrected(name, unzoned):
    assert states_no_zone(name) is unzoned


# ── football ─────────────────────────────────────────────────────────────


def test_football_is_american_where_the_group_also_says_soccer(db):
    with db.session_scope() as s:
        _listing(s, "f", "US (ESPN+ 003) | Football: Ravens vs. Bengals (2026-12-31 08:00:10)")
        _listing(s, "s", "US (ESPN+ 004) | Soccer: Burnley vs. Hull (2026-12-31 08:00:15)")
        _listing(s, "o", "US (Other 001) | Football: Burnley vs. Hull (2026-12-31 08:00:15)", "UK| OTHER PLUS")
    Data(db).games.settle_events()
    assert _sport(db, "f")[0] == "american_football"
    assert _sport(db, "s")[0] == "soccer"
    assert _sport(db, "o")[0] == "soccer", "a group that never says Soccer proves nothing"


# ── a group's name is no evidence of an event's sport ────────────────────


def test_an_event_takes_no_sport_from_its_groups_name(db):
    slot = "Next | {} | all | 31-12-2026 | 19:55 (GMT) | 8K EXCLUSIVE | US: SOCCER PPV 4"
    with db.session_scope() as s:
        _listing(s, "g", slot.format("SMU vs. #15 UCLA"), "US| SOCCER PPV")
        _listing(s, "n", slot.format("Baltimore Blast at Utica City FC"), "US| SOCCER PPV")
        _listing(s, "w", slot.format("Soccer: Burnley vs. Hull"), "US| SOCCER PPV")
    assert _sport(db, "g") == (sc.UNKNOWN, None, None)
    assert _sport(db, "n")[0] == sc.UNKNOWN, "a named event is not an empty slot"
    assert _sport(db, "w")[0] == "soccer", "its own words still count"


def test_a_group_named_for_a_league_still_says_the_league():
    tag = sc.classify("Lawrence vs Columbia @ Dec 31 1:00 PM", "US| NCAAB PACKAGE", True, event=True)
    assert (tag.sport_type, tag.league_name) == ("basketball", "NCAAB")


# ── schools, and "State" ─────────────────────────────────────────────────


def _team(s, league: str, name: str) -> None:
    s.add(SportTeamDB(league_key=league, name=name, first_seen=NOW, last_seen=NOW, last_in_game=NOW))


def test_two_schools_never_name_the_league(db):
    with db.session_scope() as s:
        for name in ("Cleveland St", "Green Bay"):
            _team(s, "basketball/NCAAB", name)
        for name in ("Boston Bruins", "Dallas Stars"):
            _team(s, "hockey/NHL", name)
        _listing(s, "school", "US (ESPN+ 049) | Cleveland State vs. Green Bay (2026-12-31 14:00:05)")
        _listing(s, "pro", "US (ESPN+ 050) | Boston Bruins vs. Dallas Stars (2026-12-31 14:00:05)")
    Data(db).games.settle_events()
    assert _sport(db, "school") == (sc.UNKNOWN, None, None), "only the men's teams are known: no answer"
    assert _sport(db, "pro") == ("hockey", "NHL", "teams")


def test_st_is_state_only_at_the_end_of_a_name():
    assert state_side(("CLEVELAND", "ST")) == ("CLEVELAND", "STATE")
    for saints in (("ST", "LOUIS"), ("MOUNT", "ST", "MARYS"), ("PARIS", "ST", "GERMAIN"), ("ST",)):
        assert state_side(saints) == saints


def test_a_stored_st_team_joins_its_state_team_and_keeps_its_dates(db):
    early = NOW - timedelta(days=9)
    with db.session_scope() as s:
        _team(s, "basketball/NCAAB", "Cleveland St")
        s.add(SportTeamDB(league_key="basketball/NCAAB", name="Cleveland State", first_seen=NOW, last_seen=NOW))
        s.add(SportTeamDB(league_key="basketball/NCAAB", name="Kansas St", first_seen=early, last_seen=early,
                          last_in_game=early))
        s.flush()
        _keep_teams(s, "basketball/NCAAB", [], [], NOW, league=league_matcher(["NCAAB"]))
    with db.session_scope(commit=False) as s:
        got = {t.name: t.last_in_game for t in s.query(SportTeamDB)}
    assert got == {"Cleveland State": NOW, "Kansas State": early}


# ── the cards ────────────────────────────────────────────────────────────


@pytest.fixture
def view(db, qapp, owned_widgets):
    from streamselect.core.config import Config
    from streamselect.gui.sports_view import SportsView
    from tests.conftest import inline_run_data

    with seed(db) as lib:
        lib.source("p1")               # channels of no source at all are hidden
    with db.session_scope() as s:
        for cid, slot in (("c1", "001"), ("c2", "002")):
            _listing(s, cid, f"US (ESPN+ {slot}) | Darts: Final (2026-12-31 18:00:05)")
        _listing(s, "c3", "US (ESPN+ 003) | Darts: Gala (2026-12-31 20:00:05)")
    v = owned_widgets.own(SportsView(db, Config(), inline_run_data(db), clock=lambda: NOW))
    v.resize(900, 700)
    v.show()
    v.on_activate()
    for _ in range(3):
        qapp.processEvents()
    return v


def _right_click(widget, pos: QPoint) -> None:
    QApplication.sendEvent(widget, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, widget.mapToGlobal(pos)))


def test_a_click_shows_details_and_a_right_click_the_menu(view, qtbot):
    from streamselect.gui.broadcast_card import BroadcastCard

    card = next(iter(view.findChildren(BroadcastCard)))
    picked, played, menus = [], [], []
    view.channelSelected.connect(picked.append)
    view.playRequested.connect(played.append)
    view.channelMenuRequested.connect(lambda cid, at: menus.append(cid))
    qtbot.mouseClick(card.title, Qt.MouseButton.LeftButton)
    assert picked == ["c1"] and not played, "beside the play line: details, not playback"
    qtbot.mouseClick(card.play_line, Qt.MouseButton.LeftButton)
    assert played == ["c1"] and picked == ["c1"], "the play line still only plays"
    _right_click(card, QPoint(5, 5))
    card._toggle_others()
    other = next(b for b in card.others.children() if hasattr(b, "clicked"))
    _right_click(other, QPoint(3, 3))
    assert menus == ["c1", "c2"], "another channel's row gives that channel's menu"
    assert card.cursor().shape() == Qt.CursorShape.PointingHandCursor


def test_a_line_to_come_has_the_menu_too(view):
    from PyQt6.QtWidgets import QPushButton

    menus = []
    view.channelMenuRequested.connect(lambda cid, at: menus.append(cid))
    row = next(b for b in view.findChildren(QPushButton) if b.text() == "Darts: Gala")
    _right_click(row, QPoint(3, 3))
    assert menus == ["c3"]


def test_hiding_a_channel_takes_its_card_away(view, db, qapp):
    from streamselect.gui.broadcast_card import BroadcastCard

    assert [c for c in view.findChildren(BroadcastCard) if c.isVisible()], "there before"
    Data(db).user_state.set_hidden_many(["c1", "c2"], True)
    view.on_channel_state("c1", {"is_hidden": True})
    for _ in range(3):
        qapp.processEvents()
    assert not [c for c in view.findChildren(BroadcastCard) if c.isVisible()]


def test_the_menu_offers_details_and_the_channel_id(qapp, owned_widgets):
    from streamselect.gui.channel_menu import ChannelMenuContext, build_channel_menu
    from streamselect.gui.channel_menu_layouts import SURFACE_LAYOUTS

    ctx = ChannelMenuContext(channel_ids=["c1"], surface="sports_event", media_type="live", channel_name="Darts")
    copied = []
    handlers = {k: (lambda: None) for k in SURFACE_LAYOUTS["sports_event"]}
    handlers["copy_channel_id"] = lambda: copied.append(True)
    menu = owned_widgets.own(build_channel_menu(ctx, handlers))
    texts = [a.text() for a in menu.actions() if a.text()]
    hide = next(a for a in menu.actions() if a.text() == "Hide this channel everywhere")
    assert "To undo" in hide.toolTip() and menu.toolTipsVisible(), "what goes, and how to get it back"
    assert texts[0] == "Show details" and texts[-1] == "Copy channel id"
    menu.actions()[-1].trigger()
    assert copied == [True]
