"""A question the database is asked again and again has one spelling.

The census of 2026-12-27 found one row looked up by id written out 28 times, "a movie or
a series" 16 times in two forms, and one pair of counts copied whole. Each of those now
has one form, and these tests refuse the others.
"""

from __future__ import annotations

import ast
from pathlib import Path

from streamselect.core.database import Database
from streamselect.data import exclusion_counts
from tests.library_builder import seed

ROOT = Path(__file__).resolve().parents[1] / "streamselect"


def by_hand(source: str) -> list[tuple[int, str]]:
    """``(line, what to write instead)`` for each question *source* spells out itself."""
    found = []
    for n in ast.walk(ast.parse(source)):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)):
            continue
        inner = n.func.value
        if (n.func.attr == "first" and isinstance(inner, ast.Call) and isinstance(inner.func, ast.Attribute)
                and inner.func.attr == "filter_by" and [k.arg for k in inner.keywords] == ["id"]):
            found.append((n.lineno, "session.get(Model, id)"))
        if (n.func.attr == "in_" and isinstance(inner, ast.Attribute) and inner.attr == "media_type" and n.args
                and isinstance(n.args[0], (ast.List, ast.Tuple, ast.Set))
                and {"movie", "series"} <= {getattr(e, "value", None) for e in n.args[0].elts}):
            found.append((n.lineno, "conditions.kind.is_title() or is_listed()"))
    return found


def test_it_sees_each_spelling():
    assert by_hand("s.query(X).filter_by(id=a).first()")
    assert by_hand("X.media_type.in_(('series', 'movie'))") and by_hand("X.media_type.in_(['movie', 'series', 'live'])")
    assert not by_hand("s.query(X).filter_by(id=a, kind=b).first()\ns.get(X, a)\nX.media_type.in_(kinds)")


def test_no_query_spells_them_out():
    # Migrations are frozen history: each keeps the question it was written with.
    found = [f"{p.relative_to(ROOT)}:{line}: use {better}" for p in sorted(ROOT.rglob("*.py"))
             if "migrations" not in p.parts for line, better in by_hand(p.read_text("utf-8"))]
    assert not found, "\n".join(found)


def test_collection_sizes_come_from_one_read_in_the_order_asked(tmp_path):
    from sqlalchemy import event

    from streamselect.core.database import ChannelDB, ContentTagDB, TagDB

    db = Database(f"sqlite:///{tmp_path / 't.db'}")
    db.create_tables()
    with seed(db) as lib:
        lib.source("p1")
        lib.source("p2")
    with db.session_scope() as s:
        for i, (pid, value) in enumerate((("p1", "Alpha"), ("p1", "Alpha"), ("p2", "Alpha"), ("p1", "Beta"))):
            s.add(ChannelDB(id=f"c{i}", channel_key=f"k{i}", source_id=str(i), provider_id=pid,
                            name=f"n{i}", media_type="movie"))
            tag = s.query(TagDB).filter_by(type="collection", value=value).one_or_none()
            if tag is None:
                tag = TagDB(type="collection", value=value)
                s.add(tag)
                s.flush()
            s.add(ContentTagDB(channel_key=f"k{i}", tag_id=tag.id, source="generated"))
    reads = []
    with db.session_scope(commit=False) as s:
        event.listen(db.engine, "before_cursor_execute", lambda *a: reads.append(a[2]) if a[2].startswith("SELECT") else None)
        got = exclusion_counts.collection_counts(
            s, [("p2", "Alpha"), ("p1", "Beta"), ("p1", "Alpha"), ("gone", "Alpha"), ("p2", "Beta")])
    db.close()
    assert [(pid, value, n) for pid, value, _name, n in got] == [
        ("p2", "Alpha", 1), ("p1", "Beta", 1), ("p1", "Alpha", 2), ("gone", "Alpha", 0), ("p2", "Beta", 0)]
    assert got[3][2] == "removed source" and len(reads) == 2
