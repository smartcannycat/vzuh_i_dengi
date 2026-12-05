import { expect, test } from 'bun:test'
import { createHttp } from '../src/api/http'
import { getSession, login, logout, sessionLocation } from '../src/api/session'
import type { components } from '../src/api/manager-v1'
import type {
  OrderScreenPatchResponse,
  OrderScreenResponse,
  ScreenAssessment,
} from '../src/api/order-screen'
import { orderCsv } from '../src/orders/exportOrder'
import { createHttpOrders } from '../src/orders/httpOrders'
import { useSupplyOrder } from '../src/orders/useSupplyOrder'

const quantities: Record<string, number> = { roll: 8, rice: 0, soup: 1 }
const editedQuantities: Record<string, number> = { ...quantities, roll: 0, rice: 2 }
const estimates = {
  roll: { mean_shortage_units: 1.25, mean_waste_units: 0, explanation: 'Дефицит после уценки' },
  rice: { mean_shortage_units: null, mean_waste_units: null, explanation: null },
  soup: { mean_shortage_units: 0, mean_waste_units: 0, explanation: null },
}
const assessment: ScreenAssessment = {
  mean_revenue_rub: '123.4500',
  mean_margin_rub: '0.0000',
  mean_waste_cost_rub: null,
  mean_potential_revenue_rub: '130.0000',
  mean_lost_revenue_rub: '6.5500',
  shortages: { roll: 2, rice: null },
  requires_reason: false,
  requires_unknown_risk_reason: true,
  dish_estimates: estimates,
}
const dishes = [
  {
    sku: 'roll',
    name: 'Ролл',
    category: 'Роллы',
    workshop_id: 'TO_GO',
    popular: true,
    cost_is_estimated: false,
    demand_units_per_day: 0,
    available_stock_units: 0,
    shelf_life_hours: 14.5,
  },
  {
    sku: 'rice',
    name: 'Рис',
    category: null,
    workshop_id: 'TO_GO',
    popular: true,
    cost_is_estimated: true,
    demand_units_per_day: null,
    available_stock_units: null,
    shelf_life_hours: null,
  },
  {
    sku: 'soup',
    name: 'Суп',
    category: 'Супы',
    workshop_id: 'FACTORY',
    popular: false,
    cost_is_estimated: false,
    demand_units_per_day: 1,
    available_stock_units: 6,
    shelf_life_hours: 14,
  },
]
const snapshot: OrderScreenResponse['order'] = {
  order_id: 'order/1',
  branch_id: 'b/1',
  version: 4,
  calculation_id: 'calc-1',
  order_date: '2026-01-31',
  delivery_date: '2026-02-01',
  timezone: 'Asia/Vladivostok',
  status: 'draft',
  quantities,
  items: dishes.map(({ sku, name, category, workshop_id, popular, cost_is_estimated }) => ({
    sku,
    name,
    category,
    workshop_id,
    popular,
    cost_is_estimated,
    workshop_name: workshop_id,
    quantity: quantities[sku],
    option_quantity: quantities[sku],
    recommended_quantity: quantities[sku],
    price_kopecks: null,
    cost_kopecks: null,
    markdown_discount_bps: null,
    markdown_at: null,
    markdown_price_kopecks: null,
    expires_at: null,
    assessment: null,
  })),
  confirmed_at: null,
  submissions: [],
}
const option = { quantities, assessment }
const plan: OrderScreenResponse = {
  order: snapshot,
  branch_name: 'Филиал',
  as_of: '2026-01-31T12:00:00+10:00',
  data_version: 'data-1',
  rules_version: 'rules-1',
  scenario_count: 20,
  max_shortages: 2,
  dishes,
  workshops: { TO_GO: 'Цех роллов', FACTORY: 'Фабрика' },
  submission_windows: { TO_GO: null, FACTORY: null },
  options: { stock: option, lean: option, balance: option },
  recommended_id: 'balance',
  equivalent_ids: [],
  reason_code: 'highest_margin',
  option_id: 'balance',
  assessment,
  warnings: ['Текущий риск'],
  explanation: 'Оценка на дату поставки',
  data_mode: 'demo',
  delivery_time: null,
  delivery_times_by_workshop: { TO_GO: '09:00', FACTORY: '11:30' },
  comparison_periods: (
    [
      { days: 1, start_date: '2026-01-30' },
      { days: 7, start_date: '2026-01-24' },
      { days: 30, start_date: '2026-01-01' },
    ] as const
  ).map(({ days, start_date }) => ({
    days,
    start_date,
    end_date: '2026-01-30',
    demand_units_per_day: { roll: 0, rice: null, soup: days },
    ordered_units_per_day: { roll: 0, rice: null, soup: days },
  })),
  demand_factors: [
    {
      factor_id: 'event-1',
      kind: 'event',
      name: 'Событие',
      start_date: '2026-01-30',
      end_date: '2026-02-04',
      sku: 'roll',
      impact_units: -2,
    },
    {
      factor_id: 'event-2',
      kind: 'weather',
      name: 'Погода',
      start_date: '2026-02-01',
      end_date: '2026-02-01',
      sku: null,
      impact_units: 0,
    },
  ],
  last_edit: null,
}
const edited: OrderScreenPatchResponse = {
  ...plan,
  order: {
    ...snapshot,
    version: 5,
    quantities: editedQuantities,
    items: snapshot.items.map((item) => ({ ...item, quantity: editedQuantities[item.sku] })),
  },
  assessment: {
    ...assessment,
    shortages: { roll: 3, rice: null },
    requires_reason: true,
  },
  before: assessment,
  last_edit: { before_version: 4, before_assessment: assessment, before_warnings: ['До правки'] },
}
const confirmed: OrderScreenResponse['order'] = {
  ...snapshot,
  version: 5,
  status: 'confirmed',
  confirmed_at: '2026-01-31T12:03:00+10:00',
  submissions: [
    {
      workshop_id: 'TO_GO',
      submission_id: 'submission-1',
      document_ref: null,
      document_number: null,
      status: 'queued',
      error_code: null,
    },
    {
      workshop_id: 'FACTORY',
      submission_id: 'submission-2',
      document_ref: '/document/2',
      document_number: '2',
      status: 'registered',
      error_code: null,
    },
  ],
}

