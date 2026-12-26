"""A number that shapes what the user sees is a setting, not a constant (owner,
2026-11-18: "we should not be hardcoding ANYTHING ... predefined but flexible").

Finds every named constant whose name ends in a unit or a limit and whose value is a
plain number. The ones in ``tests/fixed_timings_allowlist.json`` are plumbing (lock
waits, debounces, network timeouts, pixels). Anything new belongs in
``core/app_tuning.py`` (or ``core/games/tuning.py`` for sports); only real plumbing
goes on the list. The list may only name constants that still exist.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIST = Path(__file__).with_name("fixed_timings_allowlist.json")
SHAPE = re.compile(r"_(MS|S|MIN|H|HOURS|DAYS|LIMIT|THRESHOLD|WINDOW|TTL|TIMEOUT|MAX|CAP|MARGIN|"
                   r"DELAY|INTERVAL|COUNT|ROWS|DURATION|AFTER|TICKS)$")


def _is_number(node: ast.AST) -> bool:
    """A number, arithmetic on numbers, or ``timedelta(hours=4)``."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, (int, float)) and not isinstance(node.value, bool)
    if isinstance(node, ast.BinOp):
        return _is_number(node.left) and _is_number(node.right)
    if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == "timedelta":
        return all(_is_number(a) for a in (*node.args, *(k.value for k in node.keywords)))
    return False


def fixed_timings(source: str) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(source)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        for t in targets:
            if isinstance(t, ast.Name) and t.id.isupper() and SHAPE.search(t.id) and node.value and _is_number(node.value):
                found.add(t.id)
    return found


def test_it_sees_each_shape_and_leaves_the_rest():
    assert fixed_timings("A_MS = 5\n_B_H: int = 3 * 60\nclass X:\n    C_AFTER = timedelta(hours=4)\n") == {
        "A_MS", "_B_H", "C_AFTER"}
    assert fixed_timings("A_MS = other()\nNAMES_MAX = ('a',)\nx_ms = 5\nPAGE = 60\n") == set()


def test_no_new_fixed_timings():
    now = {f"{p.relative_to(ROOT).as_posix()}:{name}"
           for p in sorted((ROOT / "streamselect").rglob("*.py")) for name in fixed_timings(p.read_text("utf-8"))}
    allowed = set(json.loads(LIST.read_text("utf-8")))
    assert not now - allowed, "make these a setting in core/app_tuning.py (or list real plumbing)"
    assert not allowed - now, "gone: take these off tests/fixed_timings_allowlist.json"
