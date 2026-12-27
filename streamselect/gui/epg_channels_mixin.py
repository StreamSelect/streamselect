"""The Guide's My Channels tab: your channels on a timeline.

``_EpgChannelsMixin`` is mixed into ``EpgView``; everything it calls on ``self`` that is not
here lives there. The timeline (:mod:`streamselect.gui.guide_timeline`) lists the channels
you pinned, marked favourite and play most, with suggestions last. One you took off the list
is brought back from "N removed" above it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget
from loguru import logger

from streamselect.core import app_tuning, watchlist
from streamselect.core.epg_utils import now_utc as _now_utc
from streamselect.core.watchlist_matching import matches_any
from streamselect.gui import deferred_config_save as _cfgsave
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.epg_channel_maps import _EpgChannelMaps
from streamselect.gui.epg_widgets import ProgrammeRef, _parse_iso
from streamselect.gui.guide_timeline import GuideTimeline, TimelineGroup, TimelineRow, blocks_of
from streamselect.gui.tool_view import clear_layout

#: How long before now the timeline starts, so what is on now shows where it began.
TIMELINE_BACK = timedelta(minutes=30)
#: How long a suggestion you removed stays away.
DISMISSED_FOR = timedelta(days=7)
#: ``data/guide_pages.your_channels`` groups, as headed here.
GROUP_LABELS = {"pinned": "Pinned", "favourites": "Favorites", "often": "Watched most",
                "suggested": "Suggested channels"}
#: Where ``epg_filter_state`` keeps which groups are collapsed: {group: bool}.
_SHUT = "my_channels_collapsed"
GROUP_TIPS = {"suggested": "These often show content you watch for"}


class _EpgChannelsMixin(_EpgChannelMaps):
    """My-Channels-tab methods for EpgView."""

    def _build_channels_tab(self) -> None:
        self._yours: dict | None = None                      # the last your_channels answer
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)
        self.removed_btn = QPushButton("")
        self.removed_btn.setFlat(True)
        _theme.style(self.removed_btn, "LINK_BTN_SM")
        self.removed_btn.setToolTip("The channels you took off this list, to bring one back")
        self.removed_btn.clicked.connect(self._toggle_removed)
        self.removed_btn.hide()
        layout.addWidget(self.removed_btn, 0, Qt.AlignmentFlag.AlignRight)
        self._removed_host = QWidget()
        self._removed_layout = QVBoxLayout(self._removed_host)
        self._removed_layout.setContentsMargins(0, 0, 0, 6)
        self._removed_layout.setSpacing(2)
        self._removed_host.hide()
        layout.addWidget(self._removed_host)
        self.channels_note = QLabel("Loading your channels…")
        self.channels_note.setWordWrap(True)
        _theme.style(self.channels_note, "META_HINT")
        layout.addWidget(self.channels_note)

        self.channels_scroll = QScrollArea()
        self.channels_scroll.setWidgetResizable(True)
        self.channels_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.channels_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 0, 8)
        self.timeline = GuideTimeline(TIMELINE_BACK, app_tuning.span("guide_ahead"))
        self.timeline.picked.connect(self._emit_channel_selected)
        self.timeline.played.connect(self._play_channel)
        self.timeline.pinToggled.connect(
            lambda cid, on: self._watch_channel(cid) if on else self._unwatch_channel(cid))
        self.timeline.removeRequested.connect(lambda cid: self._remove_your_channels([cid]))
        self.timeline.menuRequested.connect(self._timeline_menu)
        self.timeline.groupToggled.connect(self._collapse_group)
        column.addWidget(self.timeline)
        column.addStretch(1)
        self.channels_scroll.setWidget(body)
        layout.addWidget(self.channels_scroll, 1)
        layout.addWidget(self.timeline.bar)       # below the page, so it is always in reach
        self.stack.addWidget(page)

    # ── reading ────────────────────────────────────────────────────────────

    def _reload_your_channels(self) -> None:
        terms = [r.key for r in watchlist.rules(self.config)]
        self._executor.submit(self._fetch_your_channels, terms, self._filtered_provider_ids())

    def _fetch_your_channels(self, terms: list[str], provider_ids: list[str]) -> None:
        from streamselect.data.layer import Data
        try:
            page = Data(self.db).guide.your_channels(
                provider_ids, pinned=list(self.config.epg_watchlist_channels),
                removed=list(self.config.guide_channels_removed), dismissed=self._dismissed_ids(),
                terms=terms, now=_now_utc(), back=TIMELINE_BACK, ahead=app_tuning.span("guide_ahead"),
                most_played=app_tuning.value("guide_most_played"),
                suggestions=app_tuning.value("guide_suggestions"), within=app_tuning.span("guide_repeat"))
            self._data_loaded.emit({"tab": "channels", **page})
        except Exception as e:
            logger.error(f"EpgView channels fetch error: {e}")
            self._data_loaded.emit({"tab": "channels", "error": True})

    def _take_your_channels(self, payload: dict) -> None:
        self.channels_note.setVisible(bool(payload.get("error")))
        if payload.get("error"):
            self.channels_note.setText("Your channels could not be read. Open the guide again to retry.")
            return
        self._absorb_channel_fields(payload["channel_fields"])
        self._yours = payload
        self._render_your_channels()

    # ── your channels ──────────────────────────────────────────────────────

    def _render_your_channels(self) -> None:
        page = self._yours
        if page is None:
            return
        rules = watchlist.rules(self.config)
        pinned = set(self.config.epg_watchlist_channels)

        def row(cid: str) -> TimelineRow:
            n = page["matches"].get(cid, 0)
            return TimelineRow(
                self._guide_channel(cid),
                blocks_of(page["programmes"][cid], lambda p: matches_any(p.title, rules, p.description, p.is_live)),
                page["states"][cid], cid in pinned,
                f"{n} show{'' if n == 1 else 's'} you watch for in the next week" if n else "")

        shut = self.config.epg_filter_state.get(_SHUT, {})
        self.timeline.set_groups([TimelineGroup(GROUP_LABELS[name], tuple(row(cid) for cid in ids),
                                               GROUP_TIPS.get(name, ""), name, bool(shut.get(name)))
                                  for name, ids in page["groups"]])
        if not page["groups"]:
            self.channels_note.setText("Channels you pin, mark as favorites or play often are listed here.")
            self.channels_note.show()
        self._show_removed()

    def _collapse_group(self, name: str, collapse: bool) -> None:
        self.config.epg_filter_state[_SHUT] = {**self.config.epg_filter_state.get(_SHUT, {}), name: collapse}
        _cfgsave.save_soon(self)
        self._render_your_channels()

    def _timeline_menu(self, row: TimelineRow, block, global_pos) -> None:
        items = [ProgrammeRef(row.channel.id, block.title, block.start, block.stop)] if block else None
        self.show_epg_channel_menu([row.channel.id], "guide_channels", global_pos, items=items)

    def _remove_your_channels(self, channel_ids: list[str]) -> None:
        """Take channels off the list. A suggestion only goes for a while, since what it
        shows changes; the others stay away until brought back."""
        suggested = {cid for name, ids in (self._yours or {}).get("groups", ()) if name == "suggested" for cid in ids}
        until = (datetime.now(timezone.utc) + DISMISSED_FOR).isoformat()
        removed = list(self.config.guide_channels_removed)
        for cid in channel_ids:
            if cid in suggested:
                self.config.epg_dismissed_channels[cid] = until
            elif cid not in removed:
                removed.append(cid)
        self.config.guide_channels_removed = removed
        self.config.epg_watchlist_channels = [c for c in self.config.epg_watchlist_channels if c not in channel_ids]
        _cfgsave.save_soon(self)
        self.watchlist_changed.emit()
        self._reload_your_channels()

    def _restore_your_channel(self, channel_id: str) -> None:
        self.config.guide_channels_removed = [c for c in self.config.guide_channels_removed if c != channel_id]
        self.config.epg_dismissed_channels.pop(channel_id, None)
        _cfgsave.save_soon(self)
        self._show_removed()                    # at once; the channel itself follows its read
        self._reload_your_channels()

    def _dismissed_ids(self) -> set[str]:
        """The suggestions you removed that are still away."""
        now = _now_utc()
        return {cid for cid, until in self.config.epg_dismissed_channels.items() if _parse_iso(until) > now}

    # ── the ones you removed ───────────────────────────────────────────────

    def _removed_ids(self) -> list[str]:
        return list(dict.fromkeys([*self.config.guide_channels_removed, *sorted(self._dismissed_ids())]))

    def _toggle_removed(self) -> None:
        self._removed_host.setVisible(self._removed_host.isHidden())
        self._show_removed()

    def _show_removed(self) -> None:
        """"3 removed", and while it is open each of them with its way back."""
        gone = self._removed_ids()
        self.removed_btn.setText(f"{len(gone)} removed")
        self.removed_btn.setVisible(bool(gone))
        self._removed_host.setVisible(bool(gone) and not self._removed_host.isHidden())
        _icon_utils.set_button_icon(self.removed_btn, "expand" if self._removed_host.isHidden() else "collapse")
        clear_layout(self._removed_layout)
        if self._removed_host.isHidden():
            return
        from streamselect.data.layer import Data
        names = Data(self.db).guide.channel_titles(gone)
        for cid in gone:
            line = QWidget()
            row = QHBoxLayout(line)
            row.setContentsMargins(8, 0, 0, 0)
            name = QLabel(names.get(cid) or "A channel that no longer exists")
            _theme.style(name, "TEXT_MD")
            back = QPushButton("Bring back")
            back.setFlat(True)
            _theme.style(back, "LINK_BTN_SM")
            back.setToolTip(f"List {name.text()} again")
            back.clicked.connect(lambda _=False, c=cid: self._restore_your_channel(c))
            row.addWidget(name)
            row.addWidget(back)
            row.addStretch(1)
            self._removed_layout.addWidget(line)
