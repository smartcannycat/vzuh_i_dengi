import { createPinia, defineStore, getActivePinia } from 'pinia'
import { ref } from 'vue'
import { quantityInput } from './format'
import type { ComparisonPeriod, Quantities } from './types'

/**
 * Determine whether a line's current live quantity actually differs from its
 * baseline option quantity (or saved server quantity when no option baseline exists).
 */
export function isLineEdited(
  sku: string,
  pending: Record<string, string>,
  savedQuantities: Quantities,
  manualQuantities: Quantities,
  optionQuantities?: Quantities,
): boolean {
  const hasOptionQty = !!optionQuantities && Object.hasOwn(optionQuantities, sku)
  const hasPending = Object.hasOwn(pending, sku)

  if (hasPending) {
    const parsed = quantityInput(pending[sku])
    if (parsed === null) return false
    if (hasOptionQty) return parsed !== optionQuantities[sku]
    return Object.hasOwn(savedQuantities, sku) ? parsed !== savedQuantities[sku] : true
  }

  if (Object.hasOwn(manualQuantities, sku)) {
    if (hasOptionQty && Object.hasOwn(savedQuantities, sku)) {
      return savedQuantities[sku] !== optionQuantities[sku]
    }
    return true
  }

  return false
}

export const useOrderStore = defineStore('supply-order', () => {
  const periodDays = ref<ComparisonPeriod['days']>(7)
  const query = ref('')
  const category = ref('')
  const workshop = ref<string | null>('')
  const onlyEdited = ref(false)
  const onlyReview = ref(false)
  const activeDetailSku = ref<string | null>(null)

  function resetFilters() {
    query.value = ''
    category.value = ''
    workshop.value = ''
    onlyEdited.value = false
    onlyReview.value = false
  }

  function resetAll() {
    resetFilters()
    activeDetailSku.value = null
  }

  return {
    periodDays,
    query,
    category,
    workshop,
    onlyEdited,
    onlyReview,
    activeDetailSku,
    resetFilters,
    resetAll,
  }
})

export function useSafeOrderStore() {
  return useOrderStore(getActivePinia() ?? createPinia())
}
