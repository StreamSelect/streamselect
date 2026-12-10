"""The Sports view (design: The Sports Desk rev 3, SV-Q17-Q36).

Built on stored games (the finder runs on a real file database first), with
the clock injected so "on now" is fixed. Assertions are on what is drawn:
geometry, the colour of LIVE / PLAYING, which rows exist.
"""

from __future__ import annotations

from tests.conftest import attach_data

from datetime import datetime, timedelta

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from streamselect.core.games.read import (
    ENDING, ON_NOW, OVER, UPCOMING, GameDTO, GameFeedDTO, arrange_feeds, game_state, load_games,
)
from streamselect.core.epg_utils import fmt_time, to_local
from streamselect.core.games.store import enabled_leagues, refresh_games
from streamselect.core.repositories import RepositoryFactory
from streamselect.gui.sidebar.base import GroupHeading
from streamselect.gui.sports_view import RESTORE_SCROLL_MS
from tests.test_game_finder import NOW, START, _seed_db

HOCKEY = next(s for s in enabled_leagues() if s.sport == "hockey")
LIVE_AT = START + timedelta(minutes=70)


@pytest.fixture
def games_db(db):
    _seed_db(db)
    refresh_games(db, NOW)
    return db


def _view(db, qapp, owned_widgets, now):
    from streamselect.core.config import Config
    from streamselect.gui.sports_view import SportsView

    def run_query(fn, on_result, *, token_ref=None, on_error=None, commit=False):
        with db.session_scope(commit=commit) as s:
            result = fn(RepositoryFactory(s))
        on_result(result)

    view = owned_widgets.own(SportsView(db, Config(), run_query, clock=lambda: now))
    view.resize(1000, 900)
    view.show()
    view.on_activate()
    qapp.processEvents()
    return view


def _settle(qapp):
    for _ in range(3):
        qapp.processEvents()


def _ink(widget) -> QColor:
    image = widget.grab().toImage()
    bg = QColor(image.pixel(0, 0))
    ink = [QColor(image.pixel(x, y)) for x in range(image.width()) for y in range(image.height())
           if QColor(image.pixel(x, y)) != bg]
    assert ink, "draws nothing"
    return max(ink, key=lambda c: c.saturation())


def _near(a: QColor, b: QColor, tol: int = 40) -> bool:
    return max(abs(a.red() - b.red()), abs(a.green() - b.green()), abs(a.blue() - b.blue())) <= tol


def _card(view, team):
    return next(c for c in view.cards if team in c.game.title)


# ── state and ordering (pure) ─────────────────────────────────────────────

def test_a_game_is_on_then_likely_ending_then_over_and_a_finished_mark_ends_it():
    game = GameDTO(1, "hockey", "NHL", "A", "B", START, 1, False, 2, ())
    assert game_state(game, START - timedelta(minutes=1), HOCKEY) == UPCOMING
    assert game_state(game, START + timedelta(hours=2), HOCKEY) == ON_NOW
    assert game_state(game, START + timedelta(hours=3), HOCKEY) == ENDING
    assert game_state(game, START + timedelta(hours=4), HOCKEY) == OVER
    marked = GameDTO(1, "hockey", "NHL", "A", "B", START, 1, False, 2, (), ended_at=START + timedelta(hours=1))
    assert game_state(marked, START + timedelta(hours=2), HOCKEY) == OVER


def _feed(cid, coll, time_from="zone"):
    return GameFeedDTO(cid, cid, coll, False, time_from, "p1", coll)


def test_feeds_order_preferred_then_last_watched_then_minutes_and_hidden_are_counted():
    g = GameDTO(1, "hockey", "NHL", "A", "B", START, 1, False, 3,
                (_feed("a", "ONE"), _feed("b", "TWO"), _feed("c", "THREE"), _feed("d", "FOUR")))
    history = {"p1|TWO": (datetime(2026, 11, 1), 9000, 9), "p1|THREE": (datetime(2026, 11, 10), 60, 1)}
    assert [f.channel_id for f in arrange_feeds(g, {}, history).playable] == ["c", "b", "a", "d"]
    pref = {"preferred": "p1|FOUR", "hidden_channels": ["a"]}
    arranged = arrange_feeds(g, pref, history)
    assert [f.channel_id for f in arranged.playable] == ["d", "c", "b"]
    assert [f.channel_id for f in arranged.hidden] == ["a"]
    gone = arrange_feeds(g, {"hidden_collections": ["p1|TWO", "p1|THREE"]}, history)
    assert {f.channel_id for f in gone.hidden} == {"b", "c"}


def test_a_short_bail_is_not_the_channel_you_last_watched(games_db):
    """Owner, 2026-11-12: a 27 s try of one channel took over a card whose channel
    should have been the one then watched for minutes."""
    from streamselect.core.games.read import load_watch_history
    from streamselect.core.playback_models import PlaybackEventDB
    with games_db.session_scope() as s:
        s.add(PlaybackEventDB(provider_id="p1", channel_id="b1", outcome="started",
                              started_at=datetime(2026, 11, 13, 1, 30), seconds_watched=600))
        s.add(PlaybackEventDB(provider_id="p2", channel_id="c1", outcome="started",
                              started_at=datetime(2026, 11, 13, 1, 40), seconds_watched=27))
    with games_db.session_scope(commit=False) as s:
        history = load_watch_history(s)
        sabres = next(g for g in load_games(s, "hockey", set(), 1, 1) if g.team_a == "Buffalo Sabres")
    assert history["p2|COLL CLOCK"][0] is None, "a bail sets no last-watched time"
    assert arrange_feeds(sabres, {}, history).playable[0].channel_id == "b1"


def test_a_station_written_in_superscript_letters_reads_as_normal_letters():
    feed = GameFeedDTO("x", "x", "x", False, "", "p", "NORWAY ᴳᴼᴸᴰ ᴿᴬᵂ")
    assert feed.station == "GOLD RAW"


def test_a_switched_off_source_drops_out_at_read_time(games_db):
    with games_db.session_scope(commit=False) as s:
        sabres = next(g for g in load_games(s, "hockey", {"p2"}, 1, 1) if g.team_a == "Buffalo Sabres")
    assert {f.channel_id for f in sabres.playable} == {"a1", "b1"}


# ── the cards ─────────────────────────────────────────────────────────────

def test_games_on_now_are_cards_side_by_side_with_live_in_the_accent_and_a_bar(games_db, qapp, owned_widgets):
    from streamselect.gui import theme
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    assert [c.game.title for c in view.cards] == ["Buffalo Sabres vs Chicago Blackhawks",
                                                    "Dallas Stars vs Winnipeg Jets"]
    a, b = (c.mapTo(view, QPoint(0, 0)) for c in view.cards)
    assert a.y() == b.y() and b.x() >= a.x() + view.cards[0].width(), "cards share a row"
    card = view.cards[0]
    assert card.tag.text().endswith("LIVE") and " in" not in card.tag.text()
    assert _near(_ink(card.tag), QColor(theme.COLOR_ACCENT)), "LIVE is drawn in the accent"
    assert card.bar is not None and card.bar.isVisible()
    assert "Started" in card.bar.toolTip() and "usually ends" in card.bar.toolTip()
    assert card.more_chip is not None and card.more_chip.text().endswith("+3")


def test_the_view_never_scrolls_sideways_even_narrow(games_db, qapp, owned_widgets):
    from PyQt6.QtWidgets import QScrollArea
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    view.resize(420, 900)
    _settle(qapp)
    scroll = view.findChild(QScrollArea)
    assert scroll.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    for c in view.cards:
        right = c.mapTo(scroll.viewport(), QPoint(c.width(), 0)).x()
        assert right <= scroll.viewport().width(), f"{c.game.title} runs off the edge"


def test_one_click_on_the_play_line_or_a_double_click_on_the_card_plays_the_top_channel(
        games_db, qapp, owned_widgets):
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    played = []
    view.playRequested.connect(played.append)
    card = view.cards[0]
    QTest.mouseClick(card.play_line, Qt.MouseButton.LeftButton)
    assert played == [card.top_feed.channel_id]
    QTest.mouseDClick(card, Qt.MouseButton.LeftButton)
    assert played[-1] == card.top_feed.channel_id and len(played) == 2


def test_the_chip_opens_the_game_full_width_first_with_every_channel_and_a_row_click_plays(
        games_db, qapp, owned_widgets):
    from streamselect.gui.game_card import ChannelRow
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    _card(view, "Dallas").more_chip.click()
    _settle(qapp)
    opened = view.cards[0]
    assert "Dallas" in opened.game.title, "the open game comes first"
    assert opened.width() > view.cards[1].width() * 2, "and spans the width"
    rows = opened.findChildren(ChannelRow)
    assert len(rows) == len(opened.game.playable)
    played = []
    view.playRequested.connect(played.append)
    QTest.mouseClick(rows[1], Qt.MouseButton.LeftButton)
    assert played == [rows[1].feed.channel_id]
    assert rows[1].pref_chip.isHidden() and rows[1].eye.isHidden(), "controls only on hover"


def test_preferred_is_a_chip_and_becomes_what_the_card_plays(games_db, qapp, owned_widgets):
    from streamselect.gui.game_card import ChannelRow
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    _card(view, "Sabres").more_chip.click()
    _settle(qapp)
    row = view.cards[0].findChildren(ChannelRow)[-1]
    target = row.feed
    row.pref_chip.click()
    _settle(qapp)
    assert view.config.game_channel_prefs["hockey/NHL"]["preferred"] == target.collection_key
    card = view.cards[0]
    assert card.top_feed.collection_key == target.collection_key
    shown = [r for r in card.findChildren(ChannelRow) if r.pref_chip and not r.pref_chip.isHidden()]
    assert len(shown) == 1 and shown[0].feed.collection_key == target.collection_key
    assert shown[0].pref_chip.text() == "PREFERRED"


def test_a_hidden_channel_leaves_the_list_but_is_counted_and_comes_back(games_db, qapp, owned_widgets):
    from streamselect.gui.game_card import HIDE_CHANNEL, ChannelRow
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    _card(view, "Sabres").more_chip.click()
    _settle(qapp)
    row = view.cards[0].findChildren(ChannelRow)[0]
    gone = row.feed.channel_id
    row.hideRequested.emit(row.feed, HIDE_CHANNEL)
    _settle(qapp)
    card = view.cards[0]
    assert gone not in {r.feed.channel_id for r in card.findChildren(ChannelRow)}
    hidden_btn = next(b for b in card.findChildren(QPushButton) if b.text().startswith("1 hidden channel"))
    hidden_btn.click()
    _settle(qapp)
    back = [r for r in view.cards[0].findChildren(ChannelRow) if r.feed.channel_id == gone]
    assert len(back) == 1
    back[0].unhideRequested.emit(back[0].feed)
    _settle(qapp)
    assert not view.config.game_channel_prefs["hockey/NHL"].get("hidden_channels")


def test_while_a_channel_plays_the_top_line_says_playing_in_green_and_rows_do_not_move(
        games_db, qapp, owned_widgets):
    from streamselect.gui import theme
    from streamselect.gui.game_card import ChannelRow
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    _card(view, "Sabres").more_chip.click()
    _settle(qapp)
    before = [r.feed.channel_id for r in view.cards[0].findChildren(ChannelRow)]
    view.set_playing(before[-1])
    _settle(qapp)
    card = view.cards[0]
    assert [r.feed.channel_id for r in card.findChildren(ChannelRow)] == before
    assert card.top_feed.channel_id == before[-1]
    word = next(lbl for lbl in card.play_line.findChildren(QLabel) if lbl.text() == "WATCHING")
    assert _near(_ink(word), QColor(theme.COLOR_OK)), "WATCHING in the playing green"


def test_opening_a_later_game_and_redrawing_does_not_crash(games_db, qapp, owned_widgets):
    """Owner, 2026-11-12: clicking one of tomorrow's games aborted the app — the
    channel list's `hide` signal shadowed QWidget.hide(), which the redraw calls."""
    from streamselect.gui.game_card import ChannelList
    view = _view(games_db, qapp, owned_widgets, START - timedelta(hours=3))
    assert view.rows, "the games are still to come"
    view.rows[0].click()
    _settle(qapp)
    assert view.findChildren(ChannelList), "the row opened its channel list"
    view._render()                       # the redraw that crashed
    view.rows[0].click()                 # and closing it again
    _settle(qapp)


def test_past_its_usual_length_a_game_stays_on_now_marked_likely_ending(games_db, qapp, owned_widgets):
    view = _view(games_db, qapp, owned_widgets, START + timedelta(hours=3))
    assert len(view.cards) == 2
    assert all(c.tag.text() == "LIKELY ENDING" for c in view.cards)


def test_finished_starts_folded_and_the_fold_is_remembered(games_db, qapp, owned_widgets):
    view = _view(games_db, qapp, owned_widgets, START + timedelta(hours=5))
    assert view.cards == [] and "hockey:NHL:finished" in view.headers and view.rows == []
    view._toggle_fold("hockey:NHL:finished")
    _settle(qapp)
    assert len(view.rows) == 2
    assert "hockey:NHL:finished" not in view.config.sports_view_state["folded"]


def test_each_sport_is_its_own_segment_with_a_header_that_folds(games_db, qapp, owned_widgets):
    """Owner, 2026-11-13: hockey is one segment of Sports, not the whole view —
    every sport with a league gets its own header and its own sections."""
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    assert "sport:hockey" in view.headers and "hockey:NHL:on_now" in view.headers
    sport_hdr, on_now = view.headers["sport:hockey"], view.headers["hockey:NHL:on_now"]
    assert sport_hdr.mapTo(view, QPoint(0, 0)).y() < on_now.mapTo(view, QPoint(0, 0)).y()
    view._toggle_fold("sport:hockey")
    _settle(qapp)
    assert view.cards == [] and "hockey:NHL:on_now" not in view.headers, "the whole segment folds"


