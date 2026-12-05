<script setup lang="ts">
import { onBeforeUnmount, onDeactivated, onMounted, useTemplateRef } from 'vue'
import OrderIcon from './OrderIcon.vue'

const props = defineProps<{
  id: string
  title: string
  subtitle?: string
  busy?: boolean
  hideClose?: boolean
}>()
const emit = defineEmits<{ close: [] }>()
const dialog = useTemplateRef('dialog')
const heading = useTemplateRef('heading')

onMounted(() => {
  dialog.value?.showModal()
  if (!props.hideClose) heading.value?.focus()
})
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
  >
    <div class="dialog-head">
      <div>
        <h2 :id="id + '-title'" ref="heading" tabindex="-1">{{ title }}</h2>
        <p v-if="subtitle" class="muted">{{ subtitle }}</p>
      </div>
      <button
        v-if="!hideClose"
        class="icon-button"
        type="button"
        aria-label="Закрыть"
        :disabled="busy"
        @click="emit('close')"
      >
        <slot name="close-icon"><OrderIcon name="close" :size="18" /></slot>
      </button>
    </div>
    <div class="dialog-body"><slot /></div>
    <div v-if="$slots.actions" class="dialog-footer"><slot name="actions" /></div>
  </dialog>
</template>
