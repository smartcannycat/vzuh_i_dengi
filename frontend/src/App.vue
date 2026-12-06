<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import AppHeader from './AppHeader.vue'
import HealthPage from './HealthPage.vue'
import ManagerRegistration from './ManagerRegistration.vue'
import SupplyOrderPage from './orders/SupplyOrderPage.vue'
import ManagerLogin from './orders/components/ManagerLogin.vue'
import AppIcon from './ui/AppIcon.vue'
import { ApiError } from './api/http'
import { getSession, login, logout, type SessionInfo } from './api/session'
import type { AnalyticsApi } from './analytics/types'
import {
  canViewAnalytics,
  workspaceBranches,
  workspaceContext,
  type WorkspaceSection,
} from './workspace'
import { useWorkspaceNavigation } from './useWorkspaceNavigation'
import './orders/supply.css'

const analyticsPage = shallowRef<(typeof import('./analytics/AnalyticsPage.vue'))['default']>()
const isHealth = /^\/health\/?$/.test(location.pathname)
const orderDemoData = ref(false)
const analyticsDemoData = ref(false)
const revision = ref(0)
const analyticsApi = shallowRef<AnalyticsApi>()
const startupError = ref(false)
const session = shallowRef<SessionInfo>()
const sessionError = ref('')
const signingIn = ref(false)
const signingOut = ref(false)
const logoutError = ref('')

const {
  section,
  branchId,
  orderId,
  orderBranch,
  sync,
  selectSection,
  branchLink,
  selectBranch,
  showOrder,
} = useWorkspaceNavigation(session)
const inAnalytics = computed(() => section.value !== 'order' && section.value !== 'registration')
const hasWorkspace = computed(() => !!session.value?.username)
const isAdministrator = computed(() => session.value?.role === 'administrator')
const analyticsAllowed = computed(() => canViewAnalytics(session.value))
const availableBranches = computed(() => workspaceBranches(session.value, section.value))
const context = computed(() =>
  workspaceContext(session.value, branchId.value, orderId.value, section.value),
)
const selectedBranch = computed(() =>
  availableBranches.value.find((branch) => branch.branch_id === context.value.branchId),
)
const needsBranch = computed(
  () => !context.value.branchId && (inAnalytics.value || !context.value.orderId),
)
let focusOnNavigation = false

