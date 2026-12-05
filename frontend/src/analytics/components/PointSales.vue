<script setup lang="ts">
import type { AnalyticsOverview } from '../types'
import { formattedDate, periodDays, units } from '../presentation'
import { number } from '../../orders/format'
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
      <details v-if="report.daily_actual?.length">
        <summary>Фактические продажи по дням</summary>
        <ul>
          <li v-for="day in report.daily_actual" :key="day.date">
            {{ formattedDate(day.date, 'numeric') }} · {{ units(day.sold_units, 1)
            }}{{ day.coverage === 'partial' ? ' · частично' : '' }}
          </li>
        </ul>
      </details>
    </template>
    <p v-else class="panel-desc">Нет дневных данных о продажах за выбранный период.</p>
    <p v-if="report.forecast_comparison" class="panel-desc">
      Сопоставимых дней · {{ number(report.forecast_comparison.comparable_days) }} · Факт
      {{ units(report.forecast_comparison.actual_units, 1) }} · Прогноз
      {{ units(report.forecast_comparison.forecast_units, 1) }}
    </p>
    <template v-if="report.forecast.covered_days">
      <p class="panel-desc">
        Прогноз · {{ units(report.forecast.total_units, 1) }} ·
        {{ number(report.forecast.covered_days) }} из {{ number(periodDays(report.period)) }} дн.
      </p>
      <div class="sales-forecast">
        <SalesChart :period="report.period" :series="report.forecast" />
      </div>
      <details v-if="report.forecast_sources?.length">
        <summary>Сохранённые прогнозы</summary>
        <ul>
          <li v-for="entry in report.forecast_sources" :key="entry.date">
            {{ formattedDate(entry.date, 'numeric') }} · {{ units(entry.sold_units, 1) }} ·
            опубликован
            <time :datetime="entry.issued_at">{{
              new Date(entry.issued_at).toLocaleString('ru-RU', { timeZone: report.timezone })
            }}</time>
          </li>
        </ul>
      </details>
    </template>
  </section>
</template>
