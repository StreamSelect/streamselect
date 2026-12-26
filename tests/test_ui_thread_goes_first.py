"""A busy background thread must not hold up the window (owner, 2026-12-26: "laggy as hell").

Python lets a running thread keep the interpreter 5 ms after another asks for it, and the
UI thread asks dozens of times per frame. ``favour_ui_thread`` shortens that at launch.
"""

from __future__ import annotations

import ast
import inspect
import sys

from streamselect import __main__ as entry
from streamselect.core import ui_yield


def test_the_hold_is_far_below_pythons_own():
    before = sys.getswitchinterval()
    try:
        ui_yield.favour_ui_thread()
        assert sys.getswitchinterval() <= 0.0005
    finally:
        sys.setswitchinterval(before)


def test_the_app_shortens_it_before_it_builds_anything():
    calls = [ast.unparse(n.func) for n in ast.walk(ast.parse(inspect.getsource(entry.main)))
             if isinstance(n, ast.Call)]
    assert "ui_yield.favour_ui_thread" in calls
    lines = inspect.getsource(entry.main)
    assert lines.index("favour_ui_thread") < lines.index("Config.load()") < lines.index("QApplication(")
