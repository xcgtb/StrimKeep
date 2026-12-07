<script setup lang="ts">
import PageHeader from './PageHeader.vue'
import MediaSpotlight from './MediaSpotlight.vue'
import {computed,onDeactivated,onMounted,ref} from 'vue'
import {useRouter} from 'vue-router'
import {useVisiblePolling} from './pageActivity'
import {ElMessage,ElMessageBox} from 'element-plus'
import {Film, Refresh} from '@element-plus/icons-vue'
import type {Subscription as Row} from './api/types'
import {rowSubscriptionEndpoint as endpoint, subscriptionSettingsFor, subscriptionStateLabel as label} from './api/subscriptions'

const props=defineProps<{api:(path:string,method?:string,body?:unknown)=>Promise<any>}>()
const emit=defineEmits<{navigate:[page:string]}>()
const rows=ref<Row[]>([]),busy=ref(false),error=ref(''),filter=ref<'all'|'active'|'review'|'completed'>('all')
const season=(row:Row)=>row.media_type==='movie'?'电影':`S${String(row.season).padStart(2,'0')}`
function statusTone(row:Row) {
  if (row.state==='completed') return 'done'
  if (!row.enabled) return 'paused'
  return ['review','error'].includes(row.state) ? 'attention' : 'active'
}
const failedPosters = ref(new Set<string>())
const imageRevision = ref(0)
const poster = (row:Row) => `/api/v1/dashboard/tmdb-poster/${row.media_type}/${row.tmdb_id}`
function refresh() {
  failedPosters.value.clear()
  imageRevision.value++
  void load()
}
const visible=computed(()=>rows.value.filter(row=>filter.value==='all'
  || filter.value==='active'&&row.enabled&&row.state!=='completed'
  || filter.value==='review'&&['review','error'].includes(row.state)
  || filter.value==='completed'&&row.state==='completed'))
const spotlightKey = ref('')
const showcase = computed(() => visible.value.slice(0, 6))
const slide = computed(() => Math.max(0, showcase.value.findIndex(row => endpoint(row) === spotlightKey.value)))
const featured = computed(() => showcase.value[slide.value])
function step(offset:number) {
  const items = showcase.value
  if (items.length) spotlightKey.value = endpoint(items[(slide.value + offset + items.length) % items.length])
}
function progress(row:Row) {
  if (row.media_type === 'movie') return label(row)
  const missing = row.details.missing?.length || 0
  return missing ? `${label(row)} · 待补 ${missing} 集` : label(row)
}
const counts=computed(()=>({all:rows.value.length,active:rows.value.filter(r=>r.enabled&&r.state!=='completed').length,
  review:rows.value.filter(r=>['review','error'].includes(r.state)).length,
  completed:rows.value.filter(r=>r.state==='completed').length}))
const countFor=(id:string)=>Number((counts.value as Record<string,number>)[id]||0)
function setFilter(id:string){filter.value=id as typeof filter.value}
const fmt=(ts:number)=>ts?new Date(ts*1000).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}):'—'
const episodes=(values?:number[])=>values?.length?values.slice(0,12).map(n=>'E'+String(n).padStart(2,'0')).join('、')+(values.length>12?` 等 ${values.length} 集`:''):''
const router = useRouter()
const pending = ref(new Set<string>())
let request = 0
async function fetchRows(){
  const sequence = ++request
  const data = await props.api('/explore/subscriptions')
  if (sequence === request) rows.value = data.items || []
}
const scheduleOpen = ref(false), scheduleBusy = ref(false)
const schedule = ref({mode: 'interval', minutes: 30, cron: '0 3 * * *', timezone: 'Asia/Shanghai'})
async function openSchedule() {
  scheduleBusy.value = true
  try {
    const data = await props.api('/explore/subscriptions/schedule')
    schedule.value = {...schedule.value, ...(data.config || {})}
    scheduleOpen.value = true
  } catch (e) { error.value = (e as Error).message }
  finally { scheduleBusy.value = false }
}
async function saveSchedule() {
  scheduleBusy.value = true
  try {
    const data = await props.api('/explore/subscriptions/schedule', 'PUT', schedule.value)
    schedule.value = {...schedule.value, ...(data.config || {})}
    scheduleOpen.value = false
    ElMessage.success('检查计划已保存，已重新安排下次检查')
    await fetchRows()
  } catch (e) { error.value = (e as Error).message }
  finally { scheduleBusy.value = false }
}
async function load(){if(busy.value)return;busy.value=true;error.value='';try{await fetchRows()}catch(e){error.value=(e as Error).message}finally{busy.value=false}}
async function run(row:Row, fn:()=>Promise<void>){
  const key = endpoint(row)
  if (pending.value.has(key)) return
  pending.value.add(key)
  error.value = ''
  try { await fn() } catch(e) { error.value=(e as Error).message }
  finally { pending.value.delete(key) }
}
function retry(row:Row){void run(row, async()=>{await props.api(endpoint(row)+'/retry','POST');ElMessage.success('已安排重新检查');await fetchRows()})}
function toggle(row:Row){void run(row, async()=>{await props.api(endpoint(row),'PUT',{...subscriptionSettingsFor(row),enabled:!row.enabled});await fetchRows()})}
async function remove(row:Row){
  try{await ElMessageBox.confirm(`取消《${row.title}》${season(row)}的订阅？`,'取消订阅',{type:'warning',confirmButtonText:'取消订阅',cancelButtonText:'保留'})}catch{return}
  void run(row, async()=>{await props.api(endpoint(row),'DELETE');await fetchRows()})
}
const selectedKey = ref('')
const selected = computed(() => rows.value.find(row => endpoint(row) === selectedKey.value))
function edit(row:Row) {
  selectedKey.value = ''
  void router.push({name:'explore',query:{edit_subscription:[row.media_type,row.tmdb_id,row.season].join('/')}})
}
onDeactivated(() => { selectedKey.value = '' })
onMounted(load)
useVisiblePolling(load,15000)
</script>
<template>
<PageHeader title="追更订阅">
  <template #actions>
    <el-button :icon="Refresh" :loading="busy" @click="refresh">刷新</el-button>
    <el-button :loading="scheduleBusy" @click="openSchedule">检查计划</el-button>
    <el-button type="primary" @click="emit('navigate','explore')">添加订阅</el-button>
  </template>
