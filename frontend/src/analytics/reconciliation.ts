import type { BranchReconciliation, OrderReconciliation } from '../api/reconciliation'
import { number } from '../orders/format'
import { periodDays } from './presentation'
import type { AnalyticsPeriod } from './types'

export const maxReconciliationDays = 366

export function defaultReconciliationPeriod(timezone: string, now = new Date()): AnalyticsPeriod {
  const to = new Intl.DateTimeFormat('sv-SE', { dateStyle: 'short', timeZone: timezone }).format(
    now,
  )
  const start = new Date(to + 'T00:00:00Z')
  start.setUTCDate(start.getUTCDate() - 6)
  return { from: start.toISOString().slice(0, 10), to }
}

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

const labels: Record<string, string> = {
  ordered_units: 'Заказано',
  shipped_units: 'Отгружено',
  received_units: 'Принято',
  shortfall_units: 'Недопоставка',
  sold_units: 'Продано',
  revenue_kopecks: 'Выручка',
  writeoff_units: 'Списано',
  writeoff_cost_kopecks: 'Стоимость списаний',
  sold_regular_units: 'По обычной цене',
  sold_promo_units: 'По акции',
  sold_markdown_units: 'По вечерней цене',
  popular_unavailable_seconds: 'Отсутствие ходовых товаров',
}
const reasons: Record<string, string> = {
  surplus: 'Излишки',
  damage: 'Брак',
  shortage: 'Недостача',
  marketing: 'Маркетинг',
  staff: 'Питание сотрудников',
  other: 'Прочие',
}

function label(key: string) {
  const reason = /^writeoff_(.+)_(units|cost_kopecks)$/.exec(key)
  return (
    labels[key] ??
    (reason
      ? (reasons[reason[1]] ?? reason[1]) + (reason[2] === 'units' ? ' · порции' : ' · стоимость')
      : key)
  )
}

function value(key: string, raw: number | string) {
  const amount = Number(raw)
  if (key.endsWith('_kopecks')) return number(amount / 100, 2) + ' ₽'
  if (key.endsWith('_seconds')) return number(amount / 3600, 2) + ' ч'
  return number(amount, 2) + ' шт.'
}

export function reconciliationFacts(metrics: OrderReconciliation['items'][number]['metrics']) {
  return Object.entries(metrics).flatMap(([key, measure]) =>
    measure.value === null
      ? []
      : [
          {
            label: label(key),
            value: value(key, measure.value),
            note: measure.complete ? '' : 'Частично',
          },
        ],
  )
}

export function reconciliationPeriodFacts(metrics: BranchReconciliation['period']['metrics']) {
  return Object.entries(metrics).flatMap(([key, metric]) =>
    metric.total === null
      ? []
      : [
          {
            label: label(key),
            value: value(key, metric.total),
            note: [
              metric.complete ? '' : 'Частично',
              metric.mean_per_working_day === null
                ? ''
                : `В среднем ${value(key, metric.mean_per_working_day)} · ${metric.complete_days} дн.`,
            ]
              .filter(Boolean)
              .join(' · '),
          },
        ],
  )
}

export function reconciliationChanges(changes: BranchReconciliation['changes']) {
  return Object.entries(changes ?? {}).flatMap(([key, change]) =>
    change.mean_delta === null
      ? []
      : [
          {
            label: label(key),
            value: value(key, change.mean_delta),
            note:
              change.percent_delta === null ? '' : number(Number(change.percent_delta), 2) + '%',
          },
        ],
  )
}
