export interface AuthSession {
  username: string
  csrf: string
}

export interface ConsoleAppearance {
  theme: string
  background_url?: string
  background_opacity?: number
  strm_container_path?: string
  emby_strm_path?: string
  [key: string]: unknown
}

export type TaskKind = 'organize' | 'transfer' | 'share_organize' | 'strm_sync' | 'archive_index' | string

export interface TaskEmbyDelivery {
  state: string
  message: string
  confirmed: number
  total: number
  attempts: number
}

export interface Task {
  id: number
  kind: TaskKind
  state: string
  stage?: string
  message?: string
  counts: Record<string, number>
  total: number
  can_retry_cleanup?: boolean
  unidentified?: number
  filtered?: number
  filtered_items?: number
  notify_state?: string
  scan_filter?: {
    scanned?: number
    excluded?: number
    attachments?: number
    formats?: Record<string, number>
    reasons?: Record<string, number>
  }
  sync_mode?: string
  emby?: TaskEmbyDelivery
}

export interface SubscriptionSettings {
  share_action: 'share' | 'transfer'
  backfill: boolean
  enabled: boolean
  auto_switch: boolean
  minimum_resolution: number
  preferred_sources: string[]
  ttd_sources: ('re0' | 'guanying' | 'seedhub')[]
}

export interface ResourceCandidate {
  key?: string
  link?: string
  link_type?: string
  title: string
  source_names?: string[]
  provider_label?: string
  remark?: string
  published_at?: string
  review_reason?: string
}

export interface SubscriptionSource {
  name: string
  error?: string
}

export interface SubscriptionDetails {
  present?: number[]
  missing?: number[]
  submitted?: number[]
  needs_review?: number[]
  candidates?: ResourceCandidate[]
  sources?: SubscriptionSource[]
}

export interface Subscription extends Omit<SubscriptionSettings, 'enabled' | 'backfill' | 'auto_switch'> {
  media_type: 'movie' | 'tv'
  tmdb_id: number
  season: number
  title: string
  state: string
  message: string
  enabled: number | boolean
  backfill: number | boolean
  auto_switch: number | boolean
  last_check: number
  next_check: number
  details: SubscriptionDetails
  attempts: {episode: number; job_id?: number; inbox_id?: number}[]
  rejected_attempts?: {episode: number; job_id?: number}[]
}
