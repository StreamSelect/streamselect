"""The tag-cloud recipe builder's reads: tag counts, tag search, and the titles a
recipe yields. Every read leaves out hidden (inactive or expired) sources and
applies the caller's Global Exclusions ``scope`` (``tag_query_scope``)."""

from __future__ import annotations

from streamselect.data.areas.base import Area
from streamselect.data.card_judgments import with_judgments


class RecipesArea(Area):
    def facet_counts(self, facet_type: str, scope: dict) -> list:
        return self._read(lambda r: r.tags.get_tag_counts_for_facet(
            facet_type, excluded_provider_ids=r.providers.get_hidden_provider_ids(), **scope))

    def top_tags_per_facet(self, facets: list, limit: int, scope: dict) -> dict:
        return self._read(lambda r: r.tags.get_top_tags_per_facet(
            facets, limit, excluded_provider_ids=r.providers.get_hidden_provider_ids(), **scope))

    def search_values(self, text: str, scope: dict, facet_types: list | None = None) -> list:
        """Tag values matching *text*, across every facet or only *facet_types*."""
        extra = {"facet_types": facet_types} if facet_types is not None else {}
        return self._read(lambda r: r.tags.search_tag_values_across_facets(
            text, excluded_provider_ids=r.providers.get_hidden_provider_ids(), **scope, **extra))

    def count(self, includes: dict, excludes: dict, scope: dict) -> int:
        """How many titles the recipe yields (variants of one title count once)."""
        return self._read(lambda r: r.tags.count_channels_by_tag_facets(
            includes=includes, excludes=excludes,
            excluded_provider_ids=r.providers.get_hidden_provider_ids(), **scope,
            collapse_variants=True))

    def page(self, includes: dict, excludes: dict, scope: dict, *, limit: int,
             offset: int = 0, name_filter: str | None = None, order=None) -> list:
        """One page of the recipe's title cards, in a fixed order so pages never overlap.
        *order* is the browse's own ListOrder, shared by all its pages."""
        return self._read(lambda r: with_judgments(r.session, r.tags.sample_channels_by_tag_facets(
            includes=includes, excludes=excludes,
            excluded_provider_ids=r.providers.get_hidden_provider_ids(), **scope,
            limit=limit, offset=offset, name_filter=name_filter, collapse_variants=True,
            order=order)))

    def yields(self, includes: dict, excludes: dict, scope: dict, *, limit: int) -> tuple:
        """``(first cards, total)`` for the recipe, read together."""
        def both(r):
            hidden = r.providers.get_hidden_provider_ids()
            total = r.tags.count_channels_by_tag_facets(
                includes=includes, excludes=excludes, excluded_provider_ids=hidden,
                **scope, collapse_variants=True)
            if total == 0:
                return [], 0
            cards = r.tags.sample_channels_by_tag_facets(
                includes=includes, excludes=excludes, excluded_provider_ids=hidden,
                **scope, limit=limit, collapse_variants=True)
            return with_judgments(r.session, cards), total
        return self._read(both)
