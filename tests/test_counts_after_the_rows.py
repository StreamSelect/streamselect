"""The rows come first; what the filters hide is counted after, and only if still wanted."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from streamselect.core.database import Database
from streamselect.data.layer import Data
from streamselect.gui.main_window_channels import _ChannelListMixin
from tests.conftest import channel_query_params
from tests.library_builder import seed


@pytest.fixture
def db(tmp_path):
    database = Database(f"sqlite:///{tmp_path / 't.db'}")
    database.create_tables()
    with seed(database) as lib:
        for name in ("Alpha", "Beta", "Spam One", "Spam Two"):
            lib.channel(name)
    yield database
    database.engine.dispose()


def _load(db, **params):
    return Data(db).channel_list.load(
        channel_query_params(given_provider_id=None, **params), excluded_ids=set(), default_icon="")


def test_the_rows_arrive_without_waiting_for_the_counts(db):
    rows, params = _load(db, excluded_keywords=["spam"])
    assert [r.name for r in rows] == ["Alpha", "Beta"]
    assert params["hidden_by_keywords"] == 0, "not counted yet"
    counts = Data(db).channel_list.hidden_counts(params["counts_plan"], lambda: True)
    assert (counts["hidden_by_keywords"], counts["hidden_by_keywords_is_floor"]) == (2, False)


def test_an_empty_list_is_counted_at_once_since_its_message_is_the_counts(db):
    rows, params = _load(db, excluded_keywords=["a", "spam"])
    assert rows == [] and params["hidden_by_keywords"] == 4 and "counts_plan" not in params


def test_nothing_to_count_asks_for_nothing(db):
    assert "counts_plan" not in _load(db)[1]


def test_counts_stop_once_another_load_has_started(db):
    plan = _load(db, excluded_keywords=["spam"])[1]["counts_plan"]
    assert Data(db).channel_list.hidden_counts(plan, lambda: False) is None


def _host(db, hidden=False):
    host = SimpleNamespace(_load_channels_token=[1], jobs=[], shown=[], status=lambda *a, **k: None,
                           channels_list=SimpleNamespace(isHidden=lambda: hidden))
    host._run_data = lambda job, done, **_k: host.jobs.append((job, done))
    host._set_filter_counts = lambda p: host.shown.append(("label", p["filtered_out_count"]))
    host._show_filter_counts = lambda p: host.shown.append(("bar", p["hidden_by_keywords"]))
    params = _load(db, excluded_keywords=["spam"])[1]
    _ChannelListMixin._count_what_filters_hide(host, params.pop("counts_plan"), params)
    return host


def test_the_label_and_the_bar_get_the_counts_when_they_come(db):
    host = _host(db)
    (job, done), = host.jobs
    done(job(Data(db)))
    assert host.shown == [("label", 0), ("bar", 2)]


@pytest.mark.parametrize("why", ["another load", "another view"])
def test_late_counts_never_land_on_something_else(db, why):
    host = _host(db, hidden=why == "another view")
    (job, done), = host.jobs
    counts = job(Data(db))
    if why == "another load":
        host._load_channels_token[0] = 2
    done(counts)
    assert host.shown == []
