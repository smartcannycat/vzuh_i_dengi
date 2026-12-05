<script setup lang="ts">
import { computed } from 'vue'
import { number } from '../../orders/format'
import { periodDays, periodLabel } from '../presentation'
import type { AnalyticsPeriod, SalesSeries } from '../types'

const props = defineProps<{ series: SalesSeries; period: AnalyticsPeriod }>()
const scale = computed(() => {
  const values = props.series.buckets.map((bucket) => bucket.sold_units ?? 0)
  const min = Math.min(0, ...values)
  const max = Math.max(0, ...values)
  return { min, span: max - min || 1 }
})
const zero = computed(() => (-scale.value.min * 100) / scale.value.span + '%')

function bar(value: number) {
  const { min, span } = scale.value
  return {
    height: (Math.abs(value) * 100) / span + '%',
    bottom: ((Math.min(value, 0) - min) * 100) / span + '%',
  }
}
</script>

<template>
  <div class="week-chart period-chart" :style="{ '--period-columns': series.buckets.length }">
    <div v-for="bucket in series.buckets" :key="bucket.from">
      <span>{{ bucket.sold_units === null ? '—' : number(bucket.sold_units, 1) }}</span>
      <div class="week-slot" aria-hidden="true">
        <i v-if="bucket.sold_units !== null" :style="bar(bucket.sold_units)"></i>
        <span v-if="scale.min < 0" class="zero-line" :style="{ bottom: zero }"></span>
      </div>
      <small>{{ periodLabel(bucket, 'short') }}</small>
    </div>
  </div>
  <p class="panel-desc">
    Данные за {{ number(series.covered_days) }} из {{ number(periodDays(period)) }} дн.
    <template v-if="series.complete_days !== undefined">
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
