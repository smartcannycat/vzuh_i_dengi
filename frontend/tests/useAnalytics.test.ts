import { expect, test } from 'bun:test'
import { effectScope, nextTick, reactive } from 'vue'
import { ApiError } from '../src/api/http'
import { useAnalytics, type AnalyticsSection } from '../src/analytics/useAnalytics'
import type {
  AnalyticsApi,
  AnalyticsPeriod,
  AnalyticsProducts,
  AnalyticsRecommendations,
} from '../src/analytics/types'

const week = { from: '2026-11-30', to: '2026-12-06' }
const day = { from: '2026-12-01', to: '2026-12-01' }

function products(period: AnalyticsPeriod = week): AnalyticsProducts {
  return {
    branch_id: 'demo',
    branch_name: 'Точка',
    timezone: 'Asia/Vladivostok',
    data_mode: 'demo',
    period,
    mode: 'financial',
    items: [],
  }
}

function open(section: AnalyticsSection, overrides: Partial<AnalyticsApi>) {
  const unexpected = () => {
    throw new Error('Лишний запрос')
  }
  const api: AnalyticsApi = {
    getOverview: unexpected,
    getProduct: unexpected,
    getProducts: unexpected,
    getRecommendations: unexpected,
    ...overrides,
  }
  const props = reactive({ branchId: 'demo', api, section, revision: 0 })
  const scope = effectScope()
  const state = scope.run(() => useAnalytics(props))!
  return { props, state, scope }
}

test('сверка открывается без запросов других отчётов и не наследует их ошибки', async () => {
  const { props, state, scope } = open('reconciliation', {
    async getOverview() {
      throw new ApiError(null, 'network')
    },
  })
  expect(state.retry()).toBeUndefined()
  expect(state.loading.value).toBe(false)
  props.section = 'overview'
  await nextTick()
  await state.retry()
  expect(state.error.value).toContain('загрузить')
  props.section = 'reconciliation'
  await nextTick()
  expect(state.error.value).toBe('')
  expect(state.loading.value).toBe(false)
  scope.stop()
})

test('продажи и обзор используют один отчёт и обновляются при смене периода', async () => {
  const requested: (AnalyticsPeriod | undefined)[] = []
  const { props, state, scope } = open('sales', {
    async getOverview(_, period) {
      requested.push(period)
      const empty = { covered_days: 0, total_units: null, buckets: [] }
      return {
        ...products(period),
        financials: null,
        actual: empty,
        forecast: empty,
        leaders: { sold: [], revenue: [], profit: [] },
      }
    },
  })
  expect(state.loading.value).toBe(true)
  await state.retry()
  expect(state.overview.value?.period).toEqual(week)
  props.section = 'overview'
  await nextTick()
  expect(requested).toEqual([undefined])
  await state.setPeriod(day)
  props.section = 'sales'
  await nextTick()
  expect(state.overview.value?.period).toEqual(day)
  expect(requested).toEqual([undefined, day])
  scope.stop()
})

test('явный период защищён от позднего ответа по умолчанию и повторных запросов', async () => {
  let finish!: (response: AnalyticsProducts) => void
  const requested: (AnalyticsPeriod | undefined)[] = []
  const { state, scope } = open('analytics', {
    async getProducts(_, period) {
      requested.push(period)
      return period
        ? products(period)
        : new Promise((resolve) => {
            finish = resolve
          })
    },
  })
  const inFlight = state.loadProducts()
  await state.setPeriod(day)
  finish(products())
  await inFlight
  expect(state.period.value).toEqual(day)
  expect(state.products.value?.period).toEqual(day)
  await state.loadProducts()
  expect(requested).toEqual([undefined, day])
  scope.stop()
})

test('ошибка каталога внутри обзора устраняется повтором, вкладка затем использует загруженный список', async () => {
  let calls = 0
  const { props, state, scope } = open('overview', {
    async getOverview() {
      const empty = { covered_days: 0, total_units: null, buckets: [] }
      return {
        ...products(),
        financials: null,
        actual: empty,
        forecast: empty,
        leaders: { sold: [], revenue: [], profit: [] },
      }
    },
    async getProducts(_, period) {
      if (++calls === 1) throw new ApiError(null, 'network')
      return products(period)
    },
  })
  await state.retry()
  await state.loadProducts()
  expect(state.productsError.value).toContain('загрузить')
  expect(state.error.value).toBe('')
  await state.loadProducts()
  props.section = 'analytics'
  await nextTick()
  expect(state.productsError.value).toBe('')
  expect(calls).toBe(2)
  scope.stop()
})

test('отсутствующий товар оставляет каталог доступным', async () => {
  const { state, scope } = open('analytics', {
    async getProducts() {
      return products()
    },
    async getProduct() {
      throw new ApiError(404, 'sku_not_found')
    },
  })
  await state.loadProducts()
  const catalog = state.products.value
  await state.loadDetail('missing')
  expect(state.detailError.value).toBe('Товар не найден.')
  expect(state.error.value).toBe('')
  state.clearDetail()
  expect(state.products.value).toBe(catalog)
  scope.stop()
})

test('поздняя страница рекомендаций не попадает в другой период', async () => {
  let finish!: (page: AnalyticsRecommendations) => void
  const page = (period: AnalyticsPeriod): AnalyticsRecommendations => ({
    ...products(period),
    confirmed_orders: 3,
    changed_orders: 2,
    changed_positions: 2,
    items: [],
    next_cursor: 'more',
  })
  const { state, scope } = open('recommendations', {
    async getRecommendations(_, period = week, cursor) {
      return cursor
        ? new Promise((resolve) => {
            finish = resolve
          })
        : page(period)
    },
  })
  await state.retry()
  const pending = state.loadMore()
  await state.setPeriod(day)
  finish({ ...page(week), next_cursor: null })
  await pending
  expect(state.recommendations.value?.period).toEqual(day)
  expect(state.recommendations.value?.next_cursor).toBe('more')
  scope.stop()
})

test('истёкший курсор перечитывает первую страницу с новой сводкой', async () => {
  const calls: (string | undefined)[] = []
  const { state, scope } = open('recommendations', {
    async getRecommendations(_, period = week, cursor) {
      calls.push(cursor)
      if (cursor) throw new ApiError(409, 'cursor_expired')
      return {
        ...products(period),
        confirmed_orders: calls.length,
        changed_orders: 0,
        changed_positions: 0,
        items: [],
        next_cursor: calls.length === 1 ? 'obsolete' : null,
      }
    },
  })
  await state.retry()
  await state.loadMore()
  expect(calls).toEqual([undefined, 'obsolete', undefined])
  expect(state.moreError.value).toBe('')
  expect(state.recommendations.value?.confirmed_orders).toBe(3)
  scope.stop()
})