def test_a_click_anywhere_on_the_sport_header_folds_it(games_db, qapp, owned_widgets):
    """Owner report: only the word "Hockey" folded the segment, not the rest of its header."""
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    band = view.headers["sport:hockey"]
    spot = QPoint(band.width() // 2, band.height() // 2)        # the space between name and chips
    QTest.mouseClick(band, Qt.MouseButton.LeftButton, pos=spot)
    _settle(qapp)
    assert "sport:hockey" in view._folded() and view.cards == []
    band = view.headers["sport:hockey"]
    name = next(lb for lb in band.findChildren(QLabel) if lb.text() == "Hockey")
    QTest.mouseClick(name, Qt.MouseButton.LeftButton)
    _settle(qapp)
    assert "sport:hockey" not in view._folded() and view.cards, "a click on the name opens it"
    chip = view.league_chips[("hockey", "NHL")].parentWidget()
    QTest.mouseClick(chip, Qt.MouseButton.LeftButton)
    _settle(qapp)
    assert "sport:hockey" not in view._folded(), "a league chip is its own control (owner, 2026-11-18)"


def test_a_section_header_folds_from_its_caret_its_label_or_empty_space_once_per_click(
        games_db, qapp, owned_widgets):
    """Owner report: clicking the caret did nothing; only the label folded the section."""
    view = _view(games_db, qapp, owned_widgets, START + timedelta(hours=5))
    key = "hockey:NHL:finished"                       # foldable; starts folded (SV-Q21)
    assert key in view.headers and key in view._folded()
    view._toggle_fold(key)
    _settle(qapp)

    def click(widget, pos=None):
        QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=pos or widget.rect().center())
        _settle(qapp)

    band = view.headers[key]
    caret = band.findChildren(QLabel)[0]                         # the first thing on the band
    label = band.findChild(GroupHeading)
    assert caret.mapTo(band, QPoint(0, 0)).x() < label.mapTo(band, QPoint(0, 0)).x(), "the caret leads the band"
    click(caret)
    assert key in view._folded(), "the caret folds"
    click(view.headers[key], QPoint(view.headers[key].width() - 10, 8))
    assert key not in view._folded(), "empty space unfolds"
    click(view.headers[key].findChild(GroupHeading))
    assert key in view._folded(), "the label folds, exactly once per click"


