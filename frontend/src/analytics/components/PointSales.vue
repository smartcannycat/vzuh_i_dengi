<script setup lang="ts">
import { computed } from 'vue'
import type { AnalyticsOverview } from '../types'
import {
  availabilityFacts,
  formattedDate,
  fulfillmentFacts,
  salesMixFacts,
  units,
} from '../presentation'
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
const showMix = computed(() => {
  const { sales_mix: mix } = props.report
  return !!mix && Object.values(mix).some((value) => typeof value === 'number')
})
const showFulfillment = computed(() => {
  const { fulfillment } = props.report
  return (
    !!fulfillment &&
    [fulfillment.ordered, fulfillment.shipped, fulfillment.received].some(
      ({ units }) => units !== null,
    )
  )
})
const availability = computed(() => {
  const value = props.report.popular_availability
  return value?.coverage !== 'none' ? value : undefined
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
      <details v-if="detailed && report.daily_actual?.length">
        <summary>Фактические продажи по дням</summary>
        <ul>
          <li v-for="day in report.daily_actual" :key="day.date">
            {{ formattedDate(day.date, 'numeric') }} · {{ units(day.sold_units, 1)
            }}{{ day.coverage === 'partial' ? ' · частично' : '' }}
          </li>
        </ul>
      </details>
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
      <details v-if="detailed && report.forecast_sources?.length">
        <summary>Сохранённые прогнозы</summary>
        <ul>
          <li v-for="entry in report.forecast_sources" :key="entry.date">
            {{ formattedDate(entry.date, 'numeric') }} · {{ units(entry.sold_units, 1) }} ·
            опубликован
            <time :datetime="entry.issued_at">{{
              new Date(entry.issued_at).toLocaleString('ru-RU', { timeZone: report.timezone })
            }}</time>
          </li>
        </ul>
      </details>
    </template>
  </section>
  <section
    v-if="detailed && (showMix || showFulfillment || availability)"
    class="panel chart-panel point-days"
  >
    <h2>Продажи, поставки и наличие</h2>
    <AnalyticsFacts
      v-if="showMix && report.sales_mix"
      :rows="salesMixFacts(report.sales_mix, report.period)"
    />
    <AnalyticsFacts
      v-if="showFulfillment && report.fulfillment"
      :rows="fulfillmentFacts(report.fulfillment)"
    />
    <div v-if="availability">
      <h3>Наличие ходовых товаров</h3>
      <AnalyticsFacts :rows="availabilityFacts(availability)" />
    </div>
  </section>
</template>
