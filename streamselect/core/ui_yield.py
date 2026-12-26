"""Let the UI thread run during long background Python loops.

PyQt widget code releases and re-acquires the GIL around every C++ call; a
CPU-bound background thread holding the GIL makes each re-acquire wait a full
switch interval, so the UI collapses far worse than a fair share (measured
~125x on widget building — see the "PyQt GIL convoy" note). A background loop
over tens of thousands of rows calls :func:`yield_to_ui` per item: every
*every* items it sleeps a millisecond, handing the GIL to the UI thread. On
the main thread it does nothing.
"""
from __future__ import annotations

import sys
import threading
import time

#: How long a busy background thread may keep the interpreter once the UI thread wants it.
#: Python's 5 ms is charged on EVERY step of drawing or scrolling, dozens per frame:
#: one Settings scroll step took 224 ms beside the games sort, 1 ms without it. At 0.2 ms
#: background work loses a few percent (measured 2026-12-26).
SWITCH_INTERVAL_S = 0.0002


def favour_ui_thread() -> None:
    """Called once at launch, before any background work starts."""
    sys.setswitchinterval(SWITCH_INTERVAL_S)


def yield_to_ui(index: int, every: int = 1000) -> None:
    """Briefly give up the GIL every *every* iterations, off the main thread only."""
    if index and index % every == 0 and threading.current_thread() is not threading.main_thread():
        time.sleep(0.001)
