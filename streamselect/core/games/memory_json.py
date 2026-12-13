"""A league's finder memory as stored JSON, and the league's storage key.

The memory (``finder.Memory``: learned clock samples, first-seen listings,
confirmed starts, watched days) is kept per league in ``game_finder_memory``.
Pure conversion, shared by the game finder's run (``core/games/store.py``) and
the data layer that reads and writes it (``data/games_store.py``).
"""

from __future__ import annotations

from datetime import datetime

from streamselect.core.games.finder import Memory, SportSettings


def finder_key(s: SportSettings) -> str:
    return f"{s.sport}/{s.league}"


def memory_to_json(m: Memory) -> dict:
    return {
        "clock_samples": [[src, coll, game, diff, seen.isoformat()]
                          for (src, coll), games in m.clock_samples.items()
                          for game, (diff, seen) in games.items()],
        "first_seen": [[cid, name, seen.isoformat()] for (cid, name), seen in m.first_seen.items()],
        "confirmed": {title: sorted(u.isoformat() for u in starts) for title, starts in m.confirmed.items()},
        "watched": [[pid, day, secs] for pid, (day, secs) in m.watched.items()],
        "usual_starts": sorted(u.isoformat() for u in m.usual_starts),
    }


def memory_from_json(d: dict | None) -> Memory:
    m = Memory()
    for src, coll, game, diff, seen in (d or {}).get("clock_samples", []):
        m.clock_samples.setdefault((src, coll), {})[game] = (int(diff), datetime.fromisoformat(seen))
    for cid, name, seen in (d or {}).get("first_seen", []):
        m.first_seen[(cid, name)] = datetime.fromisoformat(seen)
    for title, starts in (d or {}).get("confirmed", {}).items():
        m.confirmed[title] = {datetime.fromisoformat(u) for u in starts}
    for pid, day, secs in (d or {}).get("watched", []):
        m.watched[int(pid)] = (str(day), int(secs))
    m.usual_starts = {datetime.fromisoformat(u) for u in (d or {}).get("usual_starts", [])}
    return m


