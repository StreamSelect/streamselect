"""``Data.series``: the series tree, an episode's play record and its watch state.

Real Database on a file.
"""

from __future__ import annotations

from streamselect.core.database import ChannelDB, Database, EpisodeDB, ProviderDB, SeasonDB
from streamselect.data.layer import Data


def _db(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'lib.db'}")
    db.create_tables()
    with db.session_scope() as s:
        for pid in ("p1", "p2"):
            s.add(ProviderDB(id=pid, name=pid.upper(), type="xtream", url="http://example.com",
                             is_active=True))
            s.add(ChannelDB(id=f"{pid}_s", provider_id=pid, source_id="40", name="The Show",
                            media_type="series", content_key="the show|series"))
        for n in (1, 2):
            s.add(SeasonDB(id=f"p1_40_s{n}", series_id="40", provider_id="p1", season_number=n,
                           name=f"Season {n}", episode_count=1))
        s.add(EpisodeDB(id="e1", season_id="p1_40_s1", series_id="40", provider_id="p1",
                        episode_id="1", episode_num=1, season_num=1, title="Pilot",
                        stream_url="http://example.com/old.mp4"))
    return db


def test_the_tree_lists_each_season_s_episodes_and_offers_copies_for_an_empty_one(tmp_path):
    seasons, copies = Data(_db(tmp_path)).series.tree("p1_s", "40", "p1")
    assert [(s.season_num, [e.id for e in eps]) for s, eps in seasons] == [(1, ["e1"]), (2, [])]
    assert [c.channel_id for c in copies] == ["p2_s"]


def test_a_play_marks_the_episode_and_its_series(tmp_path):
    db = _db(tmp_path)
    series = Data(db).series
    assert series.record_play("e1", "p1", "40") is True
    assert series.record_play("e1", "p1", "gone") is False
    with db.session_scope() as s:
        assert s.get(EpisodeDB, "e1").play_count == 2
        assert s.get(ChannelDB, "p1_s").last_played is not None


def test_watch_state_failover_url_and_the_queue_read(tmp_path):
    db = _db(tmp_path)
    series = Data(db).series
    series.mark_watched(["e1"], True)
    series.keep_stream_url("e1", "http://example.com/new.mp4")
    state = series.watch_states(["e1", "gone"])
    assert list(state) == ["e1"] and state["e1"]["is_watched"] and state["e1"]["watch_completed"]
    assert series.playable_episode("e1").stream_url == "http://example.com/new.mp4"
    assert [e.id for e in series.season_episodes("p1_40_s1")] == ["e1"]
