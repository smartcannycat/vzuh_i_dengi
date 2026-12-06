import { expect, test } from 'bun:test'
import { createServer } from 'vite'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { createHttpAnalytics } from '../src/analytics/httpAnalytics'
import { createHttp } from '../src/api/http'
import { createReconciliationApi } from '../src/api/reconciliation'
import type {
  AnalyticsContext,
  AnalyticsOverview,
  AnalyticsProductDetail,
  AnalyticsProducts,
  AnalyticsRecommendations,
} from '../src/analytics/types'

const context: AnalyticsContext = {
  branch_id: 'ф/1',
  branch_name: 'Филиал',
  timezone: 'Asia/Vladivostok',
  data_mode: 'live',
  period: { from: '2026-01-31', to: '2026-01-31' },
}
const actual = {
  total_units: 0,
  covered_days: 1,
  buckets: [{ ...context.period, sold_units: 0 }],
}
const forecast = {
  total_units: null,
  covered_days: 0,
  buckets: [{ ...context.period, sold_units: null }],
}
const overview: AnalyticsOverview = {
  ...context,
  financials: {
    covered_days: 1,
    revenue_rub: '99.0000',
    discount_rub: '0.0000',
    discount_percent: 0,
    receipts: 1,
    average_check_rub: '99.0000',
    profit_rub: '-1.2500',
    profit_estimated: true,
    profit_covered_products: 1,
    profit_total_products: 2,
    sold_units: 1,
    sold_above_99_units: 0,
    written_units: 20,
    writeoff_cost_rub: '1000.0000',
    causes: [{ name: 'Порча', units: 20, cost_rub: '1000.0000' }],
    spoilage_signal: {
      title: 'Порча',
      units: 20,
      cost_rub: '1000.0000',
      share_percent: 100,
      total_units: 20,
      total_cost_rub: '1000.0000',
    },
  },
  actual,
  forecast,
  leaders: {
    sold: [],
    revenue: [],
    profit: [{ sku: 'a', name: 'Товар', profit_rub: '-1.2500', profit_estimated: true }],
  },
}
const product = {
  sku: 'sku/1',
  name: 'Товар',
  sold_units: 0,
  revenue_rub: null,
  change_percent: null,
  spoiled_units: null,
  profit_rub: null,
  profit_estimated: false,
}
const products: AnalyticsProducts = { ...context, mode: 'history', items: [product] }
const detail: AnalyticsProductDetail = {
  ...context,
  sku: product.sku,
  name: product.name,
  financials: null,
  history: actual,
  delivery: null,
}
const recommendations: AnalyticsRecommendations = {
  ...context,
  confirmed_orders: 4,
  changed_orders: 2,
  changed_positions: 3,
  items: [
    {
      sku: product.sku,
      name: product.name,
      order_id: 'day-1',
      delivery_date: context.period.to,
      recommended_units: 2,
      ordered_units: 0,
      result: null,
    },
  ],
  next_cursor: 'ёж+/= &',
}

function server(...responses: Response[]) {
  const calls: { path: string; options?: RequestInit }[] = []
  const api = createHttpAnalytics((async (path, options) => {
    calls.push({ path: String(path), options })
    const response = responses.shift()
    if (!response) throw new Error('Лишний запрос')
    return response
  }) as typeof fetch)
  return { api, calls }
}

