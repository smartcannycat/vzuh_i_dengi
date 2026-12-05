<script setup lang="ts">
import { computed } from 'vue'
import { date, itemCount, money, number } from '../format'
import { summarizeWarnings } from '../reviewWarnings'
import { reasonLabels, type OrderOption, type OrderPlan, type ReasonKind } from '../types'
import OrderModal from './OrderModal.vue'
import OrderIcon from './OrderIcon.vue'
import ReconciliationReport from '../../analytics/components/ReconciliationReport.vue'

const props = defineProps<{
  plan: OrderPlan
  option?: OrderOption
  previousDraftVersion: number | null
  busy: boolean
  error: string
  checkingConfirmation: boolean
  canViewAnalytics: boolean
}>()
const reasons = defineModel<Partial<Record<ReasonKind, string>>>('reasons', { required: true })
const emit = defineEmits<{ close: []; confirm: []; refresh: []; download: [] }>()

const order = computed(() => props.plan.order)
const confirmed = computed(() => order.value.status === 'confirmed')
const warnings = computed(() =>
  summarizeWarnings(order.value.warnings, order.value.previousWarnings, order.value.lines),
)
const lines = computed(() =>
  order.value.lines.filter(
    ({ sku }) => Object.hasOwn(order.value.quantities, sku) && order.value.quantities[sku] > 0,
  ),
)
const total = computed(() =>
  lines.value.reduce((sum, { sku }) => sum + order.value.quantities[sku], 0),
)
const changes = computed(() =>
  order.value.lines.filter(({ sku }) => Object.hasOwn(order.value.manualQuantities, sku)),
)
const groups = computed(() => {
  const values = new Map<string | null, typeof lines.value>()
  for (const line of lines.value) {
    const group = values.get(line.workshopId) ?? []
    group.push(line)
    values.set(line.workshopId, group)
  }
  return [...values].map(([id, items]) => ({
    id,
    items,
    total: items.reduce((sum, { sku }) => sum + order.value.quantities[sku], 0),
  }))
})
const incompleteReason = computed(() =>
  order.value.reasonKinds.some((kind) => !reasons.value[kind]?.trim()),
)
const unknownRiskReason = computed({
  get: () => reasons.value.risk_unknown ?? '',
  set: (reason) => {
    reasons.value.risk_unknown = reason
  },
})
const unknownRiskReasons = [
  'Проверили остатки вручную',
  'Заказываем к акции или событию',
  'У блюда пока нет истории наличия',
]
const statusText: Record<string, string> = {
  queued: 'В очереди',
  sending: 'Отправляется',
  registered: 'Зарегистрирована',
  failed: 'Ошибка отправки',
  unknown: 'Результат неизвестен',
}
function documentHref(reference: string | null) {
  if (reference === null || !/^(https?:\/\/|\/(?![\\/]))/i.test(reference)) return null
  return reference
}
const statusLabel = (value: string) =>
  Object.hasOwn(statusText, value) ? statusText[value] : value
const workshopName = (id: string | null) =>
  id ? (Object.hasOwn(props.plan.workshops, id) ? props.plan.workshops[id] : id) : 'Цех неизвестен'
const optionQuantity = (sku: string) =>
  props.option && Object.hasOwn(props.option.quantities, sku) ? props.option.quantities[sku] : null
const context = computed(
  () =>
    props.plan.branchName +
    ' · ' +
    date(props.plan.deliveryDate) +
    (props.plan.deliveryTime ? ' к ' + props.plan.deliveryTime : ''),
)
</script>

