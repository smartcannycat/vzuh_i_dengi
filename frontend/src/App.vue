<script setup lang="ts">
import {
  computed,
  defineAsyncComponent,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
  watch,
} from 'vue'
import AppHeader from './AppHeader.vue'
import HealthPage from './HealthPage.vue'
import SupplyOrderPage from './orders/SupplyOrderPage.vue'
import type { DemoOrdersApi } from './orders/types'
import type { AnalyticsApi } from './analytics/types'
import type { AnalyticsSection } from './analytics/useAnalytics'
import './base.css'
import './orders/supply.css'

const AnalyticsPage = defineAsyncComponent(() => import('./analytics/AnalyticsPage.vue'))
const params = new URLSearchParams(location.search)
const isHealth = /^\/health\/?$/.test(location.pathname)
const isDemo = params.get('mode') === 'demo'
const branchId = ref(isDemo ? 'demo' : (params.get('branch')?.trim() ?? ''))
const orderId = params.get('order') || undefined
const orderDemoData = ref(isDemo)
const analyticsDemoData = ref(isDemo)
const revision = ref(0)
const storageError = ref(false)
const demoOrders = shallowRef<DemoOrdersApi>()
const analyticsApi = shallowRef<AnalyticsApi>()
const startupError = ref(false)

function currentSection(): AnalyticsSection | 'order' {
  const section = location.hash.slice(1)
  return section === 'overview' || section === 'analytics' || section === 'recommendations'
    ? section
    : 'order'
}

const section = ref(currentSection())
const inAnalytics = computed(() => section.value !== 'order')
const ordersReady = computed(() => !isDemo || !!demoOrders.value)
let focusOnNavigation = false

async function loadDemoOrders() {
  const { createDemoOrders } = await import('./orders/demo/demoOrders')
  const onStorageError = () => {
    storageError.value = true
  }
  let storage: Storage | undefined
  try {
    storage = sessionStorage
  } catch {
    onStorageError()
  }
  demoOrders.value = createDemoOrders(storage, onStorageError)
  return demoOrders.value
}

const demo = isDemo && !isHealth ? loadDemoOrders() : null
demo?.catch(() => {
  startupError.value = true
})

let loadingAnalytics = false
watch(
  inAnalytics,
  async (active) => {
    if (!active || isHealth || analyticsApi.value || loadingAnalytics) return
    loadingAnalytics = true
    try {
      if (demo) {
        const [{ createDemoAnalytics }, orders] = await Promise.all([
          import('./analytics/demo/demoAnalytics'),
          demo,
        ])
        analyticsApi.value = createDemoAnalytics(orders)
      } else {
        const { createHttpAnalytics } = await import('./analytics/httpAnalytics')
        analyticsApi.value = createHttpAnalytics()
      }
    } catch {
      startupError.value = true
    } finally {
      loadingAnalytics = false
    }
  },
  { immediate: true },
)

function focusMain() {
  if (!focusOnNavigation) return
  const main = document.getElementById(inAnalytics.value ? 'main' : 'order')
  if (!main) return
  main.focus({ preventScroll: true })
  window.scrollTo(0, 0)
  focusOnNavigation = false
}

function navigate() {
  section.value = currentSection()
  focusOnNavigation = true
  void nextTick(focusMain)
}

function orderContext(branch: string, hasDemoData: boolean) {
  branchId.value = branch
  orderDemoData.value = hasDemoData
}

onMounted(() => window.addEventListener('hashchange', navigate))
onBeforeUnmount(() => window.removeEventListener('hashchange', navigate))
</script>

<template>
  <HealthPage v-if="isHealth" />
  <template v-else>
    <AppHeader
      :analytics="inAnalytics"
      :demo="isDemo"
      :demo-data="inAnalytics ? analyticsDemoData : orderDemoData"
    />
    <KeepAlive>
      <SupplyOrderPage
        v-if="section === 'order' && ordersReady"
        :branch-id="branchId"
        :order-id="orderId"
        :demo="demoOrders"
        :storage-error="storageError"
        @context="orderContext"
        @confirmed="revision++"
        @vue:mounted="focusMain"
      />
      <AnalyticsPage
        v-else-if="section !== 'order' && analyticsApi"
        :api="analyticsApi"
        :section="section"
        :branch-id="branchId"
        :revision="revision"
        @context="analyticsDemoData = $event.demo"
        @vue:mounted="focusMain"
      />
    </KeepAlive>
    <main
      v-if="(inAnalytics && !analyticsApi) || (!inAnalytics && !ordersReady)"
      class="frame page-head"
      role="status"
    >
      {{ startupError ? 'Не удалось загрузить экран. Обновите страницу.' : 'Загружаем данные…' }}
    </main>
  </template>
</template>
