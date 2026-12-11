"""``Data.user_state``'s own-list reads and writes (the Categories dialog and the
category picker). Real Database on a file."""

from __future__ import annotations

from streamselect.core.database import ChannelDB, Database
from streamselect.data.layer import Data


def test_assign_list_members_and_remove(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'lib.db'}")
    db.create_tables()
    with db.session_scope() as s:
        for cid, name in (("a", "Beta"), ("b", "Alpha"), ("c", "Gamma")):
            s.add(ChannelDB(id=cid, provider_id="p", source_id=cid, name=name, media_type="movie"))
    data = Data(db)
    assert data.user_state.assign_category(["a", "b"], "Weekend", None) == 2
    assert [c["name"] for c in data.user_state.categories()] == ["Weekend"]
    assert [ch.name for ch in data.user_state.category_members("Weekend")] == ["Alpha", "Beta"]
    data.user_state.remove_from_category(["a"])
    assert [ch.id for ch in data.user_state.category_members("Weekend")] == ["b"]
