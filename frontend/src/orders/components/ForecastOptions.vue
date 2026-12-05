<script setup lang="ts">
import { computed } from 'vue'
import {
  dateRange,
  deviationForDisplay,
  itemCount,
  money,
  number,
  roundedRubles,
  signed,
} from '../format'
import { demoCategories, orderCategory } from '../categories'
import type { ComparisonPeriod, OrderPlan, Quantities } from '../types'

const props = defineProps<{
  plan: OrderPlan
  quantities: Quantities
  period?: ComparisonPeriod
  locked: boolean
  demo: boolean
}>()
const emit = defineEmits<{ select: [id: string]; category: [category: string] }>()

const totals = computed(() => {
  const values = new Map<string, { quantity: number; base: number | null }>()
  for (const line of props.plan.order.lines) {
    const name = orderCategory(line, props.demo)
    const base = props.period?.orderQuantities[line.sku] ?? null
    const subtotal = values.get(name) ?? { quantity: 0, base: 0 }
    const quantity = Object.hasOwn(props.quantities, line.sku) ? props.quantities[line.sku] : 0
    values.set(name, {
      quantity: subtotal.quantity + quantity,
      base: base === null || subtotal.base === null ? null : subtotal.base + base,
    })
  }
  if (!props.demo) return [...values]
  const order = new Set([...demoCategories, ...values.keys()])
  return [...order].flatMap((category) => {
    const value = values.get(category)
    return value ? [[category, value] as const] : []
  })
})
const sum = computed(() => totals.value.reduce((total, [, value]) => total + value.quantity, 0))
const positions = computed(
  () => Object.values(props.quantities).filter((value) => value > 0).length,
)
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
  unknown_popular_risk: 'Не удалось оценить риск дефицита для ходовых блюд.',
  missing_financial_data: 'Недостаточно финансовых данных для сравнения.',
}

function changeLabel(value: { quantity: number; base: number | null }) {
  if (value.base === null) return 'Нет базы'
  return value.quantity === value.base
    ? 'На уровне базы'
    : signed(deviationForDisplay(value.quantity, value.base), 2) + ' шт.'
}
</script>

<template>
  <div class="sheet overview-panel forecast-overview">
    <section aria-labelledby="forecast-title">
      <div class="block-heading">
        <h2 id="forecast-title">Варианты прогноза</h2>
        <span
          id="potential"
          role="status"
          title="Выручка при полном покрытии спроса по выбранному прогнозу"
        >
          Потенциальная выручка · {{ money(plan.order.metrics?.potentialRevenue) }}
        </span>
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
          <details
            v-if="option.risk && Object.keys(option.risk.shortages).length"
            class="scenario-note"
          >
            <summary>
              Риск дефицита · порог {{ option.risk.limit }} из {{ option.risk.scenarios }}
            </summary>
            <ul>
              <li
                v-for="(count, sku) in option.risk.shortages"
                :key="sku"
                :class="{ critical: count !== null && count > option.risk.limit }"
              >
                {{ plan.order.lines.find((line) => line.sku === sku)?.name ?? sku }} ·
                {{ count === null ? 'Риск неизвестен' : `${count} из ${option.risk.scenarios}` }}
              </li>
            </ul>
          </details>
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
    <section class="forecast-order" aria-labelledby="category-title">
      <h2 id="category-title">К заказу по категориям</h2>
      <div class="category-total">
        <strong id="category-total">{{ number(sum) }} шт.</strong
        ><span id="positions">{{ itemCount(positions) }}</span>
      </div>
      <ul id="category-totals" class="category-totals">
        <li v-for="[category, value] in totals" :key="category">
          <component
            :is="demo && category === 'Напитки' ? 'div' : 'button'"
            class="category-total-row"
            :type="demo && category === 'Напитки' ? undefined : 'button'"
            @click="category !== 'Напитки' || !demo ? emit('category', category) : undefined"
          >
            <span>{{ category }}</span><strong>{{ number(value.quantity) }} шт.</strong
            ><small>{{ changeLabel(value) }}</small>
          </component>
        </li>
      </ul>
      <p v-if="period" id="category-basis" class="report-note">
        К базовому заказу · {{ dateRange(period.start, period.end) }}
      </p>
    </section>
  </div>
</template>
