"""The transparency counts must be derived from one axes dict, not hand-copied.

``hidden_counts`` reports what each filter layer hides by re-running the list's own
query with exactly ONE axis lifted and subtracting. That only means anything if
every other axis is held equal, and for a while it was not: four hand-copied
argument lists of ~28 entries, and the tag-filter one omitted nine of them, so
rows removed by a prefix filter were reported as removed by the tag filter.

``query_channels`` builds ``_axes`` once and hands it on in the plan; this guard is
what stops someone expanding a count back into a literal list, which is how the
divergence arrived the first time and would look perfectly reasonable in review.

An AST walk, so a comment mentioning ``get_all`` cannot trip it.
"""

from __future__ import annotations

import ast
import inspect

from streamselect.data.channel_list import hidden_counts, query_channels


def _calls(fn, name: str) -> list[ast.Call]:
    found = []
    for node in ast.walk(ast.parse(inspect.getsource(fn))):
        if isinstance(node, ast.Call) and name in (
                getattr(node.func, "attr", None), getattr(node.func, "id", None)):
            found.append(node)
    return found


def test_every_count_is_the_lists_own_query_with_one_axis_changed():
    calls = _calls(hidden_counts, "get_all")
    assert calls, "hidden_counts no longer calls get_all: point this guard at what does"
    for call in calls:
        assert not call.args and [kw.arg for kw in call.keywords] == [None], (
            "an axis named here and not in the plan silently differs from the list's query")
        merged = call.keywords[0].value
        assert isinstance(merged, ast.Dict) and len(merged.keys) == 2 and merged.keys[0] is None
        assert ast.unparse(merged.values[0]) == "plan.axes", "the base must be the plan's axes"


def test_the_plan_carries_the_axes_the_list_was_read_with():
    unmodified = [call for call in _calls(query_channels, "get_all")
                  if [kw.arg for kw in call.keywords] == [None]]
    assert [ast.unparse(call.keywords[0].value) for call in unmodified] == ["_axes"]
    plan, = _calls(query_channels, "CountsPlan")
    assert {kw.arg: ast.unparse(kw.value) for kw in plan.keywords}["axes"] == "_axes"
