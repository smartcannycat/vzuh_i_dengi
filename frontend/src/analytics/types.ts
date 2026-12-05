export interface AnalyticsPeriod {
  from: string
  to: string
}

export interface AnalyticsContext {
  branch_id: string
  branch_name: string
  timezone: string
  data_mode: 'demo' | 'live'
  period: AnalyticsPeriod
}

export interface SalesSeries {
  covered_days: number
  complete_days?: number
  total_units: number | null
  buckets: (AnalyticsPeriod & {
    sold_units: number | null
    covered_days?: number
    complete_days?: number
  })[]
}

export interface DayCoverage {
  covered_days: number
  complete_days: number
}
export interface DailySale {
  date: string
  sold_units: number
  coverage?: 'partial' | 'complete'
}

export interface ObservedUnits {
  units: number | null
  coverage: 'none' | 'partial' | 'complete'
}

export interface Fulfillment {
  ordered: ObservedUnits
  shipped: ObservedUnits
  received: ObservedUnits
  shortfall_units: number | null
  reconciliation_status?: 'unknown' | 'open' | 'closed' | 'not_applicable'
}

export interface Availability {
  coverage?: ObservedUnits['coverage']
  stockout_days: number | null
  unavailable_minutes: number | null
  observed_minutes: number | null
  expected_minutes: number | null
}

export interface SalesMix {
  full_price_units: number | null
  promo_units: number | null
  markdown_units: number | null
  returned_units: number | null
  net_sold_units: number | null
  coverage?: Record<SalesMixMetric, DayCoverage>
}

export type SalesMixMetric =
  | 'full_price_units'
  | 'promo_units'
  | 'markdown_units'
  | 'returned_units'
  | 'net_sold_units'

export const writeoffCategories = [
  'surplus',
  'damage',
  'marketing',
  'staff_meals',
  'other',
  'unclassified',
] as const
export type WriteoffCategory = (typeof writeoffCategories)[number]
export interface WriteoffTotals {
  units: number | null
  cost_rub: string | null
  coverage?: Record<'units' | 'cost_rub', DayCoverage>
}

export interface DeliveryResult {
  window_from: string | null
  window_to: string | null
  expected_days: number | null
  covered_days: number
  sold: ObservedUnits
  written: ObservedUnits
  sold_out: boolean | null
  availability: Availability
  outcome: 'sold_through' | 'stockout_or_writeoff' | null
}

export interface OrderSkuDelivery {
  order_id: string
  order_version: number
  delivery_date: string
  workshop_id: string | null
  fulfillment: Fulfillment
  receipts: { receipt_id: string; received_at: string; units: number | null }[] | null
  delivery_result: DeliveryResult | null
}

export interface AnalyticsProductDeliveries extends AnalyticsContext {
  sku: string
  items: OrderSkuDelivery[]
  next_cursor: string | null
}

export const recommendationScopes = ['manual', 'model', 'all'] as const
export type RecommendationScope = (typeof recommendationScopes)[number]

export interface OverviewWriteoffs {
  written_units: number | null
  writeoff_cost_rub: string | null
  causes: (WriteoffTotals & {
    name: string
    cause_code?: string
    category?: WriteoffCategory
    is_spoilage?: boolean | null
  })[]
  writeoffs_by_category?: Record<WriteoffCategory, WriteoffTotals>
  spoilage_signal: {
    cause_code?: string
    title: string
    units: number
    cost_rub: string
    share_percent: number
    total_units: number
    total_cost_rub: string
  } | null
}

export interface OverviewFinancials extends OverviewWriteoffs {
  covered_days: number
  coverage?: Record<
    | 'revenue_rub'
    | 'discount_rub'
    | 'receipts'
    | 'profit_rub'
    | 'sold_units'
    | 'sold_above_99_units',
    DayCoverage
  >
  revenue_rub: string | null
  discount_rub: string | null
  discount_percent: number | null
  receipts: number | null
  average_check_rub: string | null
  profit_rub: string | null
  profit_estimated: boolean
  profit_covered_products: number
  profit_total_products: number
  sold_units: number | null
  sold_above_99_units: number | null
}

export type LeaderMetric = 'sold' | 'revenue' | 'profit'
interface RankedProduct {
  sku: string
  name: string
}

