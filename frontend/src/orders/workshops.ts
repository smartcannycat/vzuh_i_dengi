import type { ComparisonPeriod, OrderLine, Quantities } from './types'

export function workshopName(workshops: Record<string, string>, id: string | null) {
  if (id === null) return 'Цех неизвестен'
  return Object.hasOwn(workshops, id) ? workshops[id] : id
}

export function workshopTotals(
  lines: readonly Pick<OrderLine, 'sku' | 'workshopId'>[],
  quantities: Quantities,
  period?: ComparisonPeriod,
) {
  const totals = new Map<string | null, { quantity: number; base: number | null }>()
  for (const { sku, workshopId } of lines) {
    const base = period?.orderQuantities[sku] ?? null
    const subtotal = totals.get(workshopId) ?? { quantity: 0, base: 0 }
    const quantity = Object.hasOwn(quantities, sku) ? quantities[sku] : 0
    totals.set(workshopId, {
      quantity: subtotal.quantity + quantity,
      base: base === null || subtotal.base === null ? null : subtotal.base + base,
    })
  }
  return [...totals]
}
