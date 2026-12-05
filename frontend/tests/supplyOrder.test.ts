import { expect, test } from 'bun:test'
import { ApiError } from '../src/api/http'
import { createDemoOrders } from '../src/orders/demo/demoOrders'
import { orderCsv } from '../src/orders/exportOrder'
import { deviationForDisplay } from '../src/orders/format'
import { reasonLabels } from '../src/orders/types'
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
  expect((await reloaded.getPlan('demo', api.dates[1]))?.factors.at(-1)?.name).toBe(
    'Обеденная акция',
  )
  expect((await reloaded.getPlan('demo', api.dates[2]))?.factors.at(-1)?.kind).toBe('payday')
  expect(
    (await reloaded.getPlan('demo', api.dates[1]))?.order.quantities[firstSku],
  ).toBeGreaterThan(0)
})

test('смена варианта сбрасывает предыдущие правки, оценки используют один расчёт', async () => {
  const api = createDemoOrders(undefined, undefined, january)
  const plan = (await api.getPlan('demo'))!
  const original = plan.options.find((item) => item.id === 'balance')!
  const saved = await api.patchDraft(plan.order.id, {
    version: 1,
    optionId: 'balance',
    quantities: { [firstSku]: 0, [secondSku]: 2 },
  })
  expect(saved.calculationId).toBe(plan.order.calculationId)
  expect(saved.quantities[firstSku]).toBe(0)
  expect(saved.manualQuantities[firstSku]).toBe(0)
  expect(saved.reasonKinds).toContain('risk_above_threshold')

  const changed = await api.patchDraft(plan.order.id, {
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

test('разные риски требуют отдельных причин, подтверждённая версия закрыта для правок и открывается после перезагрузки', async () => {
  const storage = inMemoryStorage()
  const api = createDemoOrders(storage, undefined, january)
  const plans = await Promise.all(api.dates.map((date) => api.getPlan('demo', date)))
  const plan = plans.find((item) => item?.recommendedId === null)!
  const flow = useSupplyOrder(api, 'demo')
  await flow.load(plan.deliveryDate)
  await flow.switchOption('lean')
  await flow.openReview()
  const revision = flow.order.value!
  expect(revision.reasonKinds).toEqual(['risk_above_threshold', 'risk_unknown'])
  const reason = reasonLabels.risk_above_threshold + ' — Проверен остаток'
  await expect(api.confirm(revision.id, revision.version, reason)).rejects.toMatchObject({
    status: 422,
  })
  flow.reasons.value.risk_above_threshold = 'Проверен остаток'
  await flow.confirm()
  expect(flow.order.value?.status).toBe('draft')
  flow.reasons.value.risk_unknown = 'Есть резерв'
  await flow.confirm()
  expect(flow.order.value?.status).toBe('confirmed')
  expect(flow.order.value?.submissions).toHaveLength(2)
  expect(await api.confirm(revision.id, revision.version)).toEqual(flow.order.value?.submissions)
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
  const draft = await api.patchDraft(plan.order.id, {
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
  const lean = await api.patchDraft(plan.order.id, { version: 1, optionId: 'lean', quantities: {} })
  expect(lean.reasonKinds).toContain('risk_above_threshold')
  const balance = await api.patchDraft(plan.order.id, {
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
