<script setup lang="ts">
import { computed, nextTick, onMounted, ref, useTemplateRef, watch } from 'vue'
import type { login, SessionInfo } from '../api/session'
import { createHttpOrders } from './httpOrders'
import { date, quantityInput } from './format'
import { downloadOrder } from './exportOrder'
import { useSupplyOrder } from './useSupplyOrder'
import type { ComparisonPeriod, DemoOrdersApi, NewFactor, Quantities } from './types'
import ForecastOptions from './components/ForecastOptions.vue'
import OrderItems from './components/OrderItems.vue'
import DemandFactors from './components/DemandFactors.vue'
import OrderDates from './components/OrderDates.vue'
import OrderReview from './components/OrderReview.vue'
import OrderModal from './components/OrderModal.vue'
import OrderIcon from './components/OrderIcon.vue'
import ManagerLogin from './components/ManagerLogin.vue'

const props = defineProps<{
  branchId: string
  orderId?: string
  demo?: DemoOrdersApi
  storageError?: boolean
  authenticate: typeof login
  username?: string | null
  signingOut?: boolean
}>()
const emit = defineEmits<{
  context: [branchId: string, demo: boolean]
  confirmed: []
}>()
const api = createHttpOrders()
const {
  plan,
  order,
  selected,
  recommended,
  previousDraftVersion,
  accessIssue,
  restoreAccess,
  pending,
  pendingStock,
  pendingNames,
  hasPending,
  invalidSkus,
  conflict,
  error,
  notice,
  busy,
  checked,
  reasons,
  review,
  checkingConfirmation,
  load,
  setQuantity,
  setStock,
  recalculateStock,
  addDemandFactor,
  saveBeforeNavigation,
  discardConflict,
  keepChanges,
  switchOption,
  openReview,
  confirm,
  refreshOrder,
  pollStatuses,
} = useSupplyOrder(props.demo ?? api, props.branchId, props.orderId)

const isDemoData = computed(() => !!props.demo || plan.value?.dataMode === 'demo')
const category = ref('')
const periodDays = ref<ComparisonPeriod['days']>(7)
const requested = ref<{ kind: 'option' | 'date' | 'order'; value: string } | null>(null)
const locked = computed(() => busy.value || !!conflict.value || checkingConfirmation.value)
const period = computed(() =>
  plan.value?.comparisonPeriods.find(({ days }) => days === periodDays.value),
)
const liveQuantities = computed<Quantities>(() => {
  const saved = order.value?.quantities ?? {}
  if (order.value?.status !== 'draft') return saved
  const quantities = Object.entries(pending.value).flatMap(([sku, raw]) => {
    const amount = quantityInput(raw)
    return amount === null ? [] : [[sku, amount]]
  })
  return { ...saved, ...Object.fromEntries(quantities) }
})
const items = useTemplateRef('items')
const reviewButton = useTemplateRef('reviewButton')
const conflictTitle = useTemplateRef('conflictTitle')

async function tryOpenReview() {
  await openReview()
  if (invalidSkus.value.length) await items.value?.focusInvalid(invalidSkus.value[0])
}

function closeReview() {
  review.value = false
  void nextTick(() => reviewButton.value?.focus())
}

onMounted(() => void load())

function restoreSession(session: SessionInfo) {
  if (session.username === props.username) void restoreAccess()
}

watch(plan, (next, previous) => {
  if (!next) return
  emit('context', next.branchId, isDemoData.value)
  if (next.order.status === 'confirmed' && previous?.order.status === 'draft') emit('confirmed')
  if (props.demo) return
  const url = new URL(location.href)
  url.searchParams.set('order', next.order.id)
  if (next.branchId) url.searchParams.set('branch', next.branchId)
  if (url.href !== location.href) history.replaceState(history.state, '', url)
})

