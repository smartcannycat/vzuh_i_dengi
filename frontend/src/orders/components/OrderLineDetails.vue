<script setup lang="ts">
import { computed } from 'vue'
import { number, signed } from '../format'
import type { DemandFactor, OrderLine } from '../types'

const props = defineProps<{
  line: OrderLine
  stock?: string | null
  workshop?: string
  optionQuantity: number | null
  factors: DemandFactor[] | null
  editable: boolean
  locked: boolean
  invalidStock: boolean
}>()
const emit = defineEmits<{
  stock: [value: string | null]
  quantity: [value: string]
  recalculate: []
}>()

const rawStock = computed(() =>
  props.stock === undefined
    ? String(props.line.stockOverride ?? props.line.availableStock ?? '')
    : (props.stock ?? ''),
)

function factorImpact(value: number | null) {
  return value === null ? 'Нет оценки' : signed(value, 2) + ' шт.'
}

function estimatedUnits(value: number | null) {
  if (value === null) return 'Нет данных'
  if (value > 0 && value < 0.1) return '< 0,1 шт.'
  return number(value, 1) + ' шт.'
}
</script>

<template>
  <div class="detail-box">
    <h3>Расчёт позиции</h3>
    <p>
      Годный остаток к поставке —
      {{ line.availableStock === null ? 'нет данных' : number(line.availableStock) + ' шт.' }}
    </p>
    <form
      v-if="line.canEditStock && editable"
      class="factor-form"
      @submit.prevent="emit('recalculate')"
    >
      <label
        >Уточнить остаток, шт.
        <input
          type="number"
          min="0"
          step="1"
          inputmode="numeric"
          required
          :disabled="locked"
          :value="rawStock"
          :id="'stock-' + encodeURIComponent(line.sku)"
          :aria-invalid="invalidStock"
          :aria-describedby="
            invalidStock ? 'stock-error-' + encodeURIComponent(line.sku) : undefined
          "
          @input="emit('stock', ($event.target as HTMLInputElement).value)"
        />
      </label>
      <p
        v-if="invalidStock"
        :id="'stock-error-' + encodeURIComponent(line.sku)"
        class="critical factor-wide"
      >
        Введите целое число от 0.
      </p>
      <button type="submit" class="button" :disabled="locked || stock === undefined">
        Пересчитать
      </button>
      <button
        v-if="line.stockOverride != null || stock !== undefined"
        type="button"
        class="text-button"
        :disabled="locked"
        @click="
          emit('stock', null);
          emit('recalculate')
        "
      >
        Сбросить уточнение
      </button>
    </form>
    <dl class="detail-grid">
      <div>
        <dt>Срок годности</dt>
        <dd>
          {{ line.shelfHours === null ? 'Нет данных' : number(line.shelfHours) + ' ч' }}
        </dd>
      </div>
      <div>
        <dt>Спрос по прогнозу</dt>
        <dd>
          {{ line.demand === null ? 'Нет данных' : number(line.demand, 1) + ' шт./день' }}
        </dd>
      </div>
      <div>
        <dt>Дефицит, прогноз</dt>
        <dd>{{ estimatedUnits(line.expectedShortage) }}</dd>
      </div>
      <div>
        <dt>Списание, прогноз</dt>
        <dd>{{ estimatedUnits(line.expectedWaste) }}</dd>
      </div>
    </dl>
    <p v-if="line.explanation" class="muted">{{ line.explanation }}</p>
    <ul
      v-if="
        factors?.some((factor) => factor.impactBySku && Object.hasOwn(factor.impactBySku, line.sku))
      "
      class="muted"
      aria-label="Вклад факторов в спрос"
    >
      <template v-for="factor in factors" :key="factor.id">
        <li v-if="factor.impactBySku && Object.hasOwn(factor.impactBySku, line.sku)">
          {{ factor.name }} · {{ factorImpact(factor.impactBySku[line.sku]) }}
        </li>
      </template>
    </ul>
    <p class="muted">
      Цех —
      {{ workshop ?? 'нет данных' }}.
    </p>
    <button
      v-if="optionQuantity !== null"
      type="button"
      class="text-button"
      :disabled="locked"
      @click="emit('quantity', String(optionQuantity))"
    >
      Вернуть порции выбранного варианта
    </button>
  </div>
</template>
