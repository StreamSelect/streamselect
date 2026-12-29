"""What the subtitle settings start out as, and the languages they offer.

Apart from ``subtitle_search`` so that ``config`` can read it without the network code.
"""

from __future__ import annotations

import locale

from streamselect.core.region_codes import ISO_639_1_LANGUAGE_NAMES, SUBTITLE_LANGUAGE_CODES
from streamselect.core.stream_info import language_name


def default_sources() -> list[dict]:
    return [{"name": "OpenSubtitles v3", "url": "https://opensubtitles-v3.strem.io", "enabled": True}]


def system_language() -> list[str]:
    """The computer's own language, else English."""
    name = language_name((locale.getlocale()[0] or "").split(".")[0])
    return [name if name in ISO_639_1_LANGUAGE_NAMES.values() else "English"]


def subtitle_language_name(code: str) -> str:
    """The name of a subtitle source's language code: "pob" → "Portuguese (Brazil)"."""
    return SUBTITLE_LANGUAGE_CODES.get(code.strip().lower()) or language_name(code)


def languages_to_pick() -> list[str]:
    """Every language a search can be limited to, by name."""
    return sorted({*ISO_639_1_LANGUAGE_NAMES.values(), *SUBTITLE_LANGUAGE_CODES.values()})
