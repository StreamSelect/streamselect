"""Finding, choosing and timing subtitles: what the details pane, the right-click menus
and the player's own menu ask for, done off the UI thread.

*host* is the MainWindow. Playing never waits on any of this: a pick is only handed to
the player when it has been saved.
"""

from __future__ import annotations

from typing import Any

from loguru import logger
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QMenu

from streamselect.core import app_tuning, subtitle_choices, subtitle_files, subtitle_search
from streamselect.core.subtitle_search import SearchLimits, SearchResult, SubtitleSourceError

_SHIFT_PROPS = ["sub-delay", "current-tracks/sub/external-filename"]


def limits() -> SearchLimits:
    return SearchLimits(wait_s=app_tuning.value("subtitle_wait"),
                        compare=app_tuning.value("subtitle_compare"),
                        max_bytes=app_tuning.value("subtitle_max_mb") * 1024 * 1024,
                        tolerance_s=app_tuning.value("subtitle_agree"))


def connect(host: Any) -> None:
    """Wire the details pane's section."""
    section = host.details_pane.subtitles
    section.search_requested.connect(lambda: find(host))
    section.picked.connect(lambda found: choose(host, found))
    section.remove_requested.connect(lambda: remove(host))
    section.timing_reset_requested.connect(lambda: reset_timing(host))


def apply_settings(host: Any) -> None:
    """Take the stored picks into use, or put them aside while the setting is off."""
    section = host.details_pane.subtitles
    if host.config.subtitle_search_enabled is not True:
        subtitle_choices.use(())
        section.refresh()
        return

    def read(data):
        picks, gone = data.subtitles.chosen()
        for path in gone:
            subtitle_files.remove(path)
        return picks

    def use(picks) -> None:
        subtitle_choices.use(picks)
        section.refresh()

    host._run_data(read, use, on_error=lambda e: logger.warning("Subtitle picks not read: {}", e))


# ── Finding ────────────────────────────────────────────────────────────────────

def find(host: Any) -> None:
    """Search for the movie or episode the details pane shows."""
    section, config = host.details_pane.subtitles, host.config
    content_id = section.content_id
    if not content_id or section.searching(content_id):
        return
    languages = list(config.subtitle_languages)
    sources = [dict(s) for s in config.subtitle_sources if s.get("enabled", True)]
    if not (languages and sources):
        host.status("Choose a language and a subtitle source in Settings → Subtitles", ms=6000, level="warn")
        return
    section.set_searching(content_id)
    allowed = limits()

    def query(data) -> SearchResult:
        wanted = data.subtitles.wanted(content_id)
        if wanted is None:
            return SearchResult(problems=("This title is no longer in your library",))
        return subtitle_search.search(wanted, languages, sources, allowed)

    def failed(error: Exception) -> None:
        known = isinstance(error, SubtitleSourceError)
        logger.warning("Subtitle search failed: {}", error)
        section.set_result(content_id, SearchResult(
            problems=(str(error) if known else "The search didn't work. Try again in a moment",)))

    host._run_data(query, lambda result: section.set_result(content_id, result), on_error=failed)


def _reveal_and_find(host: Any) -> None:
    pane = host.details_pane
    section = pane.subtitles
    if section.content_id is None:
        return
    section.expand()
    find(host)
    QTimer.singleShot(0, lambda: pane.reveal(section))      # after the pane has laid out


def find_for_channel(host: Any, channel_id: str) -> None:
    """Right-click → Find subtitles: open the title's details and start the search there."""
    host._open_details_panel()
    host.show_channel_details_by_id(channel_id, on_shown=lambda: _reveal_and_find(host))


def find_for_episode(host: Any, episode_id: str) -> None:
    host._open_details_panel()
    host.show_episode_details_by_id(episode_id, on_shown=lambda: _reveal_and_find(host))


# ── Choosing ───────────────────────────────────────────────────────────────────

def _tell_players(host: Any, content_id: str, *commands: list) -> None:
    """Send *commands*, in order, to the windows playing *content_id* now."""
    player_manager = host.player_manager
    keys = [k for k in player_manager.active_keys()
            if (host._content_in_window(k) or ("", ""))[1] == content_id]
    if not keys:
        return
    host._run_data(
        lambda _data: [player_manager.send_command(c, key=k) for k in keys for c in commands],
        lambda _sent: None,
        on_error=lambda e: logger.warning("The player didn't take the subtitles: {}", e))


