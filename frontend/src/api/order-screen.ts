import type { components } from './manager-v1'

type Schemas = components['schemas']
export type ScreenDish = Schemas['ScreenDish']
export type ScreenComparisonPeriod = Schemas['ComparisonPeriod']

export type ScreenAssessment = Schemas['ScreenAssessment'] & {
  mean_gross_profit_rub?: string | null
  profit_estimated?: boolean
}

export type ScreenDemandFactor = Schemas['DemandFactor'] & {
  impact_units_by_sku?: Record<string, number | null> | null
}

type LastEdit = Schemas['LastEdit'] & {
  before_calculation_id?: string
  before_assessment: ScreenAssessment
}

export type OrderScreenResponse = Omit<
  Schemas['OrderScreenResponse'],
  'options' | 'assessment' | 'demand_factors' | 'last_edit'
> & {
  options: Record<
    keyof Schemas['ScreenOptions'],
    Omit<Schemas['ScreenOption'], 'assessment'> & { assessment: ScreenAssessment }
  >
  assessment: ScreenAssessment
  demand_factors: ScreenDemandFactor[] | null
  last_edit: LastEdit | null
}

export type OrderScreenPatchResponse = OrderScreenResponse &
  Pick<Schemas['OrderScreenPatchResponse'], 'before_items'> & {
    before: ScreenAssessment
    last_edit: LastEdit
  }
