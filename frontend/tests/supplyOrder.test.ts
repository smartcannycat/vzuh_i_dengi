import { expect, test } from 'bun:test'
import { createServer } from 'vite'
import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { ApiError } from '../src/api/http'
import { orderCsv } from '../src/orders/exportOrder'
import { deviationForDisplay, orderLineWarning } from '../src/orders/format'
import type { OrderPlan, OrdersApi, ReasonKind } from '../src/orders/types'
import { useSupplyOrder } from '../src/orders/useSupplyOrder'
import { workshopName, workshopTotals } from '../src/orders/workshops'

const branch = 'test-branch'
const firstSku = 'sku-a'
const secondSku = 'sku-b'

function planFixture(): OrderPlan {
  const metrics = {
    revenue: '100.0000',
    margin: '50.0000',
    lostRevenue: null,
    wasteCost: null,
    potentialRevenue: null,
  }
  const quantities = { [firstSku]: 9, [secondSku]: 4 }
  return {
    branchId: branch,
    branchName: 'Точка',
    orderDate: '2026-01-31',
    deliveryDate: '2026-02-01',
    deliveryTime: null,
    deliveryTimesByWorkshop: { factory: '11:30' },
    timezone: 'Asia/Vladivostok',
    snapshotAvailable: true,
    asOf: null,
    workshops: { factory: 'Фабрика' },
    options: [
      { id: 'balance', label: 'Баланс', quantities, metrics },
      { id: 'stock', label: 'Запас', quantities: { [firstSku]: 12, [secondSku]: 6 }, metrics },
    ],
    recommendedId: 'balance',
    recommendationReason: null,
    comparisonPeriods: [],
    factors: null,
    order: {
      id: 'order-1',
      version: 1,
      calculationId: 'calculation-1',
      status: 'draft',
      optionId: 'balance',
      quantities,
      manualQuantities: {},
      lines: [firstSku, secondSku].map((sku, index) => ({
        sku,
        name: ['Ролл', 'Сэндвич'][index],
        category: null,
        workshopId: 'factory',
        availableStock: null,
        demand: null,
        baselineDemand: {},
        shelfHours: null,
        expectedShortage: null,
        expectedWaste: null,
        risk: null,
        explanation: null,
      })),
      metrics,
      previousMetrics: null,
      previousWarnings: null,
      warnings: [],
      reasonKinds: [],
      submissions: [],
    },
  }
}

function stubOrders(reasonKinds: ReasonKind[] = []): OrdersApi {
  let plan = planFixture()
  plan.order.reasonKinds = reasonKinds
  return {
    async getPlan() {
      return plan
    },
    async getOrderPlan() {
      return plan
    },
    async getOrder() {
      return plan.order
    },
    async patchDraft(_, patch) {
      const current = plan.order
      if (patch.version !== current.version) throw new ApiError(409, 'stale_version')
      const option = plan.options.find(({ id }) => id === patch.optionId)!
      const base = patch.optionId === current.optionId ? current.quantities : option.quantities
      const quantities = { ...base, ...patch.quantities }
      plan = {
        ...plan,
        order: {
          ...current,
          version: current.version + 1,
          optionId: patch.optionId,
          quantities,
          manualQuantities: Object.fromEntries(
            Object.entries(quantities).filter(
              ([sku, quantity]) => quantity !== option.quantities[sku],
            ),
          ),
        },
      }
      return plan
    },
    async confirm() {
      plan = { ...plan, order: { ...plan.order, status: 'confirmed' } }
      return plan.order
    },
  }
}

test('управляющий может открыть заявку выбранного филиала только для просмотра', async () => {
  const api = stubOrders()
  const flow = useSupplyOrder(api, branch, 'order-1', true)
  await flow.load()
  expect(flow.order.value?.id).toBe('order-1')

  flow.setQuantity(firstSku, '12')
  await flow.switchOption('stock')
  await flow.openReview()
  await flow.confirm()

  expect(flow.pending.value).toEqual({})
  expect(flow.order.value?.version).toBe(1)
  expect(flow.order.value?.status).toBe('draft')
  expect(flow.review.value).toBe(false)
})

