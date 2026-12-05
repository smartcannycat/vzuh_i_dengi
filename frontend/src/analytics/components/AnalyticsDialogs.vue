<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { money, number } from '../../orders/format'
import OrderIcon from '../../orders/components/OrderIcon.vue'
import {
  rankProducts,
  reportNote,
  searchText,
  units,
  writeoffLabels,
  type CatalogMetric,
  type DialogView,
} from '../presentation'
import {
  writeoffCategories,
  type AnalyticsApi,
  type AnalyticsOverview,
  type AnalyticsProductDetail,
  type AnalyticsProducts,
} from '../types'
import AnalyticsFacts from './AnalyticsFacts.vue'
import AnalyticsFeedback from './AnalyticsFeedback.vue'
import AnalyticsModal from './AnalyticsModal.vue'
import AnalyticsNotice from './AnalyticsNotice.vue'
import ProductDetail from './ProductDetail.vue'

const props = defineProps<{
  view: DialogView
  overview: AnalyticsOverview | null
  products: AnalyticsProducts | null
  productsError: string
  detail: AnalyticsProductDetail | null
  detailError: string
  getDeliveries?: AnalyticsApi['getDeliveries']
}>()
const emit = defineEmits<{
  close: []
  catalog: [metric: CatalogMetric]
  product: [sku: string, name: string, origin: CatalogMetric]
  retryProducts: []
  retryDetail: [sku: string]
}>()
const writeoffReport = computed(() => props.overview?.writeoffs ?? props.overview?.financials)
const signal = computed(() => writeoffReport.value?.spoilage_signal)
const note = computed(() => {
  if (!props.overview) return ''
  const covered =
    props.overview.writeoffs?.coverage.written_units.covered_days ??
    props.overview.financials?.covered_days
  if (covered === undefined) return ''
  return reportNote(covered, props.overview.period, props.overview.data_mode === 'demo')
})
const causes = computed(() =>
  [...(writeoffReport.value?.causes ?? [])]
    .sort((a, b) => (b.units ?? -Infinity) - (a.units ?? -Infinity))
    .map((cause) => ({
      label: cause.name,
      value: units(cause.units) + ' · ' + money(cause.cost_rub, 2),
    })),
)
const writeoffs = computed(() => {
  const totals = writeoffReport.value?.writeoffs_by_category
  return totals
    ? writeoffCategories.map((category) => ({
        label: writeoffLabels[category],
        value: units(totals[category].units) + ' · ' + money(totals[category].cost_rub, 2),
      }))
    : []
})
const metric = ref<CatalogMetric>('revenue_rub')
const query = ref('')
watch(
  () => props.view,
  (view) => {
    if (view.kind === 'catalog' && view.metric !== metric.value) {
      metric.value = view.metric
      query.value = ''
    }
  },
  { immediate: true },
)
const ranked = computed(() => {
  if (props.view.kind !== 'catalog') return []
  return rankProducts(props.products?.items ?? [], metric.value).filter(
    ({ item }) =>
      metric.value !== 'spoiled_units' || (item.spoiled_units !== null && item.spoiled_units > 0),
  )
})
const matches = computed(() => {
  const match = searchText(query.value)
  return ranked.value.filter(({ item }) => searchText(item.name).includes(match))
})
const title = computed(() => {
  switch (props.view.kind) {
    case 'causes':
      return 'Все причины списаний'
    case 'spoilage':
      return signal.value?.title ?? 'Порча'
    case 'catalog':
      return props.view.metric === 'spoiled_units' ? 'Товары с порчей' : 'Товары точки'
    case 'product':
      return props.view.name
  }
})
function backToCatalog() {
  if (props.view.kind === 'product' && props.view.origin !== 'products')
    emit('catalog', props.view.origin)
}
</script>

<template>
  <AnalyticsModal
    :title="title"
    :view-key="view.kind"
    :search-focus="view.kind === 'catalog'"
    @close="emit('close')"
  >
    <template v-if="view.kind === 'causes' && writeoffReport">
      <AnalyticsNotice>{{ note }}</AnalyticsNotice>
      <AnalyticsFacts v-if="causes.length" :rows="causes" />
      <p v-else class="panel-desc">Нет данных о причинах списаний.</p>
      <template v-if="writeoffs.length">
        <h3>Списания по категориям</h3>
        <AnalyticsFacts :rows="writeoffs" />
      </template>
      <AnalyticsNotice
        >Итого за период: {{ units(writeoffReport.written_units) }} на
        {{ money(writeoffReport.writeoff_cost_rub, 2) }}.</AnalyticsNotice
      >
    </template>
    <template v-else-if="view.kind === 'spoilage' && signal">
      <AnalyticsFacts
        :rows="[
          {
            label: 'По этой причине',
            value: units(signal.units) + ' · ' + money(signal.cost_rub, 2),
          },
          {
            label: 'Порча по всей точке',
            value: units(signal.total_units) + ' · ' + money(signal.total_cost_rub, 2),
          },
          { label: 'Доля в стоимости порчи', value: number(signal.share_percent, 1) + '%' },
        ]"
      />
      <AnalyticsNotice>{{ note }}</AnalyticsNotice>
      <div class="form-end">
        <button class="btn" type="button" @click="emit('catalog', 'spoiled_units')">
          <OrderIcon name="chevron-right" :size="18" stroke-width="1.7" />Товары с порчей
        </button>
      </div>
    </template>
    <template v-else-if="view.kind === 'catalog'">
      <label>Найти товар<input id="analytics-query" v-model="query" type="search" /></label>
      <small>Места {{ metric === 'spoiled_units' ? 'по количеству порчи' : 'по выручке' }}</small>
      <AnalyticsFeedback
        v-if="!products"
        :error="productsError"
        pending="Загружаем товары…"
        @retry="emit('retryProducts')"
      />
      <div v-else id="catalog-results">
        <button
          v-for="{ item, place } in matches"
          :key="item.sku"
          type="button"
          class="recent-row catalog-row"
          @click="emit('product', item.sku, item.name, metric)"
        >
          <span class="catalog-place">{{ place ?? '—' }}</span><strong>{{ item.name }}</strong>
          <b>{{
            metric === 'spoiled_units'
              ? units(item.spoiled_units) + ' порчи'
              : money(item.revenue_rub, 2)
          }}</b>
        </button>
        <p v-if="!matches.length" class="empty">Таких позиций в отчёте нет.</p>
      </div>
    </template>
    <template v-else-if="view.kind === 'product'">
      <ProductDetail
        v-if="detail"
        :detail="detail"
        :origin="view.origin"
        :get-deliveries="getDeliveries"
        @back="backToCatalog"
      />
      <template v-else>
        <AnalyticsFeedback
          :error="detailError"
          pending="Загружаем товар…"
          @retry="emit('retryDetail', view.sku)"
        />
        <div v-if="detailError && view.origin !== 'products'" class="form-end">
          <button class="btn" type="button" @click="backToCatalog">К списку товаров</button>
        </div>
      </template>
    </template>
  </AnalyticsModal>
</template>
