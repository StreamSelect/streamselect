"""A refresh reads the new and changed titles, and every title when what they are read with changed."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from streamselect.core.config import Config
from streamselect.core.database import ChannelDB, Database, MetadataDB, ProviderDB
from streamselect.core.models import Channel
from streamselect.core.repositories.channel import ChannelRepository
from tests.conftest import make_provider_load_thread
from tests.library_builder import seed

NAMES = {"1": "EN - Alpha (2001)", "2": "FR - Beta (2002)", "3": "Gamma"}


@pytest.fixture
def db(tmp_path, monkeypatch):
    database = Database(f"sqlite:///{tmp_path / 't.db'}")
    database.create_tables()
    with seed(database) as lib:
        lib.source("p")
    config = Config(config_dir=tmp_path)
    monkeypatch.setattr(Config, "load", classmethod(lambda cls, *a, **k: (config, False)))
    database.test_config = config
    yield database
    database.engine.dispose()


@pytest.fixture
def read(monkeypatch):
    """The names of the titles each refresh read."""
    names: list[str] = []
    real = ChannelRepository._process_prefix_batch

    def spy(self, chunk_ids, *args):
        names.extend(n for (n,) in self.session.query(ChannelDB.name).filter(ChannelDB.id.in_(chunk_ids)))
        return real(self, chunk_ids, *args)
    monkeypatch.setattr(ChannelRepository, "_process_prefix_batch", spy)
    return names


def _channels(names, category="Films", num=0):
    return [Channel(id=f"p:{sid}", source_id=sid, provider_id="p", name=name, media_type="movie",
                    stream_url="http://example.com/x", category=category,
                    raw_data={"num": num + i, "name": name}) for i, (sid, name) in enumerate(names.items())]


def _refresh(db, names, *, kind="full", stop_before_reading=False, **how):
    thread = make_provider_load_thread(db, "p", kind=kind)
    channels = _channels(names, **how)
    session = db.get_session()
    try:
        thread._changed_detected_ids = thread._store_channels(session, channels, len(channels))
    finally:
        session.close()
    if not stop_before_reading:
        thread._update_prefixes_in_thread()


def _fields(db):
    with db.session_scope(commit=False) as s:
        return {c.source_id: (c.detected_title, c.detected_prefix, c.detected_year, c.content_key)
                for c in s.query(ChannelDB)}


def test_the_second_refresh_reads_only_what_is_new_or_changed(db, read):
    _refresh(db, NAMES)
    assert sorted(read) == sorted(NAMES.values()), "a first refresh reads them all"
    before = _fields(db)
    read.clear()
    _refresh(db, NAMES, num=7)
    assert read == [], "a new list position is not a new title"
    _refresh(db, {**NAMES, "2": "DE - Delta (2003)", "4": "ES - Epsilon (2004)"})
    assert sorted(read) == ["DE - Delta (2003)", "ES - Epsilon (2004)"]
    after = _fields(db)
    assert after["2"][:3] == ("Delta", "DE", "2003") and after["4"][:3] == ("Epsilon", "ES", "2004")
    assert after["1"] == before["1"] and after["3"] == before["3"]


def test_a_refresh_that_stopped_before_reading_is_made_up_for(db, read):
    _refresh(db, NAMES)
    changed = {**NAMES, "2": "DE - Delta (2003)"}
    _refresh(db, changed, stop_before_reading=True)
    read.clear()
    _refresh(db, changed)
    assert sorted(read) == sorted(changed.values())
    assert _fields(db)["2"][0] == "Delta"


@pytest.mark.parametrize("what", ["restricted words", "separators", "app version"])
def test_every_title_is_read_when_what_they_are_read_with_changed(db, read, monkeypatch, what):
    _refresh(db, NAMES)
    read.clear()
    if what == "restricted words":
        db.test_config.restricted_keywords = ["alpha"]
    elif what == "app version":
        monkeypatch.setattr("streamselect.data.title_reading.__version__", "99")
    else:
        real = make_provider_load_thread

        def with_separators(*a, **k):
            thread = real(*a, **k)
            thread._separators = [" ~ "]
            return thread
        monkeypatch.setitem(globals(), "make_provider_load_thread", with_separators)
    _refresh(db, NAMES)
    assert sorted(read) == sorted(NAMES.values())


def test_a_year_that_came_with_the_details_is_picked_up(db, read):
    _refresh(db, NAMES)
    with db.session_scope() as s:
        s.add(MetadataDB(id="m", title="Gamma", year=1999, fetched_at=datetime.now() + timedelta(seconds=1)))
        s.flush()
        s.query(ChannelDB).filter_by(source_id="3").update({"metadata_id": "m"})
    read.clear()
    _refresh(db, NAMES)
    assert read == ["Gamma"] and _fields(db)["3"][2] == "1999"


def test_a_live_refresh_does_not_vouch_for_the_films_it_did_not_read(db, read):
    _refresh(db, {}, kind="live_only")
    with db.session_scope(commit=False) as s:
        assert s.get(ProviderDB, "p").titles_read_with is None
    _refresh(db, NAMES)
    read.clear()
    _refresh(db, {}, kind="live_only")
    with db.session_scope(commit=False) as s:
        assert s.get(ProviderDB, "p").titles_read_with, "everything was read already, and still is"
    assert read == []


def test_a_region_copied_from_another_copy_stays(db, read):
    """Reading a title again used to empty it and fill it back, one row at a time."""
    names = {"1": "Alpha (2001) (US)", "2": "Alpha (2001)"}
    _refresh(db, names)

    def regions():
        with db.session_scope(commit=False) as s:
            return {c.source_id: c.detected_region for c in s.query(ChannelDB)}
    first = regions()
    assert first["1"] and first["2"] == first["1"], "the copy took the other's region"
    read.clear()
    _refresh(db, names)
    assert regions() == first and read == []
