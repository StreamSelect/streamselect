"""The Guide's What's On tab, on the real view over a real database: on now, Later, a
search and the guide all list the channels the same filters leave."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import QPoint, Qt

from streamselect.core.config import Config
from streamselect.core.database import Database, EpgProgramDB
from streamselect.core.epg_utils import later_times, now_utc
from streamselect.core.guide_cuts import cuts_around
from streamselect.core.guide_shows import WholeWords, places, EXACT, IN_ABOUT, IN_TITLE, NO_MATCH, match_of, GuideChannel, by_start, half_hour_of, said_where
from streamselect.core.region_codes import language_family
from streamselect.data.layer import Data
from streamselect.gui import theme
from streamselect.gui.epg_view import WHATS_ON, EpgView
from streamselect.gui.guide_rows import END, HEADER, SHOW
from streamselect.gui.guide_timeline import NAME_W, Block, GuideTimeline, TimelineGroup, TimelineRow
from tests.library_builder import seed

HOURS = 40


@pytest.fixture
def library(tmp_path):
    """Four channels with a programme an hour, one of them on a source that is off."""
    db = Database(f"sqlite:///{tmp_path / 'guide.db'}")
    db.create_tables()
    ids, now = {}, now_utc()
    with seed(db) as lib:
        lib.source("off", active=False)
        for name, prefix, source in (("ONE", "US", "p"), ("TWO", "US", "p"), ("TURK", "TR", "p"), ("GONE", "US", "off")):
            channel = lib.channel(name, media_type="live", source=source)
            channel.detected_prefix = prefix
            ids[name] = channel.id
            for hour in range(HOURS):
                began = now + timedelta(hours=hour, minutes=-20)
                title = "Hockey" if name == "TWO" and hour in (0, 30) else f"{name} {hour}"
                lib.session.add(EpgProgramDB(
                    provider_id="p", channel_epg_id=name, channel_db_id=channel.id, title=title,
                    description="With curling" if name == "ONE" and hour == 5 else "",
                    start_time=began, stop_time=began + timedelta(hours=1)))
    return db, ids


@pytest.fixture
def view(qtbot, library, tmp_path, monkeypatch):
    db, _ids = library
    config = Config(config_dir=tmp_path)
    config.global_filter_excluded_prefixes = ["TR"]
    config.global_filter_paused = False
    config.epg_filter_state = {"tab": "Browse"}           # the tab an older version remembered
    monkeypatch.setattr(EpgView, "_load_provider_ids", lambda self: setattr(self, "_provider_ids", ["p"]))
    monkeypatch.setattr(EpgView, "_recording_progress_rows", lambda self: [])
    made = EpgView(config, db, MagicMock())
    qtbot.addWidget(made)
    made.resize(1100, 640)
    made.show()
    made.on_activate()
    qtbot.waitUntil(lambda: made._on_now_groups != [])
    yield made
    made.on_deactivate()


def titles(view):
    return [r.title for r in view.on_now_list.rows if r.kind == SHOW]


def headings(view):
    return [r.label for r in view.on_now_list.rows if r.kind == HEADER]


def read_all(view, qtbot):
    """Scroll until there is nothing more to read."""
    def at_the_end():
        view.on_now_list.scrollToBottom()
        return view._reading.next is None and not view._reading.loading
    qtbot.waitUntil(at_the_end)


def test_a_remembered_browse_opens_whats_on_with_the_exclusions_applied(view):
    assert view.tab_bar.currentIndex() == WHATS_ON
    assert headings(view) == ["United States"] and titles(view) == ["Hockey", "ONE 0"]
    assert view.on_now_stats.text() == "2 shows on 2 channels now"


def test_the_end_of_on_now_leads_to_later(view, qtbot):
    end = view.on_now_list.rows[-1]
    assert end.kind == END and "See what's on later" in end.label
    index = view.on_now_list.model().index(len(view.on_now_list.rows) - 1)
    qtbot.mouseClick(view.on_now_list.viewport(), Qt.MouseButton.LeftButton, pos=view.on_now_list.visualRect(index).center())
    assert view.later_chip.isChecked() and view.later_combo.isVisible()


def test_later_lists_every_later_programme_once_and_nothing_excluded(view, qtbot):
    view.later_chip.click()
    read_all(view, qtbot)
    first = view._later_from
    listed = titles(view)
    assert len(listed) == len(set(listed)) + listed.count("Hockey") - 1, "no page repeats another"
    expected = 2 * sum(1 for h in range(HOURS) if view._read_at.replace(microsecond=0) + timedelta(hours=h, minutes=-20) >= first)
    assert abs(len(listed) - expected) <= 2 and len(listed) >= 2 * (HOURS - 2)
    assert not any(t.startswith(("TURK", "GONE")) for t in listed), "Browse listed what Global Exclusions leave out"
    starts = [r.airing.start for r in view.on_now_list.rows if r.kind == SHOW]
    assert [half_hour_of(s) for s in starts] == sorted(half_hour_of(s) for s in starts)
    assert view.on_now_list.rows[-1].label == "That's the end of the guide"
    view.on_now_chip.click()
    assert titles(view) == ["Hockey", "ONE 0"]


def test_a_search_lists_on_now_then_later_and_clearing_it_goes_back(view, qtbot):
    view.on_now_search.setText("hockey")
    qtbot.waitUntil(lambda: view._reading is not None and view._reading.words == "hockey")
    read_all(view, qtbot)
    assert titles(view) == ["Hockey", "Hockey"] and headings(view)[0].casefold() == "on now"
    assert view.on_now_stats.text() == "2 showings of “hockey”"

    view.on_now_search.setText("curling")
    qtbot.waitUntil(lambda: view._reading.words == "curling")
    read_all(view, qtbot)
    assert titles(view) == ["ONE 5"], "a description counts"
    row = next(i for i, r in enumerate(view.on_now_list.rows) if r.kind == SHOW)
    index = view.on_now_list.model().index(row)
    assert view.on_now_list.rows_delegate._meta_text(view.on_now_list.rows[row], index).endswith("“With curling”")

    view.on_now_search.setText("")
    qtbot.waitUntil(lambda: titles(view) == ["Hockey", "ONE 0"])


def search(view, qtbot, words):
    view.on_now_search.setText(words)
    qtbot.waitUntil(lambda: words in view.on_now_stats.text() and view._reading.words == words)
    read_all(view, qtbot)


def test_the_guide_can_be_searched_by_channel_or_by_show(view, qtbot):
    def channels():
        return [row.channel.title for _top, row in view.all_channels.placed]

    def found():
        return [b.title for _top, row in view.all_channels.placed for b in row.blocks if b.says(view.all_channels.words)]
    view.guide_chip.click()
    qtbot.waitUntil(lambda: len(view._guide_blocks) == 2)
    for words, left in (("two", ["TWO"]), ("hockey", ["TWO"]), ("united sta", ["ONE", "TWO"])):
        view.on_now_search.setText(words)
        qtbot.waitUntil(lambda: words in view.on_now_stats.text())
        assert channels() == left and view.whats_on_views.currentIndex() == 1
        assert all(row.named for _top, row in view.all_channels.placed) is (words != "hockey")
    view.on_now_search.setText("curling")
    qtbot.waitUntil(lambda: "curling" in view.on_now_stats.text())
    assert channels() == ["ONE"] and found() == ["ONE 5"], "the whole guide is searched"
    assert not view.on_now_chip.isChecked() and not view.later_chip.isChecked()
    view.on_now_chip.click()
    assert channels() == [] and view.guide_empty.isVisible()
    assert view.guide_empty.text() == "Nothing matches “curling” on now. See later matches"
    view.guide_empty.click()
    qtbot.waitUntil(lambda: channels() == ["ONE"])
    assert view.later_chip.isChecked() and not view.guide_empty.isVisible()
    view.later_chip.click()
    qtbot.waitUntil(lambda: channels() == ["ONE"] and view.on_now_stats.text().endswith("now or later"))
    top, row = view.all_channels.placed[0]
    box = view.all_channels.block_rect(top, next(b for b in row.blocks if b.title == "ONE 5"))
    assert NAME_W <= box.left() < view.all_channels.width(), "the guide went to it"
    assert "“With curling”" in view.all_channels.tip(box.center()), "and says why"
    view.on_now_search.setText("hockey")
    qtbot.waitUntil(lambda: "hockey" in view.on_now_stats.text())
    assert view.all_channels.bar.value() == 0, "what is on now is back in view"
    view.on_now_search.setText("curling")
    qtbot.waitUntil(lambda: "curling" in view.on_now_stats.text())

    view.list_chip.click()
    read_all(view, qtbot)
    assert view._words == "curling" and titles(view) == ["ONE 5"], "the same search, as a list"
    view.guide_chip.click()
    assert channels() == ["ONE"]
    view.on_now_search.clear()
    assert channels() == ["ONE", "TWO"]


def test_a_search_can_be_for_whole_words_only(view, qtbot):
    assert not view.how_found.isVisible(), "nothing is searched for"
    left = view.list_chip.mapTo(view, QPoint(0, 0))
    search(view, qtbot, "ne 5")                       # in "ONE 5", but no word of it
    assert view.how_found.isVisible() and view.all_chip.isChecked() and not view.word_chip.isChecked()
    assert view.list_chip.mapTo(view, QPoint(0, 0)) == left, "the other controls stay where they are"
    assert titles(view) == ["ONE 5"]
    view.word_chip.click()
    read_all(view, qtbot)
    assert titles(view) == [] and view.word_chip.isChecked() and not view.all_chip.isChecked()
    view.on_now_search.setText("one 5")
    qtbot.waitUntil(lambda: "one 5" in view.on_now_stats.text())
    read_all(view, qtbot)
    assert titles(view) == ["ONE 5"]
    view.on_now_search.setText("curl")                # "With curling", in a description
    qtbot.waitUntil(lambda: "curl" in view.on_now_stats.text())
    read_all(view, qtbot)
    assert titles(view) == []

    view.guide_chip.click()
    qtbot.waitUntil(lambda: view._reading.matching is not None)
    assert view.all_channels.placed == [], "the guide searches the same way"
    view.all_chip.click()
    qtbot.waitUntil(lambda: [r.channel.title for _t, r in view.all_channels.placed] == ["ONE"])
    view.word_chip.click()
    assert view.config.epg_filter_state["whats_on_whole_words"] is True, "and it is remembered"
    view.on_now_search.clear()
    assert not view.how_found.isVisible()


def test_whole_words_are_not_the_same_search():
    news = WholeWords("news")
    assert news != "news" and "news" != news and news == WholeWords("news") and f"{news}" == "news"
    assert places("News, 10news and news", "news") == [0, 8, 17] and places("News, 10news and news", news) == [0, 17]
    assert match_of("10News", "", news) == NO_MATCH and match_of("BBC News", "", news) == IN_TITLE
    assert match_of("10News", "The news", news) == IN_ABOUT and said_where("10News", "The news", news) == "The news"


def test_what_a_search_found_stands_out_and_the_rest_is_an_outline(view, qtbot, monkeypatch):
    guide = view.all_channels
    view.guide_chip.click()
    qtbot.waitUntil(lambda: len(view._guide_blocks) == 2)

    def drawn():
        """What is written on the rows, and the colour inside the box of what is on now."""
        written = []
        with monkeypatch.context() as patched:
            patched.setattr(guide._cells, "_draw_text", lambda _p, _r, text, *_a: written.append(text))
            image = guide.grab().toImage()
        top, row = next((t, r) for t, r in guide.placed if r.channel.title == "TWO")
        box = guide.block_rect(top, next(b for b in row.blocks if b.title == "Hockey"))
        return written, image.pixelColor(box.right() - 5, box.bottom() - 4)
    before, plain = drawn()
    assert {"Hockey", "TWO 1", "ONE 0"} <= set(before)
    view.on_now_search.setText("hockey")
    qtbot.waitUntil(lambda: "hockey" in view.on_now_stats.text())
    after, lit = drawn()
    assert "Hockey" in after and "TWO" in after and "TWO 1" not in after
    assert lit.red() - lit.blue() > plain.red() - plain.blue() + 20
    view.on_now_search.setText("two")
    qtbot.waitUntil(lambda: "“two”" in view.on_now_stats.text())
    assert {"Hockey", "TWO 1"} <= set(drawn()[0]), "the channel is what was found: all it shows is there"


def test_hours_without_a_match_are_left_out_with_a_break_in_their_place(view, qtbot):
    guide = view.all_channels
    view.guide_chip.click()
    qtbot.waitUntil(lambda: len(view._guide_blocks) == 2)
    full = guide._hours_width()
    view.on_now_search.setText("hockey")                  # on now, and 30 hours later
    qtbot.waitUntil(lambda: "hockey" in view.on_now_stats.text())
    top, row = guide.placed[0]
    first, second = (guide.block_rect(top, b) for b in row.blocks if b.title == "Hockey")
    (area, start, stop), = guide.cut_rects()
    assert first.right() < area.left() < area.right() < second.left() + 40, "the break is between them"
    assert guide._hours_width() < full / 5, "the hours between take no room"
    assert area.width() >= 20 and stop - start > timedelta(hours=26)
    assert all(first.width() >= 60 for first in (first, second)), "still to scale"
    assert guide.tip(QPoint(area.center().x(), top + 5)).startswith("No matches from ")
    between = [b for b in row.blocks if b.start >= start and b.stop <= stop]
    assert len(between) > 20 and all(guide.block_rect(top, b).width() < 4 for b in between)
    view.on_now_search.setText("two")
    qtbot.waitUntil(lambda: "“two”" in view.on_now_stats.text())
    assert guide.cuts == () and guide._hours_width() == full, "a whole channel was found: all its hours count"
    view.on_now_search.clear()
    assert guide.cuts == () and guide._hours_width() == full


def test_the_better_the_match_the_stronger_it_is_painted(qtbot):
    now = datetime(2026, 12, 27, 2)
    guide = GuideTimeline(timedelta(0), timedelta(hours=2), clock=lambda: now)
    qtbot.addWidget(guide)
    guide.setPalette(theme.qt_palette())      # the app's own: a bare widget is light on macOS
    guide.resize(1400, 200)
    shows = [("Hook", ""), ("Hooked on Utah", ""), ("P-Valley", "Off the hook"), ("News", "")]
    blocks = tuple(Block(title, now + timedelta(minutes=30 * n), now + timedelta(minutes=30 * n + 30), about=about)
                   for n, (title, about) in enumerate(shows))
    guide.set_groups([TimelineGroup("All", (TimelineRow(GuideChannel("c", "ONE"), blocks),))], "hook")
    top, image = guide.placed[0][0], guide.grab().toImage()

    def gold(x, y):
        colour = image.pixelColor(x, y)
        return min(colour.red(), colour.green()) - colour.blue()
    boxes = [guide.block_rect(top, b) for b in blocks]
    exact, partly, about, nothing = (gold(box.right() - 6, box.bottom() - 4) for box in boxes)
    assert exact > partly + 20 and partly > about + 20 and about < nothing + 10, "how solid the box is"
    solid, tint = (image.pixelColor(box.right() - 6, box.bottom() - 4).lightness() for box in boxes[:2])
    assert solid > tint + 60, "and how bright"
    edges = [max(gold(box.center().x(), box.bottom() + d) for d in (0, 1)) for box in boxes]
    assert edges[2] > edges[3] + 30, "a match in the description has a gold outline"


def test_how_well_a_search_fits():
    assert [match_of(title, "Captain Hook", "hook") for title in
            ("Hook", "Live: HOOK", "Hook (1991)", "Hooked on Utah", "News")] == [EXACT] * 3 + [IN_TITLE, IN_ABOUT]
    assert match_of("News", "", "hook") == match_of("Hook", "", "") == NO_MATCH


def test_what_is_cut_and_what_is_not():
    def at(hour, minute=0):
        return datetime(2026, 12, 27) + timedelta(hours=hour, minutes=minute)
    assert cuts_around([(at(5, 10), at(6, 5)), (at(7), at(8)), (at(20), at(21))], at(0), at(30)) == (
        (at(0), at(5)), (at(8), at(20)), (at(21), at(30)))
    assert cuts_around([(at(0), at(30))], at(1), at(24)) == ()
    assert cuts_around([], at(0), at(9)) == ()


def test_a_search_can_be_of_what_is_on_now_or_of_later_alone(view, qtbot):
    def lit():
        return view.on_now_chip.isChecked(), view.later_chip.isChecked()

    def starts():
        return [r.airing.start for r in view.on_now_list.rows if r.kind == SHOW]
    search(view, qtbot, "hockey")
    assert lit() == (False, False) and len(titles(view)) == 2
    view.on_now_chip.click()
    assert lit() == (True, False) and view._words == "hockey"
    assert len(titles(view)) == 1 and starts()[0] <= now_utc()
    assert view.on_now_stats.text() == "1 showing of “hockey” on now"
    view.on_now_search.setText("curling")
    qtbot.waitUntil(lambda: view._reading.words == "curling")
    assert titles(view) == [] and lit() == (True, False), "new words are looked for in the same place"
    assert view.on_now_list.rows[-1].label == "Nothing matches “curling” on now. See later matches"
    view._on_now_toggled(view.on_now_list.rows[-1])
    read_all(view, qtbot)
    assert titles(view) == ["ONE 5"] and lit() == (False, True) and view.later_combo.isVisible()

    search(view, qtbot, "hockey")
    assert len(titles(view)) == 1 and starts()[0] > now_utc(), "without the one on now"
    qtbot.waitUntil(lambda: view._reading.matching is not None)
    view.later_combo.setCurrentIndex(view.later_combo.count() - 1)
    read_all(view, qtbot)
    assert all(s >= view._start for s in starts())
    view.later_chip.click()
    read_all(view, qtbot)
    assert lit() == (False, False) and len(titles(view)) == 2, "a second click is any time again"
    view.on_now_chip.click()
    view.on_now_search.clear()
    assert lit() == (True, False) and titles(view) == ["Hockey", "ONE 0"]
    search(view, qtbot, "hockey")
    assert lit() == (False, False), "the next search starts at any time"


def test_the_letters_that_matched_are_marked_where_they_are(view, qtbot, monkeypatch):
    """In the title, the channel or the quoted description, under the letters themselves."""
    delegate = view.on_now_list.rows_delegate

    def marks():
        drawn, painter = [], MagicMock()
        painter.fillRect.side_effect = lambda area, colour: drawn.append((area, colour.alpha()))
        i = next(i for i, r in enumerate(view.on_now_list.rows) if r.kind == SHOW)
        row, index = view.on_now_list.rows[i], view.on_now_list.model().index(i)
        box = delegate.box(view.on_now_list.visualRect(index), index, view.on_now_list.font())
        title, meta = delegate._title_font(view.on_now_list.font()), delegate._meta_font(view.on_now_list.font())
        monkeypatch.setattr(delegate, "_draw_text", lambda *a: None)
        delegate._elided(painter, box.title, row.title, "", title, row.words)
        in_title = len(drawn)
        delegate._elided(painter, box.meta, delegate._meta_text(row, index), "", meta, row.words, but=delegate._when(row))
        monkeypatch.undo()
        assert all(alpha > 0 and area.width() > 5 for area, alpha in drawn)
        return in_title, len(drawn) - in_title, drawn, box

    search(view, qtbot, "ock")
    in_title, in_meta, drawn, box = marks()
    assert (in_title, in_meta) == (1, 0)
    assert box.title.left() < drawn[0][0].left() < drawn[0][0].right() < box.title.right(), "past the H"
    search(view, qtbot, "curling")
    assert marks()[:2] == (0, 1)
    search(view, qtbot, "united sta")                     # neither the show nor the channel says it
    assert marks()[:2] == (0, 1)
    assert next(r for r in view.on_now_list.rows if r.kind == SHOW).region == "United States"


def test_title_matches_lead_their_half_hour_and_the_rest_say_what_matched():
    from types import SimpleNamespace
    at = datetime(2026, 12, 27, 5, 30)

    def show(title, about):
        return SimpleNamespace(channel_db_id=title, title=title, description=about, start_time=at,
                               stop_time=at + timedelta(hours=1))
    long = "One two three four five six swallows a fish hook at sea"
    groups = by_start([show("Baggage", long), show("Zoo", "The hook"), show("Hook", "Peter Pan's hook")], None,
                      lambda cid: GuideChannel(cid, cid), {}, lambda p: False, words="hook")
    shows = groups[0].shows
    assert [a.title for a in shows] == ["Hook", "Baggage", "Zoo"]
    assert [said_where(a.title, a.description, "hook") for a in shows] == ["", "…six swallows a fish hook at sea", "The hook"]
    assert said_where("Baggage", long, "") == ""


def test_what_an_older_search_brings_is_dropped(view, qtbot):
    view.on_now_search.setText("hockey")
    qtbot.waitUntil(lambda: view._reading is not None and view._reading.words == "hockey")
    old = view._reading
    view.on_now_search.setText("curling")
    qtbot.waitUntil(lambda: view._reading.words == "curling")
    read_all(view, qtbot)
    view._take_reading({"reading": old, "what": "page", "got": {"programs": list(view._on_now_programs), "next": None}})
    assert titles(view) == ["ONE 5"]


def test_the_guide_reads_only_the_rows_in_view(view, qtbot, library):
    db, _ids = library
    with seed(db) as lib:
        for n in range(80):
            channel = lib.channel(f"MANY {n:02}", media_type="live")
            channel.detected_prefix = "US"
            lib.session.add(EpgProgramDB(provider_id="p", channel_epg_id=f"m{n}", channel_db_id=channel.id, title=f"M{n}",
                                         start_time=now_utc() - timedelta(minutes=5), stop_time=now_utc() + timedelta(hours=1)))
    view._reload_on_now()
    qtbot.waitUntil(lambda: len(view._on_now_channels) == 82)
    view.guide_chip.click()
    assert view.on_now_stats.text() == "82 channels"
    qtbot.waitUntil(lambda: len(view._guide_blocks) > 5)
    qtbot.wait(100)
    assert len(view._guide_blocks) < 60
    bar = view.guide_scroll.verticalScrollBar()
    bar.setValue(bar.maximum())
    qtbot.waitUntil(lambda: any(row.channel.title == "TWO" and row.state == "ok"
                                for _top, row in view.all_channels.placed))


def test_the_headers_stand_over_their_columns_at_any_width(view, qtbot):
    view.config.channel_list_density = "compact"
    view.on_now_list.set_density("compact")
    view._draw_whats_on()
    assert view.column_heads.isVisible()
    for width in (1100, 760):
        view.resize(width, 640)
        qtbot.wait(50)
        rows = view.on_now_list
        i = next(i for i, r in enumerate(rows.rows) if r.kind == SHOW)
        index = rows.model().index(i)
        box = rows.rows_delegate.box(rows.visualRect(index), index, rows.font())
        for order, column in (("name", box.title), ("channel", box.meta)):
            head = view.column_heads.buttons[order]
            assert abs(head.x() - column.left()) <= 12, (width, order)
    view.column_heads.buttons["ending"].click()
    assert view.order_btn.text() == "Order: Ends soonest"
    view.config.channel_list_density = "comfy"
    view._draw_whats_on()
    assert not view.column_heads.isVisible(), "a taller row has no columns to head"


def test_pages_leave_no_gap_and_repeat_nothing(library):
    db, ids = library
    guide, start = Data(db).guide, half_hour_of(now_utc())
    end, seen, pages, at = start + timedelta(hours=HOURS), [], 0, start
    while at is not None:
        page = guide.later_page(["p"], {ids["ONE"], ids["TWO"]}, start=at, end=end, at_least=10)
        seen += [(p.channel_db_id, p.start_time) for p in page["programs"]]
        at, pages = page["next"], pages + 1
    assert pages > 1 and len(seen) == len(set(seen)) >= 2 * (HOURS - 1)


def test_the_times_later_offers(monkeypatch):
    monkeypatch.setattr("streamselect.core.epg_utils._local_tz", lambda: timezone.utc)
    now = datetime(2026, 12, 26, 21, 40)
    times = later_times(now + timedelta(days=3), now)
    assert times[:3] == [datetime(2026, 12, 26, 22, 0), datetime(2026, 12, 26, 23, 0), datetime(2026, 12, 27, 0, 0)]
    assert times == sorted(set(times)) and times[-1] == datetime(2026, 12, 29, 18, 0)
    assert later_times(None, now) == [datetime(2026, 12, 26, 22, 0)], "an empty guide still offers one"


def test_language_families():
    assert {language_family(n) for n in ("Spanish", "Spanish (Spain)", "Spanish (Mexico)", "Latin American Spanish")} == {"Spanish"}
    assert language_family("German") == "German"
