"""A version of a title that can be resumed, or was watched, says so on its button."""
from __future__ import annotations

from datetime import datetime

import pytest
from PyQt6.QtCore import QEvent
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication, QPushButton

from streamselect.core.config import Config
from streamselect.core.database import Database
from streamselect.data.layer import Data
from streamselect.gui import icon_utils, theme, version_marks
from streamselect.gui.details_actions import ChannelActionState
from streamselect.gui.details_versions import ChannelVersion, _VersionSection
from tests.library_builder import seed


def copy(cid, prefix, *, progress=0, percent=0, watched=False, **more):
    return ChannelVersion(channel_id=cid, name=cid, in_queue=False, detected_prefix=prefix, media_type="movie",
                          watch_progress=progress, watch_percent=percent, watch_completed=watched, **more)


@pytest.fixture
def section(qtbot, tmp_path):
    config = Config(config_dir=tmp_path)
    config.details_pane_open_copy_buckets = []
    s = _VersionSection(config)
    qtbot.addWidget(s)
    s.resize(401, 300)
    yield s
    # Redrawn rows are deleted at the next turn of the event loop, which a test never reaches.
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def chips(section):
    return section._body.findChildren(QPushButton)


def chip(section, cid):
    return next(c for c in chips(section) if c.property("cv_cid") == cid)


def roles(button):
    """The icons a chip ends with, in order."""
    lay = button.layout()
    found = [icon_utils.label_role(lay.itemAt(i).widget()) for i in range(lay.count())] if lay else []
    return [r for r in found if r]


def role(button):
    """A chip's one icon, or None."""
    assert len(roles(button)) < 2
    return next(iter(roles(button)), None)


def words(button):
    return button.text() or button.accessibleName()


def count_pixels(button, token):
    image, want = button.grab().toImage(), QColor(getattr(theme, token)).name()
    return sum(image.pixelColor(x, y).name() == want for x in range(image.width()) for y in range(image.height()))


def test_a_started_version_ends_with_a_pie_and_an_untouched_one_does_not(section):
    section.load([copy("fr", "FR", progress=5537, percent=82), copy("pl", "PL")], {}, copy("nl", "NL"))
    section.show()
    assert role(chip(section, "fr")) == "partial_watched_q3" and role(chip(section, "pl")) is None
    assert chip(section, "fr").toolTip().startswith("Can be resumed from 92:17, 82% in\n")
    assert count_pixels(chip(section, "fr"), "COLOR_PLAYBACK_IN_PROGRESS") > 10
    assert count_pixels(chip(section, "pl"), "COLOR_PLAYBACK_IN_PROGRESS") == 0
    assert words(chip(section, "fr")) == "France (FR)"             # the icon alone, no number


def test_the_mark_comes_after_a_quality_badge_and_fits_inside_the_button(section):
    section.load([copy("fr", "FR", progress=600, percent=40, detected_quality="4K")], {}, copy("nl", "NL"))
    section.show()
    button = chip(section, "fr")
    mark = button.layout().itemAt(button.layout().count() - 1).widget()
    assert role(button) == "partial_watched"
    assert mark.pixmap().height() > 0 and button.rect().contains(mark.geometry())
    assert mark.x() > button.layout().itemAt(1).widget().geometry().right()


def test_a_place_too_early_for_other_lists_still_gets_the_smallest_pie(section):
    section.load([copy("es", "ES", progress=90)], {}, copy("nl", "NL"))
    assert role(chip(section, "es")) == "partial_watched_q1"
    assert chip(section, "es").toolTip().startswith("Can be resumed from 1:30\n")


def test_a_watched_version_gets_a_green_tick_until_it_is_started_again(section):
    section.load([copy("fr", "FR", percent=100, watched=True),
                  copy("pl", "PL", progress=600, percent=12, watched=True)], {}, copy("nl", "NL"))
    section.show()
    assert role(chip(section, "fr")) == "watched" and chip(section, "fr").toolTip().startswith("Watched\n")
    assert count_pixels(chip(section, "fr"), "COLOR_OK") > 5
    assert role(chip(section, "pl")) == "partial_watched_q1"


def test_a_version_tucked_away_marks_the_button_it_is_behind(section):
    section.load([copy("a", "FR", is_filtered=True), copy("b", "FR", is_filtered=True, progress=60, percent=50)],
                 {}, copy("nl", "NL"))
    bucket = next(c for c in chips(section) if c.property("cv_bucket") == "filtered")
    assert role(bucket) == "partial_watched"
    section.load([copy("a", "FR"), copy("b", "FR", progress=60, percent=50)], {}, copy("nl", "NL"))
    merged = chip(section, "a")
    assert words(merged).endswith("×2") and role(merged) == "partial_watched"
    assert merged.toolTip().startswith("Among these:\nCan be resumed from 1:00, 50% in\n")


