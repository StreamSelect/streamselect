"""The series monitor asks the source only about a series whose catalog stamp moved.

The series list every catalog refresh fetches carries ``last_modified`` per
series, and it moves when an episode lands (owner's library 2026-12-13: all 86
series with stored episodes had it at or after the newest episode). So a copy
already counted under the same stamp costs no request; a moved stamp, or no
stamp at all, is asked as before.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from streamselect.core.config import Config
from streamselect.core.database import ChannelDB
from streamselect.core.series_monitor import SeriesMonitorManager
from tests.library_builder import seed


def _episodes(n):
    return {"episodes": {"1": [{"info": {}} for _ in range(n)]}}


def _stamp(db, value):
    with db.session_scope() as session:
        session.get(ChannelDB, "ch1").raw_data = {"last_modified": str(value)}


def test_an_unchanged_series_is_not_asked_again(qapp, db, tmp_path):
    from PyQt6.QtCore import QCoreApplication

    with seed(db) as lib:
        lib.series("Show", source="p1", number="s1", id="ch1",
                   raw_data={"last_modified": "100"})
    cfg = Config(config_dir=tmp_path / "cfg")
    cfg.monitored_series = [{"series_channel_id": "ch1", "source_id": "s1", "provider_id": "p1",
                             "title": "Show", "baselines": {}, "unseen_new": 0,
                             "last_checked": None}]
    manager = SeriesMonitorManager(db, cfg, notifications=None)
    asked = []

    def check(count):
        with patch("streamselect.providers.factory.get_provider", return_value=MagicMock()), \
             patch("streamselect.core.series_monitor.asyncio.run") as run:
            run.side_effect = lambda coro: (coro.close(), asked.append(1), _episodes(count))[2]
            manager._worker_check_entries(cfg.get_monitored_for_provider("p1"))
            QCoreApplication.processEvents()
        return cfg.get_monitored_series()[0]

    try:
        entry = check(8)                       # first sight: counted, stamp recorded
        assert (len(asked), entry["baselines"]["p1|s1"]) == (1, 8)
        assert entry["listing_stamps"]["p1|s1"] == 100

        entry = check(8)                       # same stamp: no request
        assert len(asked) == 1

        _stamp(db, 200)                        # an episode landed: the stamp moved
        entry = check(9)
        assert len(asked) == 2
        assert (entry["baselines"]["p1|s1"], entry["unseen_new"]) == (9, 1)
        assert entry["listing_stamps"]["p1|s1"] == 200
    finally:
        manager.shutdown()


def test_a_series_with_no_stamp_is_asked_every_time(qapp, db, tmp_path):
    from PyQt6.QtCore import QCoreApplication

    with seed(db) as lib:
        lib.series("Show", source="p1", number="s1", id="ch1", raw_data={})
    cfg = Config(config_dir=tmp_path / "cfg")
    cfg.monitored_series = [{"series_channel_id": "ch1", "source_id": "s1", "provider_id": "p1",
                             "title": "Show", "baselines": {}, "unseen_new": 0,
                             "last_checked": None}]
    manager = SeriesMonitorManager(db, cfg, notifications=None)
    try:
        with patch("streamselect.providers.factory.get_provider", return_value=MagicMock()), \
             patch("streamselect.core.series_monitor.asyncio.run") as run:
            run.side_effect = lambda coro: (coro.close(), _episodes(5))[1]
            for _ in range(2):
                manager._worker_check_entries(cfg.get_monitored_for_provider("p1"))
                QCoreApplication.processEvents()
            assert run.call_count == 2
    finally:
        manager.shutdown()
