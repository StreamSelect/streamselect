"""Plain-data DTOs returned by repository hot paths.

These frozen dataclasses carry no live SQLAlchemy session, so they are safe to
pass across the Qt thread boundary from worker threads to the main thread.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from streamselect.core.models import MediaType

if TYPE_CHECKING:
    from streamselect.core.repositories import RepositoryFactory


# ---------------------------------------------------------------------------
# Playable DTOs — replace session.expunge() anti-pattern (B10-1)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PlayableChannelDTO:
    """Union of all ChannelDB fields consumed by play_media, drill_into_series,
    update_details_pane_for_channel, details_pane.show_channel, and load_basic.

    Built inside a session_scope() by ChannelRepository.get_playable_dto() so
    that no ORM object crosses the session boundary.  Field names intentionally
    mirror ChannelDB so consumers need no code changes — only type-hint updates.
    """
    id: str
    source_id: str
    provider_id: str
    name: str
    stream_url: Optional[str]
    media_type: Optional[str]
    is_favorite: bool
    is_hidden: bool
    is_adult: bool
    logo_url: Optional[str]
    detected_prefix: Optional[str]
    detected_quality: Optional[str]
    detected_region: Optional[str]
    detected_title: Optional[str]
    detected_year: Optional[str]
    raw_data: Optional[dict]
    metadata_id: Optional[str]
    # Resume position — populated for VOD channels; 0 for live / unwatched
    watch_progress: int = 0      # seconds; 0 when unwatched or completed
    watch_completed: bool = False  # True → do NOT resume (user finished it)
    #: The fixture's parsed start time (ChannelDB.event_start_time), UTC-naive.
    #: None for everything but a dated sports/PPV event. Threaded through
    #: play_media → PlayAttempt so a pre-start play can name WHEN it starts
    #: instead of the generic "may be busy" guess (SPORT-6).
    event_start_time: "datetime | None" = None


@dataclass(frozen=True)
class LiveCopy:
    """The copy of a title ``resolve_live_copy()`` (``channel_live_copy.py``)
    says the details pane should actually show — VERS-1.

    Built inside a session_scope() by ``resolve_live_copy()``; every field is
    a ``PlayableChannelDTO`` or plain string, so nothing here outlives the
    session that built it.

    Fields:
        dto: The copy to render as primary. Always set (except for an
            unknown channel_id, where the resolver returns None outright) —
            an engaged row (History/Favorites/Queue/Alerts) must still open
            even when its own copy is the only one left.
        redirected_from: The originally-requested copy, set only when *dto*
            is a DIFFERENT, live sibling — i.e. a redirect actually happened.
            None when the requested copy was already live, and None when no
            live sibling exists (the dead copy IS what's shown — nothing to
            redirect FROM).
        dead_source_name: The display name of the hidden source the caller
            asked for, set whenever the requested copy's provider is hidden
            (redirected or not). None when the requested copy was already
            live.
        dead_source_state: "expired" / "disabled" / "gone" (orphaned — the
            provider row itself no longer exists), mirroring the same axes
            ``ProviderRepository.get_hidden_provider_ids()`` unions. None
            alongside ``dead_source_name`` being None.
    """
    dto: "Optional[PlayableChannelDTO]"
    redirected_from: "Optional[PlayableChannelDTO]"
    dead_source_name: "Optional[str]"
    dead_source_state: "Optional[str]" = None


@dataclass(frozen=True)
class PlayableEpisodeDTO:
    """Fields from EpisodeDB consumed by play_episode() and play_from_history_id().

    Built inside a session_scope() by EpisodeRepository.get_last_played_dto() so
    that no EpisodeDB object crosses the session boundary.
    """
    id: str
    title: str
    stream_url: Optional[str]
    series_id: str
    provider_id: str
    season_id: str
    episode_num: int
    season_num: int
    #: Saved resume position, seconds (0 = none); a row play resumes from it.
    watch_progress: int = 0


# ---------------------------------------------------------------------------
# Channel-list DTO — central channel-list view (B10-5)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ChannelListDTO:
    """One row in the main channel list.

    Holds exactly the ChannelDB fields the main thread reads off the cached
    ``all_channels`` entries: the render loop in ``_on_channels_loaded`` (icon,
    prefix/region/quality/year, title, provider badge, category), the favorites
    cache update in ``_apply_favorite_toggle`` (name/category/quality), and
    ``filter_channels`` (``id``). Built inside a session_scope() by
    :meth:`from_orm`, so no ORM object crosses the worker→main-thread boundary.
    """
    id: str
    name: str
    media_type: str | None
    provider_id: str
    is_favorite: bool
    category: str | None
    detected_prefix: str | None
    detected_region: str | None
    detected_quality: str | None
    detected_year: str | None
    detected_title: str | None
    # The title's years (core/title_years.py): first, last, still running.
    detected_release_year: int | None = None
    detected_last_year: int | None = None
    detected_still_running: bool | None = None
    # Watch-completion fields (VOD only; both default False/0 for live channels)
    watch_completed: bool = False   # sticky "finished" flag — shown as ✓ in list
    watch_progress: int = 0         # resume position in seconds (0 when completed or unwatched)
    watch_percent: int = 0          # 0–100: % watched at last capture — drives graduated glyph (◔/◐/◕)
    # Provenance — "manual" (user played deliberately) vs "queue" (auto-advanced) vs None (unwatched)
    last_played_via: str | None = None
    # ── search result grouping (None outside a search) ────────────────────
    # Which section this row was put in — "title" or "cast". None means the
    # model falls back to media_type, which is what "Group by type" uses, so
    # one bucket mechanism serves both (see channel_list_model._section_of).
    section_key: str | None = None
    # WHY it matched, within its section: 0 exact, 1 prefix, 2 whole word,
    # 3 part of a word. Drives the order inside a section, never the display.
    match_tier: int = 0
    # For a cast/crew match: the person whose name matched, verbatim. This is
    # what the sub-heading prints ONCE per group rather than on every row —
    # 85 Nicolas Cage films should say his name once.
    match_person: str | None = None

    # User rating — +1 liked, -1 disliked, 0 unrated.  Populated from user_channel_state.user_rating at
    # query time via a batch lookup (RatingRepository.get_all_map()); 0 means no rating.
    user_rating: int = 0
    # Graduated play-failure ledger state — "ok"|"flagged"|"degraded"|"dead".
    # Populated from StreamRetryDB at query time via a batch lookup
    # (StreamRetryRepository.get_reliability_map()), same pattern as user_rating.
    # "dead" rows never reach here (excluded at the query layer — see
    # ChannelRepository._apply_channel_filters); "degraded" drives the grayed
    # ForegroundRole in channel_list_model.py.
    reliability_state: str = "ok"
    # MetadataDB.plot text (or "" when the channel has no metadata row / no plot).
    # Populated via the outerjoin ChannelRepository.get_all() performs against
    # MetadataDB (see its _joined_plot stash) — never a per-row lookup. Powers the
    # "Comfy+" channel-list density's elided plot line (channel_list_delegate.py).
    plot: str = ""
    # MetadataDB.poster_url (or "" when absent). Populated via the SAME outerjoin
    # as plot above (see its _joined_poster_url stash) — never a per-row lookup.
    # Powers the comfy/comfy_plus channel-list thumbnail (channel_list_delegate.py).
    poster_url: str = ""
    # Cross-source identity key (ChannelDB.content_key, computed at ingestion —
    # see content_identity.content_key_for). None on pre-migration rows. Carried
    # through so the "Show N versions" context-menu action can look up siblings
    # via ChannelRepository.get_content_key_siblings without a second query.
    content_key: str | None = None
    # Collapsed-list variant-badge count — group size when this row is a
    # collapse_variants=True representative (ChannelRepository.get_all()); 1 for
    # every row when collapsing is off (the default) or the row is a singleton.
    # Populated from the ORM row's transient ``_variant_count`` (see
    # ChannelRepository._get_all_collapsed) — never re-derived at render.
    variant_count: int = 1
    # Category-marker cleanup fields — computed at ingestion (see ChannelDB.
    # detected_collection(_language|_subdub) in database.py); read directly,
    # never re-parsed from ``category``. Power the Comfy/Comfy+ row's
    # collection/secondary-language/subtitle-marker chips
    # (channel_list_delegate.py).
    detected_collection: str | None = None
    detected_collection_group: str | None = None     # its Discover shelf key (Plan 2)
    detected_collection_language: str | None = None
    detected_collection_subdub: str | None = None
    # Every genre of the title, first genre first, from the genre tags (the one
    # home of genre, core.genres) via one batch query per page in rows_to_dtos.
    # The comfy row shows up to _MAX_GENRES of them. A TUPLE: this DTO is frozen
    # and crosses a thread boundary.
    genres: tuple[str, ...] = ()
    # Ingestion-computed rating (DB-4), for the poster card's star.
    detected_rating: float | None = None
    # Sport/league, for the Sports view. They live HERE rather than on a
    # parallel DTO because the Sports view is the main channel list with one
    # filter on it — the same rows, the same delegate, the same model. The
    # narrow SpecialContentDTO that used to feed it could not carry a poster,
    # a rating, or watch progress, so the view silently lost all three.
    # Empty on every non-sports row, which costs one None check at paint.
    sport_type: str | None = None
    league_name: str | None = None
    #: The fixture's window, for the row's state mark. Both None on the ~96% of
    #: rows that are not a dated event, which is what makes the mark absent
    #: rather than wrong — Q13: show it only when a parsed time corroborates it.
    event_start_time: "datetime | None" = None
    event_stop_time: "datetime | None" = None
    #: An event slot's game now (data/games_carried.py), read per page, never stored.
    carried_game: "object | None" = None

    @property
    def year_text(self) -> str:
        """"1995", "2004–2012", or "1989–"; the name's year text when no year is stored."""
        from streamselect.core.title_years import year_label
        return (year_label(self.detected_release_year, self.detected_last_year,
                           self.detected_still_running) or (self.detected_year or ""))

    @property
    def genre(self) -> str | None:
        """The first genre: the one the title's source led with."""
        return self.genres[0] if self.genres else None

    @property
    def section(self) -> str:
        """Which list section this row belongs to — the ONE definition.

        ``section_key`` wins when a search set one, else the media type, so a
        search ("title"/"cast") and "Group by type" share the model's buckets,
        collapse, persistence and delegate instead of two mechanisms for one
        idea. A property because the row is what knows this, not the view.
        """
        return self.section_key or self.media_type or "other"

    @classmethod
    def from_orm(cls, ch, *, user_rating: int = 0, reliability_state: str = "ok",
                 section_key: str | None = None,
                 match_person: str | None = None,
                 match_tier: int = 0,
                 carried_game: "object | None" = None,
                 genres: tuple[str, ...] = ()) -> "ChannelListDTO":
        """Build a ChannelListDTO from a ChannelDB row (call inside a session).

        Args:
            ch: A live ChannelDB ORM object (must be called inside a session).
            user_rating: The user's rating for this channel (+1, -1, or 0 for unrated).
                Pass from a pre-fetched batch lookup to avoid N+1 queries.
            reliability_state: The channel's graduated play-failure ledger state
                ("ok"|"flagged"|"degraded"|"dead"). Pass from a pre-fetched batch
                lookup (StreamRetryRepository.get_reliability_map()) to avoid N+1.
        """
        return cls(
            id=ch.id,
            name=ch.name,
            media_type=ch.media_type,
            provider_id=ch.provider_id,
            is_favorite=bool(ch.is_favorite),
            category=ch.category,
            detected_prefix=ch.detected_prefix,
            detected_region=ch.detected_region,
            detected_quality=ch.detected_quality,
            detected_year=ch.detected_year,
            detected_title=ch.detected_title,
            detected_release_year=getattr(ch, "detected_release_year", None),
            detected_last_year=getattr(ch, "detected_last_year", None),
            detected_still_running=getattr(ch, "detected_still_running", None),
            watch_completed=bool(getattr(ch, "watch_completed", False)),
            watch_progress=int(getattr(ch, "watch_progress", 0) or 0),
            watch_percent=int(getattr(ch, "watch_percent", 0) or 0),
            last_played_via=getattr(ch, "last_played_via", None),
            user_rating=user_rating,
            detected_rating=getattr(ch, "detected_rating", None),
            reliability_state=reliability_state,
            section_key=section_key,
            match_person=match_person,
            match_tier=match_tier,
            plot=getattr(ch, "_joined_plot", "") or "",
            poster_url=getattr(ch, "_joined_poster_url", "") or "",
            content_key=getattr(ch, "content_key", None),
            variant_count=int(getattr(ch, "_variant_count", 1) or 1),
            detected_collection=ch.detected_collection,
            detected_collection_group=getattr(ch, "detected_collection_group", None),
            detected_collection_language=ch.detected_collection_language,
            detected_collection_subdub=ch.detected_collection_subdub,
            genres=tuple(genres),
            sport_type=getattr(ch, "sport_type", None),
            league_name=getattr(ch, "league_name", None),
            event_start_time=getattr(ch, "event_start_time", None),
            event_stop_time=getattr(ch, "event_stop_time", None),
            carried_game=carried_game,
        )


