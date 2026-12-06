<script setup lang="ts">
import { computed } from 'vue'
import { itemCount, money, number } from '../format'
import { summarizeWarnings } from '../reviewWarnings'
import { reasonLabels, type ConfirmReasons, type OrderSnapshot } from '../types'
import AppIcon from '../../ui/AppIcon.vue'

const props = defineProps<{
  order: OrderSnapshot
  recommendationReason: string | null
  busy: boolean
  checkingConfirmation: boolean
}>()
const reasons = defineModel<ConfirmReasons>('reasons', { required: true })
const warnings = computed(() =>
  summarizeWarnings(props.order.warnings, props.order.previousWarnings, props.order.lines),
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
</script>

<template>
  <section v-if="order.metrics" class="supply-review-section">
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
  <section v-if="warnings.length" class="supply-review-section">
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
            <AppIcon name="chevron-down" :size="14" />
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
  <p
    v-if="
      !order.previousMetrics && recommendationReason !== 'unknown_popular_risk' && order.explanation
    "
    class="muted"
  >
    {{ order.explanation }}
  </p>
  <label v-for="kind in order.reasonKinds" :key="kind" class="review-reason">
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
</template>
