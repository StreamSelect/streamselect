"""Which of the subtitles found should be in time with the video.

A source's answers carry no rating or download count, so the order comes from what can
be checked: the language, the speed the file was made for, whether its timing agrees with
the other files, and the kind of release. Pure functions: no network, no database.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

#: Frame rates closer than this are one speed written two ways (23.976 / 23.98).
_SAME_SPEED = 0.0005
#: Further apart than this and the lines drift out of time (25 against 23.976 is 4%).
_OTHER_SPEED = 0.01
#: A file whose last line comes before this share of the film is only a part of it.
_PART_OF_FILM = 0.75

_RELEASES = (("Blu-ray", r"blu-?ray|bd-?rip|br-?rip|bdremux"), ("HD-DVD", r"hd-?dvd"),
             ("Web", r"web-?dl|web-?rip|\bweb\b|\bamzn\b|\bnf\b"), ("HDTV", r"hdtv"),
             ("DVD", r"dvd"), ("TV", r"\btv-?rip|dsr"))
_PART = re.compile(r"\b(?:cd|disc|part)[ ._-]?[1-4]\b", re.IGNORECASE)
_HEARING = re.compile(r"(?:^|[ ._\[(-])(?:sdh|hi|cc)(?=$|[ ._\])-])", re.IGNORECASE)
_CUE_END = re.compile(r"-->\s*(\d{1,2}):(\d\d):(\d\d)|-->\s*(\d\d):(\d\d)[.,]\d")


@dataclass(frozen=True)
class FoundSubtitle:
    """One file a source offers. ``ends_s`` and ``text`` are None until it is downloaded."""

    url: str
    language: str
    name: str = ""
    release: str = ""
    fps: float | None = None
    source: str = ""
    ends_s: int | None = None
    text: str | None = None
    #: Filled by :func:`rank`.
    reasons: tuple[str, ...] = ()
    warning: str = ""

    @property
    def hearing_impaired(self) -> bool:
        return bool(_HEARING.search(self.name))

    @property
    def label(self) -> str:
        """"Blu-ray, for hard of hearing": what tells two files in one language apart."""
        parts = [self.release or "Unknown release"]
        if self.hearing_impaired:
            parts.append("for hard of hearing")
        return ", ".join(parts)


def release_kind(text: str | None) -> str:
    """"Blu-ray", "Web", … named in *text*, or ""."""
    return next((kind for kind, pattern in _RELEASES
                 if re.search(pattern, text or "", re.IGNORECASE)), "")


def last_line_s(text: str) -> int | None:
    """When the last line leaves the screen, in seconds; None when *text* has no timed lines."""
    ends = [int(h) * 3600 + int(m) * 60 + int(s) if h else int(mm) * 60 + int(ss)
            for h, m, s, mm, ss in _CUE_END.findall(text)]
    return max(ends) if ends else None


def _speeds_apart(a: float | None, b: float | None) -> float | None:
    return abs(a / b - 1) if a and b else None


def rank(found: list[FoundSubtitle], languages: list[str], *, fps: float | None = None,
         length_s: float | None = None, release: str = "", tolerance_s: int = 2) -> list[FoundSubtitle]:
    """*found*, best first, each with why it ranks where it does.

    Args:
        found: The files, downloaded or not.
        languages: The user's languages, best first.
        fps: The video's frame rate, once it has been measured.
        length_s: The film's running time, when known.
        release: The kind of release the user's copy says it is.
        tolerance_s: Last lines this close together count as the same timing.
    """
    timed = [f for f in found if f.ends_s is not None]

    def agreeing(f: FoundSubtitle) -> int:
        return sum(1 for o in timed if o is not f and abs(o.ends_s - f.ends_s) <= tolerance_s)

    in_time = [f.ends_s for f in timed
               if (apart := _speeds_apart(f.fps, fps)) is not None and apart <= _SAME_SPEED]
    agree = {id(f): agreeing(f) for f in timed}
    usual = max(timed, key=lambda f: (agree[id(f)], f.ends_s)).ends_s if timed else None
    whole = length_s or usual
    out = []
    for place, f in enumerate(found):
        apart = _speeds_apart(f.fps, fps)
        same_speed = apart is not None and apart <= _SAME_SPEED
        others = agree.get(id(f), 0)
        warning, trouble = "", 0
        if _PART.search(f.name) or (f.ends_s and whole and f.ends_s < whole * _PART_OF_FILM):
            warning, trouble = "Covers only part of it", 2
        elif apart is not None and apart > _OTHER_SPEED and not (      # the stated speed can be wrong
                f.ends_s and any(abs(f.ends_s - end) <= tolerance_s for end in in_time)):
            warning, trouble = "Made for a video at another speed: drifts further out as it plays", 1
        reasons = []
        if same_speed:
            reasons.append("Same speed as your video")
        if others:
            reasons.append(f"timing agrees with {others} other{'s' * (others != 1)}")
        if release and f.release == release:
            reasons.append("same kind of release")
        if reasons:
            reasons[0] = reasons[0][0].upper() + reasons[0][1:]
        lang = languages.index(f.language) if f.language in languages else len(languages)
        key = (lang, trouble, not same_speed, -others, f.hearing_impaired,
               not (release and f.release == release), place)
        out.append((key, replace(f, reasons=tuple(reasons), warning=warning)))
    return [f for _key, f in sorted(out, key=lambda pair: pair[0])]
