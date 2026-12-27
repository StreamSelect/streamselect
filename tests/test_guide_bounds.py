"""``EpgRepository.get_guide_bounds``: when a source's guide starts and when its last programme does."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from streamselect.core.database import ChannelDB, Database, EpgProgramDB, ProviderDB
from streamselect.core.repositories.epg import EpgRepository


_NOW = datetime(2026, 6, 28, 12, 0, 0)  # UTC-naive reference "now" (a Sunday)


# ===========================================================================
# 1. Repository
# ===========================================================================

@pytest.fixture()
def bounds_db(tmp_path):
    """File-backed DB: feed p1 (visible) cross-matches into hidden provider p2.

    All EPG rows carry provider_id="p1" (the feed). Channel c1 belongs to the
    visible provider p1; c2 belongs to the hidden provider p2. One future row is
    unmatched (channel_db_id NULL) and must never count toward the bounds.
    """
    db = Database(f"sqlite:///{tmp_path / 'epg_bounds.db'}")
    db.create_tables()
    with db.session_scope() as s:
        s.add(ProviderDB(id="p1", name="Visible", type="xtream", url="http://a",
                         username="u", password="p", is_active=True))
        s.add(ProviderDB(id="p2", name="Hidden", type="xtream", url="http://b",
                         username="u", password="p", is_active=False))
        s.add(ChannelDB(id="c1", source_id="s1", provider_id="p1", name="ESPN HD",
                        detected_title="ESPN"))
        s.add(ChannelDB(id="c2", source_id="s2", provider_id="p2", name="FOX HD",
                        detected_title="FOX"))

        def _prog(cid, title, start, *, matched=True):
            s.add(EpgProgramDB(
                provider_id="p1",
                channel_epg_id=f"{cid}.epg",
                channel_db_id=(cid if matched else None),
                channel_name=cid,
                title=title,
                description="",
                start_time=start,
                stop_time=start + timedelta(hours=1),
            ))

        _prog("c1", "Earliest", _NOW - timedelta(hours=2))      # min for c1
        _prog("c1", "Mid",      _NOW + timedelta(hours=1))
        _prog("c1", "Latest c1", _NOW + timedelta(hours=3))     # max when p2 excluded
        _prog("c2", "Hidden Far", _NOW + timedelta(hours=5))    # max when p2 included
        _prog("c1", "Unmatched", _NOW + timedelta(hours=10), matched=False)
    return db


def test_guide_bounds_returns_min_and_max_start(bounds_db):
    """(a) Bounds span the scoped, matched rows' earliest→latest start."""
    session = bounds_db.get_session()
    try:
        lo, hi = EpgRepository(session).get_guide_bounds(["p1"])
        assert lo == _NOW - timedelta(hours=2), "earliest matched start"
        assert hi == _NOW + timedelta(hours=5), "latest matched start (incl. cross-match)"
    finally:
        session.close()


def test_guide_bounds_respects_exclusion(bounds_db):
    """(b) Excluding the hidden provider's channels pulls the right edge in."""
    session = bounds_db.get_session()
    try:
        lo, hi = EpgRepository(session).get_guide_bounds(
            ["p1"], excluded_channel_provider_ids={"p2"},
        )
        assert lo == _NOW - timedelta(hours=2)
        assert hi == _NOW + timedelta(hours=3), "hidden cross-matched row dropped"
    finally:
        session.close()


def test_guide_bounds_empty_when_no_providers(bounds_db):
    """(c) No scoped providers → (None, None), not an error."""
    session = bounds_db.get_session()
    try:
        assert EpgRepository(session).get_guide_bounds([]) == (None, None)
    finally:
        session.close()
