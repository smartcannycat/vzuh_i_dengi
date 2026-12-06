<script setup lang="ts">
import { computed } from 'vue'
import { number } from '../../orders/format'
import { periodDays, periodLabel, units } from '../presentation'
import { salesBar, salesScale, type SalesScale } from '../salesScale'
import type { AnalyticsPeriod, SalesSeries } from '../types'

const props = withDefaults(
  defineProps<{
    series: SalesSeries
    period: AnalyticsPeriod
    sharedScale?: SalesScale
    caption?: string
    detailed?: boolean
  }>(),
  { caption: 'Продажи до вычета возвратов' },
)
const scale = computed(
  () => props.sharedScale ?? salesScale(props.series.buckets.map((bucket) => bucket.sold_units)),
)
const zero = computed(() => salesBar(scale.value, 0).offset + '%')

function bar(value: number) {
  const { offset, size } = salesBar(scale.value, value)
  return { height: size + '%', bottom: offset + '%' }
}
</script>

<template>
  <p v-if="caption && series.total_units !== null" class="panel-desc">
    {{ caption }} · {{ units(series.total_units, 1) }}
  </p>
  <div class="week-chart period-chart" :style="{ '--period-columns': series.buckets.length }">
    <div v-for="bucket in series.buckets" :key="bucket.from">
      <span :aria-label="bucket.sold_units === null ? 'Нет данных' : undefined">{{
        bucket.sold_units === null ? '—' : number(bucket.sold_units, 1)
      }}</span>
      <div class="week-slot" aria-hidden="true">
        <i v-if="bucket.sold_units !== null" :style="bar(bucket.sold_units)"></i>
        <span v-if="scale.min < 0" class="zero-line" :style="{ bottom: zero }"></span>
      </div>
      <small>{{ periodLabel(bucket, 'short') }}</small>
    </div>
  </div>
  <p class="panel-desc">
    Данные за {{ number(series.covered_days) }} из {{ number(periodDays(period)) }} дн.
    <template v-if="detailed && series.complete_days !== undefined">
      · Полных {{ number(series.complete_days) }} дн.</template
    >
  </p>
</template>

<style scoped>
.week-slot {
  position: relative;
}

.week-slot i,
.zero-line {
  position: absolute;
  inset-inline: 0;
}

.zero-line {
  border-top: 1px solid var(--muted);
}
</style>
