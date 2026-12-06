import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { ApiError } from '../api/http'
import type {
  AnalyticsApi,
  AnalyticsContext,
  AnalyticsOverview,
  AnalyticsPeriod,
  AnalyticsProductDetail,
  AnalyticsProducts,
  AnalyticsRecommendations,
  RecommendationScope,
} from './types'

export type AnalyticsSection =
  | 'overview'
  | 'sales'
  | 'analytics'
  | 'recommendations'
  | 'reconciliation'

function errorMessage(cause: ApiError) {
  if (cause.code === 'invalid_response') return 'API вернул неполные или некорректные данные.'
  if (cause.status === 401 || cause.status === 403) return 'Нет доступа к аналитике филиала.'
  if (cause.code === 'branch_not_found') return 'Филиал не найден.'
  if (cause.code === 'sku_not_found' || cause.code === 'product_not_found')
    return 'Товар не найден.'
  if (cause.status === 422) return 'Проверьте выбранный период.'
  if (cause.status === 404) return 'Аналитика недоступна. Проверьте подключение API.'
  return 'Не удалось загрузить данные. Попробуйте ещё раз.'
}

function resource<T>() {
  const data = shallowRef<T | null>(null)
  const loading = ref(false)
  const error = ref('')
  let generation = 0
  let pending: Promise<void> | undefined

  function clear() {
    generation++
    pending = undefined
    data.value = null
    loading.value = false
    error.value = ''
  }

  function load(read: () => Promise<T>, received?: (value: T) => void) {
    if (pending || data.value) return pending
    const id = generation
    loading.value = true
    error.value = ''
    pending = read()
      .then((value) => {
        if (id !== generation) return
        data.value = value
        received?.(value)
      })
      .catch((cause: unknown) => {
        if (id !== generation) return
        if (!(cause instanceof ApiError)) throw cause
        error.value = errorMessage(cause)
      })
      .finally(() => {
        if (id === generation) {
          loading.value = false
          pending = undefined
        }
      })
    return pending
  }

  return { data, error, loading, clear, load }
}

export function useAnalytics(props: {
  api: AnalyticsApi
  branchId: string
  section: AnalyticsSection
  revision?: number
}) {
  const period = shallowRef<AnalyticsPeriod>()
  const overview = resource<AnalyticsOverview>()
  const products = resource<AnalyticsProducts>()
  const recommendations = resource<AnalyticsRecommendations>()
  const detail = resource<AnalyticsProductDetail>()
  const more = resource<AnalyticsRecommendations>()
  const recommendationScope = ref<RecommendationScope>('manual')
  const hasRecommendationScopes = ref(false)
  const detailCache = new Map<string, AnalyticsProductDetail>()
  let selectedSku: string | undefined
  const sectionState = computed(() => {
    if (props.section === 'overview' || props.section === 'sales') return overview
    if (props.section === 'analytics') return products
    if (props.section === 'recommendations') return recommendations
  })

  let selectionVersion = 0

  async function forPeriod<T extends AnalyticsContext>(
    read: (dates?: AnalyticsPeriod) => Promise<T>,
  ) {
    const version = selectionVersion
    const requested = period.value
    const result = await read(requested)
    if (version !== selectionVersion || requested) return result
    const selected = period.value
    if (selected && (result.period.from !== selected.from || result.period.to !== selected.to)) {
      return read(selected)
    }
    period.value ??= result.period
    return result
  }

  function loadProducts() {
    if (props.branchId) {
      return products.load(() => forPeriod((dates) => props.api.getProducts(props.branchId, dates)))
    }
  }

  function loadSection() {
    if (!props.branchId) return
    if (props.section === 'analytics') return loadProducts()
    if (props.section === 'overview' || props.section === 'sales') {
      return overview.load(() => forPeriod((dates) => props.api.getOverview(props.branchId, dates)))
    }
    if (props.section !== 'recommendations') return
    return recommendations.load(
      () =>
        forPeriod((dates) =>
          props.api.getRecommendations(props.branchId, dates, undefined, recommendationScope.value),
        ),
      (report) => {
        hasRecommendationScopes.value = report.scope !== undefined
      },
    )
  }

  function setRecommendationScope(scope: RecommendationScope) {
    if (scope === recommendationScope.value) return
    recommendationScope.value = scope
    recommendations.clear()
    more.clear()
    return loadSection()
  }

  function clearDetail() {
    selectedSku = undefined
    detail.clear()
  }

  function loadDetail(sku: string) {
    if (!props.branchId) return
    if (selectedSku !== sku) clearDetail()
    selectedSku = sku
    const cached = detailCache.get(sku)
    if (cached) {
      detail.data.value = cached
      return
    }
    return detail.load(
      () => props.api.getProduct(props.branchId, sku, period.value),
      (value) => {
        if (detailCache.size >= 16) detailCache.delete(detailCache.keys().next().value!)
        detailCache.set(sku, value)
      },
    )
  }

  function loadMore() {
    const current = recommendations.data.value
    if (!current?.next_cursor || more.loading.value) return
    const cursor = current.next_cursor
    const scope = recommendationScope.value
    more.clear()
    let restart = false
    return more.load(
      async () => {
        try {
          return await props.api.getRecommendations(props.branchId, current.period, cursor, scope)
        } catch (cause) {
          if (
            !(cause instanceof ApiError) ||
            cause.code !== 'cursor_expired' ||
            current !== recommendations.data.value
          )
            throw cause
          restart = true
          return props.api.getRecommendations(props.branchId, current.period, undefined, scope)
        }
      },
      (page) => {
        recommendations.data.value = restart
          ? page
          : { ...page, items: [...current.items, ...page.items] }
      },
    )
  }

  function reset() {
    selectionVersion++
    overview.clear()
    products.clear()
    recommendations.clear()
    more.clear()
    clearDetail()
    detailCache.clear()
  }

  function setPeriod(value: AnalyticsPeriod) {
    if (value.from === period.value?.from && value.to === period.value?.to) return
    reset()
    period.value = value
    return loadSection()
  }

  watch(
    [() => props.branchId, () => props.api, () => props.revision, () => props.section],
    ([branch, api, revision], [oldBranch, oldApi, oldRevision]) => {
      if (branch !== oldBranch || api !== oldApi) {
        period.value = undefined
        recommendationScope.value = 'manual'
        hasRecommendationScopes.value = false
      }
      if (branch !== oldBranch || api !== oldApi || revision !== oldRevision) reset()
      return loadSection()
    },
    { immediate: true },
  )
  onScopeDispose(reset)

  return {
    period,
    overview: overview.data,
    products: products.data,
    recommendations: recommendations.data,
    detail: detail.data,
    loading: computed(() => sectionState.value?.loading.value ?? false),
    error: computed(() => sectionState.value?.error.value ?? ''),
    productsLoading: products.loading,
    productsError: products.error,
    detailLoading: detail.loading,
    detailError: detail.error,
    moreLoading: more.loading,
    moreError: more.error,
    setPeriod,
    retry: loadSection,
    loadProducts,
    loadDetail,
    clearDetail,
    loadMore,
    recommendationScope,
    hasRecommendationScopes,
    setRecommendationScope,
  }
}
