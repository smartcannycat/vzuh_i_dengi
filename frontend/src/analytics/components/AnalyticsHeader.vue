<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import PillTabs, { type PillTabItem } from '../../ui/PillTabs.vue'
import { periodLabel } from '../presentation'
import type { AnalyticsSection } from '../useAnalytics'
import type { AnalyticsPeriod } from '../types'

const props = defineProps<{
  section: AnalyticsSection
  branchName: string
  period?: AnalyticsPeriod | null
  demo?: boolean
}>()
const emit = defineEmits<{
  period: [value: AnalyticsPeriod]
  navigate: [section: AnalyticsSection]
}>()
const sections = {
  overview: { tab: 'Точка в целом', title: 'Обзор точки' },
  sales: { tab: 'Продажи', title: 'Продажи точки' },
  analytics: { tab: 'По товарам', title: 'Аналитика по товарам' },
  recommendations: { tab: 'Рекомендации модели', title: 'Работа с рекомендациями' },
  reconciliation: { tab: 'Сверка по дням', title: 'Сверка филиала по торговым дням' },
}
const navItems: PillTabItem[] = (Object.keys(sections) as AnalyticsSection[]).map((key) => ({
  id: key,
  label: sections[key].tab,
}))
const activeSection = computed({
  get: () => props.section,
  set: (value: string) => emit('navigate', value as AnalyticsSection),
})

const from = ref('')
const to = ref('')
const error = ref('')
watch(
  () => [props.period?.from, props.period?.to] as const,
  ([start, end]) => {
    from.value = start ?? ''
    to.value = end ?? ''
    error.value = ''
  },
  { immediate: true },
)

function changePeriod(event: Event) {
  const input = event.target as HTMLInputElement
  if (input.name === 'start') from.value = input.value
  else to.value = input.value
  const valid = (date: string) => date.length === 10 && date >= '2020-01-01' && date <= '2099-12-31'
  if (!input.validity.valid || !valid(from.value) || !valid(to.value))
    error.value = 'Укажите обе даты.'
  else if (from.value > to.value) error.value = 'Дата начала должна быть не позже даты окончания.'
  else {
    error.value = ''
    emit('period', { from: from.value, to: to.value })
  }
}
</script>

<template>
  <header class="title-row">
    <div>
      <h1>{{ sections[section].title }}</h1>
      <p v-if="branchName || period" class="subtitle">
        {{ [branchName, period && periodLabel(period)].filter(Boolean).join(' · ') }}
      </p>
    </div>
    <div
      v-if="section !== 'reconciliation'"
      id="analytics-period-controls"
      class="analytics-period"
      role="group"
      aria-label="Период аналитики"
    >
      <label
        >Дата с<input
          type="date"
          name="start"
          :value="from"
          min="2020-01-01"
          max="2099-12-31"
          required
          :aria-invalid="!!error"
          aria-describedby="analytics-period-error"
          @change="changePeriod"
      /></label>
      <label
        >Дата по<input
          type="date"
          name="end"
          :value="to"
          min="2020-01-01"
          max="2099-12-31"
          required
          :aria-invalid="!!error"
          aria-describedby="analytics-period-error"
          @change="changePeriod"
      /></label>
      <small id="analytics-period-error" role="status">{{ error }}</small>
    </div>
  </header>
  <div class="analytics-nav-wrap">
    <PillTabs v-model="activeSection" :items="navItems" label="Разделы аналитики" mode="nav" />
  </div>
</template>
