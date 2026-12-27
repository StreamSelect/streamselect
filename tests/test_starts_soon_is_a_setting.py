"""What counts as "soon" in Watch Alerts is the user's: a countdown inside it, else a time."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from streamselect.core import app_tuning
from streamselect.core.epg_utils import is_local_today, to_local
from streamselect.core.time_display import countdown_text
from streamselect.gui.relative_time import humanize_until

NOW = datetime(2026, 6, 1, 18, 0)


@pytest.fixture(autouse=True)
def _defaults():
    app_tuning.use({})
    yield
    app_tuning.use({})


def _says(minutes: int) -> str:
    return humanize_until(NOW + timedelta(minutes=minutes), NOW, to_local=to_local, is_local_today=is_local_today)


def test_soon_is_an_hour_until_the_user_says_otherwise():
    assert _says(59) == "in 59 min" and ":" in _says(60)
    app_tuning.use({"starts_soon": [120, 60]})
    assert _says(80) == "in 1 h 20 min" and ":" in _says(120)
    app_tuning.use({"starts_soon": [10, 60]})
    assert _says(5) == "in 5 min" and ":" in _says(10)


@pytest.mark.parametrize("minutes,text", [(-3, "now"), (0, "now"), (1, "in 1 min"), (60, "in 1 h"), (61, "in 1 h 1 min")])
def test_the_words(minutes, text):
    assert countdown_text(minutes) == text
