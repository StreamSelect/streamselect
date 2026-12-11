"""Similar Content seeds from the title's genre tags (tester feedback #6).

It read only the metadata genre list, which almost no title has, so the
section stayed empty. A title whose genre came from its source's genre field
(no metadata at all) must now get same-genre suggestions.
"""
import uuid

from streamselect.core.config import Config
from streamselect.core.database import ChannelDB, MetadataDB, ProviderDB
from streamselect.data.details_versions import similar_content_keys as _similar_content_keys
from tests.conftest import tag_genres_like_ingestion


def _film(s, name, genre, *, meta=True):
    mid = None
    if meta:
        mid = str(uuid.uuid4())
        s.add(MetadataDB(id=mid, title=name))
    cid = str(uuid.uuid4())
    s.add(ChannelDB(id=cid, source_id=str(uuid.uuid4()), provider_id="p1", name=f"EN - {name}",
                    detected_title=name, media_type="movie", metadata_id=mid,
                    content_key=f"{name.lower()}|movie", raw_data={"genre": genre}))
    return cid


def test_a_title_with_only_a_source_genre_gets_similar_content(db, tmp_path):
    with db.session_scope() as s:
        s.add(ProviderDB(id="p1", name="P", type="xtream", url="http://x.example.com", is_active=True))
        seed = _film(s, "Alien", "Horror", meta=False)
        _film(s, "The Thing", "Horror")
        _film(s, "Paddington", "Comedy")
        tag_genres_like_ingestion(s)
    with db.session_scope(commit=False) as s:
        keys = _similar_content_keys(s, seed, None, Config(config_dir=tmp_path))
    assert keys and keys[0] == "the thing|movie", keys
    assert "paddington|movie" not in keys[:1]
