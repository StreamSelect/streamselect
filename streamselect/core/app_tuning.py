"""The app's own timings and limits: shipped defaults, and the user's choices.

Owner, 2026-11-18: "we should not be hardcoding ANYTHING in the app with regards to
the user experience … predefined but flexible." Sports values live in
``core/games/tuning.py`` (a value per sport); this is the same idea for the rest of
the app, with one value each. A number that shapes what the user sees is one
:class:`AppSpec` here, never a module constant; plumbing (lock waits, debounces,
network timeouts) stays a constant where it is used.

- Only what the user SET is stored (``Config.app_tuning_overrides``), as
  ``{key: [value, default_when_chosen]}``, so an improved default reaches everyone
  who never touched it and :func:`improved` can ask those who did.
- :func:`value` is read where the number is used, each time, never at import. The
  low-level code holds no ``Config``: ``__main__`` and Settings hand the stored
  choices to :func:`use` (same shape as ``core/url_policy.py``).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Mapping, Optional

from streamselect.core.games.tuning import Spec


@dataclass(frozen=True)
class AppSpec(Spec):
    """One value: ``group`` is the Settings page it shows on, ``default`` what ships.
    ``advanced`` ones sit behind that page's Advanced toggle."""

    default: int = 0
    advanced: bool = False


def _s(key: str, label: str, page: str, unit: str, lo: int, hi: int, default: int, suffix: str,
       tip: str, advanced: bool = False) -> AppSpec:
    return AppSpec(key, label, page, unit, lo, hi, suffix, tip, "", default=default, advanced=advanced)


