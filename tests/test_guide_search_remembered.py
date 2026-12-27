"""The watch-alert guide search is remembered until the guide changes.

It searched every programme's text on each call: 0.5-3.3 s, several times a
minute (owner's log, 2026-12-15). Now the answer is kept and read back by id
until a guide download, prune or relink changes the programmes.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from streamselect.core.database import Database, EpgProgramDB, ProviderDB
from streamselect.core.epg_utils import now_utc
from streamselect.core.repositories import epg_watchlist
from streamselect.core.repositories.epg import EpgRepository
from streamselect.core.repositories.guide_generation import guide_changed


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(epg_watchlist, "_CANDIDATES", {})
    db = Database(f"sqlite:///{tmp_path / 't.db'}")
    db.create_tables()
    with db.session_scope() as s:
        s.add(ProviderDB(id="p", name="p", type="xtream", url="http://example.com",
                         username="u", password="x"))
    session = db.get_session()
    searches = []
    real = EpgRepository._search_candidates

    def counting(self, *a, **k):
        searches.append(a)
        return real(self, *a, **k)

    monkeypatch.setattr(EpgRepository, "_search_candidates", counting)
    yield session, EpgRepository(session), searches
    session.close()
    db.close()


def _prog(session, title, starts_in_min, *, channel="p_1"):
    now = now_utc()
    session.add(EpgProgramDB(provider_id="p", channel_epg_id="ch.p", channel_db_id=channel,
                             title=title, start_time=now + timedelta(minutes=starts_in_min),
                             stop_time=now + timedelta(minutes=starts_in_min + 30)))
    session.commit()


def _titles(found):
    return {k: [(p.title, p.start_time) for p in v] for k, v in found.items()}


def test_a_second_look_reads_by_id_with_the_same_answer(repo):
    session, r, searches = repo
    _prog(session, "Stargate SG-1", 60)
    _prog(session, "Stargate SG-1", 60 * 47)
    _prog(session, "Stargate SG-1", 60 * 49)        # outside 48 h, inside the slack
    first = r.get_upcoming_for_watchlist(["Stargate SG-1"], hours_ahead=48)
    second = r.get_upcoming_for_watchlist(["Stargate SG-1"], hours_ahead=48)

    assert len(searches) == 1
    assert _titles(first) == _titles(second)
    assert len(second["Stargate SG-1"]) == 2        # the slack row is not shown


def test_a_new_programme_is_found_on_the_next_look(repo):
    session, r, searches = repo
    _prog(session, "Stargate SG-1", 60)
    r.get_upcoming_for_watchlist(["Stargate SG-1"])
    _prog(session, "Stargate SG-1", 120)            # written outside the guide store

    found = r.get_upcoming_for_watchlist(["Stargate SG-1"])

    assert len(searches) == 2 and len(found["Stargate SG-1"]) == 2


def test_a_relink_marks_the_answer_stale(repo):
    session, r, searches = repo
    _prog(session, "Stargate SG-1", 60)
    r.get_upcoming_for_watchlist(["Stargate SG-1"])
    guide_changed()
    r.get_upcoming_for_watchlist(["Stargate SG-1"])
    assert len(searches) == 2


def test_every_window_of_the_same_rules_shares_one_search(repo):
    """The sidebar, the tray and the Watchlist tab ask for different hours of one answer."""
    session, r, searches = repo
    _prog(session, "Stargate SG-1", -10)
    _prog(session, "Stargate SG-1", 60)
    _prog(session, "Stargate SG-1", 60 * 100)
    live = r.get_live_for_watchlist(["Stargate SG-1"])
    day = r.get_upcoming_for_watchlist(["Stargate SG-1"], hours_ahead=24)
    week = r.get_upcoming_for_watchlist(["Stargate SG-1"], hours_ahead=168)
    assert len(searches) == 1
    assert [len(f["Stargate SG-1"]) for f in (live, day, week)] == [1, 1, 2]


def test_a_search_of_descriptions_answers_the_plainer_ones(repo):
    session, r, searches = repo
    _prog(session, "Stargate SG-1", 60)
    r.watchlist_snapshot(["Stargate SG-1"])
    r.get_upcoming_for_watchlist(["Stargate SG-1"])
    assert len(searches) == 1


def test_different_rules_search_separately(repo):
    session, r, searches = repo
    _prog(session, "Stargate SG-1", 60)
    r.get_upcoming_for_watchlist(["Stargate SG-1"])
    r.get_upcoming_for_watchlist(["Two and a Half Men"])
    assert len(searches) == 2


def test_a_search_with_too_many_to_keep_answers_as_asked(repo, monkeypatch):
    session, r, searches = repo
    monkeypatch.setattr(epg_watchlist, "_WATCHLIST_PREFETCH", 1)
    _prog(session, "Stargate SG-1", 60)
    _prog(session, "Stargate SG-1", 90)
    rows, capped = r._watch_candidates(epg_watchlist.as_rules(["Stargate SG-1"]),
                                        now_utc() + timedelta(hours=48), None, "", None)
    assert capped and len(rows) == 1
    r._watch_candidates(epg_watchlist.as_rules(["Stargate SG-1"]),
                        now_utc() + timedelta(hours=48), None, "", None)
    assert len(searches) == 3                       # the wide one is not tried again