watch(
  () =>
    !props.demo &&
    !accessIssue.value &&
    order.value?.status === 'confirmed' &&
    order.value.submissions.some(
      ({ status }) => status === 'queued' || status === 'sending' || status === 'unknown',
    ),
  (active, _, onCleanup) => {
    if (!active) return
    let timer: ReturnType<typeof setTimeout>
    let stopped = false
    const schedule = () => {
      timer = setTimeout(async () => {
        if ((await pollStatuses()) && !stopped) schedule()
      }, 5000)
    }
    schedule()
    onCleanup(() => {
      stopped = true
      clearTimeout(timer)
    })
  },
)

watch(
  conflict,
  (current) => {
    if (current) conflictTitle.value?.focus()
  },
  { flush: 'post' },
)

watch(plan, (next, previous) => {
  if (next?.deliveryDate !== previous?.deliveryDate) category.value = ''
  if (next && !next.comparisonPeriods.some(({ days }) => days === periodDays.value)) {
    periodDays.value = next.comparisonPeriods[0]?.days ?? 7
  }
})

function changeOption(id: string) {
  if (order.value?.optionId === id) return
  if (hasPending.value || Object.keys(order.value?.manualQuantities ?? {}).length) {
    requested.value = { kind: 'option', value: id }
  } else {
    void switchOption(id)
  }
}

function changeDate(event: Event) {
  const select = event.target as HTMLSelectElement
  const value = select.value
  select.value = plan.value?.deliveryDate ?? ''
  if (hasPending.value) requested.value = { kind: 'date', value }
  else void load(value)
}

function changeOrder(id: string) {
  if (order.value?.id === id) return
  if (hasPending.value) requested.value = { kind: 'order', value: id }
  else void load(undefined, id)
}

async function applyChange(save = false) {
  const change = requested.value
  if (save && !(await saveBeforeNavigation())) return
  requested.value = null
  if (change?.kind === 'option') void switchOption(change.value)
  if (change?.kind === 'date') void load(change.value)
  if (change?.kind === 'order') void load(undefined, change.value)
}

function filterCategory(value: string) {
  category.value = value
  void nextTick(() => document.getElementById('items-title')?.focus())
}

function addFactor(factor: NewFactor) {
  if (!props.demo) return addDemandFactor(factor)
  if (!plan.value) return false
  plan.value = { ...plan.value, factors: props.demo.addFactor(plan.value.order.id, factor) }
  return true
}
</script>

