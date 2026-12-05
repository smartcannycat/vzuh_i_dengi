<script setup lang="ts">
import { computed } from 'vue'
import { money } from '../../orders/format'
import {
  formattedDate,
  periodLabel,
  profit,
  reportNote,
  units,
  type ProductOrigin,
} from '../presentation'
import type { AnalyticsProductDetail } from '../types'
import AnalyticsFacts from './AnalyticsFacts.vue'
import AnalyticsNotice from './AnalyticsNotice.vue'
import SalesChart from './SalesChart.vue'

const props = defineProps<{ detail: AnalyticsProductDetail; origin: ProductOrigin }>()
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
      <h3>Продажи по дням, шт.</h3>
      <SalesChart :period="detail.period" :series="detail.history" />
    </section>
  </template>
  <template v-else>
    <h3>Продажи за {{ periodLabel(detail.period) }}, шт.</h3>
    <SalesChart :period="detail.period" :series="detail.history" />
    <p v-if="detail.data_mode === 'demo'" class="panel-desc">Демо-история</p>
  </template>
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
  <div v-if="origin !== 'products'" class="form-end">
    <button class="btn" type="button" @click="$emit('back')">К списку товаров</button>
  </div>
</template>
