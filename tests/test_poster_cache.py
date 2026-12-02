"""The poster cache: decoded off the main thread, sized by a setting, evicted by use.

Owner (2026-12-02): "the posters trickle in" every time Discover opens, even
straight after a restart. Measured: they were NOT re-downloaded (cache files
kept their original dates), but each one was decoded on the main thread (~9 ms,
one after another) and only ~32 fit in memory, so every visit re-read nearly all
of them from disk. The disk limit (500 MB) held ~2,000 posters and evicted by
download date, since st_atime is barely updated on Linux.
"""
import os
import time

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage

from streamselect.core.image_cache import _DECODE_MAX_HEIGHT, _RESIDENT_BUDGET_BYTES, ImageCache


@pytest.fixture
def cache(qapp, tmp_path):
    c = ImageCache(cache_dir=str(tmp_path))
    yield c
    c.executor.shutdown(wait=True)


def _poster(cache, url, w=200, h=300):
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor(Qt.GlobalColor.darkBlue))
    path = cache._get_cache_path(url, cache._url_to_cache_key(url))
    assert img.save(str(path), "JPG")
    return path


def test_a_cached_poster_is_decoded_on_the_worker_and_capped_in_height(cache):
    path = _poster(cache, "http://example.com/tall.jpg", 1000, 2000)
    got = []
    cache._image_ready.connect(lambda u, p, img: got.append(img))
    cache._download_and_cache("http://example.com/tall.jpg")      # the worker job, run inline
    img = got[0]
    assert isinstance(img, QImage) and not img.isNull(), "the worker hands over a decoded image"
    assert img.height() == _DECODE_MAX_HEIGHT and img.width() == 500, "scaled, aspect kept"
    assert path.exists()


def test_the_main_thread_only_wraps_the_decoded_image(cache, monkeypatch):
    path = _poster(cache, "http://example.com/a.jpg")
    img = ImageCache._decode(path)
    import streamselect.core.image_cache as mod
    opened = []
    real = mod.QPixmap

    class _Spy(real):
        def __init__(self, *a):
            if a and isinstance(a[0], str):
                opened.append(a[0])
            super().__init__(*a)
    monkeypatch.setattr(mod, "QPixmap", _Spy)
    cache._on_image_ready("http://example.com/a.jpg", str(path), img)
    assert not opened, "the file was decoded again on the main thread"
    assert cache.get_image_resident("http://example.com/a.jpg").width() == 200


def test_the_memory_cache_holds_a_screen_of_full_size_posters():
    per_poster = 600 * 900 * 4                     # the median cached poster, decoded
    assert _RESIDENT_BUDGET_BYTES // per_poster >= 80


def test_eviction_keeps_the_posters_used_most_recently(cache):
    old_used = _poster(cache, "http://example.com/old-but-used.jpg")
    new_unused = _poster(cache, "http://example.com/new-unused.jpg")
    past = time.time() - 3600
    os.utime(old_used, (past, past - 10))           # downloaded first ...
    os.utime(new_unused, (past, past))
    cache._download_and_cache("http://example.com/old-but-used.jpg")   # ... but shown again now
    size = old_used.stat().st_size
    cache._evict_down_to(size)                      # room for one
    assert old_used.exists() and not new_unused.exists()


def test_a_zero_limit_keeps_no_posters(cache):
    path = _poster(cache, "http://example.com/z.jpg")
    other = _poster(cache, "http://example.com/y.jpg")
    got = []
    cache._image_ready.connect(lambda u, p, img: got.append(img))
    cache.set_max_size_mb(0)
    assert not other.exists(), "setting 0 empties the folder"
    path = _poster(cache, "http://example.com/z.jpg")
    cache._download_and_cache("http://example.com/z.jpg")
    assert got and got[-1] is not None, "the poster is still shown"
    assert not path.exists(), "but not kept"


def test_the_old_500_mb_default_becomes_1_gb_once_and_a_chosen_value_stays(tmp_path):
    from streamselect.core.config import Config
    c = Config(config_dir=tmp_path)
    c.image_cache_max_size_mb, c.image_cache_default_version = 500, 0
    c._migrate_image_cache_default()
    assert c.image_cache_max_size_mb == 1024
    c.image_cache_max_size_mb = 500                  # chosen afterwards: kept
    c._migrate_image_cache_default()
    assert c.image_cache_max_size_mb == 500
    d = Config(config_dir=tmp_path)
    d.image_cache_max_size_mb, d.image_cache_default_version = 300, 0
    d._migrate_image_cache_default()
    assert d.image_cache_max_size_mb == 300
    assert Config(config_dir=tmp_path).image_cache_max_size_mb == 1024


def test_the_setting_shows_and_saves_the_limit(qapp, tmp_path):
    from streamselect.gui.settings_dialog import SettingsDialog
    from tests.test_settings_tab_layout import _FakeConfig
    cfg = _FakeConfig()
    cfg.image_cache_max_size_mb = 2048
    dlg = SettingsDialog(cfg, parent=None)
    assert dlg._poster_cache_spin.value() == 2048
    dlg._poster_cache_spin.setValue(0)
    assert dlg._poster_cache_spin.text() == "None"
    dlg._save_values()
    assert cfg.image_cache_max_size_mb == 0
    dlg.close()
