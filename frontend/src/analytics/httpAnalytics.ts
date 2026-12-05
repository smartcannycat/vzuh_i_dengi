import { ApiError, createHttp } from '../api/http'
import type {
  AnalyticsApi,
  AnalyticsContext,
  AnalyticsOverview,
  AnalyticsPeriod,
  AnalyticsProduct,
  AnalyticsProductDeliveries,
  AnalyticsProductDetail,
  AnalyticsProducts,
  AnalyticsRecommendations,
  OverviewFinancials,
  ObservedUnits,
  RecommendationRow,
  RecommendationScope,
  SalesSeries,
} from './types'
import { recommendationScopes, writeoffCategories } from './types'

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

function optional<T>(check: Check<T>): Check<T | undefined> {
  return (value): value is T | undefined => value === undefined || check(value)
}

function oneOf<T extends string>(values: readonly T[]): Check<T> {
  return (value): value is T => values.some((entry) => entry === value)
}

const text: Check<string> = (v): v is string => typeof v === 'string' && v.trim().length > 0
const flag: Check<boolean> = (v): v is boolean => typeof v === 'boolean'
const numeric: Check<number> = (v): v is number => typeof v === 'number' && Number.isFinite(v)
const units: Check<number> = (v): v is number => numeric(v) && v >= 0
const count: Check<number> = (v): v is number => units(v) && Number.isSafeInteger(v)
const integer: Check<number> = (v): v is number => numeric(v) && Number.isSafeInteger(v)
const dateTime: Check<string> = (v): v is string =>
  typeof v === 'string' && /T.*(?:Z|[+-]\d\d:\d\d)$/.test(v) && Number.isFinite(Date.parse(v))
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
const scope = oneOf(recommendationScopes)
const coverage = oneOf(['none', 'partial', 'complete'] as const)
const dayCoverageShape = record({ covered_days: count, complete_days: count })
const dayCoverage: typeof dayCoverageShape = (value): value is import('./types').DayCoverage =>
  dayCoverageShape(value) && value.complete_days <= value.covered_days
const dailyFields = { date, coverage: optional(oneOf(['partial', 'complete'] as const)) }
const dailySale = record({ ...dailyFields, sold_units: units })
const dailyNetSale = record({ ...dailyFields, sold_units: numeric })
const writeoff = {
  units: nullable(units),
  cost_rub: nullable(rubles),
  coverage: optional(record({ units: dayCoverage, cost_rub: dayCoverage })),
}
const observed = record({ units: nullable(integer), coverage })
const observedUnits: typeof observed = (v): v is ObservedUnits =>
  observed(v) && (v.coverage === 'none') === (v.units === null)
const fulfillment = record({
  ordered: observedUnits,
  shipped: observedUnits,
  received: observedUnits,
  shortfall_units: nullable(count),
  reconciliation_status: optional(oneOf(['unknown', 'open', 'closed', 'not_applicable'] as const)),
})
const availability = record({
  coverage: optional(coverage),
  stockout_days: nullable(count),
  unavailable_minutes: nullable(units),
  observed_minutes: nullable(units),
  expected_minutes: nullable(units),
})
const salesMix = record({
  full_price_units: nullable(units),
  promo_units: nullable(units),
  markdown_units: nullable(units),
  returned_units: nullable(units),
  net_sold_units: nullable(numeric),
  coverage: optional(
    record({
      full_price_units: dayCoverage,
      promo_units: dayCoverage,
      markdown_units: dayCoverage,
      returned_units: dayCoverage,
      net_sold_units: dayCoverage,
    }),
  ),
})
const deliveryResult = record({
  window_from: nullable(dateTime),
  window_to: nullable(dateTime),
  expected_days: nullable(count),
  covered_days: count,
  sold: observedUnits,
  written: observedUnits,
  sold_out: nullable(flag),
  availability,
  outcome: nullable(oneOf(['sold_through', 'stockout_or_writeoff'] as const)),
})
function seriesWith(check: Check<number>) {
  return record<SalesSeries>({
    covered_days: count,
    complete_days: optional(count),
    total_units: nullable(check),
    buckets: array(
      record({
        ...periodFields,
        sold_units: nullable(check),
        covered_days: optional(count),
        complete_days: optional(count),
      }),
      7,
    ),
  })
}
const salesSeries = seriesWith(units)
const netSalesSeries = seriesWith(numeric)

function wholeOrUnknown(value: number | null) {
  return value === null || count(value)
}

function validSeries(series: SalesSeries, period: AnalyticsPeriod, check?: Check<number>) {
  const day = 86_400_000
  const start = Date.parse(period.from)
  const days = (Date.parse(period.to) - start) / day + 1
  const span = Math.ceil(days / 7)
  const known = series.buckets.filter((bucket) => bucket.sold_units !== null)
  return (
    (known.length === 0) === (series.covered_days === 0) &&
    known.length <= series.covered_days &&
    (!check ||
      ((series.total_units === null || check(series.total_units)) &&
        known.every((bucket) => check(bucket.sold_units)))) &&
    series.covered_days <= days &&
    (series.complete_days === undefined || series.complete_days <= series.covered_days) &&
    (series.covered_days === 0) === (series.total_units === null) &&
    series.buckets.length === Math.ceil(days / span) &&
    series.buckets.every(
      (bucket, index) =>
        Date.parse(bucket.from) === start + index * span * day &&
        Date.parse(bucket.to) === start + (Math.min((index + 1) * span, days) - 1) * day,
    )
  )
}