test('заявка по ссылке должна относиться к выбранному филиалу', async () => {
  for (const readOnly of [false, true]) {
    const flow = useSupplyOrder(stubOrders(), 'another-branch', 'order-1', readOnly)
    await flow.load()
    expect(flow.plan.value).toBeNull()
    expect(flow.accessIssue.value).toBe('denied')
  }

  const legacy = useSupplyOrder(stubOrders(), '', 'order-1')
  await legacy.load()
  expect(legacy.plan.value?.branchId).toBe(branch)
})

test('дата поставки открывает список заявок и сохраняет время доставки в шапке', async () => {
  const vite = await createServer({
    optimizeDeps: { noDiscovery: true },
    server: { middlewareMode: true, hmr: false, watch: null },
  })

  try {
    const { default: OrderDates } = await vite.ssrLoadModule(
      '/src/orders/components/OrderDates.vue',
    )
    const html = await renderToString(
      createSSRApp(OrderDates, {
        branchId: branch,
        deliveryDate: '2026-02-01',
        deliveryTime: '11:30',
        disabled: false,
        read: () => {
          throw new Error('Список запрашивается после открытия')
        },
      }),
    )

    expect(html).toContain('aria-haspopup="dialog"')
    expect(html).toContain('aria-label="Выбрать дату поставки, 1 февраля 2026 · к 11:30"')
    expect(html).toContain('<time datetime="2026-02-01">1 февраля 2026 · к 11:30</time>')
  } finally {
    await vite.close()
  }
})

test('карточки показывают финансовый результат без детализации риска дефицита', async () => {
  const plan = planFixture()
  plan.options[0].risk = {
    scenarios: 20,
    limit: 2,
    shortages: { [firstSku]: 3, [secondSku]: null },
  }
  const vite = await createServer({
    optimizeDeps: { noDiscovery: true },
    server: { middlewareMode: true, hmr: false, watch: null },
  })

  try {
    const { default: ForecastOptions } = await vite.ssrLoadModule(
      '/src/orders/components/ForecastOptions.vue',
    )
    const html = await renderToString(
      createSSRApp(ForecastOptions, { plan, quantities: plan.order.quantities, locked: false }),
    )

    expect(html).toContain('Финансовый результат')
    expect(html).not.toContain('Риск дефицита')
  } finally {
    await vite.close()
  }
})

test('таблица сравнивает спрос с продажами за выбранный период', async () => {
  const plan = planFixture()
  plan.comparisonPeriods = [
    { days: 1, start: '2026-01-30', end: '2026-01-30', orderQuantities: {} },
    { days: 7, start: '2026-01-24', end: '2026-01-30', orderQuantities: {} },
  ]
  Object.assign(plan.order.lines[0], { demand: 8, baselineDemand: { 1: 0, 7: 6.5 } })
  const vite = await createServer({
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true, include: [] },
    logLevel: 'error',
  })
  try {
    const { default: OrderItems } = await vite.ssrLoadModule(
      '/src/orders/components/OrderItems.vue',
    )
    const render = (periodDays: 1 | 7) =>
      renderToString(
        createSSRApp(OrderItems, {
          plan,
          periodDays,
          pending: {},
          pendingStock: {},
          invalidSkus: [],
          invalidStockSkus: [],
          locked: false,
        }),
      )

    const week = await render(7)
    expect(week).toContain('Период сравнения')
    expect(week).toContain('Разница с продажами')
    expect(week).toContain('title="Средние продажи · 6,5 шт./день">+1,5</td>')
    expect(week).toContain('title="Недостаточно данных">Нет данных</td>')
    expect(await render(1)).toContain('title="Продажи за день · 0 шт./день">+8</td>')
  } finally {
    await vite.close()
  }
})

