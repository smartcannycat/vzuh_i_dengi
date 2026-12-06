import { money, number } from '../orders/format'
import type {
  AnalyticsPeriod,
  AnalyticsProduct,
  DayCoverage,
  OverviewFinancials,
  RecommendationRow,
  Availability,
  DeliveryResult,
  Fulfillment,
  ObservedUnits,
  SalesMix,
  SalesMixMetric,
} from './types'

export type ProductMetric =
  | 'sold_units'
  | 'revenue_rub'
  | 'change_percent'
  | 'spoiled_units'
  | 'profit_rub'
export type SortColumn = ProductMetric | 'place'
export interface ProductSort {
  column: SortColumn
  rankBy: ProductMetric
  ascending: boolean
}

export type CatalogMetric = 'revenue_rub' | 'spoiled_units'
export type ProductOrigin = 'products' | CatalogMetric
export type DialogView =
  | { kind: 'causes' | 'spoilage' }
  | { kind: 'catalog'; metric: CatalogMetric }
  | { kind: 'product'; sku: string; name: string; origin: ProductOrigin }

const dates = {
  day: new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long', timeZone: 'UTC' }),
  short: new Intl.DateTimeFormat('ru-RU', { day: '2-digit', month: '2-digit', timeZone: 'UTC' }),
  numeric: new Intl.DateTimeFormat('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    timeZone: 'UTC',
  }),
  full: new Intl.DateTimeFormat('ru-RU', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC',
  }),
}

export function formattedDate(iso: string, style: keyof typeof dates) {
  return dates[style].format(new Date(iso + 'T00:00:00Z'))
}

export function periodLabel({ from, to }: AnalyticsPeriod, style: 'full' | 'short' = 'full') {
  return from === to
    ? formattedDate(from, style)
    : formattedDate(from, style) + ' – ' + formattedDate(to, style)
}

export function periodDays({ from, to }: AnalyticsPeriod) {
  return (Date.parse(to) - Date.parse(from)) / 86400000 + 1
}

export function units(value: number | null, digits: 0 | 1 = 0) {
  return value === null ? 'Нет данных' : number(value, digits) + ' шт.'
}

export function profit(value: string | null, estimated: boolean) {
  return (estimated && value !== null ? '≈ ' : '') + money(value)
}

export function profitScope(financials: OverviewFinancials) {
  const {
    profit_covered_products: covered,
    profit_total_products: total,
    profit_estimated: estimated,
  } = financials
  if (covered > 0 && covered < total)
    return (
      (estimated ? 'Оценка по ' : 'По ') + number(covered) + ' из ' + number(total) + ' товаров'
    )
  return estimated ? 'Оценка себестоимости' : ''
}

export function reportNote(covered: number, period: AnalyticsPeriod, demo: boolean) {
  const coverage = number(covered) + ' из ' + number(periodDays(period)) + ' дн. периода.'
  return (demo ? 'Демоданные за ' : 'Данные за ') + coverage
}

export function coverageNote(coverage: DayCoverage | undefined, period: AnalyticsPeriod) {
  if (!coverage) return ''
  const { covered_days: covered, complete_days: complete } = coverage
  const days = periodDays(period)
  if (!covered) return 'Нет наблюдений'
  if (complete === days) return ''
  const observed = 'Данные за ' + number(covered) + ' из ' + number(days) + ' дн.'
  return covered === complete ? observed : observed + ' Полных дней: ' + number(complete) + '.'
}

export function searchText(value: string) {
  return value.trim().toLocaleLowerCase('ru').replaceAll('ё', 'е')
}

export function rankProducts(items: AnalyticsProduct[], metric: ProductMetric) {
  const ranked = items.map((item) => {
    const raw = item[metric]
    const value = typeof raw === 'string' ? BigInt(raw.replace('.', '')) : raw
    return { item, value }
  })
  ranked.sort((a, b) => {
    if (a.value === b.value) return 0
    if (a.value === null) return 1
    if (b.value === null) return -1
    return a.value < b.value ? 1 : -1
  })
  return ranked.map(({ item, value }, i) => ({ item, place: value === null ? null : i + 1 }))
}

