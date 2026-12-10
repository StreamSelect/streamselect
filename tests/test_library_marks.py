"""The library's change marks: right values, each in the form its index answers.

Asked together (and favourites as ``IS 1``) they read every channel twice, ~0.5 s
per Discover open on a 500k-channel library; apart, a few milliseconds.
"""

from __future__ import annotations

from datetime import datetime

from streamselect.core.database import ChannelDB, Database
from streamselect.data.library_marks import library_marks
from tests.conftest import capture_sql_statements


def test_the_marks_and_the_shape_of_each_question(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'm.db'}")
    db.create_tables()
    with db.session_scope() as session:
        session.add_all([
            ChannelDB(id="a", provider_id="p", source_id="a", name="A", detected_added=100,
                      is_favorite=True, last_played=datetime(2026, 12, 1)),
            ChannelDB(id="b", provider_id="p", source_id="b", name="B", detected_added=300),
        ])
    with db.session_scope(commit=False) as session, \
            capture_sql_statements(db.engine) as statements:
        marks = library_marks(session)
    assert marks[2:] == (2, 300, datetime(2026, 12, 1), 1)
    sql = " ".join(statements)
    assert "is_favorite = 1" in sql and "last_played IS NOT NULL" in sql
    assert not any("count(" in s and "max(" in s and "channels" in s for s in statements)