test('сводка объединяет порции по коду цеха и сравнивает со средним заказом при наличии данных', () => {
  const workshops = { rolls: 'Кухня', factory: 'Кухня' }
  const lines = [
    { sku: 'roll', workshopId: 'rolls', category: 'Роллы' },
    { sku: 'sauce', workshopId: 'rolls', category: 'Добавки' },
    { sku: 'soup', workshopId: 'factory', category: 'Супы' },
    { sku: 'drink', workshopId: 'drinks', category: 'Напитки' },
    { sku: 'legacy', workshopId: null, category: null },
  ]
  const totals = workshopTotals(
    lines,
    { roll: 5, sauce: 0, soup: 8, drink: 0, legacy: 2 },
    {
      days: 7,
      start: '2026-01-24',
      end: '2026-01-30',
      orderQuantities: { roll: 4.5, sauce: 0.5, soup: null, drink: 0 },
    },
  )

  expect(totals).toEqual([
    ['rolls', { quantity: 5, base: 5 }],
    ['factory', { quantity: 8, base: null }],
    ['drinks', { quantity: 0, base: 0 }],
    [null, { quantity: 2, base: null }],
  ])
  expect(totals.map(([id]) => workshopName(workshops, id))).toEqual([
    'Кухня',
    'Кухня',
    'drinks',
    'Цех неизвестен',
  ])
})

test('отклонения меньше 0,6 по модулю показаны как ноль', () => {
  expect(deviationForDisplay(0.59)).toBe(0)
  expect(deviationForDisplay(-0.59)).toBe(0)
  expect(deviationForDisplay(0.6)).toBe(0.6)
  expect(deviationForDisplay(-0.61)).toBe(-0.61)
  expect(deviationForDisplay(8, 7.41)).toBe(0)
  expect(deviationForDisplay(8, 8.59)).toBe(0)
  expect(deviationForDisplay(8, 7.4)).toBeCloseTo(0.6)
  expect(deviationForDisplay(8, 8.6)).toBeCloseTo(-0.6)
})

test('предупреждения о дефиците и списании учитывают отображаемое округление', () => {
  const line = { risk: null, expectedShortage: 0.8, expectedWaste: null }
  expect(orderLineWarning(line)).toBe('Дефицит ≈ 1 шт.')
  expect(orderLineWarning({ ...line, expectedWaste: 1.5 })).toBe('К списанию ≈ 2 шт.')
  expect(orderLineWarning({ ...line, expectedShortage: 0.49 })).toBe('')
  expect(orderLineWarning({ ...line, risk: 'unknown' })).toBe('Риск дефицита неизвестен')
})

test('смена варианта передаёт пустой набор правок и использует порции из ответа', async () => {
  const api = stubOrders()
  const flow = useSupplyOrder(
    {
      ...api,
      async patchDraft(id, patch) {
        if (patch.optionId === 'stock') expect(patch.quantities).toEqual({})
        return api.patchDraft(id, patch)
      },
    },
    branch,
  )
  await flow.load()
  flow.setQuantity(firstSku, '0')
  await flow.openReview()
  expect(flow.order.value?.manualQuantities).toEqual({ [firstSku]: 0 })
  await flow.switchOption('stock')
  expect(flow.order.value?.manualQuantities).toEqual({})
  expect(flow.order.value?.quantities).toEqual({ [firstSku]: 12, [secondSku]: 6 })
})

test('конфликт сохраняет ноль и требует заново проверить актуальную версию', async () => {
  const api = stubOrders()
  const flow = useSupplyOrder(api, branch)
  await flow.load()
  const before = flow.order.value!
  flow.setQuantity(firstSku, '0')
  await api.patchDraft(before.id, {
    version: before.version,
    optionId: before.optionId!,
    quantities: { [secondSku]: 1 },
  })
  await flow.openReview()

  expect(flow.conflict.value).toMatchObject({ compatible: true, version: 2 })
  expect(flow.pending.value[firstSku]).toBe('0')
  expect(flow.review.value).toBe(false)
  expect(flow.order.value?.quantities[firstSku]).toBeGreaterThan(0)

  flow.keepChanges()
  await flow.openReview()
  expect(flow.review.value).toBe(true)
  expect(flow.order.value?.quantities).toMatchObject({ [firstSku]: 0, [secondSku]: 1 })
  expect(flow.order.value?.version).toBe(3)
})

