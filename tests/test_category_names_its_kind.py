"""A movie or series category that names its kind among other words is tagged with it
(owner, 2026-12-29): "KINDER FILME" is Kids. Live channels are left alone."""

from __future__ import annotations

import pytest

from streamselect.core.config import Config
from streamselect.core.database import Database
from streamselect.core.genre_words import genres_in_category_name
from streamselect.core.migrations.tag_backfill import TagBackfillTask, _collect_tags
from streamselect.data.tag_exclusions import CATEGORY_PREFIX
from tests.library_builder import seed


@pytest.mark.parametrize("category, kinds", [
    ("|NL| KINDEREN", ["Kids"]), ("|DE| KINDER FILME 4K", ["Kids"]), ("|DK| DANSKE BØRNEFILM", ["Kids"]),
    ("|PL| ŚWIĄTECZNE", ["Christmas"]), ("|FR| DE NOËL", ["Christmas"]), ("|EN| CHRISTMAS MOVIES", ["Christmas"]),
    ("|GR| GREECE CARTOONS SUB", ["Animation"]), ("|EXYU| WESTERN FILMOVI", ["Western"]),
    ("|AR| افلام اجنبي رعب", ["Horror"]), ("|AR| القرآن الكريم", ["Religious"]),
    ("|ES| NIÑOS/ANIMACION", ["Kids", "Animation"]), ("|EN| SCI-FI MOVIES", ["Science Fiction"]),
    ("|EN| ACTION & ADVENTURE MOVIES", ["Action & Adventure"]),      # one kind, never split in two
    ("|FR| SCI-FI ET FANTAISIE", ["Sci-Fi & Fantasy"]), ("|ES| SCI-FI Y FANTASÍA", ["Sci-Fi & Fantasy"]),
    ("|PL| SCI-FI I FANTASY", ["Sci-Fi & Fantasy"]), ("|NL| SCI-FI AND FANTASTISCH", ["Sci-Fi & Fantasy"]),
    ("|EN| WESTERN AND HORROR FILMS", ["Western", "Horror"]),        # no such combined genre
    ("|AR| افلام خيال علمي", ["Science Fiction"]),                    # not "imagination", Fantasy
    ("|EN| HORROR/THRILLER", []),                                    # whole names: genres_from_category's
    ("|NL| OVERIGE", []), ("|NL| BIOSCOOP FILMS", []), ("|EN| FOREIGN MOVIES", []),
    ("|FR| SPECTACLE / CONCERT", []), ("|EN| TV SHOWS", []), ("", []), (None, []),
])
def test_the_kind_a_category_names(category, kinds):
    assert genres_in_category_name(category) == kinds


def _tags(category, media_type):
    return {(t[0], t[1]) for t in _collect_tags(
        config=Config(), category=category, source_category=None, detected_prefix=None, detected_quality=None,
        detected_region=None, detected_year=None, raw_data=None, media_type=media_type)}


@pytest.mark.parametrize("category", ["|EN| BIBLICAL CHANNELS", "|NL| KINDEREN KANALEN", "|EN| CHRISTMAS MOVIES"])
def test_a_live_channel_gains_nothing(category):
    """Kids and Religious are channel categories a user excludes: a word must never hide a channel."""
    assert not {t for t in _tags(category, "live") if t[0] in ("genre", "category")}


@pytest.mark.parametrize("media_type", ["movie", "series"])
def test_a_title_gains_a_genre_and_never_an_excludable_category(media_type):
    tags = _tags("|EN| BIBLICAL STORIES", media_type)
    assert ("genre", "Religious") in tags
    assert not [t for t in tags if t[0] == CATEGORY_PREFIX.rstrip(":")]


def test_an_existing_library_is_tagged_once_and_only_where_a_kind_is_named(tmp_path):
    from streamselect.core.database import ContentTagDB, TagDB
    db = Database(f"sqlite:///{tmp_path / 'l.db'}")
    db.create_tables()
    with seed(db) as lib:
        lib.channel("Pluk", category="|NL| KINDEREN", number="1", detected_prefix="NL")
        lib.channel("Rebecca", category="|NL| OVERIGE", number="2", detected_prefix="NL")
        lib.channel("Nick", category="|NL| KINDEREN KANALEN", number="3", media_type="live", detected_prefix="NL")
    config = Config(config_dir=tmp_path)
    config.tag_backfill_version = 24
    seen = []
    TagBackfillTask(db, config).run(lambda done, total: seen.append((done, total)), lambda: False)
    assert seen[-1] == (1, 1), "only the title whose category names a kind is read again"
    with db.session_scope(commit=False) as s:
        assert [v for (v,) in s.query(TagDB.value).join(ContentTagDB, ContentTagDB.tag_id == TagDB.id)
                .filter(TagDB.type == "genre")] == ["Kids"]
    db.engine.dispose()
