export type Quantities = Record<string, number>
export type ReasonKind = 'risk_above_threshold' | 'risk_unknown' | 'other'

export interface Metrics {
  revenue: string | null
  margin: string | null
  lostRevenue: string | null
  wasteCost: string | null
  potentialRevenue: string | null
}

export interface OrderOption {
  id: string
  label: string
  quantities: Quantities
  metrics: Metrics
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
}

export interface OrderSnapshot {
  id: string
  version: number
  calculationId: string
  status: 'draft' | 'confirmed'
  optionId: string | null
  quantities: Quantities
  manualQuantities: Quantities
  lines: OrderLine[]
  metrics: Metrics | null
  previousMetrics: Metrics | null
  previousWarnings: string[] | null
  warnings: string[]
  reasonKinds: ReasonKind[]
  submissions: Submission[]
}

export interface DemandFactor {
  id: string
  kind: 'event' | 'campaign' | 'offer' | 'social' | 'calendar' | 'weather' | 'payday'
  name: string
  start: string | null
  end: string | null
  sku: string | null
  impact: number | null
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
  asOf: string | null
  workshops: Record<string, string>
  options: OrderOption[]
  recommendedId: string | null
  recommendationReason: string | null
  comparisonPeriods: ComparisonPeriod[]
  factors: DemandFactor[]
  order: OrderSnapshot
}

export interface DraftPatch {
  version: number
  optionId: string
  quantities: Quantities
}

export interface OrdersApi {
  getPlan(branchId: string, deliveryDate?: string): Promise<OrderPlan | null>
  getOrder(orderId: string): Promise<OrderSnapshot>
  patchDraft(orderId: string, patch: DraftPatch): Promise<OrderSnapshot>
  confirm(orderId: string, version: number, reason?: string): Promise<Submission[]>
}

export interface DemoOrdersApi extends OrdersApi {
  dates: string[]
  addFactor(orderId: string, factor: NewFactor): DemandFactor[]
}

export const reasonLabels: Record<ReasonKind, string> = {
  risk_above_threshold: 'Превышение порога риска',
  risk_unknown: 'Риск популярного блюда неизвестен',
  other: 'Обоснование подтверждения',
}
