"""Audio languages the user corrected, laid over what a stream's own labels say.

A file can label its French audio "eng". The stored measurement keeps what the file
says (every replay writes it again); the correction is a list beside it, one entry per
audio track, applied wherever a measurement is read. An entry counts only while the
track still says what it said when it was corrected, so a replaced file is not misread.

Pure functions; ``StreamInfoRepository`` stores and applies them.
"""
from __future__ import annotations

from dataclasses import dataclass, field

#: One track's correction: ``{"said": the file's language code or "", "is": language name}``,
#: or None for a track left as the file says.
Fix = dict


def corrected_audio(tracks: list, fixes: "list[Fix | None]") -> list:
    """*tracks* (dicts with a ``lang``) with each corrected one carrying ``corrected``."""
    out = []
    for i, track in enumerate(tracks):
        fix = fixes[i] if i < len(fixes) else None
        if fix and fix["said"] == (track.get("lang") or ""):
            track = {**track, "corrected": fix["is"]}
        out.append(track)
    return out


def corrected_info(info: dict | None, fixes: "list[Fix | None]") -> dict | None:
    """A stored stream record with the corrections applied; *info* itself is not changed."""
    if not info or not fixes or not info.get("audio"):
        return info
    return {**info, "audio": corrected_audio(info["audio"], fixes)}


def fixes_for(tracks: list, languages: "list[str | None]") -> "list[Fix | None]":
    """What to store for *languages* (a name per track, None = as the file says); [] for none."""
    fixes = [{"said": t.get("lang") or "", "is": name} if name else None
             for t, name in zip(tracks, languages)]
    return fixes if any(fixes) else []


@dataclass(frozen=True)
class AudioLanguages:
    """What the "Wrong audio language?" window shows for one movie, channel or episode."""
    content_id: str
    title: str
    tracks: list = field(default_factory=list)      # stored audio tracks, corrections applied
    suggested: str = ""                             # the language the title's own code names
    episode: bool = False                           # can be corrected for the whole series
    whole_series: bool = False                      # the correction in use came from the series
