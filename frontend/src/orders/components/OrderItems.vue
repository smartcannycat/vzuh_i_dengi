<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { dateRange, number, orderLineWarning, quantityInput, signed } from '../format'
import { orderCategory } from '../categories'
import OrderIcon from './OrderIcon.vue'
import type { ComparisonPeriod, OrderLine, OrderPlan, Quantities } from '../types'

const props = defineProps<{
  plan: OrderPlan
  pending: Record<string, string>
  pendingStock: Record<string, string | null>
  invalidSkus: string[]
  recommendations?: Quantities
  optionQuantities?: Quantities
  locked: boolean
  demo: boolean
}>()
const emit = defineEmits<{
  quantity: [sku: string, value: string]
  stock: [sku: string, value: string | null]
  recalculate: []
}>()
const category = defineModel<string>('category', { required: true })
const periodDays = defineModel<ComparisonPeriod['days']>('periodDays', { required: true })
const query = ref('')
const workshop = ref('')
const onlyEdited = ref(false)
const onlyReview = ref(false)
const expanded = ref<string | null>(null)

const lines = computed(() => props.plan.order.lines)
const categories = computed(() =>
  [...new Set(lines.value.map(({ category }) => category ?? 'Без категории'))].sort(),
)
const workshops = computed(() =>
  [...new Set(lines.value.flatMap(({ workshopId }) => (workshopId ? [workshopId] : [])))].sort(),
)
const period = computed(() =>
  props.plan.comparisonPeriods.find(({ days }) => days === periodDays.value),
)
const invalidQuantities = computed(() => new Set(props.invalidSkus))
const editedSkus = computed(
  () =>
    new Set(
      lines.value
        .filter(
          ({ sku }) =>
            Object.hasOwn(props.pending, sku) ||
            Object.hasOwn(props.plan.order.manualQuantities, sku),
        )
        .map(({ sku }) => sku),
    ),
)
const warnings = computed(() => {
  const result = new Map<string, string>()
  for (const line of lines.value) {
    const warning = orderLineWarning(line)
    if (warning) result.set(line.sku, warning)
  }
  return result
})
const filtered = computed(() => {
  const needle = query.value.trim().toLocaleLowerCase('ru')
  return lines.value.filter((line) => {
    const { sku, name, workshopId } = line
    return (
      (workshop.value === '' || workshop.value === workshopId) &&
      (category.value === '' || category.value === orderCategory(line, props.demo)) &&
      (name.toLocaleLowerCase('ru').includes(needle) ||
        sku.toLocaleLowerCase('ru').includes(needle)) &&
      ((!onlyEdited.value && !onlyReview.value) ||
        (onlyEdited.value && editedSkus.value.has(sku)) ||
        (onlyReview.value && warnings.value.has(sku)))
    )
  })
})

const demoTabs = ['Роллы', 'Основная кухня', 'Десерты']
const periodLabels = { 1: 'Последний день', 7: 'Среднее за неделю', 30: 'Среднее за месяц' }

function workshopName(id: string) {
  return Object.hasOwn(props.plan.workshops, id) ? props.plan.workshops[id] : id
}
function portions(quantities: Quantities | undefined, sku: string) {
  return quantities && Object.hasOwn(quantities, sku) ? quantities[sku] : null
}
function rawQuantity(sku: string) {
  if (props.plan.order.status === 'draft' && Object.hasOwn(props.pending, sku))
    return props.pending[sku]
  return Object.hasOwn(props.plan.order.quantities, sku)
    ? String(props.plan.order.quantities[sku])
    : ''
}
function rawStock(line: OrderLine) {
  if (Object.hasOwn(props.pendingStock, line.sku)) return props.pendingStock[line.sku] ?? ''
  return String(line.stockOverride ?? line.availableStock ?? '')
}
function factorImpact(value: number | null) {
  return value === null ? 'Нет оценки' : signed(value, 2) + ' шт.'
}
function nudge(sku: string, delta: number) {
  const quantity = (quantityInput(rawQuantity(sku)) ?? 0) + delta
  if (Number.isSafeInteger(quantity) && quantity >= 0) emit('quantity', sku, String(quantity))
}
function compare(line: OrderLine) {
  const base = period.value ? line.baselineDemand[period.value.days] : null
  return base == null || line.demand === null ? 'Нет базы' : signed(line.demand - base, 2)
}
function basisTitle(line: OrderLine) {
  const base = period.value ? line.baselineDemand[period.value.days] : null
  return base == null ? 'Недостаточно данных' : 'База · ' + number(base, 2) + ' шт./день'
}
function estimatedUnits(value: number | null) {
  if (value === null) return 'Нет данных'
  if (value > 0 && value < 0.1) return '< 0,1 шт.'
  return number(value, 1) + ' шт.'
}
const emptyMessage = computed(() => {
  if (!lines.value.length) return 'Нет позиций в заявке'
  if (onlyEdited.value && !onlyReview.value && !editedSkus.value.size)
    return 'Ручных изменений пока нет'
  if (onlyReview.value && !onlyEdited.value && !warnings.value.size)
    return 'Позиций для проверки нет'
  return 'Подходящих товаров нет'
})
watch(category, (value) => {
  if (value) workshop.value = ''
})
function selectWorkshop(id: string) {
  category.value = ''
  workshop.value = id
}
async function focusInvalid(sku: string) {
  clearFilters()
  await nextTick()
  document.getElementById('quantity-' + encodeURIComponent(sku))?.focus()
}
defineExpose({ focusInvalid })

