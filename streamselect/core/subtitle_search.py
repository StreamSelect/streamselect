"""Finding subtitles on the internet (owner, 2026-12-29).

A source is an address that answers in the format Stremio's subtitle add-ons share:
``/manifest.json`` says what it is, ``/subtitles/movie/<imdb>.json`` and
``/subtitles/series/<imdb>:<season>:<episode>.json`` list files. So a user adds one by its
address, and one reader serves them all. **Nothing that needs a key or a login is
accepted** (owner's rule): such a source is refused when it is added.

Sources go by IMDb number and libraries carry TMDb ones; Wikidata turns one into the
other, and Stremio's title list finds it by name and year when that fails. Neither needs
an account.

An address is untrusted: https only, nothing longer than asked for is read, and only text
subtitles are kept. Everything here blocks; run it off the UI thread.
"""

from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from functools import lru_cache
from urllib.parse import quote

import requests
from loguru import logger

from streamselect import __version__
from streamselect.core.region_codes import language_family
from streamselect.core.subtitle_defaults import subtitle_language_name
from streamselect.core.subtitle_ranking import FoundSubtitle, last_line_s, rank, release_kind

_WIKIDATA = "https://query.wikidata.org/sparql"
#: Wikidata's names for "TMDb movie ID" and "TMDb TV series ID".
_TMDB_PROPERTY = {"movie": "P4947", "series": "P4983"}
_TITLES = "https://v3-cinemeta.strem.io/catalog/{kind}/top/search={title}.json"
_HEADERS = {"User-Agent": f"StreamSelect/{__version__}"}
_LIST_BYTES = 8 * 1024 * 1024       # a source's list for one title: 100 KB is usual
_IMDB = re.compile(r"tt\d{5,}")


class SubtitleSourceError(Exception):
    """A source can't be used or didn't answer; the message is for the user."""


class NotASubtitleFile(SubtitleSourceError):
    """The file itself is no use, however often it is asked for."""


@dataclass(frozen=True)
class WantedTitle:
    """What subtitles are being looked for."""

    kind: str                       # "movie" | "series" (an episode of one)
    title: str
    year: int | None = None
    tmdb_id: str = ""
    season: int | None = None
    episode: int | None = None
    fps: float | None = None
    length_s: float | None = None
    release: str = ""


@dataclass(frozen=True)
class SearchLimits:
    """The user's settings for one search (``core/app_tuning.py``, page Subtitles)."""

    wait_s: int
    compare: int
    max_bytes: int
    tolerance_s: int


@dataclass(frozen=True)
class SearchResult:
    found: tuple[FoundSubtitle, ...] = ()
    problems: tuple[str, ...] = ()


# ── Reading an address ─────────────────────────────────────────────────────────

def _get(url: str, wait_s: float, max_bytes: int, params: dict | None = None) -> bytes:
    """The body at *url*: https only (also after a redirect), at most *max_bytes*."""
    if not url.lower().startswith("https://"):
        raise SubtitleSourceError("Only addresses that start with https:// are used")
    give_up = time.monotonic() + wait_s
    try:
        with requests.get(url, params=params, headers=_HEADERS, timeout=wait_s, stream=True) as reply:
            if not reply.url.lower().startswith("https://"):
                raise SubtitleSourceError("The address leads to one that isn't secure")
            if reply.status_code in (401, 402, 403):
                raise SubtitleSourceError("It refused, or wants a login")
            if reply.status_code == 429:
                raise SubtitleSourceError("It wants a pause between requests. Try again in a minute")
            if reply.status_code != 200:
                raise SubtitleSourceError(f"It answered with error {reply.status_code}")
            body = bytearray()
            for chunk in reply.iter_content(65536):
                body += chunk
                if time.monotonic() > give_up:      # a trickle never trips the timeout above
                    raise SubtitleSourceError("It took too long to answer")
                if len(body) > max_bytes:
                    raise NotASubtitleFile("Its answer is larger than allowed")
            return bytes(body)
    except requests.Timeout as exc:
        raise SubtitleSourceError("It took too long to answer") from exc
    except requests.RequestException as exc:
        raise SubtitleSourceError("It couldn't be reached") from exc


