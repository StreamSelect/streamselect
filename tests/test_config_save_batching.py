"""A watchlist pass must write the config once, not once per series.

``Config.save()`` copies the file to ``.bak``, runs a full Pydantic
``model_dump()`` and re-serialises everything. a user's config is many
lines / 132 KB — three quarters of it dev-QA results, derived filter caches and
an ever-growing collapsed-shelf list — so one save is not cheap.

Two loops paid that cost per iteration, and BOTH run on the main thread:

* ``SeriesMonitorManager._on_new_episodes`` is a queued-signal slot fired once
  per checked series. It is not a loop, so time-based debouncing cannot
  coalesce it — the signals arrive seconds apart across a pass. The buffer
  flushes on the pass boundary the class already has instead.
* ``MainWindow._apply`` (the ``_run_data`` callback backfilling
  region/language) saved once per row.

a user's log recorded 29 UI-thread stalls in one session, worst 10,261 ms,
interleaved with ~10 ``Saved config`` lines in 40 seconds.

Each test here fails on the pre-fix tree, where every buffered write was an
immediate ``Config.save()``.
"""

from __future__ import annotations

import pathlib
import pytest


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def _config_with_series(tmp_path: pathlib.Path, n: int):
    from streamselect.core.config import Config
    cfg = Config(config_dir=tmp_path)
    cfg.monitored_series = [{
        "series_channel_id": f"ch{i}", "source_id": "s", "provider_id": "p",
        "title": f"Series {i}", "baselines": {}, "unseen_new": 0,
        "last_checked": None,
    } for i in range(n)]
    return cfg


def _count_saves(monkeypatch):
    """Patch Config.save to count calls, returning the (mutable) counter list."""
    from streamselect.core.config import Config
    calls: list[int] = []
    real = Config.save

    def counting(self):
        calls.append(1)
        return real(self)

    monkeypatch.setattr(Config, "save", counting)
    return calls


class TestBatchedConfigWrite:

    def test_many_updates_cost_exactly_one_save(self, tmp_path, monkeypatch):
        cfg = _config_with_series(tmp_path, 11)
        saves = _count_saves(monkeypatch)

        cfg.update_monitored_series_many({
            f"ch{i}": {"baselines": {"p|s": i}, "last_checked": "t"}
            for i in range(11)
        })

        assert len(saves) == 1, (
            f"11 series cost {len(saves)} config saves; the whole point is one")
        assert cfg.monitored_series[5]["baselines"] == {"p|s": 5}
        assert cfg.monitored_series[5]["last_checked"] == "t"

    def test_it_merges_fields_rather_than_replacing_the_entry(self, tmp_path):
        cfg = _config_with_series(tmp_path, 2)
        cfg.update_monitored_series_many({"ch0": {"unseen_new": 3}})
        entry = cfg.monitored_series[0]
        assert entry["unseen_new"] == 3
        assert entry["title"] == "Series 0", "untouched fields must survive"
        assert entry["source_id"] == "s"

    def test_an_empty_or_unmatched_update_does_not_save(self, tmp_path, monkeypatch):
        """A no-op must not pay 132 KB."""
        cfg = _config_with_series(tmp_path, 2)
        saves = _count_saves(monkeypatch)
        cfg.update_monitored_series_many({})
        cfg.update_monitored_series_many({"nonexistent": {"unseen_new": 1}})
        assert len(saves) == 0, "a no-op update still rewrote the config"


