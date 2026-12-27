"""Your own order of sports and leagues: dragged in the side list, kept exactly as placed."""

from __future__ import annotations

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest

from streamselect.gui.sports_view_order import placed
from tests.test_sports_picker import _make, _settle, games_db  # noqa: F401 (games_db is a fixture)


def _keys(view, kind):
    return [k for k, r in view.picker.rows.items() if k[0] == kind and r.spec.drag]


def _drag(qapp, view, key, to_y):
    """Take *key* by its handle and let go at *to_y* of the list."""
    row, body = view.picker.rows[key], view.picker._scroll.widget()
    at = row.handle.geometry().center()
    end = row.mapFromGlobal(body.mapToGlobal(QPoint(5, to_y)))
    QTest.mousePress(row, Qt.MouseButton.LeftButton, pos=at)
    QTest.mouseMove(row, end)
    row.dragged.emit(key, body.mapToGlobal(QPoint(5, to_y)).y())     # offscreen moves carry no button
    line = view.picker.mover.line
    seen = (line.isVisible(), line.geometry())
    QTest.mouseRelease(row, Qt.MouseButton.LeftButton, pos=end)
    _settle(qapp)
    return seen


def test_what_is_not_listed_today_keeps_its_place_after_what_it_followed():
    assert placed(["a", "b", "c"], ["c", "a"]) == ["c", "a", "b"]
    assert placed(["x", "a"], ["b", "a"]) == ["x", "b", "a"]
    assert placed([], ["b", "a"]) == ["b", "a"]


def test_a_dragged_sport_goes_where_the_line_is_and_the_games_follow(games_db, qapp, owned_widgets):  # noqa: F811
    view = _make(games_db, qapp, owned_widgets)
    assert _keys(view, "sport") == [], "nothing can be dragged before Edit"
    view.picker.set_editing(True)
    _settle(qapp)
    before = _keys(view, "sport")
    last, first = before[-1], before[0]
    top = view.picker.rows[first].geometry().top()
    visible, line = _drag(qapp, view, last, top + 2)
    assert visible and abs(line.center().y() - top) <= 2 and line.width() > 150
    assert _keys(view, "sport") == [last, *before[:-1]]
    assert view.rank == "own" and view.rank_button.text() == "Order: My order"
    assert not view.picker.mover.line.isVisible()
    view._set_hidden(set())
    _settle(qapp)
    heads = [k for k in view.headers if k.startswith("sport:")]
    tops = [view.headers[k].y() for k in heads]
    assert heads[0] == f"sport:{last[1]}" and tops == sorted(tops)


def test_other_orders_do_not_lose_yours(games_db, qapp, owned_widgets):  # noqa: F811
    view = _make(games_db, qapp, owned_widgets)
    view.picker.set_editing(True)
    _settle(qapp)
    rest = [k for k in _keys(view, "sport") if k[1] not in ("soccer", "hockey")]
    view._on_moved([("sport", "soccer"), ("sport", "hockey"), *rest])
    _settle(qapp)
    assert [k[1] for k in _keys(view, "sport")][:2] == ["soccer", "hockey"], "placed ones first, though soccer has no game"
    view._set_rank("az")
    _settle(qapp)
    assert [k[1] for k in _keys(view, "sport")][:2] != ["soccer", "hockey"]
    menu = view.rank_button.order_menu()
    assert [a.text() for a in menu.actions() if a.isChecked()] == ["A to Z", "By sport"]  # one order each: sports, games
    next(a for a in menu.actions() if a.text() == "My order").trigger()
    _settle(qapp)
    assert [k[1] for k in _keys(view, "sport")][:2] == ["soccer", "hockey"]


def test_a_league_moves_only_among_its_sports_leagues(games_db, qapp, owned_widgets):  # noqa: F811
    view = _make(games_db, qapp, owned_widgets)
    from dataclasses import replace
    hockey = next(g for g in view._raw if g.sport == "hockey")
    view._raw.append(replace(hockey, id=7001, league="AHL", team_a="Texas Stars", team_b="Iowa Wild"))
    view._state()["picker_open"] = ["hockey"]
    view.picker.set_editing(True)
    view._render()
    _settle(qapp)
    before = _keys(view, "league")
    assert {k[2] for k in before} == {"NHL", "AHL"}
    sports = _keys(view, "sport")
    _drag(qapp, view, before[0], view.picker._scroll.widget().height())
    assert _keys(view, "league") == before[::-1], "let go far below, it is last in its own sport"
    assert _keys(view, "sport") == sports
    assert view._league_order("hockey", [g for g in view._raw if g.sport == "hockey"]) == [k[2] for k in before[::-1]]


def test_the_handle_stands_clear_of_the_arrow_and_a_click_on_it_ticks_nothing(games_db, qapp, owned_widgets):  # noqa: F811
    view = _make(games_db, qapp, owned_widgets)
    view.picker.set_editing(True)
    _settle(qapp)
    row = view.picker.rows[_keys(view, "sport")[0]]
    parts = [row.handle, row.arrow, row.box, row.name]
    assert all(a.geometry().right() < b.geometry().left() for a, b in zip(parts, parts[1:]))
    assert row.handle.pixmap().width() > 0
    hidden = view.hidden_leagues
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=row.handle.geometry().center())
    _settle(qapp)
    assert view.hidden_leagues == hidden and view.rank != "own"
