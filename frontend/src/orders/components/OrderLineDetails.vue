<script setup lang="ts">
import { computed } from 'vue'
import AppIcon from '../../ui/AppIcon.vue'
import { getDishPhoto } from '../dishMedia'
import { number } from '../format'
import type { OrderLine } from '../types'

const props = defineProps<{
  line: OrderLine
  stock?: string | null
  workshop?: string
  optionQuantity: number | null
  editable: boolean
  locked: boolean
  invalidStock: boolean
}>()
const emit = defineEmits<{
  stock: [value: string | null]
  quantity: [value: string]
  recalculate: []
}>()

const photo = computed(() => getDishPhoto(props.line.name))

const rawStock = computed(() =>
  props.stock === undefined
    ? String(props.line.stockOverride ?? props.line.availableStock ?? '')
    : (props.stock ?? ''),
)

function estimatedUnits(value: number | null) {
  if (value === null) return 'Нет данных'
  if (value > 0 && value < 0.1) return '< 0,1 шт.'
  return number(value, 1) + ' шт.'
}
</script>

<template>
  <div class="detail-drawer-content">
    <div v-if="photo" class="detail-photo">
      <img :src="photo" :alt="line.name" loading="lazy" decoding="async" />
    </div>
    <section class="detail-stage">
      <div class="detail-stock-head">
        <span>Годный остаток к поставке</span>
        <strong>{{
          line.availableStock === null ? 'нет данных' : number(line.availableStock) + ' шт.'
        }}</strong>
      </div>
      <form
        v-if="line.canEditStock && editable"
        class="detail-stock-form"
        @submit.prevent="emit('recalculate')"
      >
        <label class="detail-stock-label">
          <span>Уточнить остаток, шт.</span>
          <div class="detail-stock-row">
            <input
              :id="'stock-' + encodeURIComponent(line.sku)"
              type="number"
              min="0"
              step="1"
              inputmode="numeric"
              required
              :disabled="locked"
              :value="rawStock"
              :aria-invalid="invalidStock"
              :aria-describedby="
                invalidStock ? 'stock-error-' + encodeURIComponent(line.sku) : undefined
              "
              @input="emit('stock', ($event.target as HTMLInputElement).value)"
            />
            <button type="submit" class="button primary" :disabled="locked || stock === undefined">
              <AppIcon name="refresh" :size="14" />
              Пересчитать
            </button>
            <button
              v-if="line.stockOverride != null || stock !== undefined"
              type="button"
              class="button secondary"
              :disabled="locked"
              @click="
                emit('stock', null);
                emit('recalculate')
              "
            >
              <AppIcon name="rotate-ccw" :size="14" />
              Сбросить
            </button>
          </div>
        </label>
        <p
          v-if="invalidStock"
          :id="'stock-error-' + encodeURIComponent(line.sku)"
          class="critical detail-stock-error"
        >
          Введите целое число от 0.
        </p>
      </form>
    </section>

    <dl class="detail-grid">
      <div class="detail-tile">
        <dt>Срок годности</dt>
        <dd>
          {{ line.shelfHours === null ? 'Нет данных' : number(line.shelfHours) + ' ч' }}
        </dd>
      </div>
      <div class="detail-tile">
        <dt>Спрос по прогнозу</dt>
        <dd>
          {{ line.demand === null ? 'Нет данных' : number(line.demand, 1) + ' шт./день' }}
        </dd>
      </div>
      <div class="detail-tile">
        <dt>Дефицит, прогноз</dt>
        <dd>{{ estimatedUnits(line.expectedShortage) }}</dd>
      </div>
      <div class="detail-tile">
        <dt>Списание, прогноз</dt>
        <dd>{{ estimatedUnits(line.expectedWaste) }}</dd>
      </div>
    </dl>

    <section v-if="line.explanation" class="detail-block">
      <h3>Пояснение расчёта</h3>
      <p class="muted">{{ line.explanation }}</p>
    </section>

    <div class="detail-meta">
      <span class="muted">Цех: {{ workshop ?? 'нет данных' }}</span>
      <button
        v-if="optionQuantity !== null"
        type="button"
        class="text-button"
        :disabled="locked"
        @click="emit('quantity', String(optionQuantity))"
      >
        Вернуть порции варианта ({{ number(optionQuantity) }} шт.)
      </button>
    </div>
  </div>
</template>

<style scoped>
.detail-drawer-content {
  display: grid;
  gap: 18px;
}
.detail-photo {
  overflow: hidden;
  border-radius: var(--radius-md);
  background: var(--surface-stage);
  box-shadow: var(--shadow-stage);
  aspect-ratio: 16 / 9;
}
.detail-photo img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.detail-stage {
  padding: 16px;
  border-radius: var(--radius-md);
  background: var(--surface-stage);
  box-shadow: var(--shadow-stage);
}
.detail-stock-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  font-size: 13px;
  color: var(--muted);
}
.detail-stock-head strong {
  color: var(--ink);
  font-size: 16px;
  font-weight: 600;
}
.detail-stock-form {
  margin-top: 14px;
}
.detail-stock-label {
  display: grid;
  gap: 6px;
  color: var(--muted);
  font-size: 13px;
  font-weight: 500;
}
.detail-stock-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.detail-stock-row input {
  flex: 1 1 120px;
  min-width: 0;
  min-height: 36px;
  border: 0;
  border-radius: var(--radius-sm);
  padding: 6px 10px;
  color: var(--ink);
  background: var(--surface);
  box-shadow:
    0 1px 2px rgba(0, 0, 0, 0.04),
    inset 0 0 0 1px var(--control-edge);
}
.detail-stock-error {
  margin-top: 8px;
  font-size: 13px;
}
.detail-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin: 0;
}
.detail-tile {
  padding: 12px 14px;
  border-radius: var(--radius-md);
  background: var(--surface-stage);
  box-shadow: var(--shadow-stage);
}
.detail-tile dt {
  font-size: 12px;
  color: var(--muted);
}
.detail-tile dd {
  margin-top: 4px;
  font-size: 16px;
  font-weight: 500;
  color: var(--ink);
}
.detail-block {
  display: grid;
  gap: 8px;
}
.detail-block h3 {
  font-size: 14px;
  font-weight: 500;
}
.detail-block p {
  font-size: 13px;
  line-height: 1.5;
}
.detail-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
  font-size: 13px;
}
</style>
