import { catalog } from './catalog'
import { offsetDate } from '../format'
import type {
  ComparisonPeriod,
  Metrics,
  OrderLine,
  OrderOption,
  Quantities,
  ReasonKind,
} from '../types'

const scenarioCount = 20
const workshopNames = { TO_GO: 'Цех роллов', FACTORY: 'Фабрика' }
const strategies = [
  { id: 'lean', label: 'Меньше списаний' },
  { id: 'balance', label: 'Баланс' },
  { id: 'stock', label: 'Больше запаса' },
]

export { workshopNames }

function createProfiles(dayIndex: number) {
  return catalog.map(([workshopId, category, name, discountable], index) => {
    const sku = 'demo-' + String(index + 1).padStart(3, '0')
    const base = 4 + ((index * 7 + dayIndex * 3) % 12)
    const popular = index % 11 === 0
    const unknownRisk = dayIndex === 1 && index === 11
    const expiresEarly = index % 9 === 0
    const price = BigInt(24501 + ((index * 3797) % 57600))
    const scenarios = Array.from({ length: scenarioCount }, (_, sample) => {
      const morning = Math.floor(base * 0.6)
      const beforeDiscount = base + (sample < 17 ? -1 : sample === 17 ? 0 : 1)
      const evening = (index + sample) % 3
      return { morning, afternoon: beforeDiscount - morning, evening }
    })
    return {
      sku,
      workshopId,
      category,
      name,
      price,
      discountPrice: discountable ? (price + 1n) / 2n : price,
      cost: (price * BigInt(31 + (index % 18))) / 100n,
      base,
      popular,
      unknownRisk,
      expiresEarly,
      scenarios,
      costIsEstimated: index < 6,
      availableStock: index % 13 === 1 ? null : 0,
    }
  })
}

function rubles(totalKopecks: bigint) {
  const sign = totalKopecks < 0n ? '-' : ''
  const absolute = totalKopecks < 0n ? -totalKopecks : totalKopecks
  const mean = (absolute + BigInt(scenarioCount / 2)) / BigInt(scenarioCount)
  return sign + String(mean / 100n) + '.' + String(mean % 100n).padStart(2, '0')
}

export function createDemoCalculation(deliveryDate: string, dayIndex: number) {
  const profiles = createProfiles(dayIndex)
  const periods: ComparisonPeriod[] = ([1, 7, 30] as const).map((days) => ({
    days,
    start: offsetDate(deliveryDate, -1 - days),
    end: offsetDate(deliveryDate, -2),
    orderQuantities: Object.fromEntries(
      profiles.map(({ sku, base, availableStock }) => [
        sku,
        availableStock === null ? null : base - 1,
      ]),
    ),
  }))

  function evaluate(quantities: Quantities) {
    let revenue = 0n
    let potentialRevenue = 0n
    let wasteCost = 0n
    let batchCost = 0n
    let exceedsRisk = false
    let riskUnknown = false

    const lines: OrderLine[] = profiles.map((profile) => {
      const quantity = quantities[profile.sku] ?? 0
      let shortages = 0
      let expectedShortage = 0
      let expectedWaste = 0
      let demand = 0
      batchCost += BigInt(quantity) * profile.cost * BigInt(scenarioCount)

      for (const { morning, afternoon, evening } of profile.scenarios) {
        const demandBeforeDiscount = morning + afternoon
        const demandAfterDiscount = profile.expiresEarly ? 0 : evening
        const fullSales = Math.min(quantity, demandBeforeDiscount)
        const discountSales = Math.min(quantity - fullSales, demandAfterDiscount)
        const waste = quantity - fullSales - discountSales
        const shortage = demandBeforeDiscount - fullSales

        demand += demandBeforeDiscount + demandAfterDiscount
        shortages += shortage > 0 ? 1 : 0
        expectedShortage += shortage + demandAfterDiscount - discountSales
        expectedWaste += waste
        wasteCost += BigInt(waste) * profile.cost
        revenue += BigInt(fullSales) * profile.price + BigInt(discountSales) * profile.discountPrice
        potentialRevenue +=
          BigInt(demandBeforeDiscount) * profile.price +
          BigInt(demandAfterDiscount) * profile.discountPrice
      }

      if (profile.popular) {
        riskUnknown ||= profile.unknownRisk
        exceedsRisk ||= !profile.unknownRisk && shortages > 2
      }

      return {
        sku: profile.sku,
        name: profile.name,
        category: profile.category,
        workshopId: profile.workshopId,
        availableStock: profile.availableStock,
        demand: demand / scenarioCount,
        baselineDemand: {
          1: profile.availableStock === null ? null : profile.base + 1,
          7: profile.availableStock === null ? null : profile.base,
          30: profile.availableStock === null ? null : profile.base - 0.5,
        },
        shelfHours: profile.expiresEarly ? 11 : 12,
        expectedShortage: expectedShortage / scenarioCount,
        expectedWaste: expectedWaste / scenarioCount,
        risk: !profile.popular
          ? null
          : profile.unknownRisk
            ? 'unknown'
            : shortages > 2
              ? 'above_threshold'
              : 'within_threshold',
        explanation: profile.costIsEstimated
          ? 'Синтетический спрос. Себестоимость оценочная.'
          : 'Синтетический профиль спроса из 20 сценариев.',
      }
    })
    const reasonKinds: ReasonKind[] = []
    const warnings: string[] = []
    if (exceedsRisk) {
      reasonKinds.push('risk_above_threshold')
      warnings.push('У ходовых блюд есть риск дефицита выше порога.')
    }
    if (riskUnknown) {
      reasonKinds.push('risk_unknown')
      warnings.push('Для одного ходового блюда риск дефицита неизвестен.')
    }
    const margin = revenue - batchCost
    const metrics: Metrics = {
      revenue: rubles(revenue),
      margin: rubles(margin),
      lostRevenue: rubles(potentialRevenue - revenue),
      wasteCost: rubles(wasteCost),
      potentialRevenue: rubles(potentialRevenue),
    }
    return { lines, reasonKinds, warnings, metrics, margin, wasteCost }
  }

  const evaluatedOptions = strategies.map((strategy, index) => {
    const quantities: Quantities = Object.fromEntries(
      profiles.map(({ sku, base, popular }) => [
        sku,
        base + (index === 0 ? -1 : index === 2 && popular ? 1 : 0),
      ]),
    )
    const evaluation = evaluate(quantities)
    const option: OrderOption = { ...strategy, quantities, metrics: evaluation.metrics }
    return { option, evaluation }
  })
  const eligible = evaluatedOptions.filter(({ evaluation }) => evaluation.reasonKinds.length === 0)
  eligible.sort((left, right) => {
    const a = left.evaluation
    const b = right.evaluation
    if (a.margin !== b.margin) return a.margin > b.margin ? -1 : 1
    if (a.wasteCost !== b.wasteCost) return a.wasteCost < b.wasteCost ? -1 : 1
    return left.option.id.localeCompare(right.option.id)
  })
  return {
    evaluate,
    periods,
    options: evaluatedOptions.map(({ option }) => option),
    recommendedId: eligible[0]?.option.id ?? null,
  }
}
