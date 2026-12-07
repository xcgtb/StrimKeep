<script setup lang="ts">
import type {SubscriptionSettings} from './api/types'
import {subscriptionSeasonLabel as seasonLabel} from './api/subscriptions'

type SeasonChoice = {number: number; name: string; air_date: string}
type Editor = {id: number; kind: 'movie' | 'tv'; title: string; seasons: SeasonChoice[]; edit: boolean}

defineProps<{editor: Editor; busy: boolean}>()
const settings = defineModel<SubscriptionSettings>('settings', {required: true})
const season = defineModel<number | undefined>('season')
const emit = defineEmits<{
  'season-change': []
  save: []
  'show-list': []
}>()
</script>

<template>
  <el-form v-loading="busy" label-position="top" class="subscription-editor">
    <el-form-item v-if="editor.kind === 'tv'" label="订阅季">
      <el-select v-if="!editor.edit" v-model="season" placeholder="选择季" @change="emit('season-change')">
        <el-option v-for="item in editor.seasons" :key="item.number" :value="item.number"
          :label="`${seasonLabel(item.number)} · ${item.name || '第 ' + item.number + ' 季'}`"/>
      </el-select>
      <span v-else>{{ seasonLabel(season || 1) }}</span>
    </el-form-item>
    <el-form-item label="115 分享入库方式">
      <el-radio-group v-model="settings.share_action">
        <el-radio value="share">生成分享 STRM</el-radio>
        <el-radio value="transfer">转存到 115</el-radio>
      </el-radio-group>
      <p class="hint">磁力和 ED2K 使用资源入库中已配置的离线目录。</p>
    </el-form-item>
    <el-form-item v-if="editor.kind === 'tv'">
      <el-checkbox v-model="settings.backfill">补齐已有集数之前的缺集</el-checkbox>
    </el-form-item>
    <el-form-item label="资源策略">
      <el-checkbox v-model="settings.auto_switch">已确认失效时尝试其他来源</el-checkbox>
      <el-select v-model="settings.minimum_resolution" aria-label="最低分辨率">
        <el-option :value="0" label="不限分辨率"/>
        <el-option v-for="quality in [720, 1080, 2160]" :key="quality" :value="quality"
          :label="quality + 'p 或更高'"/>
      </el-select>
      <el-select v-model="settings.preferred_sources" multiple filterable allow-create default-first-option
        aria-label="优先来源" placeholder="按顺序填写站点或频道名称"/>
    </el-form-item>
    <el-form-item label="TTD 上游来源">
      <el-select v-model="settings.ttd_sources" multiple clearable
        aria-label="TTD 上游来源" placeholder="不选则沿用默认 RE0">
        <el-option label="RE0" value="re0"/>
        <el-option label="观影" value="guanying"/>
        <el-option label="SeedHub" value="seedhub"/>
      </el-select>
      <p class="hint">只对 TTD 生效；勾选后只向这些上游搜索，追更和补齐都会使用该条件。</p>
    </el-form-item>
    <div class="subscription-actions">
      <el-button @click="emit('show-list')">订阅列表</el-button>
      <el-button type="primary" :disabled="editor.kind === 'tv' && !season" :loading="busy"
        @click="emit('save')">保存订阅</el-button>
    </div>
  </el-form>
</template>