const writeoffs = {
  written_units: nullable(units),
  writeoff_cost_rub: nullable(rubles),
  causes: array(
    record({
      name: text,
      ...writeoff,
      cause_code: optional(text),
      category: optional(oneOf(writeoffCategories)),
      is_spoilage: optional(nullable(flag)),
    }),
  ),
  writeoffs_by_category: optional(
    record({
      surplus: record(writeoff),
      damage: record(writeoff),
      marketing: record(writeoff),
      staff_meals: record(writeoff),
      other: record(writeoff),
      unclassified: record(writeoff),
    }),
  ),
  spoilage_signal: nullable(
    record({
      title: text,
      cause_code: optional(text),
      units,
      cost_rub: rubles,
      share_percent: percent,
      total_units: units,
      total_cost_rub: rubles,
    }),
  ),
}
const financials = record<OverviewFinancials>({
  covered_days: count,
  coverage: optional(
    record({
      revenue_rub: dayCoverage,
      discount_rub: dayCoverage,
      receipts: dayCoverage,
      profit_rub: dayCoverage,
      sold_units: dayCoverage,
      sold_above_99_units: dayCoverage,
    }),
  ),
  revenue_rub: nullable(rubles),
  discount_rub: nullable(rubles),
  discount_percent: nullable(percent),
  receipts: nullable(count),
  average_check_rub: nullable(rubles),
  ...profit,
  profit_covered_products: count,
  profit_total_products: count,
  sold_units: nullable(numeric),
  sold_above_99_units: nullable(units),
  ...writeoffs,
})
function validFinancials(info: OverviewFinancials, mode: AnalyticsContext['data_mode']) {
  if (
    info.profit_covered_products > info.profit_total_products ||
    (info.profit_covered_products === 0 && info.profit_rub !== null)
  )
    return false
  if (mode === 'demo') return true
  return (
    (info.sold_units === null || integer(info.sold_units)) &&
    [info.sold_above_99_units, info.written_units].every(wholeOrUnknown) &&
    info.causes.every((cause) => wholeOrUnknown(cause.units)) &&
    (!info.spoilage_signal ||
      (count(info.spoilage_signal.units) && count(info.spoilage_signal.total_units)))
  )
}

