"""Candidate scoring for TMDB recognition.

This module owns the pure decision rules for evidence-backed year matching and
candidate ranking. Network access remains on the Organizer/TmdbClient instance,
so retries, caching and diagnostics keep their existing behaviour.
"""
from strimkeep.adapters.cloud_errors import CloudError
from strimkeep.domain.media import NeedsReview, choose_match, pick_best, scored_candidates, match_threshold, has_cjk


class RecognitionScorer:
    def __init__(self, engine):
        self.engine = engine

    async def year_ok(self, kind, candidate, hint):
        year = str(hint.get('year') or '')
        if not year:
            return True, 'no_year'
        first = str(candidate.get('first_air_date') or candidate.get('release_date') or '')[:4]
        if first and first == year:
            return True, 'first_air'
        known = bool(first)
        if kind != 'tv':
            return False, 'mismatch' if known else 'unknown'
        season, episode = int(hint.get('season') or 0), int(hint.get('episode') or 0)
        try:
            details = candidate if candidate.get('seasons') is not None else await self.engine.tmdb('tv/%s' % candidate['id'])
        except CloudError as exc:
            if self.engine.tmdb_missing_error(exc):
                return False, 'detail_not_found'
            raise
        for item in details.get('seasons') or []:
            air = str(item.get('air_date') or '')[:4]
            if air:
                known = True
            if int(item.get('season_number') or -1) == season and air == year:
                return True, 'season'
        if season and episode:
            try:
                data = await self.engine.tmdb('tv/%s/season/%s/episode/%s' % (candidate['id'], season, episode))
            except CloudError as exc:
                if self.engine.tmdb_missing_error(exc):
                    return False, 'episode_not_found'
                raise
            except Exception:
                data = {}
            air = str(data.get('air_date') or '')[:4]
            if air:
                known = True
            if air == year:
                return True, 'episode'
        return False, 'mismatch' if known else 'unknown'

    async def pick(self, kind, hint, results, attempts):
        if kind != 'tv':
            try:
                return choose_match(hint, results)
            except NeedsReview:
                best = pick_best(hint, results)
                return best['id'] if best else None
        threshold = match_threshold(hint)
        scored = scored_candidates(hint, results)
        pool = [(score, row) for score, row in scored if score >= threshold][:8]
        if not pool:
            attempts.append({'endpoint': 'pick', 'variant': 'score_below_threshold',
                             'threshold': threshold,
                             'top': ' | '.join('%s(%s):%0.2f' % (
                                 row.get('name') or row.get('title') or '',
                                 (row.get('first_air_date') or row.get('release_date') or '')[:4],
                                 score) for score, row in scored[:3])})
            return None
        want_year = bool(str(hint.get('year') or ''))
        ranked = []
        for score, candidate in pool:
            ok, evidence = await self.year_ok(kind, candidate, hint)
            attempts.append({'endpoint': 'tv/%s' % candidate.get('id'), 'variant': 'year_evidence',
                             'title': candidate.get('name') or candidate.get('title'),
                             'year': hint.get('year'), 'evidence': evidence,
                             'score': round(score, 3)})
            if want_year and not ok:
                continue
            rank = round(score * 100 + (65 if ok else 0) + float(candidate.get('popularity') or 0), 2)
            ranked.append((rank, 1 if has_cjk(candidate.get('name') or candidate.get('title')) else 0,
                           candidate))
        if not ranked:
            return None
        ranked.sort(key=lambda item: item[:2], reverse=True)
        return ranked[0][2]['id']
