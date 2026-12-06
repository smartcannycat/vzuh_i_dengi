import { expect, test } from 'bun:test'
import { createServer } from 'vite'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { money } from '../src/orders/format'
import {
  recommendationOutcome,
  searchText,
  sortedProducts,
  type ProductSort,
} from '../src/analytics/presentation'
import type {
  AnalyticsOverview,
  AnalyticsProduct,
  AnalyticsRecommendations,
  RecommendationRow,
} from '../src/analytics/types'

test('рекомендации показывают результат поставки только при наличии факта', async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true, include: [] },
    logLevel: 'error',
  })
  try {
    const { default: Report } = await vite.ssrLoadModule(
      '/src/analytics/components/RecommendationReport.vue',
    )
    const day = '2026-03-01'
    const report: AnalyticsRecommendations = {
      branch_id: 'demo',
      branch_name: 'Точка',
      data_mode: 'demo',
      timezone: 'Asia/Vladivostok',
      period: { from: day, to: day },
      confirmed_orders: 1,
      changed_orders: 1,
      changed_positions: 1,
      next_cursor: null,
      items: [],
    }
    const row: RecommendationRow = {
      sku: 'roll',
      name: 'Ролл',
      order_id: 'order-1',
      delivery_date: day,
      ordered_units: 5,
      recommended_units: 0,
      result: null,
    }
    const render = (items: RecommendationRow[]) =>
      renderToString(
        h(Report, { report: { ...report, items }, moreLoading: false, moreError: null }),
      )

    const missing = await render([row])
    expect(missing).toContain('Рекомендация, шт.')
    expect(missing).toMatch(/<td>0\s/)
    expect(missing).not.toContain('Результат поставки')
    const known = await render([
      {
        ...row,
        result: {
          covered_days: 1,
          expected_days: 1,
          sold_units: 0,
          written_units: 5,
          sold_out: false,
          stockout_days: 0,
        },
      },
    ])
    expect(known).toContain('Результат поставки')
    expect(known).toContain('Продано 0 шт.')
  } finally {
    await vite.close()
  }
})

function product(sku: string, profit: string | null): AnalyticsProduct {
  return {
    sku,
    name: sku,
    sold_units: null,
    revenue_rub: null,
    change_percent: null,
    spoiled_units: null,
    profit_rub: profit,
    profit_estimated: false,
  }
}

test('поиск сохраняет место в полном рейтинге, включая нулевую и отрицательную прибыль', () => {
  const items = [
    product('Нет сведений', null),
    product('Лосось', '0.0000'),
    product('Угорь', '9.0000'),
    product('Ролл запечённый', '-2.0000'),
  ]
  const sort: ProductSort = { column: 'profit_rub', rankBy: 'profit_rub', ascending: true }
  const ranked = sortedProducts(items, sort)
  expect(ranked.map((entry) => entry.place)).toEqual([3, 2, 1, null])
  expect(
    ranked.filter((entry) => searchText(entry.item.name).includes(searchText(' ЗАПЕЧЕН '))),
  ).toEqual([ranked[0]])
  expect(
    sortedProducts(items, { ...sort, column: 'place', ascending: true }).map(
      (entry) => entry.place,
    ),
  ).toEqual([1, 2, 3, null])
})

test('копейки больших денежных сумм сохраняют порядок, равные значения — исходную последовательность', () => {
  const items = [
    product('a', '9007199254740991.0100'),
    product('b', '9007199254740991.0200'),
    product('c', '9007199254740991.0100'),
  ]
  expect(
    sortedProducts(items, { column: 'profit_rub', rankBy: 'profit_rub', ascending: true }).map(
      (entry) => entry.item.sku,
    ),
  ).toEqual(['a', 'c', 'b'])
})

test('суммы в детализации сохраняют копейки и округляются на границе рубля', () => {
  expect(money('9007199254740991.0150', 2).replaceAll('\u00a0', ' ')).toBe(
    '9 007 199 254 740 991,02 ₽',
  )
  expect(money('-2.9950', 2)).toBe('-3 ₽')
  expect(money('0.0099', 2)).toBe('0,01 ₽')
  expect(money('0.1000', 2)).toBe('0,1 ₽')
})

const row: RecommendationRow = {
  sku: '001',
  name: 'Ролл',
  order_id: 'order',
  delivery_date: '2026-12-01',
  recommended_units: 2,
  ordered_units: 3,
  result: {
    sold_units: 3,
    written_units: 0,
    stockout_days: null,
    sold_out: false,
    covered_days: 1,
    expected_days: 1,
  },
}

test('результат поставки отличает подтверждённый успех от отсутствия наблюдений', () => {
  expect(recommendationOutcome(row)).toEqual({
    tone: 'green',
    text: 'На 1 шт. больше рекомендации',
  })
  for (const change of [
    { sold_out: null },
    { sold_units: null },
    { written_units: null },
    { covered_days: 0 },
  ]) {
    expect(recommendationOutcome({ ...row, result: { ...row.result!, ...change } })).toBeNull()
  }
  expect(recommendationOutcome({ ...row, result: null })).toBeNull()
  expect(
    recommendationOutcome({
      ...row,
      result: {
        ...row.result!,
        stockout_days: 1,
        covered_days: 1,
        expected_days: 2,
        written_units: 2,
      },
    }),
  ).toEqual({ tone: 'red', text: 'Дефицит · 1 дн. · Списано 2 шт.' })
})

test('диалог списаний показывает только причины с ненулевым количеством или стоимостью', async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true, include: [] },
    logLevel: 'error',
  })
  try {
    const { default: Dialogs } = await vite.ssrLoadModule(
      '/src/analytics/components/AnalyticsDialogs.vue',
    )
    const empty = { units: 0, cost_rub: '0.0000' }
    const coverage = { covered_days: 1, complete_days: 1 }
    const series = { total_units: null, covered_days: 0, buckets: [] }
    const overview: AnalyticsOverview = {
      branch_id: 'demo',
      branch_name: 'Точка',
      data_mode: 'demo',
      timezone: 'Asia/Vladivostok',
      period: { from: '2026-06-07', to: '2026-06-07' },
      financials: null,
      actual: series,
      forecast: series,
      leaders: { sold: [], revenue: [], profit: [] },
      writeoffs: {
        written_units: 2,
        writeoff_cost_rub: '15.0000',
        causes: [
          { name: 'Брак', ...empty },
          { name: 'Питание сотрудников', units: null, cost_rub: null },
          { name: 'Излишки', units: 2, cost_rub: '0.0000' },
          { name: 'Недостача', units: null, cost_rub: '15.0000' },
        ],
        writeoffs_by_category: {
          surplus: { units: 2, cost_rub: '0.0000' },
          damage: empty,
          marketing: empty,
          staff_meals: empty,
          other: { units: null, cost_rub: '15.0000' },
          unclassified: empty,
        },
        coverage: { written_units: coverage, writeoff_cost_rub: coverage },
        spoilage_signal: null,
      },
    }
    const html = await renderToString(
      h(Dialogs, {
        view: { kind: 'causes' },
        overview,
        products: null,
        productsError: '',
        detail: null,
        detailError: '',
      }),
    )
    expect(html).toContain('Излишки')
    expect(html).toContain('Недостача')
    expect(html).toContain('Итого за период')
    expect(html).not.toContain('Брак')
    expect(html).not.toContain('Питание сотрудников')
    expect(html).not.toContain('Списания по категориям')
  } finally {
    await vite.close()
  }
})