test('закрытие редактирования той же версии перечитывает план и сохраняет ввод', async () => {
  const base = stubOrders()
  let writes = 0
  let reads = 0
  const flow = useSupplyOrder(
    {
      ...base,
      async patchDraft() {
        writes++
        throw new ApiError(409, 'order_not_editable')
      },
      async getOrderPlan(id) {
        reads++
        return { ...(await base.getOrderPlan(id)), canEdit: false }
      },
    },
    branch,
  )
  await flow.load()
  flow.setQuantity(firstSku, '0')
  await flow.openReview()
  expect(reads).toBe(1)
  expect(flow.plan.value?.canEdit).toBe(false)
  expect(flow.pending.value[firstSku]).toBe('0')
  expect(flow.conflict.value?.compatible).toBe(false)
  flow.discardConflict()
  flow.setQuantity(firstSku, '7')
  await flow.openReview()
  expect(flow.pending.value).toEqual({})
  expect(flow.review.value).toBe(false)
  expect(writes).toBe(1)
})

test('повтор фактора после разбора версии использует новый ключ и тот же ввод', async () => {
  const base = stubOrders()
  const factor = {
    kind: 'event' as const,
    name: 'Ярмарка',
    start: planFixture().deliveryDate,
    end: planFixture().deliveryDate,
    sku: null,
  }
  const attempts: string[] = []
  const flow = useSupplyOrder(
    {
      ...base,
      async saveDemandFactor(id, version, requestId, body) {
        expect(body).toEqual(factor)
        attempts.push(requestId)
        if (attempts.length === 1) {
          await base.patchDraft(id, {
            version,
            optionId: 'balance',
            quantities: { [secondSku]: 1 },
          })
          throw new ApiError(409, 'stale_version')
        }
        expect(version).toBe(2)
        return { factorId: 'festival', plan: await base.getOrderPlan(id) }
      },
    },
    branch,
  )
  await flow.load()
  expect(await flow.addDemandFactor(factor)).toBe(false)
  expect(flow.conflict.value?.version).toBe(2)
  expect(await flow.addDemandFactor(factor)).toBe(false)
  flow.keepChanges()
  expect(await flow.addDemandFactor(factor)).toBe(true)
  expect(new Set(attempts).size).toBe(2)
})

test('недоступная версия при конфликте блокирует сохранение до повторного чтения', async () => {
  const base = stubOrders()
  let unavailable = true
  const flow = useSupplyOrder(
    {
      ...base,
      getOrder: (id) => {
        if (unavailable) return Promise.reject(new ApiError(null, 'network'))
        return base.getOrder(id)
      },
    },
    branch,
  )
  await flow.load()
  const before = flow.order.value!
  flow.setQuantity(firstSku, '0')
  await base.patchDraft(before.id, {
    version: before.version,
    optionId: before.optionId!,
    quantities: { [secondSku]: 1 },
  })
  await flow.openReview()
  expect(flow.conflict.value?.pendingCheck).toBe(true)
  expect(flow.pending.value[firstSku]).toBe('0')
  unavailable = false
  await flow.refreshOrder()
  expect(flow.conflict.value).toMatchObject({ compatible: true, version: 2 })
})

