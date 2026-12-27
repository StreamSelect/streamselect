"""Record what's on (``_DownloadsMixin.record_channel_by_id``): the window comes from
the programme the guide has on now (``Data.guide.airing_now``); with no guide entry,
from the default length. Real Database on a file."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

from streamselect.core.database import ChannelDB, Database, EpgProgramDB, ProviderDB
from streamselect.core.epg_utils import now_utc
from streamselect.gui.main_window_downloads import _DownloadsMixin
from tests.conftest import attach_data


def _host(tmp_path, *, with_guide: bool):
    db = Database(f"sqlite:///{tmp_path / 'lib.db'}")
    db.create_tables()
    now = now_utc().replace(microsecond=0)
    with db.session_scope() as s:
        s.add(ProviderDB(id="p1", name="One", type="xtream", url="http://example.com", is_active=True))
        s.add(ChannelDB(id="c1", provider_id="p1", source_id="1", name="News", media_type="live",
                        stream_url="http://example.com/1"))
        if with_guide:
            s.add(EpgProgramDB(provider_id="p1", channel_epg_id="news", channel_db_id="c1",
                               title="Evening News", start_time=now - timedelta(minutes=10),
                               stop_time=now + timedelta(minutes=20)))
    host = SimpleNamespace(db=db, config=SimpleNamespace(), asked=[])
    attach_data(host)
    host._schedule_and_announce = lambda ch, start, end, title, pad: host.asked.append(
        (ch.id, start, end, title, pad))
    return host, now


def test_the_guide_s_programme_sets_the_window(tmp_path):
    host, now = _host(tmp_path, with_guide=True)
    _DownloadsMixin.record_channel_by_id(host, "c1")
    [(cid, start, end, title, pad)] = host.asked
    assert (cid, title, pad) == ("c1", "Evening News", True)
    assert (start, end) == (now - timedelta(minutes=10), now + timedelta(minutes=20))


def test_with_no_guide_the_default_length_is_used_and_a_gone_channel_is_skipped(tmp_path, tuned):
    tuned({"record_minutes": [45, 120]})
    host, _now = _host(tmp_path, with_guide=False)
    _DownloadsMixin.record_channel_by_id(host, "c1")
    [(cid, start, end, title, pad)] = host.asked
    assert (cid, title, pad, end - start) == ("c1", "", False, timedelta(minutes=45))
    _DownloadsMixin.record_channel_by_id(host, "gone")
    assert len(host.asked) == 1


def test_the_agenda_lists_what_is_on_now_once(tmp_path):
    host, now = _host(tmp_path, with_guide=True)
    on_now, coming = host.data.guide.agenda("c1")
    assert on_now.title == "Evening News" and all(p.id != on_now.id for p in coming)
    assert host.data.guide.agenda("gone") == (None, [])
