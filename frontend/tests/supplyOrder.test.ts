import { expect, test } from 'bun:test'
import { ApiError } from '../src/api/http'
import { createDemoOrders } from '../src/orders/demo/demoOrders'
import { orderCsv } from '../src/orders/exportOrder'
import { deviationForDisplay, orderLineWarning } from '../src/orders/format'
import { useSupplyOrder } from '../src/orders/useSupplyOrder'

const january = new Date('2026-01-30T15:00:00Z')
const firstSku = 'demo-001'
const secondSku = 'demo-002'

function inMemoryStorage() {
  const entries = new Map<string, string>()
  return {
    getItem: (key: string) => entries.get(key) ?? null,
    setItem: (key: string, value: string) => entries.set(key, value),
  }
}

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

test('демо использует местную дату, 77 позиций и сохраняет состояние отдельно для каждой поставки', async () => {
  const storage = inMemoryStorage()
  const api = createDemoOrders(storage, undefined, january)
  const plan = (await api.getPlan('demo'))!
  expect(plan.orderDate).toBe('2026-01-31')
  expect(plan.deliveryDate).toBe('2026-02-01')
  expect(plan.order.lines.filter((line) => line.workshopId === 'TO_GO')).toHaveLength(31)
  expect(plan.order.lines.filter((line) => line.workshopId === 'FACTORY')).toHaveLength(46)
  expect(plan.order.lines[0].availableStock).toBe(0)
  expect(plan.order.lines[1].availableStock).toBeNull()

  const factors = api.addFactor(plan.order.id, {
    kind: 'offer',
    name: 'Обеденная акция',
    start: api.dates[0],
    end: api.dates[1],
    sku: firstSku,
  })
  expect(factors.at(-1)).toMatchObject({ name: 'Обеденная акция', impact: null })
  await api.patchDraft(plan.order.id, {
    version: 1,
    optionId: 'balance',
    quantities: { [firstSku]: 0 },
  })

  const reloaded = createDemoOrders(storage, undefined, january)
  expect((await reloaded.getPlan('demo'))?.order.quantities[firstSku]).toBe(0)
  expect((await reloaded.getPlan('demo', api.dates[1]))?.factors?.at(-1)?.name).toBe(
    'Обеденная акция',
  )
  expect((await reloaded.getPlan('demo', api.dates[2]))?.factors?.at(-1)?.name).toBe(
    'Обеденная акция на блюдо',
  )
  expect(
    (await reloaded.getPlan('demo', api.dates[1]))?.order.quantities[firstSku],
  ).toBeGreaterThan(0)
})

test('демо различает остатки и базы, хранит дневной дефицит и точные суммы', async () => {
  const api = createDemoOrders(undefined, undefined, january)
  const plan = (await api.getPlan('demo'))!
  const [, unknown, stock] = plan.order.lines
  expect(unknown).toMatchObject({
    availableStock: null,
    expectedShortage: null,
    expectedWaste: null,
  })
  expect(stock.availableStock).toBe(2)
  expect(plan.comparisonPeriods).toHaveLength(3)
  for (const period of plan.comparisonPeriods) {
    expect(period.orderQuantities[unknown.sku]).toBeGreaterThan(0)
    expect(period.orderQuantities[stock.sku]).toBeNull()
    expect(period.orderQuantities['demo-004']).toBe(0)
  }
  const offer = plan.factors?.find(({ kind }) => kind === 'offer')
  expect(offer).toMatchObject({ sku: 'demo-004', impact: 2 })
  expect(offer!.start! < plan.deliveryDate && offer!.end! > plan.deliveryDate).toBe(true)

  const { order } = await api.patchDraft(plan.order.id, {
    version: 1,
    optionId: 'balance',
    quantities: { [firstSku]: 100 },
  })
  expect(order.lines[0].risk).toBe('within_threshold')
  expect(order.lines[0].expectedShortage).toBeGreaterThan(0)
  const { revenue, lostRevenue, potentialRevenue } = order.metrics!
  for (const sum of [revenue, lostRevenue, potentialRevenue]) expect(sum).toMatch(/^\d+\.\d{4}$/)
  expect(BigInt(revenue!.replace('.', '')) + BigInt(lostRevenue!.replace('.', ''))).toBe(
    BigInt(potentialRevenue!.replace('.', '')),
  )
})

