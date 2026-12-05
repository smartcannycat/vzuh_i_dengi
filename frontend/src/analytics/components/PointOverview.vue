<script setup lang="ts">
import { computed } from 'vue'
import { money, number } from '../../orders/format'
import OrderIcon from '../../orders/components/OrderIcon.vue'
import { profit, profitScope, units } from '../presentation'
import type { AnalyticsOverview, LeaderMetric } from '../types'
import AnalyticsNotice from './AnalyticsNotice.vue'
import PointSales from './PointSales.vue'
import SalesLeaders from './SalesLeaders.vue'

const props = defineProps<{ report: AnalyticsOverview }>()
const metric = defineModel<LeaderMetric>({ required: true })
const emit = defineEmits<{ causes: []; spoilage: []; product: [sku: string, name: string] }>()
const signal = computed(() => props.report.financials?.spoilage_signal)
const scope = computed(() => (props.report.financials ? profitScope(props.report.financials) : ''))
const stats = computed(() => {
  const info = props.report.financials
  if (!info) return []
  return [
    { label: 'Выручка', value: money(info.revenue_rub), note: 'После скидок' },
    {
      label: 'Продано дороже 99 ₽',
      value: units(info.sold_above_99_units),
      note: info.sold_units === null ? '' : 'Всего ' + units(info.sold_units),
    },
    {
      label: 'Чеки',
      value: number(info.receipts),
      note:
        info.average_check_rub === null ? '' : 'Средний чек ' + money(info.average_check_rub, 2),
    },
    {
      label: 'Валовая прибыль',
      value: profit(info.profit_rub, info.profit_estimated),
      note: info.profit_rub === null ? 'Нужна себестоимость продаж' : scope.value,
    },
    {
      label: 'Скидки',
      value: money(info.discount_rub),
      note:
        info.discount_percent === null
          ? ''
          : number(info.discount_percent, 1) + '% от суммы до скидок',
    },
    {
      label: 'Стоимость списаний',
      value: money(info.writeoff_cost_rub),
      note: units(info.written_units),
      causes: true,
    },
  ]
})
</script>

<template>
  <template v-if="report.financials">
    <div class="kpi-grid" tabindex="0" role="group" aria-label="Показатели точки">
      <div v-for="stat in stats" :key="stat.label" class="panel kpi">
        <small>{{ stat.label }}</small><strong>{{ stat.value }}</strong>
        <span v-if="stat.note || stat.causes"
          >{{ stat.note
          }}<button
            v-if="stat.causes"
            type="button"
            class="subtle"
            aria-haspopup="dialog"
            @click="emit('causes')"
          >
            Все списания
          </button></span
        >
      </div>
    </div>
    <section
      v-if="signal"
      class="panel chart-panel point-insights"
      aria-labelledby="point-insights-title"
    >
      <h2 id="point-insights-title">Что проверить</h2>
      <div class="signal-grid">
        <button type="button" class="panel signal" aria-haspopup="dialog" @click="emit('spoilage')">
          <span class="point-signal-title"
            ><b>{{ signal.title }}</b><OrderIcon name="chevron-right" :size="18" stroke-width="1.7"
          /></span>
          <span class="point-signal-value"
            ><strong>{{ number(signal.share_percent) }}%</strong> стоимости порчи</span
          >
          <small>{{ money(signal.cost_rub) }} · {{ units(signal.units) }}</small>
        </button>
      </div>
    </section>
    <div class="analysis-grid point-analysis">
      <PointSales :report="report" />
      <SalesLeaders
        v-model="metric"
        :leaders="report.leaders"
        :scope="scope"
        @product="(sku, name) => emit('product', sku, name)"
      />
    </div>
  </template>
  <template v-else>
    <AnalyticsNotice>Финансовых данных за выбранный период нет.</AnalyticsNotice>
    <PointSales :report="report" />
  </template>
</template>
