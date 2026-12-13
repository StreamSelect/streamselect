"""Storing a series' seasons and episodes: the database half of a series load
(``SeriesLoadThread`` in ``core/provider_loader.py`` fetches)."""

from __future__ import annotations

from loguru import logger

from streamselect.core.database import EpisodeDB, SeasonDB
from streamselect.core.episode_metadata_extract import extract_episode_metadata_fields
from streamselect.core.repositories.stream_info import StreamInfoRepository
from streamselect.data.title_years import apply_episode_years


class SeriesStoreMixin:
    """The database half of ``SeriesLoadThread``: store a series' seasons and
    episodes (provider-scoped keys), then give the series its episodes' years."""

    def _store_series(self, series_data: dict) -> int:
        """Store *series_data*; the number of seasons stored."""
        session = self.db.get_session()
        try:
            # Parse and store seasons
            seasons = series_data.get("seasons", [])
            episodes_data = series_data.get("episodes", {})
            
            # Handle both dict and list formats for episodes
            if isinstance(episodes_data, dict):
                # Episodes keyed by season number
                episodes_by_season = episodes_data
            elif isinstance(episodes_data, list):
                # Check if this is a list of lists (nested structure)
                # or a flat list of episode dicts
                episodes_by_season = {}
                
                # Flatten nested lists if needed
                flat_episodes = []
                for item in episodes_data:
                    if isinstance(item, list):
                        # Nested list - flatten it
                        flat_episodes.extend(item)
                    elif isinstance(item, dict):
                        # Already flat
                        flat_episodes.append(item)
                    else:
                        logger.error(f"Unexpected episode item type: {type(item)}")
                
                # Group episodes by season number
                for ep in flat_episodes:
                    if not isinstance(ep, dict):
                        logger.error(f"Episode is not a dict: {type(ep)}")
                        continue
                    season_num = str(ep.get("season", 0))
                    if season_num not in episodes_by_season:
                        episodes_by_season[season_num] = []
                    episodes_by_season[season_num].append(ep)
            else:
                logger.error(f"Unexpected episodes data type: {type(episodes_data)}")
                episodes_by_season = {}
            
            season_count = len(seasons)
            total_episodes = sum(len(eps) for eps in episodes_by_season.values())

            logger.info(f"Found {season_count} seasons and {total_episodes} episodes for {self.series_name}")

            # Surface episode-group keys we can't map to a numeric season. Both the
            # synthetic-season path and the gap-fill path below key on ``isdigit()``,
            # so a provider grouping under a non-numeric key (e.g. "Temporada N")
            # would have those episodes silently dropped. Logging makes the quirk
            # diagnosable instead of an invisible season gap later.
            _nonnumeric_keys = [k for k in episodes_by_season.keys() if not str(k).isdigit()]
            if _nonnumeric_keys:
                logger.warning(
                    f"{self.series_name}: {len(_nonnumeric_keys)} episode-group key(s) "
                    f"are non-numeric and will NOT become seasons (their episodes are "
                    f"dropped) — provider may group seasons differently: {_nonnumeric_keys}"
                )

            # Handle case where there are episodes but no seasons metadata
            # Create a default season so episodes can be stored and displayed
            if season_count == 0 and total_episodes > 0:
                logger.info(f"No seasons metadata but {total_episodes} episodes found - creating default season")
                # Find which season numbers have episodes
                season_nums = [int(s) for s in episodes_by_season.keys() if s.isdigit()]
                if not season_nums:
                    season_nums = [1]  # Default to season 1

                # Create a season entry for each season number that has episodes
                seasons = []
                for season_num in sorted(season_nums):
                    season_key = str(season_num)
                    episode_count = len(episodes_by_season.get(season_key, []))
                    seasons.append({
                        "season_number": season_num,
                        "name": f"Season {season_num}",
                        "cover": "",
                        "episodes": episode_count
                    })
                    logger.debug(f"Created default season {season_num} with {episode_count} episodes")

                season_count = len(seasons)
            else:
                # Seasons metadata exists but may not cover all episode groups.
                # Some providers return season metadata for season 1 only
                # but split episodes across groups "1" and "2". Append synthetic season
                # entries for any episode groups not already represented.
                covered = {str(s.get("season_number", 0)) for s in seasons if isinstance(s, dict)}
                for season_key in sorted(episodes_by_season.keys()):
                    if season_key.isdigit() and season_key not in covered:
                        season_num = int(season_key)
                        episode_count = len(episodes_by_season[season_key])
                        seasons.append({
                            "season_number": season_num,
                            "name": f"Season {season_num}",
                            "cover": "",
                            "episodes": episode_count
                        })
                        logger.info(
                            f"Episode group '{season_key}' has no season metadata entry — "
                            f"created synthetic Season {season_num} with {episode_count} episodes"
                        )
                season_count = len(seasons)
            
            provider_streams: list = []   # (episode id, info) — see upsert_provider_records
            for season_data in seasons:
                
                # Handle case where season_data might be a list instead of dict
                if isinstance(season_data, list):
                    logger.error(f"Season data is a list, expected dict: {season_data}")
                    continue
                
                season_num = season_data.get("season_number", 0)
                # Provider-scope the season PK (mirror the episode key built below).
                # Without the provider prefix two sources that host the same series under
                # the same Xtream source_id (small per-provider integers — collisions are
                # common) would write seasons under the SAME id; the second source's load
                # would hit the first's row in the UPDATE branch and silently keep the
                # first provider's provider_id, so the provider-scoped read
                # (get_by_series) returns nothing for the second source.
                season_id = f"{self.provider.id}_{self.series_id}_s{season_num}"

                # Self-heal pre-fix rows: a season stored under the old non-scoped
                # "{series_id}_s{n}" key that belongs to THIS provider would otherwise
                # coexist with the new scoped row and double up in get_by_series. Drop it;
                # its episodes re-link to the scoped id via the episode upsert below.
                legacy_season_id = f"{self.series_id}_s{season_num}"
                if legacy_season_id != season_id:
                    legacy_season = session.query(SeasonDB).filter_by(
                        id=legacy_season_id, provider_id=self.provider.id
                    ).first()
                    if legacy_season is not None:
                        session.delete(legacy_season)
                        session.flush()

                # Check if season exists
                existing_season = session.query(SeasonDB).filter_by(id=season_id).first()
                
                season_episodes = episodes_by_season.get(str(season_num), [])
                
                if existing_season:
                    # Update existing
                    existing_season.name = season_data.get("name", f"Season {season_num}")
                    existing_season.cover_url = season_data.get("cover", "")
                    existing_season.episode_count = len(season_episodes)
                    existing_season.raw_data = season_data
                else:
                    # Create new
                    season = SeasonDB(
                        id=season_id,
                        series_id=self.series_id,
                        provider_id=self.provider.id,
                        season_number=season_num,
                        name=season_data.get("name", f"Season {season_num}"),
                        cover_url=season_data.get("cover", ""),
                        episode_count=len(season_episodes),
                        series_name=self.series_name,
                        raw_data=season_data
                    )
                    session.add(season)
                
                # Store episodes for this season
                for episode_data in season_episodes:
                    if not isinstance(episode_data, dict):
                        logger.error(f"Episode data is not a dict in season {season_num}: {type(episode_data)}, value: {episode_data}")
                        continue
                    
                    episode_id = episode_data.get("id", "")
                    episode_num = int(episode_data.get("episode_num", 0))
                    
                    db_episode_id = f"{self.provider.id}_{episode_id}"
                    
                    # Check if episode exists
                    existing_episode = session.query(EpisodeDB).filter_by(id=db_episode_id).first()
                    
                    # Build stream URL (strip trailing slash to avoid double-slash)
                    container = episode_data.get("container_extension", "mp4")
                    base = self.provider.url.rstrip("/")
                    stream_url = f"{base}/series/{self.provider.username}/{self.provider.password}/{episode_id}.{container}"
                    
                    info_raw = episode_data.get("info", {})
                    if not isinstance(info_raw, dict):
                        logger.debug(
                            f"Episode 'info' field is {type(info_raw).__name__}, not dict "
                            f"(episode_id={episode_id}, season={season_num}) — treating as empty"
                        )
                        info_raw = {}
                    info = info_raw
                    provider_streams.append((db_episode_id, info))
                    duration = info.get("duration", "") or episode_data.get("duration", "")

                    # Episode-grain metadata (plot/air_date/rating/still_url) — lifted
                    # once here at ingestion via the shared chokepoint so render code
                    # never re-parses raw_data (Wave 4 — an earlier change, the project rules ingestion rule).
                    ep_fields = extract_episode_metadata_fields(episode_data)

                    if existing_episode:
                        # Update existing
                        existing_episode.title = episode_data.get("title", f"Episode {episode_num}")
                        existing_episode.duration = duration
                        existing_episode.stream_url = stream_url
                        existing_episode.cover_url = info.get("movie_image", "")
                        existing_episode.container_extension = container
                        existing_episode.raw_data = episode_data
                        existing_episode.plot = ep_fields["plot"]
                        existing_episode.air_date = ep_fields["air_date"]
                        existing_episode.rating = ep_fields["rating"]
                        existing_episode.still_url = ep_fields["still_url"]
                        # Re-link to the (now provider-scoped) season id so episodes stored
                        # under a pre-fix non-scoped season key follow the season on reload.
                        existing_episode.season_id = season_id
                    else:
                        # Create new
                        episode = EpisodeDB(
                            id=db_episode_id,
                            season_id=season_id,
                            series_id=self.series_id,
                            provider_id=self.provider.id,
                            episode_id=episode_id,
                            episode_num=episode_num,
                            season_num=season_num,
                            title=episode_data.get("title", f"Episode {episode_num}"),
                            duration=duration,
                            container_extension=container,
                            stream_url=stream_url,
                            cover_url=info.get("movie_image", ""),
                            series_name=self.series_name,
                            raw_data=episode_data,
                            plot=ep_fields["plot"],
                            air_date=ep_fields["air_date"],
                            rating=ep_fields["rating"],
                            still_url=ep_fields["still_url"],
                        )
                        session.add(episode)

            # Each episode's info carries the provider's own ffprobe (PLAYED-5).
            session.flush()
            StreamInfoRepository(session).upsert_provider_records(provider_streams)
            apply_episode_years(session, self.provider.id, self.series_id, *self.year_settings)
            session.commit()
            logger.info(f"Stored {season_count} seasons and {total_episodes} episodes for {self.series_name}")
        finally:
            session.close()
        return season_count
