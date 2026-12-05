import type { components } from './manager-v1'

type Schemas = components['schemas']
type Quantities = Schemas['OrderResponse']['quantities']

export type ScreenDish = Schemas['DishInfo'] & {
  category: string | null
  demand_units_per_day: number | null
  available_stock_units: number | null
  stock_override_units?: number | null
  can_edit_stock?: boolean
  shelf_life_hours: number | null
}

type DishEstimate = {
  mean_shortage_units: number | null
  mean_waste_units: number | null
  explanation: string | null
}

export type ScreenAssessment = Schemas['Assessment'] & {
  mean_potential_revenue_rub: string | null
  mean_lost_revenue_rub: string | null
  mean_gross_profit_rub?: string | null
  profit_estimated?: boolean
  dish_estimates: Record<string, DishEstimate>
}

export type ScreenComparisonPeriod = {
  days: 1 | 7 | 30
  start_date: string
  end_date: string
  demand_units_per_day: Record<string, number | null>
  ordered_units_per_day: Record<string, number | null>
}

export type ScreenDemandFactor = {
  factor_id: string
  kind: 'calendar' | 'weather' | 'payday' | 'event' | 'campaign' | 'offer' | 'social'
  name: string
  sku: string | null
  start_date: string
  end_date: string
  impact_units: number | null
  impact_units_by_sku?: Record<string, number | null> | null
}

type LastEdit = {
  before_version: number
  before_calculation_id?: string
  before_assessment: ScreenAssessment
  before_warnings: string[]
}

export type OrderScreenResponse = Omit<
  Schemas['PlanResponse'],
  'dishes' | 'options' | 'assessment'
> & {
  data_mode: 'demo' | 'live'
  delivery_time: string | null
  delivery_times_by_workshop: Record<string, string | null>
  dishes: ScreenDish[]
  options: Record<
    Schemas['PatchRequest']['option_id'],
    {
      quantities: Quantities
      assessment: ScreenAssessment
    }
  >
  assessment: ScreenAssessment
  comparison_periods: ScreenComparisonPeriod[]
  demand_factors: ScreenDemandFactor[] | null
  last_edit: LastEdit | null
  can_edit?: boolean
}

export type OrderScreenPatchResponse = OrderScreenResponse & {
  before: ScreenAssessment
  before_items?: Schemas['PatchResponse']['before_items']
  last_edit: LastEdit
}
