"""Concerts are music too, except a stage show; MUSICA is Music (owner, 2026-12-13)."""

import pytest

from streamselect.core.config import Config
from streamselect.core.filter_utils import genres_from_category
from streamselect.core.tag_decomposer import decompose


def _genres(label):
    return sorted(v for t, v, *_ in decompose("provider_category", label, config=Config())
                  if t == "genre")


@pytest.mark.parametrize("label, expected", [
    ("|EN| MUSIC/CONCERTS", ["Concerts", "Music"]),
    ("|MU| CONCERTS & MUSIC", ["Concerts", "Music"]),
    ("MU| MUSIC CONCERTS", ["Music"]),            # music TV channels, not concerts
    ("ES| MUSICA", ["Music"]),
    ("|SE| MUSIK", ["Music"]),
    ("|FR| SPECTACLE / CONCERT", []),             # stand-up and stage shows
])
def test_music_labels(label, expected):
    assert _genres(label) == expected


def test_concert_alone_brings_music_and_singular_merges_to_plural():
    assert genres_from_category("CONCERT") == ["Concerts", "Music"]
    assert genres_from_category("CONCERTS") == ["Concerts", "Music"]


def test_a_stage_show_label_keeps_concert_out_even_token_by_token():
    assert genres_from_category("CONCERT", context="SPECTACLE CONCERT") == []
