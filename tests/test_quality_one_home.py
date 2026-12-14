"""Quality has one home per channel: detected_quality.

The old ``channels.quality`` column was a second, cruder copy: a substring
guess made in the Xtream converter ("HD" anywhere in the name), "unknown" on 94%
of a 499k-channel library, read only as detected_quality's last fallback. And
``source_quality_flags`` was written on every refresh and read by nothing.
Both are retired; the guess survives as the name reader's last fallback, so the
3,376 channels whose quality came only from it keep it.
"""
from types import SimpleNamespace

from sqlalchemy import text

from streamselect.core.quality_vocab import quality_from_name_words
from streamselect.core.database import ChannelDB
from streamselect.core.migrations.retired_columns import RetiredColumnsTask
from streamselect.core.repositories import RepositoryFactory


def test_the_coarse_reading_keeps_what_the_structured_parse_misses():
    assert quality_from_name_words("US| TNT HD(BK)") == "HD"
    assert quality_from_name_words("BTN+ 1 HD (D): B1G+ | Soccer") == "HD"
    assert quality_from_name_words("EN - A 4K Film") == "UHD"
    assert quality_from_name_words("EN - Plain") is None


def test_ingestion_stores_that_reading_with_no_second_column(db):
    with db.session_scope() as s:
        s.add(ChannelDB(id="c1", source_id="1", provider_id="p", name="US| TNT HD(BK)", media_type="live"))
    with db.session_scope() as s:
        RepositoryFactory(s).channels.update_detected_prefixes()
    with db.session_scope(commit=False) as s:
        assert s.get(ChannelDB, "c1").detected_quality == "HD"
    with db.engine.connect() as conn:
        cols = {r[1] for r in conn.execute(text("PRAGMA table_info(channels)"))}
    assert not cols & {"quality", "source_quality_flags"}, "a fresh database never has them"


def test_an_upgraded_library_has_the_retired_columns_emptied(db):
    with db.engine.begin() as conn:
        conn.execute(text("ALTER TABLE channels ADD COLUMN quality TEXT DEFAULT 'unknown'"))
        conn.execute(text("ALTER TABLE channels ADD COLUMN source_quality_flags TEXT"))
        conn.execute(text("ALTER TABLE channels ADD COLUMN genre_enrich_state TEXT"))
    with db.session_scope() as s:
        s.add(ChannelDB(id="c1", source_id="1", provider_id="p", name="X HD", media_type="live"))
    with db.engine.begin() as conn:
        conn.execute(text("UPDATE channels SET quality = 'hd', source_quality_flags = 'HD,RAW', genre_enrich_state = 'fetched'"))
    task = RetiredColumnsTask(db)
    assert task.needs_run(SimpleNamespace(retired_columns_version=0))
    task.run(lambda *_: None, lambda: False)
    with db.engine.connect() as conn:
        row = conn.execute(text("SELECT quality, source_quality_flags, genre_enrich_state FROM channels")).one()
    assert row == (None, None, None)
    assert task.needs_run(SimpleNamespace(retired_columns_version=2))
    assert not task.needs_run(SimpleNamespace(retired_columns_version=3))


def test_a_fresh_database_has_nothing_to_tidy(db):
    assert not RetiredColumnsTask(db).needs_run(SimpleNamespace(retired_columns_version=0))
