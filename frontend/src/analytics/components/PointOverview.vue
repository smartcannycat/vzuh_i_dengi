<script setup lang="ts">
import { computed } from 'vue'
import { money, number } from '../../orders/format'
import AppIcon from '../../ui/AppIcon.vue'
import { coverageNote, profit, profitScope, units } from '../presentation'
import type { AnalyticsOverview, DayCoverage, LeaderMetric } from '../types'
import AnalyticsCoverage from './AnalyticsCoverage.vue'
import AnalyticsNotice from './AnalyticsNotice.vue'
import PointSales from './PointSales.vue'
import SalesLeaders from './SalesLeaders.vue'

const props = defineProps<{ report: AnalyticsOverview }>()
const metric = defineModel<LeaderMetric>({ required: true })
const leaderMetric = computed({
  get: () => (props.report.financials ? metric.value : ('sold' as const)),
  set: (value: LeaderMetric) => {
    metric.value = value
  },
})
const emit = defineEmits<{ causes: []; spoilage: []; product: [sku: string, name: string] }>()
const writeoffs = computed(() => props.report.writeoffs ?? props.report.financials)
const signal = computed(() => writeoffs.value?.spoilage_signal)
const hasLeaders = computed(() => !!props.report.financials || props.report.leaders.sold.length > 0)
const scope = computed(() => (props.report.financials ? profitScope(props.report.financials) : ''))
const stats = computed<
  {
    label: string
    value: string
    note: string
    coverage?: DayCoverage
    causes?: boolean
  }[]
>(() => {
  const info = props.report.financials
  const metrics: {
    label: string
    value: string
    note: string
    coverage?: DayCoverage
    causes?: boolean
  }[] = []
  if (info) {
    if (info.revenue_rub !== null || info.coverage?.revenue_rub?.covered_days) {
      metrics.push({
        label: 'Выручка',
        value: money(info.revenue_rub),
        note: 'После скидок',
        coverage: info.coverage?.revenue_rub,
      })
    }
    if (info.sold_above_99_units !== null) {
      metrics.push({
        label: 'Продано дороже 99 ₽',
        value: units(info.sold_above_99_units),
        note:
          info.sold_units === null
            ? ''
            : [
                'Всего ' + units(info.sold_units),
                coverageNote(info.coverage?.sold_units, props.report.period),
              ]
                .filter(Boolean)
                .join(' · '),
        coverage: info.coverage?.sold_above_99_units,
      })
    }
    if (info.receipts !== null) {
      metrics.push({
        label: 'Чеки',
        value: number(info.receipts),
        note:
          info.average_check_rub === null ? '' : 'Средний чек ' + money(info.average_check_rub, 2),
        coverage: info.coverage?.receipts,
      })
    }
    if (info.profit_rub !== null) {
      metrics.push({
        label: 'Валовая прибыль',
        value: profit(info.profit_rub, info.profit_estimated),
        note: scope.value,
        coverage: info.coverage?.profit_rub,
      })
    }
    if (info.discount_rub !== null) {
      metrics.push({
        label: 'Скидки',
        value: money(info.discount_rub),
        note:
          info.discount_percent === null
            ? ''
            : number(info.discount_percent, 1) + '% от суммы до скидок',
        coverage: info.coverage?.discount_rub,
      })
    }
  }
  const waste = writeoffs.value
  const hasWriteoffs =
    !!waste &&
    (waste.written_units !== null || waste.writeoff_cost_rub !== null || waste.causes.length > 0)
  if (!hasWriteoffs) return metrics
  return [
    ...metrics,
    {
      label: 'Стоимость списаний',
      value: money(waste?.writeoff_cost_rub ?? null),
      note:
        waste?.written_units != null
          ? [
              units(waste.written_units),
              coverageNote(props.report.writeoffs?.coverage.written_units, props.report.period),
            ]
              .filter(Boolean)
              .join(' · ')
          : '',
      coverage: props.report.writeoffs?.coverage.writeoff_cost_rub,
      causes: hasWriteoffs,
    },
  ]
})
</script>

<template>
  <AnalyticsNotice v-if="!report.financials"
    >Финансовых данных за выбранный период нет.</AnalyticsNotice
  >
  <div v-if="stats.length" class="kpi-grid" tabindex="0" role="group" aria-label="Показатели точки">
    <div v-for="stat in stats" :key="stat.label" class="panel kpi">
      <small>{{ stat.label }}</small><strong>{{ stat.value }}</strong>
      <AnalyticsCoverage
        v-if="stat.coverage?.covered_days"
        :coverage="stat.coverage"
        :period="report.period"
      />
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
          ><b>{{ signal.title }}</b><AppIcon name="chevron-right" :size="18" stroke-width="1.7"
        /></span>
        <span class="point-signal-value"
          ><strong>{{ number(signal.share_percent) }}%</strong> стоимости порчи</span
        >
        <small>{{ money(signal.cost_rub) }} · {{ units(signal.units) }}</small>
      </button>
    </div>
  </section>
  <div v-if="hasLeaders" class="analysis-grid point-analysis">
    <PointSales :report="report" />
    <SalesLeaders
      v-model="leaderMetric"
      :sold-only="!report.financials"
      :leaders="report.leaders"
      :scope="scope"
      @product="(sku, name) => emit('product', sku, name)"
    />
  </div>
  <PointSales v-else :report="report" />
</template>
