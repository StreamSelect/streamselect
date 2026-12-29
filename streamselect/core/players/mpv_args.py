"""The stream-access rules (:mod:`streamselect.core.stream_access`) as mpv flags.

The player and the stream-details probe both launch mpv on a stream URL, and
both start the command line with :func:`stream_args`.
"""

from __future__ import annotations

from streamselect.core.players.mpv_binary import accepts_flag
from streamselect.core.stream_access import StreamAccess, ffmpeg_reconnect_options, playback


def _reconnect_flag(policy: StreamAccess) -> str | None:
    options = ffmpeg_reconnect_options(policy)
    if not options:
        return None
    return "--stream-lavf-o=" + ",".join(f"{k}={v}" for k, v in options.items())


def _read_timeout_flag(policy: StreamAccess) -> str:
    # 0 = FFmpeg's default: no read timeout. mpv's own default is 60s, so
    # "never" has to be said explicitly.
    seconds = policy.read_timeout_s
    return f"--network-timeout={0 if seconds is None else f'{seconds:g}'}"


#: mpv falls back to yt-dlp when ffmpeg cannot open a URL. For a provider
#: stream that fallback just re-requests the same URL from the provider — one
#: more refused hit on a one-connection account (ledger D62). Xtream stream
#: URLs carry /live/, /movie/ or /series/; trailer links (YouTube) never do, so
#: they keep the fallback they need.
NO_YTDL_FOR_PROVIDER_STREAMS = "--script-opts=ytdl_hook-exclude=/live/|/movie/|/series/"

#: The flags as shipped; :func:`stream_args` builds them from the setting in force.
RECONNECT_FLAG = _reconnect_flag(playback())
NO_READ_TIMEOUT_FLAG = _read_timeout_flag(playback())


#: mpv 0.42 reads http(s) with its own libcurl code by default, which ignores the
#: reconnect options above: a dropped stream just stops, and a refused first
#: connection is never retried (measured 2026-12-25 against a one-connection server
#: and a real source). FFmpeg's reader obeys them.
FFMPEG_NETWORK_FLAG = "--curl-enabled=no"


def stream_args(policy: StreamAccess | None = None) -> list[str]:
    """User-Agent, reconnect and read-timeout flags — in that order — then the rest.

    The order matters: user-supplied args come after these, so mpv's last-value
    rule lets the user override any of them.
    """
    policy = policy or playback()
    reconnect = _reconnect_flag(policy)
    return [f"--user-agent={policy.user_agent}",
            *([reconnect] if reconnect else []),
            _read_timeout_flag(policy),
            NO_YTDL_FOR_PROVIDER_STREAMS,
            *([FFMPEG_NETWORK_FLAG] if accepts_flag(FFMPEG_NETWORK_FLAG) else [])]


#: A live channel has no end, so a connection that closes cleanly was cut. FFmpeg
#: since 2026-11-19 (after 9.1) reads that as "finished" unless told otherwise. Live
#: only: a movie would ask again when it really ends. ``-append`` adds it to
#: ``RECONNECT_FLAG`` for this one stream; mpv takes it off again for the next.
LIVE_RECONNECT_OPTION = ("stream-lavf-o-append", "reconnect_at_eof=1")


def file_options(start_seconds: int = 0, subtitles_off: bool = False,
                 live_reconnect: bool = False,
                 subtitles: dict[str, str] | None = None) -> dict[str, str]:
    """The mpv options that belong to one stream rather than to the window.

    The one list both launch routes read: ``loadfile``'s per-file options
    string and a standalone process's command line. *subtitles* are the options of the
    file the user picked (``subtitle_choices.player_options``).
    """
    options: dict[str, str] = {}
    if start_seconds > 0:
        options["start"] = str(start_seconds)   # begin at the resume point, no seek race
    if subtitles_off:
        options["sid"] = "no"
    if live_reconnect:
        name, value = LIVE_RECONNECT_OPTION
        options[name] = value
    return {**options, **(subtitles or {})}


#: Options that carry free text: a title, a path.
_FREE_TEXT = ("force-media-title", "sub-files-append")


def _option(name: str, value: str) -> str:
    """One ``key=value`` of a ``loadfile``. The list is comma-separated and has NO backslash
    escapes: "A rey muerto\\, rey puesto" was refused and the episode silently never queued.
    mpv's own quoting, ``%<byte length>%<value>``, carries any character."""
    return f"{name}=%{len(value.encode('utf-8'))}%{value}" if name in _FREE_TEXT else f"{name}={value}"


