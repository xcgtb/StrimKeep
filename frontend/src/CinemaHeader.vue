<script setup lang="ts">
import booth from './assets/projection-booth.webp'
import auditorium from './assets/screening-room.webp'

defineProps<{ title: string; scene: 'booth' | 'auditorium' }>()
</script>

<template>
  <header class="cinema-header">
    <img class="cinema-art" :src="scene === 'booth' ? booth : auditorium" alt="" fetchpriority="high" />
    <div class="cinema-copy">
      <h1>{{ title }}</h1>
      <div v-if="$slots.default" class="cinema-caption"><slot /></div>
      <div class="cinema-actions"><slot name="actions" /></div>
    </div>
  </header>
</template>

<style scoped>
.cinema-header {
  isolation: isolate;
  position: relative;
  display: flex;
  align-items: flex-end;
  min-height: clamp(220px, 19vw, 290px);
  overflow: hidden;
  background: #14211b;
  color: #fff8eb;
  border-radius: 16px;
}
.cinema-art, .cinema-header::after { position: absolute; inset: 0; width: 100%; height: 100%; }
.cinema-art { z-index: -2; object-fit: cover; object-position: 65% 50%; }
.cinema-header::after {
  content: ''; z-index: -1;
  background: linear-gradient(90deg, rgb(6 17 14 / 80%), rgb(6 17 14 / 35%) 42%, transparent 75%);
}
.cinema-copy { padding: clamp(24px, 3.4vw, 50px); max-width: 75%; }
.cinema-copy h1 {
  margin: 0;
  color: inherit;
  font: 700 clamp(38px, 4.3vw, 67px)/1.15 var(--cinema-serif);
  letter-spacing: .035em;
}
.cinema-caption { margin-top: 9px; font-size: 14px; line-height: 1.55; color: #ece8de; overflow-wrap: anywhere; }
.cinema-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 20px; }
.cinema-actions :deep(.el-button) {
  min-height: 38px; margin: 0; padding-inline: 15px; border-radius: 7px;
  --el-button-bg-color: #192a23; --el-button-border-color: #77847a; --el-button-text-color: #f8f4e8;
  --el-button-hover-bg-color: #34463b; --el-button-hover-text-color: white; --el-button-hover-border-color: #aab4a9;
}
.cinema-actions :deep(.el-button--primary) {
  --el-button-bg-color: #f1d8aa; --el-button-border-color: #f1d8aa; --el-button-text-color: #302315;
  --el-button-hover-bg-color: #ffebc7; --el-button-hover-text-color: #302315; --el-button-hover-border-color: #ffebc7;
}
@media (max-width: 760px) {
  .cinema-header { min-height: 196px; border-radius: 12px; }
  .cinema-art { object-position: 71% center; }
  .cinema-header::after { background: linear-gradient(90deg, rgb(6 17 14 / 87%), rgb(6 17 14 / 54%) 47%, transparent 95%); }
  .cinema-copy { max-width: 90%; padding: 20px 17px; }
  .cinema-copy h1 { font-size: 37px; }
  .cinema-caption { font-size: 13px; }
  .cinema-actions { margin-top: 14px; }
  .cinema-actions :deep(.el-button) { min-height: 44px; }
}
</style>
