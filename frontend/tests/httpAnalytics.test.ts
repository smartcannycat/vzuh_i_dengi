import { expect, test } from 'bun:test'
import { createHttpAnalytics } from '../src/analytics/httpAnalytics'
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

test('отбрасывает ответ другого филиала, периода или SKU', async () => {
  const { api } = server(Response.json(products), Response.json(products), Response.json(detail))
  const error = { code: 'invalid_response' }
  await expect(api.getProducts('other')).rejects.toMatchObject(error)
  await expect(
    api.getProducts(context.branch_id, { ...context.period, from: '2026-01-01' }),
  ).rejects.toMatchObject(error)
  await expect(api.getProduct(context.branch_id, 'other')).rejects.toMatchObject(error)
})

test('ошибка данных отличается от отсутствия наблюдений', async () => {
  const problems = [
    { ...overview, financials: { ...overview.financials, discount_rub: 0 } },
    { ...overview, actual: { ...actual, covered_days: 2 } },
    {
      ...overview,
      actual: { ...actual, buckets: [{ ...context.period, from: '2026-01-30', sold_units: 0 }] },
    },
    { ...overview, actual: { ...actual, buckets: [{ ...context.period, sold_units: -1 }] } },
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
