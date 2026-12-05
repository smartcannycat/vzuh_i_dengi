export type Quantities = Record<string, number>
export type ReasonKind = 'risk_above_threshold' | 'risk_unknown'
export type ConfirmReasons = Partial<Record<ReasonKind, string>>

export interface Metrics {
  revenue: string | null
  margin: string | null
  lostRevenue: string | null
  wasteCost: string | null
  potentialRevenue: string | null
  grossProfit?: string | null
  profitEstimated?: boolean
}

export interface OrderOption {
  id: string
  label: string
  quantities: Quantities
  metrics: Metrics
  risk?: { scenarios: number; limit: number; shortages: Record<string, number | null> }
}

export interface ComparisonPeriod {
  days: 1 | 7 | 30
  start: string
  end: string
  orderQuantities: Record<string, number | null>
}

export interface OrderLine {
  sku: string
  name: string
  category: string | null
  workshopId: string | null
  availableStock: number | null
  stockOverride?: number | null
  canEditStock?: boolean
  demand: number | null
  baselineDemand: Partial<Record<ComparisonPeriod['days'], number | null>>
  shelfHours: number | null
  expectedShortage: number | null
  expectedWaste: number | null
  risk: 'above_threshold' | 'unknown' | 'within_threshold' | null
  explanation: string | null
}

export interface Submission {
  id: string
  workshopId: string
  status: string
  documentRef: string | null
  documentNumber?: string | null
  errorCode?: string | null
}

export interface OrderState {
  id: string
  version: number
  calculationId: string
  status: 'draft' | 'confirmed'
  quantities: Quantities
  submissions: Submission[]
}

export interface OrderSnapshot extends OrderState {
  optionId: string | null
  manualQuantities: Quantities
  lines: OrderLine[]
  metrics: Metrics | null
  previousMetrics: Metrics | null
  previousWarnings: string[] | null
  warnings: string[]
  explanation?: string
  reasonKinds: ReasonKind[]
}

export interface DemandFactor {
  id: string
  kind: 'event' | 'campaign' | 'offer' | 'social' | 'calendar' | 'weather' | 'payday'
  name: string
  start: string | null
  end: string | null
  sku: string | null
  impact: number | null
  impactBySku?: Record<string, number | null> | null
}

export type NewFactor = Pick<DemandFactor, 'name' | 'start' | 'end' | 'sku'> & {
  kind: 'event' | 'campaign' | 'offer' | 'social'
  start: string
  end: string
}

export interface OrderPlan {
  branchId: string
  branchName: string
  orderDate: string
  deliveryDate: string
  deliveryTime: string | null
  deliveryTimesByWorkshop: Record<string, string | null>
  timezone: string
  dataMode: 'demo' | 'live' | null
  snapshotAvailable: boolean
  canEdit?: boolean
  asOf: string | null
  workshops: Record<string, string>
  options: OrderOption[]
  recommendedId: string | null
  recommendationReason: string | null
  comparisonPeriods: ComparisonPeriod[]
  factors: DemandFactor[] | null
  order: OrderSnapshot
}

export interface DraftPatch {
  version: number
  optionId: string
  quantities: Quantities
  stockOverrides?: Record<string, number | null>
}

export interface OrderDateList {
  branch_id: string
  timezone: string
  period: { from: string; to: string }
  items: {
    order_id: string
    version: number
    order_date: string
    delivery_date: string
    status: OrderState['status']
  }[]
  next_cursor: string | null
}

export interface OrdersApi {
  getPlan(branchId: string, deliveryDate?: string): Promise<OrderPlan | null>
  getOrderPlan(orderId: string): Promise<OrderPlan>
  getOrder(orderId: string): Promise<OrderState>
  patchDraft(orderId: string, patch: DraftPatch): Promise<OrderPlan>
  confirm(orderId: string, version: number, reasons?: ConfirmReasons): Promise<OrderState>
  getOrderDates?(
    branchId: string,
    period?: OrderDateList['period'],
    cursor?: string,
  ): Promise<OrderDateList>
  saveDemandFactor?(
    orderId: string,
    version: number,
    requestId: string,
    factor: NewFactor,
  ): Promise<{ factorId: string; plan: OrderPlan }>
}

export interface DemoOrdersApi extends OrdersApi {
  dates: string[]
  addFactor(orderId: string, factor: NewFactor): DemandFactor[]
  confirmedChanges(from: string, to: string): DemoConfirmedChanges[]
}

export interface DemoConfirmedChanges {
  orderId: string
  deliveryDate: string
  changes: { sku: string; name: string; recommended: number; ordered: number }[]
}

export const reasonLabels: Record<ReasonKind, string> = {
  risk_above_threshold: 'Превышение порога риска',
  risk_unknown: 'Риск популярного блюда неизвестен',
}