type Schemas = components['schemas']
const standAssessment: Schemas['Assessment'] = {
  mean_revenue_rub: '123.4500',
  mean_margin_rub: '0.0000',
  mean_waste_cost_rub: null,
  shortages: assessment.shortages,
  requires_reason: false,
  requires_unknown_risk_reason: true,
}
const standOption = { quantities, assessment: standAssessment }
const standPlan: Schemas['PlanResponse'] = {
  order: {
    ...snapshot,
    items: snapshot.items.map((item) =>
      item.sku === 'roll'
        ? {
            ...item,
            assessment: {
              mean_full_price_sales: '8.00',
              mean_discount_sales: '0.00',
              mean_waste_units: '0.00',
              mean_revenue_rub: '123.4500',
              mean_margin_rub: '0.0000',
              batch_cost_rub: '123.4500',
              mean_waste_cost_rub: '0.0000',
              shortage_count: 2,
              shortage_rate: '0.10',
              risk_status: 'within_limit',
            },
          }
        : item,
    ),
  },
  branch_name: plan.branch_name,
  as_of: plan.as_of,
  data_version: 'manager-demo-v1',
  rules_version: plan.rules_version,
  scenario_count: 20,
  max_shortages: 2,
  dishes: dishes.map(({ sku, name, workshop_id, popular, cost_is_estimated }) => ({
    sku,
    name,
    workshop_id,
    popular,
    cost_is_estimated,
  })),
  workshops: plan.workshops,
  submission_windows: plan.submission_windows,
  options: { lean: standOption, balance: standOption, stock: standOption },
  recommended_id: 'balance',
  equivalent_ids: [],
  reason_code: 'highest_margin',
  option_id: 'balance',
  assessment: standAssessment,
  warnings: plan.warnings,
  explanation: plan.explanation,
}
const standEdited: Schemas['PatchResponse'] = {
  ...standPlan,
  order: edited.order,
  assessment: { ...standAssessment, mean_margin_rub: '1.0000', requires_reason: true },
  before: standAssessment,
  before_items: {},
}

