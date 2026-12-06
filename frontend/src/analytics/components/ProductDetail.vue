<script setup lang="ts">
import { computed } from 'vue'
import { money } from '../../orders/format'
import {
  coverageNote,
  formattedDate,
  periodLabel,
  reportNote,
  units,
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
const writeoffs = computed(() => {
  const { period, writeoff_coverage: coverage, writeoff_cost_rub: cost } = props.detail
  const written =
    props.detail.written_units === undefined
      ? (financials.value?.written_units ?? null)
      : props.detail.written_units
  const rows = []
  if (written !== null)
    rows.push({
      label: 'Списано',
      value: units(written),
      note: coverageNote(coverage?.written_units, period),
    })
  if (cost != null)
    rows.push({
      label: 'Стоимость списаний',
      value: money(cost, 2),
      note: coverageNote(coverage?.writeoff_cost_rub, period),
    })
  return rows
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
const deliveryFacts = computed(() => {
  const { delivery } = props.detail
  if (!delivery) return []
  const rows = [{ label: 'Заказано', value: units(delivery.ordered_units) }]
  if (delivery.written_units !== null)
    rows.push({ label: 'Списано', value: units(delivery.written_units) })
  if (delivery.sold_out !== null)
    rows.push({
      label: 'Наличие',
      value: delivery.sold_out ? 'Товар закончился до закрытия' : 'Товара хватило до закрытия',
    })
  return rows
})
</script>

<template>
  <template v-if="financials && financials.revenue_rub !== null">
    <AnalyticsNotice v-if="origin !== 'products'">{{
      reportNote(financials.covered_days, detail.period, detail.data_mode === 'demo')
    }}</AnalyticsNotice>
    <h3>Продажи</h3>
    <AnalyticsFacts
      :rows="[
        {
          label: 'Выручка',
          value: money(financials.revenue_rub, 2),
          note: coverageNote(financials.coverage?.revenue_rub, detail.period),
        },
      ]"
    />
  </template>
  <template v-if="writeoffs.length">
    <h3>Списания</h3>
    <AnalyticsFacts :rows="writeoffs" />
  </template>
  <section v-if="detail.history.covered_days">
    <h3>Продажи за {{ periodLabel(detail.period) }}, шт.</h3>
    <SalesChart :period="detail.period" :series="detail.history" caption="" />
    <p v-if="!financials && detail.data_mode === 'demo'" class="panel-desc">Демо-история</p>
  </section>
  <p v-else-if="financials?.revenue_rub == null" class="panel-desc">
    Нет данных о продажах за выбранный период.
  </p>
  <section v-if="detail.delivery">
    <h3>Поставка {{ formattedDate(detail.delivery.date, 'day') }}</h3>
    <AnalyticsFacts :rows="deliveryFacts" />
  </section>
  <ProductDeliveries
    v-if="hasDeliveries && getDeliveries"
    :key="detail.sku"
    :detail="detail"
    :read="getDeliveries"
  />
  <div v-if="origin !== 'products'" class="form-end">
    <button class="btn" type="button" @click="$emit('back')">К списку товаров</button>
  </div>
</template>
