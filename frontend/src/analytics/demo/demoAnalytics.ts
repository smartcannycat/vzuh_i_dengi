import { ApiError } from '../../api/http'
import { offsetDate } from '../../orders/format'
import type { DemoOrdersApi } from '../../orders/types'
import type { AnalyticsApi, AnalyticsContext, AnalyticsPeriod, RecommendationRow } from '../types'
import {
  dailyHistory,
  deliveries,
  firstReportDate,
  forecastStart,
  forecastUnits,
  lastReportDate,
  productTotals,
} from './report'
import { pointHistory, rankLeaders, salesReport, salesSeries } from './salesReport'

const defaultPeriod = { from: offsetDate(lastReportDate, -6), to: lastReportDate }
const names = new Map(productTotals.map(([sku, name]) => [sku, name]))
const pageSize = 100

function validDate(value: string) {
  return (
    /^\d{4}-\d{2}-\d{2}$/.test(value) &&
    Number.isFinite(Date.parse(value)) &&
    new Date(value).toISOString().slice(0, 10) === value
  )
}

function context(branchId: string, period = defaultPeriod): AnalyticsContext {
  if (branchId !== 'demo') throw new ApiError(404, 'branch_not_found')
  if (!validDate(period.from) || !validDate(period.to) || period.from > period.to) {
    throw new ApiError(422, 'invalid_period')
  }
  return {
    branch_id: branchId,
    branch_name: 'Тухачевского, 31',
    timezone: 'Asia/Vladivostok',
    data_mode: 'demo',
    period: { ...period },
  }
}

function recommendations(orders: DemoOrdersApi, period: AnalyticsPeriod) {
  const local = orders.confirmedChanges(period.from, period.to)
  const overridden = new Set(local.map((order) => order.deliveryDate))
  const examples = deliveries.filter(
    (row) => row.date >= period.from && row.date <= period.to && !overridden.has(row.date),
  )
  const items: RecommendationRow[] = examples.map((row) => ({
    order_id: 'sample-' + row.date,
    delivery_date: row.date,
    sku: row.sku,
    name: names.get(row.sku)!,
    recommended_units: row.recommended,
    ordered_units: row.ordered,
    result: {
      sold_units: row.sold,
      written_units: row.written,
      sold_out: row.soldOut,
      stockout_days: null,
      covered_days: 1,
      expected_days: 1,
    },
  }))
  for (const order of local) {
    items.push(
      ...order.changes.map((change) => ({
        order_id: order.orderId,
        delivery_date: order.deliveryDate,
        sku: change.sku,
        name: change.name,
        recommended_units: change.recommended,
        ordered_units: change.ordered,
        result: null,
      })),
    )
  }
  items.sort(
    (a, b) =>
      b.delivery_date.localeCompare(a.delivery_date) ||
      a.order_id.localeCompare(b.order_id) ||
      a.sku.localeCompare(b.sku),
  )
  return {
    confirmed_orders: new Set(examples.map((row) => row.date)).size + local.length,
    changed_orders: new Set(items.map((row) => row.order_id)).size,
    changed_positions: items.length,
    items,
  }
}

export function createDemoAnalytics(orders: DemoOrdersApi): AnalyticsApi {
  let cached: { from: string; to: string; result: ReturnType<typeof salesReport> } | undefined
  let snapshot: { id: string; result: ReturnType<typeof recommendations> } | undefined
  function reportFor(period: AnalyticsPeriod) {
    if (cached?.from !== period.from || cached.to !== period.to) {
      cached = { ...period, result: salesReport(period) }
    }
    return cached.result
  }

  return {
    async getOverview(branchId, period) {
      const current = context(branchId, period)
      const report = reportFor(current.period)
      return {
        ...current,
        financials: report?.financials ?? null,
        actual: salesSeries(current.period, firstReportDate, pointHistory),
        forecast: salesSeries(current.period, forecastStart, forecastUnits),
        leaders: rankLeaders(report?.rows.map((row) => row.product) ?? []),
      }
    },
    async getProducts(branchId, period) {
      const current = context(branchId, period)
      const report = reportFor(current.period)
      return {
        ...current,
        mode: report ? 'financial' : 'history',
        items: report?.rows.map((row) => row.product) ?? [],
      }
    },
    async getProduct(branchId, sku, period) {
      const current = context(branchId, period)
      const name = names.get(sku)
      if (!name) throw new ApiError(404, 'product_not_found')
      const report = reportFor(current.period)
      const row = report?.rows.find((entry) => entry.product.sku === sku)
      const { from, to } = current.period
      const delivery = deliveries.find(
        (d) =>
          d.sku === sku &&
          d.date >= from &&
          d.date <= to &&
          !orders.confirmedChanges(d.date, d.date).length,
      )
      return {
        ...current,
        sku,
        name,
        financials:
          row && report
            ? {
                covered_days: report.financials.covered_days,
                revenue_rub: row.product.revenue_rub,
                profit_rub: row.product.profit_rub,
                profit_estimated: row.product.profit_estimated,
                discount_rub: row.discount_rub,
                written_units: row.written_units,
                spoiled_units: row.product.spoiled_units,
              }
            : null,
        history: salesSeries(current.period, firstReportDate, dailyHistory[sku]?.sold ?? []),
        delivery: delivery
          ? {
              date: delivery.date,
              ordered_units: delivery.ordered,
              written_units: delivery.written,
              sold_out: delivery.soldOut,
            }
          : null,
      }
    },
    async getRecommendations(branchId, period, cursor) {
      const current = context(branchId, period)
      const { from, to } = current.period
      let start = 0
      if (cursor === undefined) {
        snapshot = { id: crypto.randomUUID(), result: recommendations(orders, current.period) }
      } else {
        const [cursorFrom, cursorTo, id, offset, extra] = cursor.split('/')
        start = Number(offset)
        if (
          cursorFrom !== from ||
          cursorTo !== to ||
          !id ||
          extra !== undefined ||
          !Number.isSafeInteger(start) ||
          start < pageSize ||
          start % pageSize !== 0
        ) {
          throw new ApiError(422, 'invalid_cursor')
        }
        if (id !== snapshot?.id) throw new ApiError(409, 'cursor_expired')
      }
      const result = snapshot.result
      if (cursor !== undefined && start >= result.items.length)
        throw new ApiError(422, 'invalid_cursor')
      const end = start + pageSize
      return {
        ...current,
        ...result,
        items: result.items.slice(start, end),
        next_cursor: end < result.items.length ? [from, to, snapshot.id, end].join('/') : null,
      }
    },
  }
}
