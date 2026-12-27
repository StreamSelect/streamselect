"""An error nothing caught is written to the log and the app keeps running.

Left alone, PyQt closes the whole app when a click, a timer or a repaint raises: a stream
or a recording was lost because an unrelated button failed. Owner, 2026-12-27: "keep the
app going so the stream plays".

:func:`install` runs before any window exists; :func:`tell_through` hands it the window's
notifications. Each distinct error is told and logged in full once, since a failing repaint
raises many times a second.
"""

from __future__ import annotations

import sys
import threading
import traceback
from collections import Counter

from loguru import logger

from streamselect.gui.main_thread_call import MainThreadCall

#: After the first, a repeating error is logged again at every this many.
_LOG_EVERY = 500

_seen: Counter = Counter()
_notifications = None
_main_thread: MainThreadCall | None = None


def install() -> None:
    """Take over from PyQt's default (which ends the app), on every thread."""
    sys.excepthook = _on_error
    threading.excepthook = lambda args: _on_error(args.exc_type, args.exc_value, args.exc_traceback)


def tell_through(notifications) -> None:
    """Show the notice in *notifications* from now on. Call on the main thread."""
    global _notifications, _main_thread
    _notifications, _main_thread = notifications, MainThreadCall()


def _on_error(kind, error, trace) -> None:
    if issubclass(kind, (KeyboardInterrupt, SystemExit)):
        sys.__excepthook__(kind, error, trace)
        return
    last = traceback.extract_tb(trace)[-1:] if trace else []
    where = (kind, *((f.filename, f.lineno) for f in last))
    _seen[where] += 1
    if _seen[where] > 1:
        if _seen[where] % _LOG_EVERY == 0:
            logger.error(f"unexpected {kind.__name__}, {_seen[where]} times now: {error}")
        return
    # Written out here, not handed to loguru as an exception: that prints the variables
    # too, and only the message is cleared of logins (app_logging).
    logger.error("unexpected error, the app keeps running:\n{}",
                 "".join(traceback.format_exception(kind, error, trace)))
    if _main_thread is not None:
        _main_thread.hop(_tell)


def _tell() -> None:
    try:
        _notifications.show(type="warning", title="Something went wrong",
                            message="The app is still running. If something looks wrong, restart it. "
                                    "The details are in the log.")
    except Exception as e:      # the notice itself failing must not start this over
        logger.error(f"could not show the error notice: {e}")