# ---------------------------------------------------------------------------
# Sidebar DTOs
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FavoriteDTO:
    """One row in the Favorites sidebar section."""
    id: str
    name: str
    media_type: str | None
    last_played: datetime | None
    provider_id: str | None = None     # None when channel is orphaned
    available: bool = True             # False when provider is inactive/expired
    search_title: str = ""             # detected_title or name — recovery search term
    # Ingestion-computed display fields — read at render (never re-parse the name).
    detected_region: str = ""
    detected_quality: str = ""
    detected_year: str = ""
    detected_prefix: str = ""          # audio-language token — the honest chip-row language


@dataclass(frozen=True)
class HistoryDTO:
    """One row in the History sidebar section."""
    id: str
    name: str
    media_type: str | None
    episode_code: str | None     # e.g. "S01E02"; None for non-series or no episode yet
    # The DB id of the episode ``episode_code`` names — what a double-click on
    # this row plays. None for non-series rows and for a series with no episode
    # played yet, which is exactly when there is nothing specific to play.
    episode_id: str | None = None
    # When it was last played — the History row's meta line renders this as "2 hours
    # ago" / "yesterday" (see streamselect.gui.relative_time). Eagerly copied off the ORM row
    # inside the session like every other field here.
    last_played: datetime | None = None
    # Ingestion-computed display fields — read at render (never re-parse the name), so
    # History rows render as the same chip row as Recommended / Queue / Favorites.
    detected_title: str = ""
    detected_year: str = ""
    detected_quality: str = ""
    detected_prefix: str = ""          # audio-language token — the honest chip-row language
    # "Play Next Episode" (Wave 5) — the smart-ladder resume target (see
    # EpisodeRepository.get_resume_dto), pre-resolved in build_history_dtos via the
    # batched EpisodeRepository.get_resume_targets_for_series. next_episode_id is None
    # (has_next False) for non-series rows and for series with no resume target (no
    # episode ever played, or the series is complete).
    has_next: bool = False
    next_episode_id: str | None = None
    next_episode_code: str | None = None    # e.g. "S02E05" — the >> button's tooltip target
    # False when it will not play (data/conditions/availability.py): the row is
    # dimmed and a double-click searches the other sources for search_title.
    available: bool = True
    search_title: str = ""


