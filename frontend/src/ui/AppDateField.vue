<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, useId, useTemplateRef } from 'vue'
import AppIcon from './AppIcon.vue'

defineOptions({ inheritAttrs: false })
const props = defineProps<{
  label: string
  min?: string
  max?: string
  disabled?: boolean
}>()
const value = defineModel<string>({ required: true })
const id = useId()
const input = useTemplateRef('input')
const control = useTemplateRef('control')
const calendar = useTemplateRef('calendar')
const monthFormat = new Intl.DateTimeFormat('ru-RU', {
  month: 'long',
  year: 'numeric',
  timeZone: 'UTC',
})
const dayFormat = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'full', timeZone: 'UTC' })
const weekdays = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']

function todayKey() {
  const now = new Date()
  return [
    String(now.getFullYear()).padStart(4, '0'),
    String(now.getMonth() + 1).padStart(2, '0'),
    String(now.getDate()).padStart(2, '0'),
  ].join('-')
}

function toDate(day: string) {
  return new Date(day + 'T00:00:00Z')
}

function shift(day: string, days: number) {
  const date = toDate(day)
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

function inRange(day: string) {
  return day >= (props.min || '0001-01-01') && day <= (props.max || '9999-12-31')
}

function clamp(day: string) {
  if (props.min && day < props.min) return props.min
  if (props.max && day > props.max) return props.max
  return day
}

const today = ref(todayKey())
const focused = ref(today.value)
const month = computed(() => focused.value.slice(0, 7) + '-01')
const monthLabel = computed(() => monthFormat.format(toDate(month.value)))
const days = computed(() => {
  const first = toDate(month.value)
  const monthIndex = first.getUTCMonth()
  const offset = (first.getUTCDay() + 6) % 7
  return Array.from({ length: 42 }, (_, index) => {
    const date = new Date(first)
    date.setUTCDate(1 + index - offset)
    const currentMonth = date.getUTCMonth() === monthIndex
    const day = date.toISOString().slice(0, 10)
    return {
      day,
      number: date.getUTCDate(),
      currentMonth,
      label: currentMonth ? dayFormat.format(date) : '',
    }
  })
})

function adjacentMonth(direction: number) {
  const date = toDate(month.value)
  date.setUTCMonth(date.getUTCMonth() + direction)
  return date
}

const canGoBack = computed(() => month.value > (props.min || '0001-01-01').slice(0, 7) + '-01')
const canGoForward = computed(() => month.value < (props.max || '9999-12-31').slice(0, 7) + '-01')

function focusDay() {
  calendar.value?.querySelector<HTMLButtonElement>('[tabindex="0"]')?.focus()
}

function moveMonth(direction: number) {
  if (direction < 0 ? !canGoBack.value : !canGoForward.value) return
  const target = adjacentMonth(direction)
  const day = toDate(focused.value).getUTCDate()
  const last = adjacentMonth(direction + 1)
  last.setUTCDate(0)
  target.setUTCDate(Math.min(day, last.getUTCDate()))
  focused.value = clamp(target.toISOString().slice(0, 10))
  void nextTick(focusDay)
}

function moveDay(event: KeyboardEvent) {
  const offsets: Record<string, number> = {
    ArrowLeft: -1,
    ArrowRight: 1,
    ArrowUp: -7,
    ArrowDown: 7,
  }
  if (!Object.hasOwn(offsets, event.key)) return
  event.preventDefault()
  const next = shift(focused.value, offsets[event.key])
  if (!inRange(next)) return
  focused.value = next
  void nextTick(focusDay)
}

function pick(day: string) {
  if (!input.value || !inRange(day)) return
  input.value.value = day
  input.value.dispatchEvent(new Event('input', { bubbles: true }))
  input.value.dispatchEvent(new Event('change', { bubbles: true }))
  calendar.value?.hidePopover()
  input.value.focus()
}

function place() {
  if (!control.value || !calendar.value) return
  const anchor = control.value.getBoundingClientRect()
  const { offsetWidth: width, offsetHeight: height } = calendar.value
  const gap = 8
  const left = Math.max(gap, Math.min(anchor.left, window.innerWidth - width - gap))
  const top =
    anchor.bottom + height + 2 * gap <= window.innerHeight
      ? anchor.bottom + gap
      : Math.max(gap, anchor.top - height - gap)
  calendar.value.style.left = `${left}px`
  calendar.value.style.top = `${top}px`
}

function untrack() {
  window.removeEventListener('resize', place)
  window.removeEventListener('scroll', place, true)
}

function prepare(event: ToggleEvent) {
  if (event.newState !== 'open') return
  today.value = todayKey()
  focused.value = clamp(value.value || today.value)
}

async function toggle(event: ToggleEvent) {
  if (event.newState === 'closed') {
    untrack()
    return
  }
  await nextTick()
  if (!calendar.value?.matches(':popover-open')) return
  place()
  window.addEventListener('resize', place)
  window.addEventListener('scroll', place, true)
  focusDay()
}

onBeforeUnmount(untrack)
defineExpose({ focus: () => input.value?.focus() })
</script>

<template>
  <div class="date-field">
    <label :for="id">{{ label }}</label>
    <div ref="control" class="date-field-control">
      <input
        :id="id"
        ref="input"
        v-bind="$attrs"
        v-model="value"
        class="date-field-input"
        type="date"
        :min="min"
        :max="max"
        :disabled="disabled"
      />
      <button
        type="button"
        class="date-field-trigger"
        :popovertarget="id + '-calendar'"
        :disabled="disabled"
        :aria-label="'Календарь: ' + label"
      >
        <AppIcon name="calendar" />
      </button>
    </div>
    <div
      :id="id + '-calendar'"
      ref="calendar"
      class="date-calendar"
      popover="auto"
      role="dialog"
      :aria-label="'Выбор даты: ' + label"
      @beforetoggle="prepare"
      @toggle="toggle"
    >
      <div class="date-calendar-header">
        <button
          type="button"
          class="icon-button date-calendar-back"
          aria-label="Предыдущий месяц"
          :disabled="!canGoBack"
          @click="moveMonth(-1)"
        >
          <AppIcon name="chevron-right" />
        </button>
        <strong aria-live="polite">{{ monthLabel }}</strong>
        <button
          type="button"
          class="icon-button"
          aria-label="Следующий месяц"
          :disabled="!canGoForward"
          @click="moveMonth(1)"
        >
          <AppIcon name="chevron-right" />
        </button>
      </div>
      <div class="date-calendar-days" @keydown="moveDay">
        <span v-for="name in weekdays" :key="name" class="date-calendar-weekday">{{ name }}</span>
        <template v-for="(entry, index) in days" :key="index">
          <button
            v-if="entry.currentMonth"
            type="button"
            class="date-calendar-day"
            :aria-label="entry.label"
            :aria-pressed="entry.day === value"
            :aria-current="entry.day === today ? 'date' : undefined"
            :tabindex="entry.day === focused ? 0 : -1"
            :disabled="!inRange(entry.day)"
            @click="pick(entry.day)"
          >
            {{ entry.number }}
          </button>
          <span v-else></span>
        </template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.date-field {
  display: grid;
  min-width: 0;
  gap: 4px;
}
.date-field label {
  color: var(--muted);
  font-size: 13px;
}
.date-field-control {
  position: relative;
}
.date-field .date-field-input {
  width: 100%;
  min-height: 36px;
  border: 1px solid var(--control-edge);
  border-radius: 6px;
  padding: 6px 36px 6px 8px;
  color: var(--ink);
  background: var(--surface);
}
.date-field-input::-webkit-calendar-picker-indicator {
  display: none;
}
.date-field-trigger {
  position: absolute;
  inset-block: 4px;
  inset-inline-end: 4px;
  width: 28px;
  display: grid;
  place-items: center;
  border-radius: 4px;
  color: var(--muted);
}
.date-field-trigger:hover:enabled {
  background: var(--panel-tint);
  color: var(--ink);
}
.date-calendar {
  position: fixed;
  inset: auto;
  margin: 0;
  width: min(282px, calc(100vw - 16px));
  max-height: calc(100dvh - 16px);
  overflow: auto;
  padding: 10px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--surface);
  color: var(--ink);
  box-shadow: 0 8px 24px rgb(28 25 23 / 14%);
}
.date-calendar-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-bottom: 8px;
}
.date-calendar-header strong {
  font-size: 14px;
  font-weight: 600;
}
.date-calendar-back svg {
  transform: rotate(180deg);
}
.date-calendar-days {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 3px;
  text-align: center;
}
.date-calendar-weekday {
  padding-block: 4px;
  color: var(--muted);
  font-size: 12px;
}
.date-calendar-day {
  display: grid;
  place-items: center;
  height: 32px;
  border: 1px solid transparent;
  border-radius: 6px;
  font-size: 13px;
}
.date-calendar-day[aria-current='date'] {
  border-color: var(--control-edge);
}
.date-calendar-day:hover:enabled {
  background: var(--panel-tint);
}
.date-calendar-day[aria-pressed='true'] {
  background: var(--ink);
  color: var(--surface);
}
.date-calendar-day:disabled {
  opacity: 0.6;
}
</style>
