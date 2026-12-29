"""The subtitles picked for movies and episodes, and what a search needs to know of a title."""

from __future__ import annotations

import re

from sqlalchemy import select

from streamselect.core.database import ChannelDB, EpisodeDB
from streamselect.core.playback_models import StreamInfoDB
from streamselect.core.subtitle_choices import ChosenSubtitle
from streamselect.core.subtitle_models import SubtitleChoiceDB
from streamselect.core.subtitle_ranking import FoundSubtitle, release_kind
from streamselect.core.subtitle_search import WantedTitle
from streamselect.data.areas.base import Area


def _fingerprint(session, content_id: str) -> str | None:
    """Which title an id stands for today; None when the library no longer has it."""
    channel = session.execute(select(ChannelDB.detected_title, ChannelDB.name)
                              .where(ChannelDB.id == content_id)).first()
    if channel is not None:
        return (channel.detected_title or channel.name or "").casefold()
    episode = session.execute(select(EpisodeDB.series_id, EpisodeDB.season_num, EpisodeDB.episode_num)
                              .where(EpisodeDB.id == content_id)).first()
    return "|".join(str(part) for part in episode) if episode is not None else None


def _length_s(text: str | None) -> float | None:
    """"01:42:10" / "45:30" as seconds; None for anything else, and for "00:00:00"."""
    if not re.fullmatch(r"\d+(?::\d{1,2}){1,2}", text or ""):
        return None
    total = 0
    for part in text.split(":"):
        total = total * 60 + int(part)
    return total or None


def _year(text: str | None) -> int | None:
    found = re.match(r"\d{4}", text or "")
    return int(found.group()) if found else None


def _picked(row: SubtitleChoiceDB) -> ChosenSubtitle:
    return ChosenSubtitle(row.content_id, row.language, row.label, row.path, row.delay_ms or 0)


class SubtitlesArea(Area):
    def chosen(self) -> tuple[list[ChosenSubtitle], list[str]]:
        """``(every pick that still fits its title, the files of those that don't)``.
        The ones that don't are forgotten here; the caller deletes their files."""
        with self._db.session_scope() as session:
            keep, gone = [], []
            for row in session.scalars(select(SubtitleChoiceDB)).all():
                if _fingerprint(session, row.content_id) == row.fingerprint:
                    keep.append(_picked(row))
                else:
                    gone.append(row.path)
                    session.delete(row)
            return keep, gone

    def wanted(self, content_id: str) -> WantedTitle | None:
        """What to search for, for a movie's channel id or an episode id."""
        with self._db.session_scope(commit=False) as session:
            measured = session.get(StreamInfoDB, content_id)
            fps = ((measured.info or {}).get("video") or {}).get("fps") if measured else None
            episode = session.get(EpisodeDB, content_id)
            if episode is None:
                shown = session.get(ChannelDB, content_id)
                more = {}
            else:
                shown = session.scalars(select(ChannelDB).where(
                    ChannelDB.source_id == episode.series_id,
                    ChannelDB.provider_id == episode.provider_id,
                    ChannelDB.media_type == "series")).first()
                more = {"season": episode.season_num, "episode": episode.episode_num,
                        "length_s": _length_s(episode.duration)}
            if shown is None:
                return None
            named = f"{shown.name} {episode.title if episode is not None else ''}"
            return WantedTitle(kind="series" if episode is not None else "movie",
                               title=shown.detected_title or shown.name,
                               year=_year(shown.detected_year),
                               tmdb_id=str(shown.detected_tmdb_id or ""),
                               fps=fps, release=release_kind(named), **more)

    def choose(self, content_id: str, found: FoundSubtitle, path: str) -> tuple[ChosenSubtitle, str | None]:
        """Remember *found*, saved at *path*. A file picked again keeps its timing; another
        one starts at zero. Returns the pick and the file it replaces, if that is another."""
        with self._db.session_scope() as session:
            fingerprint = _fingerprint(session, content_id)
            if fingerprint is None:
                raise LookupError("the title is no longer in the library")
            row = session.get(SubtitleChoiceDB, content_id)
            old = row.path if row is not None and row.path != path else None
            if row is None:
                row = SubtitleChoiceDB(content_id=content_id, delay_ms=0)
                session.add(row)
            elif row.url != found.url:
                row.delay_ms = 0
            row.fingerprint, row.url, row.path = fingerprint, found.url, path
            row.language, row.label, row.source = found.language, found.label, found.source
            return _picked(row), old

    def shift(self, content_id: str, path: str, delay_ms: int) -> None:
        """Remember a timing shift, unless another file was picked meanwhile."""
        with self._db.session_scope() as session:
            row = session.get(SubtitleChoiceDB, content_id)
            if row is not None and row.path == path:
                row.delay_ms = int(delay_ms)

    def forget(self, content_id: str) -> str | None:
        """Drop the pick; returns the file it used."""
        with self._db.session_scope() as session:
            row = session.get(SubtitleChoiceDB, content_id)
            if row is None:
                return None
            session.delete(row)
            return row.path