def _get_json(url: str, wait_s: float, params: dict | None = None) -> dict:
    try:
        data = json.loads(_get(url, wait_s, _LIST_BYTES, params))
    except ValueError as exc:
        raise SubtitleSourceError("Its answer isn't one StreamSelect understands") from exc
    if not isinstance(data, dict):
        raise SubtitleSourceError("Its answer isn't one StreamSelect understands")
    return data


def source_address(text: str) -> str:
    """The address a source is stored under, from whatever form was pasted."""
    url = re.sub(r"^stremio://", "https://", text.strip(), flags=re.IGNORECASE)
    if url and "://" not in url:
        url = "https://" + url
    url = re.sub(r"/(?:manifest\.json|configure)/?$", "", url.split("#")[0].split("?")[0]).rstrip("/")
    if not re.match(r"https://[^/\s]+\.[^/\s]+", url, re.IGNORECASE):
        raise SubtitleSourceError("Paste an address that starts with https://")
    return url


def check_source(text: str, wait_s: float) -> dict:
    """Read a source's description. Returns its settings row; raises when it can't be used."""
    url = source_address(text)
    manifest = _get_json(f"{url}/manifest.json", wait_s)
    offers = [r.get("name") if isinstance(r, dict) else r for r in manifest.get("resources") or []]
    if "subtitles" not in offers:
        raise SubtitleSourceError("That address doesn't offer subtitles")
    hints = manifest.get("behaviorHints")
    if isinstance(hints, dict) and hints.get("configurationRequired"):
        raise SubtitleSourceError("That source needs a key or a login, so it can't be used")
    prefixes = manifest.get("idPrefixes")
    if prefixes and "tt" not in prefixes:
        raise SubtitleSourceError("That source doesn't look titles up by their IMDb number")
    return {"name": str(manifest.get("name") or url.split("//")[1])[:60], "url": url, "enabled": True}


# ── Which title it is ──────────────────────────────────────────────────────────

@lru_cache(maxsize=256)
def _imdb_from_tmdb(kind: str, tmdb_id: str, wait_s: float) -> str:
    query = f'SELECT ?i WHERE {{ ?f wdt:{_TMDB_PROPERTY[kind]} "{tmdb_id}"; wdt:P345 ?i }} LIMIT 1'
    data = _get_json(_WIKIDATA, wait_s, {"query": query, "format": "json"})
    rows = (data.get("results") or {}).get("bindings") or []
    return rows[0]["i"]["value"] if rows else ""


