"""Your channels: which are listed, in which group, and what removing one does."""

from __future__ import annotations

from datetime import timedelta

import pytest

from streamselect.core.database import Database, EpgProgramDB
from streamselect.core.epg_utils import now_utc
from streamselect.data.layer import Data
from tests.library_builder import seed

NOW = now_utc().replace(microsecond=0)


@pytest.fixture
def library(tmp_path):
    """Four live channels with a guide; "Quiz" is on Suggested, and tomorrow on Played."""
    db = Database(f"sqlite:///{tmp_path / 'recs.db'}")
    db.create_tables()
    ids = {}
    with seed(db) as lib:
        for name, fields in (("Pinned", {}), ("Favourite", {"is_favorite": True}), ("Played", {"play_count": 9, "last_played": now_utc()}),
                             ("Suggested", {}), ("Unrelated", {})):
            channel = lib.channel(name, media_type="live", epg_channel_id=name)
            for field, value in fields.items():
                setattr(channel, field, value)
            ids[name] = channel.id

        def airs(name, title, start, minutes=60):
            at = NOW + timedelta(minutes=start)
            lib.session.add(EpgProgramDB(provider_id="p", channel_epg_id=name, channel_db_id=ids[name],
                                         title=title, start_time=at, stop_time=at + timedelta(minutes=minutes)))
        airs("Suggested", "News", -10)
        airs("Suggested", "Quiz Night", 50)
        airs("Suggested", "Long over", -300)
        airs("Suggested", "Next week", 60 * 24 * 6)
        airs("Played", "Football", -5)
        airs("Unrelated", "Cooking", -5)
    return db, ids


def read(library, **which):
    db, ids = library
    args = {"pinned": [ids["Pinned"]], "removed": [], "dismissed": set(), "terms": ["Quiz Night"], "now": NOW,
            "back": timedelta(minutes=30), "ahead": timedelta(hours=5), "most_played": 8, "suggestions": 5,
            "within": timedelta(minutes=5)}
    return Data(db).guide.your_channels(["p"], **{**args, **which})


def test_each_channel_is_in_the_first_group_it_belongs_to(library):
    ids = library[1]
    assert read(library)["groups"] == [("pinned", [ids["Pinned"]]), ("favourites", [ids["Favourite"]]),
                                       ("often", [ids["Played"]]), ("suggested", [ids["Suggested"]])]
    both = read(library, pinned=[ids["Played"]])["groups"]
    assert "often" not in dict(both), "pinned, so not listed again among the most played"


def test_only_the_hours_shown_are_read(library):
    titles = [p.title for p in read(library)["programmes"][library[1]["Suggested"]]]
    assert titles == ["News", "Quiz Night"]


@pytest.mark.parametrize("name, how", [("Suggested", "dismissed"), ("Suggested", "removed"), ("Favourite", "removed"),
                                       ("Played", "removed")])
def test_a_channel_you_removed_stays_away(library, name, how):
    gone = library[1][name]
    listed = [cid for _group, ids in read(library, **{how: [gone]})["groups"] for cid in ids]
    assert gone not in listed and len(listed) == 3


def test_nothing_is_suggested_without_a_watchlist(library):
    assert "suggested" not in dict(read(library, terms=[])["groups"])


def test_removing_a_suggestion_lasts_a_week_and_any_other_until_you_bring_it_back(library):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from streamselect.core.config import Config
    from streamselect.gui.epg_channels_mixin import _EpgChannelsMixin
    from streamselect.gui.epg_widgets import _parse_iso

    ids = library[1]
    host = _EpgChannelsMixin()
    host.config = Config()
    host.config.epg_watchlist_channels = [ids["Pinned"]]
    host._yours = read(library)
    host.watchlist_changed = SimpleNamespace(emit=MagicMock())
    host._reload_your_channels, host._show_removed = MagicMock(), MagicMock()

    host._remove_your_channels([ids["Suggested"], ids["Pinned"]])

    until = _parse_iso(host.config.epg_dismissed_channels[ids["Suggested"]])
    assert timedelta(days=6, hours=23) < until - now_utc() <= timedelta(days=7)
    assert host.config.guide_channels_removed == [ids["Pinned"]] and not host.config.epg_watchlist_channels
    host._reload_your_channels.assert_called_once()
    host._restore_your_channel(ids["Pinned"])
    host._restore_your_channel(ids["Suggested"])
    assert host.config.guide_channels_removed == [] and host._dismissed_ids() == set()
