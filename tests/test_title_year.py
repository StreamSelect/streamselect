"""Each title has ONE year: what Discover files it under, decade tags, and the
details, lightbox and Explore show.

Measured on a 499k-channel library: the name's year and the stored release year
disagreed on 487 titles, 367 by more than a year — the release year fell back to
the FIRST 4-digit run in the name, so "1962 Halloween Massacre (2023)" sat in
1962. Decade tags came from the other year, so Browse and Discover disagreed.
"""
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from streamselect.core.content_identity import title_year
from streamselect.core.database import ChannelDB, MetadataDB
from streamselect.core.migrations.title_year_backfill import TitleYearBackfillTask
from streamselect.core.repositories import RepositoryFactory


@pytest.mark.parametrize("raw, meta, name_year, name, want", [
    ({}, None, "2023", "EN - 1962 Halloween Massacre (2023)", 2023),     # a number in the title is not its year
    ({"releaseDate": "1964-05-17"}, None, "1954", "EN - Sherlock Holmes (1954)", 1964),   # a real date wins
    ({}, 2016, None, "|NL| An American Girl Story: Maryellen 1955", 2016),            # then the details' year
    ({}, None, None, "|ALB| Cinderella 1950 (SUB)", 1950),               # then the last year in the name
    ({}, None, None, "US| 24/7 KNIGHT RIDER 1982-1986", 1982),            # a range counts as its start
    ({}, None, None, "IR - Se Show 1394", None),                          # not a Gregorian year
    ({}, None, None, "EN - Plain", None),
])
def test_one_rule_decides_a_titles_year(raw, meta, name_year, name, want):
    assert title_year(raw, metadata_year=meta, name_year=name_year, name=name) == want


def _decade(db, cid):
    with db.engine.connect() as conn:
        return conn.execute(text(
            "SELECT t.value FROM content_tags ct JOIN tags t ON t.id = ct.tag_id "
            "JOIN channels c ON c.channel_key = ct.channel_key "
            "WHERE t.type = 'decade' AND c.id = :c"), {"c": cid}).scalars().all()


def test_an_existing_library_gets_one_year_and_decade_tags_from_it(db):
    with db.session_scope() as s:
        s.add(MetadataDB(id="m1", title="Maryellen", year=2016))
        s.add(ChannelDB(id="halloween", source_id="1", provider_id="p", media_type="movie",
                        name="EN - 1962 Halloween Massacre (2023)", detected_year="2023",
                        detected_release_year=1962))
        s.add(ChannelDB(id="maryellen", source_id="2", provider_id="p", media_type="movie",
                        name="|NL| An American Girl Story: Maryellen 1955", metadata_id="m1",
                        detected_year="2016", detected_release_year=1955))
        s.flush()
        RepositoryFactory(s).tags.set_content_tags("halloween", [("decade", "1960s", "name_parse")])
    task = TitleYearBackfillTask(db)
    assert task.needs_run(SimpleNamespace(title_year_backfill_version=0))
    task.run(lambda *_: None, lambda: False)
    with db.session_scope(commit=False) as s:
        assert s.get(ChannelDB, "halloween").detected_release_year == 2023
        assert s.get(ChannelDB, "maryellen").detected_release_year == 2016
    assert _decade(db, "halloween") == ["2020s"], "the decade tag follows the one year"
    assert _decade(db, "maryellen") == ["2010s"]
    assert not task.needs_run(SimpleNamespace(title_year_backfill_version=1))


def test_ingestion_stores_the_one_year(db):
    with db.session_scope() as s:
        s.add(ChannelDB(id="c1", source_id="1", provider_id="p", media_type="movie",
                        name="NF - Wonder Woman 1984  (2020)", raw_data={}))
    with db.session_scope() as s:
        RepositoryFactory(s).channels.update_detected_prefixes()
    with db.session_scope(commit=False) as s:
        assert s.get(ChannelDB, "c1").detected_release_year == 2020


def test_a_metadata_save_gives_a_yearless_title_its_year(db):
    from streamselect.core.metadata_manager import MetadataManager, MetadataProviderRegistry
    from streamselect.metadata_providers.base import MetadataResult
    with db.session_scope() as s:
        s.add(ChannelDB(id="c1", source_id="1", provider_id="p", media_type="movie",
                        name="EN - Maryellen", raw_data={}))
    mgr = MetadataManager(MetadataProviderRegistry(), db)
    with db.session_scope() as s:
        mgr._save_metadata_cache(s, s.get(ChannelDB, "c1"),
                                 MetadataResult(title="Maryellen", release_date="2016-12-02"))
    with db.session_scope(commit=False) as s:
        assert s.get(ChannelDB, "c1").detected_release_year == 2016
