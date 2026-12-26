"""What a Guide row's right-click menu does to its channel, whichever tab it is on."""

from __future__ import annotations

from streamselect.gui.epg_widgets import add_record_programme_handler


def guide_channel_handlers(view, host, ctx, cid: str) -> dict:
    """The one-channel menu handlers the Guide's tabs share, by action name.

    *view* is the Guide, *host* the window that owns playing, favorites, the queue
    and ratings. A host without one of them leaves that action doing nothing.
    """
    def on_host(name: str, *args) -> None:
        if hasattr(host, name):
            getattr(host, name)(*args)

    def play() -> None:
        if hasattr(host, "play_channel_by_id"):
            host.play_channel_by_id(cid)
        else:
            view._play_channel(cid)

    handlers = {
        "play": play,
        "play_new_window": lambda: on_host("play_channel_new_window_by_id", cid),
        "favorite": lambda: on_host("_toggle_favorite_by_id", cid, not ctx.is_favorite),
        "queue": lambda: on_host("_remove_from_queue" if ctx.in_queue else "_add_to_queue", cid),
    }
    add_record_programme_handler(handlers, ctx, host, cid)
    if ctx.media_type in ("movie", "series"):
        handlers["like"] = lambda: on_host("_toggle_rating", cid, 1)
        handlers["dislike"] = lambda: on_host("_toggle_rating", cid, -1)
    if ctx.media_type == "live":
        relink_or_clear = (view.epg_manager.relink_channel_epg if ctx.epg_link_blocked
                           else view.epg_manager.clear_channel_epg_link)
        handlers["clear_epg_link"] = lambda: relink_or_clear(cid)
    return handlers
