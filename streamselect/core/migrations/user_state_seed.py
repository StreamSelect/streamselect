"""Migration task: copy the user's existing state into the user state tables.

The triggers in :mod:`streamselect.core.user_state` keep ``user_channel_state``
and ``user_episode_state`` in step with every write from the moment they exist;
this copies what was written before that, once. ``INSERT OR IGNORE``, so a row a
trigger already wrote (newer) is kept.

One scan of each source table: 4.8 s cold on a 499k-channel library, so it runs
here off the startup path rather than in ``Database.create_tables``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from loguru import logger
from sqlalchemy import text

from streamselect.core.user_state import seed_sql

if TYPE_CHECKING:
    from streamselect.core.config import Config
    from streamselect.core.database import Database

# History:
#   1 — first copy of channel and episode user state (2026-12-10).
CURRENT_VERSION: int = 1


class UserStateSeedTask:
    """Copy channel and episode user state into their own tables, once."""

    id: str = "user_state_seed"
    label: str = "Copying your favorites and history to their own tables"

    def __init__(self, db: "Database") -> None:
        self._db = db

    def needs_run(self, config: "Config") -> bool:
        """True until this version has run."""
        return (config.user_state_seed_version or 0) < CURRENT_VERSION

    def run(self, progress_cb: Callable[[int, int], None],
            is_cancelled: Callable[[], bool]) -> None:
        """Copy each table in its own transaction; a cancel between them is safe."""
        statements = seed_sql()
        for i, sql in enumerate(statements):
            if is_cancelled():
                return
            progress_cb(i, len(statements))
            with self._db.engine.begin() as conn:
                copied = conn.execute(text(sql)).rowcount or 0
            logger.info("user_state_seed: {:,} row(s) copied ({})", copied, sql.split()[4])
        progress_cb(len(statements), len(statements))

    def on_completed(self, config: "Config") -> None:
        """Stamp the version."""
        config.user_state_seed_version = CURRENT_VERSION
        config.save()
