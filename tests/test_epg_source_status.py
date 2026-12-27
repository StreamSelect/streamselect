"""The guide's status line names each source and says which are out of date."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest

from streamselect.core.database import Database, ProviderDB
from streamselect.core.epg_utils import now_utc
from streamselect.gui.epg_view import EpgView


# ---------------------------------------------------------------------------
# Qt fixture
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


# ===========================================================================
# 4. Source-freshness status (flagged c3e1aaf3)
#
# _update_status_label no longer writes a view widget — it emits the computed
# (text, tooltip) via the epg_status_changed signal, which MainWindow mirrors onto
# the "###,### EPG programmes" stats line.  These tests capture that emission and
# assert the same name/freshness/stale computation as before.
# ===========================================================================

@pytest.fixture()
def sources_db(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'epg_sources.db'}")
    db.create_tables()
    now = now_utc()
    with db.session_scope() as s:
        s.add(ProviderDB(id="p1", name="Acme TV", type="xtream", url="http://a",
                         username="u", password="p", is_active=True,
                         epg_data_end=now - timedelta(days=1)))   # stale
        s.add(ProviderDB(id="p2", name="Beta TV", type="xtream", url="http://b",
                         username="u", password="p", is_active=True,
                         epg_data_end=now + timedelta(days=2)))   # fresh
    return db


def _make_status_host(db, provider_ids):
    host = SimpleNamespace()
    host.db = db
    host._provider_ids = list(provider_ids)
    # Capture what the view emits instead of a status_label widget: the status
    # text + tooltip now leave the view via epg_status_changed(text, tooltip).
    host.emitted = []
    host.epg_status_changed = SimpleNamespace(
        emit=lambda text, tip: host.emitted.append((text, tip))
    )
    host.epg_manager = SimpleNamespace(get_status_text=lambda pid: "Updated 1h ago")
    host._epg_source_info = lambda: EpgView._epg_source_info(host)
    host._update_status_label = lambda: EpgView._update_status_label(host)
    return host


def _status_text(host):
    return host.emitted[-1][0]


def _status_tooltip(host):
    return host.emitted[-1][1]


def test_status_label_multi_source_shows_stale_count(qapp, sources_db):
    host = _make_status_host(sources_db, ["p1", "p2"])
    host._update_status_label()
    assert _status_text(host) == "2 sources · 1 stale"


def test_status_tooltip_names_each_source_and_flags_stale(qapp, sources_db):
    host = _make_status_host(sources_db, ["p1", "p2"])
    host._update_status_label()
    tip = _status_tooltip(host)
    assert "Acme TV" in tip and "Beta TV" in tip
    assert tip.count("(stale)") == 1, f"Exactly one source should be stale: {tip!r}"
    # The stale flag must sit on Acme (the past-dated guide).
    acme_line = next(ln for ln in tip.splitlines() if ln.startswith("Acme TV"))
    assert "(stale)" in acme_line


def test_status_label_single_source_includes_name(qapp, sources_db):
    host = _make_status_host(sources_db, ["p1"])
    host._update_status_label()
    assert _status_text(host).startswith("Acme TV ·")


def test_status_label_no_sources(qapp, sources_db):
    """With no EPG-eligible source the status now EXPLAINS why.

    It used to read a flat "No EPG sources" for four different
    situations. This host carries no ``_epg_readiness`` (never loaded),
    which the classifier treats as the empty-install case.
    """
    host = _make_status_host(sources_db, [])
    host._update_status_label()
    assert _status_text(host) == "No sources yet"
    assert "Add a source" in _status_tooltip(host)
