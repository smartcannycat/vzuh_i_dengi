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
  total_units: number | null
  buckets: (AnalyticsPeriod & { sold_units: number | null })[]
}

export interface OverviewFinancials {
  covered_days: number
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
  written_units: number | null
  writeoff_cost_rub: string | null
  causes: { name: string; units: number | null; cost_rub: string | null }[]
  spoilage_signal: {
    title: string
    units: number
    cost_rub: string
    share_percent: number
    total_units: number
    total_cost_rub: string
  } | null
}

export type LeaderMetric = 'sold' | 'revenue' | 'profit'
interface RankedProduct {
  sku: string
  name: string
}

export interface AnalyticsOverview extends AnalyticsContext {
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
  financials: {
    covered_days: number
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
  recommended_units: number
  ordered_units: number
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
  confirmed_orders: number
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
  ): Promise<AnalyticsRecommendations>
}
