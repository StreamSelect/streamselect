"""The Watchlist tab reads the guide once for every rule, and gets the same answers.

Per rule it used to scan the guide four times (upcoming, live, counts, counts with
descriptions): 2.2 s for six rules on a 262k-programme guide.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import event

from streamselect.core.database import Database, EpgProgramDB, ProviderDB
from streamselect.core.epg_utils import now_utc
from streamselect.core.repositories.epg import EpgRepository


@pytest.fixture
def db_session(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 't.db'}")
    db.create_tables()
    with db.session_scope() as s:
        s.add(ProviderDB(id="p", name="p", type="xtream", url="http://example.com",
                         username="u", password="x"))
    session = db.get_session()
    yield db, session
    session.close()
    db.close()


def _prog(session, title, *, starts_in_min, description=""):
    now = now_utc()
    session.add(EpgProgramDB(provider_id="p", channel_epg_id="ch.p", channel_db_id="p_1",
                             title=title, description=description,
                             start_time=now + timedelta(minutes=starts_in_min),
                             stop_time=now + timedelta(minutes=starts_in_min + 30)))


def test_snapshot_is_one_guide_read_with_the_same_answers(db_session):
    db, session = db_session
    _prog(session, "Stargate SG-1", starts_in_min=-10)                 # on air
    _prog(session, "Stargate SG-1", starts_in_min=60)                  # in 48 h
    _prog(session, "Stargate SG-1", starts_in_min=60 * 24 * 5)         # counted, not listed
    _prog(session, "Documentary", starts_in_min=90, description="the Stargate story")
    _prog(session, "Two and a Half Men", starts_in_min=30)
    session.commit()
    repo = EpgRepository(session)
    rules = ["Stargate SG-1", "Two and a Half Men", "Stargate"]

    reads = []
    # The text search, not the cheap count that checks a remembered answer is current.
    listener = lambda *a: reads.append(a[2]) if "LIKE" in a[2].upper() else None  # noqa: E731
    event.listen(db.engine, "before_cursor_execute", listener)
    try:
        upcoming, live, counts = repo.watchlist_snapshot(rules)
    finally:
        event.remove(db.engine, "before_cursor_execute", listener)
    assert len(reads) == 1, reads

    ids = lambda d: {k: [p.id for p in v] for k, v in d.items()}  # noqa: E731
    assert ids(upcoming) == ids(repo.get_upcoming_for_watchlist(rules, hours_ahead=48))
    assert ids(live) == ids(repo.get_live_for_watchlist(rules))
    assert counts == repo.count_for_watchlist(rules)
    assert len(upcoming["Stargate SG-1"]) == 1 and len(live["Stargate SG-1"]) == 1
    assert counts["Stargate SG-1"][0] == 2          # the 5-days-out airing is counted
    assert counts["Stargate"][3] == 1               # Description would find the documentary
