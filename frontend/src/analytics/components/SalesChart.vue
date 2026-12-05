<script setup lang="ts">
import { computed } from 'vue'
import { number } from '../../orders/format'
import { periodDays, periodLabel } from '../presentation'
import type { AnalyticsPeriod, SalesSeries } from '../types'

const props = defineProps<{ series: SalesSeries; period: AnalyticsPeriod }>()
const max = computed(() =>
  Math.max(1, ...props.series.buckets.map((bucket) => bucket.sold_units ?? 0)),
)
</script>

<template>
  <div class="week-chart period-chart" :style="{ '--period-columns': series.buckets.length }">
    <div v-for="bucket in series.buckets" :key="bucket.from">
      <span>{{ bucket.sold_units === null ? '—' : number(bucket.sold_units, 1) }}</span>
      <div class="week-slot" aria-hidden="true">
        <i :style="{ height: ((bucket.sold_units ?? 0) * 100) / max + '%' }"></i>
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