test('демо показывает время цехов в CSV и возвращает статусы прежних заявок', async () => {
  const storage = inMemoryStorage()
  const api = createDemoOrders(storage, undefined, january)
  const plans = await Promise.all(api.dates.map((date) => api.getPlan('demo', date)))
  const split = plans.find((plan) => plan?.deliveryTimesByWorkshop.TO_GO === '09:00')!
  const partial = plans.find((plan) => plan?.deliveryTimesByWorkshop.FACTORY === null)!
  expect(split.deliveryTime).toBeNull()
  expect(partial.deliveryTime).toBeNull()
  expect(plans.some((plan) => plan?.deliveryTime === '10:00')).toBe(true)

  const confirmed = await api.confirm(split.order.id, split.order.version, {
    risk_unknown: 'Резерв',
  })
  expect(confirmed.submissions.map(({ status }) => status)).toEqual(['queued', 'queued'])
  const refreshed = await api.getOrder(split.order.id)
  expect(refreshed.submissions.map(({ id }) => id)).toEqual(
    confirmed.submissions.map(({ id }) => id),
  )
  expect(
    Object.fromEntries(refreshed.submissions.map((item) => [item.workshopId, item])),
  ).toMatchObject({
    TO_GO: { status: 'registered', documentNumber: 'ДЕМО-TO_GO' },
    FACTORY: { status: 'unknown', errorCode: 'lookup_unavailable' },
  })
  expect((await api.confirm(split.order.id, split.order.version)).submissions).toEqual(
    refreshed.submissions,
  )
  const saved = await createDemoOrders(storage, undefined, january).getOrderPlan(split.order.id)
  expect(saved.order.submissions).toEqual(refreshed.submissions)
  expect(orderCsv(saved)).toContain('"09:00";"Цех роллов"')
  expect(orderCsv(saved)).toContain('"11:30";"Фабрика"')

  const withoutFactory = Object.fromEntries(
    partial.order.lines
      .filter(({ workshopId }) => workshopId === 'FACTORY')
      .map(({ sku }) => [sku, 0]),
  )
  const patched = await api.patchDraft(partial.order.id, {
    version: partial.order.version,
    optionId: partial.order.optionId!,
    quantities: withoutFactory,
  })
  expect(patched.deliveryTime).toBe('10:00')
})

test('обновление демо переносит ручной ноль и сохраняет старый подтверждённый итог', async () => {
  const storage = inMemoryStorage()
  const api = createDemoOrders(storage, undefined, january)
  const { order } = (await api.getPlan('demo'))!
  const { order: edited } = await api.patchDraft(order.id, {
    version: 1,
    optionId: 'balance',
    quantities: { [firstSku]: 0 },
  })
  const key = 'vzuh-supply-demo-v1:' + order.id
  const previous = { ...edited, calculationId: order.id + '-calc' }
  storage.setItem(key, JSON.stringify({ draft: previous }))

  const migrated = await createDemoOrders(storage, undefined, january).getOrderPlan(order.id)
  expect(migrated.order).toMatchObject({
    version: edited.version + 1,
    calculationId: edited.calculationId,
    manualQuantities: { [firstSku]: 0 },
    previousMetrics: null,
    previousWarnings: null,
  })
  expect(migrated.order.quantities[firstSku]).toBe(0)

  const archived = { ...previous, status: 'confirmed' }
  storage.setItem(key, JSON.stringify({ draft: archived }))
  const reopened = await createDemoOrders(storage, undefined, january).getOrderPlan(order.id)
  expect(reopened.order).toEqual(archived)
  expect(reopened.deliveryTimesByWorkshop).toEqual({ TO_GO: '10:00', FACTORY: '10:00' })
})

test('смена варианта сбрасывает предыдущие правки, оценки используют один расчёт', async () => {
  const api = createDemoOrders(undefined, undefined, january)
  const plan = (await api.getPlan('demo'))!
  const original = plan.options.find((item) => item.id === 'balance')!
  const { order: saved } = await api.patchDraft(plan.order.id, {
    version: 1,
    optionId: 'balance',
    quantities: { [firstSku]: 0, [secondSku]: 2 },
  })
  expect(saved.calculationId).toBe(plan.order.calculationId)
  expect(saved.quantities[firstSku]).toBe(0)
  expect(saved.manualQuantities[firstSku]).toBe(0)
  expect(saved.reasonKinds).toContain('risk_above_threshold')

  const { order: changed } = await api.patchDraft(plan.order.id, {
    version: 2,
    optionId: 'stock',
    quantities: { [secondSku]: 0 },
  })
  const stock = plan.options.find((item) => item.id === 'stock')!
  expect(changed.quantities[firstSku]).toBe(stock.quantities[firstSku])
  expect(changed.manualQuantities).toEqual({ [secondSku]: 0 })
  expect(changed.previousMetrics).toEqual(saved.metrics)
  expect((await api.getPlan('demo'))?.options.find((item) => item.id === 'balance')).toEqual(
    original,
  )
})