# ---------------------------------------------------------------------------
# Series tree DTOs
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SeasonDTO:
    """One season row in the series tree widget."""
    id: str
    name: str | None
    season_num: int               # SeasonDB.season_number — used for gap detection in the tree
    episode_count: int
    rating: str | None           # pre-extracted from raw_data["rating"]


@dataclass(frozen=True)
class EpisodeDTO:
    """One episode row in the series tree widget.

    Carries both display fields (for the QTreeWidget) and play-side fields
    (series_id, provider_id, season_id) so the tree never stores a live ORM
    object in UserRole data — the DTO is safe post-session.
    """
    id: str
    episode_num: int
    season_num: int
    title: str | None
    series_name: str | None
    stream_url: str | None
    duration: str | None
    is_watched: bool
    rating: float | None         # stored EpisodeDB.rating — computed at ingestion (Wave 4 — an earlier change)
    # Play-side fields (needed by play_episode to look up parent channel + queue season)
    series_id: str = ""
    provider_id: str = ""
    season_id: str = ""
    # Watch-tracking fields — shown as ✓ (completed) or ◔/◐/◕ (graduated in-progress) in the tree
    watch_progress: int = 0      # resume position in seconds (0 = unwatched or completed)
    watch_completed: bool = False  # sticky completion flag
    watch_percent: int = 0       # 0–100: % watched at last capture — drives graduated glyph (◔/◐/◕)
    # Provenance — "manual" (user played deliberately) vs "queue" (auto-advanced) vs None (unwatched)
    last_played_via: str | None = None
    # Episode-grain favorite (Wave 2 Slice 2B) — independent of the parent series' favorite.
    is_favorite: bool = False
    # Episode-grain metadata (Wave 4 — an earlier change) — stored EpisodeDB columns, computed at
    # ingestion; the pane reads these directly, never re-parsing raw_data at render.
    plot: str | None = None
    air_date: str | None = None  # provider's ISO date verbatim — never parsed to a date type here
    still_url: str | None = None  # episode-specific still image, distinct from cover_url


