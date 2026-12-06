<script setup lang="ts">
import { onClickOutside } from '@vueuse/core'
import { ref, useId, useTemplateRef } from 'vue'
import AppIcon from './AppIcon.vue'

defineProps<{
  label: string
  text: string
  inlineValue?: string
}>()

const open = ref(false)
const tipId = useId()
const wrap = useTemplateRef('wrap')

onClickOutside(wrap, () => {
  open.value = false
})
</script>

<template>
  <span
    ref="wrap"
    class="info-tip-wrap"
    @mouseenter="open = true"
    @mouseleave="open = false"
    @keydown.escape="open = false"
  >
    <button
      type="button"
      class="info-trigger"
      :aria-label="label"
      :aria-expanded="open"
      :aria-describedby="tipId"
      @click.stop="open = !open"
    >
      <AppIcon name="info" :size="14" />
      <span v-if="inlineValue" class="info-inline">{{ inlineValue }}</span>
    </button>
    <span :id="tipId" role="tooltip" class="t-tt info-bubble" :data-show="open ? 'true' : 'false'">
      {{ text }}
    </span>
  </span>
</template>

<style scoped>
.info-tip-wrap {
  position: relative;
  display: inline-flex;
  align-items: center;
}
.info-trigger {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 8px;
  border-radius: var(--radius-pill);
  font-size: 12px;
  font-weight: 500;
  color: var(--muted);
  transition:
    background-color var(--duration-quick) var(--ease-smooth-out),
    color var(--duration-quick) var(--ease-smooth-out);
}
.info-trigger:hover,
.info-trigger[aria-expanded='true'] {
  background: var(--surface-well);
  color: var(--ink);
}
.info-bubble {
  position: absolute;
  right: 0;
  top: calc(100% + 6px);
  z-index: var(--z-popover);
  width: max-content;
  max-width: 260px;
  font-size: 12px;
  line-height: 1.45;
  text-align: left;
}
</style>