def _plain(title: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", title.casefold()).split())


@lru_cache(maxsize=256)
def _imdb_from_title(kind: str, title: str, year: int | None, wait_s: float) -> str:
    """The one with this very name, and the year when we have one: never a near miss."""
    data = _get_json(_TITLES.format(kind=kind, title=quote(title, safe="")), wait_s)
    same = [m for m in data.get("metas") or [] if _plain(str(m.get("name", ""))) == _plain(title)]
    if year:
        same = [m for m in same if str(m.get("releaseInfo", ""))[:4] == str(year)]
    elif len(same) > 1:
        return ""
    return str(same[0].get("id", "")) if same else ""


def imdb_id(wanted: WantedTitle, wait_s: float) -> str:
    """*wanted*'s IMDb number, or "" when no one knows it for certain."""
    lookups = []
    if re.fullmatch(r"\d+", wanted.tmdb_id or ""):
        lookups.append(lambda: _imdb_from_tmdb(wanted.kind, wanted.tmdb_id, wait_s))
    if wanted.title:
        lookups.append(lambda: _imdb_from_title(wanted.kind, wanted.title, wanted.year, wait_s))
    unreachable = None
    for look in lookups:
        try:
            found = look()
        except SubtitleSourceError as exc:
            unreachable = exc
            continue
        if _IMDB.fullmatch(found or ""):
            return found
    if unreachable is not None:
        raise SubtitleSourceError("Couldn't look the title up. Try again in a moment")
    return ""


# ── The search ─────────────────────────────────────────────────────────────────

def _wanted_language(code: str, languages: list[str]) -> str:
    """The user's language *code* counts as, or "". Asking for Portuguese also finds the
    Brazilian one; asking for the Brazilian one finds only that."""
    name = subtitle_language_name(code)
    if name in languages:
        return name
    family = language_family(name)
    return family if family in languages else ""


def _fps(value) -> float | None:
    return value / 1000 if isinstance(value, (int, float)) and 10_000 <= value <= 120_000 else None


def _read_list(source: dict, path: str, languages: list[str], wait_s: float) -> list[FoundSubtitle]:
    rows = _get_json(f"{source['url']}{path}", wait_s).get("subtitles")
    out = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not str(row.get("url", "")).lower().startswith("https://"):
            continue
        language = _wanted_language(str(row.get("lang", "")), languages)
        if not language:
            continue
        name = str(row.get("subtitleFileName") or row.get("label") or row.get("movieReleaseName") or "")
        known = f"{row.get('releaseFormat') or ''} {name} {row.get('movieReleaseName') or ''}"
        out.append(FoundSubtitle(url=row["url"], language=language, name=name[:200],
                                 release=release_kind(known), fps=_fps(row.get("fpsMilli")),
                                 source=str(source.get("name", ""))))
    return out


def subtitle_text(body: bytes) -> str:
    """The subtitle file as text; raises when it isn't timed text (an archive, a web page)."""
    if body.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = body.decode("utf-16", errors="replace")
    else:
        try:
            text = body.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = body.decode("cp1252", errors="replace")
    if "\0" in text or last_line_s(text) is None:
        raise NotASubtitleFile("The file isn't a subtitle file StreamSelect can use")
    return text


def download(found: FoundSubtitle, limits: SearchLimits) -> FoundSubtitle:
    """*found* with its text and when its last line ends."""
    if found.text is not None:
        return found
    text = subtitle_text(_get(found.url, limits.wait_s, limits.max_bytes))
    return replace(found, text=text, ends_s=last_line_s(text))


def search(wanted: WantedTitle, languages: list[str], sources: list[dict],
           limits: SearchLimits) -> SearchResult:
    """Ask every enabled source, download the likeliest files to compare their timing, and rank."""
    number = imdb_id(wanted, limits.wait_s)
    if not number:
        return SearchResult(problems=(f"Couldn't tell which title \"{wanted.title}\" is",))
    path = f"/subtitles/movie/{number}.json"
    if wanted.kind == "series":
        path = f"/subtitles/series/{number}:{wanted.season}:{wanted.episode}.json"
    found, problems = [], []
    for source in sources:
        if not source.get("enabled", True):
            continue
        try:
            found += _read_list(source, path, languages, limits.wait_s)
        except SubtitleSourceError as exc:
            logger.warning("subtitle source {} failed: {}", source.get("url"), exc)
            problems.append(f"{source.get('name') or source.get('url')}: {exc}")
    how = {"fps": wanted.fps, "length_s": wanted.length_s, "release": wanted.release,
           "tolerance_s": limits.tolerance_s}
    found = list({f.url: f for f in found}.values())       # two sources may offer one file
    first = rank(found, languages, **how)

    def compared(f: FoundSubtitle) -> FoundSubtitle | None:
        try:
            return download(f, limits)
        except NotASubtitleFile as exc:
            logger.debug("subtitle file left out: {}", exc)
            return None                                    # it can't be used, so it isn't offered
        except SubtitleSourceError as exc:
            logger.debug("subtitle file not compared: {}", exc)
            return f

    # Two at a time: the default source answers "too many requests" to more.
    with ThreadPoolExecutor(max_workers=2) as pool:
        read = {f.text or f.url: f for f in reversed(list(pool.map(compared, first[:limits.compare])))
                if f is not None}                          # one file often has several entries
    read = list(reversed(read.values()))
    return SearchResult(tuple(rank(read + first[limits.compare:], languages, **how)), tuple(problems))
