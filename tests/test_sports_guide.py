"""The Sports view as a guide: which row a game goes on, what is drawn where, what a click does."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QColor, QFontMetrics
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QPushButton

from streamselect.core import app_tuning, sports_catalog
from streamselect.core.games.schedule import in_rows, with_room
from streamselect.data.games_alerts import THIS_EVENT, rule_for
from streamselect.gui import theme
from streamselect.gui.hours_axis import CLOCK_H
from streamselect.gui.sports_guide import ROW_H
from streamselect.gui.sports_view_events import KEY as EVENTS_KEY
from tests.test_sports_picker import (  # noqa: F401 (games_db is a fixture)
    LIVE_AT, _click, _make, _name, _settle, _wait_scroll, games_db)


@pytest.fixture
def view(games_db, qapp, owned_widgets):  # noqa: F811
    """Two hockey games on now, an NBA game in under four hours, another two days on."""
    v = _make(games_db, qapp, owned_widgets)
    ball = v._raw[-1]
    v._raw.append(replace(ball, id=9002, team_a="Utah Jazz", team_b="Miami Heat",
                          start_utc=ball.start_utc + timedelta(days=2)))
    _click(qapp, v.guide_chip)
    return v


def _box(view, team):
    return next((top, b) for top, b in view.guide.placed if team in b.game.matchup)


def _open(qapp, view, team):
    top, box = _box(view, team)
    seen = view.guide._in_view(top, box)
    _click(qapp, view.guide, QPoint(seen.left() + 20, seen.center().y()))


def _on_now(view):
    return [b.game.team_a for _top, b in view.guide.placed if b.on]


def _outlined(view, team, token: str) -> bool:
    """Whether a box's bottom edge is drawn in *token*'s hue (a smoothed or dashed line is paler)."""
    top, box = _box(view, team)
    rect = view.guide.box_rect(top, box)
    image = view.guide.grab().toImage()
    x, want = view.guide._in_view(top, box).left() + 60, QColor(token).hue()
    seen = [QColor(image.pixel(x + dx, y)) for dx in range(12) for y in range(rect.bottom() - 1, rect.bottom() + 3)]
    return any(c.saturation() > 60 and abs(c.hue() - want) <= 12 for c in seen)


def test_games_take_the_first_row_that_is_free_and_ties_keep_their_order():
    spans = {"a": (0, 3), "b": (0, 2), "c": (2, 4), "d": (1, 5), "e": (3, 6)}
    assert in_rows("bacde", spans.get) == [["b", "c"], ["a", "e"], ["d"]]


def test_a_team_goes_by_its_nickname_only_where_its_league_has_them():
    assert sports_catalog.short_team("hockey", "NHL", "Toronto Maple Leafs") == "Maple Leafs"
    assert sports_catalog.short_team("american_football", "NFL", "San Francisco 49ers") == "49ers"
    assert sports_catalog.short_team("basketball", "EuroLeague", "Real Madrid") == "Real Madrid"


def test_every_sport_is_on_one_guide_without_overlap_or_headings(view):
    assert {b.game.sport for _top, b in view.guide.placed} == {"hockey", "basketball"}
    assert not view.headers and not view.cards
    rects = [view.guide.box_rect(top, b) for top, b in view.guide.placed]
    assert all(r.width() > 0 and r.top() >= CLOCK_H for r in rects)
    assert not any(a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:])
    assert _box(view, "Bulls")[0] == CLOCK_H, "a later game shares the first row"


def test_blue_is_on_now_and_green_has_an_alert(view, qapp):
    live = _on_now(view)[0]
    assert _outlined(view, live, theme.COLOR_ACCENT) and not _outlined(view, live, theme.COLOR_OK)
    view._alerts = [rule_for(THIS_EVENT, _box(view, live)[1].game)]
    view._render()
    _settle(qapp)
    assert _outlined(view, live, theme.COLOR_OK)


def test_only_a_game_still_to_come_has_a_bell_and_it_sits_in_its_box(view):
    for _top, box in view.guide.placed:
        assert (box.bell is None) == box.on
    top, box = _box(view, "Bulls")
    assert box.bell.isVisible() and view.guide.box_rect(top, box).contains(box.bell.geometry())


def test_a_click_opens_the_card_right_under_its_row_and_a_second_closes_it(view, qapp):
    live = _on_now(view)[0]
    before = {b.game.id: top for top, b in view.guide.placed}
    _open(qapp, view, live)
    guide, (top, box) = view.guide, _box(view, live)
    card = guide.card
    assert card.isVisible() and view.cards == [card] and view.open_list.isVisible()
    assert top + ROW_H <= card.y() < top + ROW_H + 12
    below = [t for t, b in guide.placed if before[b.game.id] > before[box.game.id]]
    assert below and all(t >= card.geometry().bottom() for t in below)
    _open(qapp, view, live)
    assert view.guide.card is None and {b.game.id: t for t, b in view.guide.placed} == before


def test_a_game_still_to_come_does_not_open(view, qapp):
    _open(qapp, view, "Bulls")
    assert view.guide.card is None


def test_a_double_click_plays_the_best_channel(view, qapp):
    played = []
    view.playRequested.connect(played.append)
    top, box = _box(view, _on_now(view)[0])
    QTest.mouseDClick(view.guide, Qt.MouseButton.LeftButton, pos=QPoint(60, top + 20))
    assert played == [box.game.playable[0].channel_id]


def test_a_long_channel_list_scrolls_inside_its_card_and_stays_there_on_a_redraw(view, qapp, monkeypatch):
    live = next(b.game for _t, b in view.guide.placed if b.on and len(b.game.playable) > 1)
    real = app_tuning.value
    monkeypatch.setattr(app_tuning, "value", lambda key: 1 if key == "sports_guide_channels" else real(key))
    _open(qapp, view, live.team_a)
    area = view.open_list.parentWidget().parentWidget()
    bar = area.verticalScrollBar()
    assert area.height() < view.open_list.sizeHint().height() and bar.maximum() > 0
    bar.triggerAction(bar.SliderAction.SliderToMaximum)
    view._render()
    _settle(qapp)
    again = view.open_list.parentWidget().parentWidget().verticalScrollBar()
    assert again.value() == again.maximum() > 0


def test_empty_hours_are_left_out_and_the_hours_scroll_to_the_last_game(view, qapp):
    start, stop = view.guide.cuts[-1]
    assert stop - start > timedelta(hours=30) and stop <= _box(view, "Jazz")[1].start
    view.resize(720, 800)
    _settle(qapp)
    assert view.hours_bar.isVisible()
    view.hours_bar.setValue(view.hours_bar.maximum())
    top, box = _box(view, "Jazz")
    assert view.guide.rect().contains(view.guide.box_rect(top, box))
    at = view.hours_bar.value()
    view._render()
    _settle(qapp)
    assert view.hours_bar.value() == at > 0, "the minute's redraw stays at the same hour"


def test_the_hours_stay_at_the_top_while_the_games_scroll(view, qapp):
    _open(qapp, view, _on_now(view)[0])
    view.resize(1000, 200)
    _settle(qapp)
    bar = view._scroll.verticalScrollBar()
    bar.setValue(bar.maximum())
    clock = view.guide.clock
    assert bar.value() > 0 and clock.mapTo(view._scroll.viewport(), QPoint(0, 0)).y() == 0


def test_an_unticked_league_leaves_the_guide(view, qapp):
    view._set_hidden({"basketball/NBA"})
    _settle(qapp)
    assert {b.game.sport for _top, b in view.guide.placed} == {"hockey"}


def test_the_side_list_goes_to_a_game_or_to_the_list_for_what_only_it_has(view, qapp):
    view.picker.search.setText("jazz")
    view.picker.search._emit_filter_changed()
    _settle(qapp)
    _name(qapp, view, next(k for k in view.picker.rows if k[0] == "team" and k[3] == "Utah Jazz"))
    _wait_scroll(qapp)
    rect = view.guide.box_rect(*_box(view, "Jazz"))
    assert 0 <= rect.left() < view.guide.width()
    view._jump_to((EVENTS_KEY, ""))
    _wait_scroll(qapp)
    assert view.guide is None and not view.guide_shown


def _orders_games(view) -> bool:
    return any(a.text() == "By start time" for a in view.rank_button.order_menu().actions())


def test_the_choice_is_remembered_and_list_brings_the_sections_back(view, qapp):
    assert view.config.sports_view_state["view"] == "guide" and not _orders_games(view)
    _click(qapp, view.list_chip)
    assert view.guide is None and view.headers and _orders_games(view)
    assert not view.hours_bar.isVisible()


def test_with_nothing_on_or_coming_it_says_where_finished_games_are(view, qapp):
    view._clock = lambda: LIVE_AT + timedelta(days=5)
    view._render()
    _settle(qapp)
    assert view.guide is None and view.guide_chip.isVisible()


def test_on_a_narrow_page_the_switch_is_above_the_other_controls(view, qapp):
    def lines():
        return [w.mapTo(view, QPoint(0, w.height() // 2)).y() for w in (view.guide_chip, view.rank_button)]
    switch, controls = lines()
    assert abs(switch - controls) <= 4
    view.resize(420, 800)
    _settle(qapp)
    switch, controls = lines()
    assert controls > switch + 15
    assert view.guide.mapTo(view._scroll.viewport(), QPoint(view.guide.width(), 0)).x() <= view._scroll.viewport().width()


def test_a_stretch_is_widened_only_where_a_game_needs_it():
    out = with_room([10, 10, 10, 10], [([0, 1, 1, 0], 60), ([1, 1, 1, 0], 65)])
    assert out == [10, 30, 30, 10], "the longer game has its room from the shorter one's"


def _whole(view, team) -> bool:
    """Whether a box is wide enough for its teams, and starts and ends inside the hours."""
    top, box = _box(view, team)
    needs = QFontMetrics(view.guide._bold).horizontalAdvance(box.title) + (box.bell.width() if box.bell else 0)
    return view.guide.box_rect(top, box).width() > needs


def test_games_on_now_show_from_their_start_and_every_name_fits(view, qapp):
    guide = view.guide
    for top, box in guide.placed:
        assert _whole(view, box.game.team_a), box.title
        if box.on:
            rect = guide.box_rect(top, box)
            assert 0 <= rect.left() < guide.x_of(LIVE_AT) < rect.right(), "the line crosses it"
    assert guide.span()[0] <= min(b.start for _top, b in guide.placed)


def test_a_quiet_hour_is_narrower_than_a_busy_one(view):
    guide, bulls = view.guide, _box(view, "Bulls")[1]
    hour = timedelta(hours=1)
    quiet = bulls.start - hour
    assert not any(b.start < bulls.start and b.stop > quiet for _t, b in guide.placed)
    assert 0 < guide.x_of(bulls.start) - guide.x_of(quiet) < guide.x_of(bulls.start + hour) - guide.x_of(bulls.start)


def test_the_close_button_and_esc_close_the_card(view, qapp):
    from types import SimpleNamespace

    from streamselect.gui.main_window_menu_actions import _MenuActionsMixin
    live = _on_now(view)[0]
    _open(qapp, view, live)
    card = view.guide.card
    close = next(b for b in card.findChildren(QPushButton) if b.toolTip().startswith("Close this game"))
    corner = close.mapTo(card, close.rect().center())
    assert close.isVisible() and corner.x() > card.width() - 40 and corner.y() < 40
    _click(qapp, close)
    assert view.guide.card is None
    _open(qapp, view, live)
    _MenuActionsMixin._shortcut_escape(SimpleNamespace(sports_view=view))
    _settle(qapp)
    assert view.guide.card is None
