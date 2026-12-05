import { ApiError, createHttp } from './http'

type DayStatus = 'missing' | 'closed' | 'pending' | 'final'
interface Measure {
  value: number | null
  complete: boolean
}
interface PeriodMeasure {
  total: number | null
  complete: boolean
  complete_days: number
  mean_per_working_day: string | null
}
type Measures<T> = Record<string, T>

interface PeriodReport {
  date_from: string
  date_to: string
  working_days: number
  unknown_days: number
  metrics: Measures<PeriodMeasure>
  days: {
    date: string
    order_id: string | null
    status: DayStatus
    metrics: Measures<Measure>
    incomplete_reasons: Record<string, string>
  }[]
}

export interface BranchReconciliation {
  branch_id: string
  timezone: string
  period: PeriodReport
  comparison: PeriodReport | null
  changes: Measures<{ mean_delta: string | null; percent_delta: string | null }> | null
}

export interface OrderReconciliation {
  order_id: string
  version: number
  branch_id: string
  timezone: string
  delivery_date: string
  day_status: DayStatus
  items: {
    sku: string
    workshop_id: string | null
    submission_id: string | null
    metrics: Measures<Measure>
    unavailability: { start: string; end: string }[]
  }[]
  workshops: {
    workshop_id: string
    submission_id: string
    document_ref: string | null
    shipment_closed_at: string | null
    receipt_closed_at: string | null
  }[]
}

function invalid(): never {
  throw new ApiError(200, 'invalid_response')
}
function object(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : invalid()
}
function list<T>(value: unknown, read: (value: unknown) => T) {
  return Array.isArray(value) ? value.map(read) : invalid()
}
function map<T>(value: unknown, read: (value: unknown) => T) {
  return Object.fromEntries(Object.entries(object(value)).map(([key, item]) => [key, read(item)]))
}
function nullable<T>(value: unknown, read: (value: unknown) => T) {
  return value === null ? null : read(value)
}
function text(value: unknown) {
  return typeof value === 'string' && value.trim() ? value : invalid()
}
function integer(value: unknown) {
  return typeof value === 'number' && Number.isSafeInteger(value) ? value : invalid()
}
function flag(value: unknown) {
  return typeof value === 'boolean' ? value : invalid()
}
function decimal(value: unknown) {
  return /^-?\d+\.\d{4}$/.test(text(value)) ? text(value) : invalid()
}
function dayStatus(value: unknown): DayStatus {
  return value === 'missing' || value === 'closed' || value === 'pending' || value === 'final'
    ? value
    : invalid()
}
function measure(value: unknown): Measure {
  const row = object(value)
  return { value: nullable(row.value, integer), complete: flag(row.complete) }
}
function period(value: unknown): PeriodReport {
  const row = object(value)
  return {
    date_from: text(row.date_from),
    date_to: text(row.date_to),
    working_days: integer(row.working_days),
    unknown_days: integer(row.unknown_days),
    metrics: map(row.metrics, (value) => {
      const metric = object(value)
      return {
        total: nullable(metric.total, integer),
        complete: flag(metric.complete),
        complete_days: integer(metric.complete_days),
        mean_per_working_day: nullable(metric.mean_per_working_day, decimal),
      }
    }),
    days: list(row.days, (value) => {
      const day = object(value)
      return {
        date: text(day.date),
        order_id: nullable(day.order_id, text),
        status: dayStatus(day.status),
        metrics: map(day.metrics, measure),
        incomplete_reasons: map(day.incomplete_reasons, text),
      }
    }),
  }
}

export function createReconciliationApi(request = createHttp()) {
  return {
    async getBranch(
      branchId: string,
      from: string,
      to: string,
      comparison?: { from: string; to: string },
    ): Promise<BranchReconciliation> {
      const query = new URLSearchParams({ date_from: from, date_to: to })
      if (comparison) {
        query.set('compare_from', comparison.from)
        query.set('compare_to', comparison.to)
      }
      const row = object(
        (
          await request(
            '/api/v1/branches/' + encodeURIComponent(branchId) + '/reconciliation?' + query,
          )
        ).body,
      )
      const current = period(row.period)
      const baseline = nullable(row.comparison, period)
      if (
        row.branch_id !== branchId ||
        current.date_from !== from ||
        current.date_to !== to ||
        (comparison
          ? baseline?.date_from !== comparison.from || baseline.date_to !== comparison.to
          : baseline !== null)
      )
        invalid()
      return {
        branch_id: branchId,
        timezone: text(row.timezone),
        period: current,
        comparison: baseline,
        changes: nullable(row.changes, (value) =>
          map(value, (change) => {
            const entry = object(change)
            return {
              mean_delta: nullable(entry.mean_delta, decimal),
              percent_delta: nullable(entry.percent_delta, decimal),
            }
          }),
        ),
      }
    },
    async getOrder(orderId: string): Promise<OrderReconciliation> {
      const row = object(
        (await request('/api/v1/orders/' + encodeURIComponent(orderId) + '/reconciliation')).body,
      )
      if (row.order_id !== orderId) invalid()
      return {
        order_id: orderId,
        version: integer(row.version),
        branch_id: text(row.branch_id),
        timezone: text(row.timezone),
        delivery_date: text(row.delivery_date),
        day_status: dayStatus(row.day_status),
        items: list(row.items, (value) => {
          const item = object(value)
          return {
            sku: text(item.sku),
            workshop_id: nullable(item.workshop_id, text),
            submission_id: nullable(item.submission_id, text),
            metrics: map(item.metrics, measure),
            unavailability: list(item.unavailability, (value) => {
              const interval = object(value)
              return { start: text(interval.start), end: text(interval.end) }
            }),
          }
        }),
        workshops: list(row.workshops, (value) => {
          const workshop = object(value)
          return {
            workshop_id: text(workshop.workshop_id),
            submission_id: text(workshop.submission_id),
            document_ref: nullable(workshop.document_ref, text),
            shipment_closed_at: nullable(workshop.shipment_closed_at, text),
            receipt_closed_at: nullable(workshop.receipt_closed_at, text),
          }
        }),
      }
    },
  }
}
