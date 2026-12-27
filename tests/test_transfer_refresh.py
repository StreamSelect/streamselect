"""Transfers are read off the UI thread, one read at a time, and unchanged rows stay put."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

from streamselect.core.config import Config
from streamselect.core.database import ChannelDB, Database, ProviderDB
from streamselect.core.download_manager import DownloadProgress
from streamselect.core.repositories import RepositoryFactory
from streamselect.gui.sidebar.downloads import DownloadsSection
from tests.conftest import destroy_widget, make_downloads_mixin_host
from tests.library_builder import seed


@pytest.fixture
def db(tmp_path):
    database = Database(f"sqlite:///{tmp_path / 't.db'}")
    database.create_tables()
    yield database
    database.engine.dispose()


@pytest.fixture
def host(db, tmp_path):
    """A host whose worker jobs wait in ``jobs`` until the test runs them."""
    host = make_downloads_mixin_host(db, Config(config_dir=tmp_path))
    host.jobs, host.pushed = [], []
    host._run_data = lambda job, done, *, on_error: host.jobs.append((job, done, on_error))
    host.sidebar_sections = {"recordings": SimpleNamespace(refresh_progress=host.pushed.append)}
    return host


def _finish(host):
    job, done, _on_error = host.jobs.pop(0)
    done(job(host.data))


def test_nothing_is_read_on_the_ui_thread(host, monkeypatch):
    reads = []
    monkeypatch.setattr(host.recording_manager, "progress", lambda: reads.append(1) or [])
    host._refresh_transfer_sections()
    assert reads == [] and len(host.jobs) == 1
    _finish(host)
    assert reads == [1] and host.pushed == [[]]


def test_a_change_during_a_read_is_read_after_it(host):
    host._refresh_transfer_sections()
    host._refresh_transfer_sections()
    host._refresh_transfer_sections()
    assert len(host.jobs) == 1, "one read at a time"
    _finish(host)
    assert len(host.jobs) == 1, "and one more for what changed meanwhile"
    _finish(host)
    assert host.jobs == []


def test_a_failed_read_does_not_stop_the_next_one(host):
    host._refresh_transfer_sections()
    _job, _done, on_error = host.jobs.pop(0)
    on_error(OSError("disk"))
    host._refresh_transfer_sections()
    assert len(host.jobs) == 1


def test_a_read_names_the_source_that_is_recording_and_the_room_left(db, host, monkeypatch):
    with seed(db) as lib:
        lib.source("p1", name="Cedar")
        lib.source("p2", name="Birch")
    monkeypatch.setattr(host.recording_manager, "progress", lambda: [
        SimpleNamespace(provider_id="p1", state="recording"),
        SimpleNamespace(provider_id="p2", state="scheduled")])
    monkeypatch.setattr("streamselect.gui.transfer_refresh.shutil.disk_usage",
                        lambda _path: SimpleNamespace(free=7))
    read = host._read_transfers(host.data)
    assert (read.source_names, read.free_bytes) == ({"p1": "Cedar"}, 7)


def test_unchanged_downloads_keep_their_rows_and_the_selection(qapp, tmp_path):
    section = DownloadsSection(Config(config_dir=tmp_path), db=None)
    now = datetime(2026, 12, 26, 12, 0)

    def row(**kw):
        return DownloadProgress(**{
            "id": "d", "channel_id": "c", "channel_name": "Film", "provider_id": "p", "state": "completed",
            "downloaded_bytes": 5, "total_bytes": 5, "dest_path": "/x.mkv", "error": None,
            "paused_by_playback": False, "updated_at": now, **kw})
    section.refresh_progress([row()], now=now)
    lst = section.downloads_list
    lst.setCurrentRow(1)
    widget = lst.itemWidget(lst.item(1))
    section.refresh_progress([row()], now=now)
    assert lst.itemWidget(lst.item(1)) is widget and lst.currentRow() == 1
    section.refresh_progress([row(file_missing=True)], now=now)
    assert lst.itemWidget(lst.item(1)) is not widget, "the file went, so the row says so"
    destroy_widget(section)


def test_hidden_sources_are_the_turned_off_and_the_deleted(db):
    with seed(db) as lib:
        lib.source("on")
        lib.source("off", active=False)
        lib.source("gone")
        for pid in ("on", "off", "gone"):
            lib.channel("Film", id=f"c-{pid}", source=pid)
    with db.session_scope() as s:
        s.query(ProviderDB).filter_by(id="gone").delete()
    with db.session_scope(commit=False) as s:
        assert s.query(ChannelDB).count() == 3
        assert set(RepositoryFactory(s).providers.get_hidden_provider_ids()) == {"off", "gone"}


def test_core_and_data_never_import_the_gui():
    import ast
    import pathlib
    root = pathlib.Path(__file__).resolve().parent.parent / "streamselect"
    found = [f"{path.name}:{node.lineno}"
             for package in ("core", "data", "providers", "metadata_providers")
             for path in (root / package).rglob("*.py")
             for node in ast.walk(ast.parse(path.read_text()))
             if (isinstance(node, ast.ImportFrom) and (node.module or "").startswith("streamselect.gui"))
             or (isinstance(node, ast.Import) and any(a.name.startswith("streamselect.gui") for a in node.names))]
    assert found == []
