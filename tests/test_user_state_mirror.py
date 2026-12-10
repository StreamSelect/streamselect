"""The user state tables follow every write to the source rows (phase 1).

Real Database on a file. The writers are the app's own (favorite toggle, episode
play), so a trigger that missed a column or a shape would show here, not later
when readers switch over.
"""

from __future__ import annotations

from types import SimpleNamespace

from sqlalchemy import text

from streamselect.core.database import ChannelDB, Database, EpisodeDB
from streamselect.core.migrations.user_state_seed import CURRENT_VERSION, UserStateSeedTask
from streamselect.core.repositories.channel import ChannelRepository
from streamselect.core.repositories.episode import EpisodeRepository


def _library(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'lib.db'}")
    db.create_tables()
    with db.session_scope() as session:
        for n in range(3):
            session.add(ChannelDB(id=f"p1_{n}", provider_id="p1", source_id=str(n),
                                  name=f"Title {n}", media_type="movie"))
        session.add(EpisodeDB(id="p1_e1", season_id="s1", series_id="9", provider_id="p1",
                              episode_id="e1", episode_num=1, season_num=1, title="Pilot",
                              series_name="Show"))
    return db


def _rows(db, sql):
    with db.engine.connect() as conn:
        return conn.execute(text(sql)).all()


def test_a_favorite_reaches_the_state_table_and_follows_it_back(tmp_path):
    db = _library(tmp_path)
    assert _rows(db, "SELECT * FROM user_channel_state") == []   # no state, no row

    with db.session_scope() as session:
        assert ChannelRepository(session).toggle_favorite("p1_1") is True
    assert _rows(db, "SELECT channel_id, provider_id, source_id, title, is_favorite "
                     "FROM user_channel_state") == [("p1_1", "p1", "1", "Title 1", 1)]

    with db.session_scope() as session:
        assert ChannelRepository(session).toggle_favorite("p1_1") is False
    # Back to default is still recorded: the row follows, it is not left saying "favorite".
    assert _rows(db, "SELECT is_favorite FROM user_channel_state") == [(0,)]


def test_catalog_writes_and_bulk_resets_make_no_rows(tmp_path):
    db = _library(tmp_path)
    with db.engine.begin() as conn:
        conn.execute(text("UPDATE channels SET name = name || ' (2020)', category = 'X'"))
        conn.execute(text("UPDATE channels SET rec_shown_count = 0, play_count = 0"))
    assert _rows(db, "SELECT * FROM user_channel_state") == []


def test_the_title_snapshot_is_the_first_one_recorded(tmp_path):
    db = _library(tmp_path)
    with db.engine.begin() as conn:
        conn.execute(text("UPDATE channels SET is_hidden = 1 WHERE id = 'p1_2'"))
        # The source reuses the id for another title; a later counter write must
        # not overwrite the evidence.
        conn.execute(text("UPDATE channels SET name = 'Something Else' WHERE id = 'p1_2'"))
        conn.execute(text("UPDATE channels SET rec_shown_count = 4 WHERE id = 'p1_2'"))
    assert _rows(db, "SELECT title, is_hidden, rec_shown_count FROM user_channel_state") == [
        ("Title 2", 1, 4)]


def test_state_outlives_its_source_row(tmp_path):
    db = _library(tmp_path)
    with db.engine.begin() as conn:
        conn.execute(text("UPDATE channels SET user_category = 'Mine', category_mood = 'like', "
                          "watch_progress = 120 WHERE id = 'p1_0'"))
        conn.execute(text("DELETE FROM channels WHERE id = 'p1_0'"))
        # Listed again with defaults: the insert carries no state, so nothing is overwritten.
        conn.execute(text("INSERT INTO channels (id, provider_id, source_id, name, "
                          "signal_dead_streak) VALUES ('p1_0', 'p1', '0', 'Title 0', 0)"))
    assert _rows(db, "SELECT user_category, category_mood, watch_progress "
                     "FROM user_channel_state") == [("Mine", "like", 120)]


def test_an_episode_play_reaches_the_episode_table(tmp_path):
    db = _library(tmp_path)
    with db.session_scope() as session:
        EpisodeRepository(session).mark_played("p1_e1")
    assert _rows(db, "SELECT episode_id, series_id, title, series_name, play_count, "
                     "last_played IS NOT NULL FROM user_episode_state") == [
        ("p1_e1", "9", "Pilot", "Show", 1, 1)]


def test_the_seed_copies_older_state_and_keeps_newer_trigger_rows(tmp_path):
    db = _library(tmp_path)
    with db.engine.begin() as conn:
        # State written before the triggers existed (an older build).
        for name in ("user_channel_state_on_update", "user_episode_state_on_update"):
            conn.execute(text(f"DROP TRIGGER {name}"))
        conn.execute(text("UPDATE channels SET play_count = 3, is_favorite = 1 WHERE id = 'p1_0'"))
        conn.execute(text("UPDATE episodes SET is_watched = 1 WHERE id = 'p1_e1'"))
    db.create_tables()   # the next launch puts the triggers back
    with db.engine.begin() as conn:
        conn.execute(text("UPDATE channels SET is_hidden = 1 WHERE id = 'p1_1'"))
        conn.execute(text("UPDATE user_channel_state SET title = 'kept' WHERE channel_id = 'p1_1'"))

    config = SimpleNamespace(user_state_seed_version=0, save=lambda: None)
    task = UserStateSeedTask(db)
    assert task.needs_run(config)
    task.run(lambda *_: None, lambda: False)
    task.on_completed(config)

    assert _rows(db, "SELECT channel_id, title, play_count, is_favorite, is_hidden "
                     "FROM user_channel_state ORDER BY channel_id") == [
        ("p1_0", "Title 0", 3, 1, 0), ("p1_1", "kept", 0, 0, 1)]
    assert _rows(db, "SELECT episode_id, is_watched FROM user_episode_state") == [("p1_e1", 1)]
    assert config.user_state_seed_version == CURRENT_VERSION
    assert not task.needs_run(config)