test('план и правка стенда читаются без полей расширенного контракта', async () => {
  const api = createHttpOrders(
    createHttp(async (_, init) =>
      Response.json(init?.method === 'PATCH' ? standEdited : standPlan),
    ),
  )
  const initial = await api.getPlan('b/1')
  expect(initial).toMatchObject({
    dataMode: 'demo',
    snapshotAvailable: true,
    deliveryTime: null,
    comparisonPeriods: [],
    factors: null,
  })
  expect(initial?.order.metrics).toMatchObject({
    margin: '0.0000',
    lostRevenue: null,
    potentialRevenue: null,
  })
  expect(initial?.order.lines[0]).toMatchObject({
    name: 'Ролл',
    availableStock: null,
    expectedWaste: 0,
    risk: 'within_threshold',
  })
  expect(initial?.order.lines[1].risk).toBe('unknown')
  const result = await api.patchDraft('order/1', {
    version: 4,
    optionId: 'balance',
    quantities: { roll: 0, rice: 2 },
  })
  expect(result.order).toMatchObject({
    version: 5,
    manualQuantities: { roll: 0, rice: 2 },
    previousMetrics: { margin: '0.0000' },
    metrics: { margin: '1.0000' },
    reasonKinds: ['risk_above_threshold', 'risk_unknown'],
  })
})

test('при конфликте текущий план восстанавливается по ID с сохранением ручного нуля', async () => {
  let latest: Schemas['PlanResponse'] = standPlan
  let branchPlan: Schemas['PlanResponse'] | null = standPlan
  const writes: unknown[] = []
  const api = createHttpOrders(
    createHttp(async (url, init) => {
      if (init?.method === 'PATCH') {
        writes.push(JSON.parse(String(init.body)))
        return writes.length === 1
          ? Response.json({ code: 'stale_version' }, { status: 409 })
          : Response.json({
              ...standEdited,
              order: {
                ...standEdited.order,
                version: 6,
                quantities: { ...quantities, roll: 0, rice: 2 },
              },
            })
      }
      if (String(url) === '/api/v1/orders/order%2F1/plan') {
        return new Response('Not found', { status: 404 })
      }
      if (String(url) === '/api/v1/orders/order%2F1') return Response.json(latest.order)
      expect(url).toBe('/api/v1/branches/b%2F1/plan')
      return branchPlan
        ? Response.json(branchPlan)
        : Response.json({ code: 'plan_not_ready' }, { status: 409 })
    }),
  )
  const flow = useSupplyOrder(api, '', 'order/1')
  await flow.load()
  expect(flow.plan.value?.snapshotAvailable).toBe(true)
  flow.setQuantity('roll', '0')
  latest = {
    ...standPlan,
    order: {
      ...snapshot,
      version: 5,
      quantities: { ...quantities, rice: 2 },
      items: snapshot.items.map((item) => (item.sku === 'rice' ? { ...item, quantity: 2 } : item)),
    },
  }
  branchPlan = null
  await flow.openReview()
  expect(flow.conflict.value).toMatchObject({ version: 5, compatible: false, needsPlan: true })
  expect(flow.pending.value).toEqual({ roll: '0' })

  branchPlan = latest
  await flow.refreshOrder()
  expect(flow.conflict.value).toMatchObject({ version: 5, compatible: true })
  expect(flow.pending.value).toEqual({ roll: '0' })
  flow.keepChanges()
  await flow.openReview()
  expect(writes).toEqual([
    { version: 4, option_id: 'balance', quantities: { roll: 0 } },
    { version: 5, option_id: 'balance', quantities: { roll: 0 } },
  ])
  expect(flow.review.value).toBe(true)
  expect(flow.order.value?.quantities).toEqual({ roll: 0, rice: 2, soup: 1 })
})

