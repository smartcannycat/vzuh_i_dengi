<script setup lang="ts">
import { computed, useId } from 'vue'
import { dateRange, itemCount, money, number, roundedRubles, signed } from '../format'
import { submissionWindowState, useSubmissionClock } from '../submissionWindows'
import type { ComparisonPeriod, OrderPlan, Quantities } from '../types'
import { workshopName, workshopTotals } from '../workshops'

const props = defineProps<{
  plan: OrderPlan
  quantities: Quantities
  period?: ComparisonPeriod
  locked: boolean
}>()
const emit = defineEmits<{ select: [id: string]; workshop: [id: string | null] }>()
const windowLabelId = useId()
const now = useSubmissionClock(() => props.plan.submissionWindows)

const totals = computed(() =>
  workshopTotals(props.plan.order.lines, props.quantities, props.period),
)
const sum = computed(() => totals.value.reduce((total, [, value]) => total + value.quantity, 0))
const positions = computed(
  () => Object.values(props.quantities).filter((value) => value > 0).length,
)
const submissionLabels = computed(() => {
  const { submissionWindows, timezone, order } = props.plan
  const labels = new Map<string, { text: string; blocked: boolean }>()
  if (!submissionWindows || order.status !== 'draft') return labels
  const format = new Intl.DateTimeFormat('ru-RU', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: timezone,
  })
  for (const [id, value] of totals.value) {
    if (!id || value.quantity <= 0) continue
    const window = Object.hasOwn(submissionWindows, id) ? submissionWindows[id] : null
    const state = submissionWindowState(window, now.value)
    switch (state.kind) {
      case 'open':
        labels.set(id, { text: 'Подать до ' + format.format(state.time), blocked: false })
        break
      case 'upcoming':
        labels.set(id, { text: 'Подача с ' + format.format(state.time), blocked: true })
        break
      case 'closed':
        labels.set(id, { text: 'Подача закрыта', blocked: true })
        break
      case 'unconfigured':
        labels.set(id, { text: 'Окно подачи не настроено', blocked: true })
        break
    }
  }
  return labels
})
const profitTones = computed(() => {
  const amounts = props.plan.options.map(({ metrics }) =>
    metrics.margin === null ? null : roundedRubles(metrics.margin),
  )
  const sorted = amounts
    .filter((amount) => amount !== null)
    .sort((a, b) => (a < b ? -1 : a > b ? 1 : 0))
  const best = sorted.at(-1)
  const worst = sorted[0]
  return amounts.map((amount) => {
    if (amount === null || best === worst) return null
    return amount === best ? 'green' : amount === worst ? 'red' : 'amber'
  })
})
const profitLabels = {
  green: 'Лучший результат среди вариантов',
  amber: 'Промежуточный результат',
  red: 'Худший результат среди вариантов',
}
const reasonText: Record<string, string> = {
  no_popular_dishes: 'Нет данных о ходовых блюдах.',
  no_eligible_option: 'Нет варианта с подтверждённым допустимым риском.',
  missing_financial_data: 'Недостаточно финансовых данных для сравнения.',
}

function changeLabel(value: { quantity: number; base: number | null }) {
  if (value.base === null) return 'Нет базы'
  const difference = value.quantity - value.base
  if (difference === 0) return 'На уровне базы'
  if (Math.abs(difference) < 0.005) return 'Почти на уровне базы'
  return signed(difference, 2) + ' шт.'
}
</script>

