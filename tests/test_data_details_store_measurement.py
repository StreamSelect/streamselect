"""``data.details.store_measurement``: where the stream capture and the manual probe store
what a stream contains (moved off the window's session into the data layer)."""

from __future__ import annotations

import pytest

from streamselect.core.database import Database
from streamselect.data.layer import Data


@pytest.fixture
def db(tmp_path):
    d = Database(f"sqlite:///{tmp_path / 'm.db'}")
    d.create_tables()
    yield d
    d.close()


def _video(kbps):
    return {"video": {"codec": "h264", "bitrate_kbps": kbps}}


def test_a_played_reading_keeps_the_previous_played_bitrate_it_lacks(db):
    data = Data(db)
    assert data.details.store_measurement("c1", _video(4200), "played") == "c1"
    data.details.store_measurement("c1", _video(None), "played")
    stored = data.details.stream_info("c1")
    assert stored["source"] == "played"
    assert stored["info"]["video"]["bitrate_kbps"] == 4200


def test_a_probe_reading_replaces_without_merging(db):
    data = Data(db)
    data.details.store_measurement("c1", _video(4200), "played")
    data.details.store_measurement("c1", _video(None), "probe")
    stored = data.details.stream_info("c1")
    assert stored["source"] == "probe"
    assert stored["info"]["video"]["bitrate_kbps"] is None