def test_on_now_folds_like_the_other_sections(games_db, qapp, owned_widgets):
    """Owner, 2026-11-13: On now folds too."""
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    assert view.cards, "games on now show as cards"
    band = view.headers["hockey:NHL:on_now"]
    QTest.mouseClick(band, Qt.MouseButton.LeftButton, pos=QPoint(8, band.height() // 2))
    _settle(qapp)
    assert "hockey:NHL:on_now" in view._folded() and view.cards == [], "folded: no cards"
    assert "hockey:NHL:on_now" in view.headers, "the header stays to unfold it"


def _copy_game_a_day_earlier(db, team_a: str) -> None:
    from sqlalchemy import select

    from streamselect.core.games.models import GameDB, GameFeedDB
    with db.session_scope() as s:
        g = s.execute(select(GameDB).where(GameDB.team_a == team_a, GameDB.level == 1)).scalars().first()
        new = GameDB(sport=g.sport, league=g.league, team_a=g.team_a, team_b="Ottawa Senators",
                     start_utc=g.start_utc - timedelta(days=1), level=1, replay=False, collections=2)
        s.add(new)
        s.flush()
        for f in s.execute(select(GameFeedDB).where(GameFeedDB.game_id == g.id)).scalars():
            s.add(GameFeedDB(game_id=new.id, channel_id=f.channel_id, source=f.source,
                             collection=f.collection, name=f.name, from_guide=f.from_guide,
                             time_from=f.time_from))


def test_finished_games_from_different_days_get_a_sub_section_per_day(games_db, qapp, owned_widgets):
    """Owner, 2026-11-13: Finished showed times with no day, so games from two days read as one."""
    _copy_game_a_day_earlier(games_db, "Buffalo Sabres")
    view = _view(games_db, qapp, owned_widgets, START + timedelta(hours=5))
    view._toggle_fold("hockey:NHL:finished")
    _settle(qapp)
    days = [k for k in view.headers if k.startswith("hockey:NHL:finished:")]
    assert len(days) == 2, sorted(view.headers)
    tops = [view.headers[k].mapTo(view, QPoint(0, 0)).y() for k in days]
    labels = [view.headers[k].findChild(GroupHeading).label.text() for k in days]
    assert tops == sorted(tops) and days == sorted(days, reverse=True), "most recent day first"
    assert "Tonight" not in " ".join(labels), labels
    finished = view.headers["hockey:NHL:finished"]
    assert all(view.headers[k].findChild(GroupHeading).mapTo(view, QPoint(0, 0)).x()
               > finished.findChild(GroupHeading).mapTo(view, QPoint(0, 0)).x() for k in days), (
        "a day sits indented inside Finished")
    view._toggle_fold(days[1])
    _settle(qapp)
    assert days[1] in view._folded() and days[1] in view.headers


def test_no_finished_game_opens_a_channel_list(games_db, qapp, owned_widgets):
    """Owner, 2026-11-13 (earlier days) and 2026-11-17 (today's too): a finished
    game's channels have moved on to whatever is on now, so its row is plain text.
    Today's can be brought back on right-click; an earlier day's cannot (its right-click
    is only the bell's menu: team alerts and record rules)."""
    _copy_game_a_day_earlier(games_db, "Buffalo Sabres")
    later = START + timedelta(hours=4)          # every game over; still START's local day
    view = _view(games_db, qapp, owned_widgets, later)
    view._toggle_fold("hockey:NHL:finished")
    _settle(qapp)
    rows = [r for r in view.rows if r.text()]
    assert rows and all(isinstance(r, QLabel) for r in rows), "no finished game is clickable"
    lines = {r.text(): r.parentWidget() for r in rows}
    past = next(w for t, w in lines.items() if "Ottawa Senators" in t)
    today = next(w for t, w in lines.items() if "Ottawa Senators" not in t)
    assert [r.still_on for r in rows if r.parentWidget() is today] == [True]
    assert [r.still_on for r in rows if r.parentWidget() is past] == [False], "an earlier day's game cannot still be on"


def test_not_finished_puts_a_game_back_on_now_for_a_while(games_db, qapp, owned_widgets):
    """Owner, 2026-11-17: a game that went into extra time drops into Finished;
    right-click, Not finished, and it is back in On now with its channels."""
    later = START + timedelta(hours=4)
    clock = {"now": later}
    view = _view(games_db, qapp, owned_widgets, later)
    view._clock = lambda: clock["now"]
    view._toggle_fold("hockey:NHL:finished")
    _settle(qapp)
    sabres = next(g for g in view._raw if g.team_a == "Buffalo Sabres")
    assert game_state(sabres, later, view.sports["hockey"]) == OVER
    view._mark_not_finished(sabres)
    _settle(qapp)
    back = next(g for g in view._raw if g.team_a == "Buffalo Sabres")
    assert game_state(back, later, view.sports["hockey"]) == ENDING, "likely ending: past its usual length"
    assert any(c.game.team_a == "Buffalo Sabres" for c in view.cards), "a card in On now again"
    after = later + view.sports["hockey"].still_on_adds
    assert game_state(back, after, view.sports["hockey"]) == OVER, "it finishes again by itself"


def test_marking_a_game_finished_or_still_on_tells_the_alert_surfaces_at_once(
        games_db, qapp, owned_widgets):
    """Owner, 2026-11-22: an alerted game marked finished left the tray's live icon on
    for ~30 s, until the notifier's next poll. The write now signals alertsChanged,
    after it landed (so the re-read sees it), both ways."""
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    order: list[str] = []
    real_reload = view.reload
    view.reload = lambda: (order.append("reload"), real_reload())[1]
    view.alertsChanged.connect(lambda: order.append("alerts"))
    sabres = next(g for g in view._raw if g.team_a == "Buffalo Sabres")
    view._mark_finished(sabres)
    assert order == ["reload", "alerts"]
    order.clear()
    view._mark_not_finished(sabres)
    assert order == ["reload", "alerts"]


def test_the_hosts_alert_refresh_rechecks_the_tray_now():
    """The one handler every alert change reaches also runs the event-alert check the
    tray icon follows; a host built before the notifier simply skips it."""
    from unittest.mock import MagicMock

    from streamselect.gui.main_window_sports import _SportsViewMixin

    host = _SportsViewMixin()
    host.sidebar_sections = {"alerts": MagicMock()}
    host._refresh_sports_alerts()                       # no notifier yet: no error
    host.event_alert_notifier = MagicMock()
    host._refresh_sports_alerts()
    host.sidebar_sections["alerts"].refresh_sports.assert_called()
    host.event_alert_notifier.check.assert_called_once_with()


def test_a_finished_games_bell_offers_only_team_and_matchup_alerts(games_db, qapp, owned_widgets):
    """Owner, 2026-11-13: an alert for a game that is over has no point, but an alert
    for its teams does."""
    view = _view(games_db, qapp, owned_widgets, START + timedelta(hours=4))
    view._toggle_fold("hockey:NHL:finished")
    _settle(qapp)
    row = next(r for r in view.rows if "Sabres" in r.text())
    labels = [a.text() for a in row.bell.build_menu().actions()]
    assert labels and not any("this event" in t for t in labels), labels
    assert any("every Buffalo Sabres event" in t for t in labels)
    assert any("whenever" in t for t in labels)


def test_finished_games_all_from_one_day_have_no_sub_section(games_db, qapp, owned_widgets):
    view = _view(games_db, qapp, owned_widgets, START + timedelta(hours=5))
    view._toggle_fold("hockey:NHL:finished")
    _settle(qapp)
    assert not [k for k in view.headers if k.startswith("hockey:NHL:finished:")] and view.rows


def test_a_remembered_finished_fold_from_before_sport_segments_carries_over(games_db, qapp, owned_widgets):
    from streamselect.core.config import Config
    from streamselect.gui.sports_view import SportsView
    cfg = Config()
    cfg.sports_view_state = {"folded": ["finished"]}
    view = owned_widgets.own(SportsView(games_db, cfg, lambda fn, cb, **_: None, clock=lambda: LIVE_AT))
    assert view._folded() == {"hockey:finished"}


def test_mark_as_finished_moves_the_game_to_finished(games_db, qapp, owned_widgets):
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    dallas = _card(view, "Dallas")
    dallas.finished.emit(dallas.game)
    _settle(qapp)
    assert [c.game.title for c in view.cards] == ["Buffalo Sabres vs Chicago Blackhawks"]


def test_on_now_is_earliest_first_and_there_is_no_sort_toggle(games_db, qapp, owned_widgets):
    """Owner, 2026-11-18: "Earliest / Latest first" reordered only the On now cards
    and read as doing nothing; removed. Cards run earliest first."""
    from dataclasses import replace
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    a, b = sorted(view._raw, key=lambda g: g.title)
    view._raw = [replace(a, start_utc=START + timedelta(minutes=10)), b]
    view._render()
    _settle(qapp)
    xs = {c.game.title: _rect(view, c).left() for c in view.cards}
    assert xs[b.title] < xs[a.title], "the earlier game's card comes first"
    texts = [w.text() for w in view.findChildren(QPushButton) if w.isVisibleTo(view)]
    assert not [t for t in texts if "first" in t.lower()], texts


def test_less_certain_games_appear_dashed_when_the_toggle_is_on(db, qapp, owned_widgets):
    from streamselect.core.database import ChannelDB
    _seed_db(db)
    with db.session_scope() as s:
        s.add(ChannelDB(id="x1", source_id="x1", provider_id="p1", category="COLL ZONE A", media_type="live",
                        name="NHL: Boston Bruins vs Montreal Canadiens | Fri 13 Nov 02:10 CET"))
    refresh_games(db, NOW)
    view = _view(db, qapp, owned_widgets, LIVE_AT)
    assert not any("Bruins" in c.game.title for c in view.cards)
    view.less_certain_chip.click()
    _settle(qapp)
    bruins = _card(view, "Bruins")
    assert bruins.property("certain") == "false"
    assert view.config.sports_view_state["less_certain"] is True


# ── loading, and the Recommended gear ─────────────────────────────────────

def test_before_the_finder_has_looked_it_says_so_instead_of_zero(db, qapp, owned_widgets):
    """Owner, 2026-11-12: on a fresh launch the view said 0 games, then 5 appeared."""
    from streamselect.core.config import Config
    from streamselect.gui.sports_view import SportsView

    pending = []
    view = owned_widgets.own(SportsView(db, Config(), lambda fn, cb, **_: pending.append((fn, cb)),
                                        clock=lambda: NOW))
    view.resize(800, 600)
    view.show()
    view.on_activate()
    qapp.processEvents()

    def texts():
        return [w.text() for w in view.findChildren(QLabel) if w.isVisible()]

    assert "Loading games…" in texts()
    view.set_finding(True)
    fn, cb = pending.pop()
    with db.session_scope(commit=False) as s:
        cb(fn(RepositoryFactory(s)))
    qapp.processEvents()
    assert "Finding games in your channel listings…" in texts()
    assert not view.headers, "no 'On now 0'"
    _seed_db(db)
    refresh_games(db, NOW)
    view.finished_finding()
    assert "Finding games in your channel listings…" in texts(), "no flash of the old list"
    fn, cb = pending.pop()
    with db.session_scope(commit=False) as s:
        cb(fn(RepositoryFactory(s)))
    qapp.processEvents()
    assert len(view.cards) == 2 and "Finding games in your channel listings…" not in texts()


def test_sports_takes_recommendeds_place_in_the_top_bar():
    from streamselect.gui.app_header import NAV_CHIP_SPECS
    attrs = [spec[0] for spec in NAV_CHIP_SPECS]
    assert attrs[2] == "sports_chip" and "prefs_chip" not in attrs


def test_recommended_opens_from_a_gear_on_its_sidebar_header(qapp, owned_widgets, tmp_path):
    from unittest.mock import MagicMock

    from streamselect.core.config import Config
    from streamselect.gui.sidebar.recommended import RecommendedSection

    sec = owned_widgets.own(RecommendedSection(Config(config_dir=tmp_path), MagicMock()))
    if sec.explore_btn.parent() is None:      # the base keeps it unparented until a host places it
        owned_widgets.own(sec.explore_btn)
    sec.resize(320, 300)
    sec.show()
    qapp.processEvents()
    gear = sec.open_view_button
    assert gear.isVisible() and not gear.icon().isNull()
    assert "Recommended" in gear.toolTip()
    title = sec.findChild(QLabel)
    assert gear.mapTo(sec, QPoint(0, 0)).x() > title.mapTo(sec, QPoint(0, 0)).x() + title.width()
    opened = []
    sec.openViewRequested.connect(lambda: opened.append(True))
    gear.click()
    assert opened == [True]


# ── channel reports (SV-Q37-Q39) ──────────────────────────────────────────

def test_a_report_counts_thirty_days_more_reports_extend_it_and_a_real_watch_cancels_one():
    from streamselect.core.games.read import DIDNT_PLAY, report_text
    g = GameDTO(1, "hockey", "NHL", "A", "B", START, 1, False, 2, ())
    at = datetime(2026, 11, 1)
    one = [{"kind": DIDNT_PLAY, "at": at.isoformat()}]
    assert report_text(one, g, None, at + timedelta(days=29)).startswith("Reported once")
    assert report_text(one, g, None, at + timedelta(days=31)) == ""
    two = one + [{"kind": DIDNT_PLAY, "at": at.isoformat()}]
    assert report_text(two, g, None, at + timedelta(days=59)).startswith("Reported 2 times")
    # watched for real after the report: one report is cancelled
    assert report_text(two, g, at + timedelta(days=1), at + timedelta(days=2)).startswith("Reported once")
    assert report_text(one, g, at + timedelta(days=1), at + timedelta(days=2)) == ""


def test_wrong_content_counts_only_for_the_game_it_was_reported_on():
    from streamselect.core.games.read import WRONG_CONTENT, game_key, report_text
    g = GameDTO(1, "hockey", "NHL", "A", "B", START, 1, False, 2, ())
    other = GameDTO(2, "hockey", "NHL", "C", "D", START, 1, False, 2, ())
    rep = [{"kind": WRONG_CONTENT, "at": START.isoformat(), "game": game_key(g)}]
    assert report_text(rep, g, None, START) and report_text(rep, other, None, START) == ""


def test_reporting_a_channel_puts_it_last_with_its_flag_and_clear_brings_it_back(games_db, qapp, owned_widgets):
    from streamselect.gui.game_card import ChannelRow
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    _card(view, "Sabres").more_chip.click()
    _settle(qapp)
    first = view.cards[0].findChildren(ChannelRow)[0]
    menu = first.build_context_menu("NHL")
    texts = [a.text() for a in menu.actions()]
    assert "Nothing showing" in texts and "Not this game" in texts
    assert "Report this channel" not in texts and "Didn't play" not in texts, "the old wording is back"
    clear = next(a for a in menu.actions() if a.text() == "Forget reports")
    assert not clear.isEnabled(), "nothing to clear yet"
    next(a for a in menu.actions() if a.text() == "Nothing showing").trigger()
    _settle(qapp)
    rows = view.cards[0].findChildren(ChannelRow)
    last = max(rows, key=lambda r: r.mapTo(view, QPoint(0, 0)).y())
    assert last.feed.channel_id == first.feed.channel_id, "a reported channel is listed last"
    assert last.report_icon is not None and last.report_icon.isVisibleTo(view)
    assert "nothing showing" in last.report_icon.toolTip()
    assert all(r.report_icon is None for r in rows if r is not last), "no clutter on other rows"
    clear = next(a for a in last.build_context_menu("NHL").actions() if a.text() == "Forget reports")
    assert clear.isEnabled()
    clear.trigger()
    _settle(qapp)
    assert all(r.report_icon is None for r in view.cards[0].findChildren(ChannelRow))


def test_a_live_card_reports_its_own_channel_so_a_one_channel_game_can_be_reported(
        games_db, qapp, owned_widgets):
    """Owner, 2026-11-13: two one-channel games that never played offered only "Mark
    as finished" — a one-channel card has no channel list, so no report could be made."""
    from streamselect.gui.game_card import ChannelRow
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    card = _card(view, "Sabres")
    reported = card.top_feed
    texts = [a.text() for a in card.build_context_menu().actions() if not a.isSeparator()]
    assert texts[:3] == ["Mark as finished", "Nothing showing", "Not this game"], texts
    assert "Record every NHL game" in texts, "then the bell's menu: alerts and recording"
    next(a for a in card.build_context_menu().actions() if a.text() == "Nothing showing").trigger()
    _settle(qapp)
    _card(view, "Sabres").more_chip.click()
    _settle(qapp)
    rows = _card(view, "Sabres").findChildren(ChannelRow)
    flagged = [r for r in rows if r.report_icon is not None and r.report_icon.isVisibleTo(view)]
    assert [r.feed.channel_id for r in flagged] == [reported.channel_id], "that channel only"
    assert "nothing showing" in flagged[0].report_icon.toolTip()
    last = max(rows, key=lambda r: r.mapTo(view, QPoint(0, 0)).y())
    assert last is flagged[0], "the card's reported channel drops to the bottom of its list"


def test_only_a_card_that_is_on_has_a_menu(qapp, owned_widgets):
    """Nothing to report, or to mark finished, before a game starts; every card's menu
    then carries the bell's own items (owner, 2026-12-01: mirrored)."""
    from streamselect.gui.game_card import GameCard
    g = GameDTO(1, "hockey", "NHL", "A", "B", START, 1, False, 1, (_feed("a", "ONE"),))
    early = owned_widgets.own(GameCard(g, UPCOMING, START - timedelta(hours=1), HOCKEY.usual_length))
    def texts(menu):
        return [a.text() for a in menu.actions() if not a.isSeparator()]
    assert texts(early.build_context_menu()) == texts(early.bell.build_menu()), "the bell's menu, no more"
    on = owned_widgets.own(GameCard(g, ON_NOW, START + timedelta(minutes=30), HOCKEY.usual_length))
    assert texts(on.build_context_menu()) == [
        "Mark as finished", "Nothing showing", "Not this game", *texts(on.bell.build_menu())], (
        "a one-channel card can report its channel; then the bell's menu")


def test_a_header_tooltip_names_the_list_it_collapses(games_db, qapp, owned_widgets):
    """Owner, 2026-11-13: "Fold these games" is terrible language — name the list,
    and say collapse (the app never says fold)."""
    from streamselect.gui.sports_view import _games_list_name
    assert _games_list_name("Tomorrow · Sat Nov 14") == "Tomorrow's games list"
    assert _games_list_name("Sun Nov 15") == "the games list for Sun Nov 15"
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    assert view.headers["hockey:NHL:on_now"].toolTip() == "Collapse the list of games on now"
    assert view.headers["sport:hockey"].toolTip() == "Collapse every Hockey list"
    view.headers["hockey:NHL:on_now"].clicked.emit()
    _settle(qapp)
    assert view.headers["hockey:NHL:on_now"].toolTip() == "Expand the list of games on now"
    tips = [w.toolTip() for w in view.findChildren(QWidget) if w.toolTip()]
    assert not [t for t in tips if "fold" in t.lower()], "a tooltip still says fold"


def _contrast(host, card) -> int:
    """Lightness range inside the card as painted into its parent (where an opacity
    effect applies): dimming blends the card into what is behind it, so its text
    and its background draw closer whatever the theme."""
    image = host.grab(card.geometry().adjusted(4, 4, -4, -4)).toImage()
    light = [QColor(image.pixel(x, y)).lightness()
             for x in range(0, image.width(), 2) for y in range(0, image.height(), 2)]
    return max(light) - min(light)


def test_a_card_whose_channel_is_reported_dims_and_flags_it_and_its_menu_is_ticked(qapp, owned_widgets):
    """Owner, 2026-11-13: "I marked it No picture but there's no indication I did
    anything" — the game doesn't hide, so it dims, flags the channel, ticks the menu."""
    from dataclasses import replace

    from streamselect.core.games.read import DIDNT_PLAY
    from streamselect.gui.game_card import GameCard
    plain = _feed("a", "ONE")
    bad = replace(plain, report="Reported once in NHL games: nothing showing. Listed last.", reported=(DIDNT_PLAY,))
    now = START + timedelta(minutes=30)

    def shown(feed):
        host = owned_widgets.own(QWidget())
        lay = QVBoxLayout(host)
        card = GameCard(GameDTO(1, "hockey", "NHL", "Colorado Avalanche", "Nashville Predators", START,
                                2, False, 1, (feed,)), ON_NOW, now, HOCKEY.usual_length, parent=host)
        lay.addWidget(card)
        host.show()
        qapp.processEvents()
        return host, card

    host_ok, ok = shown(plain)
    host_bad, flagged = shown(bad)
    assert ok.report_icon is None and ok.graphicsEffect() is None
    assert flagged.report_icon is not None and flagged.report_icon.isVisibleTo(host_bad)
    assert "nothing showing" in flagged.report_icon.toolTip()
    assert _contrast(host_bad, flagged) < _contrast(host_ok, ok) * 0.7, "the reported card is drawn dimmer"
    ticks = {a.text(): a.isChecked() for a in flagged.build_context_menu().actions()
             if a.isCheckable() and not a.text().startswith("Alert")}
    assert ticks == {"Nothing showing": True, "Not this game": False}, ticks
    assert not any(a.isChecked() for a in ok.build_context_menu().actions())


def test_a_ticked_report_is_taken_back_from_the_same_menu(games_db, qapp, owned_widgets):
    from streamselect.gui.game_card import ChannelRow
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    next(a for a in _card(view, "Sabres").build_context_menu().actions() if a.text() == "Nothing showing").trigger()
    _settle(qapp)
    assert _card(view, "Sabres").graphicsEffect() is None, (
        "another channel still works, so the card plays that one and stays bright")
    _card(view, "Sabres").more_chip.click()
    _settle(qapp)
    row = next(r for r in _card(view, "Sabres").findChildren(ChannelRow) if r.report_icon is not None)
    item = next(a for a in row.build_context_menu("NHL").actions() if a.text() == "Nothing showing")
    assert item.isChecked()
    item.trigger()
    _settle(qapp)
    assert all(r.report_icon is None for r in _card(view, "Sabres").findChildren(ChannelRow))


def test_no_picture_is_one_channel_not_its_package(qapp):
    """Owner, 2026-11-13: two false games sat on two slots of one package; a "No
    picture" on one slot flagged the whole package, the other slot's game and the
    working slots of real games with it."""
    from streamselect.core.games.read import CHANNEL_REPORTS, DIDNT_PLAY
    slot_11, slot_6 = _feed("slot11", "PACKAGE"), _feed("slot06", "PACKAGE")
    other = GameDTO(2, "hockey", "NHL", "C", "D", START, 2, False, 1, (slot_6,))
    prefs = {CHANNEL_REPORTS: {"slot11": [{"kind": DIDNT_PLAY, "at": START.isoformat(),
                                           "collection": slot_11.collection_key}]}}
    assert arrange_feeds(other, prefs, {}, START).playable[0].reported == ()
    mine = GameDTO(1, "hockey", "NHL", "A", "B", START, 2, False, 1, (slot_11,))
    assert arrange_feeds(mine, prefs, {}, START).playable[0].reported == (DIDNT_PLAY,)


def test_a_watch_of_that_channel_takes_a_report_back_and_a_sibling_slot_does_not(games_db):
    from streamselect.core.games.read import CHANNEL_REPORTS, DIDNT_PLAY, channel_history_key, load_watch_history
    from streamselect.core.playback_models import PlaybackEventDB
    with games_db.session_scope() as s:
        g = next(x for x in load_games(s, "hockey", set(), 1, 2) if x.team_a == "Buffalo Sabres")
        feed = g.playable[0]
        s.add(PlaybackEventDB(provider_id="p1", channel_id=feed.channel_id, title="t", outcome="started",
                              started_at=START + timedelta(hours=1), seconds_watched=600))
    with games_db.session_scope() as s:
        history = load_watch_history(s)
    assert history[channel_history_key(feed.channel_id)][0] == START + timedelta(hours=1)
    prefs = {CHANNEL_REPORTS: {feed.channel_id: [{"kind": DIDNT_PLAY, "at": START.isoformat()}]}}
    one = GameDTO(1, "hockey", "NHL", "A", "B", START, 2, False, 1, (feed,))
    assert arrange_feeds(one, prefs, history, START + timedelta(hours=2)).playable[0].reported == ()
    assert arrange_feeds(one, prefs, {}, START + timedelta(hours=2)).playable[0].reported == (DIDNT_PLAY,)


@pytest.mark.parametrize("seconds,minutes,taken_back", [
    (120, 5, False),     # a 2-minute try does not take a report back (it used to: 1 minute did)
    (360, 5, True),      # the default 5 minutes does
    (360, 10, False),    # the setting moves the line
    (None, 5, False),    # a play still running has not lasted yet
])
def test_only_watching_long_enough_takes_a_report_back(games_db, seconds, minutes, taken_back):
    """Owner, 2026-11-13: one minute was too short to take back "No picture"; a setting,
    default 5 min, kept apart from "counts as watched"."""
    from dataclasses import replace

    from streamselect.core.games.read import CHANNEL_REPORTS, DIDNT_PLAY, load_watch_history
    from streamselect.core.playback_models import PlaybackEventDB
    with games_db.session_scope() as s:
        g = next(x for x in load_games(s, "hockey", set(), 1, 2) if x.team_a == "Buffalo Sabres")
        feed = g.playable[0]
        s.add(PlaybackEventDB(provider_id="p1", channel_id=feed.channel_id, title="t", outcome="started",
                              started_at=START + timedelta(hours=1), seconds_watched=seconds))
    settings = {"hockey": replace(HOCKEY, report_back_min=minutes)}
    with games_db.session_scope() as s:
        history = load_watch_history(s, settings)
    prefs = {CHANNEL_REPORTS: {feed.channel_id: [{"kind": DIDNT_PLAY, "at": START.isoformat()}]}}
    one = GameDTO(1, "hockey", "NHL", "A", "B", START, 2, False, 1, (feed,))
    reported = arrange_feeds(one, prefs, history, START + timedelta(hours=2)).playable[0].reported
    assert reported == (() if taken_back else (DIDNT_PLAY,))
    if seconds and seconds >= HOCKEY.watched_after_s:
        assert history[feed.collection_key][0] is not None, "it still counts as watching"


def test_the_report_back_setting_is_on_the_sports_page_for_all_sports_only():
    from streamselect.core.games import tuning
    spec = tuning.BY_KEY["report_back"]
    assert tuning.defaults()["report_back"] == 5
    assert spec.settable_for(tuning.ALL) and not spec.settable_for("hockey")
    assert spec.group == tuning.WATCHING and spec.tip


def test_not_this_game_flags_the_card_but_does_not_dim_it(qapp, owned_widgets):
    """A channel that shows another game works; only "Nothing showing" on every channel dims."""
    from dataclasses import replace

    from streamselect.core.games.read import WRONG_CONTENT
    from streamselect.gui.game_card import GameCard
    feed = replace(_feed("a", "ONE"), report="Reported once in NHL games: not this game. Listed last.",
                   reported=(WRONG_CONTENT,))
    card = owned_widgets.own(GameCard(GameDTO(1, "hockey", "NHL", "A", "B", START, 2, False, 1, (feed,)),
                                      ON_NOW, START + timedelta(minutes=30), HOCKEY.usual_length))
    assert card.report_icon is not None and card.graphicsEffect() is None


def test_the_card_tooltip_names_its_channel_like_a_channel_row(qapp, owned_widgets):
    """Two cards from one package read the same; the tooltip says which channel (owner)."""
    from streamselect.gui.game_card import GameCard, PlayLine
    feed = GameFeedDTO("slot06", "NHL | 06 - 10pm C @ D", "PACKAGE", False, "clock", "p1", "US| PACKAGE")
    card = owned_widgets.own(GameCard(GameDTO(1, "hockey", "NHL", "C", "D", START, 2, False, 1, (feed,)),
                                      ON_NOW, START + timedelta(minutes=30), HOCKEY.usual_length))
    tip = card.findChild(PlayLine).toolTip()
    assert "NHL | 06 - 10pm C @ D" in tip and "US| PACKAGE" in tip, tip


# ── event alerts: the bell (SV-Q24-Q26, Q42) ──────────────────────────────

def test_an_alert_rule_matches_one_event_either_side_or_the_pair():
    from streamselect.core.games.alerts import EITHER_SIDE, THESE_TWO, THIS_EVENT, rule_for
    g = GameDTO(1, "hockey", "NHL", "Buffalo Sabres", "Chicago Blackhawks", START, 1, False, 2, ())
    later = GameDTO(2, "hockey", "NHL", "Buffalo Sabres", "Chicago Blackhawks", START + timedelta(days=9), 1, False, 2, ())
    other = GameDTO(3, "hockey", "NHL", "Buffalo Sabres", "Dallas Stars", START, 1, False, 2, ())
    this = rule_for(THIS_EVENT, g)
    assert this.matches(g) and not this.matches(later)
    pair = rule_for(THESE_TWO, g)
    assert pair.matches(later) and not pair.matches(other)
    team = rule_for(EITHER_SIDE, g, "Buffalo Sabres")
    assert team.matches(other) and team.label == "Buffalo Sabres" and team.detail == "every event"


def test_the_bell_sets_an_alert_for_this_event_and_lights(games_db, qapp, owned_widgets):
    from streamselect.core.games.alerts import load_alerts
    view = _view(games_db, qapp, owned_widgets, START - timedelta(hours=3))   # still to come

    def row(team):
        return next(r for r in view.rows if team in r.text())
    assert not row("Sabres").bell.covering
    row("Sabres").bell.click()
    _settle(qapp)
    with games_db.session_scope(commit=False) as s:
        [rule] = load_alerts(s)
    assert rule.event and rule.sides == ("Buffalo Sabres", "Chicago Blackhawks")
    assert row("Sabres").bell.covering and "Alert set" in row("Sabres").bell.toolTip()
    assert not row("Dallas").bell.covering, "only that event"
    row("Sabres").bell.click()              # click again: off
    _settle(qapp)
    with games_db.session_scope(commit=False) as s:
        assert load_alerts(s) == []


def test_a_live_games_bell_offers_team_and_rematch_alerts_on_a_left_click(
        games_db, qapp, owned_widgets, monkeypatch):
    """Owner, 2026-11-14: a left click on a LIVE card's bell set an alert for a game that
    had already started, which can never fire. It now opens the teams / rematch menu,
    as a finished game's bell does, and sets nothing by itself."""
    from PyQt6.QtWidgets import QMenu

    from streamselect.core.games.alerts import load_alerts
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    bell = _card(view, "Sabres").bell
    labels = [a.text() for a in bell.build_menu().actions()]
    assert labels and not any("this event" in t for t in labels), labels
    assert any("every Buffalo Sabres event" in t for t in labels)
    opened = []
    monkeypatch.setattr(QMenu, "exec", lambda self, *a: opened.append(self))
    bell.click()
    _settle(qapp)
    assert opened, "a left click opens the menu"
    with games_db.session_scope(commit=False) as s:
        assert load_alerts(s) == [], "no alert for a game already under way"
    assert "teams' next events" in bell.toolTip()


def test_a_team_alert_lights_every_event_of_that_team_and_says_alert_on_before_it_starts(
        games_db, qapp, owned_widgets):
    view = _view(games_db, qapp, owned_widgets, START - timedelta(hours=3))   # both still to come
    sabres_row = next(r for r in view.rows if "Sabres" in r.text())
    menu = sabres_row.bell.build_menu()
    next(a for a in menu.actions() if a.text() == "Alert me for every Buffalo Sabres event").trigger()
    _settle(qapp)
    sabres_row = next(r for r in view.rows if "Sabres" in r.text())
    dallas_row = next(r for r in view.rows if "Dallas" in r.text())
    assert sabres_row.bell.covering and not dallas_row.bell.covering
    line = sabres_row.parentWidget()
    assert any(lbl.text() == "ALERT ON" for lbl in line.findChildren(QLabel))
    checked = [a.text() for a in sabres_row.bell.build_menu().actions() if a.isChecked()]
    assert checked == ["Alert me for every Buffalo Sabres event"]


# ── event alert notices (SV-Q43) ──────────────────────────────────────────

def test_an_alerted_event_is_announced_once_before_and_once_at_its_start():
    from streamselect.core.games.alerts import THIS_EVENT, due_notices, rule_for
    g = GameDTO(1, "hockey", "NHL", "A", "B", START, 1, False, 2, ())
    other = GameDTO(2, "hockey", "NHL", "C", "D", START, 1, False, 2, ())
    alerts = [rule_for(THIS_EVENT, g)]
    sent: set = set()
    early = due_notices([g, other], alerts, START - timedelta(minutes=20), 15, sent)
    assert early == []
    lead = due_notices([g, other], alerts, START - timedelta(minutes=14), 15, sent)
    assert [(t) for _k, _g, t in lead] == ["Starting in 14 minutes"]
    sent |= {k for k, _g, _t in lead}
    assert due_notices([g], alerts, START - timedelta(minutes=10), 15, sent) == [], "once"
    start = due_notices([g], alerts, START + timedelta(minutes=1), 15, sent)
    assert [t for _k, _g, t in start] == ["Starting now"]
    assert [t for _k, _g, t in due_notices([g], alerts, START - timedelta(minutes=5), 0, set())] == [], \
        "a lead of 0 sends only the start notice"


def test_the_notifier_shows_the_notice_with_play_on_the_cards_channel(games_db, qapp):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from streamselect.core.config import Config
    from streamselect.core.games.alerts import THIS_EVENT, add_alert, rule_for
    from streamselect.core.games.read import load_games
    from streamselect.gui.event_alert_notifier import EventAlertNotifier
    with games_db.session_scope() as s:
        sabres = next(g for g in load_games(s, "hockey", set(), 1, 1) if g.team_a == "Buffalo Sabres")
        add_alert(s, rule_for(THIS_EVENT, sabres))

    def run_query(fn, cb, **_):
        with games_db.session_scope(commit=False) as s:
            res = fn(RepositoryFactory(s))
        cb(res)

    host = attach_data(SimpleNamespace(_run_query=run_query, config=Config(),
                                       notification_manager=MagicMock()), games_db)
    played = []
    notifier = EventAlertNotifier(host, played.append, clock=lambda: START - timedelta(minutes=10))
    notifier.check()
    notifier.check()
    assert host.notification_manager.show.call_count == 1, "once"
    kw = host.notification_manager.show.call_args.kwargs
    assert kw["title"] == "Starting in 10 minutes" and "Buffalo Sabres vs Chicago Blackhawks" in kw["message"]
    [(label, play)] = kw["actions"]
    play()
    assert label == "Play" and played == ["a1"]


def test_the_alert_check_runs_at_start_not_one_poll_later(games_db, qapp):
    """Owner, 2026-11-17: the tray took 20-25 s to show a live alerted game after
    launch — the first check waited a whole 30 s poll. It runs once at start."""
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from streamselect.core.config import Config
    from streamselect.core.games.alerts import THIS_EVENT, add_alert, rule_for
    from streamselect.core.games.read import load_games
    from streamselect.gui.event_alert_notifier import EventAlertNotifier
    with games_db.session_scope() as s:
        sabres = next(g for g in load_games(s, "hockey", set(), 1, 1) if g.team_a == "Buffalo Sabres")
        add_alert(s, rule_for(THIS_EVENT, sabres))

    def run_query(fn, cb, **_):
        with games_db.session_scope(commit=False) as s:
            res = fn(RepositoryFactory(s))
        cb(res)

    host = attach_data(SimpleNamespace(_run_query=run_query, config=Config(),
                                       notification_manager=MagicMock()), games_db)
    notifier = EventAlertNotifier(host, lambda _cid: None, clock=lambda: LIVE_AT)
    updates = []
    notifier.updated.connect(lambda: updates.append([i.live for i in notifier.upcoming]))
    try:
        notifier.start()
        assert not updates, "not synchronously inside start()"
        qapp.processEvents()
        assert updates == [[True]], "the live game is known as soon as the event loop runs"
    finally:
        notifier.shutdown()


# ── the games list, rev 5 (SV-Q44-Q52) ────────────────────────────────────

def _later_view(games_db, qapp, owned_widgets, *, shift=None, league=None):
    """Both seeded games still to come; optionally move the second an hour later
    (a second start-time group) or into another league."""
    from dataclasses import replace
    view = _view(games_db, qapp, owned_widgets, START - timedelta(minutes=30))
    if shift or league:
        a, b = sorted(view._raw, key=lambda g: g.title)
        b = replace(b, start_utc=b.start_utc + (shift or timedelta()), league=league or b.league)
        view._raw = [a, b]
        view._render()
        _settle(qapp)
    return view


def test_with_nothing_on_there_is_no_on_now_band_and_the_days_follow_the_sport(
        games_db, qapp, owned_widgets):
    """Owner, 2026-11-17: "On now 0" with a "Next:" line was wasted space, and the
    next game is the first row of the day listed right below."""
    view = _later_view(games_db, qapp, owned_widgets)
    assert "hockey:NHL:on_now" not in view.headers
    shown = [w.text() for w in view.findChildren(QLabel) if w.isVisible()]
    assert not [t for t in shown if t.startswith("Next:") or "on right now" in t], shown
    days = [k for k in view.headers if k.startswith("hockey:NHL:day:")]
    assert days, "the coming games are still listed"
    banner = view.headers["hockey:league:NHL"]
    first_day = min((view.headers[k] for k in days), key=lambda h: h.mapTo(view, QPoint(0, 0)).y())
    gap = first_day.mapTo(view, QPoint(0, 0)).y() - (banner.mapTo(view, QPoint(0, 0)).y() + banner.height())
    assert 0 <= gap < first_day.height(), f"the first day sits right under the league's banner ({gap} px)"


def _lines(view):
    from streamselect.gui.game_card import GameLine
    return [r.parentWidget() for r in view.rows if isinstance(r.parentWidget(), GameLine)]


def test_a_start_time_is_shown_once_and_every_title_starts_at_the_same_x(games_db, qapp, owned_widgets):
    view = _later_view(games_db, qapp, owned_widgets)
    lines = _lines(view)
    assert len(lines) == 2
    assert [ln.time.text() for ln in lines] == [lines[0]._when, ""], "one time for the group"
    xs = {r.mapTo(view, QPoint(0, 0)).x() for r in view.rows}
    assert len(xs) == 1, f"titles start together: {xs}"
    assert all(ln.time.width() > 0 and ln.time.width() == lines[0].time.width() for ln in lines)
    assert all(" · NHL" not in r.text() and r.text() == r.text().strip() for r in view.rows), (
        "a row is the title alone: the sport header names the league")


def test_hovering_a_row_shows_its_own_time_muted_in_its_empty_cell(games_db, qapp, owned_widgets):
    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QEnterEvent
    from streamselect.gui import theme
    view = _later_view(games_db, qapp, owned_widgets)
    second = _lines(view)[1]
    QApplication = type(qapp)
    QApplication.sendEvent(second, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
    assert second.time.text() == second._when
    assert _paints(second.time, QColor(theme.COLOR_MUTED_2), tol=12), "muted, not the group's time"
    assert not _paints(second.time, QColor(theme.COLOR_TEXT), tol=6)
    QApplication.sendEvent(second, QEvent(QEvent.Type.Leave))
    assert second.time.text() == ""
    assert second._when in view.rows[1].toolTip(), "the tooltip carries the time too"


def test_every_other_start_time_group_is_faintly_tinted(games_db, qapp, owned_widgets):
    view = _later_view(games_db, qapp, owned_widgets, shift=timedelta(hours=1))
    lines = _lines(view)
    assert [bool(ln.time.text()) for ln in lines] == [True, True], "two groups, a time each"
    from collections import Counter

    def fill(widget) -> QColor:          # the colour most of the widget is painted
        image = view.grab(widget.geometry().translated(widget.parentWidget().mapTo(view, QPoint(0, 0))))
        image = image.toImage()
        return QColor(Counter(image.pixel(x, y) for x in range(0, image.width(), 3)
                              for y in range(image.height())).most_common(1)[0][0])
    groups = [ln.parentWidget() for ln in lines]
    shade = [fill(g) for g in groups]
    assert shade[0].rgb() != shade[1].rgb(), "the second group is tinted"
    def apart(a: QColor, b: QColor) -> int:
        return abs(a.red() - b.red()) + abs(a.green() - b.green()) + abs(a.blue() - b.blue())
    # A day's heading inside a league frame has no band to compare with: faint = a
    # few levels per channel at most.
    assert 0 < apart(shade[1], shade[0]) <= 24, f"faint: {shade[0].name()} {shade[1].name()}"
    day = view.headers[next(k for k in view.headers if ":day:" in k)]
    ground = fill(day)
    assert apart(shade[0], ground) > 0 and shade[1].rgb() == ground.rgb(), (
        "the FIRST group is tinted, so it stands apart from the heading above it (owner, 2026-11-18)")


def test_the_day_header_says_today(games_db, qapp, owned_widgets):
    view = _later_view(games_db, qapp, owned_widgets)
    key = next(k for k in view.headers if ":day:" in k)
    assert view.headers[key].findChild(GroupHeading).label.text().startswith("Today")


def test_a_lone_leagues_card_has_no_league_line(games_db, qapp, owned_widgets):
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    assert view.cards and all(c.meta is None for c in view.cards)
    assert not [lb for c in view.cards for lb in c.findChildren(QLabel) if lb.text() == "NHL"]


def test_two_leagues_in_a_sport_each_get_a_heading_and_name_themselves_on_cards(
        games_db, qapp, owned_widgets):
    view = _later_view(games_db, qapp, owned_widgets, league="AHL")
    assert "hockey:league:AHL" in view.headers and "hockey:league:NHL" in view.headers
    nhl, ahl = (view.headers[f"hockey:league:{lg}"].mapTo(view, QPoint(0, 0)).y() for lg in ("NHL", "AHL"))
    assert ahl < nhl, "leagues in name order"


def test_by_time_lists_every_sport_together_and_rows_name_sport_and_league(games_db, qapp, owned_widgets):
    view = _later_view(games_db, qapp, owned_widgets)
    assert view.order_button.text() == "By sport"
    view.order_button.click()
    _settle(qapp)
    assert view.config.sports_view_state["order"] == "time"
    assert view.order_button.text() == "By time"
    assert "sport:hockey" not in view.headers and "all:on_now" not in view.headers, \
        "nothing on: no On now band"
    for line in _lines(view):
        assert "Hockey · NHL" in [lb.text() for lb in line.findChildren(QLabel)]
    view.order_button.click()
    _settle(qapp)
    assert "sport:hockey" in view.headers


def _paints(widget, color: QColor, tol: int = 30) -> bool:
    """Some text pixel of *widget* is *color* (anti-aliased edges aside)."""
    image = widget.grab().toImage()
    return any(_near(QColor(image.pixel(x, y)), color, tol)
               for x in range(image.width()) for y in range(image.height()))


def test_an_alerted_game_reads_like_a_watch_list_match(games_db, qapp, owned_widgets):
    from streamselect.gui import theme
    accent = QColor(theme.COLOR_ACCENT_HOVER)
    view = _later_view(games_db, qapp, owned_widgets)
    sabres = next(r for r in view.rows if "Sabres" in r.text())
    assert not _paints(sabres, accent)
    next(a for a in sabres.bell.build_menu().actions()
         if a.text() == "Alert me for every Buffalo Sabres event").trigger()
    _settle(qapp)
    sabres = next(r for r in view.rows if "Sabres" in r.text())
    dallas = next(r for r in view.rows if "Dallas" in r.text())
    assert _paints(sabres, accent), "the guide's watch-list colour"
    assert not _paints(dallas, accent)

    live = _view(games_db, qapp, owned_widgets, LIVE_AT)
    card = _card(live, "Sabres")
    other = next(c for c in live.cards if "Sabres" not in c.game.title)
    assert _paints(card.title, accent)
    assert not _paints(other.title, accent)


def test_finished_games_all_from_an_earlier_day_still_say_which_day(games_db, qapp, owned_widgets):
    """Owner, 2026-11-14: last night's game sat under Finished as a bare "9:05 PM",
    which read as tonight's."""
    later = START + timedelta(hours=23)
    assert to_local(later).date() > to_local(START).date(), "the clock is on the next local day"
    view = _view(games_db, qapp, owned_widgets, later)
    view._toggle_fold("hockey:NHL:finished")
    _settle(qapp)
    days = [k for k in view.headers if k.startswith("hockey:NHL:finished:")]
    assert len(days) == 1 and view.rows
    assert view.headers[days[0]].findChild(GroupHeading).label.text().startswith("Yesterday")


def _text_x(widget, view) -> int:
    """Where *widget*'s painted text starts, in the view's coordinates."""
    image = widget.grab().toImage()
    bg = QColor(image.pixel(image.width() - 1, 1))
    for x in range(image.width()):
        if any(abs(QColor(image.pixel(x, y)).lightness() - bg.lightness()) > 60
               for y in range(image.height())):
            return widget.mapTo(view, QPoint(x, 0)).x()
    raise AssertionError("no text drawn")


def test_finished_titles_start_where_todays_do(games_db, qapp, owned_widgets):
    """Owner report, 2026-11-14: an earlier day's (plain text) title sat a few pixels
    right of the clickable ones."""
    _copy_game_a_day_earlier(games_db, "Buffalo Sabres")
    view = _view(games_db, qapp, owned_widgets, START + timedelta(hours=4))
    view._toggle_fold("hockey:NHL:finished")
    _settle(qapp)
    past = next(r for r in view.rows if "Ottawa Senators" in r.text())
    today = next(r for r in view.rows if r.text() and "Ottawa Senators" not in r.text())
    assert abs(_text_x(past, view) - _text_x(today, view)) <= 1


def test_a_channel_lists_epg_and_quality_chips_line_up_and_quality_is_unfilled(qapp, owned_widgets):
    """Owner report, 2026-11-14: the quality chips were solid fills in colours the app
    doesn't use for them, and a row without one let its EPG chip slide right."""
    from streamselect.gui import theme
    from streamselect.gui.game_card import ChannelList
    feeds = (GameFeedDTO("c1", "One", "C", True, "guide", "p", "C1", "US", "HD"),
             GameFeedDTO("c2", "Two", "C", True, "guide", "p", "C2", "US", ""),
             GameFeedDTO("c3", "Three", "C", False, "clock", "p", "C3", "US", "FHD",
                         package_quality=("RAW",)),
             GameFeedDTO("c4", "Four", "C", False, "clock", "p", "C4", "US", ""))
    game = GameDTO(1, "hockey", "NHL", "A", "B", START, 1, False, 2, feeds)
    lst = owned_widgets.own(ChannelList(game, preferred_key=None, playing_id=None, show_hidden=False))
    lst.resize(600, 200)
    lst.show()
    qapp.processEvents()

    def chips(row, text):
        return [w for w in row.findChildren((QLabel, QPushButton)) if w.text() == text and w.isVisible()]
    epg_x = {chips(r, "EPG")[0].mapTo(lst, QPoint(0, 0)).x() for r in lst.rows if chips(r, "EPG")}
    quality_x = {w.mapTo(lst, QPoint(0, 0)).x() for r in lst.rows
                 for w in chips(r, "HD") + chips(r, "FHD")}
    raw_row = lst.rows[2]
    raw = chips(raw_row, "RAW")[0]
    assert 0 <= raw.geometry().left() - raw_row.name.geometry().right() <= 12, (
        "a codec word sits right after the title (owner, 2026-11-14)")
    assert len(epg_x) == 1, f"EPG chips line up: {epg_x}"
    assert len(quality_x) == 1, f"quality chips line up, with or without EPG: {quality_x}"
    hd = chips(lst.rows[0], "HD")[0]
    img = hd.grab().toImage()
    inside = QColor(img.pixel(img.width() // 2, 2))
    assert inside.alpha() == 0 or not _near(inside, QColor(theme.COLOR_QUALITY_HD), 30), "no fill"
    assert _paints(hd, QColor(theme.COLOR_QUALITY_OUTLINE_HD)), "the tier colour is in the text"


def test_a_channel_measured_while_playing_shows_its_measured_quality(games_db, qapp, owned_widgets):
    """Owner report, 2026-11-14: after playing a channel (1080p, 30 fps) its row still
    showed only what the name claimed. A measurement outranks the name, with the mark."""
    from streamselect.core.repositories.stream_info import StreamInfoRepository
    from streamselect.gui.game_card import ChannelList
    with games_db.session_scope(commit=False) as s:
        game = load_games(s, "hockey", set())[0]
    measured_id = game.playable[0].channel_id
    with games_db.session_scope() as s:
        StreamInfoRepository(s).upsert(measured_id, {"video": {"width": 1920, "height": 1080, "fps": 30},
                                                     "audio": [], "subs": []}, source="played")
    with games_db.session_scope(commit=False) as s:
        game = next(g for g in load_games(s, "hockey", set()) if g.title == game.title)
    feed = next(f for f in game.feeds if f.channel_id == measured_id)
    assert feed.quality == "FHD" and feed.verified
    assert not any(f.verified for f in game.feeds if f.channel_id != measured_id)
    lst = owned_widgets.own(ChannelList(game, preferred_key=None, playing_id=None, show_hidden=False))
    lst.show()
    qapp.processEvents()
    row = next(r for r in lst.rows if r.feed.channel_id == measured_id)
    chip = next(b for b in row.findChildren(QPushButton) if b.text() == "FHD")
    assert not chip.icon().isNull(), "the measured mark"
    assert chip.toolTip().startswith("Measured while playing")


def test_a_game_reads_away_at_home_only_when_a_listing_says_so():
    g = GameDTO(1, "hockey", "NHL", "Carolina Hurricanes", "Seattle Kraken", START, 1, False, 2, ())
    assert g.sides == ("Carolina Hurricanes", "vs", "Seattle Kraken")
    home = replace_game(g, home="Carolina Hurricanes")
    assert home.sides == ("Seattle Kraken", "at", "Carolina Hurricanes")
    assert home.matchup == "Seattle Kraken at Carolina Hurricanes"
    assert home.title == g.title, "identity (alerts, reports) keeps the alphabetical pair"


def replace_game(g, **kw):
    from dataclasses import replace
    return replace(g, **kw)


def test_a_card_stacks_the_two_sides_centred_with_the_joiner_between(qapp, owned_widgets):
    """Owner, 2026-11-14 (SV-Q61-Q65): one team per line, centred, "—— vs ——"."""
    from streamselect.gui.game_card import GameCard
    feed = GameFeedDTO("c1", "One", "C", False, "clock", "p", "C1", "US", "")
    g = GameDTO(1, "hockey", "NHL", "Columbus Blue Jackets", "Philadelphia Flyers", START, 1, False, 2,
                (feed,), home="Columbus Blue Jackets")
    card = owned_widgets.own(GameCard(g, ON_NOW, LIVE_AT, HOCKEY.usual_length))
    card.show()
    qapp.processEvents()
    first, second = card.title.sides
    assert (first.text(), second.text()) == ("Philadelphia Flyers", "Columbus Blue Jackets")
    words = [lb.text() for lb in card.title.findChildren(QLabel) if lb not in card.title.sides]
    assert words == ["at"]

    image = card.grab().toImage()
    bg = QColor(image.pixel(card.width() // 2, 4))

    def ink_span(label):      # leftmost and rightmost painted text column in the label's band
        top = label.mapTo(card, QPoint(0, 0)).y()
        xs = [x for y in range(top, top + label.height()) for x in range(4, image.width() - 4)
              if abs(QColor(image.pixel(x, y)).lightness() - bg.lightness()) > 60]
        return min(xs), max(xs)
    (l1, r1), (l2, r2) = ink_span(first), ink_span(second)
    assert l1 != l2, "different lengths, so a left-aligned pair would start together"
    assert abs((l1 + r1) - (l2 + r2)) <= 4, "both lines share one centre"
    assert abs((l1 + r1) // 2 - card.width() // 2) <= 8, "centred on the card"
    assert first.mapTo(card, QPoint(0, 0)).y() < second.mapTo(card, QPoint(0, 0)).y()


def test_the_league_logo_is_painted_barely_there_behind_the_card(qapp, owned_widgets):
    from PyQt6.QtGui import QPixmap
    from streamselect.gui import theme
    from streamselect.gui.game_card import GameCard
    feed = GameFeedDTO("c1", "One", "C", False, "clock", "p", "C1", "US", "")
    g = GameDTO(1, "hockey", "NHL", "A", "B", START, 1, False, 2, (feed,))
    logo = QPixmap(100, 100)
    logo.fill(QColor("#ff0000"))
    plain = owned_widgets.own(GameCard(g, ON_NOW, LIVE_AT, HOCKEY.usual_length))
    marked = owned_widgets.own(GameCard(g, ON_NOW, LIVE_AT, HOCKEY.usual_length, league_logo=logo))
    for c in (plain, marked):
        c.show()
    qapp.processEvents()
    x = marked.title.geometry().center().x() - 45     # inside the logo, on bare card
    y = marked.title.geometry().top() - 4
    a, b = QColor(plain.grab().toImage().pixel(x, y)), QColor(marked.grab().toImage().pixel(x, y))
    assert b.red() > a.red(), "the logo is drawn"
    assert b.red() - a.red() <= 255 * theme.LEAGUE_MARK_OPACITY + 3, "barely: the theme's strength"


def test_later_rows_read_away_at_home(games_db, qapp, owned_widgets):
    from dataclasses import replace
    view = _later_view(games_db, qapp, owned_widgets)
    view._raw = [replace(g, home=g.team_a) for g in view._raw]
    view._render()
    _settle(qapp)
    assert all(" at " in r.text() for r in view.rows)


def test_rows_under_a_finished_day_line_up_under_its_heading_text(games_db, qapp, owned_widgets):
    """Owner reports, 2026-11-14: yesterday's game sat flush left under Finished, then
    one step in but still not under the word "Yesterday"."""
    view = _view(games_db, qapp, owned_widgets, START + timedelta(hours=23))
    view._toggle_fold("hockey:NHL:finished")
    _settle(qapp)
    day = next(k for k in view.headers if k.startswith("hockey:NHL:finished:"))
    words = view.headers[day].findChild(GroupHeading).label
    words_x = words.mapTo(view, QPoint(0, 0)).x()
    lines = _lines(view)
    assert lines
    first = next(ln for ln in lines if ln.time.text())
    # The painted time itself starts under the heading's first letter (both measured as ink).
    assert abs(_ink_x(first.time, view) - _ink_x(words, view)) <= 2, (
        _ink_x(first.time, view), _ink_x(words, view))


def _ink_x(label, view) -> int:
    """Where a label's painted text starts, read off the VIEW's image (a lone
    label's grab has no background to compare against)."""
    image = view.grab().toImage()
    top = label.mapTo(view, QPoint(0, 0))
    bg = QColor(image.pixel(top.x() - 2, top.y() + label.height() // 2))
    for x in range(top.x(), top.x() + label.width()):
        if any(abs(QColor(image.pixel(x, y)).lightness() - bg.lightness()) > 30
               for y in range(top.y(), top.y() + label.height())):
            return x
    raise AssertionError("no text drawn")


# ── the channel row, rev 8 (SV-Q68-Q80) ───────────────────────────────────

def _row_feed(cid, **kw):
    base = {"channel_id": cid, "name": cid, "collection": "C", "from_guide": False, "time_from": "clock",
            "provider_id": "p", "channel_collection": "SWEDEN VIAPLAY PPV VIP", "region": "SWE"}
    base.update(kw)
    return GameFeedDTO(**base)


def test_a_rows_title_is_the_channel_for_guide_channels_and_the_package_for_events():
    """Owner, 2026-11-14: "the EPG regular channels should have the regular channel
    names. Not the package"; a package that is only a country reads as the country."""
    guide = _row_feed("g", from_guide=True, own_name="V SPORT 1 HD", package="NORWAY SPORT",
                  channel_collection="NORWAY SPORT HD & HEVC", region="NOR")
    event = _row_feed("e", own_name="NHL CAROLINA vs SEATTLE (SE)", package="SWEDEN VIAPLAY PPV VIP")
    country = _row_feed("c", package="DE| GERMANY", channel_collection="DE| GERMANY HEVC", region="DE")
    assert guide.title == "V SPORT 1 HD"
    assert event.title == "VIAPLAY PPV VIP"
    assert country.title == "Germany"


def test_one_tier_then_codec_words_and_a_measurement_wins():
    claimed = _row_feed("a", quality="HD", package_quality=("HD", "HEVC"))
    assert (claimed.tier, claimed.codecs) == ("HD", ("HEVC",))
    measured = _row_feed("b", quality="FHD", verified=True, package_quality=("HD", "RAW"))
    assert (measured.tier, measured.codecs) == ("FHD", ("RAW",))


def test_look_alike_rows_get_a_note_that_never_repeats_a_chip():
    """Owner: "ENG after VIAPLAY PPV VIP is useless … the same information in a worse
    way than the EN chip"; NBC rows differ by city."""
    from streamselect.core.games.read import look_alike_details
    a = _row_feed("a", own_name="NHL CAROLINA vs SEATTLE (ENG)", language="EN")
    b = _row_feed("b", own_name="NHL CAROLINA vs SEATTLE (SE) Sat 14 Nov 19:04", language="EN")
    seattle = _row_feed("s", from_guide=True, own_name="NBC 5 SEATTLE WA (KING)", region="US",
                    channel_collection="US| NBC NETWORK")
    portland = _row_feed("p", from_guide=True, own_name="NBC 8 PORTLAND OR (KGW)", region="US",
                     channel_collection="US| NBC NETWORK")
    same1, same2 = _row_feed("x", own_name="Kraken @ Hurricanes"), _row_feed("y", own_name="Kraken @ Hurricanes")
    lone = _row_feed("z", package="SWEDEN TELIA PLAY")
    out = {f.channel_id: f.detail for f in look_alike_details([a, b, seattle, portland, same1, same2, lone])}
    assert "ENG" not in out["a"] and out["b"] == "SE", out
    assert out["s"] == "" and out["p"] == "", "their titles already differ"
    assert (out["x"], out["y"]) == ("#1", "#2")
    assert out["z"] == ""


def test_the_row_puts_language_first_and_region_epg_tier_fps_in_columns(qapp, owned_widgets):
    from streamselect.gui.game_card import ChannelList
    feeds = (_row_feed("m", quality="FHD", verified=True, language="EN", fps="30fps"),
             _row_feed("g", from_guide=True, own_name="TV3 SPORT", region="DEN", quality="HD",
                   channel_collection="DENMARK SPORT HD & HEVC", package_quality=("HD", "HEVC")),
             _row_feed("n", region="US", channel_collection="US| NHL PACKAGE"))
    game = GameDTO(1, "hockey", "NHL", "A", "B", START, 1, False, 2, feeds)
    lst = owned_widgets.own(ChannelList(game, preferred_key=None, playing_id=None, show_hidden=False))
    lst.resize(800, 120)
    lst.show()
    qapp.processEvents()

    def x_of(row, text):
        hits = [w for w in row.findChildren((QLabel, QPushButton)) if w.text() == text and w.isVisible()]
        return hits[0].mapTo(lst, QPoint(0, 0)).x() if hits else None
    measured, guide, plain = lst.rows
    assert x_of(measured, "EN") < measured.name.mapTo(lst, QPoint(0, 0)).x(), "a measured language leads"
    assert x_of(guide, "EN") is None, "never a guessed language"
    names_x = {r.name.mapTo(lst, QPoint(0, 0)).x() for r in lst.rows}
    assert len(names_x) == 1, "titles line up: the language column is held on every row"
    regions = {x_of(r, t) for r, t in ((measured, "SWE"), (guide, "DEN"), (plain, "US"))}
    assert len(regions) == 1 and regions.pop() > 400, "region is a column at the right"
    assert x_of(guide, "HEVC") < x_of(guide, "DEN"), "a codec word sits by the title"
    assert x_of(measured, "FHD") == x_of(guide, "HD"), "tiers form a column"
    assert x_of(measured, "30fps") > x_of(measured, "FHD")



# ── the card you're watching (SV-Q81-Q83) ────────────────────────────────

def _watched_card(qapp, owned_widgets, *, expanded):
    from streamselect.gui.game_card import GameCard
    feed = _row_feed("w", quality="HD", verified=True, fps="60fps", bitrate_kbps=6649,
                     channel_collection="US| NHL PACKAGE", region="US")
    other = _row_feed("o", channel_collection="CA| SPORTSNET", region="CA")
    g = GameDTO(1, "hockey", "NHL", "A", "B", START, 1, False, 2, (feed, other))
    card = owned_widgets.own(GameCard(g, ON_NOW, LIVE_AT, HOCKEY.usual_length, expanded=expanded,
                                      playing_id="w"))
    plain = owned_widgets.own(GameCard(g, ON_NOW, LIVE_AT, HOCKEY.usual_length, expanded=expanded))
    for c in (card, plain):
        c.show()
    qapp.processEvents()
    return card, plain


def _border(card):
    image = card.grab().toImage()
    y = card.height() // 2
    return [QColor(image.pixel(x, y)) for x in range(6)]


def test_a_closed_card_you_are_watching_says_watching_and_nothing_else(qapp, owned_widgets):
    """Owner, 2026-11-14: "Maybe it should just say PLAYING … and the channel in the card
    disappears completely"; WATCHING, so it can't read as the game (SV-Q83)."""
    from streamselect.gui import theme
    card, plain = _watched_card(qapp, owned_widgets, expanded=False)
    words = [w.text() for w in card.play_line.findChildren((QLabel, QPushButton)) if w.isVisible()]
    assert "WATCHING" in words and "NHL PACKAGE" not in words and "US" not in words, words
    assert not card.measured_chips, "no room on a closed card for the measured chips"
    green = QColor(theme.COLOR_OK)
    assert sum(_near(c, green) for c in _border(card)) >= 2, "a green outline, thicker than one pixel"
    assert not any(_near(c, green) for c in _border(plain))


def test_the_open_card_you_are_watching_shows_bitrate_quality_and_fps(qapp, owned_widgets):
    card, _plain = _watched_card(qapp, owned_widgets, expanded=True)
    shown = [w.text() for w in card.play_line.findChildren(QPushButton) if w.isVisible()]
    assert shown[:3] == ["6.6 Mb/s", "HD", "60fps"], shown
    card.set_live_bitrate(5120)
    assert card.bitrate_chip.text() == "5.1 Mb/s"


def test_the_live_bitrate_is_averaged_across_polls(games_db, qapp, owned_widgets):
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    _card(view, "Sabres").more_chip.click()
    _settle(qapp)
    cid = _card(view, "Sabres").top_feed.channel_id
    view.set_playing(cid)
    _settle(qapp)
    for bits in (4_000_000, 6_000_000, 8_000_000):
        view.set_playing(cid, bits)
    card = _card(view, "Sabres")
    assert card.bitrate_chip is not None and card.bitrate_chip.text() == "6.0 Mb/s"


def test_header_counts_are_outlined_chips_and_each_league_is_a_chip(games_db, qapp, owned_widgets):
    """Owner, 2026-11-17: the bands' counts take a bold outlined chip (not
    clickable, it only stands out); the sport's heading has one outlined chip per
    league with games, and a league with games on now carries the live mark and
    how many — "NHL (•) 2". A league with nothing listed has no chip."""
    from streamselect.gui.icon_utils import label_role
    later = _later_view(games_db, qapp, owned_widgets)
    heading = later.headers[next(k for k in later.headers if ":day:" in k)].findChild(GroupHeading)
    chip = heading.count_label
    view = later
    assert isinstance(chip, QPushButton) and chip.text() == "2" and chip.font().bold()
    assert chip.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents), "not clickable"
    assert "border" in chip.styleSheet(), "outlined"
    assert chip.mapTo(view, QPoint(0, 0)).x() > heading.label.mapTo(view, QPoint(0, 0)).x() \
        + heading.label.width() - 1, "after its label"

    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    on_now = view.headers["hockey:NHL:on_now"].findChild(GroupHeading)
    assert on_now.count_label.isHidden(), (
        "On now has no count: the league chip says how many (owner, 2026-11-18)")
    assert list(view.league_chips) == [("hockey", "NHL")], "one chip, for the one league with games"
    nhl = view.league_chips[("hockey", "NHL")]
    assert nhl.name_label.text() == "NHL"
    assert label_role(nhl.icon_label) == "live" and nhl.count_label.text() == "2"
    assert nhl.count_label.font().bold() and not nhl.name_label.font().bold()
    assert nhl.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    xs = [w.mapTo(view, QPoint(0, 0)).x() for w in (nhl.name_label, nhl.icon_label, nhl.count_label)]
    assert xs == sorted(xs), "name, then the live mark, then the number"
    assert nhl.rect().contains(nhl.count_label.geometry()), "all inside the one outline"
    assert nhl.parentWidget().toolTip() == "Hide the NHL games", "the chip is a show/hide control"
    band_texts = [w.text() for w in view.headers["sport:hockey"].findChildren(QLabel)]
    assert not any("live" in t.lower() for t in band_texts), band_texts


def test_a_league_with_nothing_on_now_shows_its_name_alone(games_db, qapp, owned_widgets):
    view = _later_view(games_db, qapp, owned_widgets)
    nhl = view.league_chips[("hockey", "NHL")]
    assert nhl.name_label.text() == "NHL" and nhl.count_label is None and nhl.icon_label is None
    assert nhl.parentWidget().toolTip() == "Hide the NHL games"


def test_each_league_with_games_gets_its_own_chip(games_db, qapp, owned_widgets):
    view = _later_view(games_db, qapp, owned_widgets, league="AHL")
    assert set(view.league_chips) == {("hockey", "AHL"), ("hockey", "NHL")}
    xs = {lg: view.league_chips[("hockey", lg)].mapTo(view, QPoint(0, 0)).x() for lg in ("AHL", "NHL")}
    assert xs["AHL"] < xs["NHL"], "leagues in name order"



# ── Several leagues: a centred banner and a frame each (Sports Desk rev 13, C4) ──

def _two_league_view(games_db, qapp, owned_widgets, now):
    from dataclasses import replace
    view = _view(games_db, qapp, owned_widgets, now)
    a, b = sorted(view._raw, key=lambda g: g.title)
    view._raw = [a, replace(b, league="AHL")]
    view._render()
    _settle(qapp)
    return view


def _rect(view, w):
    from PyQt6.QtCore import QRect
    return QRect(w.mapTo(view, QPoint(0, 0)), w.size())


def test_each_league_has_a_centred_larger_banner_over_a_frame_holding_its_sections(
        games_db, qapp, owned_widgets):
    view = _two_league_view(games_db, qapp, owned_widgets, START - timedelta(minutes=30))
    centre = _rect(view, view._body).center().x()
    for league in ("AHL", "NHL"):
        banner = view.headers[f"hockey:league:{league}"]
        title = _rect(view, banner.title)
        assert abs(title.center().x() - centre) < 60, f"{league} centred: {title.center().x()} vs {centre}"
        day = next(k for k in view.headers if k.startswith(f"hockey:{league}:day:"))
        panel = _rect(view, view.headers[f"hockey:league:{league}:panel"])
        assert panel.contains(_rect(view, view.headers[day])), f"{league}'s days sit inside its frame"
        assert panel.top() >= _rect(view, banner).center().y(), "the frame hangs from the banner"
    day_label = view.headers[next(k for k in view.headers if ":day:" in k)].findChild(GroupHeading).label
    assert view.headers["hockey:league:NHL"].title.fontInfo().pixelSize() > day_label.fontInfo().pixelSize(), (
        "the league's name is larger than a section heading")
    ahl, nhl = (_rect(view, view.headers[f"hockey:league:{lg}"]).top() for lg in ("AHL", "NHL"))
    assert ahl < nhl, "leagues in name order"


def test_with_nothing_on_a_league_chip_shows_the_next_start_and_with_games_on_how_many(
        games_db, qapp, owned_widgets):
    from streamselect.gui.icon_utils import label_role
    later = _two_league_view(games_db, qapp, owned_widgets, START - timedelta(minutes=30))
    chip = later.headers["hockey:league:NHL"].chip
    assert chip.name_label.text() == "1" and label_role(chip.icon_label) == "live"
    assert chip.count_label.text() == fmt_time(START), "nothing on: when the next starts"
    live = _two_league_view(games_db, qapp, owned_widgets, LIVE_AT)
    assert live.headers["hockey:league:NHL"].chip.count_label.text() == "1", "one on now"


def test_on_now_cards_sit_centred_in_the_space(games_db, qapp, owned_widgets):
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    cards = [_rect(view, c) for c in view.cards]
    host = _rect(view, view.cards[0].parentWidget())
    left = min(c.left() for c in cards) - host.left()
    right = host.right() - max(c.right() for c in cards)
    assert left > 20 and abs(left - right) <= 2, f"centred: {left} px left, {right} px right"


def test_finished_has_no_count(games_db, qapp, owned_widgets):
    view = _view(games_db, qapp, owned_widgets, START + timedelta(hours=5))
    key = next(k for k in view.headers if k.endswith(":finished"))
    assert view.headers[key].findChild(GroupHeading).count_label.isHidden()


def test_counts_leave_out_finished_games(games_db, qapp, owned_widgets):
    """Owner, 2026-11-18: a league's chip counts only games on now or still to
    come ("nobody cares" about finished ones), and the sport's heading counts
    every such game across its leagues."""
    from dataclasses import replace
    view = _view(games_db, qapp, owned_widgets, START + timedelta(hours=4))
    a, b = sorted(view._raw, key=lambda g: g.title)
    later = replace(b, start_utc=START + timedelta(hours=6))             # NHL, still to come
    ahl = replace(a, league="AHL", start_utc=START + timedelta(hours=7))  # AHL, still to come
    view._raw = [a, later, ahl]                                           # a: NHL, finished
    view._render()
    _settle(qapp)
    nhl = view.headers["hockey:league:NHL"].chip
    assert nhl.name_label.text() == "1", "the finished NHL game is not counted"
    assert nhl.count_label.text() == fmt_time(later.start_utc)
    sport = view.headers["sport:hockey"].count
    assert sport.isVisibleTo(view) and sport.text() == "2", "the sport counts the two games to come"
    band = view.headers["sport:hockey"]
    assert _rect(view, sport).left() > _rect(view, band.findChildren(QLabel)[2]).left(), (
        "the count follows the sport's name")


def test_the_league_you_watch_most_comes_first_and_az_is_a_click_away(games_db, qapp, owned_widgets):
    """Owner, 2026-11-18: NHL, watched most, sat at the bottom under A–Z order."""
    view = _two_league_view(games_db, qapp, owned_widgets, START - timedelta(minutes=30))

    def tops():
        return {lg: _rect(view, view.headers[f"hockey:league:{lg}"]).top() for lg in ("AHL", "NHL")}
    assert tops()["AHL"] < tops()["NHL"], "nothing watched yet: A–Z"
    view._watch = {"hockey/NHL": (frozenset({"2026-11-10", "2026-11-11"}), 9000)}
    view._render()
    _settle(qapp)
    assert tops()["NHL"] < tops()["AHL"], "the league watched on the most days first"
    chips = {lg: _rect(view, view.league_chips[("hockey", lg)]).left() for lg in ("AHL", "NHL")}
    assert chips["NHL"] < chips["AHL"], "the sport header's chips follow the same order"
    assert view.rank_button.text() == "Most watched"
    view.rank_button.click()
    _settle(qapp)
    assert view.config.sports_view_state["rank"] == "az" and view.rank_button.text() == "A–Z"
    assert tops()["AHL"] < tops()["NHL"], "A–Z on request"


def test_the_order_follows_viewing_once_the_first_games_run_credits_it(games_db, qapp, owned_widgets):
    """Owner, 2026-11-18: at launch NHL was not first until "A–Z" and back. The view
    opens before the games run credits any viewing; when the run finishes, the
    re-read must put the watched league first without a click."""
    from streamselect.core.games.models import GameDB
    from streamselect.core.playback_models import PlaybackEventDB
    with games_db.session_scope() as s:
        g = s.query(GameDB).order_by(GameDB.team_a).first()
        g.league = "AHL"                                   # two leagues, so the order shows
    view = _view(games_db, qapp, owned_widgets, START - timedelta(minutes=30))

    def first():
        return min(("AHL", "NHL"), key=lambda lg: _rect(view, view.headers[f"hockey:league:{lg}"]).top())
    assert first() == "AHL", "nothing watched yet: A–Z"
    with games_db.session_scope() as s:
        s.add(PlaybackEventDB(provider_id="p1", channel_id="w1", title="NHL: Jets vs Stars",
                              started_at=NOW - timedelta(days=1), outcome="started", seconds_watched=900))
    refresh_games(games_db, NOW)
    with games_db.session_scope() as s:                  # the refresh re-stored the games
        g = s.query(GameDB).order_by(GameDB.team_a).first()
        g.league = "AHL"
    view.finished_finding()
    _settle(qapp)
    assert first() == "NHL", "the re-read after the run puts the watched league first"


def test_a_games_run_that_finishes_off_screen_is_read_when_the_view_is_shown(games_db, qapp, owned_widgets):
    """A run finishing while Sports is hidden must not leave the old order on screen
    when something shows the view again without activating it."""
    from streamselect.core.games.models import GameDB
    from streamselect.core.playback_models import PlaybackEventDB

    def two_leagues():
        with games_db.session_scope() as s:
            s.query(GameDB).order_by(GameDB.team_a).first().league = "AHL"
    two_leagues()
    view = _view(games_db, qapp, owned_widgets, START - timedelta(minutes=30))

    def first():
        return min(("AHL", "NHL"), key=lambda lg: _rect(view, view.headers[f"hockey:league:{lg}"]).top())
    assert first() == "AHL"
    view.hide()
    with games_db.session_scope() as s:
        s.add(PlaybackEventDB(provider_id="p1", channel_id="w1", title="NHL: Jets vs Stars",
                              started_at=NOW - timedelta(days=1), outcome="started", seconds_watched=900))
    refresh_games(games_db, NOW)
    two_leagues()
    view.finished_finding()                 # off screen: nothing re-read yet
    view.show()
    _settle(qapp)
    assert first() == "NHL", "shown again, it re-reads and the watched league comes first"


def _live_card(team_b, playing_id=None, expanded=False):
    from streamselect.gui.game_card import GameCard
    feeds = tuple(GameFeedDTO(c, "FLO 1", "US| COLL", False, "zone", "p1", "US| COLL", "US") for c in ("x", "y"))
    g = GameDTO(1, "hockey", "AHL", "Milwaukee Admirals", team_b, START, 1, False, 2, feeds)
    return GameCard(g, ON_NOW, LIVE_AT, HOCKEY.usual_length, playing_id=playing_id, expanded=expanded)


def test_a_long_team_name_does_not_make_its_card_taller(qapp, owned_widgets):
    """Owner, 2026-11-18: "Wilkes Barre Scranton Penguins" made its card a line
    taller (156 -> 177 px) and the extra went to the stretched US chip."""
    from streamselect.gui.flow_layout import FlowLayout
    host = owned_widgets.own(QWidget())
    flow = FlowLayout(host, spacing=10)
    short, long_ = _live_card("Manitoba Moose"), _live_card("Wilkes Barre Scranton Penguins")
    flow.addWidget(short)
    flow.addWidget(long_)
    host.resize(700, 400)
    host.show()
    _settle(qapp)
    assert long_.height() == short.height(), (long_.height(), short.height())
    chips = [lb for lb in long_.findChildren(QLabel) if lb.text() == "US"]
    assert chips and chips[0].height() < 30, "the region chip keeps its own height"


def test_clicking_watching_opens_the_channels_instead_of_restarting_the_stream(qapp, owned_widgets):
    card = owned_widgets.own(_live_card("Manitoba Moose", playing_id="x"))
    played, toggled = [], []
    card.play.connect(played.append)
    card.toggled.connect(toggled.append)
    QTest.mouseClick(card.play_line, Qt.MouseButton.LeftButton)
    assert played == [] and len(toggled) == 1, "watching: the click shows the channels"
    other = owned_widgets.own(_live_card("Manitoba Moose"))
    other.play.connect(played.append)
    QTest.mouseClick(other.play_line, Qt.MouseButton.LeftButton)
    assert played == ["x"], "not watching: the click plays"


def test_a_league_with_only_finished_games_goes_below_ones_with_games_to_come(
        games_db, qapp, owned_widgets):
    """Owner, 2026-11-18: leagues with nothing on and nothing upcoming go last,
    whatever the order — even above-ranked by viewing or by name."""
    from dataclasses import replace
    view = _view(games_db, qapp, owned_widgets, START + timedelta(hours=4))
    a, b = sorted(view._raw, key=lambda g: g.title)
    done = replace(a, league="AHL")                                    # AHL: finished only
    later = replace(b, start_utc=START + timedelta(hours=6))           # NHL: still to come
    view._raw = [done, later]
    view._watch = {"hockey/AHL": (frozenset({"2026-11-10", "2026-11-11", "2026-11-12"}), 9000)}
    view._render()
    _settle(qapp)
    tops = {lg: _rect(view, view.headers[f"hockey:league:{lg}"]).top() for lg in ("AHL", "NHL")}
    assert tops["NHL"] < tops["AHL"], "NHL has a game to come; AHL's are all over"
    chips = {lg: _rect(view, view.league_chips[("hockey", lg)]).left() for lg in ("AHL", "NHL")}
    assert chips["NHL"] < chips["AHL"], "the sport header's chips agree"


def test_a_sport_with_one_league_still_has_its_banner_and_frame(games_db, qapp, owned_widgets):
    """Owner 2026-11-18: Basketball's one league (NBA) gets the banner Hockey's leagues
    have, not bare sections under the sport header."""
    view = _view(games_db, qapp, owned_widgets, START - timedelta(minutes=30))
    assert {g.league for g in view._raw} == {"NHL"}, "one league"
    banner = view.headers["hockey:league:NHL"]
    panel = _rect(view, view.headers["hockey:league:NHL:panel"])
    day = next(k for k in view.headers if k.startswith("hockey:NHL:day:"))
    assert banner.isVisible() and panel.contains(_rect(view, view.headers[day])), "its days sit in its frame"
    assert panel.top() >= _rect(view, banner).center().y()
    centre = _rect(view, view._body).center().x()
    assert abs(_rect(view, banner.title).center().x() - centre) < 60, "centred like the others"


# ── league chips show / hide their league (owner, 2026-11-18) ────────────

def _toggle(view, league):
    return view.league_chips[("hockey", league)].parentWidget()


def test_league_chips_sit_on_the_right_apart_from_the_sport_name(games_db, qapp, owned_widgets):
    view = _two_league_view(games_db, qapp, owned_widgets, LIVE_AT)
    band = view.headers["sport:hockey"]
    name = next(lb for lb in band.findChildren(QLabel) if lb.text() == "Hockey")
    chips = [_rect(view, _toggle(view, lg)) for lg in ("NHL", "AHL")]
    name_r = _rect(view, name)
    assert min(c.left() for c in chips) > name_r.right() + band.width() // 3, "a clear gap after the name"
    assert _rect(view, band).right() - max(c.right() for c in chips) < 20, "against the right edge"


def test_clicking_a_league_chip_hides_that_league_and_leaves_the_sport_open(games_db, qapp, owned_widgets):
    view = _two_league_view(games_db, qapp, owned_widgets, LIVE_AT)
    assert _toggle(view, "AHL").toolTip() == "Hide the AHL games"
    QTest.mouseClick(_toggle(view, "AHL"), Qt.MouseButton.LeftButton)
    _settle(qapp)
    assert "sport:hockey" not in view._folded(), "the click is the chip's, not the sport header's"
    assert "hockey:league:AHL" not in view.headers and "hockey:league:NHL" in view.headers
    assert all(c.game.league == "NHL" for c in view.cards) and view.cards
    assert view.config.sports_view_state["hidden_leagues"] == ["hockey/AHL"], "remembered"
    off = view.league_chips[("hockey", "AHL")]
    assert off.property("off") == "true" and _toggle(view, "AHL").toolTip() == "Show the AHL games"
    assert off.count_label is not None, "a hidden league still shows its games on now"
    QTest.mouseClick(_toggle(view, "AHL"), Qt.MouseButton.LeftButton)
    _settle(qapp)
    assert "hockey:league:AHL" in view.headers and view.config.sports_view_state["hidden_leagues"] == []


def test_a_hidden_chip_is_drawn_dashed_and_greyer(games_db, qapp, owned_widgets):
    view = _two_league_view(games_db, qapp, owned_widgets, LIVE_AT)

    def top_edge(chip):
        img = chip.grab().toImage()
        bg = QColor(img.pixel(0, img.height() // 2))
        # the border's row: the one drawn across most of the width (solid) — read the
        # same row before and after
        rows = [[QColor(img.pixel(x, y)) for x in range(3, img.width() - 3)] for y in range(img.height() // 2)]
        row = max(rows, key=lambda r: sum(not _near(c, bg, 12) for c in r))
        drawn = [c for c in row if not _near(c, bg, 12)]
        return len(drawn) / len(row), drawn

    solid, _ = top_edge(view.league_chips[("hockey", "AHL")])
    QTest.mouseClick(_toggle(view, "AHL"), Qt.MouseButton.LeftButton)
    _settle(qapp)
    dashed, _ = top_edge(view.league_chips[("hockey", "AHL")])
    assert solid > 0.9 and dashed < 0.8, f"solid {solid:.2f} -> dashed {dashed:.2f}"


def test_hidden_leagues_leave_the_count_and_hiding_all_says_so(games_db, qapp, owned_widgets):
    view = _two_league_view(games_db, qapp, owned_widgets, LIVE_AT)
    count = view.headers["sport:hockey"].count
    assert count.text() == "2"
    QTest.mouseClick(_toggle(view, "AHL"), Qt.MouseButton.LeftButton)
    _settle(qapp)
    assert view.headers["sport:hockey"].count.text() == "1", "the count matches the list"
    QTest.mouseClick(_toggle(view, "NHL"), Qt.MouseButton.LeftButton)
    _settle(qapp)
    note = view.findChild(QLabel, "allLeaguesHidden")
    assert note is not None and note.isVisible() and "Click a league to show it" in note.text()
    assert not view.cards and not view.rows


# ── a collapsed list says how many of its games have alerts (owner, 2026-11-18) ──

def _alert_sabres(games_db):
    from streamselect.core.games.alerts import THIS_EVENT, add_alert, rule_for
    from streamselect.core.games.read import load_games
    with games_db.session_scope() as s:
        sabres = next(g for g in load_games(s, "hockey", set(), 1, 1) if g.team_a == "Buffalo Sabres")
        add_alert(s, rule_for(THIS_EVENT, sabres))


def _bell_colour(view, chip) -> QColor:
    """The bell as painted on the view (a lone grab composites it over transparency)."""
    image = view.grab(_rect(view, chip.icon_label)).toImage()
    bg = QColor(image.pixel(0, 0))
    ink = [QColor(image.pixel(x, y)) for x in range(image.width()) for y in range(image.height())]
    ink = [c for c in ink if not _near(c, bg, 30)]
    return max(ink, key=lambda c: c.saturation())


def test_a_collapsed_day_counts_its_alerted_games_beside_a_bell(games_db, qapp, owned_widgets):
    _alert_sabres(games_db)
    view = _later_view(games_db, qapp, owned_widgets)
    key = next(k for k in view.headers if ":day:" in k)
    heading = view.headers[key].findChild(GroupHeading)
    assert getattr(view.headers[key], "alert_chip", None) is None and heading.count_label.isVisible(), (
        "open: the rows show the alert, the count stays plain")
    view._toggle_fold(key)
    _settle(qapp)
    band = view.headers[key]
    chip = band.alert_chip
    assert chip.isVisible() and chip.name_label.text() == "2" and chip.count_label.text() == "1"
    assert not band.findChild(GroupHeading).count_label.isVisible(), "one count, not two"
    xs = [_rect(view, w).left() for w in (chip.name_label, chip.icon_label, chip.count_label)]
    assert xs == sorted(xs), "games, the bell, then how many have alerts"
    assert _near(_bell_colour(view, chip), QColor(_theme_colour("COLOR_ACCENT"))), "a set alert's colour"


def test_a_collapsed_sport_counts_its_alerted_games_too(games_db, qapp, owned_widgets):
    _alert_sabres(games_db)
    view = _later_view(games_db, qapp, owned_widgets)
    assert view.headers["sport:hockey"].alert_chip is None, "open: nothing extra"
    view._toggle_fold("sport:hockey")
    _settle(qapp)
    band = view.headers["sport:hockey"]
    chip = band.alert_chip
    assert chip.isVisible() and chip.name_label.text() == "2" and chip.count_label.text() == "1"
    assert not band.count.isVisible()
    assert _rect(view, chip).left() > _rect(view, next(
        lb for lb in band.findChildren(QLabel) if lb.text() == "Hockey")).right(), "after the name"


def test_no_alert_no_bell_even_collapsed(games_db, qapp, owned_widgets):
    view = _later_view(games_db, qapp, owned_widgets)
    view._toggle_fold("sport:hockey")
    _settle(qapp)
    assert view.headers["sport:hockey"].alert_chip is None and view.headers["sport:hockey"].count.isVisible()


def _theme_colour(name):
    from streamselect.gui import theme
    return getattr(theme, name)


def test_a_collapsed_league_banner_counts_its_alerted_games_too(games_db, qapp, owned_widgets):
    """Owner, 2026-11-18: collapsing a league lost the alert; its banner chip carries it."""
    _alert_sabres(games_db)
    view = _later_view(games_db, qapp, owned_widgets)
    key = "hockey:league:NHL"
    assert view.headers[key].alert_label is None, "open: the rows show it"
    view._toggle_fold(key)
    _settle(qapp)
    band = view.headers[key]
    chip, count = band.chip, band.alert_label
    assert count.isVisible() and count.text() == "1" and count.font().bold()
    bell = next(lb for lb in chip.findChildren(QLabel) if lb.property("chipAlert") == "true")
    assert chip.rect().contains(bell.geometry()) and chip.rect().contains(count.geometry()), "inside the one chip"
    assert _rect(view, chip.name_label).left() < _rect(view, bell).left() < _rect(view, count).left()
    image = view.grab(_rect(view, bell)).toImage()
    bg = QColor(image.pixel(0, 0))
    ink = [QColor(image.pixel(x, y)) for x in range(image.width()) for y in range(image.height())]
    ink = max((c for c in ink if not _near(c, bg, 30)), key=lambda c: c.saturation())
    assert _near(ink, QColor(_theme_colour("COLOR_ACCENT"))), "a set alert's colour"


def test_making_a_channel_preferred_does_not_move_the_list(games_db, qapp, owned_widgets):
    """Owner report 2026-11-14: clicking PREFERRED jumped the list down. The redraw
    keeps the scroll position, and the clicked row stays where it was."""
    from streamselect.gui.game_card import ChannelRow
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    view.resize(1000, 300)                                   # short: the list scrolls
    _card(view, "Sabres").more_chip.click()
    _settle(qapp)
    QTest.qWait(RESTORE_SCROLL_MS + 50)                      # that redraw's hold is over
    bar = view._scroll.verticalScrollBar()
    assert bar.maximum() > 0, "the list is taller than the view"
    row = view.cards[0].findChildren(ChannelRow)[-1]
    bar.setValue(bar.maximum() // 2 or 1)
    _settle(qapp)
    before_scroll = bar.value()
    channel = row.feed.channel_id
    y_before = row.mapTo(view, QPoint(0, 0)).y()
    row.pref_chip.click()
    _settle(qapp)
    assert bar.value() == before_scroll, f"scrolled from {before_scroll} to {bar.value()}"
    after = next(r for r in view.cards[0].findChildren(ChannelRow) if r.feed.channel_id == channel)
    assert abs(after.mapTo(view, QPoint(0, 0)).y() - y_before) <= 2, "the clicked row stays under the pointer"


def test_the_minute_tick_keeps_the_list_where_it_was(games_db, qapp, owned_widgets):
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    view.resize(1000, 300)
    _settle(qapp)
    bar = view._scroll.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(bar.maximum())
    at = bar.value()
    view._tick.timeout.emit()
    _settle(qapp)
    assert bar.value() == at


def test_a_package_preference_shows_on_one_row_never_a_reported_one(qapp, owned_widgets):
    """Owner report 2026-11-14 / decision 2026-11-18: preferring one Sportsnet channel lit
    PREFERRED on every channel in the package, a reported one too. It shows on ONE row:
    the channel the card plays from that package, the first not reported."""
    from dataclasses import replace
    from streamselect.gui.game_card import ChannelList
    reported = replace(_feed("east", "SPORTSNET"), report="Nothing showing")
    feeds = (reported, _feed("ontario", "SPORTSNET"), _feed("pacific", "SPORTSNET"), _feed("tsn", "TSN"))
    game = GameDTO(1, "hockey", "NHL", "A", "B", START, 1, False, 2, feeds)
    lst = owned_widgets.own(ChannelList(game, preferred_key=feeds[1].collection_key,
                                        playing_id=None, show_hidden=False))
    lst.resize(700, 200)
    lst.show()
    qapp.processEvents()
    # The solid chip (a row's own preference), not the dashed one hover offers.
    lit = [r.feed.channel_id for r in lst.rows if r._preferred]
    assert lit == ["ontario"], lit
    ontario = lst.rows[1]
    assert ontario.pref_chip.isVisible() and ontario.pref_chip.toolTip().startswith("Your preferred channel")
    assert lst.rows[0].feed.channel_id == "east" and not lst.rows[0]._preferred, (
        "a reported channel never shows PREFERRED")


def test_the_view_lights_the_channel_the_card_plays(games_db, qapp, owned_widgets):
    from streamselect.gui.game_card import ChannelRow
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    _card(view, "Sabres").more_chip.click()
    _settle(qapp)
    row = view.cards[0].findChildren(ChannelRow)[-1]
    row.pref_chip.click()
    _settle(qapp)
    card = view.cards[0]
    lit = [r for r in card.findChildren(ChannelRow) if r._preferred]
    assert [r.feed.channel_id for r in lit] == [card.top_feed.channel_id]


def test_scrolling_during_a_redraws_hold_is_not_undone(games_db, qapp, owned_widgets):
    """A redraw holds the scroll position for a moment while it rebuilds; the user
    scrolling in that moment must win, not snap back when the hold ends."""
    from PyQt6.QtWidgets import QAbstractSlider
    view = _view(games_db, qapp, owned_widgets, LIVE_AT)
    view.resize(1000, 300)
    _card(view, "Sabres").more_chip.click()             # a redraw: its hold starts
    _settle(qapp)
    bar = view._scroll.verticalScrollBar()
    assert bar.maximum() > 0
    bar.triggerAction(QAbstractSlider.SliderAction.SliderToMaximum)   # the user, mid-hold
    QTest.qWait(RESTORE_SCROLL_MS + 50)
    assert bar.value() == bar.maximum(), "the hold ended by putting the list back"


def test_one_channel_carrying_two_games_says_watching_only_on_the_one_on_now(
        qapp, owned_widgets, db):
    """Owner, 2026-11-25: the guide put two ABA games on one channel back to back,
    and with that channel playing both cards said WATCHING. Only the later one is
    on it now; the earlier card keeps its play line without the word."""
    feed = (GameFeedDTO("ch", "ARENA 1", "SI| COLL", True, "guide", "p1", "SI| COLL", "SI"),)
    early = GameDTO(1, "hockey", "NHL", "Early Home", "Early Away", LIVE_AT - timedelta(minutes=115),
                    1, False, 1, feed)
    late = GameDTO(2, "hockey", "NHL", "Late Home", "Late Away", LIVE_AT - timedelta(minutes=5),
                   1, False, 1, feed)
    view = _view(db, qapp, owned_widgets, LIVE_AT)
    view._playing = "ch"
    view._on_games(([early, late], {}, [], {}))
    _settle(qapp)
    watching = {c.game.team_a for c in view.cards
                if any(lbl.text() == "WATCHING" for lbl in c.play_line.findChildren(QLabel))}
    assert watching == {"Late Home"}, watching
    assert not _card(view, "Early").watching
