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
      forecast_sources: [
        {
          date: period.from,
          calculation_id: 'forecast',
          issued_at: '2026-06-06T08:00:00Z',
          as_of: '2026-06-06T07:00:00Z',
          sold_units: 100,
        },
      ],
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
    expect(html).not.toContain('Сохранённые прогнозы')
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

test('продажи показывают известные факты без раскрывающегося списка по дням', async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true, include: [] },
    logLevel: 'error',
  })
  try {
    const { default: PointSales } = await vite.ssrLoadModule(
      '/src/analytics/components/PointSales.vue',
    )
    const period = { from: '2026-06-07', to: '2026-06-07' }
    const unknown = { units: null, coverage: 'none' } as const
    const report: AnalyticsOverview = {
      branch_id: 'demo',
      branch_name: 'Демо',
      data_mode: 'demo',
      timezone: 'Asia/Vladivostok',
      period,
      financials: null,
      actual: {
        total_units: 0,
        covered_days: 1,
        buckets: [{ ...period, sold_units: 0 }],
      },
      daily_actual: [{ date: period.from, sold_units: 0 }],
      forecast: { total_units: null, covered_days: 0, buckets: [] },
      leaders: { sold: [], revenue: [], profit: [] },
      sales_mix: {
        full_price_units: null,
        promo_units: null,
        markdown_units: null,
        returned_units: null,
        net_sold_units: 0,
      },
      fulfillment: {
        ordered: { units: 0, coverage: 'complete' },
        shipped: unknown,
        received: unknown,
        shortfall_units: null,
        reconciliation_status: 'unknown',
      },
      popular_availability: {
        coverage: 'partial',
        stockout_days: 1,
        unavailable_minutes: 60,
        observed_minutes: 60,
        expected_minutes: null,
      },
    }
    const html = await renderToString(h(PointSales, { report, detailed: true }))
    expect(html).toContain('class="sales-actual"')
    expect(html).toMatch(/Продано за вычетом возвратов<\/dt><dd[^>]*>0 шт\./)
    expect(html).toMatch(/Заказано<\/dt><dd[^>]*>0 шт\./)
    expect(html).toContain('Часы отсутствия')
    for (const label of [
      'Фактические продажи по дням',
      'По обычной цене',
      'По акции',
      'По вечерней цене',
      'Возвращено',
      'Отгружено',
      'Принято',
      'Недопоставка',
      'Сверка приёмки',
      'Наблюдение наличия',
    ]) {
      expect(html).not.toContain(label)
    }
  } finally {
    await vite.close()
  }
})