test('чтение, PATCH и подтверждение используют формы и пути расширенного API', async () => {
  const calls: unknown[] = []
  const accepted = { ...confirmed, quantities: editedQuantities, items: edited.order.items }
  const replies = [
    Response.json(plan),
    Response.json(plan),
    Response.json(snapshot),
    Response.json(edited),
    Response.json(accepted, { status: 202 }),
    Response.json(accepted),
  ]
  let csrf = 'token-before'
  const api = createHttpOrders(
    createHttp(
      async (url, init) => {
        calls.push({
          url: String(url),
          method: init?.method,
          body: init?.body,
          csrf: new Headers(init?.headers).get('X-CSRFToken'),
          credentials: init?.credentials,
        })
        return replies.shift()!
      },
      () => 'other=abc; csrftoken=' + csrf,
    ),
  )
  const result = await api.getPlan('b/1')
  expect(result?.dataMode).toBe('demo')
  expect(result?.timezone).toBe('Asia/Vladivostok')
  expect(result?.order.lines.map((line) => line.availableStock)).toEqual([0, null, 6])
  expect(result?.order.lines.map((line) => line.risk)).toEqual([
    'within_threshold',
    'unknown',
    null,
  ])
  expect(result?.order.lines[0]).toMatchObject({
    demand: 0,
    baselineDemand: { 1: 0, 7: 0, 30: 0 },
    shelfHours: 14.5,
    expectedShortage: 1.25,
    expectedWaste: 0,
  })
  expect(result?.order.lines[1].baselineDemand[7]).toBeNull()
  expect(result?.comparisonPeriods[1].orderQuantities).toEqual({ roll: 0, rice: null, soup: 7 })
  expect(result?.factors?.map((factor) => factor.impact)).toEqual([-2, 0])
  expect(result?.order.metrics).toEqual({
    revenue: '123.4500',
    margin: '0.0000',
    wasteCost: null,
    potentialRevenue: '130.0000',
    lostRevenue: '6.5500',
  })
  expect(result?.deliveryDate).toBe('2026-02-01')
  expect(result?.options.map(({ id }) => id)).toEqual(['lean', 'balance', 'stock'])
  expect((await api.getOrderPlan('order/1')).order.id).toBe('order/1')
  expect((await api.getOrder('order/1')).version).toBe(4)

  const saved = await api.patchDraft('order/1', {
    version: 4,
    optionId: 'balance',
    quantities: { roll: 0, rice: 2 },
  })
  expect(saved.order).toMatchObject({
    version: 5,
    quantities: editedQuantities,
    manualQuantities: { roll: 0, rice: 2 },
    previousMetrics: { margin: '0.0000' },
    previousWarnings: ['До правки'],
    reasonKinds: ['risk_above_threshold', 'risk_unknown'],
  })
  expect(saved.order.lines[0].risk).toBe('above_threshold')
  csrf = 'token-after'
  const final = await api.confirm('order/1', 5, {
    risk_above_threshold: 'Проверили остаток',
    risk_unknown: 'Есть резерв',
  })
  expect(final.submissions.map(({ status }) => status)).toEqual(['queued', 'registered'])
  expect((await api.confirm('order/1', 5)).submissions).toEqual(final.submissions)
  expect(calls).toEqual([
    {
      url: '/api/v1/branches/b%2F1/plan',
      method: 'GET',
      body: undefined,
      csrf: null,
      credentials: 'same-origin',
    },
    {
      url: '/api/v1/orders/order%2F1/plan',
      method: 'GET',
      body: undefined,
      csrf: null,
      credentials: 'same-origin',
    },
    {
      url: '/api/v1/orders/order%2F1',
      method: 'GET',
      body: undefined,
      csrf: null,
      credentials: 'same-origin',
    },
    {
      url: '/api/v1/orders/order%2F1',
      method: 'PATCH',
      body: JSON.stringify({ version: 4, option_id: 'balance', quantities: { roll: 0, rice: 2 } }),
      csrf: 'token-before',
      credentials: 'same-origin',
    },
    {
      url: '/api/v1/orders/order%2F1/confirm',
      method: 'POST',
      body: JSON.stringify({
        version: 5,
        reason: 'Проверили остаток',
        unknown_risk_reason: 'Есть резерв',
      }),
      csrf: 'token-after',
      credentials: 'same-origin',
    },
    {
      url: '/api/v1/orders/order%2F1/confirm',
      method: 'POST',
      body: JSON.stringify({ version: 5 }),
      csrf: 'token-after',
      credentials: 'same-origin',
    },
  ])
})

