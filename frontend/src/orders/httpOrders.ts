import { ApiError, createHttp } from '../api/http'
import type { components } from '../api/manager-v1'
import type {
  OrderScreenResponse,
  ScreenComparisonPeriod,
  ScreenDemandFactor,
} from '../api/order-screen'
import type {
  Metrics,
  OrderDateList,
  OrderLine,
  OrderPlan,
  OrderState,
  OrdersApi,
  ReasonKind,
  Submission,
} from './types'
import { readSubmissionWindow } from './submissionWindows'

type Schemas = components['schemas']
type JsonObject = Record<string, unknown>
type OptionId = keyof OrderScreenResponse['options']

const optionLabels = {
  lean: 'Меньше списаний',
  balance: 'Баланс',
  stock: 'Запас ходовых блюд',
} satisfies Record<OptionId, string>

function orderReadDeadline() {
  const durationMs = 15_000
  return { signal: AbortSignal.timeout(durationMs), expiresAt: performance.now() + durationMs }
}

export function createHttpOrders(request = createHttp()): OrdersApi {
  const orderPath = (id: string) => '/api/v1/orders/' + encodeURIComponent(id)
  let hasOrderPlanRoute = true

  async function read(path: string, deadline = orderReadDeadline()) {
    for (let attempt = 0; ; attempt++) {
      if (deadline.signal.aborted || performance.now() >= deadline.expiresAt)
        throw new ApiError(null, 'network')
      try {
        return (await request(path, { signal: deadline.signal })).body
      } catch (error) {
        if (deadline.signal.aborted) throw new ApiError(null, 'network')
        if (
          attempt >= 2 ||
          !(error instanceof ApiError) ||
          (error.code !== 'network' && error.status !== 429 && (error.status ?? 0) < 500)
        )
          throw error
        const delay = Math.max(500 * 2 ** attempt, error.retryAfterMs)
        if (performance.now() + delay >= deadline.expiresAt) throw error
        await new Promise((resolve) => setTimeout(resolve, delay))
      }
    }
  }

  async function getOrder(orderId: string, deadline = orderReadDeadline()) {
    const body = await read(orderPath(orderId), deadline)
    return readOrder(body, orderId)
  }

  async function getPlan(branchId: string, deadline = orderReadDeadline()) {
    try {
      const body = object(
        await read('/api/v1/branches/' + encodeURIComponent(branchId) + '/plan', deadline),
      )
      const plan = readPlan(body)
      if (plan.branchId !== branchId) invalid()
      if (!Object.hasOwn(body, 'data_mode')) hasOrderPlanRoute = false
      return plan
    } catch (error) {
      if (error instanceof ApiError && error.status === 409 && error.code === 'plan_not_ready')
        return null
      throw error
    }
  }

  return {
    getPlan: (branchId) => getPlan(branchId),
    async getOrderDates(branchId, selection, cursor) {
      const query = new URLSearchParams(selection)
      if (cursor) query.set('cursor', cursor)
      const body = object(
        await read(
          '/api/v1/branches/' +
            encodeURIComponent(branchId) +
            '/orders' +
            (query.size ? '?' + query : ''),
        ),
      )
      const period = object(body.period)
      const resolved = { from: date(period.from), to: date(period.to) }
      const items = list(body.items, (value): OrderDateList['items'][number] => {
        const row = object(value)
        const status = row.status
        if (status !== 'draft' && status !== 'confirmed') invalid()
        return {
          order_id: text(row.order_id),
          version: positive(integer(row.version)),
          order_date: date(row.order_date),
          delivery_date: date(row.delivery_date),
          status,
        }
      })
      const next = nullable(body.next_cursor, text)
      if (
        body.branch_id !== branchId ||
        resolved.from > resolved.to ||
        items.length > 100 ||
        (selection && (selection.from !== resolved.from || selection.to !== resolved.to)) ||
        items.some((row) => row.delivery_date < resolved.from || row.delivery_date > resolved.to) ||
        (next !== null && (!items.length || next === cursor))
      )
        invalid()
      return {
        branch_id: branchId,
        timezone: text(body.timezone),
        period: resolved,
        items,
        next_cursor: next,
      }
    },
    async getOrderPlan(orderId) {
      const deadline = orderReadDeadline()
      let snapshotUnavailable = false
      if (hasOrderPlanRoute) {
        try {
          return readPlan(await read(orderPath(orderId) + '/plan', deadline), orderId)
        } catch (error) {
          if (!(error instanceof ApiError)) throw error
          snapshotUnavailable = error.status === 409 && error.code === 'plan_snapshot_unavailable'
          if (!snapshotUnavailable && error.status !== 404) throw error
        }
      }
      const order = await getOrder(orderId, deadline)
      const current = snapshotUnavailable
        ? null
        : await getPlan(order.branchId, deadline).catch((error: unknown) => {
            if (
              error instanceof ApiError &&
              (order.state.status === 'confirmed' || error.status === 403 || error.status === 404)
            )
              return null
            throw error
          })
      if (
        current?.order.id === orderId &&
        current.orderDate === order.orderDate &&
        current.deliveryDate === order.deliveryDate &&
        (current.order.version > order.state.version ||
          (current.order.version === order.state.version &&
            current.order.calculationId === order.state.calculationId)) &&
        (order.state.status === 'draft' || current.order.status === 'confirmed')
      )
        return current

      const { lines, workshops } = snapshotUnavailable
        ? { lines: [], workshops: {} }
        : readOrderItems(order.items, order.state.quantities)
      return {
        branchId: order.branchId,
        branchName: current?.branchName ?? order.branchId,
        orderDate: order.orderDate,
        deliveryDate: order.deliveryDate,
        timezone: order.timezone,
        dataMode: current?.dataMode ?? null,
        snapshotAvailable: false,
        deliveryTime: null,
        deliveryTimesByWorkshop: {},
        asOf: null,
        workshops,
        options: [],
        recommendedId: null,
        recommendationReason: null,
        comparisonPeriods: [],
        factors: null,
        order: {
          ...order.state,
          optionId: null,
          manualQuantities: {},
          lines,
          metrics: null,
          previousMetrics: null,
          previousWarnings: null,
          warnings: [],
          reasonKinds: [],
        },
      }
    },
    async getOrder(orderId) {
      return (await getOrder(orderId)).state
    },
    async patchDraft(orderId, patch) {
      const payload = {
        version: patch.version,
        option_id: optionId(patch.optionId),
        quantities: patch.quantities,
        ...(patch.stockOverrides ? { stock_overrides: patch.stockOverrides } : {}),
      }
      const { body } = await request(orderPath(orderId), { method: 'PATCH', body: payload })
      const plan = readPlan(body, orderId, patch.version)
      if (
        plan.order.version <= patch.version ||
        plan.order.status !== 'draft' ||
        plan.order.optionId !== patch.optionId ||
        (patch.stockOverrides &&
          Object.entries(patch.stockOverrides).some(
            ([sku, value]) =>
              plan.order.lines.find((line) => line.sku === sku)?.stockOverride !== value,
          ))
      )
        invalid()
      return plan
    },
    async saveDemandFactor(orderId, version, requestId, factor) {
      const { body, status } = await request(orderPath(orderId) + '/demand-factors', {
        method: 'POST',
        body: {
          version,
          request_id: requestId,
          kind: factor.kind,
          name: factor.name,
          sku: factor.sku,
          start_date: factor.start,
          end_date: factor.end,
        },
      })
      const result = object(body)
      const plan = readPlan(result.plan, orderId)
      if ((status !== 200 && status !== 201) || plan.order.version < version) invalid()
      return { factorId: text(result.factor_id), plan }
    },
    async confirm(orderId, version, reasons) {
      const payload: Schemas['ConfirmRequest'] = {
        version,
        ...(reasons?.risk_above_threshold ? { reason: reasons.risk_above_threshold } : {}),
        ...(reasons?.risk_unknown ? { unknown_risk_reason: reasons.risk_unknown } : {}),
      }
      const { status, body } = await request(orderPath(orderId) + '/confirm', {
        method: 'POST',
        body: payload,
      })
      const { state } = readOrder(body, orderId)
      if (
        (status !== 200 && status !== 202) ||
        state.status !== 'confirmed' ||
        version !== state.version
      )
        invalid()
      return state
    },
  }
}

