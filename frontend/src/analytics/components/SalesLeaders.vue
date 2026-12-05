<script setup lang="ts">
import { computed } from 'vue'
import { money } from '../../orders/format'
import { profit, units } from '../presentation'
import type { AnalyticsOverview, LeaderMetric } from '../types'

const props = defineProps<{
  leaders: AnalyticsOverview['leaders']
  scope: string
  soldOnly?: boolean
}>()
const metric = defineModel<LeaderMetric>({ required: true })
defineEmits<{ product: [sku: string, name: string] }>()
const metrics = { sold: 'Шт.', revenue: '₽ Выручка', profit: '₽ Прибыль' }
const entries = computed(() => {
  switch (metric.value) {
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
const max = computed(() => entries.value[0]?.value ?? 0)
</script>

<template>
  <section class="panel chart-panel sales-leaders">
    <div class="panel-heading">
      <h2>Лидеры продаж</h2>
      <div v-if="!soldOnly" class="segment" role="group" aria-label="Сортировка">
        <button
          v-for="(label, key) in metrics"
          :key="key"
          type="button"
          :data-metric="key"
          :aria-pressed="metric === key"
          @click="metric = key"
        >
          {{ label }}
        </button>
      </div>
    </div>
    <p v-if="metric === 'profit' && scope" class="panel-desc">{{ scope }}</p>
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
          <i :style="{ width: (max > 0 ? Math.max(0, (100 * entry.value) / max) : 0) + '%' }"></i>
        </div>
      </div>
    </div>
    <p v-else class="panel-desc">Нет данных для рейтинга</p>
  </section>
</template>
