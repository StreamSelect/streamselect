"""The channel list: page 1 (with what each filter layer hides), later pages, the
filter panel's counts, and the rows Play All needs. Each method opens its own
read session; the query itself is ``streamselect/data/channel_list.py``."""

from __future__ import annotations

from streamselect.core.repositories import RepositoryFactory
from streamselect.data import channel_list as cl
from streamselect.data.channel_load_scope import with_provider_scope


class ChannelListArea:
    def __init__(self, db) -> None:
        self._db = db

    def _read(self, fn):
        with self._db.session_scope(commit=False) as session:
            return fn(RepositoryFactory(session))

    def load(self, params: dict, *, excluded_ids: set, default_icon: str) -> tuple:
        """Page 1: ``(dtos, params)``, the sources' keys filled into *params* first. When
        counting what the filters hide needs more queries, ``params['counts_plan']`` is
        what :meth:`hidden_counts` takes to do it after the rows are on screen."""
        return self._read(lambda r: cl.query_channels(r, with_provider_scope(
            r, params, excluded_ids=excluded_ids, default_icon=default_icon), counts_later=True))

    def hidden_counts(self, plan, still_wanted) -> dict | None:
        """What each filter layer hides from a loaded list; None once not wanted."""
        return self._read(lambda r: cl.hidden_counts(r, plan, still_wanted))

    def page(self, params: dict, offset: int, page_size: int) -> tuple:
        """A later page: ``(dtos, has_more, raw_count)``."""
        return self._read(lambda r: cl.query_channels_page(r, params, offset, page_size))

    def facet_stats(self, exclusion_scope: dict) -> tuple:
        """The filter panel's ``(value counts, untagged counts)``, from one scope (visible
        sources plus the Global Exclusions) so the two describe one population."""
        def read(r):
            scope = {"excluded_provider_ids": list(r.providers.get_hidden_provider_ids()),
                     **exclusion_scope}
            return r.tags.get_facet_stats(**scope)
        return self._read(read)

    def playable_many(self, channel_ids) -> list:
        """The playable DTO of each id that exists, in the given order."""
        def read(r):
            found = (r.channels.get_playable_dto(cid) for cid in channel_ids)
            return [dto for dto in found if dto is not None]
        return self._read(read)