<template>
  <div class="sheet overview-panel forecast-overview">
    <section aria-labelledby="forecast-title">
      <div class="block-heading">
        <h2 id="forecast-title">Варианты прогноза</h2>
        <details class="potential-revenue">
          <summary aria-labelledby="potential">
            <span id="potential" role="status">
              Потенциальная выручка · {{ money(plan.order.metrics?.potentialRevenue) }}
            </span>
          </summary>
          <p>Выручка при полном покрытии спроса по выбранному прогнозу.</p>
        </details>
      </div>
      <div v-if="plan.options.length" id="variants" class="forecast-cards">
        <article
          v-for="(option, index) in plan.options"
          :key="option.id"
          class="scenario-card"
          :class="{ current: option.id === plan.order.optionId }"
          :aria-labelledby="'forecast-' + encodeURIComponent(option.id)"
        >
          <header class="scenario-head">
            <h3 :id="'forecast-' + encodeURIComponent(option.id)">
              <button
                type="button"
                class="scenario-choice"
                :aria-pressed="option.id === plan.order.optionId"
                :disabled="locked"
                @click="emit('select', option.id)"
              >
                <span class="radio-dot" aria-hidden="true"></span>{{ option.label }}
              </button>
            </h3>
            <small v-if="option.id === plan.recommendedId" class="scenario-note"
              >Рекомендуется</small
            >
          </header>
          <dl class="scenario-metrics">
            <div v-if="option.metrics.grossProfit !== undefined">
              <dt>Валовая прибыль</dt>
              <dd>
                {{
                  option.metrics.profitEstimated && option.metrics.grossProfit !== null ? '≈ ' : ''
                }}{{ money(option.metrics.grossProfit) }}
              </dd>
            </div>
            <div class="scenario-profit">
              <dt>Финансовый результат</dt>
              <dd>
                {{ money(option.metrics.margin) }}
                <span
                  v-if="profitTones[index]"
                  class="traffic-light"
                  :class="'traffic-light--' + profitTones[index]"
                  role="img"
                  :aria-label="profitLabels[profitTones[index]]"
                ></span>
              </dd>
            </div>
            <div>
              <dt>Недополученная выручка</dt>
              <dd>{{ money(option.metrics.lostRevenue) }}</dd>
            </div>
            <div>
              <dt>Списания</dt>
              <dd>{{ money(option.metrics.wasteCost) }}</dd>
            </div>
          </dl>
        </article>
      </div>
      <p v-if="!plan.options.length" class="report-note">Варианты прогноза недоступны.</p>
      <p v-else-if="plan.recommendedId === null" class="report-note">
        Рекомендации нет.
        {{
          plan.recommendationReason && Object.hasOwn(reasonText, plan.recommendationReason)
            ? reasonText[plan.recommendationReason]
            : ''
        }}
      </p>
    </section>
    <section class="forecast-order" aria-labelledby="workshop-title">
      <h2 id="workshop-title">К заказу по цехам</h2>
      <div class="workshop-total">
        <strong id="workshop-total">{{ number(sum) }} шт.</strong
        ><span id="positions">{{ itemCount(positions) }}</span>
      </div>
      <ul id="workshop-totals" class="workshop-totals">
        <li v-for="[id, value] in totals" :key="id ?? ''">
          <button
            class="workshop-total-row"
            type="button"
            :aria-describedby="
              id && submissionLabels.has(id)
                ? windowLabelId + '-' + encodeURIComponent(id)
                : undefined
            "
            @click="emit('workshop', id)"
          >
            <span>
              {{ workshopName(plan.workshops, id) }}
              <small
                v-if="id && !plan.deliveryTime && plan.deliveryTimesByWorkshop[id]"
                class="workshop-time"
              >
                к {{ plan.deliveryTimesByWorkshop[id] }}
              </small>
            </span>
            <strong>{{ number(value.quantity) }} шт.</strong>
            <small>{{ changeLabel(value) }}</small>
          </button>
          <small
            v-if="id && submissionLabels.has(id)"
            :id="windowLabelId + '-' + encodeURIComponent(id)"
            class="submission-label"
            :class="{ critical: submissionLabels.get(id)?.blocked }"
            >{{ submissionLabels.get(id)?.text }}</small
          >
        </li>
      </ul>
      <p v-if="period" id="workshop-basis" class="report-note">
        К базовому заказу · {{ dateRange(period.start, period.end) }}
      </p>
    </section>
  </div>
</template>

<style scoped>
.potential-revenue {
  color: var(--muted);
  font-size: 13px;
}
.potential-revenue summary {
  cursor: pointer;
}
.potential-revenue p {
  max-width: 36ch;
  margin-top: 4px;
}
.workshop-time {
  display: block;
  text-align: left;
}
.submission-label {
  display: block;
  color: var(--muted);
  font-size: 12px;
}
.submission-label.critical {
  color: var(--critical);
}
</style>
