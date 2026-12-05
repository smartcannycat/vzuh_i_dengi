import { ApiError, createHttp } from '../api/http'
import type {
  AnalyticsApi,
  AnalyticsContext,
  AnalyticsOverview,
  AnalyticsPeriod,
  AnalyticsProduct,
  AnalyticsProductDetail,
  AnalyticsProducts,
  AnalyticsRecommendations,
  OverviewFinancials,
  RecommendationRow,
  SalesSeries,
} from './types'

type Check<T> = (value: unknown) => value is T

function record<T extends object>(fields: { [K in keyof T]-?: Check<T[K]> }): Check<T> {
  const entries = Object.entries<Check<unknown>>(fields)
  return (value): value is T => {
    if (typeof value !== 'object' || value === null || Array.isArray(value)) return false
    const row = value as Record<string, unknown>
    return entries.every(([name, check]) => check(row[name]))
  }
}

function array<T>(check: Check<T>, max = Infinity): Check<T[]> {
  return (value): value is T[] => Array.isArray(value) && value.length <= max && value.every(check)
}

function nullable<T>(check: Check<T>): Check<T | null> {
  return (value): value is T | null => value === null || check(value)
}

const text: Check<string> = (v): v is string => typeof v === 'string' && v.trim().length > 0
const flag: Check<boolean> = (v): v is boolean => typeof v === 'boolean'
const numeric: Check<number> = (v): v is number => typeof v === 'number' && Number.isFinite(v)
const units: Check<number> = (v): v is number => numeric(v) && v >= 0
const count: Check<number> = (v): v is number => units(v) && Number.isSafeInteger(v)
const percent: Check<number> = (v): v is number => units(v) && v <= 100
const rubles: Check<string> = (v): v is string => typeof v === 'string' && /^-?\d+\.\d{4}$/.test(v)
const date: Check<string> = (v): v is string => {
  if (typeof v !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(v)) return false
  const ms = Date.parse(v + 'T00:00:00Z')
  return Number.isFinite(ms) && new Date(ms).toISOString().slice(0, 10) === v
}
const periodFields = { from: date, to: date }
const periodShape = record<AnalyticsPeriod>(periodFields)
const period: Check<AnalyticsPeriod> = (v): v is AnalyticsPeriod => periodShape(v) && v.from <= v.to
const context = {
  branch_id: text,
  branch_name: text,
  timezone: text,
  data_mode: (v: unknown): v is AnalyticsContext['data_mode'] => v === 'demo' || v === 'live',
  period,
}
const productId = { sku: text, name: text }
const profit = { profit_rub: nullable(rubles), profit_estimated: flag }
const salesSeries = record<SalesSeries>({
  covered_days: count,
  total_units: nullable(units),
  buckets: array(record({ ...periodFields, sold_units: nullable(units) }), 7),
})
function wholeOrUnknown(value: number | null) {
  return value === null || count(value)
}

function validSeries(series: SalesSeries, period: AnalyticsPeriod, wholeUnits: boolean) {
  const day = 86_400_000
  const start = Date.parse(period.from)
  const days = (Date.parse(period.to) - start) / day + 1
  const span = Math.ceil(days / 7)
  const known = series.buckets.filter((bucket) => bucket.sold_units !== null)
  return (
    (known.length === 0) === (series.covered_days === 0) &&
    known.length <= series.covered_days &&
    (!wholeUnits ||
      (wholeOrUnknown(series.total_units) && known.every((bucket) => count(bucket.sold_units)))) &&
    series.covered_days <= days &&
    (series.covered_days === 0) === (series.total_units === null) &&
    series.buckets.length === Math.ceil(days / span) &&
    series.buckets.every(
      (bucket, index) =>
        Date.parse(bucket.from) === start + index * span * day &&
        Date.parse(bucket.to) === start + (Math.min((index + 1) * span, days) - 1) * day,
    )
  )
}

const financials = record<OverviewFinancials>({
  covered_days: count,
  revenue_rub: nullable(rubles),
  discount_rub: nullable(rubles),
  discount_percent: nullable(percent),
  receipts: nullable(count),
  average_check_rub: nullable(rubles),
  ...profit,
  profit_covered_products: count,
  profit_total_products: count,
  sold_units: nullable(units),
  sold_above_99_units: nullable(units),
  written_units: nullable(units),
  writeoff_cost_rub: nullable(rubles),
  causes: array(record({ name: text, units: nullable(units), cost_rub: nullable(rubles) })),
  spoilage_signal: nullable(
    record({
      title: text,
      units,
      cost_rub: rubles,
      share_percent: percent,
      total_units: units,
      total_cost_rub: rubles,
    }),
  ),
})
function validFinancials(info: OverviewFinancials, mode: AnalyticsContext['data_mode']) {
  if (
    info.profit_covered_products > info.profit_total_products ||
    (info.profit_covered_products === 0 && info.profit_rub !== null)
  )
    return false
  if (mode === 'demo') return true
  return (
    [info.sold_units, info.sold_above_99_units, info.written_units].every(wholeOrUnknown) &&
    info.causes.every((cause) => wholeOrUnknown(cause.units)) &&
    (!info.spoilage_signal ||
      (count(info.spoilage_signal.units) && count(info.spoilage_signal.total_units)))
  )
}