function clearFilters() {
  query.value = ''
  workshop.value = ''
  category.value = ''
  onlyEdited.value = false
  onlyReview.value = false
}
</script>

<template>
  <section class="sheet" aria-labelledby="items-title">
    <div class="sheet-heading">
      <h2 id="items-title" tabindex="-1">Состав заявки</h2>
      <label class="search-field">
        <span data-icon="search"><OrderIcon name="search" /></span>
        <input
          id="search"
          v-model="query"
          type="search"
          placeholder="Найти товар"
          aria-label="Найти товар"
          autocomplete="off"
        />
      </label>
    </div>
    <div class="sheet-toolbar">
      <div class="views" role="group" :aria-label="demo ? 'Категория' : 'Цех'">
        <button
          type="button"
          class="view-button"
          :aria-pressed="!workshop && !category"
          @click="selectWorkshop('')"
        >
          Все позиции <span id="all-count">{{ number(lines.length) }}</span>
        </button>
        <template v-if="demo">
          <button
            v-for="name in demoTabs"
            :key="name"
            type="button"
            class="view-button"
            :aria-pressed="category === name"
            @click="category = name"
          >
            {{ name }}
          </button>
        </template>
        <template v-else>
          <button
            v-for="id in workshops"
            :key="id"
            type="button"
            class="view-button"
            :aria-pressed="workshop === id"
            @click="selectWorkshop(id)"
          >
            {{ workshopName(id) }}
          </button>
        </template>
      </div>
    </div>
    <div class="basis-tools">
      <div id="status-filters" class="status-filters" role="group" aria-label="Фильтр по статусу">
        <button
          type="button"
          class="status-filter"
          :aria-pressed="onlyEdited"
          @click="onlyEdited = !onlyEdited"
        >
          Изменённые <span id="edit-count">{{ number(editedSkus.size) }}</span>
        </button>
        <button
          type="button"
          class="status-filter"
          :aria-pressed="onlyReview"
          @click="onlyReview = !onlyReview"
        >
          На проверку <span id="review-count">{{ number(warnings.size) }}</span>
        </button>
      </div>
      <label v-if="!demo && categories.length" class="category-filter">
        Категория
        <select v-model="category">
          <option value="">Все категории</option>
          <option v-for="name in categories" :key="name" :value="name">{{ name }}</option>
        </select>
        <span data-icon="chevron-down"><OrderIcon name="chevron-down" /></span>
      </label>
      <label v-if="plan.comparisonPeriods.length">
        База сравнения
        <select id="basis-period" v-model="periodDays">
          <option v-for="item in plan.comparisonPeriods" :key="item.days" :value="item.days">
            {{ periodLabels[item.days] }}
          </option>
        </select>
        <span data-icon="chevron-down"><OrderIcon name="chevron-down" /></span>
        <span v-if="period" id="basis-range">{{ dateRange(period.start, period.end) }}</span>
      </label>
    </div>
    <table class="items-table" aria-label="Товары в заявке">
      <thead>
        <tr>
          <th scope="col">Товар</th>
          <th scope="col" class="demand">Спрос<span class="unit">, шт./день</span></th>
          <th v-if="period" scope="col" class="to-base">
            К базе<span class="unit">, шт./день</span>
          </th>
          <th scope="col" class="suggestion">Рекомендация<span class="unit">, шт.</span></th>
          <th scope="col" class="quantity">К заказу<span class="unit">, шт.</span></th>
        </tr>
      </thead>
      <tbody id="lines">
        <template v-for="line in filtered" :key="line.sku">
          <tr :data-row="line.sku">
            <th scope="row" class="product-cell">
              <button
                type="button"
                class="product-button"
                :aria-label="'Расчёт позиции: ' + line.name"
                :aria-expanded="expanded === line.sku"
                :aria-controls="expanded === line.sku ? 'row-detail' : undefined"
                @click="expanded = expanded === line.sku ? null : line.sku"
              >
                <OrderIcon name="chevron-right" :size="14" />
                <span class="product-text">
                  <span class="product-name">{{ line.name }}</span
                  ><span class="product-category">{{ warnings.get(line.sku) }}</span>
                </span>
              </button>
            </th>
            <td class="demand">{{ number(line.demand, 1) }}</td>
            <td v-if="period" class="to-base" :title="basisTitle(line)">{{ compare(line) }}</td>
            <td class="suggestion">{{ number(portions(recommendations, line.sku)) }}</td>
            <td class="quantity">
              <strong v-if="plan.order.status === 'confirmed'">{{
                number(quantityInput(rawQuantity(line.sku)))
              }}</strong>
              <div v-else class="stepper">
                <button
                  type="button"
                  :aria-label="'Уменьшить количество: ' + line.name"
                  :disabled="locked || !quantityInput(rawQuantity(line.sku))"
                  @click="nudge(line.sku, -1)"
                >
                  <OrderIcon name="minus" :size="12" />
                </button>
                <input
                  :id="'quantity-' + encodeURIComponent(line.sku)"
                  type="text"
                  inputmode="numeric"
                  autocomplete="off"
                  :aria-label="'К заказу, шт.: ' + line.name"
                  :value="rawQuantity(line.sku)"
                  :disabled="locked"
                  :aria-invalid="invalidQuantities.has(line.sku)"
                  :aria-describedby="
                    invalidQuantities.has(line.sku)
                      ? 'quantity-error-' + encodeURIComponent(line.sku)
                      : undefined
                  "
                  @input="emit('quantity', line.sku, ($event.target as HTMLInputElement).value)"
                />
                <button
                  type="button"
                  :aria-label="'Увеличить количество: ' + line.name"
                  :disabled="locked"
                  @click="nudge(line.sku, 1)"
                >
                  <OrderIcon name="plus" :size="12" />
                </button>
              </div>
              <span
                v-if="invalidQuantities.has(line.sku)"
                class="qty-error critical"
                :id="'quantity-error-' + encodeURIComponent(line.sku)"
              >
                Введите целое число от 0.
              </span>
              <span v-if="editedSkus.has(line.sku)" class="edited-label">Вручную</span>
            </td>
          </tr>
          <tr v-if="expanded === line.sku" id="row-detail">
            <td :colspan="period ? 5 : 4" class="detail-cell">
              <div class="detail-box">
                <h3>Расчёт позиции</h3>
                <p>
                  Годный остаток к поставке —
                  {{
                    line.availableStock === null
                      ? 'нет данных'
                      : number(line.availableStock) + ' шт.'
                  }}
                </p>
                <form
                  v-if="
                    line.canEditStock && plan.order.status === 'draft' && plan.canEdit !== false
                  "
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
                      :value="rawStock(line)"
                      @input="emit('stock', line.sku, ($event.target as HTMLInputElement).value)"
                    />
                  </label>
                  <button
                    type="submit"
                    class="button"
                    :disabled="locked || !Object.hasOwn(pendingStock, line.sku)"
                  >
                    Пересчитать
                  </button>
                  <button
                    v-if="line.stockOverride != null || Object.hasOwn(pendingStock, line.sku)"
                    type="button"
                    class="text-button"
                    :disabled="locked"
                    @click="
                      emit('stock', line.sku, null);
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
                      {{
                        line.demand === null ? 'Нет данных' : number(line.demand, 1) + ' шт./день'
                      }}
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
                    plan.factors?.some(
                      (factor) => factor.impactBySku && Object.hasOwn(factor.impactBySku, line.sku),
                    )
                  "
                  class="muted"
                  aria-label="Вклад факторов в спрос"
                >
                  <template v-for="factor in plan.factors" :key="factor.id">
                    <li v-if="factor.impactBySku && Object.hasOwn(factor.impactBySku, line.sku)">
                      {{ factor.name }} · {{ factorImpact(factor.impactBySku[line.sku]) }}
                    </li>
                  </template>
                </ul>
                <p class="muted">
                  Цех — {{ line.workshopId ? workshopName(line.workshopId) : 'нет данных' }}.
                </p>
                <button
                  v-if="
                    editedSkus.has(line.sku) &&
                    portions(optionQuantities, line.sku) !== null &&
                    plan.order.status === 'draft'
                  "
                  type="button"
                  class="text-button"
                  :disabled="locked"
                  @click="emit('quantity', line.sku, String(portions(optionQuantities, line.sku)))"
                >
                  Вернуть порции выбранного варианта
                </button>
              </div>
            </td>
          </tr>
        </template>
      </tbody>
    </table>
    <div id="empty" class="empty-state" :hidden="filtered.length > 0">
      <strong id="empty-title">{{ emptyMessage }}</strong>
      <button
        v-if="lines.length"
        id="clear-filters"
        type="button"
        class="text-button"
        @click="clearFilters"
      >
        Показать все позиции
      </button>
    </div>
  </section>
</template>
