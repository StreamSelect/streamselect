"""An error in a click or a timer is logged and told once; the app, and what plays, go on."""

from __future__ import annotations

import os
import subprocess
import sys

_APP = """
import sys, threading
from loguru import logger
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QPushButton
from streamselect.gui import unexpected_errors as ue

logger.remove()
logged, told = [], []
logger.add(lambda m: logged.append(str(m)))

class Notices:
    def show(self, **kw):
        told.append(kw["title"])

app = QApplication([])
if "install" in sys.argv:
    ue.install()
    ue.tell_through(Notices())

def broken():
    raise ValueError("boom")

button = QPushButton()
button.clicked.connect(broken)
again = QTimer()
again.timeout.connect(broken)
again.start(1)
QTimer.singleShot(20, button.click)
QTimer.singleShot(40, lambda: threading.Thread(target=lambda: {}["missing"]).start())
QTimer.singleShot(300, app.quit)
app.exec()
print("alive", len(told), sum("boom" in m for m in logged), sum("missing" in m for m in logged))
"""


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", _APP, *args], capture_output=True, text=True, timeout=60,
                          env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})


def test_the_app_goes_on_and_each_error_is_told_once():
    ran = _run("install")
    assert ran.returncode == 0, ran.stderr[-800:]
    assert ran.stdout.split() == ["alive", "2", "1", "1"], "many repeats of one error, told once"


def test_without_it_the_app_dies():
    """The control: if PyQt ever stops doing this, the module can go."""
    ran = _run()
    assert ran.returncode != 0 and "alive" not in ran.stdout