test('итог сохраняет подтверждённые порции без данных предыдущего расчёта', async () => {
  const api = stubOrders()
  const original = (await api.getPlan(branch))!
  const nextDay = {
    ...original,
    deliveryDate: '2026-02-02',
    order: { ...original.order, id: 'order-2' },
  }
  const confirmed = {
    ...original.order,
    version: original.order.version + 1,
    calculationId: 'updated-calc',
    status: 'confirmed' as const,
    quantities: { ...original.order.quantities, [firstSku]: 12 },
    manualQuantities: { [firstSku]: 12 },
    submissions: [
      { id: 'submission-1', workshopId: 'FACTORY', status: 'queued', documentRef: null },
    ],
  }
  let availablePlan = original
  let planUnavailable = false
  const flow = useSupplyOrder(
    {
      ...api,
      async getOrderPlan(id) {
        expect(id).toBe(original.order.id)
        if (planUnavailable) throw new ApiError(503, 'http')
        return availablePlan
      },
      async getOrder() {
        return confirmed
      },
      async confirm() {
        availablePlan = nextDay
        throw new ApiError(409, 'version_conflict')
      },
    },
    branch,
  )
  await flow.load()
  await flow.openReview()
  flow.reasons.value = { risk_unknown: 'Есть резерв', risk_above_threshold: 'Проверен остаток' }
  await flow.confirm()

  expect(flow.review.value).toBe(true)
  expect(flow.order.value).toMatchObject({
    status: 'confirmed',
    quantities: confirmed.quantities,
    lines: [],
    submissions: confirmed.submissions,
  })
  expect(flow.previousDraftVersion.value).toBe(original.order.version)
  expect(flow.plan.value).toMatchObject({
    deliveryDate: original.deliveryDate,
    options: [],
    recommendedId: null,
    recommendationReason: null,
    comparisonPeriods: [],
    factors: null,
    snapshotAvailable: false,
  })
  expect(flow.selected.value).toBeUndefined()
  planUnavailable = true
  await flow.refreshOrder()
  expect(flow.error.value).toBe('')
  expect(flow.order.value?.submissions).toEqual(confirmed.submissions)

  planUnavailable = false
  availablePlan = {
    ...original,
    options: original.options.map((option) => ({
      ...option,
      quantities: { ...option.quantities, [firstSku]: 10 },
    })),
    order: confirmed,
  }
  await flow.refreshOrder()
  expect(flow.order.value?.status).toBe('confirmed')
  expect(flow.selected.value?.quantities[firstSku]).toBe(10)
})

test('при неполных данных нужна выбранная причина, подтверждённая версия закрыта для правок и открывается после перезагрузки', async () => {
  const api = stubOrders(['risk_unknown'])
  const calls: unknown[] = []
  const flow = useSupplyOrder(
    {
      ...api,
      confirm(id, version, reasons) {
        calls.push(reasons)
        return api.confirm(id, version, reasons)
      },
    },
    branch,
  )
  await flow.load()
  await flow.openReview()
  await flow.confirm()
  expect(calls).toHaveLength(0)
  expect(flow.order.value?.status).toBe('draft')

  flow.reasons.value.risk_unknown = 'Проверили остатки вручную'
  await flow.confirm()
  expect(calls).toEqual([{ risk_unknown: 'Проверили остатки вручную' }])
  expect(flow.order.value?.status).toBe('confirmed')
  flow.setQuantity(firstSku, '1')
  expect(flow.pending.value).toEqual({})

  const reloaded = useSupplyOrder(api, branch, flow.order.value?.id)
  await reloaded.load()
  expect(reloaded.order.value?.status).toBe('confirmed')
})

