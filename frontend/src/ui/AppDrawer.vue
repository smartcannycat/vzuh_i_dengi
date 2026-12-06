<script setup lang="ts">
import { onBeforeUnmount, onDeactivated, onMounted, ref, useTemplateRef, watch } from 'vue'
import AppIcon from './AppIcon.vue'

const props = defineProps<{
  id: string
  title: string
  subtitle?: string
  busy?: boolean
  closeOnBackdrop?: boolean
  viewKey?: string
}>()
const emit = defineEmits<{ close: [] }>()

const dialog = useTemplateRef('dialog')
const heading = useTemplateRef('heading')
const body = useTemplateRef('body')
const stateClass = ref<'is-open' | 'is-closing' | ''>('')
let closeTimer: ReturnType<typeof setTimeout> | undefined
let lastFocused: HTMLElement | null = null

function requestClose() {
  if (props.busy || stateClass.value === 'is-closing') return
  const el = dialog.value
  if (!el) {
    emit('close')
    return
  }
  stateClass.value = 'is-closing'
  const ms =
    parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--panel-close-dur')) ||
    150
  clearTimeout(closeTimer)
  closeTimer = setTimeout(() => {
    stateClass.value = ''
    el.close?.()
    lastFocused?.focus({ preventScroll: true })
    emit('close')
  }, ms)
}

function clickBackdrop(event: MouseEvent) {
  const el = dialog.value
  if (!props.closeOnBackdrop || props.busy || !el || event.target !== el) return
  const bounds = el.getBoundingClientRect()
  if (
    event.clientX < bounds.left ||
    event.clientX > bounds.right ||
    event.clientY < bounds.top ||
    event.clientY > bounds.bottom
  ) {
    requestClose()
  }
}

onMounted(() => {
  lastFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null
  dialog.value?.showModal?.()
  requestAnimationFrame(() => {
    stateClass.value = 'is-open'
  })
  heading.value?.focus({ preventScroll: true })
})

watch(
  () => props.viewKey,
  () => {
    if (body.value) body.value.scrollTop = 0
    heading.value?.focus({ preventScroll: true })
  },
  { flush: 'post' },
)

onDeactivated(() => {
  clearTimeout(closeTimer)
  if (dialog.value?.open) {
    dialog.value.close()
    emit('close')
  }
})

onBeforeUnmount(() => {
  clearTimeout(closeTimer)
  dialog.value?.close?.()
})
</script>

<template>
  <dialog
    :id="id"
    ref="dialog"
    class="app-drawer t-drawer"
    :class="stateClass"
    :aria-labelledby="id + '-title'"
    @cancel.prevent="requestClose"
    @click="clickBackdrop"
  >
    <header class="drawer-head">
      <div class="drawer-titles">
        <h2 :id="id + '-title'" ref="heading" tabindex="-1">{{ title }}</h2>
        <p v-if="subtitle" class="muted drawer-subtitle">{{ subtitle }}</p>
      </div>
      <button
        type="button"
        class="icon-button"
        aria-label="Закрыть панель"
        :disabled="busy"
        @click="requestClose"
      >
        <AppIcon name="close" :size="17" />
      </button>
    </header>
    <div ref="body" class="drawer-body">
      <slot :close="requestClose" />
    </div>
    <footer v-if="$slots.actions" class="drawer-footer">
      <slot name="actions" :close="requestClose" />
    </footer>
  </dialog>
</template>

<style scoped>
.app-drawer {
  margin: 0 0 0 auto;
  inset: 0 0 0 auto;
  width: min(460px, calc(100vw - 24px));
  height: 100dvh;
  max-height: 100dvh;
  border-radius: var(--radius-lg) 0 0 var(--radius-lg);
  box-shadow: var(--shadow-material);
}
.drawer-head,
.drawer-footer {
  flex: none;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 20px 24px;
}
.drawer-head {
  border-bottom: 1px solid var(--line);
}
.drawer-titles {
  min-width: 0;
}
.drawer-titles h2 {
  font-size: 18px;
  line-height: 1.3;
}
.drawer-titles h2:focus {
  outline: none;
}
.drawer-subtitle {
  margin-top: 4px;
  font-size: 13px;
}
.drawer-body {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  padding: 20px 24px;
}
.drawer-footer {
  border-top: 1px solid var(--line);
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
}
@media (max-width: 600px) {
  .app-drawer {
    width: 100vw;
    border-radius: 0;
  }
}
</style>
