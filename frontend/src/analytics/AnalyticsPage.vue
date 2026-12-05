<script setup lang="ts">
import { computed, onDeactivated, ref, watch } from 'vue'
import { useAnalytics, type AnalyticsSection } from './useAnalytics'
import type { AnalyticsApi, LeaderMetric } from './types'
import { recommendationScopes } from './types'
import type { CatalogMetric, DialogView, ProductOrigin, ProductSort } from './presentation'
import AnalyticsDialogs from './components/AnalyticsDialogs.vue'
import AnalyticsFeedback from './components/AnalyticsFeedback.vue'
import AnalyticsHeader from './components/AnalyticsHeader.vue'
import PointOverview from './components/PointOverview.vue'
import ProductTable from './components/ProductTable.vue'
import RecommendationReport from './components/RecommendationReport.vue'
import ReconciliationReport from './components/ReconciliationReport.vue'
import './analytics.css'

const props = defineProps<{
  api: AnalyticsApi
  branchId: string
  section: AnalyticsSection
  revision?: number
}>()
const emit = defineEmits<{ context: [value: { name: string; demo: boolean }] }>()
const {
  period,
  overview,
  products,
  recommendations,
  detail,
  loading,
  error,
  productsError,
  detailError,
  moreLoading,
  moreError,
  setPeriod,
  retry,
  loadProducts,
  loadDetail,
  clearDetail,
  loadMore,
  recommendationScope,
  hasRecommendationScopes,
  setRecommendationScope,
} = useAnalytics(props)
const scopes = { manual: 'Ручные правки', model: 'Отклонения от модели', all: 'Все позиции' }
const branchName = ref('')
const context = computed(() => overview.value ?? products.value ?? recommendations.value)
watch(context, (value) => {
  if (!value) return
  branchName.value = value.branch_name
  emit('context', { name: value.branch_name, demo: value.data_mode === 'demo' })
})
const metric = ref<LeaderMetric>('revenue')
const productQuery = ref('')
const productSort = ref<ProductSort>({
  column: 'revenue_rub',
  rankBy: 'revenue_rub',
  ascending: false,
})
const dialog = ref<DialogView | null>(null)

function closeDialog() {
  dialog.value = null
  clearDetail()
}

function openCatalog(metric: CatalogMetric) {
  clearDetail()
  dialog.value = { kind: 'catalog', metric }
  void loadProducts()
}

function openProduct(sku: string, name: string, origin: ProductOrigin) {
  dialog.value = { kind: 'product', sku, name, origin }
  void loadDetail(sku)
}

watch(
  () => props.branchId,
  () => {
    branchName.value = ''
  },
)
watch([() => props.section, () => props.branchId, () => props.revision, period], closeDialog)
onDeactivated(closeDialog)
</script>

<template>
  <main id="main" class="frame" tabindex="-1">
    <AnalyticsHeader
      :section="section"
      :period="period"
      :branch-name="branchName"
      @period="setPeriod"
    />
    <div
      v-if="section === 'recommendations' && hasRecommendationScopes"
      class="segment"
      role="group"
      aria-label="Сравнение порций"
    >
      <button
        v-for="scope in recommendationScopes"
        :key="scope"
        type="button"
        :aria-pressed="recommendationScope === scope"
        @click="setRecommendationScope(scope)"
      >
        {{ scopes[scope] }}
      </button>
    </div>
    <section v-if="!branchId" class="panel empty">
      <h2>Укажите филиал</h2>
      <p>Откройте ссылку аналитики с идентификатором филиала в параметре <code>branch</code>.</p>
    </section>
    <AnalyticsFeedback
      v-else-if="loading || error"
      class="panel"
      :error="error"
      pending="Загружаем аналитику…"
      @retry="retry"
    />
    <PointOverview
      v-else-if="section === 'overview' && overview"
      v-model="metric"
      :report="overview"
      @causes="dialog = { kind: 'causes' }"
      @spoilage="dialog = { kind: 'spoilage' }"
      @product="(sku, name) => openProduct(sku, name, 'revenue_rub')"
    />
    <ProductTable
      v-else-if="section === 'analytics' && products"
      v-model:query="productQuery"
      v-model:sort="productSort"
      :report="products"
      @product="(sku, name) => openProduct(sku, name, 'products')"
    />
    <RecommendationReport
      v-else-if="section === 'recommendations' && recommendations"
      :report="recommendations"
      :more-loading="moreLoading"
      :more-error="moreError"
      @more="loadMore"
    />
    <section
      v-if="section === 'overview' && branchId && api.getDeliveries"
      class="panel chart-panel"
    >
      <ReconciliationReport :key="branchId" :branch-id="branchId" :period="period" />
    </section>
    <AnalyticsDialogs
      v-if="dialog"
      :view="dialog"
      :overview="overview"
      :products="products"
      :detail="detail"
      :get-deliveries="api.getDeliveries"
      :products-error="productsError"
      :detail-error="detailError"
      @close="closeDialog"
      @catalog="openCatalog"
      @product="openProduct"
      @retry-products="loadProducts"
      @retry-detail="loadDetail"
    />
  </main>
</template>
