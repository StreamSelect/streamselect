"""Settings dialog: three-panel layout — left-nav sections, center controls, right help."""

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractSpinBox, QDialog, QVBoxLayout, QCheckBox, QComboBox, QFormLayout, QSizePolicy,
    QListWidgetItem, QWidget,
)
from loguru import logger

from streamselect.core import app_paths
from streamselect.core import feature_gates as _gates
from streamselect.core.config import Config
from streamselect.core.http_headers import stream_user_agent
from streamselect.core.preference_engine import RecScoringSettings
from streamselect.gui.settings_text_size import load_text_size, save_text_size
from streamselect.gui.time_display_settings import load_time_format, save_time_format
from streamselect.gui import settings_subscription as _settings_subscription
from streamselect.gui.dialog_chrome import dialog_buttons
from streamselect.gui.middle_click_actions import DEFAULT_MIDDLE_CLICK_ACTION
from streamselect.gui.settings_dialog_tabs import SettingsTabsMixin
from streamselect.gui.settings_metadata_tab import SettingsMetadataTabMixin
from streamselect.gui.settings_downloads_tab import SettingsDownloadsTabMixin
from streamselect.gui.settings_tray_tab import SettingsTrayTabMixin
from streamselect.gui.settings_recording_tab import SettingsRecordingTabMixin
from streamselect.gui.settings_sports_tab import SPORTS_HELP, SportsSettingsPage
from streamselect.gui.settings_help import SettingsHelp
from streamselect.gui.three_panel_section_nav import ThreePanelSectionNav

_SIDEBAR_SECTION_LABELS: dict[str, str] = {
    "alerts":      "Watch Alerts",
    "downloads":   "Downloads",
    "recordings":  "Recordings",
    "recommended": "Recommended",
    "queue":       "Watch Queue",
    "favorites":   "Favorites",
    "history":     "History",
    # "sources" deliberately absent (Wave 6) — Sources left the reorderable
    # sidebar section stack for the always-visible status strip + Sources
    # manager view; it can no longer be reordered/hidden here.
}
_ALL_SIDEBAR_SECTIONS = list(_SIDEBAR_SECTION_LABELS.keys())




def _fit_list_to_rows(widget) -> None:
    """Shrink a fixed-length list to the rows it actually holds.

    The sidebar-section list carried ``setFixedHeight(200)``, roughly double
    what it needs: the section set is a fixed five, and the comment beside it
    records that "sources" LEFT the list in Wave 6 — the constant outlived its
    content and left a ~110px void under the last row.

    Sized from the rows rather than re-guessed, so adding or removing a section
    can never reopen the gap. No-ops on an empty list, and adds the frame so
    the last row is never clipped.
    """
    count = widget.count()
    if not count:
        return
    row_h = widget.sizeHintForRow(0)
    if row_h <= 0:
        return
    frame = widget.frameWidth() * 2
    widget.setFixedHeight(row_h * count + frame + 2)


def _align_label_columns(page) -> None:
    """Give every form on ONE settings page the same label-column width.

    Qt sizes each ``QFormLayout``'s label column independently, and a page
    holds several. On Interface that meant "Theme:" let its combo start at
    x=246 while "Platform names:" in the very next group pushed its combo to
    x=297 — the control column wandered as you read down, with no rule behind
    where it landed.

    Per PAGE, not per dialog. Aligning across all thirteen forms works, but the
    widest label in the whole dialog is Playback\'s "Mark as partially-watched
    after:", which would impose a 178px column on Interface for the sake of
    matching a page you cannot see at the same time — correct alignment, real
    wasted space. Sections are separate views; alignment is a within-view
    property.

    The width is MEASURED, not a constant, so the column stays right when a
    label is reworded or translated and there is no magic number to drift.

    Called once per page rather than threaded through ~40 ``addRow`` sites —
    one seam, and a new form aligns without anyone remembering to opt in.
    """
    forms = page.findChildren(QFormLayout)
    labels = [
        item.widget()
        for form in forms
        for i in range(form.rowCount())
        for item in [form.itemAt(i, QFormLayout.ItemRole.LabelRole)]
        if item is not None and item.widget() is not None
    ]
    if not labels:
        return
    # A label that caps its own width (and wraps) caps the column too; its natural
    # width is its text on one line (a wrapping label's size hint is already narrowed).
    def natural(label) -> int:
        if label.wordWrap():
            return label.fontMetrics().horizontalAdvance(label.text()) + 2 * label.margin() + 2
        return label.sizeHint().width()
    widest = max(min(natural(label), label.maximumWidth()) for label in labels)
    for label in labels:
        label.setMinimumWidth(min(widest, label.maximumWidth()))


def _fit_value_boxes(page) -> None:
    """Size a page's lists and number boxes to their values; text fields still stretch.

    Pages disagreed: some stretched every number box to the right edge (Signal checking,
    Network) while others kept them small (Mark as watched), so "how wide is a value"
    depended on which page you were on (owner, 2026-11-22: Q8 of the Settings redesign).
    """
    for form in page.findChildren(QFormLayout):
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
    for box in page.findChildren((QComboBox, QAbstractSpinBox)):
        if isinstance(box, QComboBox):
            box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        policy = box.sizePolicy()
        policy.setHorizontalPolicy(QSizePolicy.Policy.Fixed)
        box.setSizePolicy(policy)


def _load_channel_density(combo: QComboBox, config) -> None:
    """Select ``config.channel_list_density`` in ``combo`` (falls back to comfy).

    Factored out of ``_load_values`` so the density round-trip is testable
    against a bare ``QComboBox`` + a minimal fake config — no full
    ``SettingsDialog`` skeleton required.
    """
    density = getattr(config, "channel_list_density", "comfy")
    idx = combo.findData(density)
    combo.setCurrentIndex(idx if idx >= 0 else combo.findData("comfy"))


def _save_channel_density(combo: QComboBox, config) -> None:
    """Write the selected density back to ``config.channel_list_density``."""
    config.channel_list_density = combo.currentData() or "comfy"


