"""One row per show: which programmes are the same show, and which channel it plays on."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

from streamselect.core.guide_shows import GuideChannel, by_country, mislabelled, ranked, watched_shows

NOW = datetime(2026, 12, 26, 20, 0)


def prog(cid, title, start=-10, length=60, live=False):
    at = NOW + timedelta(minutes=start)
    return SimpleNamespace(channel_db_id=cid, title=title, start_time=at, stop_time=at + timedelta(minutes=length),
                           description="", is_live=live)


def chan(cid, **kw):
    return GuideChannel(id=cid, title=kw.pop("title", cid.upper()), **kw)


def test_channel_order_is_yours_then_last_played_then_best_picture():
    hd, fhd = chan("hd", claimed="HD"), chan("fhd", claimed="FHD")
    played = chan("sd", claimed="SD", last_played=NOW, play_count=1)
    assert [c.id for c in ranked([hd, fhd, played])] == ["sd", "fhd", "hd"]
    assert ranked([hd, fhd, played], "hd")[0].id == "hd"


def test_a_label_is_wrong_only_when_it_claims_a_picture():
    assert mislabelled("FHD", "HD") == -1
    assert mislabelled("HD", "FHD") == 1
    assert mislabelled("HD", "HD") == mislabelled("HEVC", "HD") == mislabelled("", "HD") == 0


def test_on_now_lists_a_show_once_per_country_and_keeps_empty_listings_apart():
    channels = {c: chan(c, region=c[:2].upper()) for c in ("us1", "us2", "us3", "ca1")}
    programmes = [prog("us1", "Jeopardy!"), prog("us2", "Jeopardy!"), prog("us3", "To Be Announced"),
                  prog("ca1", "Hockey")]
    groups = by_country(programmes, lambda p: channels[p.channel_db_id].region, channels.__getitem__, {},
                        lambda p: p.title == "Jeopardy!", {"CA": 9}, lambda code: code)
    assert [g.code for g in groups] == ["CA", "US"], "the most watched country leads"
    us = groups[1]
    assert [(a.title, len(a.channels), a.wanted) for a in us.shows] == [("Jeopardy!", 2, True)]
    assert len(us.nameless) == 1


def test_a_watched_word_gives_each_show_its_own_channel_and_time():
    channels = {c: chan(c) for c in ("a", "b", "c")}
    programmes = [prog("a", "Viva Mexico"), prog("b", "Viva Mexico", start=-8), prog("c", "Mexico Tonight", start=90)]
    shows = watched_shows(programmes, NOW, timedelta(minutes=5), channels.__getitem__, {})
    assert [(s.title, bool(s.on_now)) for s in shows] == [("Viva Mexico", True), ("Mexico Tonight", False)]
    assert shows[0].first.others == 1, "starts a few minutes apart are one airing"
