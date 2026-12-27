"""What counts as "soon" in Watch Alerts is the user's: a countdown inside it, else a time."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from streamselect.core import app_tuning
from streamselect.core.epg_utils import is_local_today, remaining_str, to_local
from streamselect.core.time_display import countdown_text, remaining_text
from streamselect.gui.relative_time import humanize_remaining, humanize_until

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


@pytest.mark.parametrize("minutes,text", [(-1, "ending"), (0, "ending"), (8, "8 min left"), (60, "1 h left"), (65, "1 h 5 min left")])
def test_what_is_left_uses_the_same_words(minutes, text):
    assert remaining_text(minutes) == text
    assert humanize_remaining(NOW + timedelta(minutes=minutes), NOW) == text
    assert remaining_str(NOW + timedelta(minutes=minutes), NOW) == text
