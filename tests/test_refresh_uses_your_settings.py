"""The name pass marks restricted channels from the user's settings, not the shipped ones."""

from __future__ import annotations

import pytest

from streamselect.core.config import Config
from streamselect.core.database import ChannelDB, Database
from streamselect.core.migrations.prefix_rescan import PrefixRescanTask
from streamselect.core.migrations.restricted_backfill import RestrictedBackfillTask
from streamselect.data.catalog_store import CatalogStoreMixin
from streamselect.data.layer import Data
from tests.conftest import make_provider_load_thread
from tests.library_builder import seed


@pytest.fixture
def db(tmp_path):
    database = Database(f"sqlite:///{tmp_path / 't.db'}")
    database.create_tables()
    with seed(database) as lib:
        lib.channel("Zebra Lounge", id="z")
    yield database
    database.engine.dispose()


def _restricted(db) -> bool:
    with db.session_scope(commit=False) as session:
        return bool(session.get(ChannelDB, "z").detected_restricted)


def _mine(tmp_path) -> Config:
    config = Config(config_dir=str(tmp_path / "cfg"))
    config.restricted_keywords = ["zebra"]
    return config


def test_a_refresh_reads_your_restricted_words(db, tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "load", classmethod(lambda cls, *a, **k: (_mine(tmp_path), False)))
    CatalogStoreMixin._update_prefixes_in_thread(make_provider_load_thread(db, "p"))
    assert _restricted(db)


@pytest.mark.parametrize("task_cls", [PrefixRescanTask, RestrictedBackfillTask])
def test_an_upgrade_pass_reads_them_too(db, tmp_path, task_cls):
    task = task_cls(db)
    task.needs_run(_mine(tmp_path))
    task.run(lambda done, total: None, lambda: False)
    assert _restricted(db)


def test_a_rescan_from_exclusions_reads_them_too(db, tmp_path):
    Data(db).exclusions.rescan_prefixes([" - "], _mine(tmp_path))
    assert _restricted(db)