<template>
  <main id="order" class="frame" tabindex="-1">
    <header class="page-head">
      <div>
        <div class="heading-line">
          <h1>Заявка на поставку</h1>
          <span v-if="isDemoData" class="demo-label muted">Демо</span>
          <span v-if="order && !accessIssue" id="status" class="status">{{
            order.status === 'confirmed' ? 'Подтверждена' : 'Черновик'
          }}</span>
        </div>
        <div v-if="plan && !accessIssue" class="order-context">
          <span class="point"
            ><span data-icon="store"><OrderIcon name="store" /></span
            ><span id="point">{{ plan.branchName }}</span></span
          >
          <span class="context-divider" aria-hidden="true"></span>
          <label v-if="demo" class="date-control">
            <span data-icon="calendar"><OrderIcon name="calendar" /></span>
            <select
              id="date"
              aria-label="Дата и время поставки"
              :value="plan.deliveryDate"
              :disabled="locked"
              @change="changeDate"
            >
              <option v-for="day in demo.dates" :key="day" :value="day">
                {{ date(day)
                }}{{
                  day === plan.deliveryDate && plan.deliveryTime ? ' · к ' + plan.deliveryTime : ''
                }}
              </option>
            </select>
            <span data-icon="chevron-down"><OrderIcon name="chevron-down" /></span>
          </label>
          <div v-else class="date-control">
            <span data-icon="calendar"><OrderIcon name="calendar" /></span>
            <time class="fixed-date" :datetime="plan.deliveryDate"
              >{{ date(plan.deliveryDate)
              }}{{ plan.deliveryTime ? ' · к ' + plan.deliveryTime : '' }}</time
            >
          </div>
          <OrderDates
            v-if="!demo && plan.canEdit !== undefined && api.getOrderDates"
            :branch-id="plan.branchId"
            :order-id="plan.order.id"
            :read="api.getOrderDates"
            :disabled="locked"
            @select="changeOrder"
          />
        </div>
      </div>
      <div v-if="order && !accessIssue" class="overview-actions">
        <button
          id="review"
          ref="reviewButton"
          type="button"
          class="button primary"
          :disabled="
            locked ||
            (order.status === 'draft' && (!plan?.snapshotAvailable || plan.canEdit === false))
          "
          @click="tryOpenReview"
        >
          {{
            busy ? 'Подождите…' : order.status === 'confirmed' ? 'Открыть итог' : 'Проверить заявку'
          }}
          <OrderIcon name="arrow-right" />
        </button>
        <p v-if="error && !review" id="feedback" class="feedback critical" role="alert">
          {{ error }}
        </p>
        <p v-else-if="notice" id="feedback" class="feedback resolved" role="status">
          {{ notice }}
        </p>
        <p v-else-if="hasPending && !conflict" id="feedback" class="feedback muted">
          Оценка обновится при проверке заявки.
        </p>
      </div>
    </header>

    <section v-if="!branchId && !orderId" class="sheet empty-state">
      <h2>Укажите филиал</h2>
      <p>Откройте ссылку заявки с идентификатором филиала в параметре <code>branch</code>.</p>
    </section>
    <ManagerLogin
      v-else-if="accessIssue === 'login'"
      :authenticate="authenticate"
      :disabled="signingOut"
      @authenticated="restoreSession"
    />
    <section
      v-else-if="(!plan || accessIssue) && (busy || !checked)"
      class="sheet empty-state"
      role="status"
    >
      Загружаем заявку…
    </section>
    <section v-else-if="!plan || accessIssue" class="sheet empty-state">
      <template v-if="error">
        <strong class="critical" role="alert">{{ error }}</strong>
        <button type="button" class="text-button" :disabled="busy" @click="restoreAccess">
          Повторить
        </button>
      </template>
      <template v-else>
        <strong>План поставки пока недоступен</strong>
        <button type="button" class="text-button" @click="load()">Обновить</button>
        <OrderDates
          v-if="!demo && branchId && api.getOrderDates"
          :branch-id="branchId"
          :read="api.getOrderDates"
          :disabled="locked"
          @select="changeOrder"
        />
      </template>
    </section>

    <template v-if="plan && order && !accessIssue">
      <section
        v-if="conflict"
        class="sheet overview-panel order-state"
        aria-labelledby="conflict-title"
      >
        <h2
          id="conflict-title"
          ref="conflictTitle"
          tabindex="-1"
          aria-describedby="conflict-description"
        >
          Версия заявки изменилась
        </h2>
        <p id="conflict-description">
          <template v-if="conflict.pendingCheck">
            Загрузите актуальную версию, чтобы продолжить.
          </template>
          <template v-else>
            Актуальная версия — {{ conflict.version }}. Проверьте состав заявки.
          </template>
        </p>
        <ul v-if="pendingNames.length">
          <li v-for="line in pendingNames" :key="line.sku">
            {{ line.name }} · {{ line.value || 'Пустое поле' }}
          </li>
        </ul>
        <div>
          <button
            v-if="conflict.pendingCheck"
            type="button"
            class="button"
            :disabled="busy"
            @click="refreshOrder"
          >
            Загрузить версию
          </button>
          <button
            v-if="conflict.compatible"
            type="button"
            class="button"
            :disabled="busy"
            @click="keepChanges"
          >
            {{ hasPending ? 'Оставить мой ввод' : 'Продолжить проверку' }}
          </button>
          <button
            v-if="!conflict.pendingCheck"
            type="button"
            class="button"
            :disabled="busy"
            @click="discardConflict"
          >
            {{ hasPending ? 'Отбросить мой ввод' : 'Закрыть сообщение' }}
          </button>
        </div>
      </section>
      <div
        v-if="checkingConfirmation && !review"
        class="sheet overview-panel order-state"
        role="status"
      >
        <p>Проверяем результат подтверждения.</p>
        <button type="button" class="text-button" :disabled="busy" @click="refreshOrder">
          Проверить статус
        </button>
      </div>
      <section v-if="!plan.snapshotAvailable" class="sheet empty-state" role="status">
        <p>
          Полный план заявки недоступен.
          <template v-if="order.lines.length">Доступен сохранённый состав.</template>
        </p>
        <button type="button" class="text-button" :disabled="busy" @click="refreshOrder">
          Обновить план
        </button>
      </section>
      <ForecastOptions
        v-if="plan.snapshotAvailable"
        :plan="plan"
        :quantities="liveQuantities"
        :period="period"
        :demo="!!demo"
        :locked="locked || plan.canEdit === false || order.status === 'confirmed'"
        @select="changeOption"
        @category="filterCategory"
      />
      <div
        v-if="plan.snapshotAvailable || order.lines.length"
        :class="{ workspace: plan.snapshotAvailable }"
      >
        <OrderItems
          ref="items"
          :key="plan.deliveryDate"
          v-model:category="category"
          v-model:period-days="periodDays"
          :plan="plan"
          :pending="plan.snapshotAvailable ? pending : {}"
          :pending-stock="pendingStock"
          :invalid-skus="invalidSkus"
          :recommendations="recommended?.quantities"
          :option-quantities="selected?.quantities"
          :locked="locked || plan.canEdit === false || !selected"
          :demo="!!demo"
          @quantity="setQuantity"
          @stock="setStock"
          @recalculate="recalculateStock"
        />
        <DemandFactors
          v-if="plan.snapshotAvailable"
          :key="order.id"
          :conflict="!!conflict"
          :plan="plan"
          :disabled="locked || plan.canEdit === false || order.status === 'confirmed'"
          :demo="!!demo"
          :error="error"
          :add-factor="demo || plan.canEdit === true ? addFactor : undefined"
        />
      </div>
      <p v-if="storageError" id="storage-error" class="storage-note" role="status">
        Сохранение в браузере недоступно. После подтверждения скачайте заявку в CSV.
      </p>
      <OrderReview
        v-if="review"
        v-model:reasons="reasons"
        :plan="plan"
        :option="selected"
        :previous-draft-version="previousDraftVersion"
        :demo="!!demo"
        :storage-error="storageError"
        :busy="busy"
        :error="error"
        :checking-confirmation="checkingConfirmation"
        @close="closeReview"
        @confirm="confirm"
        @refresh="refreshOrder"
        @download="downloadOrder(plan, isDemoData)"
      />
    </template>

    <OrderModal
      v-if="requested"
      id="change-dialog"
      :title="requested.kind === 'option' ? 'Сменить вариант прогноза?' : 'Открыть другую дату?'"
      @close="requested = null"
    >
      <p>
        {{
          requested.kind === 'option'
            ? 'Ручные правки сбросятся. Будут использованы исходные порции нового варианта.'
            : 'В заявке есть несохранённый ввод.'
        }}
      </p>
      <template #actions>
        <button type="button" class="button" @click="requested = null">Отмена</button>
        <button type="button" class="button" :disabled="busy" @click="applyChange()">
          {{ requested.kind === 'option' ? 'Сменить вариант' : 'Отбросить и открыть' }}
        </button>
        <button
          v-if="requested.kind !== 'option'"
          type="button"
          class="button primary"
          :disabled="locked"
          @click="applyChange(true)"
        >
          Сохранить и открыть
        </button>
      </template>
      <p v-if="error" class="critical" role="alert">{{ error }}</p>
    </OrderModal>
  </main>
</template>