</PageHeader>
<el-alert v-if="error" :title="error" type="error" show-icon class="global-error"/>
<MediaSpotlight v-if="featured" :key="imageRevision" :title="featured.title"
  :meta="featured.media_type==='tv' ? '剧集 · 第 '+featured.season+' 季' : '电影'"
  :detail="progress(featured)" :backdrop="featured.tmdb_id > 0 ? poster(featured)+'?art=backdrop' : undefined"
  :poster="featured.tmdb_id > 0 && !failedPosters.has(poster(featured)) ? poster(featured) : undefined"
  action="订阅详情" :index="slide" :count="showcase.length" @step="step" @open="selectedKey=endpoint(featured)"/>
<div class="shelf-header">
<h2>我的片单</h2>
<div class="subscription-tabs" role="group" aria-label="按订阅状态筛选">
  <button v-for="item in [{id:'all',label:'全部'},{id:'active',label:'追更中'},{id:'review',label:'待核查'},{id:'completed',label:'已入库'}]"
    :key="item.id" :aria-pressed="filter===item.id" @click="setFilter(item.id)">{{item.label}} <span>{{countFor(item.id)}}</span></button>
</div>
</div>
<el-empty v-if="!busy&&!visible.length&&!error" :description="rows.length?'当前筛选下没有订阅':'还没有订阅，去影视探索选择电影或剧集'">
  <el-button v-if="rows.length" @click="setFilter('all')">查看全部订阅</el-button>
</el-empty>
<div v-else class="subscription-grid" :aria-busy="busy">
  <article v-for="row in visible" :key="`${row.media_type}:${row.tmdb_id}:${row.season}`" class="subscription-card">
    <button type="button" class="subscription-poster" :aria-label="'查看《'+row.title+'》'+season(row)+'订阅详情'" @click="selectedKey=endpoint(row)">
      <img v-if="row.tmdb_id > 0 && !failedPosters.has(poster(row))" :src="poster(row)"
        alt="" width="240" height="360" loading="lazy" decoding="async" @error="failedPosters.add(poster(row))"/>
      <span v-else class="poster-fallback"><el-icon><Film/></el-icon><small>暂无海报</small></span>
      <span class="subscription-status" :data-tone="statusTone(row)">{{label(row)}}</span>
      <span class="poster-kind">{{row.media_type==='tv'?'剧集 · ':''}}{{season(row)}}</span>
    </button>
    <div class="shelf-caption">
      <h3>{{row.title}}</h3>
      <span>{{row.share_action==='share'?'分享 STRM':'转存到 115'}}</span>
    </div>
    <div class="shelf-actions">
      <button type="button" @click="selectedKey=endpoint(row)">查看详情</button>
      <button v-if="row.state!=='completed'" type="button" :disabled="pending.has(endpoint(row))" @click="toggle(row)">{{row.enabled?'暂停':'恢复'}}</button>
    </div>
  </article>
