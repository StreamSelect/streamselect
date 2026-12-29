"""``Data``: the object the app asks for stored data (docs/DB_LAYER_EVALUATION.md, E5).

Built once from the ``Database`` and held by the window. Each area answers in
plain data and opens and closes its own session; the caller never sees one.
Areas arrive as their code moves in. Stateless: each area holds only the
Database, so a view built with ``db`` may make its own ``Data(db)``.
"""

from __future__ import annotations

from streamselect.data.areas.analytics import AnalyticsArea
from streamselect.data.areas.channel_list import ChannelListArea
from streamselect.data.areas.channels import ChannelsArea
from streamselect.data.areas.details import DetailsArea
from streamselect.data.areas.discover import DiscoverArea
from streamselect.data.areas.downloads import DownloadsArea
from streamselect.data.areas.enrichment import EnrichmentArea
from streamselect.data.areas.epg_store import EpgStoreArea
from streamselect.data.areas.exclusions import ExclusionsArea
from streamselect.data.areas.explore import ExploreArea
from streamselect.data.areas.games import GamesArea
from streamselect.data.areas.guide import GuideArea
from streamselect.data.areas.library import LibraryArea
from streamselect.data.areas.live_checks import LiveChecksArea
from streamselect.data.areas.playback import PlaybackArea
from streamselect.data.areas.queue import QueueArea
from streamselect.data.areas.recipes import RecipesArea
from streamselect.data.areas.recordings import RecordingsArea
from streamselect.data.areas.series import SeriesArea
from streamselect.data.areas.recommendations import RecommendationsArea
from streamselect.data.areas.sources import SourcesArea
from streamselect.data.areas.sports import SportsArea
from streamselect.data.areas.stream_retry import StreamRetryArea
from streamselect.data.areas.subtitles import SubtitlesArea
from streamselect.data.areas.user_state import UserStateArea
from streamselect.data.areas.watch import WatchArea


def open_database(url: str):
    """Open the library at *url*: the one place the app picks its connector
    (SQLite through SQLAlchemy today). The handle goes to ``Data`` and the
    background managers; nothing outside the layer queries through it."""
    from streamselect.core.database import Database

    return Database(url)


class Data:
    def __init__(self, db) -> None:
        self.analytics = AnalyticsArea(db)
        self.channel_list = ChannelListArea(db)
        self.channels = ChannelsArea(db)
        self.details = DetailsArea(db)
        self.discover = DiscoverArea(db)
        self.downloads = DownloadsArea(db)
        self.enrichment = EnrichmentArea(db)
        self.epg_store = EpgStoreArea(db)
        self.exclusions = ExclusionsArea(db)
        self.explore = ExploreArea(db)
        self.games = GamesArea(db)
        self.guide = GuideArea(db)
        self.library = LibraryArea(db)
        self.live_checks = LiveChecksArea(db)
        self.playback = PlaybackArea(db)
        self.queue = QueueArea(db)
        self.recipes = RecipesArea(db)
        self.recordings = RecordingsArea(db)
        self.recommendations = RecommendationsArea(db)
        self.series = SeriesArea(db)
        self.sources = SourcesArea(db)
        self.sports = SportsArea(db)
        self.stream_retry = StreamRetryArea(db)
        self.subtitles = SubtitlesArea(db)
        self.user_state = UserStateArea(db)
        self.watch = WatchArea(db)