SPECS: tuple[AppSpec, ...] = (
    AppSpec("play_end_margin", "Finished if it stops within:", "playback", "s", 5, 600,
            " s of the end",
            "A movie or episode that stops this close to its end finished. One that stops "
            "earlier was cut off by the source, and you are told.", "", default=60),
    AppSpec("guide_ending_soon", "A guide is ending soon within:", "metadata", "h", 1, 168, " h",
            "A source's guide is marked as running out when its last programme ends this soon",
            "", default=24),
    AppSpec("source_stale", "A source may be out of date after:", "interface", "h", 1, 720, " h",
            "When a channel won't play and its source was last refreshed longer ago than "
            "this, the message suggests refreshing it", "", default=24),
    AppSpec("versions_grouped", "Group a title's versions past:", "interface", "n", 1, 100,
            " versions",
            "With more versions than this, the details pane groups them by region instead of "
            "listing each one", "", default=12),
    AppSpec("tray_items", "Alerts listed in the menu:", "tray", "n", 1, 20, " of each kind",
            "The most sports alerts, and the most Watch Alerts, the tray menu lists", "", default=5),
    AppSpec("tray_ahead", "The menu looks ahead:", "tray", "h", 1, 72, " h",
            "Upcoming alerts further away than this are left off the tray menu", "", default=12),
    _s("tray_refresh", "Re-read the alerts every:", "tray", "min", 1, 60, 5, " min",
       "How often the tray menu and its tooltip catch up with the guide"),
    _s("tray_message", "A notification stays:", "tray", "s", 3, 60, 10, " s",
       "How long a system notification stays up, where your system lets the app choose"),
    # Playback
    _s("play_history_days", "Keep each play for:", "playback", "days", 7, 3650, 90, " days",
       "Older plays are kept as weekly totals for each source"),
    _s("wait_give_up", "Wait for a free connection for:", "playback", "min", 5, 720, 60, " min",
       "When a source says every connection is in use, how long to keep waiting before giving up"),
    _s("wait_check", "While waiting, check every:", "playback", "s", 10, 300, 30, " s",
       "How often the source is asked whether a connection is free", True),
    _s("wait_early", "Start checking early by:", "playback", "s", 0, 600, 60, " s",
       "When it is known how long a source usually takes to free a connection, the first "
       "check goes out this long before", True),
    _s("wait_carry", "Playing again continues a wait for:", "playback", "min", 1, 60, 5, " min",
       "Press Play again within this long after cancelling a wait and it carries on as the same one",
       True),
    _s("reconnect_wait", "Longest pause between reconnects:", "playback", "s", 8, 300, 60, " s",
       "When a stream drops, the player tries again with longer and longer pauses, up to this. "
       "Too short, and it gives up before the source has freed your old connection. Applies "
       "when the player next opens.", True),
    _s("stream_read_again", "Measure a stream again after:", "playback", "s", 5, 300, 30, " s",
       "Picture and sound details are read when a stream starts, and once more after this long, "
       "when the bitrate has settled", True),
    _s("fails_dim", "Dim a channel after:", "playback", "n", 1, 50, 3, " failed plays",
       "A channel you tried this many times without it playing is dimmed in the lists. Playing it "
       "once clears the count. Counts from the next failed play."),
    _s("fails_hide", "Hide a channel after:", "playback", "n", 2, 100, 6, " failed plays",
       "After this many failed plays a channel is left out of the lists until it plays again. "
       "Counts from the next failed play."),
    _s("deep_cache_gb", "Deep buffering keeps at most:", "playback", "n", 1, 500, 20, " GB",
       "Room on disk for titles played with deep buffering. The oldest go first, and it needs "
       "twice this much free to start.", True),
    # Subtitles
    _s("subtitle_show", "Best matches to show:", "subtitles", "n", 1, 20, 3, "",
       "How many are listed at first. The rest are behind \"Show more\"."),
    _s("subtitle_compare", "Compare the timing of:", "subtitles", "n", 0, 30, 8, " files",
       "This many of the likeliest files are downloaded in a search, to see which agree on when "
       "the lines are shown. More is surer and slower.", True),
    _s("subtitle_agree", "Timing agrees within:", "subtitles", "s", 0, 30, 2, " s",
       "Two files whose last lines end this close together count as having the same timing", True),
    _s("subtitle_step", "Each timing step:", "subtitles", "n", 10, 5000, 100, " ms",
       "How far \"earlier\" and \"later\" in the player's menu move the subtitles", True),
    _s("subtitle_wait", "Wait for a source:", "subtitles", "s", 2, 60, 10, " s",
       "A source that takes longer to answer is skipped", True),
    _s("subtitle_max_mb", "Largest subtitle file:", "subtitles", "n", 1, 20, 2, " MB",
       "Anything larger is not a subtitle file and is not downloaded", True),
    # Recording
    _s("record_minutes", "Without a guide, record for:", "recording", "hm", 5, 720, 120, "",
       "How long a recording runs when the channel's guide doesn't say when the programme ends, "
       "and what the time window starts out as"),
    # Signal checking
    _s("signal_again", "Check a channel again after:", "signal", "min", 5, 1440, 30, " min",
       "How long the result of a check stands"),
    # Content
    _s("event_length", "An event with no end time lasts:", "content", "hm", 30, 720, 240, "",
       "How long a live event counts as on when the source gives only its start"),
    _s("upcoming_cutoff", "Upcoming events, without a schedule:", "content", "h", 1, 720, 24, " h",
       "Upcoming events hidden \"until the next refresh\" use this for a source that is only "
       "refreshed by hand or at launch"),
    # Guide
    _s("guide_keep", "Keep finished programmes for:", "metadata", "h", 6, 336, 24, " h",
       "Programmes that ended longer ago are removed after the next guide refresh"),
    _s("guide_filler", "Longer than this is not a real programme:", "metadata", "h", 2, 48, 12, " h",
       "Sources fill gaps with placeholders that last for days. They are left out when working "
       "out how far ahead a guide goes.", True),
    _s("guide_ahead", "My Channels shows the next:", "metadata", "h", 2, 24, 5, " h",
       "How far ahead the timeline of your channels in the guide goes"),
    _s("guide_most_played", "Most-played channels listed:", "metadata", "n", 0, 50, 8, " channels",
       "How many of the channels you play most join your pinned and favourite ones in the guide"),
    _s("guide_suggestions", "Suggested channels listed:", "metadata", "n", 0, 30, 5, " channels",
       "How many channels that often show what you watch for are suggested under yours"),
    _s("guide_repeat", "The same show again within:", "metadata", "min", 0, 60, 5, " min",
       "Some guides list a show twice on one channel, a few minutes apart. Within this, it "
       "counts as one.", True),
    # Watch Alerts
    _s("starts_soon", "Count down when it starts within:", "alerts", "hm", 5, 720, 60, "",
       "In Watch Alerts, something starting this soon says \"in 5 min\". Further away it shows "
       "the time it starts"),
    _s("alert_stays", "An alert stays on screen:", "alerts", "s", 3, 120, 10, " s",
       "How long the notification for one programme stays up"),
    _s("alert_burst_stays", "Several at once stay:", "alerts", "s", 3, 120, 15, " s",
       "How long one notification for several programmes stays up"),
    _s("alert_names", "Titles named in one alert:", "alerts", "n", 1, 10, 3, " titles",
       "When more programmes start together, the rest are counted"),
    _s("alert_channels", "Channels listed under a programme:", "alerts", "n", 1, 200, 15, " channels",
       "In the sidebar, a programme on several channels opens to a list of them. Past this many, "
       "a last line says how many more there are."),
    _s("alerts_start", "First check after launch:", "alerts", "s", 0, 900, 60, " s",
       "Alerts for new movies and series wait this long, so they don't slow the start", True),
    _s("alerts_repaint", "Update the times shown every:", "alerts", "s", 10, 300, 30, " s",
       "How often the Watch Alerts list moves its progress and countdowns along", True),
    # Sports
    _s("events_ahead", "List other events up to:", "sports", "h", 1, 168, 30, " h ahead",
       "How far ahead the Sports page's Everything else section looks"),
    _s("events_same_start", "One event if listings start within:", "sports", "min", 0, 60, 15, " min",
       "Listings of the same two teams that start this close together are one event. Two schools' women's and "
       "men's games are often on the same day, so keep it short.", True),
    _s("sports_guide_channels", "Channels a game lists before scrolling:", "sports", "n", 3, 100, 10, " channels",
       "In the Sports guide, a game you open lists this many channels at once; scroll the list for the rest"),
    _s("sports_repaint", "Update the Sports page every:", "sports", "s", 15, 600, 60, " s",
       "How often progress and on-now move along while Sports is open", True),
    _s("sports_alerts_check", "Check for games to announce every:", "sports", "s", 10, 300, 30, " s",
       "How often the app looks for an alerted game that is about to start", True),
    _s("sports_list_reread", "Re-read the alerted games every:", "sports", "s", 15, 600, 60, " s",
       "How often the games under Watch Alerts are read again", True),
    _s("games_start", "Look for games after launch in:", "sports", "s", 0, 600, 15, " s",
       "The first search for games waits this long after the channel list shows. Applies at "
       "the next start.", True),
    # Interface
    _s("message_time", "Messages stay on screen for:", "interface", "n", 25, 500, 100, " % of the usual",
       "Most messages go away after 5 to 12 seconds. 200 % keeps each one twice as long. Alerts "
       "for programmes and games have their own time."),
    _s("search_recent", "Latest searches on top:", "interface", "n", 1, 20, 5, " searches",
       "How many of your latest searches head the list under a search box. While you type, up "
       "to this many that match are offered."),
    _s("search_earlier", "Earlier searches below them:", "interface", "n", 0, 500, 50, " searches",
       "How many more searches each list keeps. The oldest are forgotten."),
    _s("see_all_cards", "Titles behind \"See all\":", "interface", "n", 60, 5000, 500, " titles",
       "The most titles a Discover row opens into. More take longer to show."),
    _s("recipe_cards", "Titles a recipe previews:", "interface", "n", 12, 300, 60, " titles",
       "How many of a recipe's titles show under it before \"Show all\""),
    _s("similar_titles", "Similar titles in the preview:", "interface", "n", 6, 100, 24, " titles",
       "How many titles by the same person or in the same genre the preview lists"),
    _s("explore_similar", "Similar titles in Explore:", "interface", "n", 6, 60, 18, " titles",
       "How many similar titles each Explore column lists"),
    _s("breakdown_titles", "Most copied titles listed:", "interface", "n", 10, 1000, 60, " titles",
       "How many of the most copied movies, series and channels Library Breakdown's Copies tab lists", True),
    _s("filter_capped_past", "Shorten a filter section past:", "interface", "n", 10, 500, 40, " values",
       "A longer section shows its most common values and a \"Show all\""),
    _s("filter_capped_to", "A shortened section shows:", "interface", "n", 5, 500, 30, " values",
       "How many values show before \"Show all\""),
    _s("recent_days", "\"Played recently\" means the last:", "interface", "days", 1, 365, 30, " days",
       "Used in a source's Analytics"),
    _s("update_check", "Look for a new version every:", "startup", "h", 1, 720, 24, " h",
       "How often the app asks whether a newer version is out"),
    _s("poster_smallest", "Smallest poster size:", "interface", "n", 40, 100, 60, " %",
       "Where the poster size slider starts. Applies when the app next starts.", True),
    _s("poster_largest", "Largest poster size:", "interface", "n", 100, 300, 180, " %",
       "Where the poster size slider ends. Applies when the app next starts.", True),
    _s("explore_titles", "Titles Explore starts from:", "interface", "n", 20, 2000, 200, " titles",
       "The most titles in Explore's first column for History, Favorites and the Queue", True),
    _s("explore_recommended", "Recommendations Explore starts from:", "interface", "n", 5, 200, 20,
       " titles", "How many recommendations Explore's first column lists", True),
    _s("catalog_check", "Check which sources are due every:", "interface", "min", 5, 1440, 60, " min",
       "How often the app looks for a source whose scheduled refresh is due", True),
    _s("live_check", "Check for due live refreshes every:", "interface", "min", 1, 60, 5, " min",
       "The same, for sources that refresh their live channels more often", True),
    _s("image_host_fails", "Rest an image site after:", "interface", "n", 1, 20, 3, " failures",
       "This many failed connections in a row and the site is left alone for a while", True),
    _s("image_host_rest", "Rest it for:", "interface", "h", 1, 72, 3, " h",
       "How long an image site that keeps failing is left alone", True),
    _s("image_url_rest", "Retry a missing image after:", "interface", "min", 1, 1440, 60, " min",
       "How long before an image the site did not have is asked for again", True),
    # Sidebar
    _s("history_rows", "Titles listed in History:", "sidebar", "n", 20, 5000, 300, " titles",
       "The most titles the sidebar's History lists"),
)
BY_KEY: dict[str, AppSpec] = {s.key: s for s in SPECS}