</div>
<el-drawer :model-value="!!selected" :title="selected?.title || '订阅详情'" size="min(100%, 460px)" destroy-on-close @close="selectedKey=''">
  <section v-if="selected" class="subscription-detail">
    <el-alert v-if="error" :title="error" type="error" :closable="false"/>
    <div class="detail-heading">
      <span class="subscription-status" :data-tone="statusTone(selected)">{{label(selected)}}</span>
      <span>{{season(selected)}} · {{selected.share_action==='share'?'分享 STRM':'转存到 115'}}</span>
    </div>
    <dl class="check-times">
      <div><dt>上次检查</dt><dd>{{fmt(selected.last_check)}}</dd></div>
      <div v-if="selected.enabled && selected.next_check"><dt>下次检查</dt><dd>{{fmt(selected.next_check)}}</dd></div>
    </dl>
    <p v-if="selected.message" class="hint">{{selected.message}}</p>
    <template v-if="selected.media_type==='tv'">
      <p v-if="selected.details.present?.length" class="hint">已入库 {{episodes(selected.details.present)}}</p>
      <p v-if="selected.details.missing?.length" class="hint">待补 {{episodes(selected.details.missing)}}</p>
      <p v-if="selected.details.submitted?.length" class="hint">已提交 {{episodes(selected.details.submitted)}}</p>
      <p v-if="selected.details.needs_review?.length" class="hint">待核查 {{episodes(selected.details.needs_review)}}</p>
    </template>
    <p v-if="selected.details.sources?.some(s=>s.error)" class="hint">搜索失败 {{selected.details.sources.filter(s=>s.error).map(s=>s.name).join('、')}}</p>
    <div class="subscription-actions">
      <el-button v-if="['review','error'].includes(selected.state)" size="small" type="warning" plain :disabled="pending.has(endpoint(selected))" @click="retry(selected)">重试</el-button>
      <el-button size="small" :disabled="pending.has(endpoint(selected)) || selected.state==='completed'" @click="toggle(selected)">{{selected.enabled?'暂停':'恢复'}}</el-button>
      <el-button size="small" :disabled="pending.has(endpoint(selected)) || selected.state==='completed'" @click="edit(selected)">编辑</el-button>
      <el-button size="small" text type="danger" :disabled="pending.has(endpoint(selected))" @click="remove(selected)">取消订阅</el-button>
    </div>
  </section>
</el-drawer>
<el-dialog v-model="scheduleOpen" title="订阅检查计划" width="min(520px, 94vw)" :close-on-click-modal="false">
  <el-form label-position="top" :disabled="scheduleBusy">
    <el-form-item label="检查方式">
      <el-radio-group v-model="schedule.mode">
        <el-radio-button value="interval">固定间隔</el-radio-button>
        <el-radio-button value="cron">Cron 定时</el-radio-button>
      </el-radio-group>
    </el-form-item>
    <el-form-item v-if="schedule.mode === 'interval'" label="检查间隔">
      <el-input-number v-model="schedule.minutes" :min="5" :max="10080" :step="5"/>
      <span class="hint">分钟（最短 5 分钟，最长 7 天）</span>
    </el-form-item>
    <template v-else>
      <el-form-item label="Cron 表达式（分 时 日 月 周）">
        <el-input v-model="schedule.cron" placeholder="0 3 * * *" maxlength="100"/>
      </el-form-item>
      <div class="button-row">
        <el-button size="small" @click="schedule.cron='0 3 * * *'">每天 03:00</el-button>
        <el-button size="small" @click="schedule.cron='0 0 * * *'">每天 00:00</el-button>
        <el-button size="small" @click="schedule.cron='0 */6 * * *'">每 6 小时</el-button>
      </div>
    </template>
    <el-form-item label="时区">
      <el-select v-model="schedule.timezone">
        <el-option label="北京时间 Asia/Shanghai" value="Asia/Shanghai"/>
        <el-option label="UTC" value="UTC"/>
      </el-select>
    </el-form-item>
    <p class="hint">保存后会重新安排所有启用订阅的下次检查时间。固定间隔只作用于常规检查；等待开播或已追齐的订阅仍使用较长的等待间隔，Cron 模式会统一安排所有检查。</p>
  </el-form>
  <template #footer>
    <el-button :disabled="scheduleBusy" @click="scheduleOpen=false">取消</el-button>
    <el-button type="primary" :loading="scheduleBusy" @click="saveSchedule">保存计划</el-button>
  </template>
</el-dialog>
</template>