test('сверка использует торговые периоды сервера и сохраняет частичный известный ноль', async () => {
  const period = {
    date_from: context.period.from,
    date_to: context.period.to,
    working_days: 1,
    unknown_days: 0,
    metrics: {
      received_units: { total: 0, complete: false, complete_days: 0, mean_per_working_day: null },
    },
    days: [],
  }
  const comparison = { ...period, date_from: '2026-01-30', date_to: '2026-01-30' }
  const paths: string[] = []
  const api = createReconciliationApi(
    createHttp(async (url) => {
      paths.push(String(url))
      return Response.json({
        branch_id: context.branch_id,
        timezone: context.timezone,
        period,
        comparison,
        changes: { received_units: { mean_delta: null, percent_delta: null } },
      })
    }),
  )
  const report = await api.getBranch(context.branch_id, period.date_from, period.date_to, {
    from: comparison.date_from,
    to: comparison.date_to,
  })
  expect(paths[0]).toBe(
    '/api/v1/branches/%D1%84%2F1/reconciliation?date_from=2026-01-31&date_to=2026-01-31&compare_from=2026-01-30&compare_to=2026-01-30',
  )
  expect(report.period.metrics.received_units).toEqual({
    total: 0,
    complete: false,
    complete_days: 0,
    mean_per_working_day: null,
  })
})

test('полный отчёт различает ручную правку, модель и результат фактически принятой партии', async () => {
  const row = recommendations.items[0]
  const fulfillment = {
    ordered: { units: 8, coverage: 'complete' },
    shipped: { units: 8, coverage: 'complete' },
    received: { units: 7, coverage: 'complete' },
    shortfall_units: 1,
    reconciliation_status: 'closed',
  }
  const report = {
    ...recommendations,
    scope: 'model',
    confirmed_positions: 1,
    manual_comparable_positions: 1,
    changed_orders: 0,
    changed_positions: 0,
    model_changed_orders: 1,
    model_changed_positions: 1,
    model_comparable_positions: 1,
    items: [
      {
        ...row,
        recommended_units: 8,
        selected_option_units: 8,
        model_recommended_units: 9,
        ordered_units: 8,
        fulfillment,
      },
    ],
    next_cursor: null,
  }
  const history = {
    ...context,
    sku: row.sku,
    next_cursor: null,
    items: [
      {
        order_id: row.order_id,
        order_version: 3,
        delivery_date: row.delivery_date,
        workshop_id: 'TO_GO',
        fulfillment,
        receipts: null,
        delivery_result: null,
      },
    ],
  }
  const { api, calls } = server(
    Response.json(report),
    Response.json(history),
    Response.json(report),
  )
  expect(
    await api.getRecommendations(context.branch_id, context.period, undefined, 'model'),
  ).toEqual(report)
  expect(await api.getDeliveries!(context.branch_id, row.sku, context.period)).toEqual(history)
  expect(calls[0].path).toContain('scope=model')
  expect(calls[1].path).toContain('/products/sku%2F1/deliveries')
  await expect(api.getRecommendations(context.branch_id, context.period)).rejects.toMatchObject({
    code: 'invalid_response',
  })
})

test('четыре ресурса возвращают готовые данные за период и кодируют идентификаторы', async () => {
  const last = { ...recommendations, next_cursor: null }
  const { api, calls } = server(
    ...[overview, products, detail, recommendations, last].map((v) => Response.json(v)),
  )
  const { branch_id, period } = context

  expect(await api.getOverview(branch_id)).toEqual(overview)
  expect(await api.getProducts(branch_id, period)).toEqual(products)
  expect(await api.getProduct(branch_id, product.sku, period)).toEqual(detail)
  const first = await api.getRecommendations(branch_id, period)
  expect(first).toEqual(recommendations)
  expect(await api.getRecommendations(branch_id, period, first.next_cursor!)).toEqual(last)

  const prefix = '/api/v1/branches/' + encodeURIComponent(branch_id) + '/analytics/'
  const range = '?from=2026-01-31&to=2026-01-31'
  expect(calls.map((c) => c.path)).toEqual([
    prefix + 'overview',
    prefix + 'products' + range,
    prefix + 'products/sku%2F1' + range,
    prefix + 'recommendations' + range,
    prefix + 'recommendations' + range + '&cursor=%D1%91%D0%B6%2B%2F%3D+%26',
  ])
  expect(
    calls.every(
      ({ options }) => options?.method === 'GET' && options.credentials === 'same-origin',
    ),
  ).toBe(true)
})