@dataclass(frozen=True)
class EpisodeFavoriteDTO:
    """One favorited-episode row in the Favorites sidebar section (Wave 2 Slice 2B).

    Episode favorites are a separate, additive sub-list under the Favorites section
    (rendered "Series — S##E##  Title"); this DTO carries just what that row and its
    play/availability logic need — no live ORM object crosses the session boundary.
    """
    id: str                              # EpisodeDB.id
    title: str | None
    series_name: str
    season_num: int
    episode_num: int
    provider_id: str | None = None       # None when orphaned
    last_played: datetime | None = None
    available: bool = True               # False when the episode's provider is hidden


# ---------------------------------------------------------------------------
# Analytics DTOs
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AnalyticsSourceDTO:
    """A source as the Analytics tab names it — state included, never dropped."""
    id: str
    name: str
    is_active: bool
    is_expired: bool


@dataclass(frozen=True)
class TitleOverlapDTO:
    """Titles per source, the ones only it carries, and what each pair shares.

    Keyed by media type (``live``/``movie``/``series``). Counts are distinct
    titles (``content_key``), not channel rows.
    """
    sources: tuple[AnalyticsSourceDTO, ...]
    totals: dict[tuple[str, str], int]            # (provider_id, media) → titles
    only: dict[tuple[str, str], int]              # (provider_id, media) → titles only it carries
    shared: dict[tuple[str, str, str], int]       # (provider_id, other_id, media) → titles both carry
    only_ids: dict[str, frozenset[str]]           # provider_id → channel ids of its only-here titles