const overview = record<AnalyticsOverview>({
  ...context,
  writeoffs: optional(
    record({
      ...writeoffs,
      coverage: record({ written_units: dayCoverage, writeoff_cost_rub: dayCoverage }),
    }),
  ),
  daily_actual: optional(array(dailyNetSale)),
  forecast_comparison: optional(
    record({
      comparable_days: count,
      actual_units: nullable(numeric),
      forecast_units: nullable(units),
    }),
  ),
  sales_mix: optional(salesMix),
  popular_availability: optional(availability),
  fulfillment: optional(fulfillment),
  forecast_sources: optional(
    array(
      record({
        date,
        calculation_id: text,
        issued_at: dateTime,
        as_of: dateTime,
        sold_units: units,
      }),
    ),
  ),
  financials: nullable(financials),
  actual: netSalesSeries,
  forecast: salesSeries,
  leaders: record({
    sold: array(record({ ...productId, sold_units: numeric }), 6),
    revenue: array(record({ ...productId, revenue_rub: rubles }), 6),
    profit: array(record({ ...productId, profit_rub: rubles, profit_estimated: flag }), 6),
  }),
})
const product = record<AnalyticsProduct>({
  ...productId,
  coverage: optional(
    record({
      sold_units: dayCoverage,
      revenue_rub: dayCoverage,
      profit_rub: dayCoverage,
      written_units: dayCoverage,
      spoiled_units: dayCoverage,
    }),
  ),
  fulfillment: optional(fulfillment),
  written_units: optional(nullable(units)),
  availability: optional(availability),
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
  fulfillment: optional(fulfillment),
  sales_mix: optional(salesMix),
  written_units: optional(nullable(units)),
  spoiled_units: optional(nullable(units)),
  writeoff_cost_rub: optional(nullable(rubles)),
  availability: optional(availability),
  daily_sales: optional(array(dailySale)),
  writeoff_coverage: optional(
    record({
      written_units: dayCoverage,
      spoiled_units: dayCoverage,
      writeoff_cost_rub: dayCoverage,
    }),
  ),
  financials: nullable(
    record({
      covered_days: count,
      coverage: optional(
        record({ revenue_rub: dayCoverage, discount_rub: dayCoverage, profit_rub: dayCoverage }),
      ),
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
  recommended_units: nullable(count),
  ordered_units: count,
  order_version: optional(count),
  calculation_id: optional(nullable(text)),
  selected_option_units: optional(nullable(count)),
  model_recommended_units: optional(nullable(count)),
  fulfillment: optional(fulfillment),
  delivery_result: optional(nullable(deliveryResult)),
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
  scope: optional(scope),
  model_changed_orders: optional(count),
  model_changed_positions: optional(count),
  model_comparable_positions: optional(count),
  confirmed_orders: count,
  confirmed_positions: optional(count),
  manual_comparable_positions: optional(count),
  changed_orders: count,
  changed_positions: count,
  items: array(recommendation, 100),
  next_cursor: nullable(text),
})

const deliveries = record<AnalyticsProductDeliveries>({
  ...context,
  sku: text,
  items: array(
    record({
      order_id: text,
      order_version: count,
      delivery_date: date,
      workshop_id: nullable(text),
      fulfillment,
      delivery_result: nullable(deliveryResult),
      receipts: nullable(
        array(record({ receipt_id: text, received_at: dateTime, units: nullable(count) })),
      ),
    }),
    100,
  ),
  next_cursor: nullable(text),
})

function inPeriod(date: string, period: AnalyticsPeriod) {
  return date >= period.from && date <= period.to
}

function validDatedRows(
  rows: { date: string; sold_units: number }[],
  period: AnalyticsPeriod,
  check?: Check<number>,
) {
  return rows.every(
    (row, i) =>
      inPeriod(row.date, period) &&
      (i === 0 || rows[i - 1].date < row.date) &&
      (!check || check(row.sold_units)),
  )
}

export function createHttpAnalytics(fetcher?: typeof fetch): AnalyticsApi {
  const request = createHttp(fetcher)

  async function get<T extends AnalyticsContext>(
    branchId: string,
    resource: string,
    check: Check<T>,
    selection?: AnalyticsPeriod,
    cursor?: string,
    requestedScope?: RecommendationScope,
  ): Promise<T> {
    const path = '/api/v1/branches/' + encodeURIComponent(branchId) + '/analytics/' + resource
    const query = new URLSearchParams()
    if (selection) {
      query.set('from', selection.from)
      query.set('to', selection.to)
    }
    if (cursor) query.set('cursor', cursor)
    if (requestedScope && requestedScope !== 'manual') query.set('scope', requestedScope)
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
        !validSeries(
          result.actual,
          result.period,
          result.data_mode === 'live' ? integer : undefined,
        ) ||
        !validSeries(result.forecast, result.period) ||
        (result.forecast_sources && !validDatedRows(result.forecast_sources, result.period)) ||
        (result.data_mode === 'live' &&
          result.forecast_comparison?.actual_units != null &&
          !integer(result.forecast_comparison.actual_units)) ||
        (result.daily_actual &&
          !validDatedRows(
            result.daily_actual,
            result.period,
            result.data_mode === 'live' ? integer : undefined,
          )) ||
        (result.data_mode === 'live' && result.leaders.sold.some((row) => !integer(row.sold_units)))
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
            ((!row.fulfillment && (row.sold_units === null || row.spoiled_units !== null)) ||
              row.revenue_rub !== null ||
              row.change_percent !== null ||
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
        !validSeries(
          result.history,
          result.period,
          result.data_mode === 'live' ? count : undefined,
        ) ||
        (result.daily_sales &&
          !validDatedRows(
            result.daily_sales,
            result.period,
            result.data_mode === 'live' ? count : undefined,
          )) ||
        (result.data_mode === 'live' &&
          result.financials &&
          (!wholeOrUnknown(result.financials.written_units) ||
            !wholeOrUnknown(result.financials.spoiled_units)))
      ) {
        throw new ApiError(200, 'invalid_response')
      }
      return result
    },
    async getRecommendations(branchId, selection, cursor, requestedScope = 'manual') {
      const result = await get(
        branchId,
        'recommendations',
        recommendations,
        selection,
        cursor,
        requestedScope,
      )
      if (
        (result.scope ?? 'manual') !== requestedScope ||
        result.changed_orders > result.confirmed_orders ||
        result.changed_positions < result.changed_orders ||
        (requestedScope === 'manual' && result.changed_positions < result.items.length) ||
        (requestedScope === 'model' &&
          (result.model_changed_positions ?? 0) < result.items.length) ||
        (requestedScope === 'all' && (result.confirmed_positions ?? 0) < result.items.length) ||
        result.items.some(
          (row) =>
            (requestedScope === 'manual' &&
              (row.recommended_units === null || row.recommended_units === row.ordered_units)) ||
            (requestedScope === 'model' &&
              (row.model_recommended_units == null ||
                row.model_recommended_units === row.ordered_units)) ||
            !inPeriod(row.delivery_date, result.period) ||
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
    async getDeliveries(branchId, sku, selection, cursor) {
      const result = await get(
        branchId,
        'products/' + encodeURIComponent(sku) + '/deliveries',
        deliveries,
        selection,
        cursor,
      )
      if (
        result.sku !== sku ||
        result.items.some((row) => !inPeriod(row.delivery_date, result.period)) ||
        (result.next_cursor !== null && (!result.items.length || result.next_cursor === cursor))
      )
        throw new ApiError(200, 'invalid_response')
      return result
    },
  }
}