test('обзор сохраняет списания без финансов, сравнение вынесено на вкладку продаж', async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true, include: [] },
    logLevel: 'error',
  })
  try {
    const [{ default: PointOverview }, { default: PointSales }] = await Promise.all([
      vite.ssrLoadModule('/src/analytics/components/PointOverview.vue'),
      vite.ssrLoadModule('/src/analytics/components/PointSales.vue'),
    ])
    const observed = { covered_days: 1, complete_days: 1 }
    const report: AnalyticsOverview = {
      ...overview,
      financials: null,
      writeoffs: {
        ...overview.financials!,
        coverage: { written_units: observed, writeoff_cost_rub: observed },
      },
      leaders: { sold: [{ sku: 'roll', name: 'Ролл', sold_units: 0 }], revenue: [], profit: [] },
    }
    const { api } = server(Response.json(report))
    const parsed = await api.getOverview(context.branch_id)
    const html = await renderToString(h(PointOverview, { report: parsed, modelValue: 'revenue' }))
    expect(html).toContain('Все списания')
    expect(html).toContain('Ролл')
    expect(html).toContain('по дневной истории')
    expect(html).not.toContain('Нет дневных данных')
    expect(html).not.toContain('Сопоставимых дней')

    const noComparison = {
      ...report,
      actual: forecast,
      forecast_comparison: { comparable_days: 0, actual_units: null, forecast_units: null },
    }
    const empty = await renderToString(h(PointSales, { report: noComparison, detailed: true }))
    expect(empty).toContain('Нет дневных данных')
    expect(empty).not.toContain('Сопоставимых дней')
    const withComparison = {
      ...noComparison,
      forecast_comparison: { comparable_days: 1, actual_units: 0, forecast_units: 2 },
    }
    const sales = await renderToString(h(PointSales, { report: withComparison, detailed: true }))
    expect(sales).toContain('Сопоставимых дней · 1')
    expect(sales).toContain('0 шт.')
  } finally {
    await vite.close()
  }
})

test('нули, отсутствующие суммы и отрицательная прибыль остаются различимыми', async () => {
  const { api } = server(Response.json(overview), Response.json(products))
  const value = await api.getOverview(context.branch_id)
  expect(value.actual.buckets[0].sold_units).toBe(0)
  expect(value.forecast.buckets[0].sold_units).toBeNull()
  expect(value.financials?.profit_rub).toBe('-1.2500')
  expect(value.financials?.discount_rub).toBe('0.0000')
  const rows = await api.getProducts(context.branch_id)
  expect(rows.items[0].profit_rub).toBeNull()
})

test('обзор скрывает неизвестные показатели и переключается с пустого рейтинга прибыли', async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true, include: [] },
    logLevel: 'error',
  })
  try {
    const { default: PointOverview } = await vite.ssrLoadModule(
      '/src/analytics/components/PointOverview.vue',
    )
    const leaders = {
      ...overview.leaders,
      revenue: [{ sku: 'a', name: 'Лидер по выручке', revenue_rub: '99.0000' }],
    }
    const report: AnalyticsOverview = {
      ...overview,
      financials: {
        ...overview.financials!,
        receipts: null,
        average_check_rub: null,
        profit_rub: null,
        profit_estimated: false,
        profit_covered_products: 0,
        discount_rub: null,
        discount_percent: null,
        sold_above_99_units: null,
      },
      leaders: { ...leaders, profit: [] },
    }
    const html = await renderToString(h(PointOverview, { report, modelValue: 'profit' }))
    for (const label of ['Чеки', 'Валовая прибыль', 'Скидки', 'Продано дороже 99 ₽']) {
      expect(html).not.toContain(`<small>${label}</small>`)
    }
    expect(html).toMatch(
      /<small>Выручка<\/small>[\s\S]*?<small>Продано всего<\/small><strong>0 шт\.<\/strong>[\s\S]*?<small>Стоимость списаний<\/small>/,
    )
    expect(html).not.toContain('data-metric="profit"')
    expect(html).toContain('data-metric="revenue" aria-pressed="true"')
    expect(html).toContain('Лидер по выручке')
    expect(html).toContain('Стоимость списаний')

    const known = await renderToString(
      h(PointOverview, {
        report: {
          ...overview,
          financials: { ...overview.financials!, receipts: 0, average_check_rub: null },
          leaders,
        } satisfies AnalyticsOverview,
        modelValue: 'profit',
      }),
    )
    expect(known).toContain('<small>Чеки</small><strong>0</strong>')
    expect(known).toMatch(/<small>Скидки<\/small><strong>0[^<]*₽/)
    expect(known).toContain('<small>Продано дороже 99 ₽</small><strong>0 шт.</strong>')
    expect(known).toContain('<small>Валовая прибыль</small>')
    expect(known).toContain('data-metric="profit" aria-pressed="true"')
  } finally {
    await vite.close()
  }
})

