"""A ``##...##`` row in a live list: a category header, not a channel."""

import re

# A ##...## category header: 2+ leading hashes, a label, 2+ closing hashes.
# The closing run is NOT anchored to end-of-string — some providers append a
# trailing token after it (e.g. "#### BAMBINI HD/4K ##### · UHD"), which the
# old end-anchored pattern missed, leaking those headers in as channels.
_HASH_HEADER_RE = re.compile(r'^#{2,}\s*(.*?)\s*#{2,}\s*(.*)$')

# Superscript quality markers embedded in ## category headers ##
_SUPERSCRIPT_QUALITY: list[tuple[str, str]] = [
    ("ᴴᴰ",   "HD"),
    ("ᵁᴴᴰ",  "UHD"),
    ("ᴿᴬᵂ",  "RAW"),
    ("⁶⁰ᶠᵖˢ", "60FPS"),
    ("⁵⁰ᶠᵖˢ", "50FPS"),
]


def _parse_hash_header(name: str) -> tuple[str, str] | None:
    """Return (clean_label, quality_flags) if *name* is a ##...## header, else None.

    quality_flags is a comma-separated string of decoded markers (may be empty).
    """
    m = _HASH_HEADER_RE.match(name)
    if not m:
        return None
    label = m.group(1)
    flags: list[str] = []
    for superscript, flag in _SUPERSCRIPT_QUALITY:
        if superscript in label:
            label = label.replace(superscript, "").strip()
            flags.append(flag)
    return label.strip(), ",".join(flags)