@dataclass(frozen=True)
class GuideCoverageDTO:
    """How much of a source's live line-up has guide data."""
    live_channels: int
    with_guide: int
    guide_until: datetime | None


@dataclass(frozen=True)
class ServerAddressDTO:
    """One server address: recent attempts, how many worked, typical latency."""
    url: str
    tried: int
    worked: int
    median_latency_ms: int | None
    history: tuple[bool, ...] = ()        # the counted recent attempts, oldest first (True = worked)
    last_worked: datetime | None = None   # last success ever, local-naive as recorded
    in_use: bool = False                  # the address the next attempt tries first


@dataclass(frozen=True)
class ConnectionsDTO:
    """A source's connection limit and how long it holds them after a refusal (Q7)."""
    limit: int | None                 # max_connections from the last account check
    in_use: int | None                # active_cons at that check
    waits: int                        # resolved connection waits recorded
    median_seconds: int | None
    longest_seconds: int | None


@dataclass(frozen=True)
class PlaybackSummaryDTO:
    """How plays from one source went, over the kept 90 days (Source Analytics Q6)."""
    since: datetime | None            # first kept play (UTC-naive), None when none recorded
    started: int                      # plays that advanced (dropped ones included)
    never_started: int
    refused: int                      # connection limit
    dropped: int                      # advanced, then cut mid-play
    median_time_to_picture_ms: int | None
    #: (attempts, failures) for each LOCAL hour 0-23 (Q11); failures are plays
    #: that never loaded, were refused, or dropped. Empty when nothing recorded.
    by_hour: tuple[tuple[int, int], ...] = ()

    @property
    def attempts(self) -> int:
        return self.started + self.never_started + self.refused


@dataclass(frozen=True)
class ViewingDTO:
    """What you have actually watched from one source (Source Analytics).

    Everything but ``favourites`` comes from ``playback_events`` — never the
    History columns, which clearing History resets — so it covers plays since
    that recording started (``watched_since``).
    """
    titles: int                                   # distinct titles played (content_key)
    plays: int
    last_played: datetime | None                  # UTC-naive
    by_media: dict[str, int]                      # media_type -> titles played
    # (title, media, plays, last played UTC-naive, title key, seconds watched), from the play log
    top: tuple[tuple[str, str, int, datetime, str, int], ...]
    seconds_watched: int
    watched_since: datetime | None                # first recorded play, None when none
    only_here: int = 0                            # played titles no other source carries
    recent: int = 0                               # titles played in the last RECENT_DAYS
    favourites: int = 0                           # titles favourited on this source
    episodes: int = 0                             # episodes played
    episode_series: int = 0                       # series those episodes belong to


@dataclass(frozen=True)
class CatalogueMixDTO:
    """Titles per region on one source, largest first (Source Analytics)."""
    regions: tuple[tuple[str, int], ...]          # (region code, titles)
    unknown: int                                  # titles with no detected region
    total: int


@dataclass(frozen=True)
class PrefixStatDTO:
    """Unrecognized prefix token with count and sample channel names."""
    prefix: str
    count: int
    sample_names: list[str]       # 3-5 example channel names
    is_recognized: bool           # whether it's in the canonical lexicon
    media_type: str = ""          # live / movie / series — the list groups by it


# ---------------------------------------------------------------------------
# TMDb enrichment diagnostics ("Missing TMDb data" view)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TmdbFunnelDTO:
    """Enrichment funnel across visible VOD rows — decision-support for the TMDb API.

    Every count is a movie/series row on a visible, non-excluded provider, bucketed
    by how (or whether) its tmdb id was resolved.  The buckets partition the corpus:
    ``total_vod == from_list + propagated + fetched + unattempted + residual``.  The
    ``residual`` (idless AND attempted-empty) is the ONLY-TMDb-API-addressable gap.
    """
    total_vod: int
    from_list: int       # id shipped in the provider list row (Phase-1 harvest)
    propagated: int      # id adopted from a confident title sibling (free, no network)
    fetched: int         # id found via the provider detail endpoint
    unattempted: int     # idless, not yet attempted (a lazy-fetch candidate)
    residual: int        # idless AND attempted-empty ('none') — only TMDb-API can resolve

    @property
    def resolved(self) -> int:
        """Rows that now carry a tmdb id (via any provider-native method)."""
        return self.from_list + self.propagated + self.fetched

    @property
    def idless(self) -> int:
        """Rows still without a tmdb id (candidates + residual)."""
        return self.unattempted + self.residual

    @property
    def resolved_pct(self) -> float:
        return (self.resolved / self.total_vod * 100.0) if self.total_vod else 0.0

    @property
    def residual_pct(self) -> float:
        return (self.residual / self.total_vod * 100.0) if self.total_vod else 0.0


