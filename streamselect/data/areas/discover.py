"""Discover: the shelves and their cards (``data/discover_shelves.py``).

Each method opens its own session. A run that builds the whole page asks for
the scope once (:meth:`scope`) and hands it to every later call, so the
exclusions are resolved once per page, as before.
"""

from __future__ import annotations

from datetime import date

from streamselect.data.areas.base import Area
from streamselect.data import discover_shelves as shelves


class DiscoverArea(Area):
    def scope(self, config) -> tuple[dict, dict, dict, dict]:
        """``(sk, fk, af, ek)``: the user's marks and the exclusions every shelf
        query takes (``status_kwargs``, ``scope_kwargs``)."""
        def read(session):
            return (shelves.status_kwargs(session), *shelves.scope_kwargs(session, config))
        return self._read_session(read)

    def cards(self, config, shelf_key: str, limit: int, scope=None) -> list:
        """A shelf's cards (``fetch_cards_for_key``); *scope* from :meth:`scope`,
        resolved here when not given."""
        def read(session):
            sk, fk, af, ek = scope or (shelves.status_kwargs(session),
                                       *shelves.scope_kwargs(session, config))
            return shelves.fetch_cards_for_key(session, config, shelf_key, limit,
                                               sk=sk, fk=fk, af=af, ek=ek)
        return self._read_session(read)

    def title_marks(self, titles: list) -> dict:
        """Your marks on each ``(channel_id, content_key)``, from any of its versions."""
        from streamselect.data.card_judgments import title_marks
        return self._read_session(title_marks, titles)

    def marks_of_channel(self, channel_id: str) -> dict:
        """:meth:`title_marks` for the title *channel_id* is a version of."""
        from streamselect.core.database import ChannelDB
        from streamselect.data.card_judgments import title_marks

        def read(session):
            key = session.query(ChannelDB.content_key).filter(ChannelDB.id == channel_id).scalar()
            return title_marks(session, [(channel_id, key)])
        return self._read_session(read)

    def has_your_lists(self, config) -> bool:
        """Whether Watch Alerts, Continue Watching or Up Next has a title."""
        from streamselect.data.discover_queue_shelf import alert_ids, split_queue

        def read(session):
            excluded = shelves.scope_kwargs(session, config)[2]["excluded_provider_ids"]
            return bool(alert_ids(session, config, excluded)) or any(split_queue(session, excluded))
        return self._read_session(read)

    def previews(self, config, keys, on_preview, cancelled) -> None:
        """The tile previews: ``on_preview(key, cards, count)`` per key, in one
        session, stopping when ``cancelled()``. A key whose preview fails gives
        ``([], None)``."""
        from loguru import logger

        from streamselect.data.shelf_preview import shelf_preview

        with self._db.session_scope(commit=False) as session:
            fk, af, ek = shelves.scope_kwargs(session, config)
            for key in keys:
                if cancelled():
                    return
                try:
                    cards, count = shelf_preview(session, config, key, fk=fk, af=af, ek=ek)
                except Exception:
                    logger.exception("Tile preview failed for {}", key)
                    cards, count = [], None
                if not cancelled():
                    on_preview(key, cards, count)

    # ── what the page lists, in its order ──────────────────────────────────

    def user_lists(self, excluded_user_categories) -> list:
        """The user's own lists, as ``get_all_user_categories`` gives them."""
        from streamselect.data.discover_queries import get_all_user_categories
        return self._read_session(lambda s: get_all_user_categories(
            s, excluded_user_categories=excluded_user_categories))

    def kept_recommendations(self, config) -> tuple[bool, list]:
        """``(still current, the cards kept from last time)`` for Recommended."""
        from streamselect.data.recommended_shelf import is_current, stale_cards
        return self._read_session(lambda s: (is_current(s, config), stale_cards(s, config)))

    def platform_shelves(self, config, excluded_provider_ids) -> list:
        """``(platform value, distinct titles)`` for each platform that earns a
        shelf: at least ``discover_platform_shelf_min_titles`` titles (PLAT-1)."""
        from streamselect.core.content_labels import PLATFORM_SHELF_EXCLUDED_VALUES
        from streamselect.data.platform_shelves import platform_shelf_values
        from streamselect.core.visibility_resolver import resolve_scope

        def read(session):
            return list(platform_shelf_values(
                session,
                min_titles=int(getattr(config, "discover_platform_shelf_min_titles", 50)),
                excluded_values=PLATFORM_SHELF_EXCLUDED_VALUES,
                scope=resolve_scope(session, config, excluded_provider_ids=excluded_provider_ids)))
        return self._read_session(read)

    def featured_actor(self, config, scope) -> tuple:
        """``(actor, cards with the user's judgments)``; ``(None, [])`` when none.
        Weighted by taste, unweighted if the weights cannot be read."""
        from loguru import logger

        from streamselect.data.card_judgments import with_judgments
        from streamselect.data.discover_queries import get_featured_actor
        from streamselect.core.preference_engine import RecScoringSettings
        from streamselect.data.preference_scoring import compute_weights

        sk, fk, af, ek = scope

        def read(session):
            try:
                weights = compute_weights(session,
                                          settings=RecScoringSettings.from_config(config))
            except Exception:
                logger.warning("Featured-actor shelf falling back to unweighted", exc_info=True)
                weights = None
            actor, cards = get_featured_actor(session, weights, **sk, **fk, **af, **ek)
            return (actor, with_judgments(session, cards)) if actor else (None, [])
        return self._read_session(read)

    def genres(self, scope, *, min_count: int = 10) -> list:
        """Genre names with a shelf's worth of titles, the user's liked ones first."""
        from streamselect.data.discover_queries import _rank_genres_by_preference, get_all_genres

        sk, fk, af, ek = scope

        def read(session):
            found = get_all_genres(session, min_count=min_count, **fk, **af, **ek)
            return list(_rank_genres_by_preference(found, sk["liked_ids"], session, **fk))
        return self._read_session(read)

    def time_shelf_keys(self, scope, today: date) -> list:
        """This decade a year at a time, then the decades (``time_shelf_keys``)."""
        from streamselect.core.discovery_engine import time_shelf_keys
        from streamselect.data.discover_queries import get_year_counts

        _sk, fk, af, ek = scope
        return self._read_session(lambda s: list(time_shelf_keys(
            get_year_counts(s, **fk, **af, **ek), today.year)))

    def collections(self, scope, *, include_live: bool) -> list:
        """The provider's own folders big enough for a shelf."""
        from streamselect.core.discovery_engine import MIN_COLLECTION_SHELF_MEMBERS
        from streamselect.data.discover_queries import get_all_collections

        _sk, fk, af, ek = scope
        return self._read_session(lambda s: list(get_all_collections(
            s, min_count=MIN_COLLECTION_SHELF_MEMBERS, **fk, **af, **ek,
            include_live=include_live)))