test('проверка заявки обходится без полей комментария при обоих видах риска', async () => {
  const plan = planFixture()
  plan.recommendedId = null
  plan.recommendationReason = 'unknown_popular_risk'
  plan.order.explanation = 'Риск по ходовым блюдам неизвестен.'
  plan.order.reasonKinds = ['risk_unknown']
  const vite = await createServer({
    optimizeDeps: { noDiscovery: true },
    server: { middlewareMode: true, hmr: false, watch: null },
  })

  try {
    const { default: OrderReview } = await vite.ssrLoadModule(
      '/src/orders/components/OrderReview.vue',
    )
    const renderReview = (reasons = {}) =>
      renderToString(
        createSSRApp(OrderReview, {
          plan,
          reasons,
          previousDraftVersion: null,
          busy: false,
          error: '',
          checkingConfirmation: false,
          canViewAnalytics: false,
        }),
      )

    const html = await renderReview()
    expect(html).toContain('<select')
    expect(html).toContain('Выберите причину')
    expect(html).not.toContain('<textarea')
    expect(html).not.toContain('Риск популярного блюда неизвестен')
    expect(html).not.toContain(plan.order.explanation)

    plan.order.reasonKinds = ['risk_above_threshold', 'risk_unknown']
    plan.order.warnings = [`shortage_limit_exceeded:${firstSku}`]
    const blocked = await renderReview({ risk_unknown: 'Проверили остатки вручную' })
    expect(blocked).not.toContain('<textarea')
    expect(blocked).not.toContain('<select')
    expect(blocked).not.toContain('порога риска')
    expect(blocked).toContain('Позиции с риском нехватки')
    expect(blocked).toContain('или выберите другой вариант')
    expect(blocked).toContain('aria-describedby="supply-blocked" disabled')
  } finally {
    await vite.close()
  }
})

test('заявка с риском нехватки не отправляется на подтверждение', async () => {
  const flow = useSupplyOrder(stubOrders(['risk_above_threshold']), branch)
  await flow.load()
  await flow.openReview()
  flow.reasons.value.risk_above_threshold = 'Проверен остаток'
  await flow.confirm()
  expect(flow.order.value?.status).toBe('draft')
})

test('если ответ подтверждения потерян, черновик блокируется до ожидаемого GET и POST не повторяется', async () => {
  const base = stubOrders()
  let calls = 0
  let available = false
  const flow = useSupplyOrder(
    {
      ...base,
      async confirm(id, version, reason) {
        calls++
        await base.confirm(id, version, reason)
        throw new ApiError(null, 'network')
      },
      getOrder: (id) =>
        available ? base.getOrder(id) : Promise.reject(new ApiError(null, 'network')),
    },
    branch,
  )
  await flow.load()
  await flow.openReview()
  flow.reasons.value = { risk_unknown: 'Есть резерв', risk_above_threshold: 'Проверен остаток' }
  await flow.confirm()
  expect(flow.checkingConfirmation.value).toBe(true)
  await flow.confirm()
  expect(calls).toBe(1)
  available = true
  await flow.refreshOrder()
  expect(flow.checkingConfirmation.value).toBe(false)
  expect(flow.order.value?.status).toBe('confirmed')
})

test('после потери ответа чтение той же версии черновика разрешает повторное подтверждение', async () => {
  const base = stubOrders()
  let confirmations = 0
  let reads = 0
  const flow = useSupplyOrder(
    {
      ...base,
      async confirm(id, version, reason) {
        confirmations++
        if (confirmations === 1) throw new ApiError(null, 'network')
        return base.confirm(id, version, reason)
      },
      getOrder(id) {
        reads++
        return base.getOrder(id)
      },
    },
    branch,
  )
  await flow.load()
  await flow.openReview()
  flow.reasons.value = { risk_unknown: 'Есть резерв', risk_above_threshold: 'Проверен остаток' }
  const version = flow.order.value?.version

  await flow.confirm()

  expect(flow.order.value).toMatchObject({ status: 'draft', version })
  expect(flow.checkingConfirmation.value).toBe(false)
  expect(flow.conflict.value).toBeNull()
  expect(flow.error.value).toBe('')
  expect(flow.notice.value).toContain('Можно повторить подтверждение')
  expect(reads).toBe(1)
  expect(confirmations).toBe(1)

  await flow.openReview()
  await flow.confirm()
  expect(flow.order.value).toMatchObject({ status: 'confirmed', version })
  expect(confirmations).toBe(2)
})