def test_a_region_button_shows_the_furthest_version_inside(section):
    many = [copy(f"v{i}", code) for i, code in enumerate(["FR", "DE", "ES", "IT", "PL"] * 5)]
    many[0].watch_progress, many[0].watch_percent = 60, 12
    many[5].watch_progress, many[5].watch_percent = 900, 70
    section.load(many, {}, copy("nl", "NL"))
    regions = {c.property("cv_region_code"): role(c) for c in chips(section) if c.property("cv_region_code")}
    assert regions["FR"] == "partial_watched_q3" and regions["DE"] is None


def test_a_version_on_an_expired_source_cannot_be_resumed(section):
    section.load([copy("x", "FR", is_inactive=True, progress=600, percent=50)], {}, copy("nl", "NL"))
    bucket = next(c for c in chips(section) if c.property("cv_bucket") == "offline")
    assert role(bucket) is None


def test_stopping_a_version_marks_it_while_the_page_is_open(section):
    versions = [copy("fr", "FR")]
    section.set_state(ChannelActionState("nl", media_type="movie", watch_progress=60, watch_percent=40))
    section.load(versions, {}, copy("nl", "NL"))
    current = next(c for c in chips(section) if words(c).startswith("Netherlands"))
    assert role(current) == "partial_watched"                      # read before the versions came
    section.set_state(ChannelActionState("fr", media_type="movie", watch_progress=600, watch_percent=80))
    assert role(chip(section, "fr")) == "partial_watched_q3"
    section.load(versions, {}, copy("nl", "NL"))                   # drawn again: still there
    assert role(chip(section, "fr")) == "partial_watched_q3"
    section.set_state(ChannelActionState("fr", media_type="movie", watch_percent=100, watch_completed=True))
    assert role(chip(section, "fr")) == "watched"


def test_the_versions_read_from_the_library_carry_their_place(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'library.db'}")
    db.create_tables()
    with seed(db) as lib:
        key = {"content_key": "film|movie|1964"}
        nl = lib.channel("NL - Film (1964)", **key).id
        fr = lib.channel("FR - Film (1964)", **key)
        lib.played(fr, at=datetime(2026, 12, 29), progress=5537)
    (row,) = Data(db).details.versions(nl, Config(config_dir=tmp_path))
    version = ChannelVersion(**row)
    assert (version.media_type, version.watch_progress) == ("movie", 5537)
    assert version_marks.can_resume(version)
    db.close()


def test_each_version_shows_its_own_marks_and_no_other_versions(section):
    section.load([copy("fr", "FR", is_favorite=True, user_rating=1, progress=60, percent=50),
                  copy("pl", "PL", user_rating=-1, is_rec_suppressed=True), copy("es", "ES")], {}, copy("nl", "NL"))
    fr = chip(section, "fr")
    assert roles(fr) == ["partial_watched", "favorite", "like"]
    assert fr.toolTip().startswith("Can be resumed from 1:00, 50% in\nIn Favorites\nYou liked this\n")
    assert roles(chip(section, "pl")) == ["dislike", "not_interested"] and roles(chip(section, "es")) == []
    current = next(c for c in chips(section) if words(c).startswith("Netherlands"))
    assert roles(current) == []


def test_queueing_the_open_version_marks_its_button(section):
    section.load([copy("fr", "FR")], {}, copy("nl", "NL"))
    section.set_state(ChannelActionState("nl", in_queue=True, is_favorite=True))
    current = next(c for c in chips(section) if words(c).startswith("Netherlands"))
    assert roles(current) == ["favorite", "watch_later_on"] and roles(chip(section, "fr")) == []


def test_every_mark_at_once_still_fits_the_pane(section):
    full = {"progress": 60, "percent": 50, "is_favorite": True, "user_rating": 1, "detected_quality": "SD",
            "measured": {"audio": ["French"], "height": 576, "source": "played"}}
    nl = copy("nl", "NL", **full)
    nl.in_queue = True
    section.load([copy("fr", "FR")], {}, nl)
    section.show()
    current = next(c for c in chips(section) if len(roles(c)) == 4)
    right = current.mapTo(section, current.rect().topRight()).x()
    assert right <= section.width() and section.minimumSizeHint().width() <= 401