test('постоянная ссылка использует снимок заказа и время цехов для CSV', async () => {
  const api = createHttpOrders(
    createHttp(async () =>
      Response.json({
        ...plan,
        order: confirmed,
        demand_factors: null,
        delivery_times_by_workshop: { TO_GO: '09:00', FACTORY: null },
      }),
    ),
  )
  const result = await api.getOrderPlan('order/1')
  expect(result.factors).toBeNull()
  expect(result.deliveryTime).toBeNull()
  expect(orderCsv(result)).toContain('"09:00";"Цех роллов";"Ролл";"8"')
  expect(orderCsv(result)).toContain('"";"Фабрика";"Суп";"1"')
})

test('PATCH принимает пустой черновик, прямое подтверждение отклоняется', async () => {
  const zero = { roll: 0, rice: 0, soup: 0 }
  const api = createHttpOrders(
    createHttp(async (_, init) =>
      init?.method === 'PATCH'
        ? Response.json({
            ...edited,
            order: {
              ...edited.order,
              quantities: zero,
              items: edited.order.items.map((item) => ({ ...item, quantity: 0 })),
            },
          })
        : Response.json({ code: 'empty_order' }, { status: 422 }),
    ),
  )
  const result = await api.patchDraft('order/1', {
    version: 4,
    optionId: 'balance',
    quantities: zero,
  })
  expect(result.order).toMatchObject({
    status: 'draft',
    quantities: zero,
    manualQuantities: { roll: 0, soup: 0 },
  })
  await expect(api.confirm('order/1', 5)).rejects.toMatchObject({
    status: 422,
    code: 'empty_order',
  })
})

test('на старом стенде сохраняются состав и статусы прошлой заявки', async () => {
  const paths: string[] = []
  const api = createHttpOrders(
    createHttp(async (url) => {
      paths.push(String(url))
      if (String(url).startsWith('/api/v1/branches/')) {
        return Response.json({ ...standPlan, order: { ...snapshot, order_id: 'another-order' } })
      }
      return String(url).endsWith('/plan')
        ? new Response('Not found', { status: 404 })
        : Response.json(confirmed)
    }),
  )
  const result = await api.getOrderPlan('order/1')
  expect(paths).toEqual([
    '/api/v1/orders/order%2F1/plan',
    '/api/v1/orders/order%2F1',
    '/api/v1/branches/b%2F1/plan',
  ])
  expect(result.snapshotAvailable).toBe(false)
  expect(result.order).toMatchObject({ id: 'order/1', status: 'confirmed', quantities })
  expect(result.order.lines.map(({ name }) => name)).toEqual(['Ролл', 'Рис', 'Суп'])
  expect(result.order.submissions).toHaveLength(2)
  expect(orderCsv(result)).toBeNull()
})