test('обзор показывает продажи с частичным покрытием без финансовых данных', async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true, include: [] },
    logLevel: 'error',
  })
  try {
    const { default: PointOverview } = await vite.ssrLoadModule(
      '/src/analytics/components/PointOverview.vue',
    )
    const period = { from: '2026-01-30', to: context.period.to }
    const report: AnalyticsOverview = {
      ...overview,
      period,
      financials: null,
      actual: {
        total_units: -2,
        covered_days: 1,
        complete_days: 0,
        buckets: [
          { from: period.from, to: period.from, sold_units: null },
          { ...context.period, sold_units: -2 },
        ],
      },
    }
    const html = await renderToString(h(PointOverview, { report, modelValue: 'sold' }))
    expect(html).toMatch(
      /Продано всего<\/small><strong>-2 шт\.<\/strong><small[^>]*>Данные за 1 из 2 дн\. Полных дней: 0\.<\/small>/,
    )
    expect(html).toContain('За вычетом возвратов')

    const missing = await renderToString(
      h(PointOverview, {
        report: {
          ...report,
          actual: {
            ...forecast,
            buckets: report.actual.buckets.map((bucket) => ({ ...bucket, sold_units: null })),
          },
        },
        modelValue: 'sold',
      }),
    )
    expect(missing).not.toContain('Продано всего')
    expect(missing).toContain('Нет дневных данных о продажах за выбранный период.')
  } finally {
    await vite.close()
  }
})

test('обзор и каталог подписывают нулевую выручку с частичным покрытием', async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true, include: [] },
    logLevel: 'error',
  })
  try {
    const [{ default: PointOverview }, { default: ProductTable }] = await Promise.all([
      vite.ssrLoadModule('/src/analytics/components/PointOverview.vue'),
      vite.ssrLoadModule('/src/analytics/components/ProductTable.vue'),
    ])
    const period = { from: '2026-01-25', to: '2026-01-31' }
    const partial = { covered_days: 1, complete_days: 1 }
    const missing = { covered_days: 0, complete_days: 0 }
    const complete = { covered_days: 7, complete_days: 7 }
    const overviewHtml = await renderToString(
      h(PointOverview, {
        modelValue: 'revenue',
        report: {
          ...overview,
          period,
          financials: {
            ...overview.financials!,
            revenue_rub: '0.0000',
            coverage: {
              revenue_rub: partial,
              discount_rub: complete,
              receipts: complete,
              profit_rub: complete,
              sold_units: complete,
              sold_above_99_units: complete,
            },
          },
        } satisfies AnalyticsOverview,
      }),
    )
    expect(overviewHtml).toMatch(
      /Выручка<\/small><strong>0[^<]*<\/strong><small[^>]*>Данные за 1 из 7 дн\./,
    )

    const productsHtml = await renderToString(
      h(ProductTable, {
        query: '',
        sort: { column: 'revenue_rub', rankBy: 'revenue_rub', ascending: false },
        report: {
          ...products,
          period,
          mode: 'financial',
          items: [
            {
              ...product,
              revenue_rub: '0.0000',
              coverage: {
                revenue_rub: partial,
                sold_units: complete,
                profit_rub: missing,
                written_units: missing,
                spoiled_units: missing,
              },
            },
          ],
        } satisfies AnalyticsProducts,
      }),
    )
    expect(productsHtml).toMatch(/<td>0\s*<small[^>]*>Данные за 1 из 7 дн\./)
    expect(productsHtml).toMatch(/<td>Нет данных\s*(?:<!---->)?<\/td>/)
  } finally {
    await vite.close()
  }
})

