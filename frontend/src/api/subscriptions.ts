import type {Subscription, SubscriptionSettings} from './types'

export const defaultSubscriptionSettings = (): SubscriptionSettings => ({
  share_action: 'share', backfill: false, enabled: true, auto_switch: true,
  minimum_resolution: 0, preferred_sources: [], ttd_sources: [],
})

export function subscriptionEndpoint(kind: 'movie' | 'tv', id: number, season = 0) {
  return kind === 'movie'
    ? `/explore/subscriptions/movie/${id}`
    : `/explore/subscriptions/${id}/${season}`
}

export const rowSubscriptionEndpoint = (row: Pick<Subscription, 'media_type' | 'tmdb_id' | 'season'>) =>
  subscriptionEndpoint(row.media_type, row.tmdb_id, row.season)

export function subscriptionSettingsFor(row: Subscription): SubscriptionSettings {
  return {
    share_action: row.share_action,
    backfill: Boolean(row.backfill),
    enabled: Boolean(row.enabled),
    auto_switch: row.auto_switch !== false,
    minimum_resolution: row.minimum_resolution || 0,
    preferred_sources: [...(row.preferred_sources || [])],
    ttd_sources: [...(row.ttd_sources || [])],
  }
}

export const subscriptionStates: Record<string, string> = {
  pending: '等待检查', waiting: '待开播', caught_up: '已追齐', searching: '等待资源',
  review: '待核查', submitted: '等待入库', error: '检查失败', completed: '已入库',
}

export function subscriptionStateLabel(row: Subscription) {
  if (row.state === 'completed') return '已入库'
  if (!row.enabled) return '已暂停'
  if (row.media_type === 'movie' && row.state === 'waiting') return '待上映'
  return subscriptionStates[row.state] || row.state
}

export const subscriptionSeasonLabel = (season: number) => `S${String(season).padStart(2, '0')}`