test('CSV содержит только подтверждённые ненулевые порции и экранирует имена', async () => {
  const api = stubOrders()
  const plan = (await api.getPlan(branch))!
  expect(orderCsv(plan)).toBeNull()
  const { order: draft } = await api.patchDraft(plan.order.id, {
    version: 1,
    optionId: 'balance',
    quantities: { [firstSku]: 0, [secondSku]: 1 },
  })
  const csv = orderCsv({
    ...plan,
    branchName: '  =DEMO("Точка")',
    order: { ...draft, status: 'confirmed' },
  })!
  expect(csv).toStartWith('\uFEFF')
  expect(csv).not.toContain(draft.lines[0].name)
  expect(csv).toContain('"' + "'  =DEMO(" + '""Точка"")"')
  expect(csv).toContain('"' + draft.lines[1].name + '";"1";"шт."')
})

test('пустая заявка после обнуления остаётся черновиком и не отправляется', async () => {
  const api = stubOrders()
  const flow = useSupplyOrder(
    {
      ...api,
      async confirm() {
        throw new Error('Пустая заявка не должна отправляться')
      },
    },
    branch,
  )
  await flow.load()
  flow.setQuantity(firstSku, '0')
  flow.setQuantity(secondSku, '0')
  await flow.openReview()
  expect(flow.total.value).toBe(0)
  expect(flow.review.value).toBe(true)
  await flow.confirm()
  expect(flow.order.value?.status).toBe('draft')
})

test('потерянный PATCH сверяет порции по ID и не отправляет повторный запрос', async () => {
  const base = stubOrders()
  let writes = 0
  let snapshotReady = false
  let openedId = ''
  const plan = (await base.getPlan(branch))!
  const flow = useSupplyOrder(
    {
      ...base,
      async getOrderPlan(id) {
        openedId = id
        if (!snapshotReady) throw new ApiError(503, 'http')
        return base.getOrderPlan(id)
      },
      async patchDraft(id, patch) {
        writes++
        await base.patchDraft(id, patch)
        throw new ApiError(null, 'network')
      },
    },
    branch,
  )
  await flow.load()
  flow.setQuantity(firstSku, '0')
  await flow.openReview()
  expect(flow.pending.value[firstSku]).toBe('0')
  expect(flow.conflict.value?.pendingCheck).toBe(true)
  expect(openedId).toBe(plan.order.id)

  snapshotReady = true
  await flow.refreshOrder()
  expect(flow.order.value?.quantities[firstSku]).toBe(0)
  expect(flow.order.value?.version).toBe(plan.order.version + 1)
  expect(flow.pending.value).toEqual({})
  await flow.openReview()
  expect(flow.review.value).toBe(true)
  expect(writes).toBe(1)
})

test.each(['quantity', 'calculation', 'matching'] as const)(
  'потерянный PATCH остатков сверяет снимок целиком (%s)',
  async (change) => {
    const initial = planFixture()
    initial.order.lines[0].canEditStock = true
    const current = structuredClone(initial)
    current.order.version = change === 'matching' ? 2 : 3
    current.order.lines[0].stockOverride = 0
    if (change === 'quantity') {
      current.order.quantities = { ...current.order.quantities, [secondSku]: 15 }
    }
    if (change === 'calculation') current.order.calculationId = 'different-calculation'
    const flow = useSupplyOrder(
      {
        ...stubOrders(),
        async getPlan() {
          return initial
        },
        async patchDraft(_, patch) {
          expect(patch.quantities).toEqual({})
          expect(patch.stockOverrides).toEqual({ [firstSku]: 0 })
          throw new ApiError(null, 'network')
        },
        async getOrderPlan() {
          return current
        },
      },
      branch,
    )

    await flow.load()
    flow.setStock(firstSku, '0')
    await flow.openReview()

    expect(flow.review.value).toBe(change === 'matching')
    expect(flow.pendingStock.value).toEqual(change === 'matching' ? {} : { [firstSku]: '0' })
    expect(flow.conflict.value?.version).toBe(change === 'matching' ? undefined : 3)
  },
)