_chosen: dict[str, list] = {}


def chosen(overrides: Optional[Mapping]) -> dict[str, list]:
    """The stored choices this version knows: ``{key: [value, default_when_chosen]}``."""
    return {k: list(v) for k, v in (overrides or {}).items() if k in BY_KEY}


def use(overrides: Optional[Mapping]) -> None:
    """Take the user's stored choices; :func:`value` answers from them from now on."""
    global _chosen
    _chosen = chosen(overrides)


def in_use() -> dict[str, list]:
    """The choices :func:`use` took, for handing to a child process."""
    return chosen(_chosen)


def value(key: str) -> int:
    """What *key* is now: the user's choice, else the shipped default."""
    mine = _chosen.get(key)
    return int(mine[0]) if mine else BY_KEY[key].default


_UNITS = {"hm": "minutes", "min": "minutes", "h": "hours", "days": "days", "s": "seconds"}


def span(key: str) -> timedelta:
    """:func:`value` as a length of time."""
    return timedelta(**{_UNITS[BY_KEY[key].unit]: value(key)})


def ms(key: str) -> int:
    """:func:`value` in milliseconds, for a timer."""
    return int(span(key).total_seconds() * 1000)


def set_choice(overrides: dict, key: str, number: int) -> None:
    """Store the user's *number* for *key*, even when it equals today's default."""
    overrides[key] = [int(number), BY_KEY[key].default]


@dataclass(frozen=True)
class Improved:
    """A stored choice whose default has moved since the user chose."""

    key: str
    yours: int
    new: int
    was: int

    @property
    def spec(self) -> AppSpec:
        return BY_KEY[self.key]

    @property
    def heading(self) -> str:
        return "App"


def improved(overrides: Optional[Mapping]) -> list[Improved]:
    """Every stored choice whose default changed since it was chosen."""
    return [Improved(k, int(v), BY_KEY[k].default, int(was))
            for k, (v, was) in sorted(chosen(overrides).items()) if int(was) != BY_KEY[k].default]


def keep_mine(overrides: dict, item: Improved) -> None:
    """Keep the user's value; note the new default so this change is not asked again."""
    overrides[item.key] = [item.yours, item.new]


def take_new(overrides: dict, item: Improved) -> None:
    """Forget the choice: the value follows the defaults again."""
    overrides.pop(item.key, None)
