"""A change to the genre rules re-tags every library (ledger F49).

Genre lives in one place, the genre TAGS, derived by ``tag_backfill`` from these
rule tables. (It used to be derived twice, into the retired ``detected_genre(s)``
columns as well, and the two could disagree.) A change to the tables that does
not bump the re-tag would leave every existing library on the old rules.

This fingerprints every table. If it fails: you changed the genre rules. Bump
``tag_backfill.CURRENT_TAG_BACKFILL_VERSION`` (it re-derives the tags for every
user on next launch), then record the new fingerprint and version in
``RECORDED`` below.
"""

from __future__ import annotations

import hashlib
import json

RECORDED = {"fingerprint": "f95e4a016e27393c", "tag_backfill": 26}


def _fingerprint() -> str:
    from streamselect.core import filter_utils as fu
    from streamselect.core import genre_translations as gt
    from streamselect.core import genre_words as gw

    def canon(v):
        if isinstance(v, dict):
            return sorted((str(k), canon(x)) for k, x in v.items())
        if isinstance(v, (set, frozenset)):
            return sorted(str(x) for x in v)
        if isinstance(v, (list, tuple)):
            return [canon(x) for x in v]
        return v
    tables = {
        "genre_norm": fu._GENRE_NORM, "bad_tokens": fu._BAD_GENRE_TOKENS,
        "phrases": gw.GENRE_PHRASES, "words": gw.GENRE_WORDS, "strings": gw.GENRE_STRINGS,
        "not_genres": gw.NOT_GENRES, "field_platforms": gw.GENRE_FIELD_PLATFORMS,
        "category_words": gw.CATEGORY_WORDS, "translated": gt.TRANSLATED, "also": gt.ALSO,
    }
    blob = json.dumps({k: canon(v) for k, v in tables.items()}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def test_genre_rules_and_both_versions_are_recorded_together():
    from streamselect.core.migrations import tag_backfill
    versions = {"tag_backfill": tag_backfill.CURRENT_TAG_BACKFILL_VERSION}
    assert _fingerprint() == RECORDED["fingerprint"], (
        "The genre rule tables changed. Bump tag_backfill.CURRENT_TAG_BACKFILL_VERSION, "
        "then record the new fingerprint "
        f"({_fingerprint()}) and versions in RECORDED (see this module's docstring).")
    for name, recorded in versions.items():
        assert recorded >= RECORDED[name], f"{name} went backwards"


def test_the_fingerprint_sees_a_table_change(monkeypatch):
    from streamselect.core import genre_words
    before = _fingerprint()
    monkeypatch.setitem(genre_words.GENRE_WORDS, "zzz-test-word", "Western")
    assert _fingerprint() != before
