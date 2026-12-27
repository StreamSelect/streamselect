"""On Now by region, and hiding: one rule for On Now and Browse, and a way back from each."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtWidgets import QPushButton, QStackedWidget, QStyleOptionViewItem, QWidget

from streamselect.core.config import Config
from streamselect.core.database import Database, EpgProgramDB
from streamselect.core.epg_utils import now_utc
from streamselect.core.guide_shows import GuideChannel
from streamselect.core.guide_hidden import CHANNEL, REGION, SHOW, GuideHidden
from streamselect.data.layer import Data
from streamselect.gui import theme
from streamselect.gui.guide_rows import HEADER
from streamselect.gui.guide_rows import SHOW as SHOW_ROW
from tests.conftest import add_guide_channel, destroy_widget, make_on_now_host
from tests.library_builder import seed


def prog(cid, title):
    now = now_utc()
    return SimpleNamespace(channel_db_id=cid, title=title, start_time=now - timedelta(minutes=10),
                           stop_time=now + timedelta(minutes=50), description="", is_live=False)


@pytest.fixture
def host(qtbot):
    made = make_on_now_host()
    for cid, title, prefix in (("us1", "ONE", "US"), ("us2", "TWO", "US"), ("co", "TRES", "CO"),
                               ("ta", "FOUR", "TA"), ("fox", "FIVE", "FOX")):
        add_guide_channel(made, cid, title, prefix=prefix)
    made._render_on_now([prog("us1", "News"), prog("us2", "Quiz"), prog("us2", "Off Air"), prog("co", "Novela"),
                         prog("ta", "Film"), prog("fox", "Match")])
    made.resize(1000, 600)
    made.stack.resize(1000, 600)
    made.show()
    yield made
    destroy_widget(made)


def headings(host):
    return [r.label for r in host.on_now_list.rows if r.kind == HEADER]


def titles(host):
    return [r.title for r in host.on_now_list.rows if r.kind == SHOW_ROW]



# ── regions ─────────────────────────────────────────────────────────────────

def test_the_side_list_is_what_the_page_lists_with_other_last(host):
    assert headings(host) == ["Colombia", "Tamil", "United States", "Other"]
    assert [k[1] for k in host.region_picker.rows] == ["CO", "TA", "US", "OTHER"]
    assert list(host.region_picker.strip_buttons) == ["CO", "TA", "US", "OTHER"]
    assert host.region_picker.rows[("region", "US")].spec.count == 2


def test_a_region_is_found_by_name_or_code_and_a_click_opens_and_goes_to_it(host):
    host._collapse_regions(True)
    assert titles(host) == []
    host.region_picker.search.setText("unit")
    host.region_picker._on_search("unit")
    host._draw_regions()
    host.region_picker.nameClicked.emit(("region", "US"))
    assert titles(host) == ["News", "Quiz"], "opened, and only that one"
    assert host.region_picker._current == ("region", "US")


def test_expand_and_collapse_all_are_remembered_and_rest_while_searching(host):
    host.collapse_all_btn.click()
    assert titles(host) == [] and len(headings(host)) == 4
    assert set(host.config.epg_filter_state["on_now_group_collapsed"].values()) == {True}
    host.expand_all_btn.click()
    assert len(titles(host)) == 5
    host.on_now_search.setText("quiz")
    host._on_now_searched()
    assert titles(host) == ["Quiz"] and not host.collapse_all_btn.isEnabled()


def test_editing_unticks_a_region_and_lists_it_still(host, qtbot):
    picker = host.region_picker
    picker.edit_button.click()
    picker.rows[("region", "TA")].box.click()
    qtbot.waitUntil(lambda: "Tamil" not in headings(host))
    assert host.config.epg_hidden_prefixes == ["TA"]
    assert picker.rows[("region", "TA")].box.checkState() == Qt.CheckState.Unchecked
    picker.none_button.click()
    qtbot.waitUntil(lambda: headings(host) == [])
    assert "Show hidden" in host.on_now_stats.text()
    picker.all_button.click()
    qtbot.waitUntil(lambda: len(headings(host)) == 4)
    picker.edit_button.click()
    assert all(row.box is None for row in picker.rows.values())


def test_the_page_can_get_narrow_enough_for_the_side_list_to_collapse_itself(host):
    from streamselect.gui.epg_regions_mixin import NARROW_PX
    host.config.epg_hidden_titles = ["news"]
    host._hidden_changed()
    host.stack.layout().activate()
    assert not host.on_now_hidden_check.isHidden()
    assert host.stack.widget(0).minimumSizeHint().width() < NARROW_PX


def test_strip_codes_fit_their_buttons(host):
    host.region_picker._set_collapsed(True)
    assert host.config.epg_filter_state["on_now_regions_collapsed"] is True
    for button in host.region_picker.strip_buttons.values():
        assert all(label.sizeHint().width() <= button.width() for label in button.findChildren(type(button.number)))


def test_a_country_with_two_codes_is_one_region(host):
    for cid, code in (("f1", "FI"), ("f2", "FIN"), ("p1", "PT"), ("p2", "POR"), ("s1", "SWE"), ("s2", "SE")):
        add_guide_channel(host, cid, cid, prefix=code)
    host._render_on_now([prog(c, "Show " + c) for c in ("f1", "f2", "p1", "p2", "s1", "s2")])
    assert headings(host) == ["Finland", "Portugal", "Sweden"]
    assert [k[1] for k in host.region_picker.rows] == ["FI", "PT", "SE"]


# ── order and quality ───────────────────────────────────────────────────────

def test_a_regions_shows_are_ordered_as_asked_with_what_you_watch_for_first(host):
    def at(cid, title, began, left):
        p, now = prog(cid, title), now_utc()
        p.start_time, p.stop_time = now - timedelta(minutes=began), now + timedelta(minutes=left)
        return p
    host._render_on_now([at("us1", "Alpha", 50, 30), at("us2", "Beta", 5, 60), at("us1", "Gamma", 20, 10)])
    combo = host.on_now_sort_combo
    seen = {}
    for name in ("ending", "started", "name"):
        combo.setCurrentIndex(combo.findData(name))
        seen[name] = titles(host)
        assert host.config.epg_filter_state["on_now_sort"] == name
    assert seen == {"ending": ["Gamma", "Alpha", "Beta"], "started": ["Beta", "Gamma", "Alpha"],
                    "name": ["Alpha", "Beta", "Gamma"]}


def test_the_quality_filter_keeps_the_channels_with_that_picture(host):
    add_guide_channel(host, "us1", "ONE", prefix="US", quality="FHD")
    host._render_on_now([prog("us1", "News"), prog("us2", "News"), prog("us2", "Quiz")])
    drop = host.on_now_quality_dropdown
    assert drop.groups == {"FHD": 1, "Not stated": 2}
    drop.on_checkbox_changed("Not stated", 0)
    assert titles(host) == ["News"]
    assert host.on_now_list.rows[1].airing.others == 0, "only its FHD channel"
    assert host.config.epg_filter_state["on_now_quality_filter"] == ["FHD"]


def test_most_watched_channels_first_and_the_regions_order_can_be_changed(host):
    """The channels you play most lead their region; the regions go by plays or A–Z."""
    for cid, plays in (("us1", 2), ("us2", 9)):
        host._guide_channels[cid] = GuideChannel(cid, cid, play_count=plays)
    host._render_on_now([prog("us1", "Alpha"), prog("us2", "Beta"), prog("co", "Novela"), prog("ta", "Film")],
                        {"US": 11, "TA": 3})
    assert headings(host) == ["United States", "Tamil", "Colombia"]
    combo = host.on_now_sort_combo
    combo.setCurrentIndex(combo.findData("watched"))
    assert titles(host)[:2] == ["Beta", "Alpha"]
    button = host.region_rank_btn
    assert button.text() == "Regions: most watched"
    button.click()
    assert headings(host) == ["Colombia", "Tamil", "United States"] and button.text() == "Regions: A–Z"
    assert host.config.epg_filter_state["on_now_regions_az"] is True
    button.click()
    assert headings(host)[0] == "United States"


def test_the_language_filter_and_live_only_narrow_on_now(host):
    host._on_now_languages = {"us1": {"English", "Spanish"}, "co": {"Spanish"}}
    host._render_on_now([prog("us1", "Live: Match"), prog("us2", "Quiz"), prog("co", "Novela")])
    drop = host.on_now_language_dropdown
    assert drop.groups == {"English": 1, "Spanish": 2, "Not stated": 1}
    drop.on_checkbox_changed("English", 0)
    drop.on_checkbox_changed("Not stated", 0)
    assert sorted(titles(host)) == ["Live: Match", "Novela"]
    assert host.config.epg_filter_state["on_now_language_filter"] == ["Spanish"]
    host.on_now_live_chip.click()
    assert titles(host) == ["Live: Match"] and host.config.epg_filter_state["on_now_live_only"] is True
    host._render_on_now([prog("co", "Novela")])
    assert host.on_now_stats.text() == "Nothing on now matches"


def test_the_filters_wrap_instead_of_being_cut_off_when_the_page_is_narrow(host, qtbot):
    controls = [host.on_now_search, host.on_now_type_dropdown, host.on_now_quality_dropdown,
                host.on_now_language_dropdown, host.on_now_live_chip, host.on_now_sort_combo]
    host.stack.resize(800, 600)
    qtbot.waitUntil(lambda: len({c.y() for c in controls}) > 1)
    assert all(c.geometry().right() <= c.parent().width() for c in controls)
    assert max(c.geometry().bottom() for c in controls) <= controls[0].parent().height()
    assert host.on_now_list.mapTo(host, host.on_now_list.rect().topLeft()).y() >= controls[0].parent().mapTo(
        host, controls[0].parent().rect().bottomLeft()).y()


# ── hiding ──────────────────────────────────────────────────────────────────

def test_every_kind_of_hiding_leaves_and_show_hidden_brings_all_of_it_back(host):
    host.config.epg_hidden_titles = ["news"]
    host.config.epg_hidden_channels = ["fox"]
    host.config.epg_hidden_prefixes = ["TA"]
    host._hidden_changed()
    assert titles(host) == ["Novela", "Quiz"]
    assert host.on_now_hidden_check.text() == "Show hidden (3)"

    host.on_now_hidden_check.setChecked(True)
    rows = {r.title: r for r in host.on_now_list.rows if r.kind == SHOW_ROW}
    assert {t: r.hidden for t, r in rows.items()} == {
        "Novela": (), "Quiz": (), "News": (SHOW,), "Match": (CHANNEL,), "Film": (REGION,)}
    for title in ("News", "Match", "Film"):
        host._on_now_hide(rows[title])
    assert not (host.config.epg_hidden_titles or host.config.epg_hidden_channels or host.config.epg_hidden_prefixes)
    assert host.on_now_hidden_check.isHidden(), "nothing is hidden now, so there is nothing to show"


def test_placeholders_are_never_listed_and_the_line_that_says_so_opens_their_setting(host):
    assert host.on_now_hidden_check.isHidden(), "you hid nothing: no tick box"
    assert host.placeholders_btn.text() == "1 placeholder like “Off Air” left out"
    host.config.epg_hidden_titles = ["news"]
    host._hidden_changed()
    host.on_now_hidden_check.setChecked(True)
    assert not host.on_now_hidden_check.isHidden() and "Off Air" not in titles(host)
    window = MagicMock()
    host._host = lambda: window
    host.placeholders_btn.click()
    window.open_settings.assert_called_once_with("Metadata", "Hide titles containing")
    host.config.epg_filler_patterns = []
    host._redraw_guide()
    assert "Off Air" in titles(host) and host.placeholders_btn.isHidden()


def test_a_hidden_row_is_dim_and_shows_its_way_back_without_pointing(host, monkeypatch):
    host.config.epg_hidden_titles = ["News"]
    host.on_now_hidden_check.setChecked(True)
    view, delegate = host.on_now_list, host.on_now_list.rows_delegate
    text, icons = {}, {}
    monkeypatch.setattr(delegate, "_draw_text", lambda p, rect, t, colour, *_a: text.update({t: colour}))
    monkeypatch.setattr(delegate, "_icon", lambda p, area, role, colour: icons.update({role: area}))
    surface = QPixmap(view.size())
    painter = QPainter(surface)
    for i, row in enumerate(view.rows):
        if row.title in ("News", "Quiz"):
            option = QStyleOptionViewItem()
            option.initFrom(view)
            option.state &= ~option.state.State_MouseOver
            index = view.model().index(i)
            option.rect = view.visualRect(index)
            delegate.paint(painter, option, index)
    painter.end()
    assert text["News"] == theme.COLOR_MUTED != text["Quiz"]
    assert list(icons) == ["unhide"] and icons["unhide"].width() > 0
    row = next(r for r in view.rows if r.title == "News")
    assert "You hid this show" in view.tip(row, "hide")


def test_a_phrase_hides_whole_words_only():
    """"TBA" once hid every football show."""
    rules = GuideHidden.of(Config())
    for title in ("Live: NFL Football", "NBA Basketball", "Outback Adventures"):
        assert not rules.placeholder(title)
    for title in ("TBA", "Channel OFF AIR", "Sign Off"):
        assert rules.placeholder(title)


def test_a_show_hidden_under_one_spelling_is_hidden_under_the_guides_marks():
    rules = GuideHidden(shows=frozenset({"quiz"}))
    assert rules.why("Live: Quiz ᴺᵉʷ", "c", "", "US") == (SHOW,)
    assert GuideHidden(mine={"c": "MINE"}, regions=frozenset({"US"})).why("Quiz", "c", "", "US") == ()


@pytest.fixture
def library(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'guide.db'}")
    db.create_tables()
    ids, now = {}, now_utc()
    with seed(db) as lib:
        for name, prefix in (("A", "US"), ("B", "CO")):
            channel = lib.channel(name, media_type="live")
            channel.detected_prefix = prefix
            ids[name] = channel.id
        for n in range(60):
            for name in ids:
                lib.session.add(EpgProgramDB(
                    provider_id="p", channel_epg_id=name, channel_db_id=ids[name],
                    title="Quiz" if n % 10 == 9 else "News", start_time=now + timedelta(minutes=n),
                    stop_time=now + timedelta(minutes=n + 1)))
    return db, ids


def test_browse_pages_past_what_is_hidden_without_a_gap_or_a_repeat(library):
    db, ids = library
    hiding = GuideHidden(shows=frozenset({"news"}), regions=frozenset({"CO"}))
    query = {"anchor": None, "search": "", "limit": 4, "max_age": None}
    seen, cursor, exhausted, pages = [], None, False, 0
    while not exhausted:
        page = Data(db).guide.browse_page(["p"], hidden_by_you=hiding, after=cursor, first_page=not pages, **query)
        seen += page["programs"]
        cursor, exhausted, pages = page["cursor"], page["exhausted"], pages + 1
        assert page["programs"] or exhausted, "a page is never empty while more follows"
    assert len(seen) == 6 == len({p.id for p in seen})
    assert {(p.title, p.channel_db_id) for p in seen} == {("Quiz", ids["A"])}
    everything = Data(db).guide.browse_page(["p"], hidden_by_you=GuideHidden(), after=None, first_page=True, **query)
    assert len(everything["programs"]) == 4


# ── the channels you removed ────────────────────────────────────────────────

def test_a_removed_channel_is_brought_back_on_my_channels(qtbot, library):
    from streamselect.gui.epg_channels_mixin import _EpgChannelsMixin

    class _Host(_EpgChannelsMixin, QWidget):
        _emit_channel_selected = _play_channel = MagicMock()
        _filtered_provider_ids = lambda self: ["p"]  # noqa: E731

    db, ids = library
    host = _Host()
    host.db, host.config, host._executor = db, Config(), MagicMock()
    host.stack = QStackedWidget(host)
    host._init_channel_maps()
    host._build_channels_tab()
    host.config.guide_channels_removed = [ids["A"]]
    host._show_removed()
    host.removed_btn.click()
    assert host.removed_btn.text() == "1 removed"
    back = next(b for b in host._removed_host.findChildren(QPushButton) if b.text() == "Bring back")
    back.click()
    assert host.config.guide_channels_removed == [] and host.removed_btn.isHidden()
    host._executor.submit.assert_called()
    destroy_widget(host)


def test_a_channels_languages_come_from_its_tags(library):
    from streamselect.core.repositories import RepositoryFactory
    db, ids = library
    with db.session_scope() as s:
        RepositoryFactory(s).tags.set_content_tags(ids["A"], [("language", "English", "name_parse"), ("genre", "News", "genre")])
    page = Data(db).guide.on_now_page(["p"], excluded_content_types=set(), exclusion_set=set())
    assert page["languages"] == {ids["A"]: {"English"}}
