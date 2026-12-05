<script setup lang="ts">
import { onMounted, watch } from 'vue'
import OrderModal from '../../orders/components/OrderModal.vue'
import '../analytics.css'

const props = withDefaults(
  defineProps<{ id?: string; title: string; viewKey?: string; searchFocus?: boolean }>(),
  { id: 'dialog' },
)
const emit = defineEmits<{ close: [] }>()

function focusContent() {
  const dialog = document.getElementById(props.id)
  if (!dialog) return
  const content = dialog.querySelector('.dialog-body')
  if (content) content.scrollTop = 0
  dialog
    .querySelector<HTMLElement>(props.searchFocus ? 'input[type="search"]' : '.icon-button')
    ?.focus({ preventScroll: true })
}
onMounted(focusContent)
watch(() => props.viewKey, focusContent, { flush: 'post' })

function clickBackdrop(event: MouseEvent) {
  const dialog = event.currentTarget as HTMLDialogElement
  if (dialog !== event.target) return
  const bounds = dialog.getBoundingClientRect()
  if (
    event.clientX < bounds.left ||
    event.clientX > bounds.right ||
    event.clientY < bounds.top ||
    event.clientY > bounds.bottom
  )
    emit('close')
}
</script>

<template>
  <OrderModal
    :id="id"
    class="analytics-modal"
    :title="title"
    @close="emit('close')"
    @click="clickBackdrop"
  >
    <template #close-icon>
      <svg
        aria-hidden="true"
        width="18"
        height="18"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="1.7"
        stroke-linecap="round"
        stroke-linejoin="round"
      >
        <path d="m5 5 14 14m0-14L5 19" />
      </svg>
    </template>
    <slot />
  </OrderModal>
</template>
