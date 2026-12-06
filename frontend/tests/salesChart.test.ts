import { expect, test } from 'bun:test'
import { createServer } from 'vite'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { salesBar, salesScale } from '../src/analytics/salesScale'
import type { AnalyticsOverview } from '../src/analytics/types'

test('отрицательные значения откладываются от нуля в сторону минимума', () => {
  const scale = salesScale([null, -20, 0, 100])
  const negative = salesBar(scale, -20)
  const zero = salesBar(scale, 0)
  const positive = salesBar(scale, 100)
  expect(negative.offset).toBe(0)
  expect(negative.size).toBe(zero.offset)
  expect(zero.size).toBe(0)
  expect(positive.offset).toBe(zero.offset)
  expect(positive.offset + positive.size).toBe(100)
  expect(salesBar(salesScale([0, null]), 0)).toEqual({ offset: 0, size: 0 })
})

test('вкладка продаж сравнивает 10 и 100 порций на общей шкале, обзор повторяет шкалы прототипа', async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true, include: [] },
    logLevel: 'error',
  })
  const period = { from: '2026-06-07', to: '2026-06-07' }
  const series = (value: number) => ({
    total_units: value,
    covered_days: 1,
    buckets: [{ ...period, sold_units: value }],
  })
  try {
    const report: AnalyticsOverview = {
      branch_id: 'demo',
      branch_name: 'Демо',
      data_mode: 'demo',
      timezone: 'Asia/Vladivostok',
      period,
      financials: null,
      actual: series(10),
      forecast: series(100),
      leaders: { sold: [], revenue: [], profit: [] },
    }
    const [{ default: PointSales }, { default: SalesChart }] = await Promise.all([
      vite.ssrLoadModule('/src/analytics/components/PointSales.vue'),
      vite.ssrLoadModule('/src/analytics/components/SalesChart.vue'),
    ])
    const html = await renderToString(h(PointSales, { report, detailed: true }))
    expect(html).toContain('Общая шкала · от 0 до 100 шт.')
    expect(html).toContain('за вычетом возвратов · 10 шт.')
    expect(html).toContain('Прогноз · 100 шт.')
    expect(html).toMatch(/class="sales-actual"[\s\S]*?height:10%;bottom:0%/)
    expect(html).toMatch(/class="sales-forecast"[\s\S]*?height:100%;bottom:0%/)
    const compact = await renderToString(h(PointSales, { report }))
    expect(compact).not.toContain('Общая шкала')
    expect(compact).toMatch(/class="sales-actual"[\s\S]*?height:100%;bottom:0%/)
    const detail = await renderToString(h(SalesChart, { period, series: series(2) }))
    expect(detail).toContain('Продажи до вычета возвратов · 2 шт.')
  } finally {
    await vite.close()
  }
})
