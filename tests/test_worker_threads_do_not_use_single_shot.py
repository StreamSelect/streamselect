"""``QTimer.singleShot`` on a worker thread never fires: that thread has no Qt event loop.

The recorder's countdown was lost that way (2026-12-03). This follows every function handed
to an executor or to ``add_done_callback``, and the same-file functions it calls."""

from __future__ import annotations

import ast
from pathlib import Path

_HANDS_OFF = {"submit", "add_done_callback"}


def _called(node) -> str | None:
    """``self.name`` or ``name``, as ``name``."""
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
        return node.attr
    return node.id if isinstance(node, ast.Name) else None


def _lost_timers(source: str) -> list[int]:
    tree = ast.parse(source)
    functions: dict[str, list] = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.FunctionDef):
            functions.setdefault(n.name, []).append(n)
    todo = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in _HANDS_OFF and n.args:
            todo += [n.args[0]] if isinstance(n.args[0], ast.Lambda) else functions.get(_called(n.args[0]), [])
    seen, lost = set(), []
    while todo:
        fn = todo.pop()
        if id(fn) in seen:
            continue
        seen.add(id(fn))
        for n in ast.walk(fn):
            if isinstance(n, ast.Call):
                if isinstance(n.func, ast.Attribute) and n.func.attr == "singleShot":
                    lost.append(n.lineno)
                todo += functions.get(_called(n.func), [])
    return sorted(lost)


def test_no_worker_starts_a_timer():
    found = {str(p): lines for p in sorted(Path("streamselect").rglob("*.py"))
             if (lines := _lost_timers(p.read_text(encoding="utf-8")))}
    assert not found, f"use gui/main_thread_call.MainThreadCall or a signal instead: {found}"


def test_the_check_sees_one_through_a_helper():
    assert _lost_timers(
        "class A:\n"
        "    def go(self):\n        self.executor.submit(self._work)\n"
        "    def _work(self):\n        self._tell()\n"
        "    def _tell(self):\n        QTimer.singleShot(0, print)\n") == [7]
