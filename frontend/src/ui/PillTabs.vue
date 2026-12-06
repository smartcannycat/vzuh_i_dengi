<script setup lang="ts">
import { useResizeObserver } from '@vueuse/core'
import { nextTick, onMounted, ref, useTemplateRef, watch } from 'vue'

export interface PillTabItem {
  id: string
  label: string
  count?: number | string
  countId?: string
  metric?: string
}

const props = withDefaults(
  defineProps<{
    items: PillTabItem[]
    modelValue: string
    label: string
    mode?: 'tabs' | 'group' | 'nav'
  }>(),
  { mode: 'group' },
)
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const bar = useTemplateRef<HTMLElement>('bar')
const pill = useTemplateRef<HTMLElement>('pill')
const pillStyle = ref<{ transform: string; width: string; transition?: string }>({
  transform: 'translateX(0px)',
  width: '0px',
})

function updatePill(animate: boolean) {
  const root = bar.value
  const pillEl = pill.value
  if (!root || !pillEl) return
  const index = props.items.findIndex((item) => item.id === props.modelValue)
  const buttons = root.querySelectorAll<HTMLButtonElement>('.t-tab')
  const active = buttons[index >= 0 ? index : 0]
  if (!active) return

  if (!animate) {
    pillEl.style.transition = 'none'
    pillStyle.value = {
      transform: `translateX(${active.offsetLeft}px)`,
      width: `${active.offsetWidth}px`,
    }
    pillEl.style.transform = pillStyle.value.transform
    pillEl.style.width = pillStyle.value.width
    void pillEl.offsetWidth
    pillEl.style.transition = ''
  } else {
    pillStyle.value = {
      transform: `translateX(${active.offsetLeft}px)`,
      width: `${active.offsetWidth}px`,
    }
  }
}

onMounted(() => {
  void nextTick(() => updatePill(false))
})
useResizeObserver(bar, () => updatePill(false))

watch(
  () => [
    props.modelValue,
    props.items.map((item) => `${item.id}:${item.label}:${item.count ?? ''}`).join('|'),
  ],
  () => void nextTick(() => updatePill(true)),
)
</script>

<template>
  <component
    :is="mode === 'nav' ? 'nav' : 'div'"
    ref="bar"
    class="t-tabs"
    :role="mode === 'tabs' ? 'tablist' : mode === 'group' ? 'group' : undefined"
    :aria-label="label"
  >
    <span ref="pill" class="t-tabs-pill" :style="pillStyle" aria-hidden="true"></span>
    <button
      v-for="item in items"
      :key="item.id"
      type="button"
      class="t-tab"
      :data-nav="mode === 'nav' ? item.id : undefined"
      :data-metric="item.metric"
      :role="mode === 'tabs' ? 'tab' : undefined"
      :aria-selected="mode === 'tabs' ? modelValue === item.id : undefined"
      :aria-pressed="mode === 'group' ? modelValue === item.id : undefined"
      :aria-current="mode === 'nav' ? (modelValue === item.id ? 'page' : 'false') : undefined"
      :data-selected="modelValue === item.id ? 'true' : undefined"
      @click="emit('update:modelValue', item.id)"
    >
      <span>{{ item.label }}</span>
      <span v-if="item.count !== undefined" :id="item.countId" class="t-tab-count">
        {{ item.count }}
      </span>
    </button>
  </component>
</template>

<style scoped>
.t-tab[data-selected='true'] {
  color: var(--tabs-text-active);
}
.t-tab-count {
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 1;
  padding: 2px 6px;
  border-radius: var(--radius-pill);
  background: rgba(0, 0, 0, 0.06);
  color: var(--muted);
}
.t-tab[data-selected='true'] .t-tab-count {
  background: var(--surface-well);
  color: var(--ink);
}
</style>
