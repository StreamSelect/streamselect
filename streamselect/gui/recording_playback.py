"""Play a channel's recording while it records (owner, Recording round 2).

A module function, not a MainWindow method, so the play chokepoint (``play_media``)
can ask it on any host: no recording manager means nothing is recording.
"""

from __future__ import annotations

from pathlib import Path


def play_recording_instead(host, channel) -> bool:
    """A channel being recorded plays its recording, a few seconds behind live, instead
    of a second connection the source may not allow. True when it did."""
    manager = host.__dict__.get("recording_manager") if hasattr(host, "__dict__") else None
    if manager is None:
        return False
    rows = [r for r in manager.progress()
            if r.channel_id == getattr(channel, "id", None) and r.state == "recording"
            and r.dest_path and Path(r.dest_path).exists()]
    if not rows:
        return False
    host._watch_recording(rows[0].recording_id)
    host.status(f"Playing the recording of {rows[0].programme_title or rows[0].channel_name}", ms=5000)
    return True