test('отбрасывает ответ другого филиала, периода или SKU', async () => {
  const { api } = server(Response.json(products), Response.json(products), Response.json(detail))
  const error = { code: 'invalid_response' }
  await expect(api.getProducts('other')).rejects.toMatchObject(error)
  await expect(
    api.getProducts(context.branch_id, { ...context.period, from: '2026-01-01' }),
  ).rejects.toMatchObject(error)
  await expect(api.getProduct(context.branch_id, 'other')).rejects.toMatchObject(error)
})

test('обзор допускает отрицательные продажи за вычетом возвратов', async () => {
  const net = {
    total_units: -1,
    covered_days: 1,
    complete_days: 1,
    buckets: [{ ...context.period, sold_units: -1, covered_days: 1, complete_days: 1 }],
  }
  const payload = {
    ...overview,
    actual: net,
    daily_actual: [{ date: context.period.to, sold_units: -1, coverage: 'complete' }],
    financials: { ...overview.financials, sold_units: -1 },
    leaders: { ...overview.leaders, sold: [{ sku: 'a', name: 'Товар', sold_units: -1 }] },
  }
  const { api } = server(Response.json(payload), Response.json({ ...payload, forecast: net }))
  expect(await api.getOverview(context.branch_id)).toEqual(payload)
  await expect(api.getOverview(context.branch_id)).rejects.toMatchObject({
    code: 'invalid_response',
  })
})

test('ошибка данных отличается от отсутствия наблюдений', async () => {
  const problems = [
    { ...overview, financials: { ...overview.financials, discount_rub: 0 } },
    { ...overview, actual: { ...actual, covered_days: 2 } },
    {
      ...overview,
      actual: { ...actual, buckets: [{ ...context.period, from: '2026-01-30', sold_units: 0 }] },
    },
    { ...overview, period: { from: '2026-02-31', to: '2026-02-31' } },
  ]
  for (const payload of problems) {
    const { api } = server(Response.json(payload))
    await expect(api.getOverview(context.branch_id)).rejects.toMatchObject({
      code: 'invalid_response',
    })
  }
})

test('повторяющиеся SKU и не продвигающийся курсор отвергаются', async () => {
  const { api } = server(
    Response.json({ ...products, items: [product, product] }),
    Response.json(recommendations),
    Response.json({ ...recommendations, items: [] }),
  )
  await expect(api.getProducts(context.branch_id)).rejects.toMatchObject({
    code: 'invalid_response',
  })
  await expect(
    api.getRecommendations(context.branch_id, context.period, recommendations.next_cursor!),
  ).rejects.toMatchObject({ code: 'invalid_response' })
  await expect(api.getRecommendations(context.branch_id)).rejects.toMatchObject({
    code: 'invalid_response',
  })
})

test('недоступный маршрут, истекший курсор, пустое HTTP-тело и отказ доступа различаются', async () => {
  const { api } = server(
    new Response('Not found', { status: 404 }),
    Response.json({ code: 'cursor_expired' }, { status: 409 }),
    new Response(null, { status: 204 }),
    Response.json({ code: 'branch_access_denied' }, { status: 403 }),
  )
  await expect(api.getOverview(context.branch_id)).rejects.toMatchObject({ status: 404 })
  await expect(
    api.getRecommendations(context.branch_id, context.period, 'expired'),
  ).rejects.toMatchObject({ status: 409, code: 'cursor_expired' })
  await expect(api.getProducts(context.branch_id)).rejects.toMatchObject({
    code: 'invalid_response',
  })
  await expect(api.getProduct(context.branch_id, product.sku)).rejects.toMatchObject({
    status: 403,
    code: 'branch_access_denied',
  })
})

