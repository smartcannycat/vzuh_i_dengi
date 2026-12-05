import { catalog } from './catalog'
import { offsetDate } from '../format'
import type {
  ComparisonPeriod,
  DemandFactor,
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
  { id: 'stock', label: 'Запас ходовых блюд' },
]
const offerSku = 'demo-004'
const offerImpact = 2

export { workshopNames }

function createProfiles(dayIndex: number, weatherImpact: number | null) {
  return catalog.map(([workshopId, category, name, discountable], index) => {
    const sku = 'demo-' + String(index + 1).padStart(3, '0')
    const baseline = 4 + ((index * 7 + dayIndex * 3) % 12)
    const impact = sku === offerSku ? offerImpact : index === 4 ? (weatherImpact ?? 0) : 0
    const base = baseline + impact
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
      baseline,
      popular,
      unknownRisk,
      expiresEarly,
      scenarios,
      costIsEstimated: index < 6,
      availableStock:
        unknownRisk || (!popular && index % 13 === 1) ? null : index % 11 === 2 ? 2 : 0,
      missingDemandHistory: index % 13 === 1,
      missingOrderHistory: index % 13 === 2,
      noHistoryOrders: index % 17 === 3,
    }
  })
}

function rubles(totalKopecks: bigint) {
  const sign = totalKopecks < 0n ? '-' : ''
  const absolute = totalKopecks < 0n ? -totalKopecks : totalKopecks
  const mean = (absolute * 100n) / BigInt(scenarioCount)
  return sign + String(mean / 10000n) + '.' + String(mean % 10000n).padStart(4, '0')
}

export function createDemoCalculation(deliveryDate: string, dayIndex: number) {
  const weatherImpact = dayIndex === 1 ? -1 : null
  const profiles = createProfiles(dayIndex, weatherImpact)
  const factors: DemandFactor[] = [
    {
      id: 'calendar',
      kind: 'calendar',
      name: 'Обычный график работы',
      start: deliveryDate,
      end: deliveryDate,
      sku: null,
      impact: 0,
    },
    {
      id: 'weather',
      kind: 'weather',
      name: weatherImpact === null ? 'Облачно' : 'Дождь',
      start: deliveryDate,
      end: deliveryDate,
      sku: null,
      impact: weatherImpact,
    },
    {
      id: 'offer',
      kind: 'offer',
      name: 'Обеденная акция на блюдо',
      start: offsetDate(deliveryDate, -1),
      end: offsetDate(deliveryDate, 1),
      sku: offerSku,
      impact: offerImpact,
    },
  ]
  const periods: ComparisonPeriod[] = ([1, 7, 30] as const).map((days) => ({
    days,
    start: offsetDate(deliveryDate, -1 - days),
    end: offsetDate(deliveryDate, -2),
    orderQuantities: Object.fromEntries(
      profiles.map(({ sku, baseline, missingOrderHistory, noHistoryOrders }) => [
        sku,
        missingOrderHistory ? null : noHistoryOrders ? 0 : baseline - 1,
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
      const available = quantity + (profile.availableStock ?? 0)
      let shortages = 0
      let expectedShortage = 0
      let expectedWaste = 0
      let demand = 0
      batchCost += BigInt(quantity) * profile.cost * BigInt(scenarioCount)

      for (const { morning, afternoon, evening } of profile.scenarios) {
        const demandBeforeDiscount = morning + afternoon
        const demandAfterDiscount = evening
        const fullSales = Math.min(available, demandBeforeDiscount)
        const discountSales = profile.expiresEarly
          ? 0
          : Math.min(available - fullSales, demandAfterDiscount)
        const waste = available - fullSales - discountSales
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
          1: profile.missingDemandHistory ? null : profile.baseline + 1,
          7: profile.missingDemandHistory ? null : profile.baseline,
          30: profile.missingDemandHistory ? null : profile.baseline - 0.5,
        },
        shelfHours: profile.expiresEarly ? 11 : 12,
        expectedShortage: profile.availableStock === null ? null : expectedShortage / scenarioCount,
        expectedWaste: profile.availableStock === null ? null : expectedWaste / scenarioCount,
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
  const recommendedId = eligible[0]?.option.id ?? null
  const blockedByUnknownRisk = evaluatedOptions.some(
    ({ evaluation }) =>
      evaluation.reasonKinds.length === 1 && evaluation.reasonKinds[0] === 'risk_unknown',
  )
  return {
    evaluate,
    factors,
    periods,
    options: evaluatedOptions.map(({ option }) => option),
    recommendedId,
    recommendationReason: recommendedId
      ? null
      : blockedByUnknownRisk
        ? 'unknown_popular_risk'
        : 'no_eligible_option',
  }
}