def _load_ask_hours(dlg, config) -> None:
    """Settings ▸ Playback's "only between" hours for "Ask how many episodes you
    watched" (``Config.autoplay_prompt_hours``, "HH:MM-HH:MM"); a garbled value
    shows the default 21:00-05:00."""
    from PyQt6.QtCore import QTime
    start, end = (QTime.fromString(t.strip(), "HH:mm") for t in
                  ((config.autoplay_prompt_hours or "").split("-") + ["", ""])[:2])
    dlg._autoplay_when_combo.setCurrentIndex(
        dlg._autoplay_when_combo.findData(bool(config.autoplay_prompt_night_only)))
    dlg._autoplay_from_time.setTime(start if start.isValid() else QTime(21, 0))
    dlg._autoplay_until_time.setTime(end if end.isValid() else QTime(5, 0))
    dlg._sync_ask_row()


def _load_sidebar_density(combo: QComboBox, config) -> None:
    """Select ``config.sidebar_row_density`` in ``combo`` (falls back to compact).

    Mirrors :func:`_load_channel_density` — factored out so the round-trip is
    testable against a bare ``QComboBox`` + a minimal fake config.
    """
    density = getattr(config, "sidebar_row_density", "compact")
    idx = combo.findData(density)
    combo.setCurrentIndex(idx if idx >= 0 else combo.findData("compact"))


def _save_sidebar_density(combo: QComboBox, config) -> None:
    """Write the selected density back to ``config.sidebar_row_density``."""
    config.sidebar_row_density = combo.currentData() or "compact"


def _load_platform_name_style(combo: QComboBox, config) -> None:
    """Select ``config.platform_name_style`` in ``combo`` (falls back to "auto").

    Mirrors :func:`_load_channel_density` — factored out so the round-trip is
    testable against a bare ``QComboBox`` + a minimal fake config.
    """
    style = getattr(config, "platform_name_style", "auto")
    idx = combo.findData(style)
    combo.setCurrentIndex(idx if idx >= 0 else combo.findData("auto"))


def _save_platform_name_style(combo: QComboBox, config) -> None:
    """Write the selected style back to ``config.platform_name_style``."""
    config.platform_name_style = combo.currentData() or "auto"


def _load_theme_combo(combo: QComboBox, config) -> None:
    """Select ``config.theme_name`` in ``combo`` (falls back to Midnight).

    Factored out like ``_load_channel_density`` so the round-trip is testable
    against a bare ``QComboBox`` + a minimal fake config.
    """
    from streamselect.gui import theme_palettes
    name = getattr(config, "theme_name", theme_palettes.DEFAULT_PALETTE)
    idx = combo.findData(name)
    combo.setCurrentIndex(idx if idx >= 0 else combo.findData(theme_palettes.DEFAULT_PALETTE))


def _save_theme_combo(combo: QComboBox, config) -> None:
    """Write the selected palette name back to ``config.theme_name``."""
    from streamselect.gui import theme_palettes
    config.theme_name = combo.currentData() or theme_palettes.DEFAULT_PALETTE

# Left-nav sections, in display order — id + label, unchanged from the old
# QTabWidget's five tab names/order so the ``settings:<tab>`` deep link and
# shipped What's New entries keep matching. id is also the _SECTION_HELP key.
#: The floor; the dialog widens its minimum to whatever its widest page needs.
SETTINGS_MIN_WIDTH = 900

#: The dialog's sections under their list headings, in order: (id, label, builder
#: method name, help). Grouped by task, alphabetical within a group (owner,
#: 2026-11-22: Q1 of the Settings redesign). ``SECTIONS`` is the flat view.
#:
#: ONE tuple, because this used to be three parallel structures — a
#: ``_SECTIONS`` list of (id, label), a ``_SECTION_HELP`` dict keyed by id, and
#: a ``builders`` tuple matched to _SECTIONS by POSITION via ``zip``. A section
#: added to one and forgotten in another does not raise: ``zip`` stops at the
#: shorter sequence, so the extra section simply never appears, and a help entry
#: for a section that no longer exists sits there unnoticed. The builder is
#: named rather than bound so this can be read without an instance.
#:
#: Help text: one short, plainly-written paragraph — what the section controls,
#: plus the one thing worth knowing. Trivially editable.
SECTION_GROUPS: tuple[tuple[str, tuple[tuple[str, str, str, str], ...]], ...] = (
    ("Watching", (
        ("downloads", "Downloads", "_build_downloads_tab",
         "Where saved VOD downloads land, and how they are organized: a "
         "Movies/Series tree Plex, Jellyfin and Kodi read without configuration, "
         "or one flat folder. Also the free-space floor — downloads stop before "
         "they fill the disk, either right away or after finishing whatever is "
         "already in flight."),
        ("interaction", "Interaction", "_build_interaction_tab",
         "What a double-click and a middle-click do on a channel row. These are "
         "shortcuts, not required setup — right-click any movie for a one-time "
         "override without changing either default."),
        ("playback", "Playback", "_build_playback_tab",
         "Which player StreamSelect uses, how aggressively it buffers, and when a movie "
         "or episode counts as \"watched\". If streams stutter or drop, the "
         "Buffering profile here is the first thing to try. Auto-reconnect is always on."),
        ("recording", "Recording", "_build_recording_tab",
         "The default start/end padding a scheduled recording gets when you "
         "record a programme from the guide — signed, so trimming a pregame hour "
         "off the start is as valid as running over at the end. Stored per "
         "recording; this is only the default a new one starts from."),
    )),
    ("Finding things", (
        ("content", "Content", "_build_content_tab",
         "What the library is allowed to show you. Adult content is hidden by "
         "default; this is where that is changed. While it is hidden, a category "
         "made up entirely of flagged channels will look empty — the channel list "
         "says when that is why."),
        ("recommendations", "Recommendations", "_build_recommendations_tab",
         "Steering dials for the Recommendations engine: the movie/series mix and "
         "how much weight genre, director, cast, and keywords carry. Every dial "
         "ships at a sane default, so an untouched tab is fine."),
        ("recipes", "Recipes", "_build_recipes_tab",
         "Which years the Decade tile offers one by one besides whole decades, and "
         "how a series' first and last year are decided: from its episodes' air "
         "dates or the years in its name, and whether a show with an episode this "
         "year is still running."),
        ("signal", "Signal checking", "_build_signal_tab",
         "How StreamSelect decides an event stream is dead air rather than a picture, "
         "and what it does with the ones that are. A check spends a provider "
         "connection, so it never runs while you are watching something."),
        ("sports", "Sports", "_build_sports_tab", SPORTS_HELP),
    )),
    ("Alerts", (
        ("tray", "System Tray", "_build_tray_tab",
         "Whether closing the window leaves StreamSelect running in the system tray "
         "(the menu bar on macOS), and which alerts it then shows as system "
         "notifications. While it idles there it only reads what is already stored, "
         "so it never uses a connection to your sources."),
        ("alerts", "Watch Alerts", "_build_alerts_tab",
         "What the Watch Alerts section shows, and how often StreamSelect re-checks "
         "your watch list for new episodes. That check costs one connection to "
         "the source while it runs, so on an account limited to a single "
         "connection it competes with playback — which is why it defaults to "
         "once a day rather than hourly."),
    )),
    ("App & data", (
        ("interface", "Interface", "_build_interface_tab",
         "Search memory, how the channel list looks, source-refresh behavior "
         "and update checks. Which sidebar sections show, and Watch Alerts, "
         "have pages of their own."),
        ("metadata", "Metadata & API Keys", "_build_metadata_tab",
         "TMDb/OMDb API keys, how long fetched metadata is cached, and EPG guide "
         "refresh/notification timing. A TMDb key unlocks posters, cast, and plot "
         "details across your whole library."),
        ("sidebar", "Sidebar", "_build_sidebar_tab",
         "Which sections appear down the left, in what order, and how long something "
         "must play before History lists it. Changes take "
         "effect as soon as you click OK or Apply. Hiding a section does not "
         "lose anything — it stops being built, and comes back exactly as it "
         "was when you show it again."),
    )),
)
SECTIONS: tuple[tuple[str, str, str, str], ...] = tuple(
    section for _heading, sections in SECTION_GROUPS for section in sections)

