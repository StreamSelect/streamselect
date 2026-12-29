"""Subtitles from the internet: finding, ranking, remembering and playing them."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from streamselect.core import app_paths, subtitle_choices, subtitle_files, subtitle_search
from streamselect.core.database import ChannelDB, Database
from streamselect.core.players.live_playback import live_playback_from_props
from streamselect.core.players.mpv_args import file_options, loadfile_command
from streamselect.core.subtitle_choices import ChosenSubtitle
from streamselect.core.subtitle_defaults import subtitle_language_name
from streamselect.core.subtitle_ranking import FoundSubtitle, last_line_s, rank, release_kind
from streamselect.core.subtitle_search import (
    SearchLimits, SearchResult, SubtitleSourceError, WantedTitle, check_source, search, source_address,
)
from streamselect.data.layer import Data
from streamselect.gui import subtitle_actions
from streamselect.gui.channel_menu import ChannelMenuContext, build_channel_menu
from streamselect.gui.details_subtitles import SubtitlesSection
from streamselect.gui.settings_subtitles_page import SubtitlesSettingsPage
from tests.library_builder import seed

LIMITS = SearchLimits(wait_s=5, compare=8, max_bytes=100_000, tolerance_s=2)
SOURCE = {"name": "One", "url": "https://subs.example.com", "enabled": True}


def srt(end: str = "02:08:42") -> str:
    return f"1\n00:00:01,000 --> 00:00:02,000\nHello\n\n2\n00:10:00,000 --> {end},000\nBye\n"


@pytest.fixture(autouse=True)
def nothing_chosen():
    subtitle_choices.use(())
    subtitle_search._imdb_from_tmdb.cache_clear()
    subtitle_search._imdb_from_title.cache_clear()
    yield
    subtitle_choices.use(())


class Reply:
    def __init__(self, url, body, status=200, final_url=None):
        self.url, self.status_code = final_url or url, status
        self.body = body if isinstance(body, bytes) else (
            body.encode() if isinstance(body, str) else json.dumps(body).encode())

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def iter_content(self, size):
        yield from (self.body[i:i + size] for i in range(0, len(self.body), size))


@pytest.fixture
def web(monkeypatch):
    """The internet: ``{part of an address: body or Reply}``. Records what was asked."""
    pages, asked = {}, []

    def get(url, params=None, **_kw):
        asked.append(url)
        for part, body in pages.items():
            if part in url:
                return body if isinstance(body, Reply) else Reply(url, body)
        return Reply(url, "", 404)

    monkeypatch.setattr(subtitle_search.requests, "get", get)
    return SimpleNamespace(pages=pages, asked=asked)


# ── Ranking ───────────────────────────────────────────────────────────────────

def found(name, *, language="English", fps=None, ends=None, release=""):
    return FoundSubtitle(url=f"https://x.example.com/{name}", language=language, name=name, fps=fps,
                         ends_s=ends, release=release)


def test_the_file_in_time_with_the_video_comes_first_and_says_why():
    ranked = rank([found("pal", fps=25, ends=7406), found("cd1", fps=23.976, ends=4300),
                   found("good", fps=23.976, ends=7722), found("same", fps=23.98, ends=7721),
                   found("nl", language="Dutch", fps=23.976, ends=7722)],
                  ["English", "Dutch"], fps=23.976)
    assert [f.name for f in ranked] == ["good", "same", "pal", "cd1", "nl"]
    assert ranked[0].reasons == ("Same speed as your video", "timing agrees with 2 others")
    assert "another speed" in ranked[2].warning and ranked[3].warning == "Covers only part of it"


def test_speed_is_left_out_until_the_video_has_been_measured():
    (only,) = rank([found("a", fps=25)], ["English"])
    assert only.reasons == () and only.warning == ""


def test_a_wrongly_stated_speed_is_not_warned_about_when_the_timing_agrees():
    ranked = rank([found("a", fps=23.976, ends=2822), found("b", fps=29.97, ends=2821)], ["English"], fps=23.976)
    assert not any(f.warning for f in ranked)
    # one whose own speed is unknown proves nothing
    ranked = rank([found("a", ends=2822), found("b", fps=29.97, ends=2821)], ["English"], fps=23.976)
    assert next(f for f in ranked if f.name == "b").warning


def test_reading_file_names():
    assert found("Film.1999.SDH.srt").hearing_impaired and not found("Hidden.Hills.srt").hearing_impaired
    assert release_kind("Film.1999.1080p.BluRay.x264") == "Blu-ray" and release_kind("Film") == ""
    assert last_line_s(srt()) == 7722 and last_line_s("<html>") is None
    assert last_line_s("WEBVTT\n\n00:01.000 --> 00:04.500\nHi") == 4


def test_language_codes_the_channel_maps_read_differently():
    assert subtitle_language_name("pob") == "Portuguese (Brazil)"
    assert subtitle_language_name("mal") == "Malayalam"
    assert subtitle_language_name("eng") == "English"


# ── Sources ───────────────────────────────────────────────────────────────────

def test_an_address_is_accepted_in_the_forms_people_paste():
    for text in ("https://subs.example.com", "stremio://subs.example.com/manifest.json",
                 " subs.example.com/ ", "https://subs.example.com/configure"):
        assert source_address(text) == "https://subs.example.com"
    for text in ("http://subs.example.com", "file:///etc/passwd", "nonsense", ""):
        with pytest.raises(SubtitleSourceError):
            source_address(text)


def test_a_source_that_needs_a_key_or_a_login_is_refused(web):
    manifest = {"name": "Subs", "resources": [{"name": "subtitles"}], "idPrefixes": ["tt"]}
    web.pages["manifest"] = manifest
    assert check_source("https://subs.example.com", 5) == {**SOURCE, "name": "Subs"}
    web.pages["manifest"] = {**manifest, "behaviorHints": {"configurationRequired": True}}
    with pytest.raises(SubtitleSourceError, match="key or a login"):
        check_source("https://subs.example.com", 5)
    web.pages["manifest"] = {**manifest, "resources": ["stream"]}
    with pytest.raises(SubtitleSourceError, match="doesn't offer subtitles"):
        check_source("https://subs.example.com", 5)


def test_an_answer_that_leaves_https_or_is_too_large_is_not_used(web):
    web.pages["file"] = Reply("https://a.example.com/file", srt(), final_url="http://a.example.com/file")
    with pytest.raises(SubtitleSourceError, match="secure"):
        subtitle_search._get("https://a.example.com/file", 5, 1000)
    web.pages["file"] = b"x" * 2000
    with pytest.raises(SubtitleSourceError, match="larger"):
        subtitle_search._get("https://a.example.com/file", 5, 1000)


def wikidata(number):
    return {"results": {"bindings": [{"i": {"value": number}}]}}


def test_a_search_asks_by_number_and_returns_ranked_files(web):
    web.pages.update({
        "wikidata": wikidata("tt0903747"),
        "/subtitles/series/tt0903747:1:2.json": {"subtitles": [
            {"url": "https://f.example.com/page", "lang": "eng"},
            {"url": "https://f.example.com/a", "lang": "eng", "subtitleFileName": "S.BluRay.srt", "fpsMilli": 23976},
            {"url": "https://f.example.com/copy", "lang": "eng", "subtitleFileName": "again.srt"},
            {"url": "https://f.example.com/b", "lang": "dut"},
            {"url": "http://f.example.com/c", "lang": "eng"}, "junk"]},
        "f.example.com/page": "<html>not here</html>", "f.example.com/": srt("00:47:02")})
    result = search(WantedTitle("series", "Show", 2008, "1396", 1, 2), ["English"], [SOURCE], LIMITS)
    assert result.problems == ()
    assert [(f.url[-1], f.release, f.ends_s) for f in result.found] == [("a", "Blu-ray", 2822)]
    # its copy, the page, the http one and the Dutch one are left out


def test_a_file_the_source_is_too_busy_to_send_stays_in_the_list(web):
    web.pages.update({"wikidata": wikidata("tt0133093"),
                      "/subtitles/movie/": {"subtitles": [{"url": "https://f.example.com/a", "lang": "eng"}]},
                      "f.example.com": Reply("https://f.example.com/a", "", 429)})
    result = search(WantedTitle("movie", "Film", 1999, "603"), ["English"], [SOURCE], LIMITS)
    assert [f.text for f in result.found] == [None]


def test_without_a_number_only_the_very_same_title_and_year_counts(web):
    web.pages["cinemeta"] = {"metas": [{"id": "tt0000001", "name": "The Matrix Reloaded", "releaseInfo": "1999"},
                                       {"id": "tt0000002", "name": "The Matrix", "releaseInfo": "2024"}]}
    result = search(WantedTitle("movie", "The Matrix", 1999), ["English"], [SOURCE], LIMITS)
    assert not result.found and "Couldn't tell which title" in result.problems[0]
    assert not any("subs.example.com" in url for url in web.asked)


def test_a_source_that_fails_is_named_and_the_others_still_answer(web):
    web.pages.update({"wikidata": wikidata("tt0133093"),
                      "down.example.com": Reply("https://down.example.com", "", 500),
                      "subs.example.com": {"subtitles": [{"url": "https://f.example.com/a", "lang": "eng"}]},
                      "f.example.com": srt()})
    result = search(WantedTitle("movie", "Film", 1999, "603"), ["English"],
                    [{"name": "Down", "url": "https://down.example.com"}, SOURCE], LIMITS)
    assert len(result.found) == 1 and result.problems == ("Down: It answered with error 500",)


# ── Remembering ───────────────────────────────────────────────────────────────

@pytest.fixture
def library(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'library.db'}")
    db.create_tables()
    with seed(db) as lib:
        movie = lib.channel("EN - Film (1999) BluRay", media_type="movie", detected_title="Film",
                            detected_year="1999", detected_tmdb_id="603")
        show = lib.series("EN - Show (2008)", detected_title="Show", detected_year="2008",
                          detected_tmdb_id="1396")
        ids = SimpleNamespace(movie=movie.id, episode=lib.episode(show, season=1, number=2, duration="00:47:00").id)
    yield SimpleNamespace(db=db, data=Data(db), **vars(ids))
    db.close()


def pick(library, content_id, name="a"):
    f = found(name, release="Blu-ray")
    path = subtitle_files.save(content_id, f.language, f.label, f.url, srt())
    return library.data.subtitles.choose(content_id, f, path)


def test_what_is_searched_for_a_movie_and_for_an_episode(library):
    library.data.details.store_measurement(library.movie, {"video": {"fps": 23.976}}, "probe")
    assert library.data.subtitles.wanted(library.movie) == WantedTitle(
        "movie", "Film", 1999, "603", fps=23.976, release="Blu-ray")
    assert library.data.subtitles.wanted(library.episode) == WantedTitle(
        "series", "Show", 2008, "1396", season=1, episode=2, length_s=2820)
    assert library.data.subtitles.wanted("gone") is None


def test_a_shift_stays_with_its_file_and_another_file_starts_at_zero(library):
    first, _ = pick(library, library.movie)
    library.data.subtitles.shift(library.movie, first.path, 500)
    assert pick(library, library.movie)[0].delay_ms == 500           # the same one again
    second, replaced = pick(library, library.movie, "b")
    assert (second.delay_ms, replaced) == (0, first.path)
    library.data.subtitles.shift(library.movie, first.path, 900)     # a late reading of the old one
    assert library.data.subtitles.chosen()[0] == [second]


def test_a_pick_does_not_follow_a_reused_id_to_another_title(library):
    mine, _ = pick(library, library.movie)
    theirs, _ = pick(library, library.episode)
    with library.db.session_scope() as session:
        session.get(ChannelDB, library.movie).detected_title = "Another Film"
    assert library.data.subtitles.chosen() == ([theirs], [mine.path])
    assert library.data.subtitles.chosen() == ([theirs], [])


def test_only_saved_subtitles_are_ever_deleted(tmp_path):
    outside = tmp_path / "mine" / "film.srt"
    outside.parent.mkdir()
    outside.write_text("x")
    subtitle_files.remove(str(outside))
    assert outside.exists()
    path = subtitle_files.save("../../etc", "English", "a/../../b", "https://x.example.com", srt())
    assert path.startswith(str(app_paths.subtitles_dir()))
    subtitle_files.remove(path)
    assert not list(app_paths.subtitles_dir().iterdir())


# ── Playing ───────────────────────────────────────────────────────────────────

PICK = ChosenSubtitle("m1", "English", "Blu-ray", "/home/a, b/English, Blu-ray.srt", -300)


def test_the_player_gets_the_file_and_shift_of_that_title_only():
    subtitle_choices.use([PICK])
    options = file_options(90, subtitles=subtitle_choices.player_options("m1"))
    assert options == {"start": "90", "sub-files-append": PICK.path, "sub-delay": "-0.3"}
    # a path with commas would otherwise end the option halfway
    assert loadfile_command("http://x", options)[-1] == (
        f"start=90,sub-files-append=%{len(PICK.path)}%{PICK.path},sub-delay=-0.3")
    assert subtitle_choices.player_options("m2") == {} == subtitle_choices.player_options("")


def host_for(library=None, *, props=None, on=True):
    host = MagicMock()
    host.config = SimpleNamespace(subtitle_search_enabled=on, subtitle_remember_shift=True,
                                  subtitle_languages=["English"], subtitle_sources=[SOURCE],
                                  details_pane_collapsed_sections=[])
    host.player_manager.get_properties.return_value = props or {}
    host.player_manager.active_keys.return_value = []
    host._channel_is_live.return_value = False
    if library is not None:
        host.data = library.data

        def run(fn, on_result, *, on_error=None, **_kw):
            try:
                result = fn(library.data)
            except Exception as e:
                on_error(e)
            else:
                on_result(result)
        host._run_data = run
    return host


def test_a_shift_made_in_the_player_is_saved(library):
    mine, _ = pick(library, library.movie)
    subtitle_choices.use([mine])
    host = host_for(library, props={"sub-delay": 0.4, "current-tracks/sub/external-filename": mine.path})
    subtitle_actions.capture_shift(host, "w")
    assert subtitle_choices.for_content(library.movie).delay_ms == 400
    assert library.data.subtitles.chosen()[0][0].delay_ms == 400


def test_a_shift_of_the_films_own_subtitles_or_with_the_setting_off_is_not_saved(library):
    mine, _ = pick(library, library.movie)
    subtitle_choices.use([mine])
    host = host_for(library, props={"sub-delay": 0.4, "current-tracks/sub/external-filename": None})
    subtitle_actions.capture_shift(host, "w")
    host.player_manager.get_properties.return_value["current-tracks/sub/external-filename"] = mine.path
    host.config.subtitle_remember_shift = False
    subtitle_actions.capture_shift(host, "w")
    assert library.data.subtitles.chosen()[0][0].delay_ms == 0


def test_the_player_is_asked_nothing_when_nothing_was_picked():
    host = host_for()
    subtitle_actions.capture_shift(host, "w")
    host.player_manager.get_properties.assert_not_called()


# ── The details pane, the menus and Settings ──────────────────────────────────

def test_pick_reset_and_remove_from_the_pane(library, qtbot):
    host = host_for(library)
    section = SubtitlesSection(host.config)
    qtbot.addWidget(section)
    host.details_pane.subtitles = section
    subtitle_actions.connect(host)
    host.player_manager.active_keys.return_value = ["w"]
    host._content_in_window.return_value = ("channel", library.movie)
    section.show_for(library.movie)
    best = FoundSubtitle(url="https://f.example.com/a", language="English", release="Blu-ray", text=srt())
    section.set_result(library.movie, SearchResult((best,)))
    section.picked.emit(best)
    chosen = subtitle_choices.for_content(library.movie)
    assert chosen.path.endswith("English, Blu-ray.srt") and section._header.summary() == "English"
    sent = [c.args[0] for c in host.player_manager.send_command.call_args_list]
    assert sent == [["set_property", "sub-delay", 0], ["sub-add", chosen.path, "select"]]   # it is on now
    subtitle_choices.keep(subtitle_choices.shifted(chosen, 500))
    section.timing_reset_requested.emit()
    assert subtitle_choices.for_content(library.movie).delay_ms == 0
    section.remove_requested.emit()
    assert not subtitle_choices.any_chosen() and library.data.subtitles.chosen() == ([], [])
    assert not list(app_paths.subtitles_dir().iterdir())


def test_the_section_draws_only_while_the_setting_is_on(qtbot):
    config = host_for(on=False).config
    section = SubtitlesSection(config)
    qtbot.addWidget(section)
    section.show_for("m1")
    assert section.isHidden()
    config.subtitle_search_enabled = True
    section.refresh()
    assert not section.isHidden()
    section.show_for(None)                        # a series, or a live channel
    assert section.isHidden()


def test_as_many_best_matches_as_set_and_the_reason_sits_under_its_file(qtbot, monkeypatch):
    from PyQt6.QtWidgets import QLabel, QRadioButton
    monkeypatch.setattr("streamselect.gui.details_subtitles.app_tuning.value", lambda key: 2)
    section = SubtitlesSection(host_for().config)
    qtbot.addWidget(section)
    section.resize(300, 600)
    section.show_for("m1")
    many = tuple(FoundSubtitle(url=str(i), language="Portuguese (Brazil)", release="Blu-ray",
                               name="A.Very.Long.Release.Name.SDH.srt",
                               reasons=("Same speed as your video", "timing agrees with 3 others"),
                               warning="" if i < 2 else "Covers only part of it") for i in range(5))
    section.set_result("m1", SearchResult(many))
    section.show()
    qtbot.wait(20)
    assert len(section._body.findChildren(QRadioButton)) == 3          # two, and None
    button = section._body.findChildren(QRadioButton)[0]
    reason = next(w for w in section._body.findChildren(QLabel) if w.text().startswith("Same speed"))
    assert reason.y() >= button.geometry().bottom() and reason.contentsMargins().left() > 0
    assert section.minimumSizeHint().width() <= 300                    # never forces the pane wider
    section._on_more()
    assert len(section._body.findChildren(QRadioButton)) == 6
    assert any("Covers only part of it" in w.text() for w in section._body.findChildren(QLabel))


def test_find_subtitles_is_in_the_right_click_menu_for_movies_while_on(qtbot):
    def labels(**more):
        ctx = ChannelMenuContext(channel_ids=["m1"], surface="channel", channel_name="Film", **more)
        menu = build_channel_menu(ctx, {"find_subtitles": lambda: None})
        return [a.text() for a in menu.actions()]
    assert labels(media_type="movie", subtitles_on=True) == ["Find subtitles"]
    assert labels(media_type="movie") == [] == labels(media_type="live", subtitles_on=True)


def test_the_players_menu_offers_timing_and_a_way_to_choose(qtbot):
    from PyQt6.QtWidgets import QMenu
    subtitle_choices.use([PICK])
    props = {"track-list": [{"type": "sub", "id": 1, "selected": True, "external-filename": PICK.path}],
             "sub-delay": -0.3}
    live = live_playback_from_props("w", props)
    assert live.subs[0].label == "English · Blu-ray (chosen for this copy)"
    from dataclasses import replace
    host, menu = host_for(), QMenu()
    subtitle_actions.add_player_items(host, menu, replace(live, content=("channel", "m1")))
    texts = [a.text() for a in menu.actions() if a.text()]
    assert texts == ["Show 0.1 s earlier", "Show 0.1 s later", "Reset timing (now 0.3 s earlier)", "Choose another…"]
    next(a for a in menu.actions() if a.text() == "Show 0.1 s earlier").trigger()
    assert host._send_player_command.call_args.args[0] == ["add", "sub-delay", -0.1]
    host.config.subtitle_search_enabled, menu = False, QMenu()
    subtitle_actions.add_player_items(host, menu, replace(live, content=("channel", "m1")))
    assert menu.isEmpty()


def test_settings_round_trip_and_a_refused_source_says_why(qtbot, tmp_path):
    from streamselect.core.config import Config
    config = Config(config_dir=tmp_path)
    assert config.subtitle_search_enabled is False                     # ships off
    page = SubtitlesSettingsPage()
    qtbot.addWidget(page)
    page.load(config)
    page.enabled_check.setChecked(True)
    page._add_language(page.language_combo.findText("Spanish"))
    page._on_checked("That source needs a key or a login, so it can't be used")
    assert "key or a login" in page.source_note.text() and len(page.sources()) == 1
    page._on_checked(dict(SOURCE))
    page.source_list.set_ticked(("source", SOURCE["url"]), False)
    page.save(config)
    assert config.subtitle_search_enabled and config.subtitle_languages[-1] == "Spanish"
    assert config.subtitle_sources[-1] == {**SOURCE, "enabled": False}
