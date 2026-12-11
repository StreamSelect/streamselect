"""``Data.sources``: cards, a row snapshot, turning a source off and on, what
Refresh All refreshes, and deleting a source. Real Database on a file."""

from __future__ import annotations

from datetime import datetime, timedelta

from streamselect.core.database import ChannelDB, Database, ProviderDB
from streamselect.data.layer import Data


def _data(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'lib.db'}")
    db.create_tables()
    with db.session_scope() as s:
        s.add(ProviderDB(id="on", name="On", type="xtream", url="http://example.com",
                         is_active=True, icon="A", epg_enabled=False))
        s.add(ProviderDB(id="off", name="Off", type="xtream", url="http://example.com",
                         is_active=False))
        s.add(ProviderDB(id="old", name="Old", type="xtream", url="http://example.com",
                         is_active=True, account_exp_date=datetime.now() - timedelta(days=2)))
        s.add(ChannelDB(id="off_1", provider_id="off", source_id="1", name="A", media_type="live"))
    return db, Data(db)


def test_cards_and_the_row_snapshot(tmp_path):
    _db, data = _data(tmp_path)
    cards = data.sources.cards()
    assert sorted(cards) == ["off", "old", "on"]
    assert (cards["on"]["icon"], cards["on"]["enabled"], cards["off"]["enabled"]) == ("A", True, False)
    row = data.sources.row("on")
    assert (row.id, row.name, row.epg_enabled) == ("on", "On", False)
    assert data.sources.row("gone") is None


def test_turning_a_source_off_and_on(tmp_path):
    _db, data = _data(tmp_path)
    assert data.sources.toggle_active("on") == ("On", False)
    assert data.sources.toggle_active("on") == ("On", True)
    assert data.sources.toggle_active("gone") is None


def test_refresh_all_leaves_out_inactive_and_expired_unless_asked(tmp_path):
    _db, data = _data(tmp_path)
    assert data.sources.refresh_targets(include_hidden=False) == ([("on", "On")], ["Off"], ["Old"])
    targets, inactive, expired = data.sources.refresh_targets(include_hidden=True)
    assert sorted(targets) == [("off", "Off"), ("old", "Old"), ("on", "On")] and not inactive + expired


def test_deleting_a_source_takes_its_channels(tmp_path):
    db, data = _data(tmp_path)
    stages = []
    assert data.sources.delete("off", stages.append) is True
    assert stages
    with db.session_scope() as s:
        assert s.get(ProviderDB, "off") is None and s.get(ChannelDB, "off_1") is None


def test_a_refresh_stamp_and_when_the_catalog_was_refreshed(tmp_path):
    _db, data = _data(tmp_path)
    data.sources.mark_refreshed("on", "live_only")
    assert data.sources.row("on").last_live_refresh_at is not None
    assert data.sources.row("on").last_catalog_refresh_at is None
    data.sources.mark_refreshed("on")
    assert data.sources.catalog_refreshed_at("on") is not None


def test_saving_the_editor_form_and_switching_the_guide_off(tmp_path):
    from streamselect.core.database import EpgProgramDB
    from streamselect.core.epg_utils import now_utc

    db, data = _data(tmp_path)
    with db.session_scope() as s:
        s.add(EpgProgramDB(provider_id="on", channel_epg_id="x", title="News",
                           start_time=now_utc(), stop_time=now_utc()))
        s.add(EpgProgramDB(provider_id="old", channel_epg_id="y", title="Kept",
                           start_time=now_utc(), stop_time=now_utc()))
        s.get(ProviderDB, "on").epg_last_fetched = datetime.now()
    assert data.sources.save_settings("on", {"name": "Renamed", "epg_enabled": False},
                                      purge_guide=True)
    with db.session_scope() as s:
        row = s.get(ProviderDB, "on")
        assert (row.name, row.epg_enabled, row.epg_last_fetched) == ("Renamed", False, None)
        assert [p.title for p in s.query(EpgProgramDB)] == ["Kept"]
    assert data.sources.save_settings("gone", {"name": "x"}) is False


def test_adding_a_source_and_keeping_its_account_details(tmp_path):
    db, data = _data(tmp_path)
    data.sources.add({"id": "new", "name": "New", "type": "xtream", "url": "http://example.com",
                      "icon": "B"}, account_info={"status": "Active", "max_connections": 2})
    assert data.sources.card("new") == {"name": "New", "icon": "B", "max_connections": 2,
                                        "enabled": True}
    assert "A" in data.sources.used_icons() and "B" in data.sources.used_icons()
    assert data.sources.store_account_info("new", {"status": "Expired"}) == "New"
    assert data.sources.row("new").account_status == "Expired"
    assert data.sources.store_account_info("gone", {"status": "x"}) is None
