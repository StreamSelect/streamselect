"""The sidebar and Discover share one kept answer; only a change that matters replaces it."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from streamselect.core.config import Config
from streamselect.core.database import Database
from streamselect.core.preference_engine import ScoredChannel
from streamselect.data import recommended_shelf as rs
from streamselect.data.layer import Data
from streamselect.gui.sidebar.recommended import RecommendedSection
from tests.conftest import destroy_widget
from tests.library_builder import seed


@pytest.fixture
def library(tmp_path, monkeypatch):
    db = Database(f"sqlite:///{tmp_path / 'r.db'}")
    db.create_tables()
    with seed(db) as lib:
        for i in range(4):
            lib.channel(f"Film {i}", id=f"c{i}", content_key=f"film{i}|movie")
        lib.channel("Film 1", id="other-copy", content_key="film1|movie")
        lib.channel("Unrelated", id="u")
    runs = []

    def score(session, weights, limit, **_scope):
        runs.append(limit)
        return [ScoredChannel(channel_id=f"c{i}", channel_name=f"Film {i}", media_type="movie",
                              score=9.0 - i, matching_genres=["Drama"], matching_keywords=[],
                              director=None, poster_url=None, reason="Drama",
                              score_people=("Ann",)) for i in range(4)]
    monkeypatch.setattr("streamselect.data.preference_scoring.score_candidates", score)
    monkeypatch.setattr("streamselect.data.preference_scoring.compute_weights",
                        lambda *a, **k: MagicMock(is_empty=lambda: False))
    yield db, Config(config_dir=tmp_path), runs
    db.engine.dispose()


def _picks(db, config, **kw):
    return [r.channel_id for r in Data(db).recommendations.picks(config, **kw)[0]]


def test_the_sidebar_and_discover_use_one_answer(library):
    db, config, runs = library
    assert _picks(db, config) == ["c0", "c1", "c2", "c3"]
    with db.session_scope(commit=False) as s:
        assert [c.channel_id for c in rs.get_recommended(s, config)] == ["c0", "c1", "c2", "c3"]
    assert len(runs) == 1


def test_queueing_or_turning_one_down_takes_it_away_without_a_new_answer(library):
    db, config, runs = library
    _picks(db, config)
    data = Data(db)
    data.queue.toggle("other-copy")            # another copy of Film 1
    data.user_state.set_not_interested("c2", True)
    data.user_state.set_hidden("c3", True)
    assert _picks(db, config) == ["c0"] and len(runs) == 1
    data.queue.toggle("other-copy")
    assert _picks(db, config) == ["c0", "c1"], "taken off the queue, it is back"


def test_a_like_or_refresh_works_it_out_again(library):
    db, config, runs = library
    _picks(db, config)
    Data(db).user_state.toggle_rating("u", 1)
    _picks(db, config)
    assert len(runs) == 2
    _picks(db, config, again=True)
    assert len(runs) == 3


def test_the_kept_answer_survives_being_saved(library, tmp_path):
    import json
    db, config, runs = library
    first = Data(db).recommendations.picks(config)[0]
    config.discover_recommended_cache = json.loads(json.dumps(config.discover_recommended_cache))
    assert Data(db).recommendations.picks(config)[0] == first and len(runs) == 1


def test_quick_likes_ask_once_and_leave_the_rows_up(qapp, tmp_path):
    section = RecommendedSection(Config(config_dir=tmp_path), db=None)
    section._executor.shutdown()
    section._executor = MagicMock()
    row = ScoredChannel(channel_id="a", channel_name="A", media_type="movie", score=1.0,
                        matching_genres=[], matching_keywords=[], director=None,
                        poster_url=None, reason="")
    section._on_rec_data_ready(([row], {}))
    for _ in range(5):
        section.refresh()
    assert section._executor.submit.call_count == 1
    assert section.count_content_rows(section._list) == 1, "the old rows stay until new ones come"
    destroy_widget(section)
