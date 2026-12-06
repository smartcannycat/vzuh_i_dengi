<script setup lang="ts">
import { ref, useTemplateRef, watch } from 'vue'
import AppIcon from './AppIcon.vue'

const props = defineProps<{
  inputId: string
  value: string
  inputLabel: string
  decreaseLabel: string
  increaseLabel: string
  disabled?: boolean
  canDecrease?: boolean
  invalid?: boolean
  edited?: boolean
  errorId?: string
}>()
const emit = defineEmits<{
  change: [value: string]
  nudge: [delta: number]
}>()

const root = useTemplateRef('root')
const shaking = ref(false)

watch(
  () => props.invalid,
  (next, prev) => {
    if (next && !prev) {
      shaking.value = false
      const el = root.value
      if (el) void el.offsetWidth
      shaking.value = true
    } else if (!next) {
      shaking.value = false
    }
  },
)
</script>

<template>
  <div
    ref="root"
    class="qty-stepper t-input"
    :class="{
      'is-edited': edited && !invalid,
      'is-error': invalid,
      'is-shaking': shaking,
      'is-disabled': disabled,
    }"
    :title="edited ? 'Изменено вручную' : undefined"
  >
    <button
      type="button"
      class="qty-btn"
      :aria-label="decreaseLabel"
      :disabled="disabled || !canDecrease"
      @click="emit('nudge', -1)"
    >
      <AppIcon name="minus" :size="12" />
    </button>
    <input
      :id="inputId"
      type="text"
      inputmode="numeric"
      autocomplete="off"
      :aria-label="inputLabel"
      :value="value"
      :disabled="disabled"
      :aria-invalid="invalid"
      :aria-describedby="invalid ? errorId : undefined"
      @input="emit('change', ($event.target as HTMLInputElement).value)"
    />
    <button
      type="button"
      class="qty-btn"
      :aria-label="increaseLabel"
      :disabled="disabled"
      @click="emit('nudge', 1)"
    >
      <AppIcon name="plus" :size="12" />
    </button>
  </div>
</template>

<style scoped>
.qty-stepper {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  height: 34px;
  border-radius: var(--radius-pill);
  background: var(--surface-well);
  box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.05);
}
.qty-stepper.is-edited {
  background: var(--accent-tint);
  box-shadow: inset 0 0 0 1px rgba(21, 128, 61, 0.25);
}
.qty-stepper.is-edited::after {
  content: '';
  position: absolute;
  top: 2px;
  right: 2px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--accent);
  pointer-events: none;
}
.qty-stepper.is-error {
  box-shadow: inset 0 0 0 1.5px var(--critical);
}
.qty-stepper:focus-within {
  outline: 2px solid var(--focus);
  outline-offset: 2px;
}
.qty-btn {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  flex: none;
  background: var(--surface);
  color: var(--ink);
  box-shadow:
    0 1px 2px rgba(0, 0, 0, 0.08),
    inset 0 0 0 1px rgba(0, 0, 0, 0.04);
  transition:
    background-color var(--duration-quick) var(--ease-smooth-out),
    transform 120ms var(--ease-smooth-out),
    color var(--duration-quick) var(--ease-smooth-out);
}
.qty-btn:hover:enabled {
  background: #ffffff;
}
.qty-btn:active:enabled {
  transform: scale(0.94);
  background: var(--surface-stage);
}
.qty-btn:disabled {
  background: rgba(255, 255, 255, 0.55);
  color: var(--ink-faint);
  box-shadow: none;
}
.qty-btn:focus-visible {
  outline: none;
  box-shadow: inset 0 0 0 1.5px var(--focus);
}
.qty-stepper input {
  appearance: textfield;
  -moz-appearance: textfield;
  width: 30px;
  min-width: 0;
  height: 100%;
  border: 0;
  padding: 0;
  text-align: center;
  background: transparent;
  font-family: var(--font-mono);
  font-size: 13px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  color: var(--ink);
}
.qty-stepper input:focus-visible {
  outline: none;
}
.qty-stepper input::-webkit-inner-spin-button {
  appearance: none;
}
</style>