test('дробный прогноз допустим, дробный факт в live и сумма без наблюдений отклоняются', async () => {
  const part = {
    total_units: 1.25,
    covered_days: 1,
    buckets: [{ ...context.period, sold_units: 1.25 }],
  }
  const { api } = server(
    Response.json({ ...overview, forecast: part }),
    Response.json({ ...overview, actual: part }),
    Response.json({ ...overview, actual: { ...actual, buckets: forecast.buckets } }),
    Response.json({ ...products, items: [{ ...product, sold_units: null }] }),
    Response.json({ ...products, items: [{ ...product, sold_units: 1.25 }] }),
    Response.json({ ...products, data_mode: 'demo', items: [{ ...product, sold_units: 1.25 }] }),
  )
  expect((await api.getOverview(context.branch_id)).forecast.total_units).toBe(1.25)
  await expect(api.getOverview(context.branch_id)).rejects.toMatchObject({
    code: 'invalid_response',
  })
  await expect(api.getOverview(context.branch_id)).rejects.toMatchObject({
    code: 'invalid_response',
  })
  await expect(api.getProducts(context.branch_id)).rejects.toMatchObject({
    code: 'invalid_response',
  })
  await expect(api.getProducts(context.branch_id)).rejects.toMatchObject({
    code: 'invalid_response',
  })
  expect((await api.getProducts(context.branch_id)).items[0].sold_units).toBe(1.25)
})

test('таблица и карточка товара показывают выручку без порчи и раскрытий за период', async () => {
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true, include: [] },
    logLevel: 'error',
  })
  try {
    const [{ default: ProductTable }, { default: ProductDetail }] = await Promise.all([
      vite.ssrLoadModule('/src/analytics/components/ProductTable.vue'),
      vite.ssrLoadModule('/src/analytics/components/ProductDetail.vue'),
    ])
    const table = await renderToString(
      h(ProductTable, {
        query: '',
        sort: { column: 'revenue_rub', rankBy: 'revenue_rub', ascending: false },
        report: {
          ...products,
          mode: 'financial',
          items: [{ ...product, revenue_rub: '0.0000' }],
        } satisfies AnalyticsProducts,
      }),
    )
    expect(table).toContain('Выручка, ₽')
    expect(table).toMatch(/<td>0\s*(?:<!---->)?<\/td>/)
    expect(table).not.toContain('Порча, шт.')
    expect(table).not.toContain('Прибыль, ₽')

    const card = await renderToString(
      h(ProductDetail, {
        origin: 'products',
        detail: {
          ...detail,
          daily_sales: [{ date: context.period.to, sold_units: 0 }],
          financials: {
            covered_days: 1,
            revenue_rub: '0.0000',
            discount_rub: null,
            profit_rub: null,
            profit_estimated: false,
            written_units: 0,
            spoiled_units: null,
          },
          writeoff_cost_rub: '0.0000',
          delivery: {
            date: context.period.to,
            ordered_units: 0,
            written_units: null,
            sold_out: null,
          },
        } satisfies AnalyticsProductDetail,
      }),
    )
    expect(card).toMatch(/Выручка<\/dt><dd[^>]*>0\s*₽/)
    expect(card).toMatch(/Списано<\/dt><dd[^>]*>0 шт\./)
    expect(card).toContain('Стоимость списаний')
    expect(card).toContain('class="week-chart period-chart"')
    expect(card).toContain('Заказано')
    for (const label of [
      'Скидки',
      'Из них порча',
      'Продажи по дням',
      'Сверка за период',
      '<details',
    ]) {
      expect(card).not.toContain(label)
    }
  } finally {
    await vite.close()
  }
})
