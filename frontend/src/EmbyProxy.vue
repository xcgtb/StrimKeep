<script setup lang="ts">
import PageHeader from './PageHeader.vue'
import WorkspaceSections from './WorkspaceSections.vue'
import { onMounted, ref, watch } from 'vue'
import { Connection, FolderOpened } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useRoute } from 'vue-router'
import EmbyMapping from './EmbyMapping.vue'
import EmbyProxyServers from './EmbyProxyServers.vue'
import LibraryCovers from './LibraryCovers.vue'
import SettingCard from './SettingCard.vue'

const props = defineProps<{ api: (path: string, method?: string, body?: unknown) => Promise<any> }>()
const route = useRoute()
const section = ref<'proxy' | 'covers'>('proxy')
const coversVisited = ref(false)
const connectionBusy = ref('')
const connectionError = ref('')
const connections = ref({ emby_url: '', emby_key: '' })
const savedUrl = ref('')
const mainKeyConfigured = ref(false)
const connectionRevision = ref(0)
const mappingRevision = ref(0)

function updateConnection(info: { emby_url: string; emby_key_configured: boolean }) {
  savedUrl.value = info.emby_url || ''
  mainKeyConfigured.value = info.emby_key_configured
  connections.value = { emby_url: savedUrl.value, emby_key: '' }
}

async function loadConnection() {
  connectionBusy.value = 'load'
  try { updateConnection(await props.api('/settings')) }
  catch (e) { connectionError.value = (e as Error).message }
  finally { connectionBusy.value = '' }
}

async function saveConnection() {
  connectionBusy.value = 'save'
  connectionError.value = ''
  try {
    const { emby_url, emby_key } = connections.value
    const response = await props.api('/settings', 'PUT', emby_key ? { emby_url, emby_key } : { emby_url })
    updateConnection(response)
    connectionRevision.value++
    ElMessage.success('主 Emby 连接已保存')
  } catch (e) { connectionError.value = (e as Error).message }
  finally { connectionBusy.value = '' }
}

async function checkConnection() {
  connectionBusy.value = 'test'
  connectionError.value = ''
  try {
    await props.api('/connections/emby/test', 'POST', connections.value)
    ElMessage.success('主 Emby 连接正常')
  } catch (e) { connectionError.value = (e as Error).message }
  finally { connectionBusy.value = '' }
}

onMounted(loadConnection)
watch(section, value => { if (value === 'covers') coversVisited.value = true })
</script>

<template>
  <PageHeader title="Emby 与播放" description="管理主 Emby 连接、播放反代、路径映射和媒体库封面。"/>
  <WorkspaceSections v-model="section" label="Emby 反代分区" :items="[
    {id:'proxy', label:'反代与连接'}, {id:'covers', label:'媒体库封面'},
  ]"/>
  <div v-show="section === 'proxy'">
  <EmbyProxyServers :api="api" :revision="connectionRevision + mappingRevision" />

  <SettingCard title="主 Emby 连接" description="供入库通知、库存读取和媒体库封面使用。" :summary="savedUrl || undefined" :icon="Connection">
    <el-alert v-if="connectionError" :title="connectionError" type="error" :closable="false" />
    <el-form label-position="top" :disabled="!!connectionBusy" @submit.prevent="saveConnection">
      <el-form-item label="Emby 服务地址"><el-input v-model="connections.emby_url" placeholder="http://192.0.2.10:8096" /></el-form-item>
      <el-form-item label="Emby API Key">
        <el-input v-model="connections.emby_key" type="password" autocomplete="new-password" show-password
          :placeholder="mainKeyConfigured ? '已保存，留空保留原值' : '填写 API Key'" />
      </el-form-item>
    </el-form>
    <div class="emby-actions">
      <el-button :loading="connectionBusy === 'test'" :disabled="!!connectionBusy && connectionBusy !== 'test'" @click="checkConnection">检查连接</el-button>
      <el-button type="primary" :loading="connectionBusy === 'save'" :disabled="!!connectionBusy && connectionBusy !== 'save'" @click="saveConnection">保存连接</el-button>
    </div>
  </SettingCard>

  <SettingCard title="默认路径映射" description="供主 Emby 和沿用默认映射的反代使用。" :icon="FolderOpened">
    <EmbyMapping :api="api" @saved="mappingRevision++" />
  </SettingCard>
  </div>


  <LibraryCovers v-if="coversVisited" v-show="section === 'covers'" :api="api" :connection-revision="connectionRevision" />
</template>

<style scoped>
.emby-actions{display:flex;gap:8px;justify-content:flex-end;flex-wrap:wrap;margin-top:12px}
.emby-actions :deep(.el-button){margin:0}
</style>
