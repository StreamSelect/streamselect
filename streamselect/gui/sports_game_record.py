"""Record a game from the Sports view (owner, 2026-11-29: "make it work for tomorrow's game").

A game's right-click menu offers "Record this game": the channel the card plays (the
league's preferred package, else the best-ranked feed), from the game's start to its
start plus the sport's usual length. The recording manager adds its usual margins
(a little early, a quarter-hour late, because games overrun) and the window can be
extended while it records. It ends in ``MainWindow.schedule_recording_from_programme``,
the path a guide programme's Record takes, so conflicts and the "Recording until…"
notice exist once.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from PyQt6.QtWidgets import QMenu

from streamselect.core.epg_utils import to_local
from streamselect.core.time_display import clock_text
from streamselect.core.games.read import GameDTO, best_feed
from streamselect.gui.game_card import preferred_feed_id

#: A sport with no settings: long enough for most games; the recording can be extended.
_FALLBACK_LENGTH = timedelta(hours=3)


def record_choice(game: GameDTO, preferred_key: Optional[str]):
    """The feed a recording of *game* takes: the one the card plays."""
    chosen = preferred_feed_id(game, preferred_key)
    feed = next((f for f in game.playable if f.channel_id == chosen), None) if chosen else None
    return feed or best_feed(game)


def record_window(game: GameDTO, settings) -> tuple[datetime, datetime]:
    """The game's window (UTC-naive, unpadded): its start to start + the usual length."""
    length = getattr(settings, "usual_length", None) or _FALLBACK_LENGTH
    return game.start_utc, game.start_utc + length


def add_record_action(menu: QMenu, view, game: GameDTO) -> None:
    """Add "Record this game" to *menu*, wired to *view*'s ``recordGameRequested``."""
    feed = record_choice(game, view._prefs(game.league_key).get("preferred"))
    if feed is None:
        return
    start, end = record_window(game, view.sports.get(game.sport))
    act = menu.addAction(f"Record this game  ({feed.title})")
    act.setToolTip(f"Records {feed.title} from {clock_text(to_local(start))} until about "
                   f"{clock_text(to_local(end))}, with a few minutes either side. StreamSelect has to "
                   "be running; it takes this source's connection, with a countdown if you're "
                   "watching something.")
    act.triggered.connect(lambda: view.recordGameRequested.emit(feed.channel_id, start, end, game.matchup))
