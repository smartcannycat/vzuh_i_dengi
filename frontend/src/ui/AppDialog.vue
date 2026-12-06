<script setup lang="ts">
import { onBeforeUnmount, onDeactivated, onMounted, useTemplateRef, watch } from 'vue'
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

function focusContent() {
  if (props.hideClose) return
  const search =
    props.focus === 'search'
      ? body.value?.querySelector<HTMLInputElement>('input[type="search"]')
      : null
  const target = search ?? (props.focus ? closeButton.value : null) ?? heading.value
  target?.focus({ preventScroll: true })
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
  )
    emit('close')
}

onMounted(() => {
  dialog.value?.showModal()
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
  if (dialog.value?.open) {
    dialog.value.close()
    emit('close')
  }
})
onBeforeUnmount(() => dialog.value?.close())
</script>

<template>
  <dialog
    :id="id"
    ref="dialog"
    :aria-labelledby="id + '-title'"
    @cancel.prevent="!busy && emit('close')"
    @click="clickBackdrop"
  >
    <div class="dialog-head">
      <div>
        <h2 :id="id + '-title'" ref="heading" tabindex="-1">{{ title }}</h2>
        <p v-if="subtitle" class="muted">{{ subtitle }}</p>
      </div>
      <button
        v-if="!hideClose"
        ref="closeButton"
        class="icon-button"
        type="button"
        aria-label="Закрыть"
        :disabled="busy"
        @click="emit('close')"
      >
        <AppIcon name="close" :size="18" />
      </button>
    </div>
    <div ref="body" class="dialog-body"><slot /></div>
    <div v-if="$slots.actions" class="dialog-footer"><slot name="actions" /></div>
  </dialog>
</template>
