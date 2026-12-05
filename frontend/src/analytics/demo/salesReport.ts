import { offsetDate } from '../../orders/format'
import type {
  AnalyticsPeriod,
  AnalyticsProduct,
  AnalyticsOverview,
  OverviewFinancials,
  SalesSeries,
} from '../types'
import {
  causes,
  dailyHistory,
  firstReportDate,
  lastReportDate,
  productTotals,
  totals,
} from './report'

export const daysBetween = (from: string, to: string) =>
  (Date.parse(to) - Date.parse(from)) / 86_400_000
const sum = (values: number[]) => values.reduce((total, value) => total + value, 0)
const rubles = (value: number) => value.toFixed(4)
const historyDays = daysBetween(firstReportDate, lastReportDate) + 1

export const pointHistory = Array<number>(historyDays).fill(0)
for (const item of Object.values(dailyHistory)) {
  item?.sold.forEach((value, i) => {
    pointHistory[i] += value
  })
}
const historyUnits = sum(pointHistory)

export function salesSeries(period: AnalyticsPeriod, start: string, units: number[]): SalesSeries {
  const days = daysBetween(period.from, period.to) + 1
  const width = Math.ceil(days / 7)
  const buckets: SalesSeries['buckets'] = Array.from(
    { length: Math.ceil(days / width) },
    (_, index) => ({
      from: offsetDate(period.from, index * width),
      to: offsetDate(period.from, Math.min(days, (index + 1) * width) - 1),
      sold_units: null,
    }),
  )
  const firstIndex = daysBetween(period.from, start)
  let covered = 0
  let total = 0
  units.forEach((value, index) => {
    const day = firstIndex + index
    if (day < 0 || day >= days) return
    const bucket = buckets[Math.floor(day / width)]
    bucket.sold_units = (bucket.sold_units ?? 0) + value
    covered++
    total += value
  })
  return { covered_days: covered, total_units: covered ? total : null, buckets }
}

function spoilageSignal(share: number): OverviewFinancials['spoilage_signal'] {
  const spoilage = causes.filter((cause) => cause.spoilage)
  const main = spoilage.reduce((largest, cause) => (cause.cost > largest.cost ? cause : largest))
  const cost = sum(spoilage.map((cause) => cause.cost))
  if (main.cost <= cost / 2 || main.units * share < 20) return null
  return {
    title: main.name.replace(/^\d+ /, ''),
    cost_rub: rubles(main.cost * share),
    units: main.units * share,
    total_cost_rub: rubles(cost * share),
    total_units: sum(spoilage.map((cause) => cause.units)) * share,
    share_percent: (100 * main.cost) / cost,
  }
}

export function salesReport(period: AnalyticsPeriod) {
  const start = daysBetween(firstReportDate, period.from)
  const end = daysBetween(firstReportDate, period.to) + 1
  const first = Math.max(0, start)
  const last = Math.min(historyDays, end)
  const covered = last - first
  if (covered <= 0) return null

  const duration = end - start
  const share = covered / historyDays
  const pointWeight = sum(pointHistory.slice(first, last)) / historyUnits
  let revenue = totals.revenue * pointWeight
  let discount = totals.discount * pointWeight
  let soldTotal = 0
  let soldAbove = 0
  let profit = 0
  let profitCovered = 0
  let profitTotal = 0
  const rows = productTotals.map(([sku, name, sold, grossRevenue, discounts, written, spoiled]) => {
    const history = dailyHistory[sku]
    const observed = history ? sum(history.sold.slice(first, last)) : null
    const historyTotal = history && sum(history.sold)
    const weight = observed !== null && historyTotal ? observed / historyTotal : pointWeight
    const soldUnits = sold * weight
    const periodRevenue = grossRevenue * weight
    const periodDiscount = discounts * weight
    const periodProfit =
      soldUnits > 0 && history ? periodRevenue - soldUnits * history.costPerUnit : null
    const previous =
      history && first === start && last === end && start >= duration
        ? sum(history.sold.slice(start - duration, start))
        : null
    revenue += periodRevenue - grossRevenue * pointWeight
    discount += periodDiscount - discounts * pointWeight
    soldTotal += soldUnits
    if (Math.round((grossRevenue + discounts) * 100) > sold * 9900) soldAbove += soldUnits
    if (soldUnits || periodRevenue) {
      profitTotal++
      if (periodProfit !== null) {
        profit += periodProfit
        profitCovered++
      }
    }
    const product: AnalyticsProduct = {
      sku,
      name,
      sold_units: soldUnits,
      revenue_rub: rubles(periodRevenue),
      profit_rub: periodProfit === null ? null : rubles(periodProfit),
      profit_estimated: periodProfit !== null,
      spoiled_units: spoiled * share,
      change_percent:
        previous && observed !== null ? (100 * (observed - previous)) / previous : null,
    }
    return {
      product,
      written_units: written * share,
      discount_rub: rubles(periodDiscount),
    }
  })
  const receipts = totals.receipts * pointWeight
  const financials: OverviewFinancials = {
    covered_days: covered,
    revenue_rub: rubles(revenue),
    discount_rub: rubles(discount),
    discount_percent: revenue + discount ? (100 * discount) / (revenue + discount) : null,
    receipts: Math.round(receipts),
    average_check_rub:
      share === 1 ? rubles(totals.averageCheck) : receipts ? rubles(revenue / receipts) : null,
    profit_rub: profitCovered ? rubles(profit) : null,
    profit_estimated: profitCovered > 0,
    profit_covered_products: profitCovered,
    profit_total_products: profitTotal,
    sold_units: soldTotal,
    sold_above_99_units: soldAbove,
    written_units: totals.written * share,
    writeoff_cost_rub: rubles(totals.cost * share),
    causes: [...causes]
      .sort((a, b) => b.units - a.units)
      .map((cause) => ({
        name: cause.name,
        units: cause.units * share,
        cost_rub: rubles(cause.cost * share),
      })),
    spoilage_signal: spoilageSignal(share),
  }
  return { financials, rows }
}

export function rankLeaders(products: AnalyticsProduct[]): AnalyticsOverview['leaders'] {
  const ordered = (key: 'sold_units' | 'revenue_rub' | 'profit_rub') =>
    products
      .filter((row) => row[key] !== null)
      .sort((a, b) => Number(b[key]) - Number(a[key]))
      .slice(0, 6)
  return {
    sold: ordered('sold_units').map(({ sku, name, sold_units }) => ({
      sku,
      name,
      sold_units: sold_units!,
    })),
    revenue: ordered('revenue_rub').map(({ sku, name, revenue_rub }) => ({
      sku,
      name,
      revenue_rub: revenue_rub!,
    })),
    profit: ordered('profit_rub').map(({ sku, name, profit_rub, profit_estimated }) => ({
      sku,
      name,
      profit_rub: profit_rub!,
      profit_estimated,
    })),
  }
}
