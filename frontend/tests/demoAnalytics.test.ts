import { expect, test } from 'bun:test'
import { createDemoAnalytics } from '../src/analytics/demo/demoAnalytics'
import { createDemoOrders } from '../src/orders/demo/demoOrders'

const branch = 'demo'
const december = new Date('2026-12-06T01:00:00Z')
const demo = () => createDemoAnalytics(createDemoOrders(undefined, undefined, december))

test('контрольный период прототипа воспроизводит все KPI и рейтинги', async () => {
  const api = demo()
  const { period, financials, actual, forecast, leaders } = await api.getOverview(branch)
  expect(period).toEqual({ from: '2026-11-30', to: '2026-12-06' })
  expect(financials).toMatchObject({
    covered_days: 7,
    revenue_rub: '791391.0498',
    receipts: 918,
    average_check_rub: '862.1359',
    discount_rub: '45882.2384',
    profit_rub: '167005.0607',
    profit_estimated: true,
    profit_covered_products: 28,
    profit_total_products: 193,
    writeoff_cost_rub: '25970.7000',
    written_units: 169.4,
    spoilage_signal: { title: 'Порча десертов', cost_rub: '11712.4000' },
  })
  expect(Math.round(financials!.sold_units!)).toBe(3121)
  expect(Math.round(financials!.sold_above_99_units!)).toBe(2933)
  expect(financials!.causes).toHaveLength(12)
  expect(actual.covered_days).toBe(7)
  expect(actual.buckets).toHaveLength(7)
  expect(forecast.total_units).toBeNull()
  expect(leaders.sold.map((row) => row.name)).toEqual([
    'Калифорния Классик',
    'Филадельфия Классик',
    'Сэндвич с креветками',
    'Салат Цезарь с курицей',
    'Сэндвич с курицей',
    'Сэндвич с ростбифом',
  ])
  expect(leaders.profit[5].name).toBe('Канзас')
  expect(leaders.revenue[5].name).toBe('Горячий Краб')
  const { items } = await api.getProducts(branch, period)
  expect(items).toHaveLength(193)
  expect(new Set(items.map((item) => item.sku)).size).toBe(193)
  const plan = (await createDemoOrders(undefined, undefined, december).getPlan(branch))!
  const orderSkus = new Map(plan.order.lines.map((line) => [line.name, line.sku]))
  const common = items.filter((item) => orderSkus.has(item.name))
  expect(common.length).toBeGreaterThan(0)
  expect(common.every((item) => orderSkus.get(item.name) === item.sku)).toBe(true)
  const detail = await api.getProduct(branch, 'demo-061', period)
  expect(detail.delivery).toEqual({
    date: '2026-12-02',
    ordered_units: 3,
    written_units: 0,
    sold_out: false,
  })
  expect(detail.financials!.profit_rub).toBe(
    items.find((row) => row.sku === detail.sku)!.profit_rub,
  )
})

test('нули, пустые периоды, прогноз и неполное покрытие остаются различимы', async () => {
  const api = demo()
  const day = { from: '2026-11-07', to: '2026-11-07' }
  const water = await api.getProduct(branch, 'report-028', day)
  expect(water.history).toEqual({
    covered_days: 1,
    total_units: 0,
    buckets: [{ ...day, sold_units: 0 }],
  })
  const { items } = await api.getProducts(branch, day)
  expect(items.find((row) => row.sku === water.sku)).toMatchObject({
    revenue_rub: '0.0000',
    sold_units: 0,
    profit_rub: null,
    change_percent: null,
  })
  const partial = { from: '2026-12-05', to: '2026-12-12' }
  const result = await api.getOverview(branch, partial)
  expect(result.actual.covered_days).toBe(2)
  expect(result.forecast.covered_days).toBe(4)
  expect(result.actual.buckets.map((bucket) => bucket.sold_units === null)).toEqual([
    false,
    true,
    true,
    true,
  ])
  expect(result.financials?.spoilage_signal).toBeNull()
  expect(
    (await api.getProducts(branch, partial)).items.every((row) => row.change_percent === null),
  ).toBe(true)
  const future = { from: '2026-12-09', to: '2026-12-09' }
  const forecast = await api.getOverview(branch, future)
  expect(forecast.financials).toBeNull()
  expect(forecast.forecast.total_units).toBeCloseTo(136.63333)
  expect(forecast.actual.total_units).toBeNull()
  expect(await api.getProducts(branch, future)).toMatchObject({ mode: 'history', items: [] })
  expect(await api.getOverview(branch, { from: '2020-01-01', to: '2099-12-31' })).toMatchObject({
    financials: { covered_days: 30, revenue_rub: '3407700.0000' },
  })
})

