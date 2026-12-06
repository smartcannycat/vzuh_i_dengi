import { expect, test } from 'bun:test'
import { createServer } from 'vite'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import type { ComparisonPeriod } from '../src/orders/types'

test('сводка показывает ожидаемую выручку выбранного варианта и детали поставки по цехам', async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true, include: [] },
    logLevel: 'error',
  })
  try {
    const now = Date.now()
    const { default: ForecastOptions } = await vite.ssrLoadModule(
      '/src/orders/components/ForecastOptions.vue',
    )
    const render = (optionId: string, revenue: string | null, days: ComparisonPeriod['days'] = 7) =>
      renderToString(
        h(ForecastOptions, {
          locked: false,
          quantities: { a: 5, b: 5, c: 5, d: 5, e: 5 },
          period: {
            days,
            start: days === 1 ? '2026-06-07' : '2026-06-01',
            end: '2026-06-07',
            orderQuantities: { a: 4.5, b: 5, c: 5.5, d: 4.999, e: null },
          },
          plan: {
            options: [],
            workshops: { a: 'Цех А', b: 'Цех Б', c: 'Цех В', d: 'Цех Г', e: 'Цех Д' },
            timezone: 'Asia/Vladivostok',
            deliveryTime: null,
            deliveryTimesByWorkshop: { a: '08:00', b: '09:30', c: null },
            submissionWindows: {
              a: { opensAt: now - 60_000, closesAt: now + 60_000 },
              b: { opensAt: now - 120_000, closesAt: now - 60_000 },
              c: { opensAt: now + 60_000, closesAt: now + 120_000 },
              d: null,
            },
            order: {
              status: 'draft',
              optionId,
              metrics: { revenue, potentialRevenue: '130.0000' },
              lines: ['a', 'b', 'c', 'd', 'e'].map((sku) => ({ sku, workshopId: sku })),
            },
          },
        }),
      )
    const html = await render('balance', '100.0000')
    expect(html).toContain('+0,5 шт.')
    expect(html).toContain('>Столько же</small>')
    expect(html).toContain('−0,5 шт.')
    expect(html).toContain('Почти столько же')
    expect(html).toContain('>Нет данных</small>')
    expect(html).toContain('Разница со средним заказом')
    expect(await render('balance', '100.0000', 1)).toContain('Разница с заказом за день')
    expect(html).toMatch(/Цех А[\s\S]*?к 08:00/)
    expect(html).toMatch(/Цех Б[\s\S]*?к 09:30/)
    expect(html).not.toContain('Подать до')
    expect(html).toMatch(/Цех Б[^<]*[\s\S]*?Подача закрыта/)
    expect(html).toMatch(/Цех В[^<]*[\s\S]*?Подача с/)
    expect(html).toMatch(/Цех Г[^<]*[\s\S]*?Окно подачи не настроено/)
    expect(html).toMatch(/<span role="status"[^>]*>\s*Ожидаемая выручка · 100 ₽\s*<\/span>/)
    expect(await render('stock', '120.0000')).toContain('Ожидаемая выручка · 120 ₽')
    expect(await render('lean', '0.0000')).toContain('Ожидаемая выручка · 0 ₽')
    expect(await render('lean', null)).toContain('Ожидаемая выручка · Нет данных')
    expect(html).not.toContain('<summary')
    expect(html).not.toContain('Выручка при полном покрытии спроса')
  } finally {
    await vite.close()
  }
})
