"""A genre's names in other languages are aliases of the one English name (owner, 2026-12-29)."""

from __future__ import annotations

import pytest

from streamselect.core import genre_translations as gt
from streamselect.core import genre_words as gw
from streamselect.core.config import Config
from streamselect.core.database import ChannelDB, ContentTagDB, Database, TagDB
from streamselect.core.filter_utils import _GENRE_NORM, KNOWN_GENRES, genres_from_raw, normalize_genre, recognized_genre
from streamselect.core.genre_words import fold_text, genres_in_category_name, resolve_genres
from streamselect.core.migrations.tag_backfill import TagBackfillTask
from streamselect.core.migrations.tag_case_merge import TagCaseMergeTask
from streamselect.core.repositories.tag import TagRepository
from tests.library_builder import seed


def test_a_name_means_one_genre_whichever_language_or_table_says_it():
    seen: dict[str, str] = {}
    for language, names in gt.NAMES.items():
        for genre, listed in names.items():
            for name in map(fold_text, listed.split(";")):
                assert name, (language, genre)
                assert seen.setdefault(name, genre) == genre, (language, name)
                assert name not in gw.NOT_GENRES, name
    for table in (_GENRE_NORM, gw.GENRE_PHRASES, gw.GENRE_WORDS, gw.CATEGORY_WORDS,
                  {k: v[0] for k, v in gw.GENRE_STRINGS.items() if len(v) == 1}):
        for name, genre in table.items():
            assert seen.get(fold_text(name), genre) == genre, name


@pytest.mark.parametrize("written, genres", [
    ("Avontuur", ["Adventure"]), ("AVVENTURA", ["Adventure"]), ("Ação", ["Action"]), ("Acao", ["Action"]),
    ("حركة", ["Action"]), ("Película de TV", ["TV Movie"]), ("Krótkometrażowy", ["Short Film"]),
    ("Podróżniczy", ["Travel"]), ("مذهبی", ["Religious"]), ("Matlagning", ["Cooking"]),
    ("Akcija | Drama", ["Action", "Drama"]), ("Dramat Obyczajowy", ["Drama"]),
    ("Suspense", ["Suspense", "Thriller"]), ("Thriller", ["Thriller"]),
    ("روایت", ["روایت"]), ("Fabuła", ["Fabuła"]),                   # unclear: kept as written
])
def test_a_genre_field_in_any_language(written, genres):
    assert resolve_genres(written) == genres


def test_a_source_that_lists_suspense_and_thriller_gives_each_once():
    assert genres_from_raw("Suspense / Thriller, Avontuur") == ["Suspense", "Thriller", "Adventure"]


@pytest.mark.parametrize("category, genres", [
    ("|NL| ACTIE", ["Action"]), ("|FR| TÉLÉFILM", ["TV Movie"]), ("|TR| MACERA / BILIMKURGU", ["Adventure", "Science Fiction"]),
    ("|TR| VAHSIBATI / SUC", ["Western", "Crime"]), ("|ES| TERROR/SUSPENSE", ["Suspense", "Thriller"]),
])
def test_a_movie_category_in_any_language(category, genres):
    assert genres_in_category_name(category) == genres


def test_a_live_category_reads_none_of_these():
    assert recognized_genre("RELIGIOUS") is None and recognized_genre("AVONTUUR") is None
    assert normalize_genre("Avontuur") == "Adventure"


def test_an_existing_library_moves_to_the_english_names(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'l.db'}")
    db.create_tables()
    with seed(db) as lib:
        for cid, category in (("a", ""), ("b", ""), ("c", ""), ("d", "|NL| ACTIE")):
            lib.channel(cid, id=cid, number=cid, category=category)
    with db.session_scope() as s:
        keys = dict(s.query(ChannelDB.id, ChannelDB.channel_key).all())
        for cid, genre in (("a", "Avontuur"), ("b", "Suspense"), ("c", "روایت")):
            tag = TagRepository(s).get_or_create_tag("genre", genre)
            s.add(ContentTagDB(channel_key=keys[cid], tag_id=tag.id, source="generated"))
    config = Config(config_dir=tmp_path)
    config.tag_backfill_version, config.tag_case_merge_version = 25, 4
    TagCaseMergeTask(db).run(lambda *_: None, lambda: False, config)
    seen = []
    TagBackfillTask(db, config).run(lambda *a: seen.append(a), lambda: False)
    with db.session_scope(commit=False) as s:
        got = {(c, v) for c, v in s.query(ChannelDB.id, TagDB.value)
               .join(ContentTagDB, ContentTagDB.channel_key == ChannelDB.channel_key)
               .join(TagDB, TagDB.id == ContentTagDB.tag_id).filter(TagDB.type == "genre")}
        names = {v for (v,) in s.query(TagDB.value).filter(TagDB.type == "genre")}
    db.engine.dispose()
    assert got == {("a", "Adventure"), ("b", "Suspense"), ("b", "Thriller"), ("c", "روایت"), ("d", "Action")}
    assert "Avontuur" not in names and seen[-1] == (1, 1), "only the title whose category gained a genre is read again"


def test_every_genre_with_names_is_one_the_app_has_or_is_new_on_purpose():
    assert gt.TRANSLATED_GENRES - KNOWN_GENRES == {
        "Christmas", "Cooking", "Motoring", "Podcast", "Religious", "Science & Technology", "Short Film",
        "Suspense", "Travel"}
