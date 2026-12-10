"""The channel list runs in its own lane, and launch work waits for it.

On 2026-12-09 a restored search took 30 s to show (7-10 s is normal): the
launch guide refresh (284k programmes) and the game finder scanned and wrote
the catalog at the same time, and all four shared query workers sat in long
queries. The list now has its own pool, and the guide refresh, catalog check
and game finder start only after the first list comes back.
"""

from PyQt6.QtCore import QObject

from streamselect.gui import main_window_async as async_mod
from streamselect.gui.main_window_async import _AsyncMixin, _QueryResult


class _Recorder:
    def __init__(self):
        self.submitted = []

    def submit(self, fn, *args, **kwargs):
        self.submitted.append(fn)


class _Host(QObject, _AsyncMixin):
    def __init__(self):
        super().__init__()
        self.executor = _Recorder()
        self.list_executor = _Recorder()
        self._first_list_waiters = []
        self.db = None


def _result(lane: str) -> _QueryResult:
    return _QueryResult(on_result=lambda data: None, data=[], token=None,
                        token_ref=None, lane=lane)


def test_the_list_lane_never_shares_the_pool(qapp) -> None:
    host = _Host()

    host._run_query(lambda repos: None, lambda data: None, lane="list")
    host._run_query(lambda repos: None, lambda data: None)

    assert len(host.list_executor.submitted) == 1
    assert len(host.executor.submitted) == 1


def test_launch_work_waits_for_the_first_list(qapp, monkeypatch) -> None:
    fired = []
    monkeypatch.setattr(async_mod.QTimer, "singleShot",
                        staticmethod(lambda ms, fn: fired.append((ms, fn))))
    host = _Host()
    guide = object()

    host._after_first_list(guide, 2000)
    host._on_query_result(_result(""))        # a sidebar query: not the list
    assert fired == []

    host._on_query_result(_result("list"))
    assert fired == [(2000, guide)]

    host._on_query_result(_result("list"))    # released once only
    assert fired == [(2000, guide)]


def test_after_the_first_list_work_is_scheduled_directly(qapp, monkeypatch) -> None:
    fired = []
    monkeypatch.setattr(async_mod.QTimer, "singleShot",
                        staticmethod(lambda ms, fn: fired.append((ms, fn))))
    host = _Host()
    host._first_list_waiters = None

    host._after_first_list("games", 15_000)

    assert fired == [(15_000, "games")]


def test_a_list_that_never_comes_still_releases_the_work(qapp, monkeypatch) -> None:
    fired = []
    monkeypatch.setattr(async_mod.QTimer, "singleShot",
                        staticmethod(lambda ms, fn: fired.append((ms, fn))))
    host = _Host()
    host._after_first_list("guide", 2000)

    caps = [t for t in host.findChildren(async_mod.QTimer) if t.isActive()]
    assert len(caps) == 1
    assert caps[0].interval() == async_mod._FIRST_LIST_WAIT_CAP_MS
    caps[0].timeout.emit()

    assert fired == [(2000, "guide")]
