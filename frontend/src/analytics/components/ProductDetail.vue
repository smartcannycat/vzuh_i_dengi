<script setup lang="ts">
import { computed } from 'vue'
import { money } from '../../orders/format'
import {
  formattedDate,
  coverageNote,
  periodLabel,
  periodDays,
  profit,
  reportNote,
  units,
  availabilityFacts,
  fulfillmentFacts,
  salesMixFacts,
  type ProductOrigin,
} from '../presentation'
import type { AnalyticsApi, AnalyticsProductDetail } from '../types'
import AnalyticsFacts from './AnalyticsFacts.vue'
import AnalyticsNotice from './AnalyticsNotice.vue'
import SalesChart from './SalesChart.vue'
import ProductDeliveries from './ProductDeliveries.vue'

const props = defineProps<{
  detail: AnalyticsProductDetail
  origin: ProductOrigin
  getDeliveries?: AnalyticsApi['getDeliveries']
}>()
defineEmits<{ back: [] }>()
const financials = computed(() => props.detail.financials)
const sales = computed(() => {
  const info = financials.value
  if (!info) return []
  const rows = [
    {
      label: 'Выручка',
      value: money(info.revenue_rub, 2),
      note:
        info.revenue_rub === null
          ? ''
          : coverageNote(info.coverage?.revenue_rub, props.detail.period),
    },
    {
      label: 'Скидки',
      value: money(info.discount_rub, 2),
      note:
        info.discount_rub === null
          ? ''
          : coverageNote(info.coverage?.discount_rub, props.detail.period),
    },
  ]
  if (info.profit_rub !== null)
    rows.push({
      label: 'Валовая прибыль',
      value: profit(info.profit_rub, info.profit_estimated),
      note: coverageNote(info.coverage?.profit_rub, props.detail.period),
    })
  return rows
})
const writeoffs = computed(() => {
  const { period, writeoff_coverage: coverage, writeoff_cost_rub: cost } = props.detail
  const written =
    props.detail.written_units === undefined
      ? (financials.value?.written_units ?? null)
      : props.detail.written_units
  const spoiled =
    props.detail.spoiled_units === undefined
      ? (financials.value?.spoiled_units ?? null)
      : props.detail.spoiled_units
  if (!financials.value && written === null && spoiled === null && cost == null) return []
  return [
    {
      label: 'Списано',
      value: units(written),
      note: written === null ? '' : coverageNote(coverage?.written_units, period),
    },
    {
      label: 'Из них порча',
      value: units(spoiled),
      note: spoiled === null ? '' : coverageNote(coverage?.spoiled_units, period),
    },
  ]
})
const hasDeliveries = computed(() => {
  const { delivery, fulfillment } = props.detail
  return (
    !!delivery ||
    (!!fulfillment &&
      [fulfillment.ordered, fulfillment.shipped, fulfillment.received].some(
        ({ units }) => units !== null && units > 0,
      ))
  )
})
const availability = computed(() => {
  const value = props.detail.availability
  return value?.coverage !== 'none' ? value : undefined
})
</script>

<template>
  <template v-if="financials">
    <AnalyticsNotice v-if="origin !== 'products'">{{
      reportNote(financials.covered_days, detail.period, detail.data_mode === 'demo')
    }}</AnalyticsNotice>
    <h3>Продажи</h3>
    <AnalyticsFacts :rows="sales" />
  </template>
  <template v-if="writeoffs.length">
    <h3>Списания</h3>
    <AnalyticsFacts :rows="writeoffs" />
  </template>
  <section v-if="detail.history.covered_days">
    <h3>
      {{ financials ? 'Продажи по дням, шт.' : `Продажи за ${periodLabel(detail.period)}, шт.` }}
    </h3>
    <SalesChart :period="detail.period" :series="detail.history" caption="" />
    <p v-if="!financials && detail.data_mode === 'demo'" class="panel-desc">Демо-история</p>
  </section>
  <p v-else-if="!financials" class="panel-desc">Нет данных о продажах за выбранный период.</p>
  <details v-if="detail.daily_sales?.length">
    <summary>Продажи по дням</summary>
    <AnalyticsFacts
      :rows="
        detail.daily_sales.map((day) => ({
          label: formattedDate(day.date, 'numeric'),
          value: units(day.sold_units, 1) + (day.coverage === 'partial' ? ' · частично' : ''),
        }))
      "
    />
    <p v-if="detail.daily_sales.length < periodDays(detail.period)" class="panel-desc">
      По остальным датам нет наблюдений.
    </p>
    <AnalyticsFacts
      v-if="detail.sales_mix"
      :rows="salesMixFacts(detail.sales_mix, detail.period)"
    />
  </details>
  <section v-if="detail.delivery">
    <h3>Поставка {{ formattedDate(detail.delivery.date, 'day') }}</h3>
    <AnalyticsFacts
      :rows="[
        { label: 'Заказано', value: units(detail.delivery.ordered_units) },
        { label: 'Списано', value: units(detail.delivery.written_units) },
        {
          label: 'Наличие',
          value:
            detail.delivery.sold_out === null
              ? 'Нет данных'
              : detail.delivery.sold_out
                ? 'Товар закончился до закрытия'
                : 'Товара хватило до закрытия',
        },
      ]"
    />
  </section>
  <details
    v-if="
      detail.writeoff_cost_rub != null ||
      availability ||
      (hasDeliveries && (detail.fulfillment || getDeliveries))
    "
  >
    <summary>Сверка за период</summary>
    <AnalyticsFacts
      v-if="detail.writeoff_cost_rub != null"
      :rows="[
        {
          label: 'Стоимость списаний',
          value: money(detail.writeoff_cost_rub, 2),
          note: coverageNote(detail.writeoff_coverage?.writeoff_cost_rub, detail.period),
        },
      ]"
    />
    <AnalyticsFacts v-if="availability" :rows="availabilityFacts(availability)" />
    <AnalyticsFacts
      v-if="hasDeliveries && detail.fulfillment"
      :rows="fulfillmentFacts(detail.fulfillment)"
    />
    <ProductDeliveries
      v-if="hasDeliveries && getDeliveries"
      :key="detail.sku"
      :detail="detail"
      :read="getDeliveries"
    />
  </details>
  <div v-if="origin !== 'products'" class="form-end">
    <button class="btn" type="button" @click="$emit('back')">К списку товаров</button>
  </div>
</template>
