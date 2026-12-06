<script setup lang="ts">
import { storeToRefs } from 'pinia'
import {
  computed,
  nextTick,
  onActivated,
  onDeactivated,
  onMounted,
  ref,
  useTemplateRef,
  watch,
} from 'vue'
import type { login, SessionInfo } from '../api/session'
import { createHttpOrders } from './httpOrders'
import { downloadOrder } from './exportOrder'
import { useSafeOrderStore } from './orderStore'
import { useSupplyOrder } from './useSupplyOrder'
import { useOrderStatusPolling } from './useOrderStatusPolling'
import ForecastOptions from './components/ForecastOptions.vue'
import OrderItems from './components/OrderItems.vue'
import OrderDates from './components/OrderDates.vue'
import OrderReview from './components/OrderReview.vue'
import AppDialog from '../ui/AppDialog.vue'
import AppIcon from '../ui/AppIcon.vue'
import ManagerLogin from './components/ManagerLogin.vue'

const props = defineProps<{
  branchId: string
  orderId?: string
  readOnly?: boolean
  authenticate: typeof login
  username?: string | null
  signingOut?: boolean
}>()
const emit = defineEmits<{
  context: [branchId: string, orderId: string]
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
  invalidStockSkus,
  liveQuantities,
  conflict,
  error,
  notice,
  busy,
  locked,
  checked,
  reasons,
  review,
  checkingConfirmation,
  load,
  setQuantity,
  setStock,
  recalculateStock,
  saveBeforeNavigation,
  discardConflict,
  keepChanges,
  switchOption,
  openReview,
  confirm,
  refreshOrder,
  pollStatuses,
} = useSupplyOrder(api, props.branchId, props.orderId, props.readOnly)

const canEdit = computed(() => !props.readOnly && plan.value?.canEdit !== false)
const { periodDays } = storeToRefs(useSafeOrderStore())
const requested = ref<{ kind: 'option' | 'order'; value: string } | null>(null)
const active = ref(false)
let deferredDate: string | undefined
const period = computed(() =>
  plan.value?.comparisonPeriods.find(({ days }) => days === periodDays.value),
)
const items = useTemplateRef('items')
const reviewButton = useTemplateRef('reviewButton')
const conflictTitle = useTemplateRef('conflictTitle')

async function tryOpenReview() {
  await openReview()
  if (invalidSkus.value.length) await items.value?.focusInvalid(invalidSkus.value[0])
  else if (invalidStockSkus.value.length) {
    await items.value?.focusInvalid(invalidStockSkus.value[0], 'stock')
  }
}

function closeReview() {
  review.value = false
  void nextTick(() => reviewButton.value?.focus())
}

onMounted(() => void load())
onActivated(() => {
  active.value = true
  if (!props.orderId && plan.value && !accessIssue.value) {
    emit('context', plan.value.branchId, plan.value.order.id)
  }
})
onDeactivated(() => {
  active.value = false
})

function restoreSession(session: SessionInfo) {
  if (session.username === props.username) void restoreAccess()
}

watch(plan, (next, previous) => {
  if (!next) return
  if (active.value && (!previous || next.order.id !== previous.order.id)) {
    emit('context', next.branchId, next.order.id)
  }
  if (next.order.status === 'confirmed' && previous?.order.status === 'draft') emit('confirmed')
})

useOrderStatusPolling(
  () =>
    active.value &&
    !accessIssue.value &&
    order.value?.status === 'confirmed' &&
    order.value.submissions.some(
      ({ status }) => status === 'queued' || status === 'sending' || status === 'unknown',
    ),
  pollStatuses,
)

watch(
  conflict,
  async (current) => {
    if (!current) return
    if (requested.value?.kind === 'order') {
      deferredDate = requested.value.value
      requested.value = null
      await nextTick()
    }
    conflictTitle.value?.focus()
  },
  { flush: 'post' },
)