#: Kept as the ``(id, label, builder)`` triples and the help mapping the rest of
#: the file — and the tests — already read. Derived, so they cannot drift from
#: the list above.
#:
#: Three elements, not two: this branch predates the Interface/Sidebar/Alerts
#: split, which added tests that unpack the builder name from here. Deriving a
#: pair silently changed a published shape and broke three of them.
_SECTIONS: tuple[tuple[str, str, str], ...] = tuple(
    (sid, label, builder) for sid, label, builder, _help in SECTIONS)
_SECTION_HELP: dict[str, str] = {
    sid: help_text for sid, _label, _builder, help_text in SECTIONS}


def _dial_or_none(value: float, default: float):
    """Return ``None`` when a dial still sits on its default, else the value.

    Storing ``None`` for an untouched dial keeps config free of numbers the user
    never chose — and lets a future change to the shipped default reach everyone
    who never overrode it.
    """
    return None if abs(float(value) - float(default)) < 1e-9 else value


class SettingsDialog(SettingsTabsMixin, SettingsMetadataTabMixin, SettingsDownloadsTabMixin, SettingsRecordingTabMixin,
                     SettingsTrayTabMixin, QDialog):
    """Modal settings dialog: left-nav sections, center controls, right contextual help.

    Five sections — Playback, Interaction, Recommendations, Metadata & API Keys,
    Interface — same labels/order as the old tab bar; each section's widgets are
    built by the same ``_build_*_tab()`` methods as before (unchanged, now living
    in :class:`~streamselect.gui.settings_dialog_tabs.SettingsTabsMixin`), hosted as
    pages of a :class:`~streamselect.gui.three_panel_section_nav.ThreePanelSectionNav`
    instead of ``QTabWidget`` tabs.
    """

    # Emitted by BOTH Apply and OK. It used to be Apply-only, on the theory
    # that OK closes so the host can just re-apply afterwards — and the host
    # did, from a hand-written list that named three of the five connected
    # handlers. Row density, poster thumbnails, platform-name style and
    # collapse-variants were all saved by OK and then never applied, so the
    # setting looked dead until something else re-rendered the list.
    settings_applied = pyqtSignal()
    check_updates_requested = pyqtSignal()  # "Check for updates now" clicked (Interface → Updates)
    # Metadata tab TMDb/OMDb "Test" buttons: (provider_name, (success, message)) —
    # emitted by the executor worker (streamselect/gui/settings_dialog_tabs.py), the
    # connected slot is the only code that touches the result-badge widgets
    # (Qt threading rule — signals only, main thread renders).
    _provider_test_ready = pyqtSignal(str, object)

    def __init__(self, config: Config, parent=None, executor=None):
        """Construct the dialog.

        Args:
            config: App config (read/written in place by ``_load_values``/``_save_values``).
            parent: Parent widget.
            executor: Shared ``ThreadPoolExecutor`` (``MainWindow.executor``) used by
                the TMDb/OMDb "Test" buttons (Metadata tab) to run
                ``test_connection()`` off the UI thread. ``None`` disables the Test
                buttons (they show a tooltip explaining why) rather than crashing —
                covers callers/tests that construct the dialog without one.
        """
        super().__init__(parent)
        self.config = config
        self._executor = executor
        self.setWindowTitle("Settings")
        self.setMinimumWidth(SETTINGS_MIN_WIDTH)
        self.setModal(True)
        self._pending_setting: tuple[int, str] | None = None
        self._setup_ui()
        self._provider_test_ready.connect(self._on_provider_test_ready)
        self._load_values()
        self._restore_dialog_geometry()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        self._nav = ThreePanelSectionNav()
        self._help = SettingsHelp(self._nav, _SECTION_HELP, self)
        # A page that is not offered is still built: its controls are loaded and
        # saved like every other, so its settings survive untouched.
        self._unlisted_pages = []
        for heading, sections in SECTION_GROUPS:
            listed = [(sid, label, getattr(self, builder)()) for sid, label, builder, _help in sections]
            for page in (page for _sid, _label, page in listed):
                _align_label_columns(page)
                _fit_value_boxes(page)
            offered = []
            for entry in listed:
                hidden = entry[0] in _gates.CAPTURE_SETTINGS_PAGES and not _gates.offered(entry[0])
                (self._unlisted_pages if hidden else offered).append(entry[2] if hidden else entry)
            if offered:
                self._nav.add_heading(heading)
            for section_id, label, page in offered:
                self._nav.add_section(section_id, label, page)
        layout.addWidget(self._nav, 1)

        # Restore the last-selected section with signals blocked so it doesn't
        # fire _on_section_changed (the project rules: signal blocking during UI state
        # restoration); connect() happens in a separate pass right after.
        saved_row = getattr(self.config, "settings_dialog_section", 0)
        initial_row = saved_row if 0 <= saved_row < self._nav.count() else 0
        self._nav.set_current_row(initial_row, block_signal=True)
        self._nav.sectionChanged.connect(self._on_section_changed)

        layout.addWidget(dialog_buttons(self, on_ok=self._accept, apply=self._apply))
        self._fit_widest_page(layout)

    def _fit_widest_page(self, layout) -> None:
        """Minimum width = nav + the widest page + help, MEASURED: with the theme's
        fonts a fixed 900 left Playback 18 px short and Sports far shorter, and a page
        laid out below its minimum draws labels under their values (owner, 2026-11-22)."""
        nav = self._nav
        pages = [nav.stack.widget(i).widget() for i in range(nav.stack.count())]
        widest = max((p.minimumSizeHint().width() for p in pages), default=0)
        scrollbar = self.style().pixelMetric(self.style().PixelMetric.PM_ScrollBarExtent)
        m = layout.contentsMargins()
        need = (nav.nav_column.sizeHint().width() + widest + scrollbar + nav.help_panel.width()
                + m.left() + m.right() + 4)
        self.setMinimumWidth(max(SETTINGS_MIN_WIDTH, need))

    def _on_section_changed(self, row: int) -> None:
        """Remember the section. Does NOT write config — ``done()`` does that.

        It used to ``save()`` on every click, and a full ``Config.save()`` is
        not cheap: it serialises 299 keys to YAML and copies the whole file to
        ``.bak`` first. On a user's config that is 129 KB written twice, per
        click, on the main thread — measured at 14 ms on an idle machine and
        **55-93 ms** in their running app, where it competes with everything
        else. Their log shows six of them inside sixteen seconds simply from
        walking down the section list, and then a seventh for the OK.

        Splitting Interface into three pages made that worse rather than
        better: more sections, more clicks, more whole-file rewrites.

        Nothing is lost by waiting. ``done()`` runs ``_persist_dialog_state``
        on EVERY close path — OK, Cancel and the window button alike — so the
        selection is still remembered; it is written once instead of once per
        click. The only case that changes is a crash with the dialog open,
        which forgets which row was selected.
        """
        self.config.settings_dialog_section = row

    def select_section_by_label(self, label_substring: str) -> bool:
        """Select the section whose label contains *label_substring* (case-insensitive).

        Delegates to ``ThreePanelSectionNav.select_by_label`` — kept as a
        ``SettingsDialog`` method (rather than requiring callers to reach into
        ``self._nav``) so the ``settings:<tab>`` deep link
        (``MainWindow.open_settings``) has one stable call site across the
        QTabWidget → left-nav rework.
        """
        return self._nav.select_by_label(label_substring)

    def select_setting(self, label_substring: str, setting: str) -> bool:
        """Open at one setting: its section selected, its row scrolled to and tinted,
        its explanation in the help column (the ``settings:<tab>/<setting>`` link).

        *setting* is the control's object name or part of its name on the page. Before
        the dialog is on screen the jump waits for it, since a row has no position yet.
        """
        want = label_substring.strip().lower()
        index = next((i for i in range(self._nav.count()) if want in self._nav.label(i).lower()), -1)
        if index < 0:
            return False
        if not self.isVisible():
            self._nav.set_current_row(index)
            self._pending_setting = (index, setting)
            return any(setting.lower() in e.title.lower() or e.control.objectName() == setting
                       for e in self._help.entries(index))
        return self._help.select_setting(index, setting)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        pending, self._pending_setting = self._pending_setting, None
        if pending is not None:
            QTimer.singleShot(0, lambda: self._help.select_setting(*pending))

    def _restore_dialog_geometry(self) -> None:
        """Resize to the last-persisted size (or the shipped default)."""
        width = getattr(self.config, "settings_dialog_width", SETTINGS_MIN_WIDTH)
        height = getattr(self.config, "settings_dialog_height", 600)
        self.resize(max(int(width), self.minimumWidth()), max(int(height), 1))

    def _persist_dialog_state(self) -> None:
        """Write current size + selected section to config (called on any close)."""
        self.config.settings_dialog_width = self.width()
        self.config.settings_dialog_height = self.height()
        row = self._nav.current_row()
        if row >= 0:
            self.config.settings_dialog_section = row
        self.config.save()

    def done(self, result: int) -> None:
        """Persist ephemeral dialog UI state (size + section) on any close path —
        OK, Cancel, or the window's close button — independent of whether Settings
        values themselves were saved via Apply/OK."""
        if hasattr(self, "_nav"):
            self._persist_dialog_state()
        super().done(result)

    def _load_values(self):
        """Populate widgets from current config."""
        c = self.config

        # Playback
        mode_idx = 0 if c.player_mode == "single-instance" else 1
        self._player_mode_combo.setCurrentIndex(mode_idx)

        self._autoplay_check.setChecked(c.autoplay_season_episodes)

        # Interaction
        resume_mode = getattr(c, "playback_resume_mode", "resume")
        adult_idx = self._adult_mode_combo.findData(
            getattr(self.config, "filter_adult_mode", "hide")
        )
        self._adult_mode_combo.setCurrentIndex(
            adult_idx if adult_idx >= 0 else self._adult_mode_combo.findData("hide")
        )

        live_refresh_idx = self._live_refresh_mode_combo.findData(
            getattr(self.config, "live_refresh_mode", "manual")
        )
        self._live_refresh_mode_combo.setCurrentIndex(
            live_refresh_idx if live_refresh_idx >= 0
            else self._live_refresh_mode_combo.findData("manual")
        )
        self._event_alert_lead_spin.setValue(self.config.event_alert_lead_minutes)
        self._sports_page.load(c)

        # PLAT-1 — Content ▸ Discover shelves. getattr with the model default,
        # so a config written before this field existed loads rather than raises.
        self._platform_shelf_min_spin.setValue(int(getattr(
            self.config, "discover_platform_shelf_min_titles", 50)))

        # Signal checking. Percentages are stored as fractions and shown as
        # whole numbers — nobody thinks in 0.5 of a sample.
        #
        # Plain attribute access, not getattr-with-a-default. pydantic fills
        # every declared default when the file is read, and Config._rewrite_if_
        # stale writes the completed file back the first time a key is absent,
        # so an older config has healed before this runs. A default repeated at
        # the call site would be a second, silently-diverging copy of the one
        # in the model.
        self._signal_sample_spin.setValue(int(c.signal_sample_seconds))
        self._signal_black_spin.setValue(int(round(c.signal_black_fraction * 100)))
        self._signal_pixel_spin.setValue(
            int(round(c.signal_black_pixel_threshold * 100)))
        self._signal_freeze_spin.setValue(int(c.signal_freeze_seconds))
        self._hide_dead_check.setChecked(bool(c.hide_dead_events))
        self._signal_streak_spin.setValue(int(c.signal_dead_streak_to_hide))

        resume_idx = self._resume_mode_combo.findData(resume_mode)
        self._resume_mode_combo.setCurrentIndex(
            resume_idx if resume_idx >= 0 else self._resume_mode_combo.findData("resume")
        )

        mc_action = getattr(c, "middle_click_action", DEFAULT_MIDDLE_CLICK_ACTION)
        mc_idx = self._middle_click_combo.findData(mc_action)
        self._middle_click_combo.setCurrentIndex(
            mc_idx if mc_idx >= 0
            else self._middle_click_combo.findData(DEFAULT_MIDDLE_CLICK_ACTION)
        )

        self._prompt_after_autoplay_check.blockSignals(True)
        self._prompt_after_autoplay_check.setChecked(
            getattr(c, "prompt_after_autoplay", True)
        )
        self._prompt_after_autoplay_check.blockSignals(False)
        _load_ask_hours(self, c)
        self._watch_threshold_spin.setValue(
            int(round(getattr(c, "watch_complete_threshold", 0.9) * 100))
        )
        self._watch_partial_spin.setValue(
            int(round(getattr(c, "watch_partial_threshold", 0.10) * 100))
        )
        self._close_player_check.setChecked(c.close_player_when_finished)
        self._timeout_spin.setValue(c.network_timeout)
        self._reconnect_spin.setValue(c.reconnect_attempts)
        retry_on = bool(getattr(c, "stream_retry_checks_enabled", False))
        self._stream_retry_checks_check.setChecked(retry_on)
        self._recheck_failed_on_refresh_check.setEnabled(retry_on)
        self._recheck_failed_on_refresh_check.setChecked(
            getattr(c, "recheck_failed_on_refresh", True)
        )

        # Recording — stored in seconds, shown in minutes.
        self._rec_pad_start_spin.setValue(
            int(round(c.recording_pad_start_seconds / 60)))
        self._rec_pad_end_spin.setValue(int(round(c.recording_pad_end_seconds / 60)))
        self._rec_failover_spin.setValue(int(c.recording_failover_seconds))
        self._rec_prefer_games_combo.setCurrentIndex(int(bool(c.recording_clash_prefer_games)))

        buf_idx = self._buffer_combo.findData(c.buffer_profile)
        self._buffer_combo.setCurrentIndex(buf_idx if buf_idx >= 0 else self._buffer_combo.findData("modest"))

        self._user_agent_view.setText(stream_user_agent())

        self._mpv_args_input.setText(" ".join(c.mpv_extra_args))
        self._normalize_volume_check.setChecked(getattr(c, "normalize_volume", False))
        self._live_subtitles_off_check.setChecked(c.live_subtitles_off)
        downmix_idx = self._audio_downmix_combo.findData(getattr(c, "audio_downmix", "auto"))
        self._audio_downmix_combo.setCurrentIndex(max(downmix_idx, 0))
        decoder_idx = self._video_decoder_combo.findData(getattr(c, "video_decoder", "auto"))
        self._video_decoder_combo.setCurrentIndex(max(decoder_idx, 0))
        self._right_click_combo.setCurrentIndex(
            max(self._right_click_combo.findData(c.player_right_click), 0))
        self._prebuffer_check.setChecked(getattr(c, "prebuffer_before_play", False))
        self._prebuffer_wait_spin.setValue(getattr(c, "prebuffer_wait_secs", 10))
        self._override_all_check.setChecked(getattr(c, "mpv_args_override_all", False))
        self._split_check.setChecked(getattr(c, "split_streams_by_source", False))

        # Downloads
        self._download_dir_input.setText(
            str(getattr(c, "download_dir", None) or app_paths.default_library_dir()))
        dl_layout_idx = self._download_layout_combo.findData(
            getattr(c, "download_layout", "tree"))
        self._download_layout_combo.setCurrentIndex(
            dl_layout_idx if dl_layout_idx >= 0
            else self._download_layout_combo.findData("tree")
        )
        self._download_floor_spin.setValue(
            float(getattr(c, "download_free_space_floor_gb", 10.0) or 0.0))
        dl_policy_idx = self._download_policy_combo.findData(
            getattr(c, "download_space_policy", "finish_current"))
        self._download_policy_combo.setCurrentIndex(
            dl_policy_idx if dl_policy_idx >= 0
            else self._download_policy_combo.findData("finish_current")
        )

        # Recommendations — every dial falls back to the engine's own default.
        rec = RecScoringSettings.from_config(c)
        saved_mix = getattr(c, "rec_media_mix", None)
        for widget, value in (
            (self._rec_mix_auto_check, saved_mix is None),
            (self._rec_mix_spin, 50 if saved_mix is None else int(round(float(saved_mix) * 100))),
            (self._rec_genre_spin, rec.genre_weight),
            (self._rec_director_spin, rec.director_weight),
            (self._rec_actor_spin, rec.actor_weight),
            (self._rec_keyword_spin, rec.keyword_weight),
            (self._rec_actor_support_spin, rec.actor_min_support),
            (self._rec_diversity_spin, rec.people_diversity_decay),
            (self._rec_impression_spin, int(round(rec.impression_decay * 100))),
            (self._rec_liked_cap_spin, rec.liked_cap),
        ):
            widget.blockSignals(True)
            if isinstance(widget, QCheckBox):
                widget.setChecked(value)
            else:
                widget.setValue(value)
            widget.blockSignals(False)
        # Signals were blocked during the restore, so sync the dependent state by hand.
        self._on_rec_mix_auto_toggled(self._rec_mix_auto_check.isChecked())
        self._on_rec_mix_value_changed(self._rec_mix_spin.value())

        # Search
        self._remember_search_check.blockSignals(True)
        self._remember_search_check.setChecked(getattr(c, "remember_search", True))
        self._remember_search_check.blockSignals(False)

        # Sources
        self._refresh_all_inactive_check.blockSignals(True)
        self._refresh_all_inactive_check.setChecked(
            getattr(c, "refresh_all_includes_inactive", False)
        )
        self._refresh_all_inactive_check.blockSignals(False)
        _settings_subscription.load(self, c)

        # Updates
        self._update_check_enabled_check.blockSignals(True)
        self._update_check_enabled_check.setChecked(
            getattr(c, "update_check_enabled", True)
        )
        self._update_check_enabled_check.blockSignals(False)
        self._load_tray_values(c)

        # EPG
        epg_idx = self._epg_interval_combo.findData(c.epg_default_refresh_interval)
        self._epg_interval_combo.setCurrentIndex(epg_idx if epg_idx >= 0 else 0)
        self._epg_hide_older_spin.setValue(
            getattr(c, "epg_browse_hide_older_than_hours", 0)
        )
        scrub_inc = getattr(c, "epg_scrubber_increment_minutes", 30)
        scrub_idx = self._epg_scrubber_increment_combo.findData(scrub_inc)
        if scrub_idx < 0:
            scrub_idx = self._epg_scrubber_increment_combo.findData(30)
        self._epg_scrubber_increment_combo.setCurrentIndex(max(scrub_idx, 0))
        self._epg_notify_minutes_spin.setValue(
            getattr(c, "epg_notification_minutes_before", 15)
        )
        self._epg_runout_spin.setValue(int(c.epg_refresh_before_runout_minutes))
        self._epg_auto_refresh_check.setChecked(
            getattr(c, "epg_auto_refresh", True)
        )

        # Metadata
        self._meta_enabled_check.setChecked(c.metadata_enabled)
        self._meta_autofetch_check.setChecked(c.metadata_auto_fetch)
        self._cache_ttl_spin.setValue(c.metadata_cache_ttl_days)
        self._cache_old_ttl_spin.setValue(c.metadata_old_content_ttl_days)
        self._tmdb_key_input.setText(c.metadata_tmdb_api_key)
        self._tmdb_lang_input.setText(c.metadata_tmdb_language)
        self._omdb_key_input.setText(c.metadata_omdb_api_key)

        # Sidebar
        ordered = list(c.sidebar_sections or _ALL_SIDEBAR_SECTIONS)
        visible = set(c.sidebar_visible_sections or _ALL_SIDEBAR_SECTIONS)
        # Append any known sections not yet in the saved order (e.g. new sections added after install)
        for sid in _ALL_SIDEBAR_SECTIONS:
            if sid not in ordered:
                ordered.append(sid)
        self._sidebar_list.clear()
        for sid in ordered:
            if sid in _gates.CAPTURE_SIDEBAR_SECTIONS and not _gates.offered(sid):
                continue
            label = _SIDEBAR_SECTION_LABELS.get(sid, sid)
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, sid)
            item.setCheckState(
                Qt.CheckState.Checked if sid in visible else Qt.CheckState.Unchecked
            )
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            self._sidebar_list.addItem(item)
        _fit_list_to_rows(self._sidebar_list)

        # Appearance
        self._theme_combo.blockSignals(True)
        _load_theme_combo(self._theme_combo, c)
        self._theme_combo.blockSignals(False)
        self._text_size_combo.blockSignals(True)
        load_text_size(self._text_size_combo, c)
        self._text_size_combo.blockSignals(False)
        load_time_format(self._time_format_combo, self._date_format_combo, c)

        # Channel List
        self._channel_density_combo.blockSignals(True)
        _load_channel_density(self._channel_density_combo, c)
        self._channel_density_combo.blockSignals(False)
        self._sidebar_density_combo.blockSignals(True)
        _load_sidebar_density(self._sidebar_density_combo, c)
        self._sidebar_density_combo.blockSignals(False)
        self._history_min_spin.setValue(c.history_min_minutes)
        self._alerts_show_idle_check.setChecked(
            getattr(c, "alerts_show_idle_items", False)
        )
        self._series_interval_spin.setValue(
            int(getattr(c, "series_monitor_interval_minutes", 60) or 0)
        )
        self._platform_name_style_combo.blockSignals(True)
        _load_platform_name_style(self._platform_name_style_combo, c)
        self._platform_name_style_combo.blockSignals(False)
        self._poster_cache_spin.blockSignals(True)
        self._poster_cache_spin.setValue(int(getattr(c, "image_cache_max_size_mb", 1024) or 0))
        self._poster_cache_spin.blockSignals(False)
        for combo, value in ((self._series_years_source_combo, getattr(c, "series_years_source", "episodes")),
                             (self._series_latest_this_year_combo,
                              getattr(c, "series_latest_episode_this_year", "running")),
                             (self._recipe_years_combo, getattr(c, "recipe_single_years", "decade"))):
            combo.blockSignals(True)
            combo.setCurrentIndex(max(0, combo.findData(value)))
            combo.blockSignals(False)
        self._recipe_years_spin.setValue(int(getattr(c, "recipe_single_years_count", 3) or 3))
        self._sync_recipe_years_spin()
        self._channel_thumbnails_check.blockSignals(True)
        self._channel_thumbnails_check.setChecked(
            getattr(c, "channel_list_thumbnails", True)
        )
        self._channel_thumbnails_check.blockSignals(False)
        self._collapse_variants_check.blockSignals(True)
        self._collapse_variants_check.setChecked(
            getattr(c, "collapse_variants_in_list", False)
        )
        self._collapse_variants_check.blockSignals(False)
        self._menu_auto_hide_check.blockSignals(True)
        self._menu_auto_hide_check.setChecked(
            getattr(c, "menu_bar_auto_hide", False)
        )
        self._menu_auto_hide_check.blockSignals(False)

    def _save_values(self):
        """Write widget values back to config and persist."""
        c = self.config

        # Playback
        c.player_mode = (
            "single-instance" if self._player_mode_combo.currentIndex() == 0
            else "multiple-instances"
        )
        c.autoplay_season_episodes = self._autoplay_check.isChecked()
        c.prompt_after_autoplay = self._prompt_after_autoplay_check.isChecked()
        c.autoplay_prompt_night_only = bool(self._autoplay_when_combo.currentData())
        c.autoplay_prompt_hours = (f"{self._autoplay_from_time.time().toString('HH:mm')}-"
                                   f"{self._autoplay_until_time.time().toString('HH:mm')}")
        c.watch_complete_threshold = self._watch_threshold_spin.value() / 100.0
        c.watch_partial_threshold = self._watch_partial_spin.value() / 100.0
        c.close_player_when_finished = self._close_player_check.isChecked()
        c.network_timeout = self._timeout_spin.value()
        c.reconnect_attempts = self._reconnect_spin.value()
        c.recheck_failed_on_refresh = self._recheck_failed_on_refresh_check.isChecked()
        c.stream_retry_checks_enabled = self._stream_retry_checks_check.isChecked()

        # Recording
        c.recording_pad_start_seconds = self._rec_pad_start_spin.value() * 60
        c.recording_pad_end_seconds = self._rec_pad_end_spin.value() * 60
        c.recording_failover_seconds = self._rec_failover_spin.value()
        c.recording_clash_prefer_games = bool(self._rec_prefer_games_combo.currentData())
        c.buffer_profile = self._buffer_combo.currentData()
        # Reset to "auto" so the buffer_profile (now the sole buffer control) takes effect;
        # an explicit byte size in default_cache_size would bypass the profile entirely.
        c.default_cache_size = "auto"

        raw_args = self._mpv_args_input.text().strip()
        c.mpv_extra_args = raw_args.split() if raw_args else []
        c.normalize_volume = self._normalize_volume_check.isChecked()
        c.live_subtitles_off = self._live_subtitles_off_check.isChecked()
        c.audio_downmix = self._audio_downmix_combo.currentData()
        c.video_decoder = self._video_decoder_combo.currentData()
        c.player_right_click = self._right_click_combo.currentData()
        c.prebuffer_before_play = self._prebuffer_check.isChecked()
        c.prebuffer_wait_secs = self._prebuffer_wait_spin.value()
        c.mpv_args_override_all = self._override_all_check.isChecked()
        c.split_streams_by_source = self._split_check.isChecked()

        # Interaction
        c.playback_resume_mode = self._resume_mode_combo.currentData() or "resume"
        c.filter_adult_mode = self._adult_mode_combo.currentData() or "hide"
        c.live_refresh_mode = self._live_refresh_mode_combo.currentData() or "manual"
        c.event_alert_lead_minutes = self._event_alert_lead_spin.value()
        self._sports_page.save(c)
        c.discover_platform_shelf_min_titles = self._platform_shelf_min_spin.value()

        # Downloads — read live by download_manager.py on every scheduler
        # step (library_dir/_space_shortfall), so nothing here needs an
        # APPLY hook the way series_monitor_interval_minutes does.
        c.download_dir = (self._download_dir_input.text().strip()
                          or str(app_paths.default_library_dir()))
        c.download_layout = self._download_layout_combo.currentData() or "tree"
        c.download_free_space_floor_gb = self._download_floor_spin.value()
        c.download_space_policy = (
            self._download_policy_combo.currentData() or "finish_current")

        c.signal_sample_seconds = self._signal_sample_spin.value()
        c.signal_black_fraction = self._signal_black_spin.value() / 100.0
        c.signal_black_pixel_threshold = self._signal_pixel_spin.value() / 100.0
        # A freeze longer than the sample can never be observed, so it is
        # clamped rather than saved as a setting that silently does nothing.
        c.signal_freeze_seconds = min(self._signal_freeze_spin.value(),
                                      c.signal_sample_seconds)
        c.hide_dead_events = self._hide_dead_check.isChecked()
        c.signal_dead_streak_to_hide = self._signal_streak_spin.value()
        c.middle_click_action = (
            self._middle_click_combo.currentData() or DEFAULT_MIDDLE_CLICK_ACTION
        )

        # Recommendations — a dial left at its default is stored as None so it keeps
        # tracking the engine default instead of freezing today's number.
        defaults = RecScoringSettings()
        c.rec_media_mix = (
            None if self._rec_mix_auto_check.isChecked()
            else self._rec_mix_spin.value() / 100.0
        )
        c.rec_weight_genre = _dial_or_none(self._rec_genre_spin.value(), defaults.genre_weight)
        c.rec_weight_director = _dial_or_none(
            self._rec_director_spin.value(), defaults.director_weight)
        c.rec_weight_actor = _dial_or_none(self._rec_actor_spin.value(), defaults.actor_weight)
        c.rec_weight_keyword = _dial_or_none(
            self._rec_keyword_spin.value(), defaults.keyword_weight)
        c.rec_actor_min_support = _dial_or_none(
            self._rec_actor_support_spin.value(), defaults.actor_min_support)
        c.rec_people_diversity_decay = _dial_or_none(
            self._rec_diversity_spin.value(), defaults.people_diversity_decay)
        c.rec_impression_decay = _dial_or_none(
            self._rec_impression_spin.value() / 100.0, defaults.impression_decay)
        c.rec_liked_cap = _dial_or_none(self._rec_liked_cap_spin.value(), defaults.liked_cap)

        # Search
        c.remember_search = self._remember_search_check.isChecked()

        # Sources
        c.refresh_all_includes_inactive = self._refresh_all_inactive_check.isChecked()
        _settings_subscription.save(self, c)

        # Updates
        c.update_check_enabled = self._update_check_enabled_check.isChecked()

        # System Tray
        self._save_tray_values(c)

        # EPG
        epg_val = self._epg_interval_combo.currentData()
        if epg_val:
            c.epg_default_refresh_interval = epg_val
        c.epg_browse_hide_older_than_hours = self._epg_hide_older_spin.value()
        scrub_inc_val = self._epg_scrubber_increment_combo.currentData()
        if scrub_inc_val:
            c.epg_scrubber_increment_minutes = scrub_inc_val
        c.epg_notification_minutes_before = self._epg_notify_minutes_spin.value()
        c.epg_refresh_before_runout_minutes = self._epg_runout_spin.value()
        c.epg_auto_refresh = self._epg_auto_refresh_check.isChecked()

        # Metadata
        c.metadata_enabled = self._meta_enabled_check.isChecked()
        c.metadata_auto_fetch = self._meta_autofetch_check.isChecked()
        c.metadata_cache_ttl_days = self._cache_ttl_spin.value()
        c.metadata_old_content_ttl_days = self._cache_old_ttl_spin.value()
        c.metadata_tmdb_api_key = self._tmdb_key_input.text().strip()
        c.metadata_tmdb_language = self._tmdb_lang_input.text().strip()
        c.metadata_omdb_api_key = self._omdb_key_input.text().strip()

        # Sidebar
        new_order = []
        new_visible = []
        for i in range(self._sidebar_list.count()):
            item = self._sidebar_list.item(i)
            sid = item.data(Qt.ItemDataRole.UserRole)
            new_order.append(sid)
            if item.checkState() == Qt.CheckState.Checked:
                new_visible.append(sid)
        # Sections not offered right now keep the place and visibility they had.
        old_order = list(c.sidebar_sections or [])
        old_visible = set(c.sidebar_visible_sections or old_order)
        for sid in old_order:
            if sid in _gates.CAPTURE_SIDEBAR_SECTIONS and sid not in new_order:
                new_order.insert(min(old_order.index(sid), len(new_order)), sid)
                if sid in old_visible:
                    new_visible.append(sid)
        # Appearance
        _save_theme_combo(self._theme_combo, c)
        save_text_size(self._text_size_combo, c)
        save_time_format(self._time_format_combo, self._date_format_combo, c)

        # Channel List
        _save_channel_density(self._channel_density_combo, c)
        _save_sidebar_density(self._sidebar_density_combo, c)
        c.history_min_minutes = self._history_min_spin.value()
        # The same key Manage Watch Alerts writes, so the two switches are one
        # setting seen from two places rather than two that can disagree.
        c.alerts_show_idle_items = self._alerts_show_idle_check.isChecked()
        # APPLIED by the host on settings_applied: MainWindow re-arms the timer
        # via SeriesMonitorManager.start_scheduler(), which re-reads this value.
        # Written here only — a setting that saves without applying is the
        # failure this codebase has already had (see the Settings OK note).
        c.series_monitor_interval_minutes = self._series_interval_spin.value()
        _save_platform_name_style(self._platform_name_style_combo, c)
        c.channel_list_thumbnails = self._channel_thumbnails_check.isChecked()
        # APPLIED by the host on settings_applied (_apply_image_cache_setting).
        c.image_cache_max_size_mb = self._poster_cache_spin.value()
        # Read when a series is opened (main_window_series), so saving is applying.
        c.series_years_source = self._series_years_source_combo.currentData()
        c.series_latest_episode_this_year = self._series_latest_this_year_combo.currentData()
        # Read each time Recipes renders its Decade tile.
        c.recipe_single_years = self._recipe_years_combo.currentData()
        c.recipe_single_years_count = self._recipe_years_spin.value()
        # Written like every other setting; APPLIED by the host on
        # settings_applied (MainWindow connects apply_menu_bar_auto_hide).
        # Reaching for self.parent() here instead would both bypass that
        # established seam and break every test that builds this dialog via
        # __new__ — PyQt raises on any QWidget method there.
        c.menu_bar_auto_hide = self._menu_auto_hide_check.isChecked()

        c.sidebar_sections = new_order
        c.sidebar_visible_sections = new_visible

        c.save()
        logger.info("Settings saved")

    def _build_sports_tab(self) -> SportsSettingsPage:
        """Settings ▸ Sports (gui/settings_sports_tab.py)."""
        self._sports_page = SportsSettingsPage()
        self._sports_page.lengthEdited.connect(self._offer_length_tip)
        return self._sports_page

    def _offer_length_tip(self, row: QWidget) -> None:
        """The first time a game's length is changed: say the value is kept (TQ3)."""
        from streamselect.gui.just_in_time_tips import show_tip_once
        show_tip_once(self, "sports_length", row)

    def _apply(self):
        self._save_values()
        self.settings_applied.emit()

    def _accept(self):
        """OK = Apply + close. Anything less makes OK the weaker button."""
        self._apply()
        self.accept()
