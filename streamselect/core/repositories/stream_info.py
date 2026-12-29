"""Stored stream measurements, one row per channel (PLAYED-1)."""
from __future__ import annotations

from datetime import datetime

from loguru import logger
from sqlalchemy import func, or_

from streamselect.core.audio_corrections import AudioLanguages, corrected_info, fixes_for
from streamselect.core.database import AudioCorrectionDB, ChannelDB, EpisodeDB, StreamInfoDB
from streamselect.core.region_codes import CODE_FACETS
from streamselect.core.repositories.title_fingerprint import title_fingerprint
from streamselect.core.sql_batching import fetch_in_chunks
from streamselect.core.stream_info import audio_contradicts_prefix, summarize


class StreamInfoRepository:
    """Read and replace a channel's stored stream record."""

    def __init__(self, session):
        self.session = session
        self._fixes: dict[str, list] | None = None

    # ── Audio languages the user corrected ──────────────────────────────────

    def audio_fixes(self) -> dict[str, list]:
        """``{channel or episode id: its corrections}``, a series' spread over its episodes.
        Read once per session; there are only as many as the user made."""
        if self._fixes is None:
            rows = [r for r in self.session.query(AudioCorrectionDB).all()
                    if title_fingerprint(self.session, r.content_id) == r.fingerprint]
            own = {r.content_id: list(r.tracks or []) for r in rows}
            self._fixes = {}
            for series_id, fixes in own.items():
                for episode_id in self._episode_ids(series_id):
                    self._fixes[episode_id] = fixes
            self._fixes.update(own)
        return self._fixes

    def _episode_ids(self, series_id: str) -> list[str]:
        """The episodes of a series copy; [] for any other id."""
        return [i for (i,) in self.session.query(EpisodeDB.id).join(
            ChannelDB, (ChannelDB.source_id == EpisodeDB.series_id)
            & (ChannelDB.provider_id == EpisodeDB.provider_id)).filter(
            ChannelDB.id == series_id, ChannelDB.media_type == "series")]

    def _record(self, row: StreamInfoDB) -> dict:
        return {"info": corrected_info(row.info, self.audio_fixes().get(row.channel_id, [])),
                "source": row.source, "measured_at": row.measured_at}

    def audio_languages(self, content_id: str) -> AudioLanguages | None:
        """What the correction window needs, or None when no audio was ever read."""
        record = self.get(content_id)
        tracks = ((record or {}).get("info") or {}).get("audio") or []
        series_id = self.series_copy_of_episode(content_id)
        shown = self.session.get(ChannelDB, series_id or content_id)
        if not tracks or shown is None:
            return None
        title = shown.detected_title or shown.name or ""
        if series_id:
            title = f"{title} · {self.session.get(EpisodeDB, content_id).title or 'Episode'}"
        named = [value for kind, value, _c in CODE_FACETS.get((shown.detected_prefix or "").upper(), ())
                 if kind == "language"]
        return AudioLanguages(
            content_id, title, tracks, suggested=named[0] if named else "", episode=bool(series_id),
            whole_series=bool(series_id) and self.session.get(AudioCorrectionDB, content_id) is None
            and content_id in self.audio_fixes())

    def correct_audio(self, content_id: str, languages: "list[str | None]",
                      whole_series: bool = False) -> None:
        """Store the user's language per audio track (None = as the file says), for this
        copy or for every episode of its series copy, and re-tag what it is found under."""
        record = self.session.get(StreamInfoDB, content_id)
        if record is None:
            raise LookupError("the stream's audio was never read")
        series_id = self.series_copy_of_episode(content_id)
        target = series_id if whole_series and series_id else content_id
        fixes = fixes_for((record.info or {}).get("audio") or [], languages)
        if target != content_id:
            self._store_fixes(content_id, None)            # the series' word covers it now
        # An episode set back to the file's word keeps an empty row while its series has one.
        covered = series_id and target == content_id and self.session.get(AudioCorrectionDB, series_id)
        self._store_fixes(target, fixes if fixes or covered else None)
        self.session.flush()
        self._fixes = None
        self._retag(series_id or content_id)

    def _store_fixes(self, content_id: str, fixes: "list | None") -> None:
        row = self.session.get(AudioCorrectionDB, content_id)
        if fixes is None:
            if row is not None:
                self.session.delete(row)
            return
        fingerprint = title_fingerprint(self.session, content_id)
        if fingerprint is None:
            raise LookupError("the title is no longer in the library")
        if row is None:
            row = AudioCorrectionDB(content_id=content_id)
            self.session.add(row)
        row.fingerprint, row.tracks, row.corrected_at = fingerprint, fixes, datetime.utcnow()

    def _retag(self, channel_id: str) -> None:
        """Rebuild the tags this copy's measurements prove, from the corrected records."""
        from streamselect.core.repositories.tag import TagRepository
        tags = TagRepository(self.session)
        tags.drop_feeders([channel_id], ("played_tracks", "provider_probe"))
        self.session.flush()
        for record in self.get_many([channel_id, *self._episode_ids(channel_id)]).values():
            tags.apply_measured_tags(channel_id, record["info"], record["source"])

    def get(self, channel_id: str) -> dict | None:
        """``{"info", "source", "measured_at"}`` as plain data, or None."""
        row = self.session.get(StreamInfoDB, channel_id)
        if row is None:
            return None
        return self._record(row)

    def get_many(self, channel_ids: list[str]) -> dict[str, dict]:
        """``{channel_id: record}`` for every channel that has one, in one query."""
        if not channel_ids:
            return {}
        rows = fetch_in_chunks(
            lambda ids: self.session.query(StreamInfoDB)
                                    .filter(StreamInfoDB.channel_id.in_(ids)).all(),
            list(channel_ids))
        return {r.channel_id: self._record(r) for r in rows}

    def prefix_exempt_ids(self, excluded_prefixes) -> set[str]:
        """Channels a Global Exclusion would hide by prefix, but whose measured
        audio proves they are not in the language that prefix denotes (an
        excluded |SE| copy measured as English). A verified fact outranks the
        prefix guess, so the exclusion predicates keep these."""
        if not excluded_prefixes:
            return set()
        rows = (
            self.session.query(StreamInfoDB.channel_id, StreamInfoDB.info,
                               func.coalesce(ChannelDB.detected_exclusion_code, ChannelDB.detected_prefix))
            .join(ChannelDB, ChannelDB.id == StreamInfoDB.channel_id)
            .filter(or_(ChannelDB.detected_prefix.in_(list(excluded_prefixes)),
                        ChannelDB.detected_exclusion_code.in_(list(excluded_prefixes))))
            .all()
        )
        fixes = self.audio_fixes()
        return {
            cid for cid, info, prefix in rows
            if audio_contradicts_prefix(
                (summarize({"info": corrected_info(info, fixes.get(cid, []))}) or {}).get("audio", ()),
                prefix)
        }

    def upsert_provider_records(self, pairs) -> None:
        """Store each ``(id, provider info dict)``'s ffprobe block as a
        ``"provider"`` record (episodes at series load; never over a real
        measurement). Rows must already exist so the series roll-up finds them.
        """
        from streamselect.core.stream_info import provider_stream_record
        for item_id, info in pairs:
            record = provider_stream_record(info)
            if record:
                self.upsert(item_id, record, source="provider")

    def upsert(self, channel_id: str, info: dict, source: str = "played") -> None:
        """Replace the channel's record with a fresh measurement.

        Ranking: what mpv read from the stream itself ("played"/"probe") is the
        truth; the provider's own ffprobe ("provider") only fills a gap — it
        never replaces a real measurement.
        """
        row = self.session.get(StreamInfoDB, channel_id)
        if source == "provider" and row is not None and row.source != "provider":
            return
        if row is None:
            row = StreamInfoDB(channel_id=channel_id)
            self.session.add(row)
        row.info = info
        row.source = source
        row.measured_at = datetime.utcnow()
        row.fingerprint = self._current_name(channel_id)
        info = corrected_info(info, self.audio_fixes().get(channel_id, []))
        # Searchable: a language heard in the stream becomes a language tag.
        # Episodes have no channel row to tag (their ids miss the channel join).
        from streamselect.core.repositories.tag import TagRepository
        tags = TagRepository(self.session)
        tags.apply_measured_tags(channel_id, info, source)
        # An episode has no channel row to tag; its languages roll up to the
        # series COPY that holds it (same source, same series id) — never to a
        # sibling variant, whose episodes are a different file.
        series_id = self.series_copy_of_episode(channel_id)
        if series_id:
            tags.apply_measured_tags(series_id, info, source)

    def _current_name(self, item_id: str) -> "str | None":
        """The name a measurement is about: the channel's, or the episode's title."""
        ch = self.session.get(ChannelDB, item_id)
        if ch is not None:
            return ch.name
        ep = self.session.get(EpisodeDB, item_id)
        return ep.title if ep is not None else None

    def invalidate_changed(self, channel_ids) -> int:
        """Drop measurements whose channel now carries a DIFFERENT title.

        Called at catalog refresh with the ids whose row changed. Only a name
        change under the same id discards anything — a rating or timestamp
        change in raw_data does not. A record with no fingerprint yet (written
        before this existed) adopts the current name rather than being lost.
        The measured/provider-reported language tags go with it, before the
        refresh re-tags, so they cannot be re-applied from the stale record.

        Returns:
            How many measurements were discarded.
        """
        ids = list(channel_ids or [])
        if not ids:
            return 0
        # Chunked: a source that renames a whole list hands this every id, and
        # one IN list that long raised "too many SQL variables" mid-refresh.
        rows = fetch_in_chunks(
            lambda chunk: (self.session.query(StreamInfoDB, ChannelDB.name)
                           .join(ChannelDB, ChannelDB.id == StreamInfoDB.channel_id)
                           .filter(StreamInfoDB.channel_id.in_(chunk)).all()),
            ids)
        stale = []
        for record, name in rows:
            if record.fingerprint is None:
                record.fingerprint = name
            elif record.fingerprint != name:
                stale.append(record.channel_id)
                self.session.delete(record)
        if stale:
            from streamselect.core.repositories.tag import TagRepository
            TagRepository(self.session).drop_feeders(stale, ("played_tracks", "provider_probe"))
            logger.info("stream_info: discarded {} measurement(s) whose channel now "
                        "names a different title", len(stale))
        return len(stale)

    def series_copy_of_episode(self, episode_id: str) -> "str | None":
        """The ``ChannelDB.id`` of the series copy an episode belongs to, or None."""
        ep = self.session.get(EpisodeDB, episode_id)
        if ep is None:
            return None
        row = (self.session.query(ChannelDB.id)
               .filter(ChannelDB.source_id == ep.series_id,
                       ChannelDB.provider_id == ep.provider_id,
                       ChannelDB.media_type == "series")
               .first())
        return row[0] if row else None