function invalid(): never {
  throw new ApiError(null, 'invalid_response')
}

function object(value: unknown): JsonObject {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) invalid()
  return value as JsonObject
}

function list<T>(value: unknown, read: (item: unknown) => T): T[] {
  return Array.isArray(value) ? value.map(read) : invalid()
}

function nullable<T>(value: unknown, read: (item: unknown) => T): T | null {
  return value === null ? null : read(value)
}

function string(value: unknown): string {
  return typeof value === 'string' ? value : invalid()
}

function text(value: unknown): string {
  const result = string(value)
  return result.trim() ? result : invalid()
}

function boolean(value: unknown): boolean {
  return typeof value === 'boolean' ? value : invalid()
}

function integer(value: unknown): number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : invalid()
}

function decimal(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : invalid()
}

function nonnegative(value: unknown): number {
  const result = decimal(value)
  return result >= 0 ? result : invalid()
}

function positive(value: unknown): number {
  const result = decimal(value)
  return result > 0 ? result : invalid()
}

function money(value: unknown): string | null {
  return nullable(value, (amount) =>
    typeof amount === 'string' && /^-?\d+\.\d{4}$/.test(amount) ? amount : invalid(),
  )
}

function date(value: unknown): string {
  const iso = text(value)
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) invalid()
  const day = new Date(iso + 'T00:00:00Z')
  if (!Number.isFinite(day.getTime()) || day.toISOString().slice(0, 10) !== iso) invalid()
  return iso
}

