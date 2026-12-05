<script setup lang="ts">
import type { AnalyticsOverview } from '../types'
import { units } from '../presentation'
import SalesChart from './SalesChart.vue'

defineProps<{ report: AnalyticsOverview }>()
</script>

<template>
  <section class="panel chart-panel point-days">
    <h2>Продажи за период</h2>
    <template v-if="report.actual.covered_days">
      <p class="panel-desc">
        {{ units(report.actual.total_units, 1) }} по дневной истории{{
          report.data_mode === 'demo' ? ' · в том числе демоданные' : ''
        }}
      </p>
      <div class="sales-actual"><SalesChart :period="report.period" :series="report.actual" /></div>
    </template>
    <p v-else class="panel-desc">Нет дневных данных о продажах за выбранный период.</p>
    <template v-if="report.forecast.covered_days">
      <p class="panel-desc">Прогноз · {{ units(report.forecast.total_units, 1) }}</p>
      <div class="sales-forecast">
        <SalesChart :period="report.period" :series="report.forecast" />
      </div>
    </template>
  </section>
</template>
