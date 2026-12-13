"""Like/dislike lives on the user state: set, clear, read, and carried from user_ratings."""

import sqlite3

from streamselect.core.database import ChannelDB, Database, ProviderDB
from streamselect.core.migrations.user_state_columns import RATINGS_MARKER, carry_user_ratings
from streamselect.data.areas.user_state import UserStateArea
from streamselect.data.conditions.user_state import rated, ratings_map


def _db(tmp_path):
    path = tmp_path / "t.db"
    db = Database(f"sqlite:///{path}")
    db.create_tables()
    with db.session_scope() as s:
        s.add(ProviderDB(id="p", name="p", type="xtream", url="http://example.com",
                         username="u", password="x"))
        for i in (1, 2, 3):
            s.add(ChannelDB(id=f"p_{i}", provider_id="p", source_id=str(i), name=f"T{i}",
                            media_type="movie", stream_url="x"))
    return db, path


def test_rating_set_clear_and_not_interested(tmp_path):
    db, _ = _db(tmp_path)
    area = UserStateArea(db)
    assert area.toggle_rating("p_1", 1) == 1
    assert area.toggle_rating("p_2", -1) == -1
    assert area.toggle_rating("p_2", -1) == 0          # same rating again clears it
    area.toggle_rating("p_3", 1)
    area.set_not_interested("p_3", True)               # Not Interested clears a like
    with db.session_scope() as s:
        assert ratings_map(s) == {"p_1": 1}
        assert [c.id for c in s.query(ChannelDB).filter(rated(ChannelDB, 1))] == ["p_1"]
        assert s.get(ChannelDB, "p_1").user_rating == 1


def test_old_ratings_carried_once_and_never_overwrite_later_changes(tmp_path):
    db, path = _db(tmp_path)
    con = sqlite3.connect(path)
    con.execute(f"DROP TABLE {RATINGS_MARKER}")        # a library from before the move
    con.execute("INSERT INTO user_ratings VALUES ('p_2', -1, '2026-01-01 00:00:00')")
    con.execute("INSERT INTO user_ratings VALUES ('gone_9', 1, '2026-01-01 00:00:00')")
    con.commit()
    con.close()
    carry_user_ratings(db.engine)
    with db.session_scope() as s:
        assert ratings_map(s) == {"p_2": -1}           # a channel that is gone stays behind
    UserStateArea(db).toggle_rating("p_2", -1)          # cleared after the carry
    carry_user_ratings(db.engine)                       # a later launch must not bring it back
    with db.session_scope() as s:
        assert ratings_map(s) == {}
    con = sqlite3.connect(path)
    assert con.execute("SELECT COUNT(*) FROM user_ratings").fetchone()[0] == 2   # kept
    con.close()