export function sortedProducts(items: AnalyticsProduct[], sort: ProductSort) {
  const ranked = rankProducts(items, sort.rankBy)
  if (sort.column === 'place' ? sort.ascending : !sort.ascending) return ranked
  return ranked.sort((a, b) => {
    if (a.place === null) return b.place === null ? 0 : 1
    if (b.place === null) return -1
    if (sort.column !== 'place' && a.item[sort.rankBy] === b.item[sort.rankBy]) return 0
    return b.place - a.place
  })
}

export function recommendationOutcome(row: RecommendationRow) {
  if (row.delivery_result !== undefined) return deliveryOutcome(row.delivery_result)
  const result = row.result
  if (!result) return null
  const losses: string[] = []
  if (result.stockout_days !== null && result.stockout_days > 0)
    losses.push('Дефицит · ' + number(result.stockout_days) + ' дн.')
  else if (result.sold_out === true) losses.push('Товар закончился до закрытия')
  if (result.written_units !== null && result.written_units > 0)
    losses.push('Списано ' + units(result.written_units))
  if (losses.length) return { tone: 'red', text: losses.join(' · ') }
  if (
    result.expected_days === 0 ||
    result.covered_days !== result.expected_days ||
    result.sold_out !== false ||
    result.written_units !== 0 ||
    result.sold_units !== row.ordered_units
  )
    return null
  const extra = result.sold_units - (row.recommended_units ?? row.ordered_units)
  return {
    tone: 'green',
    text:
      extra > 0 ? 'На ' + units(extra) + ' больше рекомендации' : 'Вся партия продана к закрытию',
  }
}

export function observedUnits(value: ObservedUnits) {
  return units(value.units) + (value.coverage === 'partial' ? ' · частично' : '')
}

export function fulfillmentFacts(value: Fulfillment) {
  const statuses = {
    open: 'Продолжается',
    closed: 'Закрыта',
    not_applicable: 'Не требуется',
  }
  const {
    ordered,
    shipped,
    received,
    shortfall_units: shortfall,
    reconciliation_status: status,
  } = value
  const amounts = [
    { label: 'Заказано', amount: ordered },
    { label: 'Отгружено', amount: shipped },
    { label: 'Принято', amount: received },
  ]
  return [
    ...amounts
      .filter(({ amount }) => amount.units !== null)
      .map(({ label, amount }) => ({ label, value: observedUnits(amount) })),
    ...(shortfall === null ? [] : [{ label: 'Недопоставка', value: units(shortfall) }]),
    ...(status && status !== 'unknown'
      ? [{ label: 'Сверка приёмки', value: statuses[status] }]
      : []),
  ]
}

export function availabilityFacts(value: Availability) {
  const {
    stockout_days: days,
    unavailable_minutes: unavailable,
    observed_minutes: observed,
    expected_minutes: expected,
  } = value
  const rows: { label: string; value: string }[] = []
  if (days !== null) rows.push({ label: 'Дни с дефицитом', value: number(days) })
  if (unavailable !== null)
    rows.push({
      label: 'Часы отсутствия',
      value:
        number(unavailable / 60, 2) + ' ч' + (value.coverage === 'partial' ? ' · частично' : ''),
    })
  if (observed !== null && expected !== null)
    rows.push({
      label: 'Наблюдение наличия',
      value: number(observed / 60, 2) + ' из ' + number(expected / 60, 2) + ' ч',
    })
  return rows
}

const salesMixLabels: Record<SalesMixMetric, string> = {
  full_price_units: 'По обычной цене',
  promo_units: 'По акции',
  markdown_units: 'По вечерней цене',
  returned_units: 'Возвращено',
  net_sold_units: 'Продано за вычетом возвратов',
}

export function salesMixFacts(value: SalesMix, period: AnalyticsPeriod) {
  return (Object.keys(salesMixLabels) as SalesMixMetric[])
    .filter((metric) => value[metric] !== null)
    .map((metric) => ({
      label: salesMixLabels[metric],
      value: units(value[metric]),
      note: coverageNote(value.coverage?.[metric], period),
    }))
}

export function deliveryOutcome(result: DeliveryResult | null) {
  if (result?.outcome === 'sold_through')
    return { tone: 'green', text: 'Продана вся принятая партия' }
  if (result?.outcome === 'stockout_or_writeoff')
    return { tone: 'red', text: 'Дефицит или списание' }
  return null
}