test('даты читаются по филиалу, а уточнённый ноль переживает потерю ответа пересчёта', async () => {
  const datedPlan = {
    ...plan,
    can_edit: true,
    dishes: plan.dishes.map((dish) => ({
      ...dish,
      can_edit_stock: dish.sku === 'roll',
      stock_override_units: null,
    })),
  }
  const updated = {
    ...datedPlan,
    order: { ...snapshot, version: 5, calculation_id: 'calc-2' },
    dishes: datedPlan.dishes.map((dish) =>
      dish.sku === 'roll' ? { ...dish, stock_override_units: 0 } : dish,
    ),
  }
  let patched = false
  const range = { from: snapshot.delivery_date, to: snapshot.delivery_date }
  const api = createHttpOrders(
    createHttp(async (url, init) => {
      const path = String(url)
      if (path.includes('/orders?'))
        return Response.json({
          branch_id: snapshot.branch_id,
          timezone: snapshot.timezone,
          period: range,
          next_cursor: null,
          items: [
            {
              order_id: snapshot.order_id,
              order_date: snapshot.order_date,
              delivery_date: snapshot.delivery_date,
              version: snapshot.version,
              status: 'draft',
            },
          ],
        })
      if (init?.method === 'PATCH') {
        expect(JSON.parse(String(init.body))).toEqual({
          version: 4,
          option_id: 'balance',
          quantities: {},
          stock_overrides: { roll: 0 },
        })
        patched = true
        throw new Error('Потерян ответ')
      }
      return Response.json(patched ? updated : datedPlan)
    }),
  )
  const dates = await api.getOrderDates!(snapshot.branch_id, range)
  const flow = useSupplyOrder(api, snapshot.branch_id)
  await flow.load(dates.items[0].order_id)
  flow.setStock('roll', '0')
  await flow.recalculateStock()
  expect(flow.order.value?.calculationId).toBe('calc-2')
  expect(flow.order.value?.lines[0].stockOverride).toBe(0)
  expect(flow.hasPending.value).toBe(false)
})

test('при потере ответа добавление фактора повторяется с прежним ключом и версией', async () => {
  const bodies: unknown[] = []
  const api = createHttpOrders(
    createHttp(async (url, init) => {
      if (init?.method !== 'POST') return Response.json({ ...plan, can_edit: true })
      expect(String(url)).toBe('/api/v1/orders/order%2F1/demand-factors')
      bodies.push(JSON.parse(String(init.body)))
      if (bodies.length === 1) throw new Error('Потерян ответ')
      return Response.json({
        factor_id: 'fair',
        plan: {
          ...plan,
          can_edit: true,
          order: { ...snapshot, version: 5, calculation_id: 'calc-2' },
        },
      })
    }),
  )
  const flow = useSupplyOrder(api, snapshot.branch_id)
  await flow.load()
  const factor = {
    kind: 'event' as const,
    name: 'Ярмарка',
    sku: null,
    start: snapshot.delivery_date,
    end: snapshot.delivery_date,
  }
  expect(await flow.addDemandFactor(factor)).toBe(false)
  expect(await flow.addDemandFactor(factor)).toBe(true)
  expect(bodies[0]).toEqual(bodies[1])
  expect(flow.order.value?.version).toBe(5)
})

test('при отсутствии снимка читаются только краткие данные того же заказа', async () => {
  const paths: string[] = []
  const api = createHttpOrders(
    createHttp(async (url) => {
      paths.push(String(url))
      return String(url).endsWith('/plan')
        ? Response.json({ code: 'plan_snapshot_unavailable' }, { status: 409 })
        : Response.json(confirmed)
    }),
  )
  const result = await api.getOrderPlan('order/1')
  expect(paths).toEqual(['/api/v1/orders/order%2F1/plan', '/api/v1/orders/order%2F1'])
  expect(result.snapshotAvailable).toBe(false)
  expect(result.order).toMatchObject({ status: 'confirmed', lines: [], quantities })
  expect(result.order.submissions).toHaveLength(2)
  expect(orderCsv(result)).toBeNull()
})

