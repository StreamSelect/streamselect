"""The user's own state lives in user_channel_state / user_episode_state, and an
older library's columns are carried there once, then dropped.

Real Database on a file. The writers are the app's own (favorite toggle, episode
play, setting a field on a row), so a field that missed its home shows here.
"""

from __future__ import annotations

from types import SimpleNamespace

from sqlalchemy import text

from streamselect.core.database import ChannelDB, Database, EpisodeDB
from streamselect.core.migrations.user_state_columns import (
    MARKER, UserStateColumnsDropTask, carry_user_state_columns,
)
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


def _columns(db, table):
    return {r[1] for r in _rows(db, f"PRAGMA table_info({table})")}


def test_the_catalog_tables_carry_no_user_state(tmp_path):
    db = _library(tmp_path)
    assert not {"is_favorite", "is_hidden", "last_played", "user_category"} & _columns(db, "channels")
    assert not {"is_favorite", "is_watched", "watch_progress"} & _columns(db, "episodes")


def test_a_favorite_lands_in_the_state_table_with_its_identity(tmp_path):
    db = _library(tmp_path)
    assert _rows(db, "SELECT * FROM user_channel_state") == []   # no state, no row

    with db.session_scope() as session:
        assert ChannelRepository(session).toggle_favorite("p1_1") is True
    assert _rows(db, "SELECT channel_id, provider_id, source_id, title, is_favorite "
                     "FROM user_channel_state") == [("p1_1", "p1", "1", "Title 1", 1)]

    with db.session_scope() as session:
        assert ChannelRepository(session).toggle_favorite("p1_1") is False
        assert session.get(ChannelDB, "p1_1").is_favorite is False
    assert _rows(db, "SELECT is_favorite FROM user_channel_state") == [(0,)]


def test_a_default_write_makes_no_row(tmp_path):
    db = _library(tmp_path)
    with db.session_scope() as session:
        ch = session.get(ChannelDB, "p1_0")
        ch.is_hidden, ch.play_count, ch.last_played = False, 0, None
    assert _rows(db, "SELECT * FROM user_channel_state") == []


def test_the_title_snapshot_is_the_first_one_recorded(tmp_path):
    db = _library(tmp_path)
    with db.session_scope() as session:
        session.get(ChannelDB, "p1_2").is_hidden = True
    with db.engine.begin() as conn:
        # The source reuses the id for another title; a later write must not
        # overwrite the evidence.
        conn.execute(text("UPDATE channels SET name = 'Something Else' WHERE id = 'p1_2'"))
    with db.session_scope() as session:
        session.get(ChannelDB, "p1_2").rec_shown_count = 4
    assert _rows(db, "SELECT title, is_hidden, rec_shown_count FROM user_channel_state") == [
        ("Title 2", 1, 4)]


def test_state_outlives_its_source_row(tmp_path):
    db = _library(tmp_path)
    with db.session_scope() as session:
        ch = session.get(ChannelDB, "p1_0")
        ch.user_category, ch.category_mood, ch.watch_progress = "Mine", "like", 120
    with db.engine.begin() as conn:
        conn.execute(text("DELETE FROM channels WHERE id = 'p1_0'"))
        conn.execute(text("INSERT INTO channels (id, provider_id, source_id, name, "
                          "signal_dead_streak) VALUES ('p1_0', 'p1', '0', 'Title 0', 0)"))
    with db.session_scope() as session:
        ch = session.get(ChannelDB, "p1_0")
        assert (ch.user_category, ch.category_mood, ch.watch_progress) == ("Mine", "like", 120)


def test_an_episode_play_reaches_the_episode_table(tmp_path):
    db = _library(tmp_path)
    with db.session_scope() as session:
        EpisodeRepository(session).mark_played("p1_e1")
    assert _rows(db, "SELECT episode_id, series_id, title, series_name, play_count, "
                     "last_played IS NOT NULL FROM user_episode_state") == [
        ("p1_e1", "9", "Pilot", "Show", 1, 1)]


# ── an older library: carried once, then the columns go ─────────────────────

