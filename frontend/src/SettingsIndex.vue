<script setup lang="ts">
import {computed, ref} from 'vue'

const query = ref('')
const entries = [
  {title: '115 账号与网盘浏览', hint: '扫码、Cookie、空间和目录', path: '/account'},
  {title: '资源入库', hint: '转存、离线、落盘后整理', path: '/transfer'},
  {title: '影视整理', hint: '识别、命名、洗版和 STRM 输出', path: '/organize'},
  {title: 'STRM 同步', hint: '同步任务、失效清理、重建', path: '/sync'},
  {title: 'Emby 与播放', hint: '主 Emby、反代、路径映射', path: '/emby-proxy'},
  {title: '库存与治理', hint: '片库映射、缺集、双库清理', path: '/inventory'},
  {title: '追更订阅', hint: '订阅状态、暂停、重试', path: '/subscriptions'},
  {title: '频道监控', hint: 'Telegram 频道与关键词', path: '/channels'},
  {title: '通知设置', hint: 'Telegram、Webhook、消息分类', path: '/settings?section=telegram'},
  {title: '网络代理', hint: '115 与 Emby 请求代理', path: '/settings?section=network'},
  {title: 'API 与备份', hint: 'API Token、下载与恢复', path: '/settings?section=system'},
  {title: '外观与侧边栏', hint: '主题、背景、导航顺序', path: '/settings?section=appearance'},
]
const visible = computed(() => {
  const word = query.value.trim().toLocaleLowerCase()
  return word ? entries.filter(item => (item.title + item.hint + item.path).toLocaleLowerCase().includes(word)) : entries
})
</script>

<template>
  <section class="panel settings-index">
    <div class="settings-index-head">
      <div><h2>设置索引</h2><p>配置分散在对应业务页；搜索后直接跳转，不在本页重复维护同一份设置。</p></div>
      <el-input v-model="query" clearable placeholder="搜索账号、同步、Emby、库存、备份…" aria-label="搜索设置"/>
    </div>
    <div v-if="visible.length" class="settings-index-grid">
      <RouterLink v-for="item in visible" :key="item.path" :to="item.path" class="settings-index-item">
        <strong>{{ item.title }}</strong><span>{{ item.hint }}</span>
      </RouterLink>
    </div>
    <p v-else class="hint">没有匹配的设置入口。</p>
  </section>
</template>

<style scoped>
.settings-index{margin-bottom:14px}
.settings-index-head{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;flex-wrap:wrap}
.settings-index-head h2{margin:0;font-size:16px}.settings-index-head p{margin:5px 0 0;color:var(--muted);font-size:12px;line-height:1.6}
.settings-index-head :deep(.el-input){width:min(340px,100%)}
.settings-index-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:8px;margin-top:14px}
.settings-index-item{display:grid;gap:3px;padding:10px 12px;border:1px solid var(--line);border-radius:9px;text-decoration:none;color:inherit;background:var(--surface-soft)}
.settings-index-item:hover{border-color:var(--el-color-primary)}
.settings-index-item strong{font-size:13px}.settings-index-item span{font-size:12px;color:var(--muted)}
</style>
