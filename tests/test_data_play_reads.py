"""What a play asks the data layer: the source's card and connection limit, turning a
source back on, the title's other copies, a failover's kept URL and the play record.

Real Database on a file.
"""

from __future__ import annotations

from streamselect.core.database import ChannelDB, Database, ProviderDB
from streamselect.data.layer import Data


def _data(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'lib.db'}")
    db.create_tables()
    with db.session_scope() as s:
        s.add(ProviderDB(id="p1", name="One", type="xtream", url="http://example.com",
                         is_active=True, max_connections=2, icon="A"))
        s.add(ProviderDB(id="p2", name="Two", type="xtream", url="http://example.com",
                         is_active=False))
        for cid, pid, kind in (("m1", "p1", "movie"), ("m2", "p2", "movie"), ("l1", "p1", "live")):
            s.add(ChannelDB(id=cid, provider_id=pid, source_id=cid, name=cid, media_type=kind,
                            content_key="heat|movie" if kind == "movie" else None,
                            stream_url=f"http://example.com/{cid}"))
    return db, Data(db)


def test_a_source_s_card_and_turning_it_back_on(tmp_path):
    db, data = _data(tmp_path)
    assert data.sources.card("p1") == {"name": "One", "icon": "A", "max_connections": 2,
                                       "enabled": True}
    assert data.sources.card("gone") is None
    assert data.sources.reactivate("p2") is True and data.sources.reactivate("gone") is False
    with db.session_scope() as s:
        assert s.get(ProviderDB, "p2").is_active


def test_copies_media_type_kept_url_and_the_play_record(tmp_path):
    db, data = _data(tmp_path)
    assert [c["id"] for c in data.channels.copies_elsewhere("m1")] == ["m2"]
    assert data.channels.copies_elsewhere("l1") == [] == data.channels.copies_elsewhere("gone")
    assert (data.channels.media_type("l1"), data.channels.media_type("gone")) == ("live", None)
    data.channels.keep_stream_url("m1", "http://example.com/other")
    assert data.user_state.record_play("m1") == "movie"
    assert data.user_state.record_play("gone") is None
    with db.session_scope() as s:
        m1 = s.get(ChannelDB, "m1")
        assert (m1.stream_url, m1.play_count) == ("http://example.com/other", 1)


def test_names_and_the_not_interested_list(tmp_path):
    _db, data = _data(tmp_path)
    assert data.channels.names_by_id(["m1", "gone", "m1"]) == {"m1": "m1"}
    data.user_state.set_not_interested("m2", True)
    assert data.recommendations.not_interested() == [("m2", "m2")]
    data.user_state.set_not_interested("m2", False)
    assert data.recommendations.not_interested() == []
