<script setup lang="ts">
import { computed } from 'vue'
import { money } from '../../orders/format'
import {
  formattedDate,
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
    { label: 'Выручка', value: money(info.revenue_rub, 2) },
    { label: 'Скидки', value: money(info.discount_rub, 2) },
  ]
  if (info.profit_rub !== null)
    rows.push({ label: 'Валовая прибыль', value: profit(info.profit_rub, info.profit_estimated) })
  return rows
})
</script>

<template>
  <template v-if="financials">
    <AnalyticsNotice v-if="origin !== 'products'">{{
      reportNote(financials.covered_days, detail.period, detail.data_mode === 'demo')
    }}</AnalyticsNotice>
    <h3>Продажи</h3>
    <AnalyticsFacts :rows="sales" />
    <h3>Списания</h3>
    <AnalyticsFacts
      :rows="[
        { label: 'Списано', value: units(financials.written_units) },
        { label: 'Из них порча', value: units(financials.spoiled_units) },
      ]"
    />
    <section v-if="detail.history.covered_days">
      <h3>Продажи за период, шт.</h3>
      <SalesChart :period="detail.period" :series="detail.history" />
    </section>
  </template>
  <template v-else>
    <h3>Продажи за {{ periodLabel(detail.period) }}, шт.</h3>
    <SalesChart :period="detail.period" :series="detail.history" />
    <p v-if="detail.data_mode === 'demo'" class="panel-desc">Демо-история</p>
  </template>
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
  </details>
  <AnalyticsFacts v-if="detail.sales_mix" :rows="salesMixFacts(detail.sales_mix)" />
  <AnalyticsFacts v-if="detail.availability" :rows="availabilityFacts(detail.availability)" />
  <AnalyticsFacts
    v-if="detail.written_units !== undefined && !financials"
    :rows="[
      { label: 'Списано', value: units(detail.written_units) },
      { label: 'Из них порча', value: units(detail.spoiled_units ?? null) },
    ]"
  />
  <AnalyticsFacts
    v-if="detail.writeoff_cost_rub !== undefined"
    :rows="[{ label: 'Стоимость списаний', value: money(detail.writeoff_cost_rub, 2) }]"
  />
  <section v-if="detail.fulfillment">
    <h3>Поставки за период</h3>
    <AnalyticsFacts :rows="fulfillmentFacts(detail.fulfillment)" />
    <ProductDeliveries
      v-if="getDeliveries"
      :key="detail.sku"
      :detail="detail"
      :read="getDeliveries"
    />
  </section>
  <section v-else-if="detail.delivery">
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
  <div v-if="origin !== 'products'" class="form-end">
    <button class="btn" type="button" @click="$emit('back')">К списку товаров</button>
  </div>
</template>
