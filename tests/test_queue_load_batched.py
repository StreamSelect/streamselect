"""Loading the Watch Queue is a fixed number of queries, whatever its length.

Each entry used to look its channel (and episode) up separately: 872 queries
per load on an 871-entry queue, at launch, on Discover and on every refresh
step (E2 capture, docs/DB_LAYER_EVALUATION.md). Real Database on a file.
"""

from __future__ import annotations

from streamselect.core.database import ChannelDB, Database, EpisodeDB, WatchQueueDB
from streamselect.core.repositories.queue import WatchQueueRepository
from tests.conftest import capture_sql_statements


def _queue(tmp_path, n):
    db = Database(f"sqlite:///{tmp_path / f'q{n}.db'}")
    db.create_tables()
    with db.session_scope() as session:
        for i in range(n):
            session.add(ChannelDB(id=f"p_{i}", provider_id="p", source_id=str(i),
                                  name=f"Title {i}", media_type="series"))
            session.add(EpisodeDB(id=f"p_e{i}", season_id="s", series_id=str(i), provider_id="p",
                                  episode_id=f"e{i}", episode_num=1, season_num=1, title="Pilot"))
            session.add(WatchQueueDB(channel_id=f"p_{i}", channel_name=f"Title {i}",
                                     media_type="series", source_id=str(i), position=i,
                                     episode_id=f"p_e{i}" if i % 2 else None))
    return db


def _load(db):
    with db.session_scope(commit=False) as session, \
            capture_sql_statements(db.engine) as statements:
        names = [e.channel_name for e in WatchQueueRepository(session).get_all()]
    return names, len(statements)


def test_the_queue_loads_in_the_same_few_queries_at_any_length(tmp_path):
    small_names, small = _load(_queue(tmp_path, 10))
    big_names, big = _load(_queue(tmp_path, 40))
    assert small_names == [f"Title {i}" for i in range(10)]
    assert len(big_names) == 40
    # 6 since the unavailable-titles change added one fixed availability query
    # (has the source stopped listing a title?). What matters is that the count
    # does not grow with the queue's length.
    assert big == small and big <= 6
