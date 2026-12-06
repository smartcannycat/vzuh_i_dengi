<script setup lang="ts">
import { computed } from 'vue'
import type { AnalyticsOverview } from '../types'
import { availabilityFacts, fulfillmentFacts, salesMixFacts, units } from '../presentation'
import { salesScale } from '../salesScale'
import { number } from '../../orders/format'
import AnalyticsFacts from './AnalyticsFacts.vue'
import SalesChart from './SalesChart.vue'

const props = defineProps<{ report: AnalyticsOverview; detailed?: boolean }>()
const scale = computed(() =>
  salesScale(
    [...props.report.actual.buckets, ...props.report.forecast.buckets].map(
      (bucket) => bucket.sold_units,
    ),
  ),
)
const mix = computed(() =>
  props.report.sales_mix ? salesMixFacts(props.report.sales_mix, props.report.period) : [],
)
const fulfillment = computed(() =>
  props.report.fulfillment ? fulfillmentFacts(props.report.fulfillment) : [],
)
const availability = computed(() => {
  const value = props.report.popular_availability
  return value && value.coverage !== 'none' ? availabilityFacts(value) : []
})
</script>

<template>
  <section class="panel chart-panel point-days">
    <h2>Продажи за период</h2>
    <p
      v-if="detailed && report.actual.covered_days && report.forecast.covered_days"
      class="panel-desc"
    >
      Общая шкала · от {{ number(scale.min, 1) }} до {{ units(scale.max, 1) }}
    </p>
    <template v-if="report.actual.covered_days">
      <p v-if="!detailed" class="panel-desc">
        {{ units(report.actual.total_units, 1) }} по дневной истории за вычетом возвратов{{
          report.data_mode === 'demo' ? ' · в том числе демоданные' : ''
        }}
      </p>
      <div class="sales-actual">
        <SalesChart
          :period="report.period"
          :series="report.actual"
          :shared-scale="detailed ? scale : undefined"
          :caption="detailed ? 'Факт по дневной истории за вычетом возвратов' : ''"
          :detailed="detailed"
        />
      </div>
    </template>
    <p v-else class="panel-desc">Нет дневных данных о продажах за выбранный период.</p>
    <p v-if="detailed && report.forecast_comparison?.comparable_days" class="panel-desc">
      Сопоставимых дней · {{ number(report.forecast_comparison.comparable_days) }} · Факт за вычетом
      возвратов {{ units(report.forecast_comparison.actual_units, 1) }} · Прогноз
      {{ units(report.forecast_comparison.forecast_units, 1) }}
    </p>
    <template v-if="report.forecast.covered_days">
      <p v-if="!detailed" class="panel-desc">
        Прогноз · {{ units(report.forecast.total_units, 1) }}
      </p>
      <div class="sales-forecast">
        <SalesChart
          :period="report.period"
          :series="report.forecast"
          :shared-scale="detailed ? scale : undefined"
          :caption="detailed ? 'Прогноз' : ''"
          :detailed="detailed"
        />
      </div>
    </template>
  </section>
  <section
    v-if="detailed && (mix.length || fulfillment.length || availability.length)"
    class="panel chart-panel point-days"
  >
    <h2>Продажи, поставки и наличие</h2>
    <AnalyticsFacts v-if="mix.length" :rows="mix" />
    <AnalyticsFacts v-if="fulfillment.length" :rows="fulfillment" />
    <div v-if="availability.length">
      <h3>Наличие ходовых товаров</h3>
      <AnalyticsFacts :rows="availability" />
    </div>
  </section>
</template>
