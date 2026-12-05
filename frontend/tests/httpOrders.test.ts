import { expect, test } from 'bun:test'
import { createHttp } from '../src/api/http'
import { createHttpOrders } from '../src/orders/httpOrders'

const metrics = {
  mean_revenue_rub: '123.45',
  mean_margin_rub: '0',
  mean_waste_cost_rub: null,
}
const lines = [
  { sku: 'roll', name: 'Ролл', available_stock_qty: 0, demand_qty: 0, workshop_id: 'TO_GO' },
  { sku: 'rice', name: 'Рис', available_stock_qty: null },
  { sku: 'soup', name: 'Суп', available_stock_qty: 6 },
  { sku: 'salad', name: 'Салат' },
]
const quantities = { roll: 8, rice: 0, soup: 1, salad: 0 }
const snapshot = {
  order_id: 'order/1',
  version: 4,
  calculation_id: 'calc-1',
  status: 'draft',
  option_id: 'balance',
  quantities,
  lines,
  evaluation: metrics,
}
const plan = {
  branch_id: 'b/1',
  order_date: '2026-01-31',
  delivery_date: '2026-02-01',
  recommended_id: 'balance',
  options: ['lean', 'balance', 'stock'].map((id) => ({ id, quantities, metrics })),
  order: snapshot,
}
const submissions = [
  { workshop_id: 'TO_GO', submission_id: 'submission-1', document_ref: null, status: 'queued' },
]

test('HTTP отправляет четыре операции с документированными путями и телами', async () => {
  const calls: { url: string; method: string | undefined; body: BodyInit | null | undefined }[] = []
  const replies = [
    Response.json(plan),
    Response.json(snapshot),
    Response.json({
      ...snapshot,
      version: 5,
      quantities: { ...quantities, roll: 0 },
      manual_quantities: { roll: 0 },
      previous_evaluation: metrics,
      requires_reason: true,
      reason_kinds: ['risk_above_threshold', 'risk_unknown'],
    }),
    Response.json({ submissions }, { status: 202 }),
    Response.json({ submissions }, { status: 200 }),
  ]
  const api = createHttpOrders(
    createHttp(async (url, init) => {
      calls.push({ url: String(url), method: init?.method, body: init?.body })
      return replies.shift()!
    }),
  )

  const result = await api.getPlan('b/1')
  expect(result?.order.lines.map((line) => line.availableStock)).toEqual([0, null, 6, null])
  expect(result?.order.metrics).toMatchObject({ revenue: '123.45', margin: '0', wasteCost: null })
  expect(result?.deliveryDate).toBe('2026-02-01')
  expect((await api.getOrder('order/1')).version).toBe(4)

  const saved = await api.patchDraft('order/1', {
    version: 4,
    optionId: 'balance',
    quantities: { roll: 0 },
  })
  expect(saved).toMatchObject({
    version: 5,
    manualQuantities: { roll: 0 },
    reasonKinds: ['risk_above_threshold', 'risk_unknown'],
  })
  expect(await api.confirm('order/1', 5, 'Обоснование')).toEqual([
    { workshopId: 'TO_GO', id: 'submission-1', documentRef: null, status: 'queued' },
  ])
  expect(await api.confirm('order/1', 5)).toHaveLength(1)
  expect(calls).toEqual([
    { url: '/api/v1/branches/b%2F1/plan', method: 'GET', body: undefined },
    { url: '/api/v1/orders/order%2F1', method: 'GET', body: undefined },
    {
      url: '/api/v1/orders/order%2F1',
      method: 'PATCH',
      body: JSON.stringify({ version: 4, option_id: 'balance', quantities: { roll: 0 } }),
    },
    {
      url: '/api/v1/orders/order%2F1/confirm',
      method: 'POST',
      body: JSON.stringify({ version: 5, reason: 'Обоснование' }),
    },
    {
      url: '/api/v1/orders/order%2F1/confirm',
      method: 'POST',
      body: JSON.stringify({ version: 5 }),
    },
  ])
})

test('пустой план, отсутствие бизнес-API и ошибочный остаток различаются', async () => {
  const empty = createHttpOrders(
    createHttp(async () => Response.json({ code: 'plan_not_found' }, { status: 404 })),
  )
  expect(await empty.getPlan('b/1')).toBeNull()

  const unavailable = createHttpOrders(
    createHttp(async () => new Response('<h1>404</h1>', { status: 404 })),
  )
  await expect(unavailable.getPlan('b/1')).rejects.toMatchObject({ status: 404 })

  const invalid = createHttpOrders(
    createHttp(async () =>
      Response.json({
        ...plan,
        order: {
          ...snapshot,
          lines: [{ ...lines[0], available_stock_qty: -1 }, ...lines.slice(1)],
        },
      }),
    ),
  )
  await expect(invalid.getPlan('b/1')).rejects.toMatchObject({ code: 'invalid_response' })
})
