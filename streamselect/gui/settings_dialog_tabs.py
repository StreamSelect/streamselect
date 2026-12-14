"""SettingsDialog's section-content builders, mixed into ``SettingsDialog`` (which owns
the three-panel shell and ``_load_values``/``_save_values``), so ``self._player_mode_combo``
etc. are the dialog's own attributes.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QWidget,
    QFormLayout, QComboBox, QCheckBox, QDoubleSpinBox, QSpinBox, QLineEdit,
    QPushButton, QLabel, QGroupBox, QListWidget, QTimeEdit,
)

from streamselect.core.media_mix import format_media_share
from streamselect.core.preference_engine import RecScoringSettings
from streamselect.gui.settings_text_size import add_text_size_row
from streamselect.gui.time_display_settings import add_time_format_rows
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui import theme_palettes
from streamselect.gui.middle_click_actions import MIDDLE_CLICK_ACTIONS
from streamselect.gui.settings_network_group import build_network_group
from streamselect.gui.settings_player_rows import RIGHT_CLICK_OPTIONS, RIGHT_CLICK_TIP, add_player_rows
from streamselect.gui import settings_subscription as _settings_subscription

# Channel-list row densities — single source of truth. It lives HERE, and
# settings_dialog re-exports it, because that import can only point one way.
_CHANNEL_DENSITY_CHOICES: tuple[tuple[str, str], ...] = (
    ("Comfy (two lines)", "comfy"),
    ("Comfy+ (with description)", "comfy_plus"),
    ("Compact (one line)", "compact"),
)

# Sidebar row shape (gui.chip_row). Compact is first AND the default: vertical space is
# scarcest — ~20px a row against comfortable's ~37px, about twice the entries.
_SIDEBAR_DENSITY_CHOICES: tuple[tuple[str, str], ...] = (
    ("Compact (one line, with chips)", "compact"),
    ("Comfortable (two lines)", "comfortable"),
)

# Platform chip name style — re-exported by settings_dialog, same reason.
_PLATFORM_NAME_STYLE_CHOICES: tuple[tuple[str, str], ...] = (
    ("Auto (full name in Comfy, short code in Compact)", "auto"),
    ("Full name", "full"),
    ("Short code", "short"),
)


class SettingsTabsMixin:
    """The five ``_build_*_tab()`` section builders + their direct UI callbacks."""

    def _sync_ask_row(self, *_args) -> None:
        """"Ask how many episodes you watched": the when-choice and the hours follow it,
        and the hours only matter for "only between"."""
        on = self._prompt_after_autoplay_check.isChecked()
        self._autoplay_when_combo.setEnabled(on)
        night = bool(self._autoplay_when_combo.currentData())
        for edit in (self._autoplay_from_time, self._autoplay_until_time):
            edit.setEnabled(on and night)

    def _build_playback_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(16)
        layout.setContentsMargins(12, 12, 12, 12)

        player_group = QGroupBox("Player")
        player_form = QFormLayout(player_group)
        player_form.setSpacing(6)  # the page has a height ceiling, and this form is most of it

        self._player_mode_combo = QComboBox()
        self._player_mode_combo.addItems(["Single instance", "Multiple instances"])
        self._player_mode_combo.setToolTip("Single instance plays everything in one player window, "
            "replacing what is on. Multiple instances opens a new window for each play. Queues "
            "and autoplay need a single instance.")
        player_form.addRow("Player mode:", self._player_mode_combo)

        self._autoplay_check = QCheckBox("Autoplay next episode when playing from a season")
        self._autoplay_check.setToolTip("Playing an episode queues the rest of its season, so the "
            "next one starts when it ends.")
        player_form.addRow(self._autoplay_check)


        threshold_row = QHBoxLayout()
        self._watch_threshold_spin = QSpinBox()
        self._watch_threshold_spin.setRange(50, 100)
        self._watch_threshold_spin.setSuffix("%")
        self._watch_threshold_spin.setToolTip(
            "How much of a movie or episode must be watched before it counts as finished.\n"
            "Shows ✓ in the channel list and a Watched badge in the Discover view."
        )
        threshold_row.addWidget(self._watch_threshold_spin)
        threshold_row.addStretch()
        player_form.addRow("Mark as watched at:", threshold_row)

        partial_threshold_row = QHBoxLayout()
        self._watch_partial_spin = QSpinBox()
        self._watch_partial_spin.setRange(1, 49)
        self._watch_partial_spin.setSuffix("%")
        self._watch_partial_spin.setToolTip(
            "Minimum amount watched before a progress glyph (◔ / ◐ / ◕) appears in the\n"
            "channel list and series view.\n"
            "Below this percentage the item is treated as untouched (no indicator shown)."
        )
        partial_threshold_row.addWidget(self._watch_partial_spin)
        partial_threshold_row.addStretch()
        player_form.addRow("Mark as partially-watched after:", partial_threshold_row)

        self._close_player_check = QCheckBox("Close player when stream finishes")
        self._close_player_check.setToolTip("Close the player window when a film or episode ends. "
            "Off: the player stays open on the last frame.")
        player_form.addRow(self._close_player_check)

        add_player_rows(self, player_form)

        self._prebuffer_check = QCheckBox("Pre-buffer before playing")
        self._prebuffer_check.setToolTip(
            "Wait until the buffer fills before starting — smoother start, slightly slower to begin."
        )

        prebuffer_wait_row = QHBoxLayout()
        prebuffer_wait_row.addWidget(self._prebuffer_check)
        prebuffer_wait_row.addWidget(QLabel("Wait:"))
        self._prebuffer_wait_spin = QSpinBox()
        self._prebuffer_wait_spin.setRange(1, 120)
        self._prebuffer_wait_spin.setSuffix(" s")
        self._prebuffer_wait_spin.setToolTip("How many seconds of content to buffer before starting.")
        prebuffer_wait_row.addWidget(self._prebuffer_wait_spin)
        prebuffer_wait_row.addStretch()
        player_form.addRow(prebuffer_wait_row)

        self._split_check = QCheckBox("Split streams — one player window per source")
        self._split_check.setToolTip(
            "When on, a stream from a different source opens in its own player window "
            "instead of replacing the current one. Each source still allows only one connection."
        )
        player_form.addRow(self._split_check)

        self._user_agent_view = QLineEdit()
        self._user_agent_view.setReadOnly(True)
        self._user_agent_view.setToolTip(
            "Sent when validating, diagnosing, and playing streams (shared across all three)."
        )
        player_form.addRow("HTTP User-Agent:", self._user_agent_view)

        layout.addWidget(player_group)

        layout.addWidget(build_network_group(self))

        mpv_group = QGroupBox("MPV Extra Arguments")
        mpv_layout = QVBoxLayout(mpv_group)
        mpv_layout.setSpacing(4)
        self._mpv_args_input = QLineEdit()
        self._mpv_args_input.setClearButtonEnabled(True)
        self._mpv_args_input.setPlaceholderText("--cache=yes --demuxer-max-bytes=50M")
        self._mpv_args_input.setToolTip("Extra flags for the mpv player, separated by spaces, "
            "added after StreamSelect's own. For advanced tuning only.")
        hint = QLabel(
            "Space-separated flags passed directly to mpv. "
            "The Diagnose tool's “Apply tuning” writes its recommended cache flags here."
        )
        hint.setWordWrap(True)
        _theme.style(hint, "META_HINT")
        mpv_layout.addWidget(self._mpv_args_input)
        mpv_layout.addWidget(hint)

        self._override_all_check = QCheckBox(
            "Override all — use only these flags (ignore profile, reconnect, User-Agent)"
        )
        self._override_all_check.setToolTip(
            "When enabled, mpv receives only the flags entered above.\n"
            "Warning: this bypasses the canonical User-Agent and auto-reconnect.\n"
            "Use only for advanced manual control."
        )
        mpv_layout.addWidget(self._override_all_check)
        layout.addWidget(mpv_group)

        layout.addStretch()
        return tab

    def _build_interaction_tab(self) -> QWidget:
        """Build the Interaction tab — how clicks on a channel row play it, and what a
        right click on the player window does.

        Double-click (``playback_resume_mode``) and middle-click
        (``middle_click_action``); the latter's combo is populated from the
        shared ``MIDDLE_CLICK_ACTIONS`` registry, so new actions appear here.
        """
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(16)
        layout.setContentsMargins(12, 12, 12, 12)

        click_group = QGroupBox("Channel row clicks")
        click_form = QFormLayout(click_group)
        click_form.setSpacing(8)

        self._resume_mode_combo = QComboBox()
        self._resume_mode_combo.addItem("Resume (when a saved position exists)", userData="resume")
        self._resume_mode_combo.addItem("Start from beginning", userData="beginning")
        self._resume_mode_combo.setToolTip(
            "What a bare double-click on a movie does when you've already started it.\n"
            "\n"
            "• Resume — pick up from your saved position when one exists (default).\n"
            "• Start from beginning — always start at the beginning.\n"
            "\n"
            "The details-pane Play button always starts from the beginning and Resume\n"
            "always resumes; right-click any movie for a one-time override without\n"
            "changing this setting."
        )
        click_form.addRow("Default double-click action:", self._resume_mode_combo)

        self._middle_click_combo = QComboBox()
        for action in MIDDLE_CLICK_ACTIONS:
            self._middle_click_combo.addItem(action.label, userData=action.key)
        self._middle_click_combo.setToolTip(
            "What a middle-click on a channel row does.\n"
            "\n"
            "• Resume from saved position — pick up where you left off (default).\n"
            "• Play with endless buffer — disk-backed maximum buffer for unstable streams.\n"
            "\n"
            "Independent of the double-click default above."
        )
        click_form.addRow("Middle-click action:", self._middle_click_combo)

        layout.addWidget(click_group)

        player_group = QGroupBox("Player window")
        player_form = QFormLayout(player_group)
        self._right_click_combo = QComboBox()
        for value, label in RIGHT_CLICK_OPTIONS:
            self._right_click_combo.addItem(label, userData=value)
        self._right_click_combo.setToolTip(RIGHT_CLICK_TIP)
        player_form.addRow("Right click:", self._right_click_combo)
        layout.addWidget(player_group)

        layout.addStretch()
        return tab

    def _build_content_tab(self) -> QWidget:
        """Build the Content tab — what the library may show you.
        Home for ``filter_adult_mode``, whose only control was built
        ``setVisible(False)``. A setting you cannot find does not exist."""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(16)
        layout.setContentsMargins(12, 12, 12, 12)

        adult_group = QGroupBox("Restricted content")
        adult_form = QFormLayout(adult_group)
        adult_form.setSpacing(8)

        self._adult_mode_combo = QComboBox()
        self._adult_mode_combo.addItem("Show everything", userData="all")
        self._adult_mode_combo.addItem("Hide adult content", userData="hide")
        self._adult_mode_combo.addItem("Show only adult content", userData="only")
        self._adult_mode_combo.setToolTip(
            "Whether channels flagged as adult appear anywhere in the app.\n"
            "\n"
            "While hidden, a category made up of flagged channels will look\n"
            "empty — the channel list says when that is why."
        )
        adult_form.addRow("Adult content:", self._adult_mode_combo)

        layout.addWidget(adult_group)

        # LIVE-1: how often the LIVE catalog (never VOD/series) auto-refreshes, every source.
        live_group = QGroupBox("Live catalog")
        live_form = QFormLayout(live_group)
        live_form.setSpacing(8)

        self._live_refresh_mode_combo = QComboBox()
        self._live_refresh_mode_combo.addItem(
            "Manual — banner and refresh button only", userData="manual")
        self._live_refresh_mode_combo.addItem("Every 15 minutes", userData="15m")
        self._live_refresh_mode_combo.addItem("Every 30 minutes", userData="30m")
        self._live_refresh_mode_combo.addItem("Every hour", userData="1h")
        self._live_refresh_mode_combo.addItem("Every 3 hours", userData="3h")
        self._live_refresh_mode_combo.setToolTip(
            "How often live channels and fixtures re-sync in the background —\n"
            "a single get_live_streams call per source, usually a few seconds.\n"
            "\n"
            "A source currently streaming is always skipped and retried later."
        )
        live_form.addRow("Live catalog refresh:", self._live_refresh_mode_combo)
        self._event_alert_lead_spin = QSpinBox()   # Sports Desk SV-Q43: lead time is a setting
        self._event_alert_lead_spin.setRange(0, 240)
        self._event_alert_lead_spin.setSuffix(" minutes before")
        self._event_alert_lead_spin.setToolTip("An event you set an alert on: tell me this long before it starts,\nand again when it starts. 0 = only when it starts.")
        live_form.addRow("Event alerts:", self._event_alert_lead_spin)

        layout.addWidget(live_group)

        # PLAT-1: the floor a platform clears for its own Discover shelf (a property of the library).
        shelves_group = QGroupBox("Discover shelves")
        shelves_form = QFormLayout(shelves_group)
        shelves_form.setSpacing(8)

        shelf_threshold_row = QHBoxLayout()
        self._platform_shelf_min_spin = QSpinBox()
        self._platform_shelf_min_spin.setRange(5, 1000)
        self._platform_shelf_min_spin.setSingleStep(5)
        self._platform_shelf_min_spin.setSuffix(" titles")
        self._platform_shelf_min_spin.setToolTip(
            "A platform gets its own Discover shelf once at least this many\n"
            "distinct titles carry its tag"
        )
        shelf_threshold_row.addWidget(self._platform_shelf_min_spin)
        shelf_threshold_row.addStretch()
        shelves_form.addRow("A platform gets a shelf at:", shelf_threshold_row)

        layout.addWidget(shelves_group)
        layout.addStretch()
        return tab

    def _build_signal_tab(self) -> QWidget:
        """Build the Signal checking tab — what counts as dead air.

        Exposed because the right answer is provider-dependent: a channel that
        runs a four-second bumper between segments needs a different black
        threshold than one that cuts straight to programme.
        """
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(16)
        layout.setContentsMargins(12, 12, 12, 12)

        detect_group = QGroupBox("What counts as dead air")
        detect_form = QFormLayout(detect_group)
        detect_form.setSpacing(8)

        self._signal_sample_spin = QSpinBox()
        self._signal_sample_spin.setRange(1, 30)
        self._signal_sample_spin.setSuffix(" s")
        self._signal_sample_spin.setToolTip(
            "How much of the stream to watch before judging it.\n"
            "\n"
            "Most of a check's cost is connecting, not watching, so a longer\n"
            "sample is cheaper than it looks — but every second holds the\n"
            "source's connection, and on this account there is only one."
        )
        detect_form.addRow("Sample length:", self._signal_sample_spin)

        self._signal_black_spin = QSpinBox()
        self._signal_black_spin.setRange(10, 100)
        self._signal_black_spin.setSuffix(" % of the sample")
        self._signal_black_spin.setToolTip(
            "How much of the sample must be black before the stream is called\n"
            "a black screen.\n"
            "\n"
            "Measured as a share of the sample rather than a fixed number of\n"
            "seconds: a bumper or a fade between segments is black for a\n"
            "moment, and a fixed one-second rule called a working 1080p\n"
            "channel dead."
        )
        detect_form.addRow("Black screen at:", self._signal_black_spin)

        self._signal_pixel_spin = QSpinBox()
        self._signal_pixel_spin.setRange(1, 50)
        self._signal_pixel_spin.setSuffix(" %")
        self._signal_pixel_spin.setToolTip(
            "How dark a picture has to be to count as black at all.\n"
            "\n"
            "Raise it if very dark programme material is being reported as\n"
            "dead air; lower it if a washed-out slate is slipping through."
        )
        detect_form.addRow("Darkness threshold:", self._signal_pixel_spin)

        self._signal_freeze_spin = QSpinBox()
        self._signal_freeze_spin.setRange(1, 30)
        self._signal_freeze_spin.setSuffix(" s")
        self._signal_freeze_spin.setToolTip(
            "How long the picture must sit motionless before it is called a\n"
            "frozen slate rather than a live picture.\n"
            "\n"
            "Must be shorter than the sample length, or nothing can ever be\n"
            "long enough to qualify."
        )
        detect_form.addRow("Frozen picture after:", self._signal_freeze_spin)
        layout.addWidget(detect_group)

        result_group = QGroupBox("What to do with dead events")
        result_form = QFormLayout(result_group)
        result_form.setSpacing(8)

        self._hide_dead_check = QCheckBox("Hide events with no signal")
        self._hide_dead_check.setToolTip(
            "Drop checked-and-dead events out of the Events view.\n"
            "\n"
            "Off by default: seeing how many there are is the point until the\n"
            "check has earned your trust. A refused connection never counts —\n"
            "that says the source declined to answer, not that the stream is\n"
            "empty."
        )
        result_form.addRow("", self._hide_dead_check)

        self._signal_streak_spin = QSpinBox()
        self._signal_streak_spin.setRange(1, 10)
        self._signal_streak_spin.setSuffix(" checks")
        self._signal_streak_spin.setSpecialValueText("1 check")
        self._signal_streak_spin.setToolTip(
            "How many checks in a row must find nothing before an event is\n"
            "hidden.\n"
            "\n"
            "One bad check is a bad moment — a stream between events, a blip.\n"
            "Several across different sittings is a fact. Any live result at\n"
            "any point resets the count."
        )
        result_form.addRow("Hide after:", self._signal_streak_spin)
        layout.addWidget(result_group)

        layout.addStretch()
        return tab

    def _build_recommendations_tab(self) -> QWidget:
        """Build the Recommendations tab — steering dials for the preference engine.

        Every control ships at the engine's own default (``RecScoringSettings``),
        so this panel is for steering, not required setup: an untouched tab writes
        nothing and the engine keeps using its defaults.
        """
        defaults = RecScoringSettings()

        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(16)
        layout.setContentsMargins(12, 12, 12, 12)

        # ── Movie / series mix ──────────────────────────────────────────────
        mix_group = QGroupBox("Movie / series mix")
        mix_layout = QVBoxLayout(mix_group)
        mix_layout.setSpacing(8)

        self._rec_mix_auto_check = QCheckBox(
            "Automatic — follow the balance of what you actually watch"
        )
        self._rec_mix_auto_check.setToolTip(
            "Derives the split from your likes, favorites, queue and plays, damped by\n"
            "square root so the smaller type is never crowded out: 100 movies to 15\n"
            "series lands at roughly 72 : 28, not 87 : 13."
        )
        self._rec_mix_auto_check.toggled.connect(self._on_rec_mix_auto_toggled)
        mix_layout.addWidget(self._rec_mix_auto_check)

        mix_row = QHBoxLayout()
        self._rec_mix_spin = QSpinBox()
        self._rec_mix_spin.setRange(0, 100)
        self._rec_mix_spin.setSuffix("% movies")
        self._rec_mix_spin.setToolTip(
            "Your own split: the share of recommendation slots given to movies.\n"
            "The rest go to series. Shared with the slider in the Recommendations dashboard."
        )
        self._rec_mix_spin.valueChanged.connect(self._on_rec_mix_value_changed)
        mix_row.addWidget(self._rec_mix_spin)

        self._rec_mix_ratio_label = QLabel("")
        _theme.style(self._rec_mix_ratio_label, "META_HINT")
        mix_row.addWidget(self._rec_mix_ratio_label)
        mix_row.addStretch()
        mix_layout.addLayout(mix_row)

        mix_hint = QLabel(
            "The Recommendations dashboard shows the ratio currently in use "
            "and has the same control as a slider."
        )
        mix_hint.setWordWrap(True)
        _theme.style(mix_hint, "META_HINT")
        mix_layout.addWidget(mix_hint)
        layout.addWidget(mix_group)

        # ── Attribute weights ───────────────────────────────────────────────
        weights_group = QGroupBox("Attribute weights")
        weights_form = QFormLayout(weights_group)
        weights_form.setSpacing(8)

        def _weight_spin(tooltip: str, default: float) -> QDoubleSpinBox:
            spin = QDoubleSpinBox()
            spin.setRange(0.0, 5.0)
            spin.setSingleStep(0.05)
            spin.setDecimals(2)
            spin.setToolTip(f"{tooltip}\nDefault: {default:g}. 0 turns the field off entirely.")
            return spin

        self._rec_genre_spin = _weight_spin(
            "How much a shared genre counts. This is the reference unit — the other "
            "weights are relative to it.", defaults.genre_weight)
        weights_form.addRow("Genre:", self._rec_genre_spin)

        self._rec_director_spin = _weight_spin(
            "How much a shared director counts.", defaults.director_weight)
        weights_form.addRow("Director:", self._rec_director_spin)

        self._rec_actor_spin = _weight_spin(
            "How much a shared cast member counts. Deliberately small — a matched "
            "face nudges, it does not decide.", defaults.actor_weight)
        weights_form.addRow("Cast:", self._rec_actor_spin)

        self._rec_keyword_spin = _weight_spin(
            "How much shared plot keywords count.", defaults.keyword_weight)
        weights_form.addRow("Keywords:", self._rec_keyword_spin)

        layout.addWidget(weights_group)

        # ── Tuning ──────────────────────────────────────────────────────────
        tuning_group = QGroupBox("Tuning")
        tuning_form = QFormLayout(tuning_group)
        tuning_form.setSpacing(8)

        self._rec_actor_support_spin = QSpinBox()
        self._rec_actor_support_spin.setRange(1, 10)
        self._rec_actor_support_spin.setSuffix(" titles")
        self._rec_actor_support_spin.setToolTip(
            "How many liked or favorited titles a performer must appear in before they\n"
            f"count at all. Default: {defaults.actor_min_support}. 1 lets a single film's\n"
            "whole cast shape your recommendations."
        )
        tuning_form.addRow("Cast needs support of:", self._rec_actor_support_spin)

        self._rec_diversity_spin = QDoubleSpinBox()
        self._rec_diversity_spin.setRange(0.1, 1.0)
        self._rec_diversity_spin.setSingleStep(0.05)
        self._rec_diversity_spin.setDecimals(2)
        self._rec_diversity_spin.setToolTip(
            "Knock-down applied to the next candidate sharing a performer or director\n"
            f"already placed in the list. Default: {defaults.people_diversity_decay:g};\n"
            "lower spreads faces out harder, 1.00 turns the spreading off."
        )
        tuning_form.addRow("People diversity:", self._rec_diversity_spin)

        self._rec_impression_spin = QSpinBox()
        self._rec_impression_spin.setRange(0, 20)
        self._rec_impression_spin.setSuffix("% per view")
        self._rec_impression_spin.setToolTip(
            "How much an item's score drops each time it has been shown to you, so the\n"
            f"list rotates. Default: {round(defaults.impression_decay * 100)}%; 0 keeps "
            "shown items at full strength."
        )
        tuning_form.addRow("Impression decay:", self._rec_impression_spin)

        self._rec_liked_cap_spin = QSpinBox()
        self._rec_liked_cap_spin.setRange(0, 10)
        self._rec_liked_cap_spin.setSuffix(" slots")
        self._rec_liked_cap_spin.setToolTip(
            "How many slots things you have already liked may occupy; the rest go to\n"
            f"fresh discoveries. Default: {defaults.liked_cap}."
        )
        tuning_form.addRow("Already-liked items:", self._rec_liked_cap_spin)

        layout.addWidget(tuning_group)

        reset_row = QHBoxLayout()
        self._rec_reset_btn = QPushButton("Reset to defaults")
        self._rec_reset_btn.setToolTip(
            "Put every recommendation dial on this tab back to its shipped default."
        )
        self._rec_reset_btn.clicked.connect(self._reset_recommendation_defaults)
        reset_row.addStretch()
        reset_row.addWidget(self._rec_reset_btn)
        layout.addLayout(reset_row)

        layout.addStretch()
        return tab

    def _on_rec_mix_auto_toggled(self, checked: bool) -> None:
        """Automatic owns the split — the manual percentage is inert while it is on."""
        self._rec_mix_spin.setEnabled(not checked)
        self._rec_mix_ratio_label.setVisible(not checked)

    def _on_rec_mix_value_changed(self, value: int) -> None:
        self._rec_mix_ratio_label.setText(f"({format_media_share(value / 100.0)} movies : series)")

    def _reset_recommendation_defaults(self) -> None:
        """Restore every Recommendations dial to the engine default (mix included)."""
        defaults = RecScoringSettings()
        self._rec_mix_auto_check.setChecked(True)
        self._rec_mix_spin.setValue(50)
        self._rec_genre_spin.setValue(defaults.genre_weight)
        self._rec_director_spin.setValue(defaults.director_weight)
        self._rec_actor_spin.setValue(defaults.actor_weight)
        self._rec_keyword_spin.setValue(defaults.keyword_weight)
        self._rec_actor_support_spin.setValue(defaults.actor_min_support)
        self._rec_diversity_spin.setValue(defaults.people_diversity_decay)
        self._rec_impression_spin.setValue(int(round(defaults.impression_decay * 100)))
        self._rec_liked_cap_spin.setValue(defaults.liked_cap)

    def _build_recipes_tab(self) -> QWidget:
        """Recipes: which years the Decade tile offers one by one, and how a
        series' first and last year are decided (what decade and year chips,
        and Discover's year shelves, count it under)."""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(16)
        layout.setContentsMargins(12, 12, 12, 12)
        years_group = QGroupBox("Series years")
        years_form = QFormLayout(years_group)
        years_form.setSpacing(8)
        self._series_years_source_combo = QComboBox()
        for label, value in (("Episode air dates", "episodes"), ("Years in the name", "name"),
                             ("Whichever covers more", "widest")):
            self._series_years_source_combo.addItem(label, value)
        self._series_years_source_combo.setToolTip(
            "When a series' episode air dates and the years in its name disagree,\n"
            "which one sets its first and last year. Episode dates are read when\n"
            "you open a series. Applies the next time a series is opened."
        )
        years_form.addRow("Years come from:", self._series_years_source_combo)
        self._series_latest_this_year_combo = QComboBox()
        for label, value in (("Still running (shown as 2016–)", "running"),
                             ("Ended with that episode", "ended")):
            self._series_latest_this_year_combo.addItem(label, value)
        self._series_latest_this_year_combo.setToolTip(
            "A series whose latest episode aired this year. Still running counts it\n"
            "through the current year; Ended makes that episode's year its last, so\n"
            "a cancelled show is settled without checking again next year."
        )
        years_form.addRow("Latest episode this year:", self._series_latest_this_year_combo)
        layout.addWidget(years_group)

        recipes_group = QGroupBox("Recipes")
        recipes_form = QFormLayout(recipes_group)
        recipes_form.setSpacing(8)
        self._recipe_years_combo = QComboBox()
        for label, value in (("This decade", "decade"), ("The last few years", "last"), ("None", "none")):
            self._recipe_years_combo.addItem(label, value)
        self._recipe_years_combo.setToolTip(
            "Besides whole decades, which years the Decade tile offers one by one,\n"
            "e.g. 2020, 2021 … 2026. Applies the next time you open Recipes."
        )
        recipes_form.addRow("Single years:", self._recipe_years_combo)
        self._recipe_years_spin = QSpinBox()
        self._recipe_years_spin.setRange(1, 200)
        self._recipe_years_spin.setSuffix(" years")
        self._recipe_years_spin.setToolTip("How many recent years, counting this one, for \"The last few years\".")
        recipes_form.addRow("How many:", self._recipe_years_spin)
        # A bound method, never a lambda holding self: a lambda keeps the dialog alive.
        self._recipe_years_combo.currentIndexChanged.connect(self._sync_recipe_years_spin)
        layout.addWidget(recipes_group)
        layout.addStretch()
        return tab

    def _sync_recipe_years_spin(self, *_args) -> None:
        """"How many" applies only to "The last few years"."""
        self._recipe_years_spin.setEnabled(self._recipe_years_combo.currentData() == "last")

    def _build_interface_tab(self) -> QWidget:
        """Build the Interface tab containing Search and Sidebar settings."""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(16)
        layout.setContentsMargins(12, 12, 12, 12)

        search_group = QGroupBox("Search")
        search_form = QFormLayout(search_group)
        search_form.setSpacing(8)

        self._remember_search_check = QCheckBox("Remember last search")
        self._remember_search_check.setToolTip(
            "When on, StreamSelect saves your search query, source filter, and active\n"
            "context chips when you change them, and restores them the next time\n"
            "you launch the app or return to the channel list."
        )
        search_form.addRow(self._remember_search_check)

        search_hint = QLabel(
            "Restores the query text, source filter (if any), All/Hidden toggle, "
            "and genre/person chips from your last session."
        )
        search_hint.setWordWrap(True)
        _theme.style(search_hint, "META_HINT")
        search_form.addRow(search_hint)

        layout.addWidget(search_group)

        appearance_group = QGroupBox("Appearance")
        appearance_form = QFormLayout(appearance_group)
        appearance_form.setSpacing(8)

        self._theme_combo = QComboBox()
        for palette_name in theme_palettes.PALETTES:
            self._theme_combo.addItem(palette_name, palette_name)
        self._theme_combo.setToolTip(
            "Switches the app's colour palette. Midnight is the default dark\n"
            "theme, Graphite a flatter neutral-dark variant, Daylight a light\n"
            "theme. Applies immediately when you click OK or Apply — no\n"
            "restart needed for most of the app."
        )
        appearance_form.addRow("Theme:", self._theme_combo)
        self._text_size_combo = add_text_size_row(appearance_form)
        self._time_format_combo, self._date_format_combo = add_time_format_rows(appearance_form)

        self._menu_auto_hide_check = QCheckBox("Hide the menu bar until Alt is pressed")
        self._menu_auto_hide_check.setToolTip(
            "Off by default. When on, the menu bar appears only while you\n"
            "press Alt — and File, View, Layout, Style and Buffer all go with\n"
            "it. The header's Tools button still opens the Tools menu, which\n"
            "carries \"Menu bar always visible\" to turn this back off.\n"
            "Not available on macOS: the menu bar there is the system bar at\n"
            "the top of the screen, not part of this window."
        )
        from streamselect.gui.menu_bar_reveal import auto_hide_supported
        self._menu_auto_hide_check.setEnabled(auto_hide_supported())
        appearance_form.addRow(self._menu_auto_hide_check)

        layout.addWidget(appearance_group)

        channel_list_group = QGroupBox("Channel List")
        channel_list_form = QFormLayout(channel_list_group)
        channel_list_form.setSpacing(8)

        self._channel_density_combo = QComboBox()
        for label, value in _CHANNEL_DENSITY_CHOICES:
            self._channel_density_combo.addItem(label, value)
        self._channel_density_combo.setToolTip(
            "Comfy shows two lines per row (title + a badge row of language/\n"
            "quality/category). Comfy+ adds a third line with the title's\n"
            "description, when one is available. Compact fits everything on\n"
            "one line. Applies immediately when you click OK or Apply."
        )
        channel_list_form.addRow("Row density:", self._channel_density_combo)

        self._platform_name_style_combo = QComboBox()
        for label, value in _PLATFORM_NAME_STYLE_CHOICES:
            self._platform_name_style_combo.addItem(label, value)
        self._platform_name_style_combo.setToolTip(
            "How a streaming-platform chip (Netflix, Disney+, Apple+, …) shows\n"
            "its name. Auto shows the full brand name in Comfy/Comfy+ and the\n"
            "short code in Compact (where space is tight); Full name and Short\n"
            "code pin one style in every density. Applies immediately when you\n"
            "click OK or Apply."
        )
        channel_list_form.addRow("Platform names:", self._platform_name_style_combo)

        self._channel_thumbnails_check = QCheckBox("Show thumbnails in lists")
        self._channel_thumbnails_check.setToolTip(
            "Shows a small poster thumbnail at the left of each row in Comfy/\n"
            "Comfy+ density (Compact never shows one). Only rows currently on\n"
            "screen are downloaded — scrolling never queues the whole list.\n"
            "Applies immediately when you click OK or Apply."
        )
        channel_list_form.addRow(self._channel_thumbnails_check)

        self._collapse_variants_check = QCheckBox(
            "Collapse quality/language versions into one row"
        )
        self._collapse_variants_check.setToolTip(
            "Shows one row per title instead of a row for every quality/language/\n"
            "source copy, with a \"×N\" badge — right-click → Show N versions to\n"
            "pick a specific one. Off by default. Applies immediately when you\n"
            "click OK or Apply."
        )
        channel_list_form.addRow(self._collapse_variants_check)

        layout.addWidget(channel_list_group)

        posters_group = QGroupBox("Posters")
        posters_form = QFormLayout(posters_group)
        posters_form.setSpacing(8)
        self._poster_cache_spin = QSpinBox()
        self._poster_cache_spin.setRange(0, 1_000_000)
        self._poster_cache_spin.setSingleStep(256)
        self._poster_cache_spin.setSuffix(" MB")
        self._poster_cache_spin.setSpecialValueText("None")
        self._poster_cache_spin.setToolTip(
            "Disk space for downloaded posters, so they show at once next time\n"
            "instead of downloading again. When it is full, the posters you have\n"
            "not seen for longest make room. None keeps no posters: each one is\n"
            "downloaded whenever it is shown. Applies when you click OK or Apply."
        )
        posters_form.addRow("Keep posters on disk:", self._poster_cache_spin)
        layout.addWidget(posters_group)


        sources_group = QGroupBox("Sources")
        sources_form = QFormLayout(sources_group)
        sources_form.setSpacing(8)

        self._refresh_all_inactive_check = QCheckBox(
            "Refresh inactive sources when refreshing all"
        )
        self._refresh_all_inactive_check.setToolTip(
            "When off, 'Refresh All' skips sources you've disabled. "
            "Refreshing a single source still works."
        )
        sources_form.addRow(self._refresh_all_inactive_check)

        layout.addWidget(sources_group)

        updates_group = QGroupBox("Updates")
        updates_layout = QVBoxLayout(updates_group)
        updates_layout.setSpacing(8)

        self._update_check_enabled_check = QCheckBox("Automatically check for updates")
        self._update_check_enabled_check.setToolTip(
            "When on, the packaged app checks GitHub for a newer release on startup\n"
            "(at most once a day) and offers to download it. Running from source is\n"
            "never auto-checked — use the button below to check on demand."
        )
        updates_layout.addWidget(self._update_check_enabled_check)

        check_now_row = QHBoxLayout()
        self._check_updates_btn = QPushButton("Check for updates now")
        self._check_updates_btn.setToolTip("Check GitHub Releases for a newer version right now.")
        self._check_updates_btn.clicked.connect(self.check_updates_requested.emit)
        check_now_row.addWidget(self._check_updates_btn)
        check_now_row.addStretch()
        updates_layout.addLayout(check_now_row)

        layout.addWidget(updates_group)

        layout.addStretch()
        return tab

    def _build_sidebar_tab(self) -> QWidget:
        """Build the Sidebar page — which sections show, and in what order.

        Split out of Interface, which measured 1138px against a ~600px norm; this
        group alone was 418px of it and grows a row per section, so it was always
        going to keep winning. It is also a different job from the rest of
        Interface: laying out the sidebar is setup, not appearance."""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(16)
        layout.setContentsMargins(12, 12, 12, 12)

        sidebar_group = QGroupBox("Sidebar")
        sidebar_layout = QVBoxLayout(sidebar_group)
        sidebar_layout.setSpacing(10)

        # A QFormLayout, like every group (a hand-rolled row misaligns: test_settings_form_alignment).
        density_form = QFormLayout()
        density_form.setSpacing(8)
        self._sidebar_density_combo = QComboBox()
        for label, value in _SIDEBAR_DENSITY_CHOICES:
            self._sidebar_density_combo.addItem(label, value)
        self._sidebar_density_combo.setToolTip(
            "Compact fits each entry on one line — an icon for the media type,\n"
            "the title, then chips for quality, year and language. Comfortable\n"
            "puts the title on its own line with the detail underneath, which\n"
            "reads more easily but shows about half as many entries.\n"
            "Applies immediately when you click OK or Apply."
        )
        density_form.addRow("Row density:", self._sidebar_density_combo)
        sidebar_layout.addLayout(density_form)

        hint = QLabel(
            "Check sections to show them. Use the arrows to reorder.\n"
            "All changes apply immediately when you click OK or Apply."
        )
        hint.setWordWrap(True)
        _theme.style_fn(hint, lambda: f"color: {_theme.COLOR_TEXT}; font-size: {_theme.FONT_MD};")
        sidebar_layout.addWidget(hint)

        self._sidebar_list = QListWidget()
        self._sidebar_list.setAccessibleName("Sections and their order")
        self._sidebar_list.setToolTip("Tick a section to show it in the sidebar; drag it, or "
                                      "use Move Up and Move Down, to change its place.")
        self._sidebar_list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self._sidebar_list.setDefaultDropAction(Qt.DropAction.MoveAction)
        sidebar_layout.addWidget(self._sidebar_list)

        arrow_row = QHBoxLayout()
        for text, role, slot in (("Move Up", "move_up", self._sidebar_move_up),
                                 ("Move Down", "move_down", self._sidebar_move_down)):
            btn = QPushButton(text)
            _icon_utils.set_button_icon(btn, role)
            btn.setToolTip(f"{text} the selected item")
            btn.setFixedWidth(110)
            btn.clicked.connect(slot)
            arrow_row.addWidget(btn)
        arrow_row.addStretch()
        sidebar_layout.addLayout(arrow_row)

        layout.addWidget(sidebar_group)

        history_group = QGroupBox("History")
        history_form = QFormLayout(history_group)
        history_form.setSpacing(8)
        self._history_min_spin = QSpinBox()
        self._history_min_spin.setRange(0, 60)
        self._history_min_spin.setSuffix(" min")
        self._history_min_spin.setToolTip(
            "An episode or movie played for less than this stays out of History, so\n"
            "episodes you skipped through are not listed. Finished ones always count.\n"
            "Live channels are listed once played. 0 lists everything you started."
        )
        history_form.addRow("Show in History after:", self._history_min_spin)
        # After the queue plays on: ask how many you watched, and when (its own row:
        # every page's controls share one left edge). Here, beside what History counts.
        self._prompt_after_autoplay_check = QCheckBox("Ask how many episodes you watched")
        self._prompt_after_autoplay_check.setToolTip(
            "When the queue has played on through episodes and the player closes, ask\n"
            "how many you watched: None, First only or All. The ones you did not watch\n"
            "go back to unwatched and leave History.")
        self._autoplay_when_combo = QComboBox()
        self._autoplay_when_combo.addItem("at any time", userData=False)
        self._autoplay_when_combo.addItem("only between", userData=True)
        self._autoplay_when_combo.setToolTip(
            "Ask only when the queue played during these hours (when you might have\n"
            "fallen asleep), or whatever the time.")
        self._autoplay_from_time, self._autoplay_until_time = QTimeEdit(), QTimeEdit()
        for edit, tip in ((self._autoplay_from_time, "From this time…"),
                          (self._autoplay_until_time, "…until this time (it may be after midnight)")):
            edit.setDisplayFormat("h:mm AP")
            edit.setToolTip(tip)
        when_row = QHBoxLayout()
        when_row.setContentsMargins(0, 0, 0, 0)
        for w in (self._autoplay_when_combo, self._autoplay_from_time, QLabel("–"),
                  self._autoplay_until_time):
            when_row.addWidget(w)
        when_row.addStretch()
        self._prompt_after_autoplay_check.toggled.connect(self._sync_ask_row)
        self._autoplay_when_combo.currentIndexChanged.connect(self._sync_ask_row)
        history_form.addRow(self._prompt_after_autoplay_check)
        history_form.addRow("Ask when:", when_row)
        layout.addWidget(history_group)
        layout.addWidget(_settings_subscription.group(self))
        layout.addStretch()
        return tab

    def _build_alerts_tab(self) -> QWidget:
        """Build the Watch Alerts page.

        Its own page at a user's request. Only 102px today, but it is the page
        the Watch Alerts rebuild adds to, and the watchlist-interval control on it
        is the one that competes with playback on a one-connection account — which
        is not a fact about the app's appearance."""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(16)
        layout.setContentsMargins(12, 12, 12, 12)

        alerts_group = QGroupBox("Watch Alerts")
        alerts_layout = QVBoxLayout(alerts_group)
        alerts_layout.setSpacing(10)
        self._alerts_show_idle_check = QCheckBox(
            "Show alerts with nothing new"
        )
        self._alerts_show_idle_check.setToolTip(
            "Off (default): the Watch Alerts section lists only what has\n"
            "actually turned up — a keyword rule with new matches, a series\n"
            "with new episodes. It is a noticeboard.\n"
            "On: every rule and monitored series is listed whether or not it\n"
            "is firing.\n\n"
            "Either way the full list is in Manage Watch Alerts, and EPG\n"
            "keywords are in the EPG view's Watch tab.\n"
            "This is the same switch that appears in Manage Watch Alerts."
        )
        alerts_layout.addWidget(self._alerts_show_idle_check)

        interval_row = QHBoxLayout()
        interval_row.addWidget(QLabel("Check monitored series every"))
        self._series_interval_spin = QSpinBox()
        self._series_interval_spin.setRange(0, 1440)
        self._series_interval_spin.setSingleStep(15)
        self._series_interval_spin.setSuffix(" min")
        self._series_interval_spin.setSpecialValueText("Never")
        self._series_interval_spin.setToolTip(
            "How often to re-check monitored series for new episodes.\n"
            "Set to 0 (Never) to switch the recurring check off.\n\n"
            "Each check asks every source that carries a monitored series\n"
            "about it, so a large watch list against a slow source can keep the\n"
            "connection busy for minutes at a time. On an account limited to\n"
            "one connection that competes with playback.\n"
            "Turning it off does not stop checks after a source refresh."
        )
        interval_row.addWidget(self._series_interval_spin)
        interval_row.addStretch()
        alerts_layout.addLayout(interval_row)
        layout.addWidget(alerts_group)
        layout.addStretch()
        return tab

    def _sidebar_move_up(self) -> None:
        row = self._sidebar_list.currentRow()
        if row > 0:
            item = self._sidebar_list.takeItem(row)
            self._sidebar_list.insertItem(row - 1, item)
            self._sidebar_list.setCurrentRow(row - 1)

    def _sidebar_move_down(self) -> None:
        row = self._sidebar_list.currentRow()
        if 0 <= row < self._sidebar_list.count() - 1:
            item = self._sidebar_list.takeItem(row)
            self._sidebar_list.insertItem(row + 1, item)
            self._sidebar_list.setCurrentRow(row + 1)
