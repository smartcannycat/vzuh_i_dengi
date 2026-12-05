import { ApiError } from '../../api/http'
import { offsetDate, vladivostokDate } from '../format'
import type {
  DemoConfirmedChanges,
  DemandFactor,
  DemoOrdersApi,
  OrderPlan,
  OrderSnapshot,
  Quantities,
} from '../types'
import { createDemoCalculation, workshopNames } from './scenarios'

interface DemoDay {
  draft: OrderSnapshot
  confirmedOptionQuantities?: Quantities
}

const deliverySchedules: Record<string, string | null>[] = [
  { TO_GO: '10:00', FACTORY: '10:00' },
  { TO_GO: '09:00', FACTORY: '11:30' },
  { TO_GO: '10:00', FACTORY: null },
]

function fail(status: number, code: string): never {
  throw new ApiError(status, code)
}

export function createDemoOrders(
  storage?: Pick<Storage, 'getItem' | 'setItem'> & Partial<Pick<Storage, 'length' | 'key'>>,
  onStorageError?: () => void,
  now = new Date(),
): DemoOrdersApi {
  const today = vladivostokDate(now)
  const dates = [1, 2, 3].map((day) => offsetDate(today, day))
  const dayIndexFor = (date: string) => (Date.parse(date + 'T00:00:00Z') / 86_400_000) % 3
  const dayIndexes = dates.map(dayIndexFor)
  const calculations = dates.map((date, index) => createDemoCalculation(date, dayIndexes[index]))
  const states = new Map<string, DemoDay>()
  const namespace = 'vzuh-supply-demo-v1:'
  const orderIdFor = (date: string) => 'demo-' + date
  const calculationIdFor = (orderId: string) => orderId + '-calc-v2'
  const factorKey = namespace + 'factors'
  let addedFactors: DemandFactor[] = []
  try {
    const data: unknown = JSON.parse(storage?.getItem(factorKey) ?? '[]')
    if (Array.isArray(data)) addedFactors = data
  } catch {
    onStorageError?.()
  }

  function factorsFor(date: string, defaults: DemandFactor[]): DemandFactor[] {
    return [
      ...defaults,
      ...addedFactors.filter(({ start, end }) => start && end && start <= date && end >= date),
    ]
  }

  function readStored(orderId: string): DemoDay | null {
    try {
      const raw = storage?.getItem(namespace + orderId)
      const stored: DemoDay | null = raw ? JSON.parse(raw) : null
      return stored?.draft?.id === orderId ? stored : null
    } catch {
      onStorageError?.()
      return null
    }
  }

  function open(orderId: string) {
    const dateIndex = dates.findIndex((date) => orderIdFor(date) === orderId)
    if (dateIndex < 0) fail(404, 'order_not_found')
    const calculation = calculations[dateIndex]
    const dayIndex = dayIndexes[dateIndex]
    const cached = states.get(orderId)
    if (cached) return { state: cached, calculation, dayIndex }
    const stored = readStored(orderId)
    if (stored) {
      const draft = stored.draft
      if (draft.status === 'draft' && draft.calculationId !== calculationIdFor(orderId)) {
        const option = calculation.options.find(({ id }) => id === draft.optionId)!
        const manualQuantities = Object.fromEntries(
          Object.entries(draft.manualQuantities).filter(
            ([sku, amount]) =>
              Object.hasOwn(option.quantities, sku) && amount !== option.quantities[sku],
          ),
        )
        const quantities = { ...option.quantities, ...manualQuantities }
        const { metrics, lines, warnings, reasonKinds } = calculation.evaluate(quantities)
        stored.draft = {
          ...draft,
          version: draft.version + 1,
          calculationId: calculationIdFor(orderId),
          quantities,
          manualQuantities,
          lines,
          metrics,
          warnings,
          reasonKinds,
          previousMetrics: null,
          previousWarnings: null,
        }
        store(stored)
      }
      states.set(orderId, stored)
      return { state: stored, calculation, dayIndex }
    }

    const option = calculation.options.find(
      ({ id }) => id === (calculation.recommendedId ?? 'balance'),
    )!
    const { metrics, lines, warnings, reasonKinds } = calculation.evaluate(option.quantities)
    const state: DemoDay = {
      draft: {
        id: orderId,
        version: 1,
        calculationId: calculationIdFor(orderId),
        status: 'draft',
        optionId: option.id,
        quantities: option.quantities,
        manualQuantities: {},
        lines,
        metrics,
        previousMetrics: null,
        previousWarnings: null,
        warnings,
        reasonKinds,
        submissions: [],
      },
    }
    states.set(orderId, state)
    return { state, calculation, dayIndex }
  }

  function store(state: DemoDay) {
    try {
      storage?.setItem(namespace + state.draft.id, JSON.stringify(state))
    } catch {
      onStorageError?.()
    }
  }

  function planForOrder(orderId: string): OrderPlan {
    const { state, calculation, dayIndex } = open(orderId)
    const deliveryDate = orderId.slice('demo-'.length)
    const archived = state.draft.calculationId !== calculationIdFor(orderId)
    const schedule = deliverySchedules[archived ? 0 : dayIndex]
    const times = new Set(
      state.draft.lines.flatMap(({ sku, workshopId }) =>
        state.draft.quantities[sku] > 0 && workshopId ? [schedule[workshopId] ?? null] : [],
      ),
    )
    return structuredClone({
      branchId: 'demo',
      branchName: 'Тухачевского, 31',
      orderDate: offsetDate(deliveryDate, -1),
      deliveryDate,
      deliveryTime: times.size === 1 ? ([...times][0] ?? null) : null,
      deliveryTimesByWorkshop: schedule,
      timezone: 'Asia/Vladivostok',
      dataMode: 'demo',
      snapshotAvailable: true,
      asOf: offsetDate(deliveryDate, -1) + 'T09:00:00+10:00',
      workshops: workshopNames,
      options: archived ? [] : calculation.options,
      recommendedId: archived ? null : calculation.recommendedId,
      recommendationReason: archived ? null : calculation.recommendationReason,
      comparisonPeriods: archived ? [] : calculation.periods,
      factors: archived ? null : factorsFor(deliveryDate, calculation.factors),
      order: state.draft,
    })
  }

  return {
    dates,
    confirmedChanges(from, to) {
      const ids = new Set(states.keys())
      const days = (Date.parse(to) - Date.parse(from)) / 86_400_000 + 1
      try {
        if (storage && storage.key && storage.length !== undefined && storage.length < days) {
          for (let index = 0; index < storage.length; index++) {
            const key = storage.key(index)
            if (key?.startsWith(namespace + 'demo-')) ids.add(key.slice(namespace.length))
          }
        } else if (storage) {
          for (let day = 0; day < days; day++) ids.add(orderIdFor(offsetDate(from, day)))
        }
      } catch {
        onStorageError?.()
      }
      const orders: DemoConfirmedChanges[] = []
      for (const orderId of ids) {
        const deliveryDate = orderId.slice('demo-'.length)
        if (deliveryDate < from || deliveryDate > to || !/^\d{4}-\d{2}-\d{2}$/.test(deliveryDate))
          continue
        const state = states.get(orderId) ?? readStored(orderId)
        if (state?.draft.status !== 'confirmed') continue
        const { draft } = state
        let baseline = state.confirmedOptionQuantities
        if (!baseline && draft.calculationId === calculationIdFor(orderId)) {
          const calculation =
            calculations[dates.indexOf(deliveryDate)] ??
            createDemoCalculation(deliveryDate, dayIndexFor(deliveryDate))
          baseline = calculation.options.find(({ id }) => id === draft.optionId)?.quantities
        }
        const changes = draft.lines.flatMap(({ sku, name }) => {
          const recommended = baseline?.[sku]
          const ordered = draft.quantities[sku]
          return recommended !== undefined && recommended !== ordered
            ? [{ sku, name, recommended, ordered }]
            : []
        })
        orders.push({ orderId, deliveryDate, changes })
      }
      return orders
    },
    async getPlan(branchId, deliveryDate = dates[0]) {
      if (branchId !== 'demo' || !dates.includes(deliveryDate)) return null
      return planForOrder(orderIdFor(deliveryDate))
    },
    async getOrderPlan(orderId) {
      return planForOrder(orderId)
    },
    async getOrder(orderId) {
      const { state, dayIndex } = open(orderId)
      const draft = state.draft
      if (
        draft.status === 'confirmed' &&
        draft.submissions.some(({ status }) => status === 'queued')
      ) {
        draft.submissions = draft.submissions.map((submission) => {
          if (submission.status !== 'queued') return submission
          if (submission.workshopId === 'FACTORY' && dayIndex === 1)
            return { ...submission, status: 'unknown', errorCode: 'lookup_unavailable' }
          if (submission.workshopId === 'FACTORY' && dayIndex === 2)
            return { ...submission, status: 'failed', errorCode: 'key_conflict' }
          return {
            ...submission,
            status: 'registered',
            documentRef: 'demo-document-' + submission.id,
            documentNumber: 'ДЕМО-' + submission.workshopId,
          }
        })
        store(state)
      }
      return structuredClone(draft)
    },
    async patchDraft(orderId, patch) {
      const { state, calculation } = open(orderId)
      const draft = state.draft
      if (draft.version !== patch.version || draft.status === 'confirmed')
        fail(409, 'version_conflict')
      const option = calculation.options.find(({ id }) => id === patch.optionId)
      if (!option) fail(422, 'invalid_option')
      for (const [sku, value] of Object.entries(patch.quantities)) {
        if (!Object.hasOwn(option.quantities, sku) || !Number.isSafeInteger(value) || value < 0) {
          fail(422, 'invalid_quantity')
        }
      }
      const manualQuantities = {
        ...(draft.optionId === patch.optionId ? draft.manualQuantities : {}),
        ...patch.quantities,
      }
      for (const sku of Object.keys(patch.quantities)) {
        if (manualQuantities[sku] === option.quantities[sku]) delete manualQuantities[sku]
      }
      const quantities = { ...option.quantities, ...manualQuantities }
      const { lines, metrics, reasonKinds, warnings } = calculation.evaluate(quantities)
      state.draft = {
        ...draft,
        optionId: option.id,
        quantities,
        manualQuantities,
        version: draft.version + 1,
        lines,
        metrics,
        reasonKinds,
        warnings,
        previousMetrics: draft.metrics,
        previousWarnings: draft.warnings,
      }
      store(state)
      return planForOrder(orderId)
    },
    async confirm(orderId, version, reasons) {
      const { state, calculation } = open(orderId)
      const draft = state.draft
      if (draft.version !== version) fail(409, 'version_conflict')
      if (draft.status === 'confirmed') return structuredClone(draft)
      if (!Object.values(draft.quantities).some((qty) => qty > 0)) fail(422, 'empty_order')
      if (draft.reasonKinds.some((kind) => !reasons?.[kind]?.trim())) fail(422, 'reason_required')
      const workshopIds = new Set(
        draft.lines
          .filter(({ sku }) => draft.quantities[sku] > 0)
          .map(({ workshopId }) => workshopId),
      )
      draft.submissions = [...workshopIds].map((workshopId) => {
        if (!workshopId) fail(422, 'invalid_workshop')
        return {
          id: orderId + '-' + workshopId,
          workshopId,
          status: 'queued',
          documentRef: null,
          documentNumber: null,
          errorCode: null,
        }
      })
      draft.status = 'confirmed'
      state.confirmedOptionQuantities = calculation.options.find(
        ({ id }) => id === draft.optionId,
      )?.quantities
      store(state)
      return structuredClone(draft)
    },
    addFactor(orderId, factor) {
      const { state, calculation } = open(orderId)
      if (state.draft.status === 'confirmed') fail(409, 'order_confirmed')
      const name = factor.name.trim()
      if (
        !name ||
        name.length > 90 ||
        !factor.start ||
        factor.start > factor.end ||
        (factor.sku && !state.draft.lines.some(({ sku }) => sku === factor.sku))
      ) {
        fail(422, 'invalid_factor')
      }
      const deliveryDate = orderId.slice('demo-'.length)
      const entry = { ...factor, id: crypto.randomUUID(), name, impact: null }
      addedFactors.push(entry)
      try {
        storage?.setItem(factorKey, JSON.stringify(addedFactors))
      } catch {
        onStorageError?.()
      }
      return structuredClone(factorsFor(deliveryDate, calculation.factors))
    },
  }
}