watch(plan, (next) => {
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

function changeOrder(id: string) {
  if (order.value?.id === id) return
  if (conflict.value) {
    deferredDate = id
    return
  }
  if (hasPending.value) requested.value = { kind: 'order', value: id }
  else void load(id)
}

watch(
  () => props.orderId,
  (id) => {
    if (id && order.value) changeOrder(id)
  },
)

function cancelChange() {
  requested.value = null
  if (plan.value) emit('context', plan.value.branchId, plan.value.order.id)
}

async function applyChange(save = false) {
  const change = requested.value
  if (!change || busy.value) return
  if (save && !(await saveBeforeNavigation())) return
  if (requested.value !== change) return
  requested.value = null
  if (change.kind === 'option') void switchOption(change.value)
  else void load(change.value)
}

function resolveChange(resolve: () => void) {
  resolve()
  if (!conflict.value && deferredDate) {
    requested.value = { kind: 'order', value: deferredDate }
    deferredDate = undefined
  }
}
</script>

<template>
  <main id="order" class="frame" tabindex="-1">
    <header class="page-head">
      <div>
        <div class="heading-line">
          <h1>Заявка на поставку</h1>
          <span
            v-if="order && !accessIssue"
            id="status"
            class="status badge-pill"
            :class="order.status === 'confirmed' ? 'badge-pill--resolved' : 'badge-pill--neutral'"
            >{{ order.status === 'confirmed' ? 'Подтверждена' : 'Черновик' }}</span
          >
          <span
            v-if="order && !accessIssue && plan?.snapshotAvailable && hasPending && !conflict"
            class="badge-pill badge-pill--warning"
          >
            Есть несохранённые правки
          </span>
        </div>
        <div v-if="plan && !accessIssue" class="order-context">
          <span class="point context-chip context-chip--static"
            ><span data-icon="store"><AppIcon name="store" :size="14" /></span
            ><span id="point">{{ plan.branchName }}</span></span
          >
          <OrderDates
            v-if="api.getOrderDates"
            :key="plan.branchId"
            :branch-id="plan.branchId"
            :order-id="plan.order.id"
            :delivery-date="plan.deliveryDate"
            :delivery-time="plan.deliveryTime"
            :read="api.getOrderDates"
            :disabled="locked"
            @select="changeOrder"
          />
        </div>
      </div>
      <div v-if="order && !accessIssue && !plan?.snapshotAvailable" class="overview-actions">
        <button
          v-if="!readOnly || order.status === 'confirmed'"
          id="review"
          ref="reviewButton"
          type="button"
          class="button primary"
          :disabled="locked || (order.status === 'draft' && (!plan?.snapshotAvailable || !canEdit))"
          @click="tryOpenReview"
        >
          <AppIcon name="check" :size="15" />
          {{
            busy
              ? 'Подождите…'
              : order.status === 'confirmed'
                ? 'Открыть итог'
                : 'Подтвердить заявку'
          }}
        </button>
        <p v-if="error && !review" id="feedback" class="feedback critical" role="alert">
          {{ error }}
        </p>
        <p v-else-if="notice" id="feedback" class="feedback resolved" role="status">
          {{ notice }}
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
        <div class="empty-actions">
          <button type="button" class="button secondary" @click="load()">Обновить</button>
          <OrderDates
            v-if="branchId && api.getOrderDates"
            :branch-id="branchId"
            :read="api.getOrderDates"
            :disabled="locked"
            @select="changeOrder"
          />
        </div>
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
        <div class="state-actions">
          <button
            v-if="conflict.pendingCheck"
            type="button"
            class="button primary"
            :disabled="busy"
            @click="refreshOrder"
          >
            Загрузить версию
          </button>
          <button
            v-if="conflict.compatible"
            type="button"
            class="button primary"
            :disabled="busy"
            @click="resolveChange(keepChanges)"
          >
            {{ hasPending ? 'Оставить мой ввод' : 'Продолжить проверку' }}
          </button>
          <button
            v-if="!conflict.pendingCheck"
            type="button"
            class="button secondary"
            :disabled="busy"
            @click="resolveChange(discardConflict)"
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
        <button type="button" class="button secondary" :disabled="busy" @click="refreshOrder">
          Проверить статус
        </button>
      </div>
      <section v-if="!plan.snapshotAvailable" class="sheet empty-state" role="status">
        <p>
          Полный план заявки недоступен.
          <template v-if="order.lines.length">Доступен сохранённый состав.</template>
        </p>
        <button type="button" class="button secondary" :disabled="busy" @click="refreshOrder">
          Обновить план
        </button>
      </section>
      <ForecastOptions
        v-if="plan.snapshotAvailable"
        :plan="plan"
        :quantities="liveQuantities"
        :period="period"
        :locked="locked || !canEdit || order.status === 'confirmed'"
        @select="changeOption"
        @workshop="items?.filterWorkshop($event)"
      >
        <template #action>
          <button
            v-if="!readOnly || order.status === 'confirmed'"
            id="review"
            ref="reviewButton"
            type="button"
            class="button primary forecast-cta"
            :disabled="locked || (order.status === 'draft' && !canEdit)"
            @click="tryOpenReview"
          >
            <AppIcon :name="order.status === 'confirmed' ? 'arrow-right' : 'check'" :size="15" />
            <span>{{
              busy
                ? 'Подождите…'
                : order.status === 'confirmed'
                  ? 'Открыть итог'
                  : 'Подтвердить заявку'
            }}</span>
          </button>
          <p v-if="error && !review" id="feedback" class="feedback critical" role="alert">
            {{ error }}
          </p>
          <p v-else-if="notice" id="feedback" class="feedback resolved" role="status">
            {{ notice }}
          </p>
        </template>
      </ForecastOptions>
      <OrderItems
        v-if="plan.snapshotAvailable || order.lines.length"
        ref="items"
        :key="plan.deliveryDate"
        v-model:period-days="periodDays"
        :plan="plan"
        :pending="plan.snapshotAvailable ? pending : {}"
        :pending-stock="pendingStock"
        :invalid-skus="invalidSkus"
        :invalid-stock-skus="invalidStockSkus"
        :recommendations="recommended?.quantities"
        :option-quantities="selected?.quantities"
        :locked="locked || !canEdit || !selected"
        @quantity="setQuantity"
        @stock="setStock"
        @recalculate="recalculateStock"
      />
      <OrderReview
        v-if="review"
        v-model:reasons="reasons"
        :plan="plan"
        :option="selected"
        :previous-draft-version="previousDraftVersion"
        :busy="busy"
        :error="error"
        :checking-confirmation="checkingConfirmation"
        @close="closeReview"
        @confirm="confirm"
        @refresh="refreshOrder"
        @download="downloadOrder(plan)"
      />
    </template>

    <AppDialog
      v-if="requested"
      id="change-dialog"
      :title="requested.kind === 'option' ? 'Сменить вариант прогноза?' : 'Открыть другую дату?'"
      :busy="busy"
      @close="cancelChange"
    >
      <p v-if="requested.kind === 'option' || hasPending">
        {{
          requested.kind === 'option'
            ? 'Ручные правки сбросятся. Будут использованы исходные порции нового варианта.'
            : 'В заявке есть несохранённый ввод.'
        }}
      </p>
      <template #actions>
        <button type="button" class="button secondary" :disabled="busy" @click="cancelChange">
          Отмена
        </button>
        <button type="button" class="button" :disabled="locked" @click="applyChange()">
          {{
            requested.kind === 'option'
              ? 'Сменить вариант'
              : hasPending
                ? 'Отбросить и открыть'
                : 'Открыть'
          }}
        </button>
        <button
          v-if="requested.kind === 'order' && hasPending"
          type="button"
          class="button primary"
          :disabled="locked"
          @click="applyChange(true)"
        >
          Сохранить и открыть
        </button>
      </template>
      <p v-if="error" class="critical" role="alert">{{ error }}</p>
    </AppDialog>
  </main>
</template>
