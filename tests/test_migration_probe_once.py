"""At launch the pending-migration probe runs once, not twice.

``evaluate_pending_async`` (gates the launch fetches) and ``run_pending`` (runs
the migrations) are queued back to back on one worker; each scanned every task's
``needs_run`` — several are table scans — costing ~1.1 s on a large library. The
run pass now reuses a fresh probe: nothing can run between them on that worker.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from streamselect.core import migration_manager as mm


class _CountingTask:
    id, label = "counting", "Counting"

    def __init__(self):
        self.probes = 0

    def needs_run(self, config) -> bool:
        self.probes += 1
        return False

    def run(self, progress_cb, is_cancelled) -> None:  # never pending
        raise AssertionError("not pending")


def _launch(qapp) -> int:
    mgr = mm.MigrationManager(config=MagicMock(), db=MagicMock())
    task = _CountingTask()
    mgr.register(task)
    mgr.evaluate_pending_async()
    mgr.run_pending()
    # Both passes are queued on the one worker; a job queued after them finishes
    # last. shutdown() alone would CANCEL the second pass and prove nothing.
    mgr._executor.submit(lambda: None).result(timeout=10)
    mgr.shutdown()
    return task.probes


def test_the_run_pass_reuses_the_launch_probe(qapp):
    assert _launch(qapp) == 1


def test_a_stale_probe_is_taken_again(qapp, monkeypatch):
    monkeypatch.setattr(mm, "PROBE_REUSE_SECONDS", 0.0)
    assert _launch(qapp) == 2
