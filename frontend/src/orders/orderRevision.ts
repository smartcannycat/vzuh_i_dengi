import type { DraftPatch, OrderPlan, OrderSnapshot, Quantities } from './types'

export interface PendingPatch {
  before: OrderSnapshot
  patch: DraftPatch
  expected: Quantities
}

export function sameQuantities(left: Quantities, right: Quantities) {
  return (
    Object.keys(left).length === Object.keys(right).length &&
    Object.entries(left).every(
      ([sku, quantity]) => Object.hasOwn(right, sku) && right[sku] === quantity,
    )
  )
}

export function matchesSavedPatch(next: OrderPlan, { before, patch, expected }: PendingPatch) {
  const sameCalculation = next.order.calculationId === before.calculationId
  const stockRecalculated =
    patch.stockOverrides !== undefined && next.order.version === before.version + 1
  return (
    next.snapshotAvailable &&
    next.order.version > before.version &&
    next.order.status === 'draft' &&
    next.order.optionId === patch.optionId &&
    (sameCalculation || stockRecalculated) &&
    sameQuantities(next.order.quantities, expected) &&
    Object.entries(patch.stockOverrides ?? {}).every(
      ([sku, value]) => next.order.lines.find((line) => line.sku === sku)?.stockOverride === value,
    )
  )
}