class TestSeriesMonitorDefersOnlyTheSave:
    """The ENTRY updates immediately; only the file write waits for the pass.

    Deferring the update itself was the first attempt and it was wrong — the
    Watch Alerts badges read ``unseen_new`` straight back, so counts lagged a
    whole pass. Two existing tests
    (``test_on_new_episodes_accumulates_unseen`` and the ongoing-clamp guard)
    caught it, which is why they are the contract, not an obstacle.
    """

    def _manager(self, cfg):
        from streamselect.core.series_monitor import SeriesMonitorManager
        m = SeriesMonitorManager.__new__(SeriesMonitorManager)
        m.config = cfg
        m._config_dirty = False
        m._pending_batches = 0
        return m

    def test_eleven_series_cost_one_save_not_eleven(
            self, tmp_path, monkeypatch, qapp):
        cfg = _config_with_series(tmp_path, 11)
        m = self._manager(cfg)
        saves = _count_saves(monkeypatch)

        for i in range(11):
            m._update_series_deferring_save(f"ch{i}", baselines={"p|s": i},
                                            last_checked="t")
        assert len(saves) == 0, (
            "saved eagerly — this is the per-series write that froze the UI "
            "once per monitored series")

        m.flush_pending_series_updates()
        assert len(saves) == 1
        assert cfg.monitored_series[7]["baselines"] == {"p|s": 7}

    def test_the_entry_is_readable_immediately_without_a_save(
            self, tmp_path, monkeypatch, qapp):
        """The regression the existing series-monitor tests caught."""
        cfg = _config_with_series(tmp_path, 2)
        m = self._manager(cfg)
        saves = _count_saves(monkeypatch)
        m._update_series_deferring_save("ch0", unseen_new=5)
        assert len(saves) == 0
        assert cfg.monitored_series[0]["unseen_new"] == 5, (
            "the badge count must be visible before the pass ends")

    def test_repeated_updates_to_one_series_accumulate(self, tmp_path, qapp):
        cfg = _config_with_series(tmp_path, 1)
        m = self._manager(cfg)
        m._update_series_deferring_save("ch0", baselines={"p|s": 1})
        m._update_series_deferring_save("ch0", unseen_new=4)
        entry = cfg.monitored_series[0]
        assert entry["baselines"] == {"p|s": 1} and entry["unseen_new"] == 4

    def test_a_clean_pass_does_not_save(self, tmp_path, monkeypatch, qapp):
        """A pass that changed nothing must not pay 132 KB."""
        cfg = _config_with_series(tmp_path, 2)
        m = self._manager(cfg)
        m._update_series_deferring_save("ch0", unseen_new=1)
        m.flush_pending_series_updates()
        assert m._config_dirty is False

        saves = _count_saves(monkeypatch)
        m.flush_pending_series_updates()
        assert len(saves) == 0, "a second flush with nothing dirty still saved"

    def test_the_pass_boundary_flushes(self, tmp_path, monkeypatch, qapp):
        """``_on_check_batch_done`` is where the single write happens."""
        cfg = _config_with_series(tmp_path, 3)
        m = self._manager(cfg)
        m._pending_batches = 1
        for i in range(3):
            m._update_series_deferring_save(f"ch{i}", unseen_new=i + 1)

        saves = _count_saves(monkeypatch)
        # Bypass the pyqtSignal emit (needs a real QObject) but run the slot body.
        from streamselect.core.series_monitor import SeriesMonitorManager
        monkeypatch.setattr(
            SeriesMonitorManager, "checking_finished",
            type("Sig", (), {"emit": lambda self: None})(), raising=False)
        SeriesMonitorManager._on_check_batch_done(m)

        assert len(saves) == 1, "the pass boundary did not flush the buffer"
        assert cfg.monitored_series[2]["unseen_new"] == 3

    def test_a_failing_save_does_not_crash_the_pass(self, tmp_path, monkeypatch, qapp):
        """A disk error must not take the watchlist check down with it."""
        from streamselect.core.config import Config
        cfg = _config_with_series(tmp_path, 1)
        m = self._manager(cfg)
        m._update_series_deferring_save("ch0", unseen_new=9)
        monkeypatch.setattr(
            Config, "save",
            lambda self: (_ for _ in ()).throw(OSError("disk full")))
        m.flush_pending_series_updates()      # must not raise
        assert m._config_dirty is False, "a failed save must not re-arm forever"
