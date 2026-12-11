"""Watch Alerts' guide group reads through ``Data.guide`` (``_load_rows``): a match
lands in its group with the channel's stored title; with nothing matched, whether the
guide still has programmes to start decides the empty reason. Real Database on a file."""

from __future__ import annotations

from datetime import timedelta

from streamselect.core.config import Config
from streamselect.core.database import ChannelDB, Database, EpgProgramDB, ProviderDB
from streamselect.core.epg_utils import now_utc
from streamselect.gui.sidebar.alerts import WatchAlertsSection


def _section(tmp_path, *, programmes):
    tmp_path.mkdir(parents=True, exist_ok=True)
    db = Database(f"sqlite:///{tmp_path / 'lib.db'}")
    db.create_tables()
    now = now_utc()
    with db.session_scope() as s:
        s.add(ProviderDB(id="p1", name="One", type="xtream", url="http://example.com",
                         is_active=True, epg_enabled=True,
                         epg_url_override="http://example.com/epg.xml"))
        s.add(ChannelDB(id="c1", provider_id="p1", source_id="1", name="UK: NEWS HD",
                        media_type="live", detected_title="News"))
        for title, start_min, stop_min in programmes:
            s.add(EpgProgramDB(provider_id="p1", channel_epg_id="news", channel_db_id="c1",
                               title=title, start_time=now + timedelta(minutes=start_min),
                               stop_time=now + timedelta(minutes=stop_min)))
    cfg = Config(config_dir=tmp_path)
    cfg.epg_watchlist_patterns = ["evening news"]
    section = WatchAlertsSection.__new__(WatchAlertsSection)
    section.config, section.db = cfg, db
    return section


def test_a_live_match_is_grouped_with_the_channel_s_stored_title(tmp_path):
    rows = _section(tmp_path, programmes=[("Evening News", -10, 20)])._load_rows()
    assert rows["empty_reason"] == "" and rows["live_groups"]
    assert "News" in repr(rows["live_groups"])


def test_nothing_matched_reads_differently_from_a_guide_that_ran_out(tmp_path):
    quiet = _section(tmp_path / "a", programmes=[("Weather", 30, 60)])._load_rows()
    assert quiet["empty_reason"] == WatchAlertsSection.EPG_EMPTY_NO_MATCHES
    ended = _section(tmp_path / "b", programmes=[("Weather", -60, -30)])._load_rows()
    assert ended["empty_reason"] == WatchAlertsSection.EPG_EMPTY_GUIDE_ENDED
