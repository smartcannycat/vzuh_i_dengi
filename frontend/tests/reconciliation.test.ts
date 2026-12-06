import { expect, test } from 'bun:test'
import { createServer } from 'vite'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { reconciliationPeriodError, reconciliationReasons } from '../src/analytics/reconciliation'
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
    const props = { api, branchId: 'demo' }
    const overview = await renderToString(h(AnalyticsPage, { ...props, section: 'overview' }))
    const report = await renderToString(h(AnalyticsPage, { ...props, section: 'reconciliation' }))
    expect(overview).toContain('Сверка по дням')
    expect(overview).not.toContain('reconciliation-form')
    expect(report).toContain('<h1>Сверка филиала по торговым дням</h1>')
    expect(report).toContain('data-nav="reconciliation" aria-current="page"')
    expect(report).toContain('Показать сверку')
    expect(report).not.toContain('<details')
    expect(report).not.toContain('analytics-period-controls')
  } finally {
    await vite.close()
  }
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