def choose(host: Any, found) -> None:
    """Download *found* if the search didn't, save it, and use it from now on."""
    section = host.details_pane.subtitles
    content_id, allowed = section.content_id, limits()

    def save(data):
        full = subtitle_search.download(found, allowed)
        path = subtitle_files.save(content_id, full.language, full.label, full.url, full.text)
        pick, replaced = data.subtitles.choose(content_id, full, path)
        subtitle_files.remove(replaced)
        return pick

    def saved(pick) -> None:
        subtitle_choices.keep(pick)
        section.close_list(content_id)
        host.status(f"{pick.language} subtitles chosen for this copy", ms=4000)
        # The delay first: it belongs to the file that is about to be shown.
        _tell_players(host, content_id, ["set_property", "sub-delay", pick.delay_ms / 1000],
                      ["sub-add", pick.path, "select"])

    def failed(error: Exception) -> None:
        logger.warning("Subtitles not saved: {}", error)
        host.status(f"Couldn't use those subtitles: {error}", ms=6000, level="warn")
        section.refresh()                                  # the radio button back where it was

    host._run_data(save, saved, on_error=failed)


def remove(host: Any) -> None:
    section = host.details_pane.subtitles
    content_id = section.content_id
    pick = subtitle_choices.for_content(content_id)
    if pick is None:
        return

    def forget(data) -> None:
        subtitle_files.remove(data.subtitles.forget(content_id))

    def forgotten(_none) -> None:
        subtitle_choices.drop(content_id)
        section.close_list(content_id)
        host.status("Subtitles removed from this copy", ms=4000)
        _tell_players(host, content_id, ["sub-remove"], ["set_property", "sub-delay", 0])

    host._run_data(forget, forgotten, on_error=lambda e: _not_stored(host, e))


def _not_stored(host: Any, error: Exception) -> None:
    logger.warning("Subtitle choice not stored: {}", error)
    host.status("Couldn't save that. Try again in a moment", ms=6000, level="warn")
    host.details_pane.subtitles.refresh()


# ── Timing ─────────────────────────────────────────────────────────────────────

def reset_timing(host: Any) -> None:
    section = host.details_pane.subtitles
    pick = subtitle_choices.for_content(section.content_id)
    if pick is None:
        return

    def stored(_none) -> None:
        subtitle_choices.keep(subtitle_choices.shifted(pick, 0))
        section.refresh()
        _tell_players(host, pick.content_id, ["set_property", "sub-delay", 0])

    host._run_data(lambda data: data.subtitles.shift(pick.content_id, pick.path, 0), stored,
                   on_error=lambda e: _not_stored(host, e))


def capture_shift(host: Any, key: str | None) -> None:
    """Worker: a window's subtitle timing was changed, with the player's keys or from the
    menu — remember it for the pick it is showing. Asks the player nothing without one."""
    if not subtitle_choices.any_chosen() or host.config.subtitle_remember_shift is not True:
        return
    try:
        props = host.player_manager.get_properties(_SHIFT_PROPS, key=key) or {}
        pick = subtitle_choices.for_path(props.get("current-tracks/sub/external-filename"))
        delay = props.get("sub-delay")
        if pick is None or not isinstance(delay, (int, float)):
            return
        delay_ms = round(delay * 1000)
        if delay_ms == pick.delay_ms:
            return
        host.data.subtitles.shift(pick.content_id, pick.path, delay_ms)
        subtitle_choices.keep(subtitle_choices.shifted(pick, delay_ms))
        host.details_pane.subtitles.stale.emit()
    except Exception as e:                       # a readout, never a reason to stop playback
        logger.debug("Subtitle timing not saved: {}", e)


# ── The player's menu ──────────────────────────────────────────────────────────

def add_player_items(host: Any, menu: QMenu, live) -> None:
    """Timing and "Choose another…", after the tracks in the Subtitles submenu (or in the
    menu itself when the stream has no subtitles). Nothing while the setting is off."""
    if getattr(host.config, "subtitle_search_enabled", False) is not True or not live.content:
        return
    kind, content_id = live.content
    if kind != "episode" and host._channel_is_live(content_id):
        return
    shown = any(t.selected for t in live.subs)
    if shown:
        step = app_tuning.value("subtitle_step") / 1000
        menu.addSeparator()
        for sign, word in ((-1, "earlier"), (1, "later")):
            text = f"Show {step:g} s {word}"
            action = menu.addAction(text)
            action.setToolTip("If the lines come too late or too early")
            action.triggered.connect(lambda _c, by=sign * step, said=text: host._send_player_command(
                ["add", "sub-delay", by], live.key, f"Subtitles: {said[0].lower()}{said[1:]}"))
        if live.sub_delay_ms:
            way = "later" if live.sub_delay_ms > 0 else "earlier"
            action = menu.addAction(f"Reset timing (now {abs(live.sub_delay_ms) / 1000:g} s {way})")
            action.setToolTip("Show the lines at their own times again")
            action.triggered.connect(lambda _c: host._send_player_command(
                ["set_property", "sub-delay", 0], live.key, "Subtitle timing reset"))
        menu.addSeparator()
    search = menu.addAction("Choose another…" if shown else "Find subtitles…")
    search.setToolTip("Look for subtitles on the internet, in the details panel")
    go = find_for_episode if kind == "episode" else find_for_channel
    search.triggered.connect(lambda _c: go(host, content_id))
