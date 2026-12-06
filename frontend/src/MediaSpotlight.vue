<script setup lang="ts">
import {computed, ref, watch} from 'vue'
import {ArrowLeft, ArrowRight} from '@element-plus/icons-vue'

const props = defineProps<{
  title: string
  meta: string
  detail?: string
  backdrop?: string
  poster?: string
  action: string
  index?: number
  count?: number
}>()
defineEmits<{open: []; step: [offset: number]}>()
const failedWide = ref(false)
const failedPoster = ref(false)
const wide = computed(() => !failedWide.value && props.backdrop)
const cover = computed(() => !failedPoster.value && props.poster)
const loadedArt = ref('')
const artwork = computed(() => wide.value || cover.value)
const ambientStyle = computed(() => artwork.value && artwork.value === loadedArt.value
  ? {backgroundImage: `url(${JSON.stringify(artwork.value)})`}
  : undefined)
watch(() => [props.backdrop, props.poster], () => {
  failedWide.value = false
  failedPoster.value = false
})
</script>

<template>
  <section class="spotlight" :class="{compact: !wide && !cover}" :aria-label="title">
    <div v-if="ambientStyle" class="ambient" :style="ambientStyle" aria-hidden="true" />
    <img v-if="wide" :key="wide" :src="wide" alt="" fetchpriority="high" class="scene"
      @load="loadedArt = wide || ''" @error="failedWide = true" />
    <img v-else-if="cover" :key="cover" :src="cover" alt="" class="cover"
      @load="loadedArt = cover || ''" @error="failedPoster = true" />
    <div class="spotlight-copy">
      <p class="spotlight-meta">{{ meta }}</p>
      <h2>{{ title }}</h2>
      <p v-if="detail" class="spotlight-detail">{{ detail }}</p>
      <button class="spotlight-action" type="button" @click="$emit('open')">{{ action }} <span aria-hidden="true">›</span></button>
    </div>
    <div v-if="count && count > 1" class="spotlight-switch" role="group" aria-label="切换展示作品">
      <button type="button" aria-label="上一部" @click="$emit('step', -1)"><el-icon><ArrowLeft/></el-icon></button>
      <span aria-live="polite">{{ (index ?? 0) + 1 }} / {{ count }}</span>
      <button type="button" aria-label="下一部" @click="$emit('step', 1)"><el-icon><ArrowRight/></el-icon></button>
    </div>
  </section>
</template>

<style scoped>
.spotlight {
  position: relative; isolation: isolate;
  display: flex; align-items: flex-end;
  min-height: clamp(290px, 27vw, 400px);
  border-radius: 18px; color: white;
}
.spotlight.compact { min-height: 175px; }
.spotlight::before {
  content: ''; position: absolute; inset: 0; z-index: -3; border-radius: inherit;
  background: radial-gradient(ellipse at 90% 0%, #47617d, #223046 72%);
}
.ambient {
  position: absolute; inset: 25% 0 -58px; z-index: -4; pointer-events: none;
  background-position: center; background-size: cover;
  filter: blur(30px) saturate(1.25);
  mask-image: radial-gradient(ellipse 72% 56% at 50% 53%, #000 40%, transparent 100%);
  opacity: var(--art-ambient-opacity, .22);
}
.scene, .cover { position: absolute; z-index: -2; }
.scene { inset: 0; width: 100%; height: 100%; object-fit: cover; object-position: center 35%; border-radius: inherit; }
.cover { right: 6%; top: 6%; height: 88%; max-width: 40%; object-fit: contain; border-radius: 8px; }
.spotlight::after {
  content: ''; position: absolute; inset: 0; z-index: -1; pointer-events: none; border-radius: inherit;
  background: linear-gradient(0deg, rgb(18 28 43 / 81%), transparent 65%),
              linear-gradient(90deg, rgb(18 28 43 / 68%), transparent 69%);
}
.spotlight-copy { padding: clamp(22px, 3vw, 42px); max-width: 76%; }
.spotlight-meta, .spotlight-detail { margin: 0; color: #f0f0f2; line-height: 1.5; }
.spotlight-meta { font-size: 13px; font-weight: 650; }
.spotlight-detail { font-size: 14px; }
.spotlight h2 { margin: 5px 0 7px; font-size: clamp(33px, 4vw, 58px); line-height: 1.1; letter-spacing: -.04em; color: white; overflow-wrap: anywhere; }
.spotlight-action { margin-top: 15px; min-height: 42px; padding-inline: 17px; border: 0; border-radius: 24px; background: white; color: #15161a; font: inherit; font-size: 14px; font-weight: 650; }
.spotlight-action span { margin-left: 6px; }
.spotlight-switch { position: absolute; right: 20px; bottom: 20px; display: flex; align-items: center; border: 1px solid #ffffff50; border-radius: 30px; background: rgb(23 35 53 / 76%); backdrop-filter: blur(12px); color: white; }
.spotlight-switch button { width: 44px; height: 44px; border: 0; border-radius: 50%; display: grid; place-items: center; background: transparent; color: inherit; }
.spotlight-switch span { font-size: 12px; font-variant-numeric: tabular-nums; }
.spotlight button:focus-visible { outline: 2px solid white; outline-offset: -3px; box-shadow: 0 0 0 2px #222; }
@media (max-width: 760px) {
  .spotlight { min-height: 278px; border-radius: 14px; }
  .ambient { filter: blur(21px) saturate(1.2); }
  .spotlight-copy { max-width: 100%; width: 100%; padding: 20px 16px; }
  .spotlight h2 { font-size: 33px; }
  .spotlight-action { min-height: 44px; }
  .spotlight-switch { right: 12px; bottom: 19px; }
  .spotlight:has(.spotlight-switch) .spotlight-action { max-width: calc(100% - 126px); }
  .scene { object-position: 57% center; }
}
</style>
