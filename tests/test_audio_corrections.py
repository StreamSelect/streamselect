"""A wrong audio label, corrected by the user: what is stored, and everywhere it is read."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QLabel

from streamselect.core.audio_corrections import AudioLanguages, corrected_info, fixes_for
from streamselect.core.config import Config
from streamselect.core.database import ChannelDB, Database
from streamselect.core.players.live_playback import live_playback_from_props
from streamselect.core.repositories import RepositoryFactory
from streamselect.core.stream_info import display_rows, summarize
from streamselect.data.layer import Data
from streamselect.gui import audio_language_actions
from streamselect.gui.audio_language_dialog import AudioLanguageDialog
from streamselect.gui.channel_menu import ChannelMenuContext, build_channel_menu
from streamselect.gui.details_facts import _DetailsSection
from tests.library_builder import seed

ENG = {"lang": "eng", "codec": "ac3", "channels": 6}
INFO = {"video": {"width": 1920, "height": 816}, "audio": [ENG, {**ENG, "codec": "aac", "channels": 2}], "subs": []}


@pytest.fixture
def library(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'library.db'}")
    db.create_tables()
    with seed(db) as lib:
        film = lib.channel("A Film", name="FR - A Film", detected_prefix="FR").id
        show = lib.series("A Show", name="FR - A Show", detected_prefix="FR")
        episodes = [lib.episode(show, number=n).id for n in (1, 2)]
        show = show.id
    data = Data(db)
    for content_id in (film, *episodes):
        data.details.store_measurement(content_id, INFO, "played")
    return SimpleNamespace(db=db, data=data, film=film, show=show, episodes=episodes)


def heard(library, content_id) -> tuple:
    return summarize(library.data.details.stream_info(content_id))["audio"]


def language_tags(library, channel_id) -> set:
    return {t.value for t in library.data.details.channel_tags(channel_id) if t.facet_type == "language"}


def exempt(library) -> set:
    with library.db.session_scope(commit=False) as session:
        return RepositoryFactory(session).stream_info.prefix_exempt_ids({"FR"})


def test_a_correction_reaches_the_facts_the_language_filter_and_the_exclusions(library):
    details, film = library.data.details, library.film
    assert heard(library, film) == ("English",) and "English" in language_tags(library, film)
    assert film in exempt(library), "an excluded FR copy that says it is English stays visible"

    details.correct_audio(film, ["French", "French"], False)
    assert heard(library, film) == ("French",)
    assert "French" in language_tags(library, film) and "English" not in language_tags(library, film)
    assert film not in exempt(library)

    details.correct_audio(film, [None, None], False)                    # taken back
    assert heard(library, film) == ("English",) and "English" in language_tags(library, film)
    assert details.audio_fixes(film) == []


def test_a_correction_survives_a_replay_but_not_another_title_under_the_same_id(library):
    details, film = library.data.details, library.film
    details.correct_audio(film, ["French", None], False)
    details.store_measurement(film, INFO, "played")
    assert heard(library, film) == ("French", "English")
    assert language_tags(library, film) >= {"French", "English"}
    with library.db.session_scope() as session:
        session.get(ChannelDB, film).detected_title = "Another Film"
    assert heard(library, film) == ("English",)


def test_a_track_that_now_says_something_else_is_believed_again():
    fixes = fixes_for(INFO["audio"], ["French", None])
    assert corrected_info(INFO, fixes)["audio"][0]["corrected"] == "French"
    assert "corrected" not in INFO["audio"][0], "the stored record is left alone"
    relabelled = {**INFO, "audio": [{**ENG, "lang": "ger"}]}
    assert summarize({"info": corrected_info(relabelled, fixes)})["audio"] == ("German",)


def test_a_whole_series_is_corrected_and_one_episode_can_differ(library):
    details, (first, second) = library.data.details, library.episodes
    details.correct_audio(first, ["French", "French"], True)
    assert heard(library, first) == heard(library, second) == ("French",)
    assert "English" not in language_tags(library, library.show)
    assert details.audio_languages(second).whole_series is True

    details.correct_audio(second, [None, None], False)                  # this one really is English
    assert (heard(library, first), heard(library, second)) == (("French",), ("English",))
    assert language_tags(library, library.show) >= {"French", "English"}
    details.correct_audio(first, [None, None], True)
    assert heard(library, first) == ("English",) and details.audio_fixes(first) == []


def test_the_window_suggests_the_languages_in_the_name(library, owned_widgets):
    dialog = owned_widgets.own(AudioLanguageDialog(library.data.details.audio_languages(library.film)))
    assert dialog.languages() == ["French", "French"], "chosen to begin with"
    assert dialog.combos[0].itemText(0) == "As the file says (English)" and dialog.combos[0].itemText(1) == "French"
    assert dialog.whole_series.isHidden()
    agrees = AudioLanguages("x", "A Film", [{"lang": "fre"}], suggested="French")
    assert owned_widgets.own(AudioLanguageDialog(agrees)).languages() == [None], "nothing looks wrong"
    corrected = AudioLanguages("x", "A Film", [{"lang": "eng", "corrected": "Dutch"}], suggested="French", episode=True)
    dialog = owned_widgets.own(AudioLanguageDialog(corrected))
    assert dialog.languages() == ["Dutch"] and not dialog.whole_series.isHidden()
    dialog._undo()
    assert dialog.languages() == [None]


def test_saving_in_the_window_stores_it_and_redraws_the_title(library, qtbot, monkeypatch):
    from PyQt6.QtWidgets import QWidget

    class Host(QWidget):
        def _run_data(self, job, done, on_error=None):
            done(job(library.data))

    host = Host()
    qtbot.addWidget(host)
    host.status = MagicMock()
    host.details_pane = SimpleNamespace(current_episode=None, current_channel=SimpleNamespace(id=library.film))
    host._on_channel_tags_requested, host._fetch_channel_versions = MagicMock(), MagicMock()
    audio_language_actions.open_for(host, library.film)
    host.findChild(AudioLanguageDialog).accept()
    assert heard(library, library.film) == ("French",)
    host._on_channel_tags_requested.assert_called_once_with(library.film)
    host._fetch_channel_versions.assert_called_once_with(library.film)

    host.status.reset_mock()
    audio_language_actions.open_for(host, library.show)                 # never measured itself
    assert "Get stream details" in host.status.call_args.args[0]


def test_the_players_menu_uses_the_corrected_name():
    tracks = [{"id": 1, "type": "video"}, {"id": 1, "type": "audio", "lang": "eng", "selected": True},
              {"id": 2, "type": "audio", "lang": "eng"}, {"id": 1, "type": "sub", "lang": "eng"}]
    live = live_playback_from_props("k", {"track-list": tracks}, audio_fixes=[{"said": "eng", "is": "French"}, None])
    assert [t.label for t in live.audio] == ["French", "English"]
    assert [t.label for t in live.subs] == ["English"]


def test_the_right_click_item_needs_known_audio(library, qtbot):
    def labels(**fields):
        ctx = ChannelMenuContext(channel_ids=["x"], surface="channel", channel_found=True, **fields)
        menu = build_channel_menu(ctx, {"fix_audio": lambda: None})
        return [a.text() for a in menu.actions() if not a.isSeparator()]
    assert labels(media_type="movie", audio_known=True) == ["Wrong audio language?"]
    assert labels(media_type="movie") == []
    assert library.data.channels.menu_fields(library.film)["audio_known"] is True
    assert library.data.channels.menu_fields(library.show)["audio_known"] is False


def test_the_audio_line_says_who_corrected_it_without_widening_the_pane(library, owned_widgets, qapp):
    library.data.details.correct_audio(library.film, ["French", None], False)
    record = library.data.details.stream_info(library.film)
    assert dict(display_rows(record["info"]))["Audio"] == "French AC-3 5.1\ncorrected by you (file says English)"

    def drawn(info):
        section = owned_widgets.own(_DetailsSection(Config()))
        section.set_copy(provider_name="One", copy_code="FR")
        section.load_stream_info({**record, "info": info})
        section.resize(340, 400)
        section.show()
        qapp.processEvents()
        return section, next(lb for lb in section.findChildren(QLabel) if "AC-3" in lb.text())
    plain, plain_label = drawn(INFO)
    section, label = drawn(record["info"])
    assert label.height() >= 2 * plain_label.fontMetrics().height(), "the note is a second line, drawn in full"
    assert label.width() >= label.sizeHint().width() and label.geometry().right() <= section.width()
    asked = []
    section.audio_fix_requested.connect(lambda: asked.append(1))
    section._audio_menu().actions()[0].trigger()
    assert asked == [1] and "Right-click" in label.toolTip()
