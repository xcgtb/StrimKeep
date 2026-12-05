<script setup lang="ts" generic="T extends string">
import {onMounted, ref, watch} from 'vue'
defineProps<{ label: string; items: ReadonlyArray<{ id: T; label: string }> }>()
const selected = defineModel<T>({ required: true })
const navigation = ref<HTMLElement>()

function revealSelection() {
  const nav = navigation.value
  const button = nav?.querySelector<HTMLButtonElement>('[aria-pressed="true"]')
  if (!nav || !button || nav.scrollWidth <= nav.clientWidth) return
  const {left, right} = button.getBoundingClientRect()
  const bounds = nav.getBoundingClientRect()
  if (left < bounds.left) nav.scrollBy(left - bounds.left - 4, 0)
  else if (right > bounds.right) nav.scrollBy(right - bounds.right + 4, 0)
}

onMounted(revealSelection)
watch(selected, revealSelection, {flush: 'post'})
</script>

<template>
  <nav ref="navigation" class="workspace-sections" :aria-label="label">
    <button v-for="item in items" :key="item.id" type="button"
      :aria-pressed="selected === item.id" @click="selected = item.id">
      {{ item.label }}
    </button>
  </nav>
</template>

<style scoped>
.workspace-sections {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  width: fit-content;
  max-width: 100%;
  margin: 0 0 16px;
  padding: 4px;
  border: 1px solid var(--line);
  border-radius: 9px;
  background: var(--surface-soft);
}
.workspace-sections button {
  padding: 8px 15px;
  min-height: 38px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--muted);
  cursor: pointer;
  font-size: 13px;
  white-space: nowrap;
}
.workspace-sections button:hover { background: var(--surface-soft); color: var(--text); }
.workspace-sections button[aria-pressed="true"] {
  background: var(--surface);
  color: var(--accent);
  font-weight: 700;
  box-shadow: 0 1px 3px rgb(24 40 62 / 14%);
}
.workspace-sections button:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
@media (max-width: 600px) {
  .workspace-sections { width: 100%; box-sizing: border-box; flex-wrap: nowrap; overflow-x: auto; overscroll-behavior-x: contain; scrollbar-width: thin; }
  .workspace-sections button { flex: 1 0 auto; padding-inline: 12px; min-height: 44px; }
}
</style>
