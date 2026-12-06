<script setup lang="ts">
import { onBeforeUnmount, onDeactivated, onMounted, ref, useTemplateRef, watch } from 'vue'
import AppIcon from './AppIcon.vue'

const props = defineProps<{
  id: string
  title: string
  subtitle?: string
  busy?: boolean
  hideClose?: boolean
  closeOnBackdrop?: boolean
  focus?: 'close' | 'search'
  viewKey?: string
}>()
const emit = defineEmits<{ close: [] }>()
const dialog = useTemplateRef('dialog')
const heading = useTemplateRef('heading')
const closeButton = useTemplateRef('closeButton')
const body = useTemplateRef('body')
const stateClass = ref<'is-open' | 'is-closing' | ''>('is-open')
let closeTimer: ReturnType<typeof setTimeout> | undefined

function focusContent() {
  if (props.hideClose) return
  const search =
    props.focus === 'search'
      ? body.value?.querySelector<HTMLInputElement>('input[type="search"]')
      : null
  const target = search ?? (props.focus ? closeButton.value : null) ?? heading.value
  target?.focus({ preventScroll: true })
}

function requestClose() {
  if (props.busy || stateClass.value === 'is-closing') return
  const el = dialog.value
  if (!el) {
    emit('close')
    return
  }
  stateClass.value = 'is-closing'
  const ms =
    parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--modal-close-dur')) ||
    150
  clearTimeout(closeTimer)
  closeTimer = setTimeout(() => {
    stateClass.value = ''
    el.close?.()
    emit('close')
  }, ms)
}

function clickBackdrop(event: MouseEvent) {
  const element = dialog.value
  if (!props.closeOnBackdrop || props.busy || !element || event.target !== element) return
  const bounds = element.getBoundingClientRect()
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
  dialog.value?.showModal?.()
  stateClass.value = 'is-open'
  focusContent()
})
watch(
  () => props.viewKey,
  () => {
    if (body.value) body.value.scrollTop = 0
    focusContent()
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
    class="t-modal"
    :class="stateClass"
    :aria-labelledby="id + '-title'"
    @cancel.prevent="requestClose"
    @click="clickBackdrop"
  >
    <div class="dialog-head">
      <div>
        <h2 :id="id + '-title'" ref="heading" tabindex="-1">{{ title }}</h2>
        <p v-if="subtitle" class="muted dialog-subtitle">{{ subtitle }}</p>
      </div>
      <button
        v-if="!hideClose"
        ref="closeButton"
        class="icon-button"
        type="button"
        aria-label="Закрыть"
        :disabled="busy"
        @click="requestClose"
      >
        <AppIcon name="close" :size="18" />
      </button>
    </div>
    <div ref="body" class="dialog-body"><slot /></div>
    <div v-if="$slots.actions" class="dialog-footer"><slot name="actions" /></div>
  </dialog>
</template>

<style scoped>
.dialog-head h2:focus {
  outline: none;
}
.dialog-subtitle {
  margin-top: 3px;
  font-size: 13px;
}
</style>
