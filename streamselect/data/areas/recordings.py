"""Recordings: the recording schedule's rows, for ``core/recording_manager.py``.

Each method opens its own session and returns plain data. Writes take the
background write gate, as the manager's own writes did: they are shared between
the scheduler thread and main-thread clicks, and the gate's main-thread bypass
makes that safe from both.

A recording's window is EFFECTIVE (the guide's times plus signed padding and any
live extension: ``RecordingDB.effective_start/_end``), computed per row, never a
column, so filters on it run in Python over the small non-terminal set.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from streamselect.core.database import EpgProgramDB, RecordingDB


@dataclass(frozen=True)
class RecordingRow:
    """One recording as stored, with its effective window."""
    id: str
    channel_id: str
    provider_id: str
    channel_name: str
    programme_title: str
    source_url: str
    dest_path: str
    programme_start: datetime
    programme_end: datetime | None
    effective_start: datetime
    effective_end: datetime
    state: str
    recorded_bytes: int
    error: str | None
    preempt_playback: bool
    is_game: bool


def _row(r) -> RecordingRow:
    return RecordingRow(
        id=r.id, channel_id=r.channel_id, provider_id=r.provider_id,
        channel_name=r.channel_name, programme_title=r.programme_title or "",
        source_url=r.source_url, dest_path=r.dest_path,
        programme_start=r.programme_start, programme_end=r.programme_end,
        effective_start=r.effective_start, effective_end=r.effective_end,
        state=r.state, recorded_bytes=r.recorded_bytes or 0, error=r.error,
        preempt_playback=bool(r.preempt_playback), is_game=bool(r.is_game),
    )


class RecordingsArea:
    def __init__(self, db) -> None:
        self._db = db

    # ── reads ──────────────────────────────────────────────────────────────

    def rows(self, *, states: tuple[str, ...] | None = None,
             not_states: tuple[str, ...] | None = None,
             since: datetime | None = None) -> list[RecordingRow]:
        """Recordings in *states* (or not in *not_states*) whose programme starts
        at or after *since*, by programme start."""
        with self._db.session_scope(commit=False) as session:
            q = session.query(RecordingDB)
            if states is not None:
                q = q.filter(RecordingDB.state.in_(states))
            if not_states is not None:
                q = q.filter(RecordingDB.state.notin_(not_states))
            if since is not None:
                q = q.filter(RecordingDB.programme_start >= since)
            return [_row(r) for r in q.order_by(RecordingDB.programme_start).all()]

    def get(self, recording_id: str) -> RecordingRow | None:
        with self._db.session_scope(commit=False) as session:
            row = session.get(RecordingDB, recording_id)
            return _row(row) if row is not None else None

    # ── writes ─────────────────────────────────────────────────────────────

    def add(self, *, live_states_exclude: tuple[str, ...], window_start: datetime,
            window_end: datetime, **fields) -> tuple[str | None, list[RecordingRow]]:
        """Schedule a recording unless the same channel and programme start is
        already live (not in *live_states_exclude*). ``(id, clashing)``: the new
        id (None when already scheduled) and the live recordings on the same
        source whose effective window overlaps ``[window_start, window_end)``,
        read in the same write so two clicks cannot both miss each other."""
        with self._db.session_scope(background=True) as session:
            live = session.query(RecordingDB).filter(
                RecordingDB.state.notin_(live_states_exclude)).all()
            if any(r.channel_id == fields["channel_id"]
                   and r.programme_start == fields["programme_start"] for r in live):
                return None, []
            clashing = [_row(r) for r in live
                        if r.provider_id == fields["provider_id"]
                        and r.effective_start < window_end
                        and window_start < r.effective_end]
            recording_id = str(uuid.uuid4())
            session.add(RecordingDB(id=recording_id, state="scheduled", **fields))
            return recording_id, clashing

    def extend(self, recording_id: str, seconds: int) -> datetime | None:
        """Move the stop time by *seconds*; the new effective end, or None."""
        with self._db.session_scope(background=True) as session:
            row = session.get(RecordingDB, recording_id)
            if row is None:
                return None
            row.extend_seconds = int(row.extend_seconds) + int(seconds)
            return row.effective_end

    def follow_guide(self, window: timedelta) -> list[tuple[str, str, datetime]]:
        """Move each scheduled recording onto its programme's current guide
        times: same channel and exact title, the closest airing within
        *window* of its last known start. ``(id, title, new start)`` per move."""
        moved: list[tuple[str, str, datetime]] = []
        with self._db.session_scope(background=True) as session:
            for row in session.query(RecordingDB).filter(
                    RecordingDB.state == "scheduled").all():
                if not row.programme_title:
                    continue  # no-EPG fallback recording: nothing to re-match
                candidates = session.query(EpgProgramDB).filter(
                    EpgProgramDB.channel_db_id == row.channel_id,
                    EpgProgramDB.title == row.programme_title,
                    EpgProgramDB.start_time >= row.programme_start - window,
                    EpgProgramDB.start_time <= row.programme_start + window,
                ).all()
                if not candidates:
                    continue
                closest = min(candidates, key=lambda p: abs(
                    (p.start_time - row.programme_start).total_seconds()))
                if (closest.start_time == row.programme_start
                        and closest.stop_time == row.programme_end):
                    continue
                row.programme_start = closest.start_time
                row.programme_end = closest.stop_time
                moved.append((row.id, row.programme_title, closest.start_time))
        return moved

    def reschedule_cancelled(self, recording_id: str, now: datetime) -> bool:
        """Put a cancelled recording that never recorded back on the schedule,
        unless its window is over; whether it was."""
        with self._db.session_scope(background=True) as session:
            row = session.get(RecordingDB, recording_id)
            if (row is None or row.state != "cancelled" or row.recorded_bytes
                    or row.effective_end <= now):
                return False
            row.state = "scheduled"
            return True

    def retire_ended(self, terminal: tuple[str, ...], now: datetime,
                     missed_reason: str) -> list[str]:
        """End every non-terminal recording whose window is over: completed
        when it recorded anything, else failed with *missed_reason* (unless it
        already has an error). The ids retired."""
        with self._db.session_scope(background=True) as session:
            ended = [r for r in session.query(RecordingDB).filter(
                RecordingDB.state.notin_(terminal)).all() if r.effective_end <= now]
            for row in ended:
                if row.recorded_bytes > 0:
                    row.state = "completed"
                else:
                    row.state = "failed"
                    row.error = row.error or missed_reason
            return [r.id for r in ended]

    def switch_to_backup(self, recording_id: str, config, channel_id: str,
                         programme_start: datetime, tried: set[str]) -> tuple[str, str] | None:
        """Move a recording onto the next backup channel not in *tried*
        (``recording_fallback.next_channel``); ``(channel id, name)``, or None
        when there is none or the recording is gone."""
        from streamselect.core import recording_fallback

        with self._db.session_scope(background=True) as session:
            backup = recording_fallback.next_channel(session, config, channel_id,
                                                     programme_start, tried)
            stored = session.get(RecordingDB, recording_id)
            if backup is None or stored is None:
                return None
            stored.channel_id, stored.provider_id = backup.id, backup.provider_id
            stored.channel_name, stored.source_url = backup.name, backup.stream_url
            return backup.id, backup.name

    def set_state(self, recording_id: str, state: str, *,
                  unless: tuple[str, ...] = ()) -> None:
        """Set a recording's state, unless it is gone or already in *unless*."""
        with self._db.session_scope(background=True) as session:
            row = session.get(RecordingDB, recording_id)
            if row is not None and row.state not in unless:
                row.state = state

    def set_recorded(self, recording_id: str, written: int) -> None:
        with self._db.session_scope(background=True) as session:
            row = session.get(RecordingDB, recording_id)
            if row is not None:
                row.recorded_bytes = written
