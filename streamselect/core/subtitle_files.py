"""The downloaded subtitle files that are in use, one folder each."""

from __future__ import annotations

import hashlib
import re
import shutil
from pathlib import Path

from loguru import logger

from streamselect.core import app_paths


def save(content_id: str, language: str, label: str, url: str, text: str) -> str:
    """Write *text* and return its path. The file name is what the player's own track
    menu shows, so it is readable; the folder is what keeps two picks apart."""
    folder = app_paths.subtitles_dir() / hashlib.sha256(f"{content_id}\n{url}".encode()).hexdigest()[:24]
    folder.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^\w ,()-]", "", f"{language}, {label}").strip()[:80] or "Subtitles"
    path = folder / f"{name}{'.vtt' if text.lstrip().startswith('WEBVTT') else '.srt'}"
    path.write_text(text, encoding="utf-8")
    return str(path)


def remove(path: str | None) -> None:
    """Delete a file :func:`save` wrote, with its folder. Anything outside is left alone."""
    if not path:
        return
    folder = Path(path).parent
    if folder.parent != app_paths.subtitles_dir():
        logger.warning("Not a saved subtitle, left alone: {}", path)
        return
    shutil.rmtree(folder, ignore_errors=True)