export interface AnalyticsOverview extends AnalyticsContext {
  writeoffs?: OverviewWriteoffs & {
    coverage: Record<'written_units' | 'writeoff_cost_rub', DayCoverage>
  }
  daily_actual?: DailySale[]
  forecast_comparison?: {
    comparable_days: number
    actual_units: number | null
    forecast_units: number | null
  }
  sales_mix?: SalesMix
  popular_availability?: Availability
  fulfillment?: Fulfillment
  forecast_sources?: {
    date: string
    calculation_id: string
    issued_at: string
    as_of: string
    sold_units: number
  }[]
  financials: OverviewFinancials | null
  actual: SalesSeries
  forecast: SalesSeries
  leaders: {
    sold: (RankedProduct & { sold_units: number })[]
    revenue: (RankedProduct & { revenue_rub: string })[]
    profit: (RankedProduct & { profit_rub: string; profit_estimated: boolean })[]
  }
}

export interface AnalyticsProduct extends RankedProduct {
  coverage?: Record<
    'sold_units' | 'revenue_rub' | 'profit_rub' | 'written_units' | 'spoiled_units',
    DayCoverage
  >
  fulfillment?: Fulfillment
  written_units?: number | null
  availability?: Availability
  sold_units: number | null
  revenue_rub: string | null
  change_percent: number | null
  spoiled_units: number | null
  profit_rub: string | null
  profit_estimated: boolean
}

export interface AnalyticsProducts extends AnalyticsContext {
  mode: 'financial' | 'history'
  items: AnalyticsProduct[]
}

export interface AnalyticsProductDetail extends AnalyticsContext, RankedProduct {
  fulfillment?: Fulfillment
  sales_mix?: SalesMix
  written_units?: number | null
  spoiled_units?: number | null
  writeoff_cost_rub?: string | null
  availability?: Availability
  daily_sales?: DailySale[]
  writeoff_coverage?: Record<'written_units' | 'spoiled_units' | 'writeoff_cost_rub', DayCoverage>
  financials: {
    covered_days: number
    coverage?: Record<'revenue_rub' | 'discount_rub' | 'profit_rub', DayCoverage>
    revenue_rub: string | null
    discount_rub: string | null
    profit_rub: string | null
    profit_estimated: boolean
    written_units: number | null
    spoiled_units: number | null
  } | null
  history: SalesSeries
  delivery: {
    date: string
    ordered_units: number
    written_units: number | null
    sold_out: boolean | null
  } | null
}

export interface RecommendationRow extends RankedProduct {
  order_id: string
  delivery_date: string
  recommended_units: number | null
  ordered_units: number
  order_version?: number
  calculation_id?: string | null
  selected_option_units?: number | null
  model_recommended_units?: number | null
  fulfillment?: Fulfillment
  delivery_result?: DeliveryResult | null
  result: {
    sold_units: number | null
    written_units: number | null
    sold_out: boolean | null
    stockout_days: number | null
    covered_days: number
    expected_days: number
  } | null
}

export interface AnalyticsRecommendations extends AnalyticsContext {
  scope?: RecommendationScope
  model_changed_orders?: number
  model_changed_positions?: number
  model_comparable_positions?: number
  confirmed_orders: number
  confirmed_positions?: number
  manual_comparable_positions?: number
  changed_orders: number
  changed_positions: number
  items: RecommendationRow[]
  next_cursor: string | null
}

export interface AnalyticsApi {
  getOverview(branchId: string, period?: AnalyticsPeriod): Promise<AnalyticsOverview>
  getProducts(branchId: string, period?: AnalyticsPeriod): Promise<AnalyticsProducts>
  getProduct(
    branchId: string,
    sku: string,
    period?: AnalyticsPeriod,
  ): Promise<AnalyticsProductDetail>
  getRecommendations(
    branchId: string,
    period?: AnalyticsPeriod,
    cursor?: string,
    scope?: RecommendationScope,
  ): Promise<AnalyticsRecommendations>
  getDeliveries?(
    branchId: string,
    sku: string,
    period: AnalyticsPeriod,
    cursor?: string,
  ): Promise<AnalyticsProductDeliveries>
}