function time(value: unknown): string {
  const result = text(value)
  return /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(result) ? result : invalid()
}

function record<T>(value: unknown, read: (item: unknown) => T): Record<string, T> {
  return Object.fromEntries(Object.entries(object(value)).map(([key, item]) => [key, read(item)]))
}

function optionId(value: unknown): OptionId {
  if (value === 'lean' || value === 'balance' || value === 'stock') return value
  return invalid()
}

function readMetrics(value: unknown, expanded: boolean): Metrics {
  const item = object(value)
  return {
    revenue: money(item.mean_revenue_rub),
    margin: money(item.mean_margin_rub),
    lostRevenue: expanded ? money(item.mean_lost_revenue_rub) : null,
    wasteCost: money(item.mean_waste_cost_rub),
    potentialRevenue: expanded ? money(item.mean_potential_revenue_rub) : null,
    ...(Object.hasOwn(item, 'mean_gross_profit_rub')
      ? { grossProfit: money(item.mean_gross_profit_rub) }
      : {}),
    ...(Object.hasOwn(item, 'profit_estimated')
      ? { profitEstimated: boolean(item.profit_estimated) }
      : {}),
  }
}

function readSubmission(value: unknown): Submission {
  const item = object(value)
  const status = item.status
  if (
    status !== 'queued' &&
    status !== 'sending' &&
    status !== 'registered' &&
    status !== 'unknown' &&
    status !== 'failed'
  )
    invalid()
  return {
    id: text(item.submission_id),
    workshopId: text(item.workshop_id),
    status,
    documentRef: nullable(item.document_ref, text),
    documentNumber: nullable(item.document_number, text),
    errorCode: nullable(item.error_code, text),
  }
}

function readOrder(value: unknown, orderId?: string) {
  const item = object(value)
  const status = item.status
  const id = text(item.order_id)
  const version = integer(item.version)
  if (
    (status !== 'draft' && status !== 'confirmed') ||
    version === 0 ||
    (orderId !== undefined && id !== orderId)
  )
    invalid()
  return {
    state: {
      id,
      version,
      calculationId: text(item.calculation_id),
      status,
      quantities: record(item.quantities, integer),
      submissions: list(item.submissions, readSubmission),
    } satisfies OrderState,
    branchId: text(item.branch_id),
    orderDate: date(item.order_date),
    deliveryDate: date(item.delivery_date),
    timezone: text(item.timezone),
    items: item.items,
  }
}

function readOrderItems(value: unknown, quantities: OrderState['quantities']) {
  const workshopNames = new Map<string, string>()
  const seen = new Set<string>()
  const lines = list(value, (entry): OrderLine => {
    const item = object(entry)
    const sku = text(item.sku)
    if (
      seen.has(sku) ||
      !Object.hasOwn(quantities, sku) ||
      integer(item.quantity) !== quantities[sku]
    )
      invalid()
    seen.add(sku)
    const workshopId = nullable(item.workshop_id, text)
    const workshopName = nullable(item.workshop_name, text)
    if (workshopId && workshopName) workshopNames.set(workshopId, workshopName)
    const assessment = nullable(item.assessment, object)
    const waste = assessment ? string(assessment.mean_waste_units) : null
    if (waste !== null && !/^[0-9]+\.[0-9]{2}$/.test(waste)) invalid()
    const popular = boolean(item.popular)
    let risk: OrderLine['risk'] = null
    if (popular) {
      switch (assessment?.risk_status ?? 'unknown') {
        case 'unknown':
          risk = 'unknown'
          break
        case 'within_limit':
          risk = 'within_threshold'
          break
        case 'above_limit':
          risk = 'above_threshold'
          break
        default:
          invalid()
      }
    }
    return {
      sku,
      name: nullable(item.name, text) ?? sku,
      category: nullable(item.category, string),
      workshopId,
      availableStock: null,
      demand: null,
      baselineDemand: {},
      shelfHours: null,
      expectedShortage: null,
      expectedWaste: waste === null ? null : nonnegative(Number(waste)),
      risk,
      explanation: null,
    }
  })
  if (seen.size !== Object.keys(quantities).length) invalid()
  return { lines, workshops: Object.fromEntries(workshopNames) }
}

