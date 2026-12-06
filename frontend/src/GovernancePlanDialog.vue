<script setup lang="ts">
type PlanFile = { side: string; path: string }
type PlanAction = PlanFile
type Execution = {
  state: string
  count: number
  progress: unknown[]
  current?: { side: string; path: string }
  current_confirmed?: boolean
  error?: string
}

const props = defineProps<{
  open: boolean
  title: string
  busy: boolean
  plan: { actions: PlanAction[] } | null
  mode: string
  scope: string
  error: string
  execution: Execution | null
  stateLabel: (state: string) => string
  sideLabel: (side: string) => string
}>()
const emit = defineEmits<{
  'update:open': [value: boolean]
  close: []
  execute: []
}>()
const planLabels: Record<string, string> = {
  manual: '手动清理', dual: '双库洗版', single: '单库清理', governance: '双库治理',
}
const description = (mode: string) => mode === 'manual'
  ? '网盘文件进入 115 回收站，分享库清理本地 STRM。'
  : '按治理判定清理被淘汰的一侧。'
const validity = (mode: string) => mode === 'governance' ? '扫描计划 2 小时内有效。' : '其他计划 15 分钟内有效。'
const percentage = () => props.execution?.count
  ? Math.round(props.execution.progress.length * 100 / props.execution.count) : 0
</script>

<template>
  <el-dialog :model-value="open" :title="title" width="min(90%, 760px)"
    :close-on-click-modal="false" :close-on-press-escape="!busy || !!execution" :show-close="!busy || !!execution"
    @update:model-value="emit('update:open', $event)">
    <template v-if="!plan">
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <p v-else class="muted">正在核对库存、文件来源与规则，生成清理清单…</p>
    </template>
    <template v-else>
      <el-alert :title="`${planLabels[mode] || '清理'}${scope ? '（' + scope + '）' : ''}。${description(mode)}${validity(mode)}`"
        type="warning" :closable="false" />
      <p>共 {{ plan.actions.length }} 个文件</p>
      <el-table :data="plan.actions" max-height="350">
        <el-table-column label="库" width="100"><template #default="s">{{ sideLabel(s.row.side) }}</template></el-table-column>
        <el-table-column prop="path" label="文件路径" />
      </el-table>
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <div v-if="execution">
        <el-progress :percentage="percentage()"
          :status="execution.state === 'failed' || error ? 'exception' : execution.state === 'completed' ? 'success' : undefined" />
        <p>{{ error ? '待核实' : stateLabel(execution.state) }} · 已确认 {{ execution.progress.length }}/{{ execution.count }}
          <span v-if="execution.error"> · {{ execution.error }}</span></p>
        <p v-if="execution.current" class="file-path">
          {{ execution.current_confirmed ? '已核实' : '正在核对或等待核实' }} · {{ sideLabel(execution.current.side) }} · {{ execution.current.path }}
        </p>
        <p v-else-if="!error && execution.state === 'starting'" class="muted">等待后台执行。已有的整理或同步任务会先完成。</p>
      </div>
    </template>
    <template #footer>
      <el-button :disabled="busy && !execution" @click="emit('close')">关闭</el-button>
      <el-button v-if="plan" type="danger" :loading="busy" :disabled="!!execution" @click="emit('execute')">确认并执行</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.file-path { overflow-wrap: anywhere; }
</style>