@dataclass(frozen=True)
class MissingTmdbRowDTO:
    """One idless VOD row shown in the 'Missing TMDb data' sample list."""
    channel_id: str
    name: str
    detected_title: str | None
    detected_year: str | None
    media_type: str
    tmdb_addressable: bool        # clean title (+year for movies) → likely TMDb-matchable


@dataclass(frozen=True)
class MissingTmdbSourceDTO:
    """One source's idless-VOD summary for the 'Missing TMDb data' view."""
    provider_id: str
    provider_name: str
    missing_count: int            # idless VOD rows on this source (detected_tmdb_id NULL)
    residual_count: int           # of those, attempted-empty ('none') — TMDb-API-only
    sample: list["MissingTmdbRowDTO"]


# ---------------------------------------------------------------------------
# Reconnect Engaged Content DTOs (Wave 4 — orphaned engaged-content recovery)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ReconnectMatchDTO:
    """The proposed live replacement for an orphaned engaged channel.

    Built by ``ChannelRepository.get_reconnect_candidates`` — the best
    same-``content_key`` channel on a NOT-hidden provider, picked by
    ``channel_name_utils.quality_tier_rank``.  Never a title-heuristic match.
    """
    channel_id: str
    name: str
    detected_title: str | None
    detected_quality: str | None
    provider_id: str
    provider_name: str


@dataclass(frozen=True)
class ReconnectCandidateDTO:
    """One orphaned *engaged* channel + its proposed live replacement (or none).

    An orphan is a channel that is engaged (favorited, played, or queued — the
    same ``ChannelRepository._engaged_channel_predicate`` gate that
    ``prune_provider_content`` uses to decide what to KEEP on a source delete)
    whose provider is hidden (inactive/expired/orphaned — see
    ``ProviderRepository.get_hidden_provider_ids``).  ``match`` is ``None``
    when the orphan has no stored ``content_key`` or no live channel shares it
    — the row is still returned (mirror-not-cage: nothing is silently
    dropped), just marked unmatched by the view.

    Built inside a session_scope() by
    :meth:`ChannelRepository.get_reconnect_candidates` — no ORM object crosses
    the session boundary.
    """
    orphan_id: str
    orphan_name: str
    detected_title: str | None
    detected_year: str | None
    media_type: str | None
    provider_id: str
    provider_name: str
    content_key: str | None
    # Engagement fields carried for display of "what will move" — mirror the
    # ChannelDB columns ChannelRepository.reconnect_engaged_content() moves.
    is_favorite: bool
    last_played: datetime | None
    play_count: int
    watch_progress: int
    watch_completed: bool
    watch_percent: int
    user_rating: int              # +1/-1/0 (user_channel_state), 0 = unrated
    in_queue: bool                # True if any WatchQueueDB row references this channel_id
    match: "ReconnectMatchDTO | None" = None


# ---------------------------------------------------------------------------
# Events tab DTO
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LiveEventDTO:
    """One row in the EPG Events tab — a platform-event channel.

    Platform-event channels are regular playable live channels whose names encode
    a scheduled programme (e.g. "US (Peacock 01) | La Vuelta: Stage 11 (07:20:00)"). The provider's "always available" sentinel (far-future date ≥ 2090)
    maps to ``always_available=True`` / ``start_time=None``.

    Safe to pass across the Qt thread boundary from worker → main thread.
    """
    channel_id: str
    name: str
    detected_title: Optional[str]
    network: str
    region: str
    channel_num: str
    start_time: Optional[datetime]          # None when always_available is True
    always_available: bool                  # True for sentinel / no-schedule feeds


# ---------------------------------------------------------------------------
# Tag provenance DTO — details-pane tag display (DR-0006)
# ---------------------------------------------------------------------------

# Feeders that read directly from a provider-supplied field — these are
# "source-given" (the provider explicitly labelled the channel this way).
# All other feeders (name_parse, header, epg) are "ingestion-inferred" —
# StreamSelect derived the tag from a secondary signal, not a direct assertion.
_SOURCE_GIVEN_FEEDERS: frozenset[str] = frozenset({
    "provider_category",   # ChannelDB.category — Xtream provider's own category string
    "genre",               # raw_data["genre"] — provider-supplied genre field
    "user",                # explicit user assertion (always source-given by definition)
    "metadata",            # the title's detail record (metadata_genre_tags)
})


