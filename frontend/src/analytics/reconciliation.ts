import { periodDays } from './presentation'
import type { AnalyticsPeriod } from './types'

export const maxReconciliationDays = 366

export function reconciliationPeriodError(period: AnalyticsPeriod, optional = false) {
  if (optional && !period.from && !period.to) return ''
  if (!period.from || !period.to) return 'Укажите начало и конец периода.'
  if (period.from > period.to) return 'Начало периода должно быть раньше конца или совпадать с ним.'
  if (periodDays(period) > maxReconciliationDays)
    return `Сократите период до ${maxReconciliationDays} дней включительно.`
  return ''
}

const incompleteReasons = new Map([
  ['calendar_missing', 'Нет данных о торговом дне'],
  ['trading_day_pending', 'Данные за день ещё поступают'],
  ['delivery_incomplete', 'Неполные данные о поставках'],
  ['availability_incomplete', 'Неполные данные о наличии товаров'],
  ['writeoffs_incomplete', 'Неполные данные о списаниях'],
  ['sales_incomplete', 'Неполные данные о продажах'],
])

export function reconciliationReasons(reasons: Record<string, string>) {
  return [
    ...new Set(
      Object.values(reasons).map((reason) => incompleteReasons.get(reason) ?? 'Неполные данные'),
    ),
  ]
}
