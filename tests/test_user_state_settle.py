"""After a refresh the user's state lets go of a reused number and comes back to
a channel listed again (user state phase 3).

Real Database on a file; the last test drives the refresh's own store path.
"""

from __future__ import annotations

from sqlalchemy import text

from streamselect.core.database import ChannelDB, Database, EpisodeDB
from streamselect.core.models import Provider
from streamselect.core.provider_loader import ProviderLoadThread
from streamselect.core.user_state_settle import RELEASED, settle_after_refresh, settle_episodes
from tests.conftest import make_channel_double


def _db(tmp_path, channels):
    db = Database(f"sqlite:///{tmp_path / 'lib.db'}")
    db.create_tables()
    with db.session_scope() as session:
        for cid, sid, name, media_type in channels:
            session.add(ChannelDB(id=cid, provider_id="p1", source_id=sid, name=name,
                                  media_type=media_type))
    return db


def _sql(db, sql, **params):
    with db.engine.begin() as conn:
        return conn.execute(text(sql), params).all() if sql.startswith("SELECT") else \
            conn.execute(text(sql), params)


def _settle(db):
    with db.session_scope() as session:
        return settle_after_refresh(session, "p1")


def test_a_channel_listed_again_under_a_new_id_gets_its_state_back(tmp_path):
    db = _db(tmp_path, [("p1_5", "5", "EN - Heat (1995)", "movie")])
    _sql(db, "UPDATE channels SET is_favorite = 1, watch_progress = 600 WHERE id = 'p1_5'")
    # The source stopped listing it; later lists it again, stored under a typed id.
    _sql(db, "DELETE FROM channels WHERE id = 'p1_5'")
    _sql(db, "INSERT INTO channels (id, provider_id, source_id, name, media_type, "
             "signal_dead_streak) VALUES ('p1_movie-5', 'p1', '5', 'EN - Heat (1995)', 'movie', 0)")

    assert _settle(db) == {"rekeyed": 1, "released": 0, "moved": 0, "restored": 1}
    assert _sql(db, "SELECT is_favorite, watch_progress FROM channels") == [(1, 600)]
    assert _sql(db, "SELECT channel_id FROM user_channel_state") == [("p1_movie-5",)]


def test_a_reused_number_lets_go_and_the_new_title_inherits_nothing(tmp_path):
    db = _db(tmp_path, [("p1_7", "7", "DK - Matador (1978)", "movie")])
    _sql(db, "UPDATE channels SET is_favorite = 1, play_count = 2 WHERE id = 'p1_7'")
    _sql(db, "UPDATE channels SET name = 'EN - Some Other Film (2020)' WHERE id = 'p1_7'")

    assert _settle(db)["released"] == 1
    assert _sql(db, "SELECT is_favorite, play_count FROM channels") == [(0, 0)]
    [(key, title, favorite)] = _sql(db, "SELECT channel_id, title, is_favorite FROM user_channel_state")
    assert key.startswith("p1_7" + RELEASED) and (title, favorite) == ("DK - Matador (1978)", 1)
    assert _settle(db)["released"] == 0           # kept aside once, not again each refresh


def test_a_reused_number_follows_its_title_to_a_new_number(tmp_path):
    db = _db(tmp_path, [("p1_7", "7", "DK - Matador (1978)", "movie"),
                        ("p1_9", "9", "DK - Matador (1978)", "movie")])
    _sql(db, "UPDATE channels SET is_hidden = 1 WHERE id = 'p1_7'")
    _sql(db, "UPDATE channels SET name = 'EN - Some Other Film (2020)' WHERE id = 'p1_7'")

    assert _settle(db)["moved"] == 1
    assert _sql(db, "SELECT id, is_hidden FROM channels ORDER BY id") == [("p1_7", 0), ("p1_9", 1)]
    assert _sql(db, "SELECT channel_id, is_hidden FROM user_channel_state") == [("p1_9", 1)]


def test_a_live_slot_and_a_re_listed_title_keep_their_state(tmp_path):
    db = _db(tmp_path, [("p1_1", "1", "NHL | 01 - 7pm Bruins @ Wild", "live"),
                        ("p1_2", "2", "EN - Heat (1995)", "movie")])
    _sql(db, "UPDATE channels SET is_favorite = 1")
    _sql(db, "UPDATE channels SET name = 'NHL | 01 - 1pm Blues @ Predators' WHERE id = 'p1_1'")
    _sql(db, "UPDATE channels SET name = 'EN - Heat (1995) (US)' WHERE id = 'p1_2'")

    assert not any(_settle(db).values())
    assert _sql(db, "SELECT is_favorite FROM channels") == [(1,), (1,)]


def test_episodes_listed_again_get_their_progress_back(tmp_path):
    db = _db(tmp_path, [])
    with db.session_scope() as session:
        session.add(EpisodeDB(id="p1_e1", season_id="s1", series_id="9", provider_id="p1",
                              episode_id="e1", episode_num=1, season_num=1, title="Pilot",
                              watch_progress=300, watch_percent=40))
    with db.engine.begin() as conn:     # lost while the triggers were absent
        conn.execute(text("DROP TRIGGER user_episode_state_on_update"))
        conn.execute(text("UPDATE episodes SET watch_progress = 0, watch_percent = 0"))
    with db.session_scope() as session:
        assert settle_episodes(session, "p1", "9") == 1
    assert _sql(db, "SELECT watch_progress, watch_percent FROM episodes") == [(300, 40)]


def test_the_refresh_store_path_settles(tmp_path):
    db = _db(tmp_path, [("p1_7", "7", "DK - Matador (1978)", "movie")])
    _sql(db, "UPDATE channels SET is_favorite = 1 WHERE id = 'p1_7'")
    provider = Provider.__new__(Provider)
    provider.id, provider.name, provider.type, provider.urls = "p1", "One", "xtream", []
    thread = ProviderLoadThread(provider, db)
    incoming = make_channel_double(id="p1_7", source_id="7", provider_id="p1",
                                   name="US| NEWS CHANNEL HD", stream_url="http://example.com/s",
                                   category="News", category_id="1", logo_url="",
                                   media_type="movie", raw_data={})
    session = db.get_session()
    try:
        thread._store_channels(session, [incoming], total=1)
    finally:
        session.close()
    assert _sql(db, "SELECT name, is_favorite FROM channels") == [("US| NEWS CHANNEL HD", 0)]