def loadfile_command(url: str, options: dict[str, str], mode: str = "replace") -> list:
    """The IPC command that plays *url* in a running window: ``loadfile <url> <mode>
    <index> <options>``, the options one comma-separated ``key=value`` string."""
    command: list = ["loadfile", url, mode]
    if options:
        command += [0, ",".join(_option(k, v) for k, v in options.items())]
    return command


#: mpv's label for the normalization filter: it is what lets a running player
#: add or remove this one filter without touching any other, and adding it twice
#: replaces rather than stacks it.
_NORMALIZE_LABEL = "@streamselect-normalize"

#: Lifts quiet passages and leaves loud ones alone; ``m`` caps the gain at 10x.
#: Chosen by measurement in mpv 0.41 for "voices too quiet, explosions fine", on
#: a clip with voice 24 dB under effects: voice -32 -> -15 dB, effects -8 -> -9 dB.
#: ``loudnorm`` was the obvious pick and is wrong for this: it targets overall
#: loudness, so it took the voice DOWN to -35 dB.
_NORMALIZE_FILTER = f"{_NORMALIZE_LABEL}:lavfi=[dynaudnorm=f=150:g=15:p=0.9:m=10]"

#: Settings value -> mpv ``audio-channels``. "auto" is mpv's own default, which
#: passes surround through when the output supports it and adds no launch flag.
_DOWNMIX_CHANNELS = {"auto": "auto-safe", "stereo": "stereo", "mono": "mono"}


def _override_all(config) -> bool:
    return bool(getattr(config, "mpv_args_override_all", False))


def normalize_wanted(config) -> bool:
    """Whether playback should normalize volume.

    "Override all" means mpv receives only the user's own flags, so it turns this
    off too, for a running player as much as for a new one.
    """
    return bool(getattr(config, "normalize_volume", False)) and not _override_all(config)


def downmix_channels(config) -> str:
    """The mpv ``audio-channels`` value for the downmix setting."""
    if _override_all(config):
        return _DOWNMIX_CHANNELS["auto"]
    return _DOWNMIX_CHANNELS.get(getattr(config, "audio_downmix", "auto"),
                                 _DOWNMIX_CHANNELS["auto"])


def software_decoding_wanted(config) -> bool:
    """Whether the Video decoder setting asks for software decoding."""
    return getattr(config, "video_decoder", "auto") == "software" and not _override_all(config)


#: Settings value -> what a right click does in the player. "menu" is mpv 0.42's own
#: default (its context menu), so it adds no launch flag; earlier mpv paused instead.
_RIGHT_CLICK = {"menu": "script-binding select/context-menu", "pause": "cycle pause"}


def right_click_action(config) -> str:
    """The Right click setting; "menu" (mpv's own) while Override all is on."""
    value = getattr(config, "player_right_click", "menu")
    return "menu" if _override_all(config) or value not in _RIGHT_CLICK else value


def right_click_command(action: str) -> list[str]:
    """The IPC command that binds a running player's right click to *action*.

    A ``keybind`` outranks mpv's built-in binding without touching the user's own
    input.conf; the launch flag sends the same command (``--input-commands``).
    """
    return ["keybind", "MBTN_RIGHT", _RIGHT_CLICK[action]]


def decoder_command(software: bool) -> list[str]:
    """The IPC command that switches a running player's decoder."""
    return ["set_property", "hwdec", "no" if software else "auto-safe"]


def player_setting_args(config) -> list[str]:
    """Launch flags for the player settings; empty when they are all off.

    "Automatic" adds no ``--hwdec`` flag, so a choice in the user's own mpv.conf
    still stands.
    """
    args = [f"--af-add={_NORMALIZE_FILTER}"] if normalize_wanted(config) else []
    if software_decoding_wanted(config):
        args.append("--hwdec=no")
    channels = downmix_channels(config)
    if channels != _DOWNMIX_CHANNELS["auto"]:
        args.append(f"--audio-channels={channels}")
    right_click = right_click_action(config)
    if right_click != "menu":
        _keybind, key, command = right_click_command(right_click)
        args.append(f'--input-commands=keybind {key} "{command}"')
    return args


def normalize_active(af_chain: object) -> bool:
    """Whether a player's ``af`` property already holds the normalization filter."""
    label = _NORMALIZE_LABEL.removeprefix("@")
    return isinstance(af_chain, list) and any(
        isinstance(f, dict) and f.get("label") == label for f in af_chain
    )


def normalize_command(enabled: bool) -> list[str]:
    """The IPC command that turns normalization on or off in a running player."""
    return ["af", "add", _NORMALIZE_FILTER] if enabled else ["af", "remove", _NORMALIZE_LABEL]
