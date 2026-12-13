"""The Similar Titles lightbox's reads: one title's card with its similar strip and
other versions, and a facet lens's titles.

Moved out of ``gui/similar_lightbox.py`` (the data-layer move, E5). Plain dicts
and tuples only. The main card's on-demand metadata (poster, rating, runtime,
plot, cast) is fetched by the lightbox itself through ``MetadataManager``, in
its own session, and added there.
"""

from __future__ import annotations

from streamselect.core.database import ChannelDB, MetadataDB, ProviderDB
from streamselect.data.conditions.user_state import ratings_map
from streamselect.core.discovery_engine import channel_thumbnail
from streamselect.data.genres import genres_of
from streamselect.core.quality_vocab import quality_display
from streamselect.core.repositories import RepositoryFactory
from streamselect.core.repositories.provider import parse_provider_urls
from streamselect.core.title_years import year_label

#: Titles on the similar strip.
STRIP_SIZE = 12


def lightbox_card(session, channel_id: str, config) -> dict:
    """The card for *channel_id*; ``{}`` when the channel is gone.

    Hidden sources (inactive, expired, orphaned: DR-0007) never surface in the
    strip or the versions. PERF GUARD: strip items read only channel fields and a
    zero-network poster (``channel_thumbnail``, falling back to the stored
    metadata row), never on-demand metadata: twelve network fetches per open
    would make browsing janky.
    """
    ch = session.get(ChannelDB, channel_id)
    if not ch:
        return {}
    repos = RepositoryFactory(session)
    hidden = set(repos.providers.get_hidden_provider_ids())
    provider = session.get(ProviderDB, ch.provider_id) if ch.provider_id else None
    # Source addresses for poster failover (provider-hosted posters), as the
    # details pane has them.
    provider_urls: list[str] = []
    if provider and provider.urls:
        provider_urls = [u.get("url") for u in parse_provider_urls(provider.urls)
                         if u.get("is_active", True) and u.get("url")]

    # Strip badges, read once, shaped like the details pane's Similar rows.
    queue_ids = repos.queue.get_queued_ids()
    ratings = ratings_map(session)
    similar: list[dict] = []
    for c in repos.channels.get_similar_channels(
            channel_id, excluded_provider_ids=hidden, limit=STRIP_SIZE, config=config):
        c_meta = session.get(MetadataDB, c.metadata_id) if c.metadata_id else None
        similar.append({
            "id": c.id,
            "name": c.detected_title or c.name,
            "year": year_label(c.detected_release_year, c.detected_last_year,
                               c.detected_still_running) or None,
            "poster_url": channel_thumbnail(c) or (c_meta.poster_url if c_meta else None),
            "media_type": c.media_type or "",
            "user_rating": ratings.get(c.id, 0),
            "in_queue": c.id in queue_ids,
            "is_favorite": bool(c.is_favorite),
            "watched": bool(c.watch_completed),
            "rating": c.detected_rating,   # the title's one rating
            "lang": (c.detected_region or "").strip(),
        })

    # Other Versions: stored content_key siblings, behind the same gate.
    versions: list[dict] = []
    if ch.content_key:
        for s in repos.channels.get_content_key_siblings(
                ch.content_key, channel_id, excluded_provider_ids=hidden):
            # Quality first, through the shared display map ("RAW" reads
            # "Uncompressed"), else region or prefix.
            quality = s.get("detected_quality")
            versions.append({
                "id": s["id"],
                "name": s.get("name") or "?",
                "tag": (quality_display(quality) if quality
                        else (s.get("detected_region") or s.get("detected_prefix") or "")),
                "provider_name": s.get("provider_name"),
                "provider_icon": s.get("provider_icon") or "",
                "provider_color": s.get("provider_color") or "",
            })

    return {
        "id": channel_id,
        "name": ch.detected_title or ch.name,
        "media_type": ch.media_type or "",
        "provider_name": provider.name if provider else None,
        "provider_active": bool(ch.provider_id) and ch.provider_id not in hidden,
        "provider_urls": provider_urls,
        "is_favorite": bool(ch.is_favorite),
        "is_hidden": bool(ch.is_hidden),
        "in_queue": repos.queue.is_queued(channel_id),
        "user_rating": repos.ratings.get(channel_id) or 0,
        "is_suppressed": bool(ch.is_rec_suppressed),
        "year": year_label(ch.detected_release_year, ch.detected_last_year,
                           ch.detected_still_running) or None,
        # From the genre tags, the one home of genre (core.genres).
        "genres": list(genres_of(session, channel_id)),
        "similar": similar,
        "versions": versions,
        "version_count": len(versions),
    }


def lens_titles(session, lens: str, value: str, anchor_id: str, config, *,
                limit: int) -> list[tuple[str, str]]:
    """``(id, title)`` for a facet lens, through ``get_lens_channels``: the same
    predicates as the channel list's context chip, hidden sources and Global
    Exclusions applied in the query. The anchor itself is left out: paging back
    onto the title you came from reads as a broken hop."""
    repos = RepositoryFactory(session)
    hidden = set(repos.providers.get_hidden_provider_ids())
    return [(c.id, c.detected_title or c.name)
            for c in repos.channels.get_lens_channels(
                lens, value, excluded_provider_ids=hidden, limit=limit, config=config)
            if c.id != anchor_id]