test('конфликт сохраняет ноль и требует заново проверить актуальную версию', async () => {
  const api = createDemoOrders(undefined, undefined, january)
  const flow = useSupplyOrder(api, 'demo')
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
  const base = createDemoOrders(undefined, undefined, january)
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
    'demo',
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
  const base = createDemoOrders(undefined, undefined, january)
  const factor = {
    kind: 'event' as const,
    name: 'Ярмарка',
    start: base.dates[0],
    end: base.dates[0],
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
    'demo',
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
  const base = createDemoOrders(undefined, undefined, january)
  let unavailable = true
  const flow = useSupplyOrder(
    {
      ...base,
      getOrder: (id) => {
        if (unavailable) return Promise.reject(new ApiError(null, 'network'))
        return base.getOrder(id)
      },
    },
    'demo',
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
  const api = createDemoOrders(undefined, undefined, january)
  const original = (await api.getPlan('demo'))!
  const nextDay = (await api.getPlan('demo', api.dates[1]))!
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
    'demo',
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

test('разные риски требуют отдельных причин, подтверждённая версия закрыта для правок и открывается после перезагрузки', async () => {
  const storage = inMemoryStorage()
  const api = createDemoOrders(storage, undefined, january)
  const plans = await Promise.all(api.dates.map((date) => api.getPlan('demo', date)))
  const plan = plans.find((item) => item?.recommendedId === null)!
  expect(plan.recommendationReason).toBe('unknown_popular_risk')
  const flow = useSupplyOrder(api, 'demo')
  await flow.load(plan.deliveryDate)
  await flow.switchOption('lean')
  await flow.openReview()
  const revision = flow.order.value!
  expect(revision.reasonKinds).toEqual(['risk_above_threshold', 'risk_unknown'])
  await expect(
    api.confirm(revision.id, revision.version, {
      risk_above_threshold: 'Проверен остаток',
    }),
  ).rejects.toMatchObject({ status: 422 })
  flow.reasons.value.risk_above_threshold = 'Проверен остаток'
  await flow.confirm()
  expect(flow.order.value?.status).toBe('draft')
  flow.reasons.value.risk_unknown = 'Есть резерв'
  await flow.confirm()
  expect(flow.order.value?.status).toBe('confirmed')
  expect(flow.order.value?.submissions).toHaveLength(2)
  expect((await api.confirm(revision.id, revision.version)).submissions).toEqual(
    flow.order.value?.submissions,
  )
  await expect(
    api.patchDraft(revision.id, { version: revision.version, optionId: 'lean', quantities: {} }),
  ).rejects.toMatchObject({ status: 409 })
  const reloaded = createDemoOrders(storage, undefined, january)
  expect((await reloaded.getPlan('demo', plan.deliveryDate))?.order.status).toBe('confirmed')
})

test('если ответ подтверждения потерян, черновик блокируется до ожидаемого GET и POST не повторяется', async () => {
  const base = createDemoOrders(undefined, undefined, january)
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
    'demo',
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
  const base = createDemoOrders(undefined, undefined, january)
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
    'demo',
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
  const api = createDemoOrders(undefined, undefined, january)
  const plan = (await api.getPlan('demo'))!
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

test('риск 2 из 20 допустим, а пустая заявка после обнуления остаётся черновиком', async () => {
  const api = createDemoOrders(undefined, undefined, january)
  const plans = await Promise.all(api.dates.map((date) => api.getPlan('demo', date)))
  const plan = plans.find((item) => item?.recommendedId !== null)!
  const { order: lean } = await api.patchDraft(plan.order.id, {
    version: 1,
    optionId: 'lean',
    quantities: {},
  })
  expect(lean.reasonKinds).toContain('risk_above_threshold')
  const { order: balance } = await api.patchDraft(plan.order.id, {
    version: 2,
    optionId: 'balance',
    quantities: {},
  })
  expect(balance.reasonKinds).toEqual([])

  const flow = useSupplyOrder(api, 'demo')
  await flow.load(plan.deliveryDate)
  for (const { sku } of balance.lines) flow.setQuantity(sku, '0')
  await flow.openReview()
  expect(flow.total.value).toBe(0)
  expect(flow.review.value).toBe(true)
  await flow.confirm()
  expect(flow.order.value?.status).toBe('draft')
  const empty = flow.order.value!
  await expect(api.confirm(empty.id, empty.version)).rejects.toMatchObject({
    status: 422,
    code: 'empty_order',
  })
})

test('потерянный PATCH сверяет порции по ID и не отправляет повторный запрос', async () => {
  const base = createDemoOrders(undefined, undefined, january)
  let writes = 0
  let snapshotReady = false
  let openedId = ''
  const plan = (await base.getPlan('demo'))!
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
    'demo',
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
