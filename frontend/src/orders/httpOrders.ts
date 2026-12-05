import { ApiError, createHttp } from '../api/http'
import type {
  ComparisonPeriod,
  DemandFactor,
  Metrics,
  OrderLine,
  OrderOption,
  OrderPlan,
  OrderSnapshot,
  OrdersApi,
  Quantities,
  ReasonKind,
  Submission,
} from './types'

type JsonObject = Record<string, unknown>

const optionLabels: Record<string, string> = {
  lean: 'Меньше списаний',
  balance: 'Баланс',
  stock: 'Запас ходовых блюд',
}

export function createHttpOrders(request = createHttp()): OrdersApi {
  const orderPath = (id: string) => '/api/v1/orders/' + encodeURIComponent(id)
  return {
    async getPlan(branchId) {
      const path = '/api/v1/branches/' + encodeURIComponent(branchId) + '/plan'
      try {
        const { body, status } = await request(path)
        if (status === 204 || body === null) return null
        const plan = readPlan(body)
        return plan.branchId === branchId ? plan : invalid()
      } catch (error) {
        if (error instanceof ApiError && error.status === 404 && error.code === 'plan_not_found') {
          return null
        }
        throw error
      }
    },
    async getOrder(orderId) {
      const { body } = await request(orderPath(orderId))
      return snapshotForOrder(body, orderId)
    },
    async patchDraft(orderId, patch) {
      const { body } = await request(orderPath(orderId), {
        method: 'PATCH',
        body: {
          version: patch.version,
          option_id: patch.optionId,
          quantities: patch.quantities,
        },
      })
      const snapshot = snapshotForOrder(body, orderId)
      if (snapshot.version <= patch.version || snapshot.optionId !== patch.optionId) invalid()
      return snapshot
    },
    async confirm(orderId, version, reason) {
      const { status, body } = await request(orderPath(orderId) + '/confirm', {
        method: 'POST',
        body: { version, ...(reason ? { reason } : {}) },
      })
      if (status !== 200 && status !== 202) invalid()
      return list(object(body).submissions, readSubmission)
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

function optionalList<T>(value: unknown, read: (item: unknown) => T): T[] {
  return value == null ? [] : list(value, read)
}

function text(value: unknown): string {
  return typeof value === 'string' && value.trim() ? value : invalid()
}

function optionalText(value: unknown): string | null {
  return value == null ? null : text(value)
}

function integer(value: unknown): number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : invalid()
}

function optionalInteger(value: unknown): number | null {
  return value == null ? null : integer(value)
}

function decimal(value: unknown): number | null {
  if (value == null) return null
  if (typeof value !== 'number' || !Number.isFinite(value)) invalid()
  return value
}

function money(value: unknown): string | null {
  if (value == null) return null
  if (typeof value !== 'string' || !/^-?\d+(?:\.\d+)?$/.test(value)) invalid()
  return value
}

function date(value: unknown): string {
  const iso = text(value)
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) invalid()
  const day = new Date(iso + 'T00:00:00Z')
  if (!Number.isFinite(day.getTime()) || day.toISOString().slice(0, 10) !== iso) invalid()
  return iso
}

function record<T>(value: unknown, read: (item: unknown) => T): Record<string, T> {
  return Object.fromEntries(Object.entries(object(value)).map(([key, item]) => [key, read(item)]))
}

function readMetrics(value: unknown): Metrics {
  const item = object(value)
  return {
    revenue: money(item.mean_revenue_rub),
    margin: money(item.mean_margin_rub),
    lostRevenue: money(item.mean_lost_revenue_rub),
    wasteCost: money(item.mean_waste_cost_rub),
    potentialRevenue: money(item.potential_revenue_rub),
  }
}

function readOption(value: unknown): OrderOption {
  const item = object(value)
  const id = text(item.id)
  return {
    id,
    label: optionalText(item.label) ?? (Object.hasOwn(optionLabels, id) ? optionLabels[id] : id),
    quantities: record(item.quantities, integer),
    metrics: readMetrics(item.metrics),
  }
}

function readLine(value: unknown): OrderLine {
  const item = object(value)
  const risk = item.risk
  const baseline = item.baseline_demand == null ? {} : object(item.baseline_demand)
  return {
    sku: text(item.sku),
    name: text(item.name),
    category: optionalText(item.category),
    workshopId: optionalText(item.workshop_id),
    availableStock: optionalInteger(item.available_stock_qty),
    demand: decimal(item.demand_qty),
    baselineDemand: { 1: decimal(baseline[1]), 7: decimal(baseline[7]), 30: decimal(baseline[30]) },
    shelfHours: optionalInteger(item.shelf_life_hours),
    expectedShortage: decimal(item.expected_shortage_qty),
    expectedWaste: decimal(item.expected_waste_qty),
    risk:
      risk === 'above_threshold' || risk === 'unknown' || risk === 'within_threshold' ? risk : null,
    explanation: optionalText(item.explanation),
  }
}

function readSubmission(value: unknown): Submission {
  const item = object(value)
  return {
    id: text(item.submission_id),
    workshopId: text(item.workshop_id),
    status: text(item.status),
    documentRef: optionalText(item.document_ref),
  }
}

function readReasons(item: JsonObject): ReasonKind[] {
  const known = optionalList(item.reason_kinds, text).filter(
    (kind) => kind === 'risk_above_threshold' || kind === 'risk_unknown',
  )
  const reasons = [...new Set(known)]
  return reasons.length ? reasons : item.requires_reason === true ? ['other'] : []
}

function readSnapshot(value: unknown): OrderSnapshot {
  const item = object(value)
  const status = item.status
  if (status !== 'draft' && status !== 'confirmed') invalid()
  const quantities: Quantities = record(item.quantities, integer)
  const lines = list(item.lines, readLine)
  const manual = item.manual_quantities == null ? {} : record(item.manual_quantities, integer)
  const skus = new Set(lines.map(({ sku }) => sku))
  if (
    skus.size !== lines.length ||
    Object.keys(quantities).some((sku) => !skus.has(sku)) ||
    Object.entries(manual).some(
      ([sku, quantity]) => !Object.hasOwn(quantities, sku) || quantities[sku] !== quantity,
    )
  )
    invalid()
  return {
    id: text(item.order_id),
    version: integer(item.version),
    calculationId: text(item.calculation_id),
    status,
    optionId: optionalText(item.option_id),
    quantities,
    manualQuantities: manual,
    lines,
    metrics: item.evaluation == null ? null : readMetrics(item.evaluation),
    previousMetrics:
      item.previous_evaluation == null ? null : readMetrics(item.previous_evaluation),
    warnings: optionalList(item.warnings, text),
    previousWarnings: item.previous_warnings == null ? null : list(item.previous_warnings, text),
    reasonKinds: readReasons(item),
    submissions: optionalList(item.submissions, readSubmission),
  }
}

function snapshotForOrder(value: unknown, orderId: string) {
  const order = readSnapshot(value)
  return order.id === orderId ? order : invalid()
}

function readPeriod(value: unknown): ComparisonPeriod {
  const item = object(value)
  const days = item.days
  if (days !== 1 && days !== 7 && days !== 30) invalid()
  return {
    days,
    start: date(item.start),
    end: date(item.end),
    orderQuantities: item.order_quantities == null ? {} : record(item.order_quantities, decimal),
  }
}

function readFactor(value: unknown): DemandFactor {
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
  return {
    id: text(item.id),
    kind,
    name: text(item.name),
    start: item.start == null ? null : date(item.start),
    end: item.end == null ? null : date(item.end),
    sku: optionalText(item.sku),
    impact: decimal(item.impact_qty),
  }
}

function readPlan(value: unknown): OrderPlan {
  const item = object(value)
  const order = readSnapshot(item.order)
  const options = list(item.options, readOption)
  const recommendedId = optionalText(item.recommended_id)
  if (
    options.length !== 3 ||
    new Set(options.map(({ id }) => id)).size !== options.length ||
    [recommendedId, order.optionId].some(
      (id) => id !== null && !options.some((option) => option.id === id),
    )
  )
    invalid()
  const workshops = item.workshops == null ? {} : record(item.workshops, text)
  return {
    branchId: text(item.branch_id),
    branchName: optionalText(item.branch_name) ?? text(item.branch_id),
    orderDate: date(item.order_date),
    deliveryDate: date(item.delivery_date),
    deliveryTime: optionalText(item.delivery_time),
    asOf: optionalText(item.as_of),
    workshops,
    options,
    recommendedId,
    recommendationReason: optionalText(item.reason_code),
    comparisonPeriods: optionalList(item.comparison_periods, readPeriod),
    factors: optionalList(item.demand_factors, readFactor),
    order,
  }
}