test('после входа по постоянной ссылке открывается исходный заказ', async () => {
  const paths: string[] = []
  let cookie = ''
  let authenticated = false
  const credentials = { username: 'test-manager', password: 'test-password' }
  const signedIn = {
    username: credentials.username,
    role: 'manager',
    branches: [{ branch_id: snapshot.branch_id, name: 'Филиал', timezone: 'Asia/Vladivostok' }],
  }
  const signedOut = { username: null, role: null, branches: [] }
  const request = createHttp(
    async (url, init) => {
      paths.push(String(url))
      switch (String(url)) {
        case '/api/v1/session':
          if (!cookie) cookie = 'csrftoken=test-token'
          return Response.json(authenticated ? signedIn : signedOut)
        case '/api/v1/session/login':
          expect(init?.method).toBe('POST')
          expect(new Headers(init?.headers).get('X-CSRFToken')).toBe('test-token')
          expect(JSON.parse(String(init?.body))).toEqual(credentials)
          authenticated = true
          cookie = 'csrftoken=rotated-token'
          return Response.json(signedIn)
        case '/api/v1/session/logout':
          expect(init?.method).toBe('POST')
          expect(new Headers(init?.headers).get('X-CSRFToken')).toBe('rotated-token')
          authenticated = false
          return Response.json(signedOut)
        default:
          return authenticated ? Response.json(plan) : Response.json({}, { status: 401 })
      }
    },
    () => cookie,
  )
  const flow = useSupplyOrder(createHttpOrders(request), '', snapshot.order_id)
  await flow.load()
  expect(flow.accessIssue.value).toBe('login')
  expect(await login(credentials, request)).toEqual(signedIn)
  await flow.restoreAccess()
  expect(flow.accessIssue.value).toBeNull()
  expect(flow.order.value?.id).toBe(snapshot.order_id)
  expect(await getSession(request)).toEqual(signedIn)
  await logout(request)
  expect(await getSession(request)).toEqual(signedOut)
  expect(paths).toEqual([
    '/api/v1/orders/order%2F1/plan',
    '/api/v1/session',
    '/api/v1/session/login',
    '/api/v1/orders/order%2F1/plan',
    '/api/v1/session',
    '/api/v1/session/logout',
    '/api/v1/session',
  ])
})

test('первая авторизация сохраняет ссылку, смена менеджера очищает предыдущую заявку', () => {
  const link = 'http://localhost/?branch=first&order=123&lang=ru#overview'
  const guest = { username: null, role: null, branches: [] }
  const first = { username: 'first', role: 'manager' as const, branches: [] }
  const second = { username: 'second', role: 'manager' as const, branches: [] }
  expect(sessionLocation(link, undefined, first).href).toBe(link)
  expect(sessionLocation(link, guest, first).href).toBe(link)
  expect(sessionLocation(link, first, first).href).toBe(link)
  const afterLogout = sessionLocation(link, first, guest).href
  expect(afterLogout).toBe('http://localhost/?lang=ru#overview')
  expect(sessionLocation(afterLogout, guest, second).href).toBe(afterLogout)
  expect(sessionLocation(link, first, second).href).toBe(afterLogout)
})

test('сессия сохраняет роль администратора и отклоняет неизвестную роль', async () => {
  const session = { username: 'operator', role: 'administrator', branches: [] }
  const request = createHttp(async () => Response.json(session))
  expect(await getSession(request)).toEqual(session)
  session.role = 'unknown'
  await expect(getSession(request)).rejects.toMatchObject({ code: 'invalid_response' })
})

