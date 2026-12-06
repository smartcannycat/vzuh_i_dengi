<script setup lang="ts">
import { computed } from 'vue'
import { date, number } from '../format'
import type { ConfirmReasons, OrderOption, OrderPlan } from '../types'
import { workshopName } from '../workshops'
import OrderDraftReview from './OrderDraftReview.vue'
import OrderSubmissionStatus from './OrderSubmissionStatus.vue'
import AppDialog from '../../ui/AppDialog.vue'
import AppIcon from '../../ui/AppIcon.vue'
import ReconciliationReport from '../../analytics/components/ReconciliationReport.vue'

const props = defineProps<{
  plan: OrderPlan
  option?: OrderOption
  previousDraftVersion: number | null
  busy: boolean
  error: string
  checkingConfirmation: boolean
}>()
const reasons = defineModel<ConfirmReasons>('reasons', { required: true })
const emit = defineEmits<{ close: []; confirm: []; refresh: []; download: [] }>()

const order = computed(() => props.plan.order)
const confirmed = computed(() => order.value.status === 'confirmed')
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
const blockedMessage = computed(() => {
  if (total.value === 0) return 'В заявке 0 шт. Укажите количество хотя бы для одной позиции.'
  if (order.value.reasonKinds.includes('risk_above_threshold'))
    return 'Увеличьте количество для позиций с риском нехватки или выберите другой вариант.'
  return ''
})
const incompleteReason = computed(
  () => order.value.reasonKinds.includes('risk_unknown') && !reasons.value.risk_unknown?.trim(),
)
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
  <AppDialog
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
          <span>{{ workshopName(plan.workshops, group.id) }}</span>
          <span>{{ number(group.total) }} шт. <AppIcon name="chevron-down" :size="14" /></span>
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
    <template v-if="confirmed">
      <OrderSubmissionStatus :submissions="order.submissions" :workshops="plan.workshops" />
      <ReconciliationReport
        :key="`${order.id}/${order.version}`"
        :branch-id="plan.branchId"
        :order="order"
        :workshops="plan.workshops"
      />
    </template>
    <OrderDraftReview
      v-else
      v-model:reasons="reasons"
      :order="order"
      :recommendation-reason="plan.recommendationReason"
      :busy="busy"
      :checking-confirmation="checkingConfirmation"
    />
    <p v-if="error" class="supply-delivery-note critical" role="alert">{{ error }}</p>
    <template #actions>
      <template v-if="confirmed">
        <button type="button" class="button" :disabled="busy" @click="emit('refresh')">
          <AppIcon name="refresh" :size="14" />
          Обновить статусы
        </button>
        <button
          type="button"
          class="button primary"
          :disabled="busy || !plan.snapshotAvailable"
          @click="emit('download')"
        >
          <AppIcon name="download" :size="14" /> Скачать CSV
        </button>
      </template>
      <button
        v-else-if="checkingConfirmation"
        type="button"
        class="button primary"
        :disabled="busy"
        @click="emit('refresh')"
      >
        <AppIcon name="refresh" :size="14" />
        Проверить статус
      </button>
      <template v-else>
        <p v-if="blockedMessage" id="supply-blocked" class="supply-blocked critical">
          {{ blockedMessage }}
        </p>
        <button
          type="button"
          class="button primary"
          :aria-describedby="blockedMessage ? 'supply-blocked' : undefined"
          :disabled="busy || !!blockedMessage || incompleteReason"
          @click="emit('confirm')"
        >
          <AppIcon name="check" :size="15" />
          {{ busy ? 'Подтверждаем…' : 'Подтвердить заявку' }}
        </button>
      </template>
    </template>
  </AppDialog>
</template>