function updateSession(next: SessionInfo) {
  sync(next)
  if (next.username !== session.value?.username || next.role !== session.value?.role) {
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
    const changedWorkspace =
      next.username !== session.value?.username || next.role !== session.value?.role
    updateSession(next)
    if (changedWorkspace) {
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
    updateSession({ username: null, role: null, branches: [] })
  } catch (cause) {
    if (!(cause instanceof ApiError)) throw cause
    logoutError.value = 'Не удалось выйти. Повторите попытку.'
  } finally {
    signingOut.value = false
  }
}

let loadingAnalytics = false
async function loadAnalytics() {
  if (
    !inAnalytics.value ||
    !analyticsAllowed.value ||
    needsBranch.value ||
    analyticsApi.value ||
    loadingAnalytics
  )
    return
  startupError.value = false
  loadingAnalytics = true
  try {
    const [{ default: page }, { createHttpAnalytics }] = await Promise.all([
      import('./analytics/AnalyticsPage.vue'),
      import('./analytics/httpAnalytics'),
    ])
    analyticsPage.value = page
    analyticsApi.value = createHttpAnalytics()
  } catch {
    startupError.value = true
  } finally {
    loadingAnalytics = false
  }
}
watch([inAnalytics, analyticsAllowed, needsBranch], loadAnalytics, { immediate: true })

function focusMain() {
  if (!focusOnNavigation) return
  const main = document.querySelector<HTMLElement>('main[tabindex="-1"]')
  if (!main) return
  main.focus({ preventScroll: true })
  window.scrollTo(0, 0)
  focusOnNavigation = false
}

function afterNavigation() {
  focusOnNavigation = true
  void nextTick(focusMain)
}

function navigate() {
  if (sync()) afterNavigation()
}

function navigateSection(section: WorkspaceSection) {
  if (selectSection(section)) afterNavigation()
}

function navigateBranch(event: Event) {
  selectBranch((event.target as HTMLSelectElement).value)
}

function orderContext(branch: string, order: string, hasDemoData: boolean) {
  if (isAdministrator.value && branch !== context.value.branchId) return
  if (section.value === 'order') showOrder(branch, order)
  orderDemoData.value = hasDemoData
}

onMounted(() => {
  window.addEventListener('hashchange', navigate)
  window.addEventListener('popstate', navigate)
  if (!isHealth) void checkSession()
})
onBeforeUnmount(() => {
  window.removeEventListener('hashchange', navigate)
  window.removeEventListener('popstate', navigate)
})
</script>

<template>
  <HealthPage v-if="isHealth" />
  <template v-else>
    <AppHeader
      v-if="hasWorkspace"
      :section="section"
      :demo-data="inAnalytics ? analyticsDemoData : orderDemoData"
      :role="session?.role ?? null"
      :username="session?.username"
      :signing-out="signingOut"
      :signing-in="signingIn"
      @logout="signOut"
    />
    <p v-if="logoutError" class="frame critical feedback" role="alert">{{ logoutError }}</p>
    <main v-if="!hasWorkspace" id="main" class="login-page" tabindex="-1">
      <ManagerLogin
        v-if="session"
        standalone
        title="Вход в приложение"
        :authenticate="authenticate"
      />
      <section v-else-if="sessionError" class="sheet empty-state">
        <strong class="critical" role="alert">{{ sessionError }}</strong>
        <button type="button" class="text-button" @click="checkSession">Повторить</button>
      </section>
      <p v-else class="login-status" role="status">Проверяем сессию…</p>
    </main>
    <main
      v-else-if="session?.role === null"
      id="main"
      class="frame page-head session-page"
      tabindex="-1"
    >
      <section class="sheet overview-panel order-state">
        <p>Вашему аккаунту не назначена роль.</p>
      </section>
    </main>
    <template v-else>
      <div
        v-if="isAdministrator && context.branchId && availableBranches.length > 1"
        class="frame branch-picker"
      >
        <label for="workspace-branch">Филиал</label>
        <div class="branch-control">
          <select id="workspace-branch" :value="context.branchId" @change="navigateBranch">
            <option
              v-for="branch in availableBranches"
              :key="branch.branch_id"
              :value="branch.branch_id"
            >
              {{ branch.name }}
            </option>
          </select>
          <AppIcon name="chevron-down" />
        </div>
      </div>
      <KeepAlive :key="`${session?.role}:${session?.username}`">
        <SupplyOrderPage
          v-if="!needsBranch && section === 'order'"
          :key="'order:' + orderBranch"
          :branch-id="context.branchId"
          :can-view-analytics="analyticsAllowed"
          :order-id="context.orderId"
          :read-only="isAdministrator"
          :authenticate="authenticate"
          :username="session?.username"
          :signing-out="signingOut"
          @context="orderContext"
          @confirmed="revision++"
          @vue:mounted="focusMain"
        />
        <component
          v-else-if="
            analyticsAllowed &&
            !needsBranch &&
            section !== 'order' &&
            section !== 'registration' &&
            analyticsApi &&
            analyticsPage
          "
          :is="analyticsPage"
          :api="analyticsApi"
          :section="section"
          :branch-id="context.branchId"
          :branch-label="selectedBranch?.name"
          :branch-timezone="selectedBranch?.timezone"
          :revision="revision"
          @context="analyticsDemoData = $event.demo"
          @navigate="navigateSection"
          @vue:mounted="focusMain"
        />
      </KeepAlive>
      <main
        v-if="isAdministrator && section === 'registration'"
        id="main"
        class="frame session-page registration-page"
        tabindex="-1"
      >
        <ManagerRegistration :disabled="signingOut" />
      </main>
      <main
        v-else-if="needsBranch"
        :id="section === 'order' ? 'order' : 'main'"
        class="frame page-head session-page"
        tabindex="-1"
      >
        <section class="sheet overview-panel order-state">
          <template v-if="availableBranches.length">
            <h1>Выберите филиал</h1>
            <ul class="branch-list">
              <li v-for="branch in availableBranches" :key="branch.branch_id">
                <a class="text-button" :href="branchLink(branch.branch_id)">{{ branch.name }}</a>
              </li>
            </ul>
          </template>
          <p v-else-if="isAdministrator">
            {{
              inAnalytics
                ? 'Аналитика филиалов пока недоступна для вашей роли.'
                : 'Заявки филиалов пока недоступны для вашей роли.'
            }}
          </p>
          <p v-else>Вам пока не назначены филиалы.</p>
        </section>
      </main>
      <main
        v-else-if="analyticsAllowed && inAnalytics && !analyticsApi"
        id="main"
        class="frame page-head"
        tabindex="-1"
      >
        <template v-if="startupError">
          <p role="alert">Не удалось загрузить экран аналитики.</p>
          <button type="button" class="button" @click="loadAnalytics">Повторить</button>
        </template>
        <p v-else role="status">Загружаем данные…</p>
      </main>
    </template>
  </template>
</template>

<style scoped>
.login-page {
  display: grid;
  grid-template-columns: minmax(0, 480px);
  place-content: center;
  min-height: 100dvh;
  padding: 24px 16px;
}
.login-status {
  text-align: center;
}
.session-page {
  max-width: 432px;
}
:global(#app:has(.registration-page)) {
  display: flex;
  flex-direction: column;
  min-height: 100dvh;
}
.registration-page {
  display: grid;
  flex: 1;
  align-content: center;
  padding-block: 24px;
}
.registration-page > .order-state {
  margin-bottom: 0;
}
.branch-picker {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-top: 16px;
  color: var(--muted);
  font-size: 13px;
}
.branch-control {
  position: relative;
  min-width: 0;
  max-width: 100%;
}
.branch-control select {
  width: 100%;
  min-height: 34px;
  border: 1px solid var(--control-edge);
  border-radius: 6px;
  padding: 6px 34px 6px 10px;
  color: var(--ink);
  background: var(--surface);
}
.branch-control svg {
  position: absolute;
  inset-inline-end: 10px;
  top: 50%;
  transform: translateY(-50%);
  pointer-events: none;
}
.branch-list {
  display: grid;
  gap: 8px;
  margin: 0;
  padding-inline-start: 20px;
}
</style>
