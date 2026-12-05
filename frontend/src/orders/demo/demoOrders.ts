import { ApiError } from '../../api/http'
import { offsetDate, vladivostokDate } from '../format'
import { reasonLabels, type DemandFactor, type DemoOrdersApi, type OrderSnapshot } from '../types'
import { createDemoCalculation, workshopNames } from './scenarios'

interface DemoDay {
  draft: OrderSnapshot
}

function fail(status: number, code: string): never {
  throw new ApiError(status, code)
}

export function createDemoOrders(
  storage?: Pick<Storage, 'getItem' | 'setItem'>,
  onStorageError?: () => void,
  now = new Date(),
): DemoOrdersApi {
  const today = vladivostokDate(now)
  const dates = [1, 2, 3].map((day) => offsetDate(today, day))
  const calculations = dates.map((date) => {
    const day = Date.parse(date + 'T00:00:00Z') / 86_400_000
    return createDemoCalculation(date, day % 3)
  })
  const states = new Map<string, DemoDay>()
  const namespace = 'vzuh-supply-demo-v1:'
  const orderIdFor = (date: string) => 'demo-' + date
  const factorKey = namespace + 'factors'
  let addedFactors: DemandFactor[] = []
  try {
    const data: unknown = JSON.parse(storage?.getItem(factorKey) ?? '[]')
    if (Array.isArray(data)) addedFactors = data
  } catch {
    onStorageError?.()
  }

  function factorsFor(date: string): DemandFactor[] {
    const defaults: DemandFactor[] = [
      {
        id: 'calendar',
        kind: 'calendar',
        name: 'Календарь поставки',
        start: date,
        end: date,
        sku: null,
        impact: 0,
      },
      {
        id: 'weather',
        kind: 'weather',
        name: 'Облачно, −3 °C',
        start: date,
        end: date,
        sku: null,
        impact: null,
      },
      {
        id: 'payday',
        kind: 'payday',
        name: 'Данных о выплатах нет',
        start: null,
        end: null,
        sku: null,
        impact: null,
      },
    ]
    return [
      ...defaults,
      ...addedFactors.filter(({ start, end }) => start && end && start <= date && end >= date),
    ]
  }

  function open(orderId: string) {
    const dateIndex = dates.findIndex((date) => orderIdFor(date) === orderId)
    if (dateIndex < 0) fail(404, 'order_not_found')
    const calculation = calculations[dateIndex]
    const cached = states.get(orderId)
    if (cached) return { state: cached, calculation }
    let stored: DemoDay | null = null
    try {
      const raw = storage?.getItem(namespace + orderId)
      stored = raw ? (JSON.parse(raw) as DemoDay) : null
    } catch {
      onStorageError?.()
    }
    if (stored?.draft?.id === orderId) {
      states.set(orderId, stored)
      return { state: stored, calculation }
    }

    const option = calculation.options.find(
      ({ id }) => id === (calculation.recommendedId ?? 'balance'),
    )!
    const { metrics, lines, warnings, reasonKinds } = calculation.evaluate(option.quantities)
    const state: DemoDay = {
      draft: {
        id: orderId,
        version: 1,
        calculationId: orderId + '-calc',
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
    return { state, calculation }
  }

  function store(state: DemoDay) {
    try {
      storage?.setItem(namespace + state.draft.id, JSON.stringify(state))
    } catch {
      onStorageError?.()
    }
  }

  return {
    dates,
    async getPlan(branchId, deliveryDate = dates[0]) {
      if (branchId !== 'demo' || !dates.includes(deliveryDate)) return null
      const { state, calculation } = open(orderIdFor(deliveryDate))
      return structuredClone({
        branchId,
        branchName: 'Тухачевского, 31',
        orderDate: offsetDate(deliveryDate, -1),
        deliveryDate,
        deliveryTime: '10:00',
        asOf: offsetDate(deliveryDate, -1) + 'T09:00:00+10:00',
        workshops: workshopNames,
        options: calculation.options,
        recommendedId: calculation.recommendedId,
        recommendationReason: calculation.recommendedId ? null : 'no_eligible_option',
        comparisonPeriods: calculation.periods,
        factors: factorsFor(deliveryDate),
        order: state.draft,
      })
    },
    async getOrder(orderId) {
      return structuredClone(open(orderId).state.draft)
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
      return structuredClone(state.draft)
    },
    async confirm(orderId, version, reason) {
      const { state } = open(orderId)
      const draft = state.draft
      if (draft.version !== version) fail(409, 'version_conflict')
      if (draft.status === 'confirmed') return structuredClone(draft.submissions)
      if (!Object.values(draft.quantities).some((qty) => qty > 0)) fail(422, 'empty_order')
      if (
        draft.reasonKinds.some(
          (kind) =>
            !reason?.split('\n').some((line) => {
              const label = reasonLabels[kind] + ' — '
              return line.startsWith(label) && line.slice(label.length).trim()
            }),
        )
      )
        fail(422, 'reason_required')
      const workshopIds = new Set(
        draft.lines
          .filter(({ sku }) => draft.quantities[sku] > 0)
          .map(({ workshopId }) => workshopId),
      )
      draft.submissions = [...workshopIds].map((workshopId) => {
        if (!workshopId) fail(422, 'invalid_workshop')
        return { id: orderId + '-' + workshopId, workshopId, status: 'queued', documentRef: null }
      })
      draft.status = 'confirmed'
      store(state)
      return structuredClone(draft.submissions)
    },
    addFactor(orderId, factor) {
      const { state } = open(orderId)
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
      return structuredClone(factorsFor(deliveryDate))
    },
  }
}