test('выход завершён при истёкшей сессии, а ошибку сервера можно повторить', async () => {
  let status = 503
  const request = createHttp(async () => Response.json({}, { status }))
  await expect(logout(request)).rejects.toMatchObject({ status: 503 })
  status = 401
  await expect(logout(request)).resolves.toBeUndefined()
})

test('истёкшая сессия сохраняет ручной ноль до восстановления доступа', async () => {
  let status = 200
  let writes = 0
  const api = createHttpOrders(
    createHttp(async (url, init) => {
      if (init?.method === 'PATCH') {
        writes++
        return Response.json({}, { status: 401 })
      }
      if (status === 403) return Response.json({ code: 'branch_access_denied' }, { status })
      return Response.json(String(url).endsWith('/plan') ? plan : snapshot)
    }),
  )
  const flow = useSupplyOrder(api, snapshot.branch_id)
  await flow.load()
  flow.setQuantity('roll', '0')
  await flow.openReview()
  expect(flow.accessIssue.value).toBe('login')
  status = 403
  await flow.restoreAccess()
  expect(flow.accessIssue.value).toBe('denied')
  expect(flow.error.value).toContain('Нет доступа')
  status = 200
  await flow.restoreAccess()
  expect(flow.accessIssue.value).toBeNull()
  expect(flow.pending.value).toEqual({ roll: '0' })
  expect(writes).toBe(1)
})

test('порции рекомендации независимы от выбора менеджера', async () => {
  const lean = { ...option, quantities: { ...quantities, roll: 3 } }
  const data = { ...plan, option_id: 'lean', options: { ...plan.options, lean } }
  let recommendedId: string | null = 'balance'
  const api = createHttpOrders(
    createHttp(async () =>
      Response.json({
        ...data,
        recommended_id: recommendedId,
      }),
    ),
  )
  const flow = useSupplyOrder(api, snapshot.branch_id)
  await flow.load()
  expect(flow.selected.value?.quantities.roll).toBe(3)
  expect(flow.recommended.value?.quantities.roll).toBe(8)
  recommendedId = null
  await flow.load()
  expect(flow.recommended.value).toBeUndefined()
  expect(flow.selected.value?.quantities.roll).toBe(3)
})

test('план не готов, нет доступа и нарушена схема ответа', async () => {
  const empty = createHttpOrders(
    createHttp(async () => Response.json({ code: 'plan_not_ready' }, { status: 409 })),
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
        dishes: [{ ...dishes[0], available_stock_units: -1 }, ...dishes.slice(1)],
      }),
    ),
  )
  await expect(invalid.getPlan('b/1')).rejects.toMatchObject({ code: 'invalid_response' })
  const wrongOrder = createHttpOrders(
    createHttp(async () => Response.json({ ...confirmed, order_id: 'other' })),
  )
  await expect(wrongOrder.confirm('order/1', 5)).rejects.toMatchObject({ code: 'invalid_response' })
})

test('временный сбой повторяет GET, а отказ в доступе завершает чтение', async () => {
  let reads = 0
  const api = createHttpOrders(
    createHttp(async () => {
      reads++
      if (reads === 1) return Response.json({ code: 'unavailable' }, { status: 503 })
      return Response.json({ code: 'branch_access_denied' }, { status: 403 })
    }),
  )
  await expect(api.getPlan('b/1')).rejects.toMatchObject({ code: 'branch_access_denied' })
  expect(reads).toBe(2)
})

test('ошибка операции сохраняет цех и затронутые блюда', async () => {
  const api = createHttpOrders(
    createHttp(async () =>
      Response.json(
        {
          code: 'window_closed',
          skus: ['roll'],
          workshop_id: 'TO_GO',
        },
        { status: 409 },
      ),
    ),
  )
  await expect(api.confirm('order/1', 5)).rejects.toMatchObject({
    code: 'window_closed',
    rejection: { skus: ['roll'], workshopId: 'TO_GO' },
  })
})
