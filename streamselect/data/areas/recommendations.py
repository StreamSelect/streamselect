"""Recommendations: the user's taste, as the scoring engine reads it."""

from __future__ import annotations

from streamselect.core import preference_engine


class RecommendationsArea:
    def __init__(self, db) -> None:
        self._db = db

    def taste_weights(self, settings):
        """The taste weights (plain data), or None while there is no taste signal yet."""
        with self._db.session_scope(commit=False) as session:
            weights = preference_engine.compute_weights(session, settings=settings)
        return None if weights.is_empty() else weights

    def picks(self, config, settings, *, limit: int = 20):
        """The sidebar's recommendations: ``(scored, {channel_id: year label})``, or
        None while there is no taste signal. Scoped by ``recommendation_scope`` (the
        one exclusion assembly), with version preference and people diversified;
        what was shown is recorded as an impression."""
        from streamselect.core.database import ChannelDB
        from streamselect.core.title_years import year_label

        with self._db.session_scope() as session:
            weights = preference_engine.compute_weights(session, settings=settings)
            if weights.is_empty():
                return None
            recs = preference_engine.score_candidates(
                session, weights, limit=limit,
                **preference_engine.recommendation_scope(session, config),
                version_scorer=lambda ch: preference_engine.version_score(ch, config),
                diversify_people=True, settings=settings)
            years: dict[str, str] = {}
            if recs:
                ids = [sc.channel_id for sc in recs]
                preference_engine.record_impressions(session, ids)
                # Each title's one year, by CHANNEL id.
                for cid, first, last, running in (
                        session.query(ChannelDB.id, ChannelDB.detected_release_year,
                                      ChannelDB.detected_last_year,
                                      ChannelDB.detected_still_running)
                        .filter(ChannelDB.id.in_(ids), ChannelDB.detected_release_year.isnot(None))
                        .all()):
                    years[cid] = year_label(first, last, running)
            return recs, years