@dataclass(frozen=True)
class ChannelTagDTO:
    """One tag on a channel, with provenance + confidence for display.

    Built inside a session_scope() by TagRepository.get_channel_tags_dto() so
    that no ORM object crosses the session boundary.

    Provenance classification:
    - ``source_given=True``: the provider explicitly supplied this tag value
      (feeder is ``provider_category``, ``genre``, or ``user``).
    - ``source_given=False``: StreamSelect derived the tag by inference from a
      secondary signal (``name_parse``, ``header``, or ``epg``).

    Confidence is the v1 formula from tag.py (``min(1.0, feeders/3)``).
    DR-0006: confidence is ranking + prune-priority only — never hidden.
    """
    facet_type: str               # "region", "language", "genre", "platform", etc.
    value: str                    # canonical tag value, e.g. "US", "Drama", "Netflix"
    source_given: bool            # True = provider asserted; False = StreamSelect inferred
    confidence: float             # [0.0, 1.0] — low = ranked last, never suppressed
    feeders: tuple[str, ...]      # contributing feeder names (for tooltip)


# ---------------------------------------------------------------------------
# Recipe builder DTOs — tag-cloud + pantry sidebar (task an earlier change, slice 1)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FacetSummaryDTO:
    """One row in the Recipe builder's left "Pantry" sidebar.

    Reports the number of *distinct tag values* carried by channels on active
    sources for a single facet type (e.g. Genre → 512 distinct genres).
    Built inside a session_scope() by TagRepository.get_facet_summary() so
    that no ORM object crosses the session boundary.
    """
    facet_type: str       # e.g. "genre", "language", "region", "platform", "quality", "decade", "collection"
    distinct_values: int  # number of unique tag values in active-source channels for this facet


@dataclass(frozen=True)
class TagCountDTO:
    """One entry in the Recipe builder's weighted tag-cloud widget.

    Carries a single tag value and the number of active-source channels
    carrying it, for one facet type.  Sorted by channel_count DESC so the
    cloud can size type by weight.  Built inside a session_scope() by
    TagRepository.get_tag_counts_for_facet() — no ORM objects cross the
    session boundary.
    """
    value: str            # canonical tag value, e.g. "Drama", "English", "Netflix"
    channel_count: int    # number of active-source channels carrying this tag value


@dataclass(frozen=True)
class TagSearchResultDTO:
    """One cross-facet match in the Recipe builder's Pantry search.

    Unlike :class:`TagCountDTO` (which carries values for one already-selected
    facet), this DTO also carries the ``facet_type`` the value belongs to —
    because the Pantry search scans tag values across ALL facets at once and the
    center cloud now mixes facets (each tag colored by its facet).  Built inside
    a session_scope() by TagRepository.search_tag_values_across_facets() — no
    ORM objects cross the session boundary.
    """
    facet_type: str       # the namespace this value belongs to, e.g. "genre", "collection"
    value: str            # canonical tag value, e.g. "Comedy", "Dark Comedy"
    channel_count: int    # number of active-source channels carrying this tag value


# ---------------------------------------------------------------------------
# Cross-repo builder (requires an open session — call inside session_scope())
# ---------------------------------------------------------------------------

def build_history_dtos(
    repos: "RepositoryFactory",
    limit: int = 30,
    adult_mode: str = "all",
    min_seconds: int = 0,
) -> list[HistoryDTO]:
    """Build HistoryDTOs with last-played episode code pre-populated for series.

    A series row names its newest episode watched at least ``min_seconds`` (or
    finished), never one skipped through or walked back.
    Must be called inside a session_scope() — performs multiple queries.
    """
    channels = repos.channels.get_recent_history(limit=limit, adult_mode=adult_mode,
                                                 min_seconds=min_seconds)
    # Batch the series last-played lookup into one query (was N+1 — one query per row).
    series_keys = [
        (ch.source_id, ch.provider_id)
        for ch in channels
        if ch.media_type == MediaType.SERIES
    ]
    played_map = repos.episodes.get_last_played_for_series(series_keys, min_seconds)
    # Batch the "Play Next Episode" resume-target lookup alongside it (Wave 5) — same
    # keys, sibling helper (see EpisodeRepository.get_resume_targets_for_series).
    resume_map = repos.episodes.get_resume_targets_for_series(series_keys)
    from streamselect.data.conditions.availability import unavailable_ids
    gone = unavailable_ids(repos.session, channels, set(repos.providers.get_hidden_provider_ids()))
    result: list[HistoryDTO] = []
    for ch in channels:
        episode_code: str | None = None
        episode_id: str | None = None
        next_episode_id: str | None = None
        next_episode_code: str | None = None
        if ch.media_type == MediaType.SERIES:
            key = (ch.source_id, ch.provider_id)
            played = played_map.get(key)
            if played is not None:
                episode_id, episode_code = played
            resume = resume_map.get(key)
            if resume is not None:
                next_episode_id = resume.id
                next_episode_code = f"S{resume.season_num:02d}E{resume.episode_num:02d}"
        result.append(HistoryDTO(
            id=ch.id,
            name=ch.name,
            media_type=ch.media_type,
            episode_code=episode_code,
            episode_id=episode_id,
            last_played=ch.last_played,
            # Stored ingestion fields off the ChannelDB row (mapped inside the session)
            # so the sidebar renders the shared chip row without re-parsing the name.
            detected_title=ch.detected_title or "",
            detected_year=ch.detected_year or "",
            detected_quality=ch.detected_quality or "",
            detected_prefix=ch.detected_prefix or "",
            has_next=next_episode_id is not None,
            next_episode_id=next_episode_id,
            next_episode_code=next_episode_code,
            available=ch.id not in gone,
            search_title=ch.detected_title or ch.name,
        ))
    return result


