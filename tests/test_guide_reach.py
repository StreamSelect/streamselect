"""How far the guide goes without a hole (``contiguous_guide_end``), and its repository read."""

from __future__ import annotations

import zoneinfo
from datetime import datetime, timedelta

import pytest

from streamselect.core.database import ChannelDB, Database, EpgProgramDB
from streamselect.core.epg_utils import (
    filler_after,
    contiguous_guide_end,
)
from streamselect.core.repositories.epg import (
    EpgRepository,
)


_TZ_UTC = zoneinfo.ZoneInfo("UTC")


# ---------------------------------------------------------------------------
# D. Honest contiguous coverage — pure helper (epg_utils.contiguous_guide_end)
# ---------------------------------------------------------------------------

_NOW = datetime(2026, 6, 28, 20, 0)  # UTC-naive reference "now"


def test_contiguous_end_stops_at_hole():
    """Coverage ends at the last stop before a >1 h gap, not the far-future max."""
    spans = [
        (datetime(2026, 6, 28, 20, 0), datetime(2026, 6, 28, 21, 0)),  # airing
        (datetime(2026, 6, 28, 21, 0), datetime(2026, 6, 28, 22, 0)),
        (datetime(2026, 6, 28, 22, 0), datetime(2026, 6, 28, 23, 0)),
        # ---- HOLE: nothing 23:00 → 03:00 next day ----
        (datetime(2026, 6, 29, 3, 0), datetime(2026, 6, 29, 4, 0)),    # after the gap
    ]
    assert contiguous_guide_end(spans, _now=_NOW) == datetime(2026, 6, 28, 23, 0)


def test_contiguous_end_filler_does_not_bridge_hole():
    """A multi-day filler span must NOT extend coverage across a real hole."""
    filler_stop = _NOW + filler_after() + timedelta(hours=1)  # > 12 h → filler
    spans = [
        (datetime(2026, 6, 28, 20, 0), datetime(2026, 6, 28, 23, 0)),
        (datetime(2026, 6, 28, 18, 0), filler_stop),                  # filler bridging the gap
        (datetime(2026, 6, 29, 3, 0), datetime(2026, 6, 29, 4, 0)),
    ]
    # Without filler exclusion this would report filler_stop (dishonest).
    assert contiguous_guide_end(spans, _now=_NOW) == datetime(2026, 6, 28, 23, 0)


def test_contiguous_end_none_when_no_future_data():
    """All spans already ended → no contiguous coverage."""
    spans = [
        (datetime(2026, 6, 28, 10, 0), datetime(2026, 6, 28, 11, 0)),
        (datetime(2026, 6, 28, 12, 0), datetime(2026, 6, 28, 13, 0)),
    ]
    assert contiguous_guide_end(spans, _now=_NOW) is None


def test_contiguous_end_full_run_when_no_hole():
    """Back-to-back programmes → coverage reaches the final stop."""
    spans = [
        (datetime(2026, 6, 28, 20, 0), datetime(2026, 6, 28, 21, 0)),
        (datetime(2026, 6, 28, 21, 0), datetime(2026, 6, 28, 22, 30)),
        (datetime(2026, 6, 28, 22, 30), datetime(2026, 6, 29, 0, 30)),
    ]
    assert contiguous_guide_end(spans, _now=_NOW) == datetime(2026, 6, 29, 0, 30)


# ---------------------------------------------------------------------------
# E. Honest contiguous coverage — repository method against a seeded DB
# ---------------------------------------------------------------------------

@pytest.fixture()
def coverage_db(tmp_path):
    """DB where ONE channel runs deep but the guide has a hole tonight.

    epg_data_end (max stop anywhere) would be far in the future, but the honest
    contiguous reach stops at the hole.
    """
    db = Database(f"sqlite:///{tmp_path / 'coverage.db'}")
    db.create_tables()
    now = datetime(2026, 6, 28, 20, 0)
    with db.session_scope() as session:
        session.add(ChannelDB(id="c1", source_id="s1", provider_id="p1", name="ESPN"))

        def _prog(title, start, stop):
            session.add(EpgProgramDB(
                provider_id="p1", channel_epg_id="espn", channel_db_id="c1",
                channel_name="ESPN", title=title, description="",
                start_time=start, stop_time=stop,
            ))

        # Contiguous from now until 23:00 tonight, then a hole, then far-future data.
        _prog("A", datetime(2026, 6, 28, 20, 0), datetime(2026, 6, 28, 21, 0))
        _prog("B", datetime(2026, 6, 28, 21, 0), datetime(2026, 6, 28, 23, 0))
        # ---- hole: nothing 23:00 tonight → 18:00 two days out ----
        _prog("Far", datetime(2026, 6, 30, 18, 0), datetime(2026, 6, 30, 20, 0))
    return db, now


def test_repo_contiguous_guide_end_reports_real_reach(coverage_db):
    """e54_s0: coverage reflects the contiguous reach (23:00 tonight), not the far max."""
    db, now = coverage_db
    session = db.get_session()
    try:
        repo = EpgRepository(session)
        contiguous = repo.get_contiguous_guide_end(["p1"], _now=now)
        # The naive max stop (old dishonest value) is two days out.
        max_stop = max(p.stop_time for p in
                       session.query(EpgProgramDB).filter_by(provider_id="p1").all())
    finally:
        session.close()

    assert contiguous == datetime(2026, 6, 28, 23, 0), "must stop at tonight's hole"
    assert max_stop == datetime(2026, 6, 30, 20, 0)
    assert contiguous != max_stop, "honest reach must differ from the inflated max"
