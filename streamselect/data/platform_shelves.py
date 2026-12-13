"""Which platforms hold enough titles for a Discover shelf (the read behind core/platform_shelves.py)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from streamselect.data.conditions.channel_visibility import VisibilityScope

from typing import Iterable

from streamselect.core.platform_shelves import PLATFORM_FACET, PLATFORM_SHELF_MEDIA_TYPES


def platform_shelf_values(
    session,
    *,
    min_titles: int,
    excluded_values: Iterable[str] = (),
    scope: "VisibilityScope",
) -> list[tuple[str, int]]:
    """Platform tag values carrying at least *min_titles* distinct visible titles.

    ONE aggregate query, never a count per platform: the library this was built
    against holds 786k channel rows and 1.2M tag rows, so a per-value loop is a
    per-value table scan on the Discover load path.

    Args:
        session: Open DB session.
        min_titles: Distinct-title floor a platform must clear to earn a shelf
            (``Config.discover_platform_shelf_min_titles``, default 50).
        excluded_values: Platform values that never get a shelf whatever their
            count — pass
            ``channel_name_utils.PLATFORM_SHELF_EXCLUDED_VALUES``.  Curated data
            lives there; this parameter exists so the engine holds no policy
            (DR-0007), not so a caller can invent a second list.
        scope: A fully-resolved :class:`VisibilityScope` — hidden providers,
            Global Exclusions, the adult gate and the VE-1 dead-signal floor.
            Build it with ``visibility_resolver.resolve_scope``.

    Returns:
        ``[(platform_value, distinct_title_count), …]``, highest count first,
        with ties broken alphabetically so the shelf order is stable between
        loads.  Empty when nothing clears the floor.
    """
    from sqlalchemy import func as _func

    from streamselect.core.database import ChannelDB, ContentTagDB, TagDB
    from streamselect.data.conditions import channel_visibility

    # The same group key every collapse surface uses (the project rules content
    # identity): the stored content_key, with each un-keyed row its own
    # singleton group so a NULL key never merges the whole library into one.
    from streamselect.data.conditions.identity import title_key_expr
    group_key = title_key_expr(ChannelDB.content_key, ChannelDB.id)
    titles = _func.count(_func.distinct(group_key))

    query = (
        session.query(TagDB.value, titles.label("titles"))
        .select_from(ContentTagDB)
        .join(TagDB, TagDB.id == ContentTagDB.tag_id)
        .join(ChannelDB, ChannelDB.channel_key == ContentTagDB.channel_key)
        .filter(
            TagDB.type == PLATFORM_FACET,
            ChannelDB.media_type.in_(list(PLATFORM_SHELF_MEDIA_TYPES)),
            ChannelDB.name.notlike("##%"),  # provider category headers
        )
    )
    excluded = list(excluded_values)
    if excluded:
        query = query.filter(TagDB.value.notin_(excluded))
    # The single visibility chokepoint — never a hand-threaded exclusion axis,
    # so a platform shelf can never advertise content the channel list hides.
    query = channel_visibility.apply(query, scope, channel_cls=ChannelDB)

    rows = (
        query.group_by(TagDB.value)
        .having(titles >= int(min_titles))
        .all()
    )
    return sorted(
        ((value, int(count)) for value, count in rows),
        key=lambda vc: (-vc[1], vc[0]),
    )
