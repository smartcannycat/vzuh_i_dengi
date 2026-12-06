import { expect, test } from 'bun:test'
import { createServer } from 'vite'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import {
  defaultReconciliationPeriod,
  reconciliationChanges,
  reconciliationFacts,
  reconciliationPeriodError,
  reconciliationPeriodFacts,
  reconciliationReasons,
} from '../src/analytics/reconciliation'
import type { AnalyticsApi } from '../src/analytics/types'

test('форма сверки видна сразу на своей вкладке и отсутствует в обзоре точки', async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true, include: [] },
    logLevel: 'error',
  })
  const unexpected = () => {
    throw new Error('Лишний запрос')
  }
  const api: AnalyticsApi = {
    getOverview: () => new Promise(() => {}),
    getProducts: unexpected,
    getProduct: unexpected,
    getRecommendations: unexpected,
    getDeliveries: unexpected,
  }
  try {
    const { default: AnalyticsPage } = await vite.ssrLoadModule('/src/analytics/AnalyticsPage.vue')
    const props = { api, branchId: 'center' }
    const overview = await renderToString(h(AnalyticsPage, { ...props, section: 'overview' }))
    const report = await renderToString(h(AnalyticsPage, { ...props, section: 'reconciliation' }))
    expect(overview).toContain('Сверка по дням')
    expect(overview).not.toContain('reconciliation-form')
    expect(report).toContain('<h1>Сверка филиала по торговым дням</h1>')
    expect(report).toContain('data-nav="reconciliation" aria-current="page"')
    expect(report).toContain('Показать сверку')
    expect(report).toContain('Сравнить с другим периодом')
    expect(report).not.toContain('<legend>Период сравнения</legend>')
    expect(report).not.toContain('<details')
    expect(report).not.toContain('analytics-period-controls')
  } finally {
    await vite.close()
  }
})

test('начальный период сверки использует местную дату филиала', () => {
  expect(defaultReconciliationPeriod('Asia/Vladivostok', new Date('2026-03-01T14:00:00Z'))).toEqual(
    { from: '2026-02-24', to: '2026-03-02' },
  )
})

test('строки сверки скрывают неизвестное и сохраняют ноль, оценку полноты и единицы', () => {
  expect(
    reconciliationFacts({
      ordered_units: { value: 0, complete: true },
      received_units: { value: null, complete: false },
      revenue_kopecks: { value: 125, complete: false },
    }),
  ).toEqual([
    { label: 'Заказано', value: '0 шт.', note: '' },
    { label: 'Выручка', value: '1,25 ₽', note: 'Частично' },
  ])
  expect(
    reconciliationPeriodFacts({
      received_units: {
        total: null,
        mean_per_working_day: null,
        complete: false,
        complete_days: 0,
      },
      ordered_units: { total: 0, mean_per_working_day: '0.0000', complete: true, complete_days: 2 },
      sold_units: { total: 3, mean_per_working_day: null, complete: false, complete_days: 0 },
    }),
  ).toEqual([
    { label: 'Заказано', value: '0 шт.', note: 'В среднем 0 шт. · 2 дн.' },
    { label: 'Продано', value: '3 шт.', note: 'Частично' },
  ])
  expect(
    reconciliationChanges({
      received_units: { mean_delta: null, percent_delta: null },
      sold_units: { mean_delta: '0.0000', percent_delta: null },
      writeoff_units: { mean_delta: '-2.0000', percent_delta: '-10.0000' },
    }),
  ).toEqual([
    { label: 'Продано', value: '0 шт.', note: '' },
    { label: 'Списано', value: '-2 шт.', note: '-10%' },
  ])
})

test.each([false, true])('проверяет 366 включительных дней для периода (%s)', (optional) => {
  const from = '2024-01-01'
  expect(reconciliationPeriodError({ from, to: '2024-12-31' }, optional)).toBe('')
  expect(reconciliationPeriodError({ from, to: '2025-01-01' }, optional)).toContain('366 дней')
})

test('различает пустое сравнение, неполный период и обратный порядок', () => {
  const empty = { from: '', to: '' }
  expect(reconciliationPeriodError(empty, true)).toBe('')
  expect(reconciliationPeriodError(empty)).toContain('Укажите начало и конец')
  expect(reconciliationPeriodError({ from: '', to: '2026-04-03' }, true)).toContain(
    'Укажите начало и конец',
  )
  expect(reconciliationPeriodError({ from: '2026-04-04', to: '2026-04-03' })).toContain(
    'раньше конца',
  )
  expect(reconciliationPeriodError({ from: '2026-04-03', to: '2026-04-03' })).toBe('')
})

test('переводит причины неполноты и показывает общую причину один раз', () => {
  expect(
    reconciliationReasons({
      sold_units: 'calendar_missing',
      ordered_units: 'calendar_missing',
      revenue_kopecks: 'sales_incomplete',
      received_units: 'trading_day_pending',
      writeoff_units: 'new_reason',
    }),
  ).toEqual([
    'Нет данных о торговом дне',
    'Неполные данные о продажах',
    'Данные за день ещё поступают',
    'Неполные данные',
  ])
})
