"""One order menu for every list: the same words, look and behaviour (2026-12-27)."""

from __future__ import annotations

import ast
from pathlib import Path

from streamselect.gui.order_button import WORDS, OrderButton, OrderPart

GUI = Path(__file__).resolve().parents[1] / "streamselect" / "gui"


def test_it_says_the_order_and_its_menu_ticks_and_picks(qapp, owned_widgets):
    state = {"groups": "size", "shows": "name"}
    button = OrderButton(lambda: [
        OrderPart("Groups", ("watched", "size"), state["groups"], lambda k: state.update(groups=k),
                  {"watched": "Groups you watch most"}),
        OrderPart("In each", ("watched", "name"), state["shows"], lambda k: state.update(shows=k))])
    owned_widgets.own(button)
    button.say(state["shows"])
    assert button.text() == "Order: A to Z" and not button.icon().isNull()
    heading, watched, biggest, _in_each, again, a_to_z = button.order_menu().actions()
    assert heading.isSeparator() and [a.text() for a in (watched, biggest, again, a_to_z)] == [
        "Most watched", "Biggest first", "Most watched", "A to Z"]
    assert biggest.isChecked() and a_to_z.isChecked() and not watched.isChecked()
    assert watched.toolTip() == "Groups you watch most"
    watched.trigger()
    assert state == {"groups": "watched", "shows": "name"}
    assert button.order_menu().actions()[1].isChecked()          # asked again each time it opens


def test_no_view_names_an_order_itself():
    """A label pair such as ("name", "A to Z") outside order_button is a second set of words."""
    labels = {w for w in WORDS.values() if " " in w}
    found = [f"{p.relative_to(GUI)}:{n.lineno}" for p in GUI.rglob("*.py") if p.name != "order_button.py"
             for n in ast.walk(ast.parse(p.read_text("utf-8")))
             if isinstance(n, (ast.Tuple, ast.Dict))
             and any(isinstance(e, ast.Constant) and e.value in labels
                     for e in (n.elts if isinstance(n, ast.Tuple) else n.values))]
    assert not found, "use OrderButton: " + ", ".join(found)
