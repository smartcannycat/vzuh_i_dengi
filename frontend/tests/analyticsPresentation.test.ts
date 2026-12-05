import { expect, test } from 'bun:test'
import { money } from '../src/orders/format'
import {
  recommendationOutcome,
  searchText,
  sortedProducts,
  type ProductSort,
} from '../src/analytics/presentation'
import type { AnalyticsProduct, RecommendationRow } from '../src/analytics/types'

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
