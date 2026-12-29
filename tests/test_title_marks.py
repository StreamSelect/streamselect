"""A poster stands for every version of a title, so it shows what any of them has."""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

from streamselect.core.database import Database
from streamselect.core.discovery_engine import ContentCard
from streamselect.core.title_marks import TitleMarks, with_marks
from streamselect.core.user_state import UserChannelStateDB
from streamselect.data.card_judgments import with_judgments
from streamselect.data.layer import Data
from streamselect.gui.search_posters import _SearchPostersMixin
from tests.library_builder import seed

KEY = "film|movie|1964"


@pytest.fixture
def library(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'library.db'}")
    db.create_tables()
    with seed(db) as lib:
        nl = lib.channel("NL - Film", id="nl", content_key=KEY)
        fr = lib.channel("FR - Film", id="fr", content_key=KEY)
        lib.channel("Other", id="other", content_key="other|movie")
        lib.played(fr, at=datetime(2026, 12, 29), progress=600)
        lib.queue(fr)
        state = lib.session.get(UserChannelStateDB, "fr")
        state.watch_percent, state.is_favorite, state.user_rating = 82, True, 1
        assert nl.id == "nl"
    yield SimpleNamespace(db=db, data=Data(db))
    db.close()


def card(cid, key):
    return ContentCard(channel_id=cid, title=cid, media_type="movie", thumbnail_url=None, rating=None,
                       year=None, content_key=key)


def test_a_poster_shows_what_another_version_has(library):
    with library.db.session_scope(commit=False) as session:
        film, other = with_judgments(session, [card("nl", KEY), card("other", "other|movie")])
    assert (film.is_favorite, film.in_queue, film.is_liked, film.progress_fraction) == (True, True, True, 0.82)
    assert not (other.is_favorite or other.in_queue or other.is_liked or other.progress_fraction)


def test_watched_on_any_version_is_watched(library):
    library.data.user_state.mark_watched(["fr"], True)
    assert library.data.discover.marks_of_channel("nl")[KEY].watched
    (film,) = with_marks([card("nl", KEY)], library.data.discover.marks_of_channel("fr"))
    assert film.already_watched and film.progress_fraction == 0.0


def test_the_details_pane_still_reads_the_open_version_only(library):
    state = library.data.details.action_state("nl")
    assert not (state["in_queue"] or state["is_favorite"] or state["rating"] or state["watch_progress"])


def test_taking_a_poster_off_the_queue_removes_the_version_that_was_on_it(library):
    assert library.data.queue.remove_title("nl") == ["fr"]
    assert not library.data.discover.marks_of_channel("nl")[KEY].in_queue
    assert library.data.queue.remove_title("nl") == []


def test_clearing_not_interested_finds_the_version_that_has_it(library):
    library.data.user_state.set_not_interested("fr", True)
    assert library.data.user_state.not_interested_versions("nl") == ["fr"]


def test_search_posters_draw_again_with_the_marks_once_they_are_read(library):
    row = SimpleNamespace(id="nl", content_key=KEY)
    drawn = []
    host = SimpleNamespace(
        channel_model=SimpleNamespace(display_rows=lambda: [(0, "header", None), (1, "channel", row)]),
        _poster_marks={}, _poster_marks_token=[0], data=library.data)
    host._draw_poster_grid = lambda: drawn.append(host._poster_marks)
    host._on_poster_marks = lambda marks: _SearchPostersMixin._on_poster_marks(host, marks)
    host._run_data = lambda fn, on_result, **_kw: on_result(fn(host.data))
    _SearchPostersMixin._refresh_poster_grid(host)
    assert drawn[0] == {} and drawn[1][KEY].is_favorite
    _SearchPostersMixin._refresh_poster_grid(host)
    assert len(drawn) == 3                                 # nothing new: drawn once, not twice


def test_a_mark_cleared_on_its_last_version_leaves_the_poster():
    (film,) = with_marks([ContentCard(**{**card("nl", KEY).__dict__, "in_queue": True})], {KEY: TitleMarks()})
    assert not film.in_queue
