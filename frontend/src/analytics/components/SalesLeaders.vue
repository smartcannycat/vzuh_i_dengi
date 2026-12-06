<script setup lang="ts">
import { computed } from 'vue'
import { money } from '../../orders/format'
import PillTabs, { type PillTabItem } from '../../ui/PillTabs.vue'
import { profit, units } from '../presentation'
import { salesBar, salesScale } from '../salesScale'
import type { AnalyticsOverview, LeaderMetric } from '../types'

const props = defineProps<{
  leaders: AnalyticsOverview['leaders']
  scope: string
  soldOnly?: boolean
}>()
const metric = defineModel<LeaderMetric>({ required: true })
defineEmits<{ product: [sku: string, name: string] }>()

const metricLabels: Record<LeaderMetric, string> = {
  sold: 'Шт.',
  revenue: '₽ Выручка',
  profit: '₽ Прибыль',
}

const availableMetrics = computed<LeaderMetric[]>(() => {
  if (props.soldOnly) return ['sold']
  const list: LeaderMetric[] = ['sold', 'revenue']
  if (props.leaders.profit.length > 0) list.push('profit')
  return list
})

const metricItems = computed<PillTabItem[]>(() =>
  availableMetrics.value.map((key) => ({ id: key, label: metricLabels[key], metric: key })),
)

const activeMetric = computed<LeaderMetric>({
  get: () => {
    if (props.soldOnly) return 'sold'
    if (availableMetrics.value.includes(metric.value)) return metric.value
    return availableMetrics.value.includes('revenue') ? 'revenue' : availableMetrics.value[0]
  },
  set: (value: string) => {
    metric.value = value as LeaderMetric
  },
})

const entries = computed(() => {
  switch (activeMetric.value) {
    case 'sold':
      return props.leaders.sold.map((row) => ({
        ...row,
        value: row.sold_units,
        label: units(row.sold_units),
      }))
    case 'revenue':
      return props.leaders.revenue.map((row) => ({
        ...row,
        value: Number(row.revenue_rub),
        label: money(row.revenue_rub),
      }))
    case 'profit':
      return props.leaders.profit.map((row) => ({
        ...row,
        value: Number(row.profit_rub),
        label: profit(row.profit_rub, row.profit_estimated),
      }))
  }
})
const scale = computed(() => salesScale(entries.value.map(({ value }) => value)))
const zero = computed(() => salesBar(scale.value, 0).offset + '%')

function bar(value: number) {
  const { offset, size } = salesBar(scale.value, value)
  return { insetInlineStart: offset + '%', width: size + '%' }
}
</script>

<template>
  <section class="panel chart-panel sales-leaders">
    <div class="panel-heading">
      <h2>Лидеры продаж</h2>
      <PillTabs
        v-if="!soldOnly"
        v-model="activeMetric"
        :items="metricItems"
        label="Сортировка"
        mode="group"
      />
    </div>
    <p v-if="activeMetric === 'profit' && scope" class="panel-desc">{{ scope }}</p>
    <div v-if="entries.length" class="rank-chart">
      <div v-for="entry in entries" :key="entry.sku">
        <div class="rank-label">
          <button
            type="button"
            aria-haspopup="dialog"
            @click="$emit('product', entry.sku, entry.name)"
          >
            {{ entry.name }}
          </button>
          <b>{{ entry.label }}</b>
        </div>
        <div class="track" aria-hidden="true">
          <i :style="bar(entry.value)"></i>
          <span
            v-if="scale.min < 0"
            class="rank-zero"
            :style="{ insetInlineStart: `calc(${zero} - 1px)` }"
          ></span>
        </div>
      </div>
    </div>
    <p v-else class="panel-desc">Нет данных для рейтинга</p>
  </section>
</template>

<style scoped>
.track {
  position: relative;
}
.track i,
.rank-zero {
  position: absolute;
  inset-block: 0;
}
.rank-zero {
  border-inline-start: 1px solid var(--ink);
}
</style>