function readPeriod(value: unknown) {
  const item = object(value)
  const days = item.days
  if (days !== 1 && days !== 7 && days !== 30) invalid()
  return {
    days,
    start_date: date(item.start_date),
    end_date: date(item.end_date),
    demand_units_per_day: record(item.demand_units_per_day, (value) =>
      nullable(value, nonnegative),
    ),
    ordered_units_per_day: record(item.ordered_units_per_day, (value) =>
      nullable(value, nonnegative),
    ),
  } satisfies ScreenComparisonPeriod
}

function readFactor(value: unknown) {
  const item = object(value)
  const kind = item.kind
  if (
    kind !== 'event' &&
    kind !== 'campaign' &&
    kind !== 'offer' &&
    kind !== 'social' &&
    kind !== 'calendar' &&
    kind !== 'weather' &&
    kind !== 'payday'
  )
    invalid()
  const factor = {
    factor_id: text(item.factor_id),
    kind,
    name: text(item.name),
    start_date: date(item.start_date),
    end_date: date(item.end_date),
    sku: nullable(item.sku, text),
    impact_units: nullable(item.impact_units, decimal),
  } satisfies ScreenDemandFactor
  return {
    id: factor.factor_id,
    kind: factor.kind,
    name: factor.name,
    start: factor.start_date,
    end: factor.end_date,
    sku: factor.sku,
    impact: factor.impact_units,
    ...(Object.hasOwn(item, 'impact_units_by_sku')
      ? {
          impactBySku: nullable(item.impact_units_by_sku, (value) =>
            record(value, (units) => nullable(units, decimal)),
          ),
        }
      : {}),
  }
}

