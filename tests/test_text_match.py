"""Case-insensitive text matching without a Python call per row (slice 1).

``data.conditions.text`` is the one text matcher. An ASCII term must compile to
SQLite's own LIKE (C, ASCII case-insensitive): a Python ``lower()`` per row waits
on the interpreter lock behind every busy thread, which made the channel list's
search 1.1 s alone and over 60 s beside one busy thread. A term with other letters
still folds Unicode, only on rows that hold a non-ASCII character.
"""

from __future__ import annotations

import ast
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from streamselect.core.database import ChannelDB, Database, EpgProgramDB
from streamselect.core.epg_utils import now_utc
from streamselect.core.repositories.channel import ChannelRepository
from streamselect.core.repositories.epg import EpgRepository
from streamselect.data.conditions.text import contains_ci, equals_ci
from tests.conftest import capture_sql_statements

_ROOT = Path(__file__).resolve().parents[1] / "streamselect"


def _db(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'lib.db'}")
    db.create_tables()
    with db.session_scope() as session:
        for cid, name in [("a", "THE MATRIX"), ("b", "ÉCOLE DES FEMMES"), ("c", "École"),
                          ("d", "Ecole"), ("e", "100% Wolf"), ("f", "1000 Wolves")]:
            session.add(ChannelDB(id=cid, provider_id="p", source_id=cid, name=name,
                                  media_type="movie"))
    return db


def _names(db, clause):
    with db.session_scope(commit=False) as session:
        return sorted(session.execute(select(ChannelDB.name).where(clause)).scalars())


def test_ascii_terms_ignore_case_in_plain_like(tmp_path):
    db = _db(tmp_path)
    assert _names(db, contains_ci(ChannelDB.name, "the matrix")) == ["THE MATRIX"]
    assert _names(db, equals_ci(ChannelDB.name, "ecole")) == ["Ecole"]
    sql = str(contains_ci(ChannelDB.name, "matrix").compile())
    assert "lower(" not in sql and "LIKE" in sql


def test_other_letters_fold_unicode_only_on_non_ascii_rows(tmp_path):
    db = _db(tmp_path)
    assert _names(db, contains_ci(ChannelDB.name, "école")) == ["ÉCOLE DES FEMMES", "École"]
    sql = str(contains_ci(ChannelDB.name, "école").compile())
    assert "GLOB" in sql and "lower(" in sql


def test_wildcards_in_a_term_are_literal(tmp_path):
    assert _names(_db(tmp_path), contains_ci(ChannelDB.name, "100%")) == ["100% Wolf"]


def test_the_channel_list_search_makes_no_python_call_per_row(tmp_path):
    db = _db(tmp_path)
    with db.session_scope(commit=False) as session, \
            capture_sql_statements(db.engine) as statements:
        names = [r.name for r in ChannelRepository(session).get_all(
            search_query="the", collapse_variants=True, limit=50)]
    assert names == ["THE MATRIX"]
    assert statements and not any("lower(" in s for s in statements)


def test_watch_alert_matching_makes_no_python_call_per_row(tmp_path):
    db = _db(tmp_path)
    now = now_utc()
    with db.session_scope() as session:
        session.add(EpgProgramDB(provider_id="p", channel_epg_id="x", channel_db_id="a",
                                 title="NFL: Denver Broncos at Chiefs",
                                 start_time=now - timedelta(minutes=5),
                                 stop_time=now + timedelta(hours=1)))
    with db.session_scope(commit=False) as session, \
            capture_sql_statements(db.engine) as statements:
        live = EpgRepository(session).get_live_for_watchlist(["denver broncos"])
        titles = [p.title for p in live["denver broncos"]]
    assert titles == ["NFL: Denver Broncos at Chiefs"]
    assert statements and not any("lower(" in s for s in statements)


def test_no_query_lowercases_outside_the_text_matcher():
    """``.ilike()`` and ``func.lower()`` render a Python lower() per row on SQLite:
    every case-insensitive comparison goes through data.conditions.text."""
    allowed = {_ROOT / "data" / "conditions" / "text.py"}
    offenders = []
    for path in _ROOT.rglob("*.py"):
        if path in allowed or "migrations" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                f = node.func
                if f.attr == "ilike" or (f.attr == "lower" and isinstance(f.value, ast.Name)
                                         and f.value.id in ("func", "_func")):
                    offenders.append(f"{path.relative_to(_ROOT)}:{node.lineno}")
    assert offenders == []