<style scoped>
.shelf-header { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; margin: 26px 0 14px; }
.shelf-header h2 { margin: 0; font-size: 23px; letter-spacing: -.035em; }
.subscription-tabs { display: flex; gap: 3px; padding: 3px; border-radius: 24px; background: var(--surface-soft); }
.subscription-tabs button {
  display: inline-flex; align-items: center; justify-content: center; gap: 5px;
  padding: 0 12px; min-height: 35px; border: 0; border-radius: 22px;
  background: none; color: var(--muted); font: inherit; font-size: 14px;
}
.subscription-tabs button[aria-pressed="true"] { background: var(--text); color: var(--surface); font-weight: 650; }
.subscription-tabs button span { font-size: 11px; }
.subscription-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, clamp(185px, 16vw, 250px)), 1fr));
  gap: 24px 18px;
}
.subscription-card { min-width: 0; display: flex; flex-direction: column; }
.subscription-poster {
  position: relative; display: block; width: 100%; aspect-ratio: 2 / 3; overflow: hidden;
  padding: 0; border: 0; border-radius: 9px; background: var(--surface-soft);
  box-shadow: 0 3px 10px rgb(10 18 14 / 15%);
}
.subscription-poster::after {
  content: ''; position: absolute; inset: 55% 0 0;
  background: linear-gradient(transparent, rgb(7 12 10 / 73%)); pointer-events: none;
}
.subscription-poster img { display: block; width: 100%; height: 100%; object-fit: cover; }
.subscription-poster:focus-visible, .shelf-actions button:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
.poster-fallback {
  display: grid; place-content: center; justify-items: center; gap: 8px; height: 100%;
  background: linear-gradient(145deg, var(--surface-soft), var(--surface));
  color: var(--muted);
}
.poster-fallback .el-icon { font-size: 32px; }
.subscription-poster .subscription-status { position: absolute; left: 9px; top: 9px; }
.poster-kind { position: absolute; left: 12px; bottom: 10px; z-index: 1; color: #fff; font-size: 12px; }
.shelf-caption { padding: 12px 1px 8px; flex: 1; }
.shelf-caption h3 { margin: 0 0 4px; font-size: 17px; line-height: 1.4; color: var(--text); overflow-wrap: anywhere; }
.shelf-caption > span { font-size: 12px; color: var(--muted); }
.shelf-actions { display: flex; align-items: center; justify-content: space-between; border-top: 1px solid var(--line); }
.shelf-actions button { min-height: 38px; padding: 0 3px; font: inherit; font-size: 13px; border: 0; color: var(--text); background: none; }
.shelf-actions button:first-child { color: var(--accent); font-weight: 650; }
.shelf-actions button:disabled { opacity: .55; }
.subscription-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 9px;
  border-radius: 20px;
  background: var(--surface-soft);
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}
.subscription-status::before { content: ''; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }


.subscription-status[data-tone="active"] { color: var(--el-text-color-regular); background: var(--el-color-primary-light-9); }
.subscription-status[data-tone="paused"] { color: var(--el-text-color-regular); }
.subscription-status[data-tone="done"] { color: var(--done-ink); background: var(--done-bg); }
.subscription-status[data-tone="attention"] { color: var(--review-ink); background: var(--review-bg); }
.subscription-status { --done-ink: #205f47; --done-bg: #e6f5ed; --review-ink: #834611; --review-bg: #fff0d9; }
html.dark .subscription-status { --done-ink: #9ee4bf; --done-bg: #233c33; --review-ink: #f8ca88; --review-bg: #433423; }
.detail-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; color: var(--muted); font-size: 13px; }
.check-times { margin: 20px 0; padding: 14px 0; border-block: 1px solid var(--line); color: var(--muted); font-size: 13px; }
.check-times div { display: flex; gap: 12px; line-height: 1.9; }
.check-times dd { margin: 0; font-variant-numeric: tabular-nums; color: var(--text); }
.subscription-detail .hint { margin: 8px 0; color: var(--muted); font-size: 14px; line-height: 1.65; overflow-wrap: anywhere; }
.subscription-actions { display: flex; gap: 6px; flex-wrap: wrap; padding-top: 16px; }
.subscription-actions :deep(.el-button) { margin: 0; min-height: 42px; }
.subscription-actions :deep(.el-button--danger) { margin-inline-start: auto; }
@media (max-width: 600px) {
  .subscription-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px 12px; }
  .shelf-header { margin-top: 22px; }
  .shelf-header h2 { font-size: 21px; }
  .subscription-tabs { flex-basis: 100%; }
  .subscription-tabs button { flex: 1; gap: 4px; padding-inline: 1px; min-height: 44px; font-size: 13px; }
  .subscription-poster .subscription-status { top: 7px; left: 7px; }
  .shelf-caption h3 { font-size: 15px; }
  .shelf-actions button { min-height: 44px; }
}
</style>