const overview = record<AnalyticsOverview>({
  ...context,
  financials: nullable(financials),
  actual: salesSeries,
  forecast: salesSeries,
  leaders: record({
    sold: array(record({ ...productId, sold_units: units }), 6),
    revenue: array(record({ ...productId, revenue_rub: rubles }), 6),
    profit: array(record({ ...productId, profit_rub: rubles, profit_estimated: flag }), 6),
  }),
})
const product = record<AnalyticsProduct>({
  ...productId,
  sold_units: nullable(units),
  revenue_rub: nullable(rubles),
  change_percent: nullable(numeric),
  spoiled_units: nullable(units),
  ...profit,
})
const products = record<AnalyticsProducts>({
  ...context,
  mode: (v): v is AnalyticsProducts['mode'] => v === 'financial' || v === 'history',
  items: array(product),
})
const detail = record<AnalyticsProductDetail>({
  ...context,
  ...productId,
  financials: nullable(
    record({
      covered_days: count,
      revenue_rub: nullable(rubles),
      discount_rub: nullable(rubles),
      ...profit,
      written_units: nullable(units),
      spoiled_units: nullable(units),
    }),
  ),
  history: salesSeries,
  delivery: nullable(
    record({
      date,
      ordered_units: count,
      written_units: nullable(count),
      sold_out: nullable(flag),
    }),
  ),
})
const recommendation = record<RecommendationRow>({
  ...productId,
  order_id: text,
  delivery_date: date,
  recommended_units: count,
  ordered_units: count,
  result: nullable(
    record({
      sold_units: nullable(count),
      written_units: nullable(count),
      sold_out: nullable(flag),
      stockout_days: nullable(count),
      covered_days: count,
      expected_days: count,
    }),
  ),
})
const recommendations = record<AnalyticsRecommendations>({
  ...context,
  confirmed_orders: count,
  changed_orders: count,
  changed_positions: count,
  items: array(recommendation, 100),
  next_cursor: nullable(text),
})

export function createHttpAnalytics(fetcher?: typeof fetch): AnalyticsApi {
  const request = createHttp(fetcher)

  async function get<T extends AnalyticsContext>(
    branchId: string,
    resource: string,
    check: Check<T>,
    selection?: AnalyticsPeriod,
    cursor?: string,
  ): Promise<T> {
    const path = '/api/v1/branches/' + encodeURIComponent(branchId) + '/analytics/' + resource
    const query = new URLSearchParams()
    if (selection) {
      query.set('from', selection.from)
      query.set('to', selection.to)
    }
    if (cursor) query.set('cursor', cursor)
    const { body, status } = await request(query.size ? path + '?' + query : path)
    if (
      status !== 200 ||
      !check(body) ||
      body.branch_id !== branchId ||
      (selection && (body.period.from !== selection.from || body.period.to !== selection.to))
    )
      throw new ApiError(status, 'invalid_response')
    return body
  }

  return {
    async getOverview(branchId, selection) {
      const result = await get(branchId, 'overview', overview, selection)
      if (
        (result.financials && !validFinancials(result.financials, result.data_mode)) ||
        !validSeries(result.actual, result.period, result.data_mode === 'live') ||
        !validSeries(result.forecast, result.period, false) ||
        (result.data_mode === 'live' && result.leaders.sold.some((row) => !count(row.sold_units)))
      ) {
        throw new ApiError(200, 'invalid_response')
      }
      return result
    },
    async getProducts(branchId, selection) {
      const result = await get(branchId, 'products', products, selection)
      const invalidRow = result.items.some(
        (row) =>
          (result.data_mode === 'live' &&
            (!wholeOrUnknown(row.sold_units) || !wholeOrUnknown(row.spoiled_units))) ||
          (result.mode === 'history' &&
            (row.sold_units === null ||
              row.revenue_rub !== null ||
              row.change_percent !== null ||
              row.spoiled_units !== null ||
              row.profit_rub !== null)),
      )
      if (invalidRow || new Set(result.items.map(({ sku }) => sku)).size !== result.items.length) {
        throw new ApiError(200, 'invalid_response')
      }
      return result
    },
    async getProduct(branchId, sku, selection) {
      const result = await get(branchId, 'products/' + encodeURIComponent(sku), detail, selection)
      if (
        result.sku !== sku ||
        !validSeries(result.history, result.period, result.data_mode === 'live') ||
        (result.data_mode === 'live' &&
          result.financials &&
          (!wholeOrUnknown(result.financials.written_units) ||
            !wholeOrUnknown(result.financials.spoiled_units)))
      ) {
        throw new ApiError(200, 'invalid_response')
      }
      return result
    },
    async getRecommendations(branchId, selection, cursor) {
      const result = await get(branchId, 'recommendations', recommendations, selection, cursor)
      if (
        result.changed_orders > result.confirmed_orders ||
        result.changed_positions < Math.max(result.changed_orders, result.items.length) ||
        result.items.some(
          (row) =>
            row.recommended_units === row.ordered_units ||
            row.delivery_date < result.period.from ||
            row.delivery_date > result.period.to ||
            (row.result !== null &&
              (row.result.covered_days > row.result.expected_days ||
                (row.result.stockout_days !== null &&
                  row.result.stockout_days > row.result.covered_days))),
        ) ||
        (result.next_cursor !== null && (!result.items.length || result.next_cursor === cursor))
      )
        throw new ApiError(200, 'invalid_response')
      return result
    },
  }
}