function readPlan(value: unknown, orderId?: string, beforeVersion?: number): OrderPlan {
  const item = object(value)
  const order = readOrder(item.order, orderId)
  const expanded = Object.hasOwn(item, 'data_mode')
  const selectedId = optionId(item.option_id)
  const optionsById = object(item.options)
  const ids = ['lean', 'balance', 'stock'] as const
  const limit = integer(item.max_shortages)
  const scenarios = positive(integer(item.scenario_count))
  const options = ids.map((id) => {
    const option = object(optionsById[id])
    const assessment = object(option.assessment)
    return {
      id,
      label: optionLabels[id],
      quantities: record(option.quantities, integer),
      metrics: readMetrics(option.assessment, expanded),
      risk: {
        scenarios,
        limit,
        shortages: record(assessment.shortages, (value) => nullable(value, integer)),
      },
    }
  })
  const selected = options[ids.indexOf(selectedId)]
  const assessment = object(item.assessment)
  const estimates = expanded ? object(assessment.dish_estimates) : {}
  const shortages = object(assessment.shortages)
  const periods = expanded ? list(item.comparison_periods, readPeriod) : []
  if (expanded && (periods.length !== 3 || new Set(periods.map(({ days }) => days)).size !== 3))
    invalid()

  const lines: OrderLine[] = expanded
    ? list(item.dishes, (value) => {
        const dish = object(value)
        const sku = text(dish.sku)
        const estimate = object(Object.hasOwn(estimates, sku) ? estimates[sku] : null)
        const popular = boolean(dish.popular)
        const count = popular
          ? nullable(Object.hasOwn(shortages, sku) ? shortages[sku] : undefined, integer)
          : null
        return {
          sku,
          name: text(dish.name),
          category: nullable(dish.category, string),
          workshopId: text(dish.workshop_id),
          availableStock: nullable(dish.available_stock_units, integer),
          ...(Object.hasOwn(dish, 'can_edit_stock')
            ? { canEditStock: boolean(dish.can_edit_stock) }
            : {}),
          ...(Object.hasOwn(dish, 'stock_override_units')
            ? { stockOverride: nullable(dish.stock_override_units, integer) }
            : {}),
          demand: nullable(dish.demand_units_per_day, nonnegative),
          baselineDemand: Object.fromEntries(
            periods.map(({ days, demand_units_per_day }) => {
              if (!Object.hasOwn(demand_units_per_day, sku)) invalid()
              return [days, demand_units_per_day[sku]]
            }),
          ),
          shelfHours: nullable(dish.shelf_life_hours, positive),
          expectedShortage: nullable(estimate.mean_shortage_units, nonnegative),
          expectedWaste: nullable(estimate.mean_waste_units, nonnegative),
          explanation: nullable(estimate.explanation, string),
          risk: !popular
            ? null
            : count === null
              ? 'unknown'
              : count > limit
                ? 'above_threshold'
                : 'within_threshold',
        }
      })
    : readOrderItems(order.items, order.state.quantities).lines
  const skus = new Set(lines.map(({ sku }) => sku))
  const quantities = order.state.quantities
  for (const map of [quantities, ...options.map((option) => option.quantities)]) {
    if (Object.keys(map).length !== skus.size || [...skus].some((sku) => !Object.hasOwn(map, sku)))
      invalid()
  }
  if (
    skus.size !== lines.length ||
    periods.some(({ ordered_units_per_day }) =>
      [...skus].some((sku) => !Object.hasOwn(ordered_units_per_day, sku)),
    )
  )
    invalid()

  const reasons: ReasonKind[] = []
  if (boolean(assessment.requires_reason)) reasons.push('risk_above_threshold')
  if (boolean(assessment.requires_unknown_risk_reason)) reasons.push('risk_unknown')
  const lastEdit = expanded ? nullable(item.last_edit, object) : null
  const dataMode = expanded
    ? item.data_mode
    : item.data_version === 'manager-demo-v1'
      ? 'demo'
      : null
  if (expanded && dataMode !== 'demo' && dataMode !== 'live') invalid()
  const deliveryTimes = expanded
    ? record(item.delivery_times_by_workshop, (value) => nullable(value, time))
    : {}
  if (
    expanded &&
    lines.some(({ workshopId }) => !workshopId || !Object.hasOwn(deliveryTimes, workshopId))
  )
    invalid()
  if (beforeVersion !== undefined && expanded && lastEdit?.before_version !== beforeVersion)
    invalid()
  const before = beforeVersion === undefined ? null : readMetrics(item.before, expanded)

  return {
    branchId: order.branchId,
    branchName: text(item.branch_name),
    orderDate: order.orderDate,
    deliveryDate: order.deliveryDate,
    timezone: order.timezone,
    dataMode: dataMode === 'demo' || dataMode === 'live' ? dataMode : null,
    snapshotAvailable: true,
    ...(Object.hasOwn(item, 'can_edit') ? { canEdit: boolean(item.can_edit) } : {}),
    deliveryTime: expanded ? nullable(item.delivery_time, time) : null,
    deliveryTimesByWorkshop: deliveryTimes,
    ...(Object.hasOwn(item, 'submission_windows')
      ? { submissionWindows: record(item.submission_windows, readSubmissionWindow) }
      : {}),
    asOf: text(item.as_of),
    workshops: record(item.workshops, text),
    options,
    recommendedId: nullable(item.recommended_id, optionId),
    recommendationReason: text(item.reason_code),
    comparisonPeriods: periods.map(({ days, start_date, end_date, ordered_units_per_day }) => ({
      days,
      start: start_date,
      end: end_date,
      orderQuantities: ordered_units_per_day,
    })),
    factors: expanded ? nullable(item.demand_factors, (value) => list(value, readFactor)) : null,
    order: {
      ...order.state,
      optionId: selectedId,
      manualQuantities: Object.fromEntries(
        Object.entries(quantities).filter(
          ([sku, quantity]) => quantity !== selected.quantities[sku],
        ),
      ),
      lines,
      metrics: readMetrics(assessment, expanded),
      previousMetrics: lastEdit ? readMetrics(lastEdit.before_assessment, expanded) : before,
      previousWarnings: lastEdit ? list(lastEdit.before_warnings, string) : null,
      warnings: list(item.warnings, string),
      explanation: string(item.explanation),
      reasonKinds: reasons,
    },
  }
}
