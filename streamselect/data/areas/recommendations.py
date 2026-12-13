"""Recommendations: the user's taste, as the scoring engine reads it."""

from __future__ import annotations

from streamselect.core import preference_engine
from streamselect.data import preference_scoring


class RecommendationsArea:
    def __init__(self, db) -> None:
        self._db = db

    def taste_weights(self, settings):
        """The taste weights (plain data), or None while there is no taste signal yet."""
        with self._db.session_scope(commit=False) as session:
            weights = preference_scoring.compute_weights(session, settings=settings)
        return None if weights.is_empty() else weights

    def dashboard(self, config, settings) -> tuple:
        """The Recommendations view: ``(weights, scored, movie/series share used)``.
        Scoped by ``recommendation_scope`` (the one exclusion assembly), people
        diversified, version preference applied; the mix is resolved here so the
        view can show the ratio it was built with."""
        from streamselect.data.media_mix import resolve_media_share

        with self._db.session_scope(commit=False) as session:
            weights = preference_scoring.compute_weights(session, settings=settings)
            share = resolve_media_share(session, settings.media_mix)
            recs = preference_scoring.score_candidates(
                session, weights, **preference_scoring.recommendation_scope(session, config),
                version_scorer=lambda ch: preference_engine.version_score(ch, config),
                media_mix=share, diversify_people=True, settings=settings)
            return weights, recs, share

    def record_impressions(self, channel_ids) -> None:
        """Count one showing for each title the user was shown."""
        with self._db.session_scope() as session:
            preference_scoring.record_impressions(session, list(channel_ids))

    def not_interested(self) -> list[tuple[str, str]]:
        """``(name, channel_id)`` for every title marked Not Interested."""
        from streamselect.core.repositories import RepositoryFactory
        with self._db.session_scope(commit=False) as session:
            return [(ch.name, ch.id)
                    for ch in RepositoryFactory(session).channels.get_rec_suppressed()]

    def picks(self, config, settings, *, limit: int = 20):
        """The sidebar's recommendations: ``(scored, {channel_id: year label})``, or
        None while there is no taste signal. Scoped by ``recommendation_scope`` (the
        one exclusion assembly), with version preference and people diversified;
        what was shown is recorded as an impression."""
        from streamselect.core.database import ChannelDB
        from streamselect.core.title_years import year_label

        with self._db.session_scope() as session:
            weights = preference_scoring.compute_weights(session, settings=settings)
            if weights.is_empty():
                return None
            recs = preference_scoring.score_candidates(
                session, weights, limit=limit,
                **preference_scoring.recommendation_scope(session, config),
                version_scorer=lambda ch: preference_engine.version_score(ch, config),
                diversify_people=True, settings=settings)
            years: dict[str, str] = {}
            if recs:
                ids = [sc.channel_id for sc in recs]
                preference_scoring.record_impressions(session, ids)
                # Each title's one year, by CHANNEL id.
                for cid, first, last, running in (
                        session.query(ChannelDB.id, ChannelDB.detected_release_year,
                                      ChannelDB.detected_last_year,
                                      ChannelDB.detected_still_running)
                        .filter(ChannelDB.id.in_(ids), ChannelDB.detected_release_year.isnot(None))
                        .all()):
                    years[cid] = year_label(first, last, running)
            return recs, years
