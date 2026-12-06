import { computed, ref, type Ref } from 'vue'
import { quantityInput } from './format'
import type { OrderSnapshot, Quantities } from './types'

export function useOrderDraft(order: Readonly<Ref<OrderSnapshot | undefined>>) {
  const pending = ref<Record<string, string>>({})
  const pendingStock = ref<Record<string, string | null>>({})
  const pendingEntries = computed(() => Object.entries(pending.value))
  const stockEntries = computed(() => Object.entries(pendingStock.value))
  const invalidSkus = computed(() =>
    pendingEntries.value.filter(([, value]) => quantityInput(value) === null).map(([sku]) => sku),
  )
  const invalidStockSkus = computed(() =>
    stockEntries.value
      .filter(([, value]) => value !== null && quantityInput(value) === null)
      .map(([sku]) => sku),
  )
  const quantities = computed<Quantities>(() =>
    Object.fromEntries(
      pendingEntries.value.flatMap(([sku, raw]) => {
        const quantity = quantityInput(raw)
        return quantity === null ? [] : [[sku, quantity]]
      }),
    ),
  )
  const liveQuantities = computed(() => {
    const saved = order.value?.quantities ?? {}
    return order.value?.status === 'draft' ? { ...saved, ...quantities.value } : saved
  })
  const hasPending = computed(
    () => pendingEntries.value.length > 0 || stockEntries.value.length > 0,
  )
  const pendingNames = computed(() => [
    ...pendingEntries.value.map(([sku, value]) => ({
      sku,
      value,
      name: order.value?.lines.find((line) => line.sku === sku)?.name ?? sku,
    })),
    ...stockEntries.value.map(([sku, value]) => ({
      sku: 'stock:' + sku,
      value: value ?? 'Сброс уточнения',
      name: (order.value?.lines.find((line) => line.sku === sku)?.name ?? sku) + ' · остаток',
    })),
  ])

  function setQuantity(sku: string, value: string) {
    const snapshot = order.value
    if (!snapshot?.lines.some((line) => line.sku === sku)) return
    const parsed = quantityInput(value)
    if (
      parsed !== null &&
      Object.hasOwn(snapshot.quantities, sku) &&
      parsed === snapshot.quantities[sku]
    ) {
      const { [sku]: _, ...rest } = pending.value
      pending.value = rest
    } else {
      pending.value = { ...pending.value, [sku]: value }
    }
  }

  function setStock(sku: string, value: string | null) {
    const line = order.value?.lines.find((line) => line.sku === sku)
    if (!line?.canEditStock) return
    const parsed = value === null ? null : quantityInput(value)
    if ((value === null || parsed !== null) && parsed === line.stockOverride) {
      const { [sku]: _, ...rest } = pendingStock.value
      pendingStock.value = rest
    } else {
      pendingStock.value = { ...pendingStock.value, [sku]: value }
    }
  }

  function inputs() {
    const stockOverrides = Object.fromEntries(
      stockEntries.value.map(([sku, value]) => [sku, value === null ? null : quantityInput(value)]),
    )
    return {
      quantities: quantities.value,
      stockOverrides: stockEntries.value.length ? stockOverrides : undefined,
    }
  }

  function clear() {
    pending.value = {}
    pendingStock.value = {}
  }

  return {
    pending,
    pendingStock,
    pendingNames,
    hasPending,
    invalidSkus,
    invalidStockSkus,
    liveQuantities,
    setQuantity,
    setStock,
    inputs,
    clear,
  }
}
