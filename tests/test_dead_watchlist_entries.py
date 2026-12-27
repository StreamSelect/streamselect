"""A pinned channel that can never show a guide must say so.

A user had two channels pinned that could not work: one whose source was gone, one on a
source they had switched off. Both said "No EPG data", which is also what a healthy
channel says when the guide has not covered it yet. One of those fixes itself and the
other never does, so they must not read the same."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from PyQt6.QtCore import QPoint

from streamselect.core.database import Database
from streamselect.core.guide_shows import GuideChannel
from streamselect.gui.guide_timeline import NAME_W, NO_GUIDE, GuideTimeline, TimelineGroup, TimelineRow
from tests.library_builder import seed

NOW = datetime(2026, 12, 26, 20, 0)


def _drawn(qtbot, state: str) -> tuple[str, str]:
    """(the words on the row, the tooltip over them)."""
    view = GuideTimeline(timedelta(minutes=30), timedelta(hours=5))
    qtbot.addWidget(view)
    view.resize(900, 10)
    view.set_groups([TimelineGroup("Pinned", (TimelineRow(GuideChannel(id="c", title="Chan"), state=state),))])
    said = []
    view._cells._draw_text = lambda p, rect, text, *a, **k: said.append(text)
    view.show()
    view.grab()
    return next(t for t in said if t != "Chan"), view.tip(QPoint(NAME_W + 100, view.placed[0][0] + 5))


@pytest.mark.parametrize("state", ["source_off", "gone"])
def test_a_dead_pin_does_not_read_as_merely_missing_listings(qtbot, state):
    """In words, not only in the amber: colour alone never carries a state."""
    assert _drawn(qtbot, state)[0] != _drawn(qtbot, "ok")[0]


def test_a_healthy_channel_without_listings_is_not_a_warning(qtbot):
    assert _drawn(qtbot, "ok")[0] == "No listings"


def test_each_dead_state_offers_advice_that_fits_it(qtbot):
    """"Turn it back on" is nonsense for a source that is gone."""
    (off, off_tip), (gone, gone_tip) = _drawn(qtbot, "source_off"), _drawn(qtbot, "gone")
    assert "source" in off.lower() and "no longer exists" in gone
    assert "back on" in off_tip and "back on" not in gone_tip and "removed" in gone_tip


def test_the_state_comes_from_the_hidden_sources(tmp_path):
    """Switched off AND expired both count: the state asks the one shared question."""
    db = Database(f"sqlite:///{tmp_path / 'pins.db'}")
    db.create_tables()
    with seed(db) as lib:
        lib.source("off", active=False)
        pins = [lib.channel("Fine", media_type="live").id,
                lib.channel("Off", source="off", media_type="live").id, "never_existed"]
    from streamselect.data.layer import Data
    page = Data(db).guide.your_channels(
        ["p"], pinned=pins, removed=[], dismissed=set(), terms=[], now=NOW, back=timedelta(minutes=30),
        ahead=timedelta(hours=5), most_played=8, suggestions=5, within=timedelta(minutes=5))
    assert [page["states"][cid] for cid in pins] == ["ok", "source_off", "gone"]
    assert set(page["states"].values()) <= set(NO_GUIDE)