def _older_library(tmp_path):
    """The shape a library had before: state as columns, kept by a trigger."""
    db = _library(tmp_path)
    with db.engine.begin() as conn:
        for col in ("is_favorite INTEGER DEFAULT 0", "is_hidden INTEGER DEFAULT 0",
                    "play_count INTEGER DEFAULT 0", "last_played DATETIME",
                    "user_category TEXT", "quality TEXT"):
            conn.execute(text(f"ALTER TABLE channels ADD COLUMN {col}"))
        conn.execute(text("ALTER TABLE episodes ADD COLUMN is_watched INTEGER DEFAULT 0"))
        conn.execute(text("CREATE INDEX ix_channels_hidden_name ON channels (is_hidden, name)"))
        conn.execute(text("CREATE TRIGGER user_channel_state_on_update AFTER UPDATE OF "
                          "is_favorite ON channels BEGIN SELECT 1; END"))
        conn.execute(text("UPDATE channels SET is_favorite = 1, play_count = 3 WHERE id = 'p1_0'"))
        conn.execute(text("UPDATE channels SET is_hidden = 1, user_category = 'Mine' "
                          "WHERE id = 'p1_1'"))
        conn.execute(text("UPDATE episodes SET is_watched = 1"))
        # A state row an earlier trigger wrote, now behind the column: the column wins.
        conn.execute(text("INSERT INTO user_channel_state (channel_id, provider_id, source_id, "
                          "title, is_favorite, is_hidden, is_rec_suppressed, play_count, "
                          "watch_progress, watch_completed, watch_percent, furthest_position, "
                          "rec_shown_count) VALUES ('p1_0', 'p1', '0', 'Title 0', 0, 0, 0, 1, "
                          "0, 0, 0, 0, 0)"))
    return db


def test_an_older_library_is_carried_once_and_its_columns_dropped(tmp_path):
    db = _older_library(tmp_path)
    carry_user_state_columns(db.engine)

    with db.session_scope() as session:
        by_id = {c.id: c for c in session.query(ChannelDB)}
        assert (by_id["p1_0"].is_favorite, by_id["p1_0"].play_count) == (True, 3)
        assert (by_id["p1_1"].is_hidden, by_id["p1_1"].user_category) == (True, "Mine")
        assert session.get(EpisodeDB, "p1_e1").is_watched is True
    assert _rows(db, "SELECT name FROM sqlite_master WHERE type = 'trigger' "
                     "AND name LIKE 'user_%_state_on_%'") == []
    assert _rows(db, f"SELECT COUNT(*) FROM {MARKER}") == [(1,)]

    # A later launch never reads the stale columns again.
    with db.session_scope() as session:
        session.get(ChannelDB, "p1_0").is_favorite = False
    carry_user_state_columns(db.engine)
    with db.session_scope() as session:
        assert session.get(ChannelDB, "p1_0").is_favorite is False

    config = SimpleNamespace(retired_columns_version=99, user_state_columns_version=0,
                             save=lambda: None)
    task = UserStateColumnsDropTask(db)
    assert task.needs_run(config)
    task.run(lambda *_: None, lambda: False)
    task.on_completed(config)
    assert not {"is_favorite", "is_hidden", "play_count", "last_played", "user_category",
                "quality"} & _columns(db, "channels")
    assert "is_watched" not in _columns(db, "episodes")
    assert not task.needs_run(config)
    with db.session_scope() as session:
        assert session.get(ChannelDB, "p1_1").is_hidden is True


def test_a_carry_that_cannot_validate_changes_nothing(tmp_path, monkeypatch):
    from streamselect.core.migrations import user_state_columns as usc

    db = _older_library(tmp_path)
    real = usc._carry_sql

    def broken(*args):
        upsert, missing = real(*args)
        return upsert.replace("ON CONFLICT", "AND 0 ON CONFLICT"), missing   # copies nothing
    monkeypatch.setattr(usc, "_carry_sql", broken)
    carry_user_state_columns(db.engine)

    assert _rows(db, f"SELECT name FROM sqlite_master WHERE name = '{MARKER}'") == []
    assert _rows(db, "SELECT name FROM sqlite_master WHERE type = 'trigger' "
                     "AND name = 'user_channel_state_on_update'") != []
    assert _rows(db, "SELECT play_count FROM user_channel_state") == [(1,)]