<template>
  <OrderModal
    id="order-dialog"
    :title="confirmed ? 'Заявка подтверждена' : 'Проверка заявки'"
    :subtitle="context"
    :busy="busy"
    @close="emit('close')"
  >
    <p v-if="confirmed && previousDraftVersion !== null" class="supply-delivery-note" role="status">
      Вы проверяли версию {{ previousDraftVersion }}. Подтверждена другая версия —
      {{ order.version }}.
    </p>
    <dl v-if="plan.snapshotAvailable || order.lines.length" class="supply-review-totals">
      <div>
        <dt>К поставке</dt>
        <dd>{{ number(total) }} <small>шт.</small></dd>
      </div>
      <div>
        <dt>Позиций</dt>
        <dd>{{ number(lines.length) }}</dd>
      </div>
      <div>
        <dt>Вариант прогноза</dt>
        <dd>{{ option?.label ?? order.optionId ?? 'Нет данных' }}</dd>
      </div>
    </dl>
    <p v-if="!plan.snapshotAvailable" class="muted">Для CSV нужен полный план заявки.</p>
    <section v-if="groups.length" class="supply-review-section">
      <h3>По отправителям</h3>
      <details v-for="group in groups" :key="group.id ?? ''" class="supply-shipment">
        <summary>
          <span>{{ workshopName(group.id) }}</span>
          <span>{{ number(group.total) }} шт. <OrderIcon name="chevron-down" :size="14" /></span>
        </summary>
        <ul class="supply-review-lines">
          <li v-for="line in group.items" :key="line.sku">
            <span>{{ line.name }}</span><span>{{ number(order.quantities[line.sku]) }} шт.</span>
          </li>
        </ul>
      </details>
    </section>
    <section v-if="changes.length" class="supply-review-section">
      <h3>Ручные изменения</h3>
      <p v-if="option" class="muted">Исходные порции выбранного варианта → к заказу</p>
      <ul class="supply-review-lines">
        <li v-for="line in changes" :key="line.sku">
          <span>{{ line.name }}</span>
          <span>
            <template v-if="option">{{ number(optionQuantity(line.sku)) }} → </template>
            {{ number(order.manualQuantities[line.sku]) }} шт.
          </span>
        </li>
      </ul>
    </section>
    <section v-if="!confirmed && order.metrics" class="supply-review-section">
      <h3>Оценка заказа</h3>
      <dl class="supply-review-lines review-evaluation">
        <div>
          <dt>Финансовый результат</dt>
          <dd>
            <template v-if="order.previousMetrics"
              >{{ money(order.previousMetrics.margin, 2) }} →
            </template>
            {{ money(order.metrics.margin, 2) }}
          </dd>
        </div>
        <div>
          <dt>Выручка</dt>
          <dd>
            <template v-if="order.previousMetrics"
              >{{ money(order.previousMetrics.revenue, 2) }} →
            </template>
            {{ money(order.metrics.revenue, 2) }}
          </dd>
        </div>
        <div>
          <dt>Стоимость списаний</dt>
          <dd>
            <template v-if="order.previousMetrics"
              >{{ money(order.previousMetrics.wasteCost, 2) }} →
            </template>
            {{ money(order.metrics.wasteCost, 2) }}
          </dd>
        </div>
      </dl>
    </section>
    <section v-if="!confirmed && warnings.length" class="supply-review-section">
      <h3>Предупреждения</h3>
      <p v-if="order.previousWarnings !== null" class="muted">До правки → сейчас</p>
      <template v-for="warning in warnings" :key="warning.label">
        <details v-if="warning.items.length" class="supply-shipment">
          <summary>
            <span>{{ warning.label }}</span>
            <span>
              <span>
                <template v-if="order.previousWarnings !== null"
                  >{{ number(warning.before) }} →
                </template>
                {{ warning.bySku ? itemCount(warning.current) : number(warning.current) }}
              </span>
              <OrderIcon name="chevron-down" :size="14" />
            </span>
          </summary>
          <ul class="supply-review-lines">
            <li v-for="item in warning.items" :key="item.key">
              <span>{{ item.label }}</span>
              <span class="muted">
                <template v-if="order.previousWarnings !== null">
                  {{ item.current ? (item.before ? 'Остаётся' : 'Появилось') : 'Снято' }}
                </template>
              </span>
            </li>
          </ul>
        </details>
        <p v-else>
          {{ warning.label }}
          <template v-if="!warning.current"> · Снято</template>
        </p>
      </template>
    </section>
    <section v-if="confirmed" class="supply-review-section">
      <h3>Статусы отправки</h3>
      <ul v-if="order.submissions.length" class="supply-review-lines">
        <li v-for="submission in order.submissions" :key="submission.id">
          <span>{{ workshopName(submission.workshopId) }}</span>
          <span
            :class="{ critical: submission.status === 'failed' || submission.status === 'unknown' }"
          >
            {{ statusLabel(submission.status) }}
            <template v-if="documentHref(submission.documentRef)">
              ·
              <a
                :href="documentHref(submission.documentRef)!"
                target="_blank"
                rel="noopener noreferrer"
                >{{ submission.documentNumber || 'Открыть документ' }}</a
              >
            </template>
            <template v-else-if="submission.documentNumber || submission.documentRef">
              · {{ submission.documentNumber || submission.documentRef }}
            </template>
            <template v-if="submission.errorCode"> · {{ submission.errorCode }}</template>
          </span>
        </li>
      </ul>
      <p v-else class="muted">Нет данных об отправке.</p>
    </section>
    <ReconciliationReport
      v-if="confirmed && canViewAnalytics"
      :key="`${order.id}/${order.version}`"
      :branch-id="plan.branchId"
      :order="order"
      :workshops="plan.workshops"
    />
    <p
      v-if="
        !confirmed &&
        !order.previousMetrics &&
        plan.recommendationReason !== 'unknown_popular_risk' &&
        order.explanation
      "
      class="muted"
    >
      {{ order.explanation }}
    </p>
    <label v-for="kind in !confirmed ? order.reasonKinds : []" :key="kind" class="review-reason">
      {{ reasonLabels[kind] }}
      <select
        v-if="kind === 'risk_unknown'"
        v-model="unknownRiskReason"
        :disabled="busy || checkingConfirmation"
        required
      >
        <option value="" disabled>Выберите причину</option>
        <option v-for="reason in unknownRiskReasons" :key="reason" :value="reason">
          {{ reason }}
        </option>
      </select>
      <textarea
        v-else
        v-model="reasons[kind]"
        rows="2"
        maxlength="2000"
        :disabled="busy || checkingConfirmation"
        required
      />
    </label>
    <p v-if="checkingConfirmation" class="supply-delivery-note critical" role="status">
      Ответ о подтверждении не получен. Проверьте статус заявки.
    </p>
    <p v-if="error" class="supply-delivery-note critical" role="alert">{{ error }}</p>
    <template #actions>
      <template v-if="confirmed">
        <button type="button" class="button" :disabled="busy" @click="emit('refresh')">
          Обновить статусы
        </button>
        <button
          type="button"
          class="button primary"
          :disabled="busy || !plan.snapshotAvailable"
          @click="emit('download')"
        >
          <OrderIcon name="download" /> Скачать CSV
        </button>
      </template>
      <button
        v-else-if="checkingConfirmation"
        type="button"
        class="button primary"
        :disabled="busy"
        @click="emit('refresh')"
      >
        Проверить статус
      </button>
      <template v-else>
        <p v-if="total === 0" id="supply-blocked" class="supply-blocked critical">
          В заявке 0 шт. Укажите количество хотя бы для одной позиции.
        </p>
        <button
          type="button"
          class="button primary"
          :aria-describedby="total === 0 ? 'supply-blocked' : undefined"
          :disabled="busy || total === 0 || incompleteReason"
          @click="emit('confirm')"
        >
          {{ busy ? 'Подтверждаем…' : 'Подтвердить заявку' }}
        </button>
      </template>
    </template>
  </OrderModal>
</template>
