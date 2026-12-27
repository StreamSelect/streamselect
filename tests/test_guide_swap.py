"""A guide refresh never leaves the guide empty: each channel has its old schedule or its new one."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from streamselect.core.config import Config
from streamselect.core.database import Database, EpgProgramDB, ProviderDB
from streamselect.data.areas import epg_store
from streamselect.data.epg_matching import GuideLinks
from streamselect.data.layer import Data
from tests.library_builder import seed

NOW = datetime(2026, 12, 26, 12, 0)
CHANNELS = ("a", "b", "c")


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(epg_store, "STORE_BATCH", 4)
    database = Database(f"sqlite:///{tmp_path / 'g.db'}")
    database.create_tables()
    with seed(database) as lib:
        lib.source("p1")
        lib.source("p2")
    yield database
    database.engine.dispose()


def _guide(label: str, channels=CHANNELS, each: int = 4) -> tuple[list, list]:
    return ([SimpleNamespace(epg_id=c, display_name=c) for c in channels],
            [SimpleNamespace(channel_id=c, title=f"{label} {c}{i}", description="",
                             start_time=NOW + timedelta(hours=i), stop_time=NOW + timedelta(hours=i + 1),
                             is_live=False, is_new=False) for i in range(each) for c in channels])


def _store(db, config, label, *, provider="p1", progress=lambda *_a: None, partial=False, **guide):
    channels, programmes = _guide(label, **guide)
    return Data(db).epg_store.store_guide(
        provider, channels, programmes, partial=partial, config=config, now=NOW,
        honest_end=NOW, progress=progress)


def _titles(db, provider="p1") -> dict[str, set[str]]:
    """Which guides each channel's stored programmes came from, and how many there are."""
    found: dict[str, list[str]] = {}
    with db.session_scope(commit=False) as s:
        for epg_id, title in s.query(EpgProgramDB.channel_epg_id, EpgProgramDB.title).filter_by(
                provider_id=provider):
            found.setdefault(epg_id, []).append(title.split()[0])
    return {c: (len(t), set(t)) for c, t in found.items()}


def test_every_channel_is_whole_at_every_moment_of_a_refresh(db, tmp_path):
    config = Config(config_dir=tmp_path)
    _store(db, config, "old")
    seen = []
    _store(db, config, "new", progress=lambda *_a: seen.append(_titles(db)))
    assert any(len({frozenset(t) for _n, t in guide.values()}) == 2 for guide in seen), (
        "the test looked while some channels were new and some old")
    for guide in seen:
        assert set(guide) == set(CHANNELS)
        assert all(n == 4 and len(t) == 1 for n, t in guide.values()), guide
    assert _titles(db) == {c: (4, {"new"}) for c in CHANNELS}


def test_a_run_that_stops_part_way_leaves_whole_channels_and_is_fetched_again(db, tmp_path):
    config = Config(config_dir=tmp_path)
    _store(db, config, "old")
    with db.session_scope() as s:
        s.get(ProviderDB, "p1").epg_last_fetched = None

    def stop(current, _total, _message):
        if current > 4:
            raise RuntimeError("closed")
    with pytest.raises(RuntimeError):
        _store(db, config, "new", progress=stop)
    guide = _titles(db)
    assert set(guide) == set(CHANNELS) and all(n == 4 and len(t) == 1 for n, t in guide.values())
    with db.session_scope(commit=False) as s:
        assert s.get(ProviderDB, "p1").epg_last_fetched is None
    _store(db, config, "newer")
    assert _titles(db) == {c: (4, {"newer"}) for c in CHANNELS}


def test_channels_the_new_guide_dropped_go_and_other_sources_stay(db, tmp_path):
    config = Config(config_dir=tmp_path)
    _store(db, config, "old")
    _store(db, config, "other", provider="p2")
    stored = _store(db, config, "new", channels=("a", "d"))
    assert _titles(db) == {"a": (4, {"new"}), "d": (4, {"new"})} and stored.count == 8
    assert _titles(db, "p2") == {c: (4, {"other"}) for c in CHANNELS}


def test_a_renamed_guide_channel_never_shows_twice(db, tmp_path, monkeypatch):
    """The stream's programmes under its old guide id go as the new ones arrive."""
    config = Config(config_dir=tmp_path)
    monkeypatch.setattr("streamselect.data.epg_matching.guide_links",
                        lambda _s, channels, *_a: GuideLinks({c.epg_id: f"stream-{c.epg_id[0]}" for c in channels}, {}))
    _store(db, config, "old")
    counts = []

    def look(*_a):
        with db.session_scope(commit=False) as s:
            for c in CHANNELS:
                counts.append(s.query(EpgProgramDB).filter_by(channel_db_id=f"stream-{c}").count())
    _store(db, config, "new", channels=("a2", "b2", "c2"), progress=look)
    assert counts and set(counts) == {4}
    assert set(_titles(db)) == {"a2", "b2", "c2"}


def test_a_shorter_partial_guide_changes_nothing(db, tmp_path):
    config = Config(config_dir=tmp_path)
    _store(db, config, "old")
    assert _store(db, config, "new", partial=True, each=2).kept
    assert _titles(db) == {c: (4, {"old"}) for c in CHANNELS}
