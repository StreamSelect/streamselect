"""``_SportsViewMixin`` — the Sports view's place in the window: build, switch, toggle.

Mixed into :class:`~streamselect.gui.main_window.MainWindow` like every other
``main_window_*`` mixin. The view is built on first use (most sessions never
open it) into the same content layout as the other views, and listed in
``main_window_nav.CONTENT_VIEW_ATTRS`` so every view switch hides and
deactivates it through the one seam.
"""

from __future__ import annotations

from PyQt6.QtWidgets import QDialog, QMessageBox

from streamselect.core import app_tuning, own_leagues, sports_catalog
from streamselect.core.games import tuning
from streamselect.gui.sports_view import SportsView


class _SportsViewMixin:
    """Mixin: the Sports view (games on now and coming up)."""

    def _ensure_sports_view(self) -> SportsView:
        view = self.__dict__.get("sports_view")
        if view is None:
            view = self.sports_view = SportsView(self.db, self.config, self._run_data, self,
                                                 image_cache=self.image_cache)
            view.playRequested.connect(self.play_channel_by_id)
            view.recordGameRequested.connect(lambda *a: self.schedule_recording_from_programme(
                *a, is_game=True))
            view.recordingPlayRequested.connect(self._watch_recording)
            view.recordingCancelRequested.connect(self._cancel_recording)
            view.channelSelected.connect(self.show_channel_details_by_id)
            view.channelMenuRequested.connect(lambda cid, at: self._show_channel_menu(
                [cid], "sports_event", at.x(), at.y()))
            # The card's "Hide this channel everywhere" is the app's own Hide.
            view.hideEverywhereRequested.connect(lambda cid: self._bulk_hide_channels([cid]))
            view.alertsChanged.connect(self._refresh_sports_alerts)
            # First-time help: the Sports tour, then one-off tips (sports_tips).
            view.rendered.connect(self._offer_sports_tips)
            view.leagueHidden.connect(self._offer_league_hidden_tip)
            view.leaguesChanged.connect(self._apply_sports_settings)
            self.channel_state_bus.subscribe(view.on_channel_state)
            view.setVisible(False)
            self._list_layout.addWidget(view)
            # A run starting says "finding" instead of a premature 0; new games stored
            # re-read on screen (an unseen view re-reads on its next activate).
            tracker = self.game_tracker
            tracker.finding_started.connect(lambda: view.set_finding(True))
            tracker.games_updated.connect(lambda _counts: view.finished_finding())
            # The listings line: its Refresh, and every refresh landing (whoever started it).
            view.listingsRefreshRequested.connect(self._refresh_sports_listings)
            queue = self.refresh_queue_manager
            queue.refresh_finished.connect(self._note_sports_source_refreshed)
            queue.all_refreshes_finished.connect(self._show_sports_listings_time)
        return view

    def _on_sports_answers_changed(self) -> None:
        """An answer was undone in Settings: the page and the alerts go by what is left."""
        view = self.__dict__.get("sports_view")
        if view is not None:
            view.reload()
        self._refresh_sports_alerts()

    def _show_sports_listings_time(self) -> None:
        """Put the oldest active source's last live refresh on the listings line, and
        say so if a refresh in the batch that just ended failed."""
        failed = self.__dict__.pop("_sports_refresh_failed", False)
        view = self.__dict__.get("sports_view")

        def query(data):
            return [last for _id, _name, last in data.sources.live_refresh_rows()]

        def on_result(stamps) -> None:
            known = [s for s in stamps or [] if s is not None]
            if view is not None:
                view.set_listings(min(known) if known else None, failed=failed)

        self._run_data(query, on_result, on_error=lambda _exc: None)

    def _note_sports_source_refreshed(self, _provider_id: str, success: bool, *_rest) -> None:
        if not success:
            self._sports_refresh_failed = True

    def _refresh_sports_listings(self) -> None:
        """The listings line's Refresh: a live-only refresh of every active source not
        playing right now (the timer's lane, not Refresh All); the finder re-runs when
        the batch ends."""
        view = self.sports_view

        def on_result(rows) -> None:
            rows = rows or []
            view.set_listings(view.listings_state.get("when"), refreshing=True)
            self._enqueue_due_live_sources(rows, lambda _last: True)
            queue = self.refresh_queue_manager
            if not any(queue.is_queued_or_running(pid) for pid, _n, _l in rows):
                self._show_sports_listings_time()     # nothing could run (all playing)

        self._run_data(lambda data: data.sources.live_refresh_rows(), on_result,
                       on_error=lambda _exc: None)

    def _offer_sports_tips(self) -> None:
        from streamselect.gui.sports_tips import on_rendered
        on_rendered(self, self.sports_view)

    def _offer_league_hidden_tip(self, _sport: str, _league: str) -> None:
        from streamselect.gui.sports_tips import on_league_hidden
        on_league_hidden(self, self.sports_view)

    def maybe_offer_improved_defaults(self) -> None:
        """After an update: if a default moved for a timing or limit the user had set,
        ask keep-mine or take-new, once (SS-Q8/Q9). Values the user never set have
        already moved with the default; "don't ask again" keeps theirs for good."""
        self._offer_built_in_leagues()
        config = self.config
        items = [*tuning.improved(config.sport_settings_overrides),
                 *app_tuning.improved(config.app_tuning_overrides)]
        if not items:
            return
        overrides, app = dict(config.sport_settings_overrides), dict(config.app_tuning_overrides)
        if not config.ask_about_improved_defaults:
            for item in items:
                home, stored = ((app_tuning, app) if isinstance(item, app_tuning.Improved)
                                else (tuning, overrides))
                home.keep_mine(stored, item)     # noted, so nothing piles up to ask later
        else:
            from streamselect.gui.improved_defaults_dialog import ImprovedDefaultsDialog
            dlg = ImprovedDefaultsDialog(items, self)
            accepted = dlg.exec() == QDialog.DialogCode.Accepted
            dlg.apply_to(overrides, accepted, app)
            if dlg.never.isChecked():
                config.ask_about_improved_defaults = False
        config.sport_settings_overrides, config.app_tuning_overrides = overrides, app
        app_tuning.use(app)
        config.save()
        self._apply_sports_settings()

    def _offer_built_in_leagues(self) -> None:
        """After an update: a league the user added that the app now has itself is asked
        about once (SX-Q11). Keeping theirs is remembered."""
        entries = list(self.config.own_leagues)
        asked = own_leagues.now_built_in(entries)
        if not asked:
            return
        for entry, theirs in asked:
            box = QMessageBox(QMessageBox.Icon.Question, "Sports", f"Sports now comes with {theirs.name}.", parent=self)
            box.setInformativeText(f"You added {entry['name']} yourself. The app's own version replaces it, "
                                   "with the words and teams checked for it, or you can keep yours.")
            take = box.addButton("Use the app's", QMessageBox.ButtonRole.AcceptRole)
            box.setEscapeButton(box.addButton("Keep mine", QMessageBox.ButtonRole.RejectRole))
            box.exec()
            at = entries.index(entry)
            entries[at:at + 1] = [] if box.clickedButton() is take else [{**entry, "kept": theirs.name}]
        self.config.own_leagues = entries
        sports_catalog.use_own(entries)
        self.config.save()
        self._apply_sports_settings()

    def _apply_sports_settings(self) -> None:
        """Settings ▸ Sports was saved: every Sports surface takes the new numbers."""
        view = self.__dict__.get("sports_view")
        if view is not None:
            view.settings_changed()
        self._refresh_sports_alerts()
        tracker = self.__dict__.get("game_tracker")
        if tracker is not None:
            tracker.request()          # listing windows and finder numbers may have changed

    def _refresh_sports_alerts(self) -> None:
        """A bell, a game's state or the stored games changed: every alert surface re-reads
        now — the Watch Alerts Sports group, and the event-alert check the tray's live
        icon follows (else up to its 30 s poll late)."""
        section = self.sidebar_sections.get("alerts")
        if section is not None:
            section.refresh_sports()
        notifier = self.__dict__.get("event_alert_notifier")
        if notifier is not None:
            notifier.check()

    def switch_to_sports_view(self) -> None:
        """Switch the content area to the Sports view."""
        # A user-picked view cancels the first-run hand-off (see switch_to_list_view).
        self.__dict__.pop("_first_source_pending", None)
        self.view_mode = "sports"
        self._hide_all_content_views()
        view = self._ensure_sports_view()
        tracker = self.game_tracker
        tracker.request_first()        # opened before the first run after launch: run it now
        view.set_finding(tracker.busy)
        view.setVisible(True)
        self.stats_label.setText("Sports")
        view.on_activate()
        if not view.listings_state.get("refreshing"):
            self._show_sports_listings_time()

    def show_sports_league(self, sport: str, league: str) -> None:
        """Open Sports at one league (its line in Watch Alerts, or its notice)."""
        self._deactivate_view_chips(self.sports_chip)
        self.sports_chip.set_enabled(True)
        self.switch_to_sports_view()
        self.sports_view.go_to_league(sport, league)

    def on_sports_view_toggle(self) -> None:
        if self.sports_chip.is_enabled():
            self._deactivate_view_chips(self.sports_chip)
            self.switch_to_sports_view()
        else:
            self.switch_to_list_view()
