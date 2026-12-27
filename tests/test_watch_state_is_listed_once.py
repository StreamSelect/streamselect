"""Moving or clearing a history covers every column watching writes (ledger D78).

Three lists named them by hand, so a new column had to be remembered in each."""

from __future__ import annotations

import re

from streamselect.core.database import ChannelDB
from streamselect.core.repositories.watch_state import WATCH_STATE, clear_state, read_state
from streamselect.core.user_state import CHANNEL_FIELDS


def test_every_column_watching_writes_is_listed():
    written = {f for f, _ in CHANNEL_FIELDS if re.match(r"(watch_|furthest_|last_played|play_count)", f)}
    assert written and set(WATCH_STATE) == written


def test_a_cleared_row_reads_as_never_watched():
    row = ChannelDB(id="a", name="A", watch_progress=50, watch_completed=True, play_count=3,
                    last_played_via="manual", furthest_position=90)
    assert read_state(row)["furthest_position"] == 90 and read_state(row)["watch_percent"] == 0
    clear_state(row)
    assert read_state(row) == WATCH_STATE
