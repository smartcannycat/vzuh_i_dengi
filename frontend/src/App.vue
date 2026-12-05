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
import ManagerLogin from './orders/components/ManagerLogin.vue'
import { ApiError } from './api/http'
import { getSession, login, logout, sessionLocation, type SessionInfo } from './api/session'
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
const orderId = ref(params.get('order') || undefined)
const orderDemoData = ref(isDemo)
const analyticsDemoData = ref(isDemo)
const revision = ref(0)
const storageError = ref(false)
const demoOrders = shallowRef<DemoOrdersApi>()
const analyticsApi = shallowRef<AnalyticsApi>()
const startupError = ref(false)
const session = shallowRef<SessionInfo>()
const sessionError = ref('')
const signingIn = ref(false)
const signingOut = ref(false)
const logoutError = ref('')

function currentSection(): AnalyticsSection | 'order' {
  const section = location.hash.slice(1)
  return section === 'overview' || section === 'analytics' || section === 'recommendations'
    ? section
    : 'order'
}

const section = ref(currentSection())
const inAnalytics = computed(() => section.value !== 'order')
const hasWorkspace = computed(() => isDemo || !!session.value?.username)
const activeBranchId = computed(() => {
  const branches = session.value?.branches
  return branchId.value || (branches?.length === 1 ? branches[0].branch_id : '')
})
const needsBranch = computed(() => !activeBranchId.value && (inAnalytics.value || !orderId.value))
const ordersReady = computed(() => !isDemo || !!demoOrders.value)
let focusOnNavigation = false

function updateSession(next: SessionInfo) {
  if (next.username !== session.value?.username) {
    const url = sessionLocation(location.href, session.value, next)
    if (url.href !== location.href) history.replaceState(history.state, '', url)
    branchId.value = url.searchParams.get('branch')?.trim() ?? ''
    orderId.value = url.searchParams.get('order') || undefined
    orderDemoData.value = false
    analyticsDemoData.value = false
  }
  session.value = next
}

async function checkSession() {
  sessionError.value = ''
  try {
    updateSession(await getSession())
  } catch (cause) {
    if (!(cause instanceof ApiError)) throw cause
    sessionError.value = 'Не удалось проверить сессию.'
  }
}

async function authenticate(credentials: Parameters<typeof login>[0]) {
  if (signingIn.value || signingOut.value) throw new ApiError(null, 'session_busy')
  signingIn.value = true
  try {
    const next = await login(credentials)
    const changedUser = next.username !== session.value?.username
    updateSession(next)
    if (changedUser) {
      focusOnNavigation = true
      void nextTick(focusMain)
    }
    return next
  } finally {
    signingIn.value = false
  }
}

async function signOut() {
  if (signingIn.value || signingOut.value) return
  signingOut.value = true
  logoutError.value = ''
  try {
    await logout()
    updateSession({ username: null, branches: [] })
  } catch (cause) {
    if (!(cause instanceof ApiError)) throw cause
    logoutError.value = 'Не удалось выйти. Повторите попытку.'
  } finally {
    signingOut.value = false
  }
}

function branchLink(branch: string) {
  const url = new URL(location.href)
  url.searchParams.set('branch', branch)
  url.searchParams.delete('order')
  return url.href
}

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
  [inAnalytics, hasWorkspace],
  async ([active, allowed]) => {
    if (!active || !allowed || isHealth || analyticsApi.value || loadingAnalytics) return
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
  const main = document.querySelector<HTMLElement>('main[tabindex="-1"]')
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

onMounted(() => {
  window.addEventListener('hashchange', navigate)
  if (!isDemo && !isHealth) void checkSession()
})
onBeforeUnmount(() => window.removeEventListener('hashchange', navigate))
</script>

<template>
  <HealthPage v-if="isHealth" />
  <template v-else>
    <AppHeader
      :analytics="inAnalytics"
      :demo="isDemo"
      :demo-data="inAnalytics ? analyticsDemoData : orderDemoData"
      :workspace="hasWorkspace"
      :username="session?.username"
      :signing-out="signingOut"
      :signing-in="signingIn"
      @logout="signOut"
    />
    <main v-if="!hasWorkspace" id="main" class="frame page-head session-page" tabindex="-1">
      <ManagerLogin v-if="session" title="Вход в приложение" :authenticate="authenticate" />
      <section v-else-if="sessionError" class="sheet empty-state">
        <strong class="critical" role="alert">{{ sessionError }}</strong>
        <button type="button" class="text-button" @click="checkSession">Повторить</button>
      </section>
      <p v-else role="status">Проверяем сессию…</p>
    </main>
    <template v-else>
      <p v-if="logoutError" class="frame critical feedback" role="alert">{{ logoutError }}</p>
      <KeepAlive :key="session?.username ?? undefined">
        <SupplyOrderPage
          v-if="!needsBranch && section === 'order' && ordersReady"
          :branch-id="activeBranchId"
          :order-id="orderId"
          :demo="demoOrders"
          :storage-error="storageError"
          :authenticate="authenticate"
          :username="session?.username"
          :signing-out="signingOut"
          @context="orderContext"
          @confirmed="revision++"
          @vue:mounted="focusMain"
        />
        <AnalyticsPage
          v-else-if="!needsBranch && section !== 'order' && analyticsApi"
          :api="analyticsApi"
          :section="section"
          :branch-id="activeBranchId"
          :revision="revision"
          @context="analyticsDemoData = $event.demo"
          @vue:mounted="focusMain"
        />
      </KeepAlive>
      <main v-if="needsBranch" id="main" class="frame page-head session-page" tabindex="-1">
        <section class="sheet overview-panel order-state">
          <template v-if="session?.branches.length">
            <h1>Выберите филиал</h1>
            <ul class="branch-list">
              <li v-for="branch in session.branches" :key="branch.branch_id">
                <a class="text-button" :href="branchLink(branch.branch_id)">{{ branch.name }}</a>
              </li>
            </ul>
          </template>
          <p v-else>Вам пока не назначены филиалы.</p>
        </section>
      </main>
      <main
        v-else-if="(inAnalytics && !analyticsApi) || (!inAnalytics && !ordersReady)"
        id="main"
        class="frame page-head"
        role="status"
      >
        {{ startupError ? 'Не удалось загрузить экран. Обновите страницу.' : 'Загружаем данные…' }}
      </main>
    </template>
  </template>
</template>

<style scoped>
.session-page {
  max-width: 432px;
}
.branch-list {
  display: grid;
  gap: 8px;
  margin: 0;
  padding-inline-start: 20px;
}
</style>