test('в аналитике правки появляются после подтверждения и переживают смену даты заявки', async () => {
  const values = new Map<string, string>()
  const storage = {
    get length() {
      return values.size
    },
    key: (index: number) => [...values.keys()][index] ?? null,
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => {
      values.set(key, value)
    },
  }
  const orders = createDemoOrders(storage, undefined, december)
  const api = createDemoAnalytics(orders)
  const { order, options, deliveryDate } = (await orders.getPlan(branch))!
  const original = options.find((row) => row.id === 'stock')!
  const sku = 'demo-001'
  const { order: saved } = await orders.patchDraft(order.id, {
    version: order.version,
    optionId: original.id,
    quantities: { [sku]: 0 },
  })
  const period = { from: deliveryDate, to: deliveryDate }
  expect((await api.getRecommendations(branch, period)).confirmed_orders).toBe(0)
  await orders.confirm(order.id, saved.version, {
    risk_above_threshold: 'Демо',
    risk_unknown: 'Демо',
  })
  const expected = {
    confirmed_orders: 1,
    changed_orders: 1,
    changed_positions: 1,
    next_cursor: null,
    items: [
      {
        sku,
        delivery_date: deliveryDate,
        recommended_units: original.quantities[sku],
        ordered_units: 0,
        result: null,
      },
    ],
  }
  expect(await api.getRecommendations(branch, period)).toMatchObject(expected)
  const key = 'vzuh-supply-demo-v1:' + order.id
  const stored = JSON.parse(storage.getItem(key)!)
  const originalCalculation = stored.draft.calculationId
  stored.draft.calculationId = 'previous-calculation'
  storage.setItem(key, JSON.stringify(stored))
  const later = createDemoOrders(storage, undefined, new Date('2027-01-01T00:00:00Z'))
  expect(await createDemoAnalytics(later).getRecommendations(branch, period)).toMatchObject(
    expected,
  )
  delete stored.confirmedOptionQuantities
  storage.setItem(key, JSON.stringify(stored))
  expect(later.confirmedChanges(deliveryDate, deliveryDate)[0].changes).toEqual([])
  stored.draft.calculationId = originalCalculation
  storage.setItem(key, JSON.stringify(stored))
  expect(await createDemoAnalytics(later).getRecommendations(branch, period)).toMatchObject(
    expected,
  )
  expect(later.confirmedChanges('2020-01-01', '2099-12-31')).toHaveLength(1)
})

test('итоги рекомендаций включают неизменённые заявки и одинаковы на всех страницах', async () => {
  const orders = createDemoOrders(undefined, undefined, december)
  let newOrder = false
  const api = createDemoAnalytics({
    ...orders,
    confirmedChanges: () => [
      { orderId: 'original', deliveryDate: '2027-01-02', changes: [] },
      ...(newOrder ? [{ orderId: 'another', deliveryDate: '2027-01-02', changes: [] }] : []),
      {
        orderId: 'edited',
        deliveryDate: '2027-01-01',
        changes: Array.from({ length: 102 }, (_, index) => ({
          sku: 'sku-' + String(index).padStart(3, '0'),
          name: 'Позиция ' + index,
          recommended: 1,
          ordered: 2,
        })),
      },
    ],
  })
  const period = { from: '2027-01-01', to: '2027-01-02' }
  const first = await api.getRecommendations(branch, period)
  newOrder = true
  const second = await api.getRecommendations(branch, period, first.next_cursor!)
  expect(first).toMatchObject({ confirmed_orders: 2, changed_orders: 1, changed_positions: 102 })
  expect(first.items).toHaveLength(100)
  expect(second).toMatchObject({ confirmed_orders: 2, changed_positions: 102, next_cursor: null })
  expect(second.items.map((row) => row.sku)).toEqual(['sku-100', 'sku-101'])
  await expect(
    api.getRecommendations(branch, { from: period.from, to: period.from }, first.next_cursor!),
  ).rejects.toMatchObject({ code: 'invalid_cursor' })
  expect((await api.getRecommendations(branch, period)).confirmed_orders).toBe(3)
  await expect(api.getRecommendations(branch, period, first.next_cursor!)).rejects.toMatchObject({
    status: 409,
    code: 'cursor_expired',
  })
})
