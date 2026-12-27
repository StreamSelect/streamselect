"""Behavioral tests for the loading-indicators feature.

Each async-loaded surface must show a transient "Loading…" placeholder from the
moment a load starts until the first result/error arrives, so the user never sees
the stale empty/zero state during the (multi-second) load window.

These drive the REAL main-thread methods (refresh()/load_channels()/result slots)
against real widgets and assert the rendered placeholder appears, then that the
result slot replaces it. No shape/substring-of-source assertions.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from streamselect.gui import icons as _icons
from tests.conftest import wire_status_method


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def qapp():
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def _stub_collapsible_state(obj) -> None:
    """Give a CollapsibleSection-derived object the minimal attrs set_empty() reads."""
    obj.is_empty = True
    obj.is_collapsed = False
    obj._user_collapsed = False


# ---------------------------------------------------------------------------
# 1. KEYSTONE — BackgroundRefreshMixin (Favorites/History/Queue/Alerts share this)
# ---------------------------------------------------------------------------

def _make_mixin_section(qapp):
    """A minimal real BackgroundRefreshMixin + CollapsibleSection, no DB/config."""
    from PyQt6.QtWidgets import QListWidget
    from PyQt6.QtCore import pyqtSignal
    from streamselect.gui.sidebar.background_refresh import BackgroundRefreshMixin
    from streamselect.gui.sidebar.base import CollapsibleSection

    class _Section(BackgroundRefreshMixin, CollapsibleSection):
        _data_ready = pyqtSignal(object)

        def _refresh_list(self):
            return self._list

        def _load_error_message(self):
            return "Couldn't load things"

        def _populate_rows(self, rows):
            from PyQt6.QtWidgets import QListWidgetItem
            for r in rows:
                self._list.addItem(QListWidgetItem(str(r)))
            self.set_empty(not rows)

    sec = _Section.__new__(_Section)
    _stub_collapsible_state(sec)
    sec._list = QListWidget()
    sec.set_empty = lambda *a, **k: None  # avoid splitter geometry in headless test
    return sec


def test_background_refresh_mixin_refresh_adds_loading_row(qapp):
    sec = _make_mixin_section(qapp)
    sec._executor = MagicMock()  # don't actually run the worker

    sec.refresh()

    # Exactly one row: the non-selectable loading placeholder.
    assert sec._list.count() == 1
    item = sec._list.item(0)
    assert not item.icon().isNull(), "the loading row carries the loading icon"
    from PyQt6.QtCore import Qt
    assert item.flags() == Qt.ItemFlag.NoItemFlags
    sec._executor.submit.assert_called_once()


def test_background_refresh_mixin_on_data_ready_replaces_loading_row(qapp):
    sec = _make_mixin_section(qapp)
    sec._executor = MagicMock()
    sec.refresh()  # places the loading row
    assert not sec._list.item(0).icon().isNull()

    sec._on_data_ready(["alpha", "beta"])

    # Loading row gone; real rows rendered.
    texts = [sec._list.item(i).text() for i in range(sec._list.count())]
    assert texts == ["alpha", "beta"]
    assert all(sec._list.item(i).icon().isNull() for i in range(sec._list.count()))


def test_background_refresh_mixin_loading_message_default(qapp):
    sec = _make_mixin_section(qapp)
    sec._executor = MagicMock()
    sec.refresh()
    assert "Loading" in sec._list.item(0).text()


def test_background_refresh_mixin_section_can_override_loading_message(qapp):
    sec = _make_mixin_section(qapp)
    sec._executor = MagicMock()
    sec._loading_message = lambda: "Loading widgets…"
    sec.refresh()
    assert "Loading widgets" in sec._list.item(0).text()


# ---------------------------------------------------------------------------
# 2. show_loading on the QTreeWidget variant (WatchAlertsSection)
# ---------------------------------------------------------------------------

def test_alerts_tree_show_loading_adds_top_level_loading_row(qapp):
    from PyQt6.QtWidgets import QTreeWidget
    from PyQt6.QtCore import Qt
    from streamselect.gui.sidebar.alerts import WatchAlertsSection

    sec = WatchAlertsSection.__new__(WatchAlertsSection)
    _stub_collapsible_state(sec)
    sec.set_empty = lambda *a, **k: None
    tree = QTreeWidget()

    sec.show_loading(tree, sec._loading_message())

    assert tree.topLevelItemCount() == 1
    item = tree.topLevelItem(0)
    assert not item.icon(0).isNull()
    assert "alerts" in item.text(0).lower()        # section overrides the default message
    assert item.flags() == Qt.ItemFlag.NoItemFlags


# ---------------------------------------------------------------------------
# 3. RecommendedSection (documented BackgroundRefreshMixin exception)
# ---------------------------------------------------------------------------

def _make_recommended(qapp):
    from PyQt6.QtWidgets import QListWidget
    from streamselect.gui.sidebar.recommended import RecommendedSection

    sec = RecommendedSection.__new__(RecommendedSection)
    _stub_collapsible_state(sec)
    sec.set_empty = lambda *a, **k: None
    sec._list = QListWidget()
    sec._executor = MagicMock()
    return sec


def test_recommended_refresh_adds_loading_row(qapp):
    from PyQt6.QtCore import Qt
    sec = _make_recommended(qapp)

    sec.refresh()

    assert sec._list.count() == 1
    item = sec._list.item(0)
    assert not item.icon().isNull()
    assert "recommendations" in item.text().lower()
    assert item.flags() == Qt.ItemFlag.NoItemFlags
    sec._executor.submit.assert_called_once()


def test_recommended_on_rec_data_ready_none_replaces_loading_with_empty_state(qapp):
    sec = _make_recommended(qapp)
    sec.refresh()
    assert not sec._list.item(0).icon().isNull()

    sec._on_rec_data_ready(None)  # None = valid "no weights" empty state

    assert sec._list.count() == 1
    text = sec._list.item(0).text()
    assert "Loading" not in text
    assert "Rate movies/series" in text


# ---------------------------------------------------------------------------
# 4. Recommendations PAGE — preferences_view header
# ---------------------------------------------------------------------------

def _make_preferences_view(qapp):
    from streamselect.gui.preferences_view import PreferencesView

    view = PreferencesView.__new__(PreferencesView)
    view._active = True
    view._executor = MagicMock()
    view._header_label = MagicMock()
    return view


def test_preferences_refresh_sets_loading_header(qapp):
    view = _make_preferences_view(qapp)

    view.refresh()

    view._header_label.setText.assert_called_once()
    (msg,), _ = view._header_label.setText.call_args
    assert "Loading" in msg
    view._executor.submit.assert_called_once()


def test_preferences_render_overwrites_loading_header_no_ratings(qapp):
    """_render (called by _on_pref_data_ready) overwrites the loading header even
    when there genuinely are no ratings — so 'No ratings yet' shows post-load."""
    from streamselect.core.preference_engine import AttributeWeights

    view = _make_preferences_view(qapp)
    view.config = MagicMock()
    view.config.like_icon = "+"
    view.config.dislike_icon = "-"
    view.config.muted_attributes = {}
    # The header is set first in _render (before any layout work). We stub _attr_layout
    # so the path up to/just past the header runs; anything after may raise and is
    # swallowed below — we assert only on the header calls.
    view._attr_layout = MagicMock(count=MagicMock(return_value=0))

    empty_weights = AttributeWeights()
    assert empty_weights.is_empty()

    view.refresh()  # sets "Loading recommendations…"
    try:
        view._render(empty_weights, [])
    except Exception:
        # _render does more than the header; we only assert the header call below.
        pass

    # The LAST setText was the real "No ratings yet …" header, not the loading text.
    texts = [c.args[0] for c in view._header_label.setText.call_args_list]
    assert any("Loading" in t for t in texts)          # loading shown first
    assert any("No ratings yet" in t for t in texts)   # then overwritten with real state
    assert "Loading" not in texts[-1]


# ---------------------------------------------------------------------------
# 5. Channel list / initial Search — load_channels placeholder
# ---------------------------------------------------------------------------

def _make_load_channels_host(qapp):
    from PyQt6.QtWidgets import QListView
    from streamselect.gui import main_window as mw_module
    from streamselect.gui.channel_list_model import ChannelListModel

    win = mw_module.MainWindow.__new__(mw_module.MainWindow)
    # Virtualized model + view replace the old QListWidget
    win.channel_model = ChannelListModel()
    win.channels_list = QListView()
    win.channels_list.setModel(win.channel_model)
    # Banner widgets (created in setup_ui; stub them for the test)
    from tests.conftest import wire_channel_banner_widgets
    wire_channel_banner_widgets(win)
    win._bypass_global_exclusions = False
    win.all_channels = ["stale"]
    win.stats_label = MagicMock()
    win.status_bar = MagicMock()
    wire_status_method(win)
    win.config = MagicMock()
    # global_filter_paused=True takes the short branch that skips category-filter
    # resolution, keeping this test focused on the placeholder.
    win.config.global_filter_paused = True
    win.current_filter_state = {"_language_prefixes": [], "_region_prefixes": [],
                                "_platform_prefixes": [], "_quality_prefixes": []}
    win.search_input = MagicMock()
    win.search_input.text.return_value = ""
    win._search_debounce = MagicMock()
    win._bypass_tier1_filters = False
    win._details_genre_filter = None
    win._details_person_filter = None
    win._details_tag_filter = None
    win._details_category_filter = None
    win._details_id_filter = None
    win._id_filter_show_all = False
    win._search_page_size = 1000
    win._hidden_mode = False
    win._load_channels_token = [0]
    win._run_data = MagicMock()  # no-op: we only test the placeholder being set
    return win


def test_load_channels_shows_loading_placeholder(qapp, monkeypatch):
    host = _make_load_channels_host(qapp)

    host.load_channels()

    # all_channels was reset; model has 0 rows (channel_model received empty set_channels).
    assert host.all_channels == []
    assert host.channel_model.rowCount() == 0
    # Loading banner is visible and contains the loading text.
    assert host._channel_banner.isVisible()
    from streamselect.gui import icon_utils
    assert icon_utils.role_html("loading") in host._channel_banner.text()
    assert "Loading" in host._channel_banner.text()
    # Stats label was set to the loading text.
    stats_texts = [c.args[0] for c in host.stats_label.setText.call_args_list]
    assert any("Loading" in t for t in stats_texts)
    # The heavy query was scheduled (not run inline).
    host._run_data.assert_called_once()


def test_channels_load_error_clears_loading_placeholder(qapp):
    from PyQt6.QtWidgets import QListView
    from streamselect.gui import main_window as mw_module
    from streamselect.gui.channel_list_model import ChannelListModel

    win = mw_module.MainWindow.__new__(mw_module.MainWindow)
    win.channel_model = ChannelListModel()
    win.channels_list = QListView()
    win.channels_list.setModel(win.channel_model)
    from tests.conftest import wire_channel_banner_widgets
    wire_channel_banner_widgets(win)
    win.stats_label = MagicMock()
    win.status_bar = MagicMock()
    wire_status_method(win)
    win._clear_provider_busy = MagicMock()

    # Seed the loading banner like load_channels would.
    win._channel_banner.setText(f"{_icons.loading_icon} Loading channels…")
    win._channel_banner.setVisible(True)

    win._on_channels_load_error(RuntimeError("boom"))

    # Loading banner hidden; error stats set.
    assert not win._channel_banner.isVisible()
    win.stats_label.setText.assert_called()
    assert any("Couldn't load" in c.args[0] for c in win.stats_label.setText.call_args_list)


# ---------------------------------------------------------------------------
# 6. EPG → Watchlist loading placeholder
# ---------------------------------------------------------------------------

def _watching_tab(qapp):
    from types import SimpleNamespace

    from PyQt6.QtWidgets import QStackedWidget, QWidget
    from streamselect.core.config import Config
    from streamselect.gui.epg_channels_mixin import _EpgChannelsMixin
    from streamselect.gui.epg_view import EpgView
    from streamselect.gui.epg_watchlist_mixin import _EpgWatchlistMixin

    class _Host(_EpgChannelsMixin, _EpgWatchlistMixin, QWidget):
        _on_data_loaded = EpgView._on_data_loaded
        def _emit_channel_selected(self, _cid): ...
        def _play_channel(self, _cid): ...

    host = _Host()
    host.config = Config()
    host.stack = QStackedWidget(host)
    host._filtered_provider_ids = lambda: ["p1"]
    host._executor = MagicMock()
    host.watchlist_changed = SimpleNamespace(emit=lambda: None)
    host._init_channel_maps()
    host._build_channels_tab()
    host._build_watchlist_tab()
    return host


def _texts(widget) -> str:
    from PyQt6.QtWidgets import QLabel
    return " ".join(label.text() for label in widget.findChildren(QLabel))


def test_the_watching_tab_says_it_is_loading_until_the_first_answer(qapp):
    from tests.conftest import destroy_widget
    host = _watching_tab(qapp)
    assert "Loading your shows" in _texts(host._shows_host)
    host._reload_watchlist()
    assert host._executor.submit.call_count == 1
    host._take_watchlist({"channel_fields": {}, "rule_counts": {}, "live_data": {},
                          "watchlist_data": {}})
    qapp.sendPostedEvents(None, 52)          # DeferredDelete: the placeholder goes
    assert "Loading" not in _texts(host._shows_host)
    host._reload_watchlist()
    assert "Loading" not in _texts(host._shows_host), "a re-read leaves the list standing"
    destroy_widget(host)


def test_a_failed_read_says_so(qapp):
    from tests.conftest import destroy_widget
    host = _watching_tab(qapp)
    host._take_watchlist({"error": True})
    assert "could not be read" in _texts(host._shows_host)
    host._on_data_loaded({"tab": "channels", "error": True})
    assert "could not be read" in host.channels_note.text() and not host.channels_note.isHidden()
    destroy_widget(host)