@dataclass(frozen=True)
class SpecialContentDTO:
    """One row of ``special_view`` content — a sports channel or a dated event.

    Named for the FIELD, not for either of the two views that read it. It was
    ``SportsChannelDTO`` for about an hour, until the Events view needed the
    same shape — a type named after one of its users is how the second copy
    gets written.

    Its own DTO rather than more fields on :class:`ChannelListDTO`: that one is
    built for every row of the main list — many of them on a user's
    library — and these columns are NULL for 96% of them. A dedicated shape
    keeps the hot path's memory where it is.

    Built inside a ``session_scope()`` by :meth:`from_orm`, so no ORM object
    crosses the worker→main-thread boundary (the project rules: a detached ORM object's
    next attribute access raises ``DetachedInstanceError``).
    """

    id: str
    name: str
    provider_id: str
    media_type: str | None
    special_view: str | None
    sport_type: str | None
    league_name: str | None
    team_name: str | None
    detected_title: str | None
    detected_quality: str | None
    is_favorite: bool = False
    #: Parsed event start for ppv/live_event rows; None for a plain sports
    #: channel, and for the 923 live_event rows whose availability is "always".
    event_start_time: "datetime | None" = None
    #: The provider's OWN end time, from the "start:… stop:…" slot form. None
    #: for every other shape, where "still on" falls back to
    #: event_datetime.DEFAULT_EVENT_DURATION.
    event_stop_time: "datetime | None" = None
    #: The classifier's parsed blob. The two buckets carry different keys and
    #: that is the providers' doing, not ours: ppv rows have event_name,
    #: quality, sport_type, stream_number; live_event rows have event_name,
    #: network, channel_num, region, availability. Only ``event_name`` is
    #: common to both, so a renderer reads defensively or shows nothing.
    event_metadata: "dict | None" = None

    @classmethod
    def from_orm(cls, channel) -> "SpecialContentDTO":
        """Build from a ``ChannelDB`` row.

        Args:
            channel: A live ``ChannelDB`` instance, inside its session.

        Returns:
            The frozen DTO.
        """
        return cls(
            id=channel.id,
            name=channel.name,
            provider_id=channel.provider_id,
            media_type=channel.media_type,
            special_view=channel.special_view,
            sport_type=channel.sport_type,
            league_name=channel.league_name,
            team_name=channel.team_name,
            detected_title=channel.detected_title,
            detected_quality=channel.detected_quality,
            is_favorite=bool(channel.is_favorite),
            event_start_time=channel.event_start_time,
            event_stop_time=channel.event_stop_time,
            # Copied, not referenced: JSONEncoded hands back a live dict and a
            # frozen DTO promising immutability must not share it with the ORM.
            event_metadata=dict(channel.event_metadata or {}) or None,
        )


# ---------------------------------------------------------------------------
# Source availability — is there any source the app can read from?
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SourceAvailability:
    """How many sources exist and why the unusable ones are unusable.

    "Usable" is the complement of ``get_hidden_provider_ids`` over the sources
    that exist: active and not expired. The no-source notice words itself from
    these counts; the wording stays in the UI layer.

    Attributes:
        total: Every source, whatever its state.
        usable: Active and not expired.
        turned_off: Switched off by the user.
        expired: Subscription lapsed (counted even when also turned off).
        last_expired_at: When the most recent of the expired subscriptions
            ended — the date the notice quotes for a single expired source.
        next_expiry_at: The soonest end date among usable sources, so the
            notice can be re-checked the moment the last one lapses.
    """

    total: int
    usable: int
    turned_off: int
    expired: int
    last_expired_at: Optional[datetime] = None
    next_expiry_at: Optional[datetime] = None
