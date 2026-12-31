"""The guide as it is drawn: On Now's rows, a watch card, the channel timeline, and what
Sports and Library Breakdown took over from it."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, QRect, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QStyleOptionViewItem

from streamselect.core.epg_utils import now_utc
from streamselect.core.guide_shows import GuideChannel, by_country, watched_shows
from streamselect.gui import theme
from streamselect.gui.guide_rows import CHANNEL, HEADER, SHOW, build_rows
from streamselect.gui.guide_show_list import GuideShowList
from streamselect.gui.guide_timeline import NAME_W, GuideTimeline, TimelineGroup, TimelineRow, blocks_of
from streamselect.gui.watch_card import OPEN_WIDTH, WatchCard


def prog(cid, title, start=-10, length=60):
    at = now_utc() + timedelta(minutes=start)
    return SimpleNamespace(channel_db_id=cid, title=title, start_time=at, stop_time=at + timedelta(minutes=length),
                           description="", is_live=False)


CHANNELS = {
    "one": GuideChannel(id="one", title="ONE", name="US| ONE FHD", region="US", claimed="FHD", measured="HD",
                        height=720, frame_rate=60),
    "two": GuideChannel(id="two", title="TWO", name="US| TWO HD", region="US", claimed="HD"),
}


@pytest.fixture
def on_now(qtbot):
    view = GuideShowList()
    qtbot.addWidget(view)
    view.resize(900, 500)
    opened: set = set()

    def draw(collapsed=()):
        groups = by_country([prog("one", "Jeopardy!"), prog("two", "Jeopardy!"), prog("two", "News")],
                            lambda p: "US", CHANNELS.__getitem__, {}, lambda p: p.title == "Jeopardy!", {},
                            lambda c: "United States")
        view.set_rows(build_rows(groups, {"US": "United States"}, shut=set(collapsed), opened=opened, preferred={}))
    draw()
    view.show()
    view.draw, view.opened = draw, opened
    return view


def painted(view, i, monkeypatch, state=None) -> dict:
    """{text: (rect, colour)} the delegate drew for row *i*."""
    from PyQt6.QtGui import QPainter, QPixmap
    seen = {}
    delegate = view.rows_delegate
    monkeypatch.setattr(delegate, "_draw_text", lambda p, rect, text, colour, font, *a, **k: seen.update(
        {text: (rect, colour)}))
    monkeypatch.setattr(delegate, "_paint_cell", lambda p, rect, cell, font, *a, **k: seen.update(
        {cell.text: (rect, "")}))
    option = QStyleOptionViewItem()
    option.initFrom(view)
    index = view.model().index(i)
    option.rect = view.visualRect(index)
    surface = QPixmap(view.size())
    painter = QPainter(surface)
    delegate.paint(painter, option, index)
    painter.end()
    return seen


def test_a_show_is_one_row_with_its_other_channels_counted(on_now, monkeypatch):
    assert [r.kind for r in on_now.rows] == [HEADER, SHOW, SHOW]
    seen = painted(on_now, 1, monkeypatch)
    assert seen["Jeopardy!"][1] == theme.COLOR_OK, "a show you watch for is green"
    title, more = seen["Jeopardy!"][0], next(r for t, (r, _) in seen.items() if t.startswith("+1 channel"))
    assert more.top() > title.bottom() - 2, "the count is on the line under the title"
    chip = next(r for t, (r, _) in seen.items() if t.startswith("HD"))
    assert chip.left() > more.right(), "the picture has its own column on the right"


def test_the_chip_is_what_plays_and_its_tooltip_what_the_name_says(on_now):
    tip = on_now.tip(on_now.rows[1], "quality")
    assert "FHD" in tip and "720" in tip


def test_pressing_the_count_asks_to_open_and_an_open_show_lists_its_channels(on_now, qtbot):
    index = on_now.model().index(1)
    box = on_now.rows_delegate.box(on_now.visualRect(index), index, on_now.font())
    with qtbot.waitSignal(on_now.toggled) as hit:
        QTest.mouseClick(on_now.viewport(), Qt.MouseButton.LeftButton, pos=box.more.center())
    on_now.opened.add(hit.args[0].key[1:])
    on_now.draw()
    assert [r.kind for r in on_now.rows] == [HEADER, SHOW, CHANNEL, CHANNEL, SHOW]


def test_a_redraw_keeps_the_current_row(on_now):
    on_now.setCurrentIndex(on_now.model().index(2))
    on_now.opened.add(on_now.rows[1].key[1:])
    on_now.draw()
    assert on_now.rows[on_now.currentIndex().row()].title == "News"


def test_a_collapsed_country_is_its_heading_alone(on_now):
    on_now.draw(collapsed={"US"})
    assert [r.kind for r in on_now.rows] == [HEADER]


# ── a watch card ─────────────────────────────────────────────────────────


def card(qtbot, term, programmes, **kw):
    shows = watched_shows(programmes, now_utc(), timedelta(minutes=5), CHANNELS.__getitem__, kw.get("preferred", {}))
    made = WatchCard(term, shows, now_utc(), preferred=kw.get("preferred", {}), opened=kw.get("opened", set()))
    qtbot.addWidget(made)
    made.show()
    return made


def test_a_card_is_green_only_while_something_is_on(qtbot):
    on = card(qtbot, "Jeopardy!", [prog("one", "Jeopardy!")])
    later = card(qtbot, "Jeopardy!", [prog("one", "Jeopardy!", start=60)])
    assert (on.property("alertOn"), later.property("alertOn")) == ("true", "false")
    edge = [c.grab().toImage().pixelColor(c.width() // 2, 0).name() for c in (on, later)]
    assert edge[0] != edge[1], "the outline itself differs"


def test_the_open_list_makes_a_channel_preferred(qtbot):
    programmes = [prog("one", "Jeopardy!"), prog("two", "Jeopardy!")]
    shut = card(qtbot, "Jeopardy!", programmes)
    assert not shut.channel_rows and shut.width() < OPEN_WIDTH
    key = shut.shows[0].key
    wide = card(qtbot, "Jeopardy!", programmes, opened={key})
    assert wide.width() == OPEN_WIDTH and len(wide.channel_rows) == 2
    other = next(r for r in wide.channel_rows if r.channel.id == "two")
    with qtbot.waitSignal(wide.preferRequested) as asked:
        other.pref_chip.click()
    assert asked.args == ["Jeopardy!", "two"]
    chosen = card(qtbot, "Jeopardy!", programmes, preferred={key: "two"})
    assert chosen.lines[0].channel.id == "two"
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)    # the chips chip_slots measured


# ── the timeline ─────────────────────────────────────────────────────────


@pytest.fixture
def timeline(qtbot):
    view = GuideTimeline(timedelta(minutes=30), timedelta(hours=5))
    qtbot.addWidget(view)
    view.resize(1200, 10)
    blocks = blocks_of([prog("one", "Now", -10, 40), prog("one", "Next", 20, 60)], lambda p: p.title == "Next")
    view.set_groups([TimelineGroup("Favorites", (TimelineRow(CHANNELS["one"], blocks),
                                                 TimelineRow(CHANNELS["two"])))])
    view.show()
    return view


def test_programmes_sit_side_by_side_where_their_times_are(timeline):
    (top, row), _ = timeline.placed
    first, second = (timeline.block_rect(top, b) for b in row.blocks)
    now_x = timeline.x_of(now_utc())
    assert NAME_W <= first.left() < now_x < first.right() < second.left()
    assert row.blocks[0].stop == row.blocks[1].start, "a listing that runs over is cut where the next starts"


def test_the_part_under_the_pointer_is_the_part_drawn_there(timeline, qtbot):
    top, row = timeline.placed[0]
    pin, remove = timeline.button_rects(top)
    with qtbot.waitSignal(timeline.pinToggled) as pinned:
        QTest.mouseClick(timeline, Qt.MouseButton.LeftButton, pos=pin.center())
    with qtbot.waitSignal(timeline.removeRequested) as removed:
        QTest.mouseClick(timeline, Qt.MouseButton.LeftButton, pos=remove.center())
    assert pinned.args == ["one", True] and removed.args == ["one"]
    assert "Next" in timeline.tip(timeline.block_rect(top, row.blocks[1]).center())


def test_a_heading_collapses_its_channels_and_says_how_many(timeline, qtbot, monkeypatch):
    rows = timeline.groups[0].rows
    drawn = []

    def draw(shut):
        timeline.set_groups([TimelineGroup("Favorites", rows, name="favourites", shut=shut),
                             TimelineGroup("Suggested channels", rows, "Why", name="suggested")])
        return timeline.heading_rect(timeline.headings[0][0]).center()

    spot = draw(False)
    full = timeline.height()
    with qtbot.waitSignal(timeline.groupToggled) as toggled:
        QTest.mouseClick(timeline, Qt.MouseButton.LeftButton, pos=spot)
    assert toggled.args == ["favourites", True]
    spot = draw(True)
    assert timeline.height() < full and len(timeline.placed) == len(rows)
    assert timeline.tip(spot) == "Expand Favorites"
    assert timeline.tip(timeline.heading_rect(timeline.headings[1][0]).center()) == "Why\nCollapse Suggested channels"

    class Spy:
        def setPen(self, *_a): ...
        def drawText(self, rect, _flags, text): drawn.append((QRect(rect), text))
    timeline._over_group = ""
    timeline._paint_heading(Spy(), *timeline.headings[0])
    (area, label), (_same, count) = drawn
    assert label == "Favorites" and count.startswith(str(len(rows))) and 0 < area.right() < NAME_W


def test_a_half_hour_title_is_readable_and_later_hours_scroll_past_the_names(timeline, monkeypatch):
    timeline.resize(880, timeline.height())
    shows = blocks_of([prog("one", "Two and a Half Men", 5 + 30 * n, 30) for n in range(9)], lambda _p: False)
    timeline.set_groups([TimelineGroup("Favorites", (TimelineRow(CHANNELS["one"], shows),))])
    top = timeline.placed[0][0]
    drawn: list = []
    monkeypatch.setattr(timeline._cells, "_draw_text", lambda p, rect, text, *a, **k: drawn.append((text, QRect(rect))))
    timeline.grab()
    box = timeline.block_rect(top, shows[0])
    words = [(text, rect) for text, rect in drawn if box.contains(rect)]
    assert " ".join(text for text, _ in words) == "Two and a Half Men", words
    assert timeline.bar.maximum() > 0 and timeline.block_rect(top, shows[-1]).left() > timeline.width()

    timeline.setFocus()
    before = timeline.x_of(now_utc())
    QTest.keyClick(timeline, Qt.Key.Key_Right)
    assert timeline.x_of(now_utc()) < before
    timeline.bar.setValue(timeline.bar.maximum())
    last = timeline.block_rect(top, shows[-1])
    assert NAME_W <= last.left() < last.right() <= timeline.width()
    assert "Two and a Half Men" in timeline.tip(last.center())
    drawn.clear()
    timeline.grab()
    assert all(rect.left() >= NAME_W for text, rect in drawn if text not in ("US", "ONE")), drawn
    timeline.resize(4000, timeline.height())
    assert timeline.bar.maximum() == 0 and timeline.bar.isHidden()


def test_a_long_description_never_makes_a_screen_wide_tooltip(on_now, timeline):
    long = "Evelyn accuses her son of stealing from a toy shop as a child. " * 6
    show = prog("one", "Two and a Half Men")
    show.description = long
    told = blocks_of([show], lambda _p: False)
    timeline.set_groups([TimelineGroup("Favorites", (TimelineRow(CHANNELS["one"], told),))])
    tip = timeline.tip(timeline.block_rect(timeline.placed[0][0], told[0]).center())
    assert "Two and a Half Men" in tip and "Evelyn" not in tip

    show = on_now.rows[1]
    show = replace(show, airing=replace(show.airing, description=long))
    lines = on_now.tip(show, "").splitlines()
    assert "Evelyn" in on_now.tip(show, "") and max(map(len, lines)) <= 70


def test_a_channel_without_a_guide_says_so_clear_of_the_now_line(timeline, monkeypatch):
    seen = {}
    monkeypatch.setattr(timeline._cells, "_draw_text",
                        lambda p, rect, text, *a, **k: seen.update({text: rect}))
    timeline.grab()
    assert seen["No listings"].left() > timeline.x_of(now_utc())
    assert "guide" in timeline.tip(QPoint(NAME_W + 200, timeline.placed[1][0] + 5))


# ── what other pages took over ───────────────────────────────────────────


def test_events_no_league_claimed_are_read_once_each(tmp_path):
    from streamselect.core.database import ChannelDB, Database
    from streamselect.core.games.models import GameDB, GameFeedDB
    from streamselect.data.other_events import load_other_events
    from tests.library_builder import seed

    now = datetime(2026, 12, 26, 20, 0)
    db = Database(f"sqlite:///{tmp_path / 'e.db'}")
    db.create_tables()
    with seed(db) as lib:
        lib.source()

        def event(title, minutes, **kw):
            ch = lib.channel(title, media_type="live")
            ch.special_view, ch.event_start_time = "live_event", now + timedelta(minutes=minutes)
            ch.detected_title, ch.event_metadata = title, {"network": "Network A"}
            for k, v in kw.items():
                setattr(ch, k, v)
            return ch
        event("Dog Show (Dog Show)", -30)
        event("Dog Show", -30, name="Dog Show again")
        event("Cyclocross", 60)
        event("Long over", -900)
        event("Next week", 9000)
        taken = event("A vs B", 60)
        lib.session.flush()
        game = GameDB(sport="hockey", league="NHL", team_a="A", team_b="B", start_utc=now, level=1,
                      collections=1)
        lib.session.add(game)
        lib.session.flush()
        lib.session.add(GameFeedDB(game_id=game.id, channel_id=taken.id, source="p", collection="C", name="A vs B"))
    with db.session_scope(commit=False) as s:
        assert s.query(ChannelDB).count() == 6
        found = load_other_events(s, set(), now, length=timedelta(hours=4), ahead=timedelta(hours=30),
                                  same_start=timedelta(minutes=15))
        assert load_other_events(s, {"p"}, now, length=timedelta(hours=4), ahead=timedelta(hours=30),
                                  same_start=timedelta(minutes=15)) == []
    assert [(e.title, e.network, len(e.channels)) for e in found] == [
        ("Dog Show", "Network A", 2), ("Cyclocross", "Network A", 1)]


def test_quality_labels_are_judged_by_what_played(tmp_path):
    from streamselect.core.database import Database
    from streamselect.core.repositories.stream_info import StreamInfoRepository
    from streamselect.data import library_labels as ll
    from tests.library_builder import seed

    db = Database(f"sqlite:///{tmp_path / 'l.db'}")
    db.create_tables()
    with seed(db) as lib:
        lib.source(name="Source")
        ids = {}
        for label in ("FHD", "HD", None):
            ch = lib.channel(f"Channel {label}", media_type="live")
            ch.detected_quality = label
            lib.session.flush()
            ids[label] = ch.id
        lib.channel("Never played", media_type="live")
        lib.session.flush()
        for cid in ids.values():
            StreamInfoRepository(lib.session).upsert(cid, {"video": {"width": 1280, "height": 720}}, "played")
    with db.session_scope(commit=False) as s:
        (source,) = ll.quality_labels(s)
        assert source.counts == {ll.BELOW: 1, ll.RIGHT: 1, ll.UNSAID: 1}
        assert ll.quality_label_ids(s, provider_id=source.provider_id, verdict=ll.BELOW) == [ids["FHD"]]


def test_suggestions_are_headed_as_settings_names_them_and_say_why_they_are_there(timeline):
    from streamselect.gui.epg_channels_mixin import GROUP_LABELS, GROUP_TIPS
    assert GROUP_LABELS["suggested"] == "Suggested channels"
    rows = (TimelineRow(CHANNELS["one"]),)
    timeline.set_groups([TimelineGroup("Favorites", rows),
                         TimelineGroup(GROUP_LABELS["suggested"], rows, GROUP_TIPS["suggested"])])
    favorites, suggested = (QPoint(20, top + 10) for top, _label in timeline.headings)
    assert timeline.tip(suggested) == "These often show content you watch for\nCollapse Suggested channels"
    assert timeline.tip(favorites) == "Collapse Favorites"


# ── a channel whose listings may be another station's ────────────────────


def test_a_less_sure_channel_says_so_and_never_leads(on_now, monkeypatch):
    monkeypatch.setitem(CHANNELS, "one", replace(CHANNELS["one"], listed_as="ONE MOVIES"))
    on_now.draw()
    row = on_now.rows[1]
    assert row.channel.id == "two", "the sure channel is the one offered"
    on_now.opened.add(row.key[1:])
    on_now.draw()
    at = next(i for i, r in enumerate(on_now.rows) if r.kind == CHANNEL and r.channel.id == "one")
    seen = painted(on_now, at, monkeypatch)
    said = next(t for t in seen if t.startswith("ONE"))
    assert "LESS SURE" in said and seen[said][0].width() > 0
    assert "ONE MOVIES" in on_now.tip(on_now.rows[at], "") and "Clear EPG link" in on_now.tip(on_now.rows[at], "")
