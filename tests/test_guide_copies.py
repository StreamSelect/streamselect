"""One set of listings, every copy of the channel (owner, 2026-12-27): the same name shares it,
another name or country only when asked for, marked, and never in alerts or Sports."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest

from streamselect.core.config import Config
from streamselect.core.database import Database, EpgProgramDB
from streamselect.core.epg_utils import now_utc
from streamselect.core.guide_copies import GuideCopyDB
from streamselect.core.repositories import RepositoryFactory
from streamselect.data.layer import Data
from tests.library_builder import seed

HD, SD, OTHER = "p1_1", "p1_2", "p1_3"


@pytest.fixture
def config(tmp_path):
    return Config(config_dir=tmp_path)


@pytest.fixture
def db(tmp_path):
    database = Database(f"sqlite:///{tmp_path / 'g.db'}")
    database.create_tables()
    with seed(database) as lib:
        for number, name in (("1", "US| ARENA HD"), ("2", "US| ARENA SD"), ("3", "US| ARENA MOVIES HD")):
            lib.channel(name, source="p1", number=number, media_type="live", epg_channel_id="arena.us",
                        detected_prefix="US")
    yield database
    database.engine.dispose()


def _store(db, config, programmes=2):
    now = now_utc()
    progs = [SimpleNamespace(channel_id="arena.us", title=f"Show {i}", description="",
                             start_time=now + timedelta(minutes=5 + 60 * i), stop_time=now + timedelta(minutes=65 + 60 * i),
                             is_live=False, is_new=False) for i in range(programmes)]
    return Data(db).epg_store.store_guide(
        "p1", [SimpleNamespace(epg_id="arena.us", display_name="ARENA")], progs, partial=False, config=config,
        now=now, honest_end=now, progress=lambda *_a: None)


def _listed(db) -> dict:
    with db.session_scope(commit=False) as s:
        found: dict = {}
        for cid, title in s.query(EpgProgramDB.channel_db_id, EpgProgramDB.title):
            found.setdefault(cid, []).append(title)
        return {cid: sorted(t) for cid, t in found.items()}


SHOWS = ["Show 0", "Show 1"]


def test_every_copy_of_the_same_name_is_listed_and_another_name_is_not(db, config):
    stored = _store(db, config)
    assert _listed(db) == {HD: SHOWS, SD: SHOWS}
    assert stored.count == Data(db).epg_store.programme_count("p1") == 2, "a programme counts once"


def test_the_option_lists_the_other_names_too_and_taking_it_back_removes_them(db, config):
    _store(db, config)
    config.epg_unsure_guides = True
    store = Data(db).epg_store
    assert store.relink("p1", config) and store.relink("p1", config) == 0, "nothing left to change"
    assert _listed(db) == {HD: SHOWS, SD: SHOWS, OTHER: SHOWS}
    assert Data(db).guide.listed_as(OTHER) == "ARENA" and Data(db).guide.listed_as(SD) == ""
    config.epg_unsure_guides = False
    assert store.relink("p1", config)
    assert _listed(db) == {HD: SHOWS, SD: SHOWS} and Data(db).guide.listed_as(OTHER) == ""


def test_another_country_with_the_same_name_is_less_sure(db, config):
    with seed(db) as lib:
        lib.channel("DE| ARENA HD", source="p1", number="9", media_type="live", epg_channel_id="arena.us",
                    detected_prefix="DE")
    _store(db, config)
    assert "p1_9" not in _listed(db)


def test_a_refresh_replaces_every_copy(db, config):
    _store(db, config)
    _store(db, config, programmes=1)
    assert _listed(db) == {HD: ["Show 0"], SD: ["Show 0"]}


def test_a_guide_stored_before_this_is_spread_without_fetching(db, config):
    with db.session_scope() as s:
        s.add(EpgProgramDB(provider_id="p1", channel_epg_id="arena.us", channel_db_id=OTHER, channel_name="ARENA",
                           title="Show", start_time=now_utc(), stop_time=now_utc() + timedelta(hours=1)))
    Data(db).epg_store.relink("p1", config)
    assert _listed(db) == {HD: ["Show"], SD: ["Show"]}, "and it leaves the channel of another name"


def test_an_alert_tells_a_show_once_and_never_on_a_less_sure_channel(db, config):
    config.epg_unsure_guides = True
    _store(db, config)
    with db.session_scope(commit=False) as s:
        epg = RepositoryFactory(s).epg
        assert len(epg.get_programs_starting_soon(10, ["p1"])) == 1
        found = epg.get_upcoming_for_watchlist(["Show 0"], hours_ahead=24, provider_ids=["p1"])
        assert {p.channel_db_id for progs in found.values() for p in progs} == {HD, SD}
        (counts,) = epg.count_for_watchlist(["Show 0"], provider_ids=["p1"]).values()
        assert counts[0] == 1


def test_clearing_one_copy_leaves_the_others(db, config):
    _store(db, config)
    config.epg_link_blocklist = [SD]
    Data(db).epg_store.unlink_channel(SD)
    Data(db).epg_store.relink("p1", config)
    assert _listed(db) == {HD: SHOWS}
    with db.session_scope(commit=False) as s:
        assert s.query(GuideCopyDB).count() == 0


@pytest.mark.parametrize("first,second,same", [
    ("NL| 24 KITCHEN 4K", "PLAY+| 24KITCHEN ᴴᴰ", True), ("HINDI| & FLIX HD", "ENGLISH| AND FLIX", True),
    ("PL-VIP| TVP 2 RAW", "PL| TVP 2 FHD", True), ("UK| ITV HD", "UK| ITV +1 HD", False),
    ("NL| ZIGGO SPORT 4 4K", "NL| ZIGGO SPORT 6 4K", False)])
def test_what_counts_as_the_same_name(first, second, same):
    from streamselect.data.epg_matching import _spelled
    assert (_spelled(first) == _spelled(second)) is same


def test_the_id_says_which_channel_is_meant_not_the_name_the_source_filled_in(db, config):
    """The guide calls the station "ARENA MOVIES" (a channel that shares its id): the id is arena.us."""
    _store(db, config)
    with db.session_scope() as s:
        s.query(EpgProgramDB).update({"channel_name": "US| ARENA MOVIES HD"})
    Data(db).epg_store.relink("p1", config)
    assert _listed(db) == {HD: SHOWS, SD: SHOWS}
