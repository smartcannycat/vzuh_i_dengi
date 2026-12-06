<script setup lang="ts">
import { onClickOutside } from '@vueuse/core'
import { storeToRefs } from 'pinia'
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue'
import { dateRange, number, orderLineWarning, quantityInput, signed } from '../format'
import { orderCategory } from '../categories'
import { getDishCategoryIcon, getDishPhoto } from '../dishMedia'
import { isLineEdited, useSafeOrderStore } from '../orderStore'
import AppDrawer from '../../ui/AppDrawer.vue'
import AppIcon from '../../ui/AppIcon.vue'
import PillTabs, { type PillTabItem } from '../../ui/PillTabs.vue'
import QuantityStepper from '../../ui/QuantityStepper.vue'
import type { ComparisonPeriod, OrderLine, OrderPlan, Quantities } from '../types'
import { workshopName } from '../workshops'
import OrderLineDetails from './OrderLineDetails.vue'

const props = defineProps<{
  plan: OrderPlan
  pending: Record<string, string>
  pendingStock: Record<string, string | null>
  invalidSkus: string[]
  invalidStockSkus: string[]
  recommendations?: Quantities
  optionQuantities?: Quantities
  locked: boolean
}>()
const emit = defineEmits<{
  quantity: [sku: string, value: string]
  stock: [sku: string, value: string | null]
  recalculate: []
}>()
const periodDays = defineModel<ComparisonPeriod['days']>('periodDays', { required: true })
const orderStore = useSafeOrderStore()
const { query, category, workshop, onlyEdited, onlyReview, activeDetailSku } =
  storeToRefs(orderStore)
const categoryMenuOpen = ref(false)
const categoryMenuWrap = useTemplateRef('categoryMenuWrap')
onClickOutside(categoryMenuWrap, () => {
  categoryMenuOpen.value = false
})

const lines = computed(() => props.plan.order.lines)
const categories = computed(() =>
  [...new Set(lines.value.map(({ category }) => category ?? 'Без категории'))].sort(),
)
const workshops = computed(() =>
  [...new Set(lines.value.map(({ workshopId }) => workshopId))].sort(),
)
const workshopTabItems = computed<PillTabItem[]>(() => [
  { id: '', label: 'Все позиции', count: number(lines.value.length), countId: 'all-count' },
  ...workshops.value.map((id) => ({
    id: id ?? '__null__',
    label: workshopName(props.plan.workshops, id),
  })),
])
const activeWorkshopTab = computed({
  get: () => (workshop.value === null ? '__null__' : workshop.value),
  set: (value: string) => {
    selectWorkshop(value === '__null__' ? null : value)
  },
})

const period = computed(() =>
  props.plan.comparisonPeriods.find(({ days }) => days === periodDays.value),
)
const hasBaseline = computed(() =>
  Boolean(
    period.value && lines.value.some((line) => line.baselineDemand[period.value!.days] != null),
  ),
)
const showEditedFilter = computed(() => editedSkus.value.size > 0 || onlyEdited.value)
const showReviewFilter = computed(() => warnings.value.size > 0 || onlyReview.value)
const showToolsBar = computed(() => props.plan.comparisonPeriods.length > 0 && hasBaseline.value)
const invalidQuantities = computed(() => new Set(props.invalidSkus))
const editedSkus = computed(
  () =>
    new Set(
      lines.value
        .filter(({ sku }) =>
          isLineEdited(
            sku,
            props.pending,
            props.plan.order.quantities,
            props.plan.order.manualQuantities,
            props.optionQuantities,
          ),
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
  const matched = lines.value.filter((line) => {
    const { sku, name, workshopId } = line
    return (
      (workshop.value === '' || workshop.value === workshopId) &&
      (category.value === '' || category.value === orderCategory(line)) &&
      (name.toLocaleLowerCase('ru').includes(needle) ||
        sku.toLocaleLowerCase('ru').includes(needle)) &&
      ((!onlyEdited.value && !onlyReview.value) ||
        (onlyEdited.value && editedSkus.value.has(sku)) ||
        (onlyReview.value && warnings.value.has(sku)))
    )
  })
  if (workshop.value !== '') return matched
  const withPhoto: OrderLine[] = []
  const withoutPhoto: OrderLine[] = []
  for (const line of matched) {
    ;(getDishPhoto(line.name) ? withPhoto : withoutPhoto).push(line)
  }
  return [...withPhoto, ...withoutPhoto]
})
const activeDetailLine = computed(() =>
  activeDetailSku.value
    ? (lines.value.find((line) => line.sku === activeDetailSku.value) ?? null)
    : null,
)

const periodLabels = { 1: 'Последний день', 7: 'Среднее за неделю', 30: 'Среднее за месяц' }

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
function nudge(sku: string, delta: number) {
  const quantity = (quantityInput(rawQuantity(sku)) ?? 0) + delta
  if (Number.isSafeInteger(quantity) && quantity >= 0) emit('quantity', sku, String(quantity))
}
function compare(line: OrderLine) {
  const base = period.value ? line.baselineDemand[period.value.days] : null
  return base == null || line.demand === null ? 'Нет данных' : signed(line.demand - base, 2)
}
function basisTitle(line: OrderLine) {
  const days = period.value?.days
  const base = days ? line.baselineDemand[days] : null
  if (base == null) return 'Недостаточно данных'
  const label = days === 1 ? 'Продажи за день' : 'Средние продажи'
  return label + ' · ' + number(base, 2) + ' шт./день'
}
const emptyMessage = computed(() => {
  if (!lines.value.length) return 'Нет позиций в заявке'
  if (onlyEdited.value && !onlyReview.value && !editedSkus.value.size)
    return 'Ручных изменений пока нет'
  if (onlyReview.value && !onlyEdited.value && !warnings.value.size)
    return 'Позиций для проверки нет'
  return 'Подходящих товаров нет'
})
watch(
  () => props.plan.order.id,
  (next, prev) => {
    if (prev && next !== prev) orderStore.resetAll()
  },
)
watch(category, (value) => {
  if (value) workshop.value = ''
})
function selectWorkshop(id: string | null) {
  category.value = ''
  workshop.value = id
}
async function filterWorkshop(id: string | null) {
  selectWorkshop(id)
  await nextTick()
  document.getElementById('items-title')?.focus()
}
async function focusInvalid(sku: string, field: 'quantity' | 'stock' = 'quantity') {
  clearFilters()
  if (field === 'stock') activeDetailSku.value = sku
  await nextTick()
  document.getElementById(field + '-' + encodeURIComponent(sku))?.focus()
}
defineExpose({ filterWorkshop, focusInvalid })

function selectCategory(value: string) {
  category.value = value
  categoryMenuOpen.value = false
}

function clearFilters() {
  query.value = ''
  workshop.value = ''
  category.value = ''
  categoryMenuOpen.value = false
  onlyEdited.value = false
  onlyReview.value = false
}
</script>

<template>
  <section class="sheet items-sheet" aria-labelledby="items-title">
    <div class="sheet-heading">
      <div class="sheet-title-group">
        <h2 id="items-title" tabindex="-1">Состав заявки</h2>
        <PillTabs v-model="activeWorkshopTab" :items="workshopTabItems" label="Цех" mode="group" />
      </div>
      <div class="sheet-heading-tools">
        <button
          type="button"
          class="status-filter"
          :disabled="!showEditedFilter"
          :aria-pressed="onlyEdited"
          @click="onlyEdited = !onlyEdited"
        >
          Изменённые
          <span id="edit-count" class="filter-count">{{ number(editedSkus.size) }}</span>
        </button>
        <button
          v-if="showReviewFilter"
          type="button"
          class="status-filter"
          :aria-pressed="onlyReview"
          @click="onlyReview = !onlyReview"
        >
          На проверку
          <span id="review-count" class="filter-count">{{ number(warnings.size) }}</span>
        </button>
        <div
          v-if="categories.length > 1"
          ref="categoryMenuWrap"
          class="category-dropdown"
          @keydown.escape="categoryMenuOpen = false"
        >
          <button
            type="button"
            class="category-trigger select-pill"
            :class="{ 'is-active': !!category }"
            aria-haspopup="listbox"
            :aria-expanded="categoryMenuOpen"
            aria-label="Категория"
            @click="categoryMenuOpen = !categoryMenuOpen"
          >
            <AppIcon name="filter" :size="13" />
            <span>{{ category || 'Все категории' }}</span>
            <AppIcon
              name="chevron-down"
              :size="13"
              class="category-chevron"
              :class="{ 'is-open': categoryMenuOpen }"
            />
          </button>
          <div
            class="t-dropdown category-menu"
            data-origin="top-right"
            :class="{ 'is-open': categoryMenuOpen }"
            role="listbox"
            aria-label="Категории"
          >
            <button
              type="button"
              role="option"
              class="category-option"
              :aria-selected="category === ''"
              @click="selectCategory('')"
            >
              <span>Все категории</span>
              <AppIcon v-if="category === ''" name="check" :size="14" />
            </button>
            <button
              v-for="name in categories"
              :key="name"
              type="button"
              role="option"
              class="category-option"
              :aria-selected="category === name"
              @click="selectCategory(name)"
            >
              <span>{{ name }}</span>
              <AppIcon v-if="category === name" name="check" :size="14" />
            </button>
          </div>
        </div>
        <label class="search-field">
          <span data-icon="search"><AppIcon name="search" :size="15" /></span>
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
    </div>
    <div v-if="showToolsBar" class="basis-tools">
      <div id="status-filters" class="status-filters"></div>
      <label v-if="plan.comparisonPeriods.length && hasBaseline" class="basis-select select-pill">
        <span>Период сравнения:</span>
        <select id="basis-period" v-model="periodDays" aria-label="Период сравнения">
          <option v-for="item in plan.comparisonPeriods" :key="item.days" :value="item.days">
            {{ periodLabels[item.days] }}
          </option>
        </select>
        <span data-icon="chevron-down"><AppIcon name="chevron-down" :size="13" /></span>
        <span v-if="period" id="basis-range" class="basis-range">{{
          dateRange(period.start, period.end)
        }}</span>
      </label>
    </div>

    <div class="items-table-wrap">
      <table class="items-table" aria-label="Товары в заявке">
        <thead>
          <tr>
            <th scope="col">Товар</th>
            <th scope="col" class="demand">Спрос<span class="unit">, шт./день</span></th>
            <th v-if="period && hasBaseline" scope="col" class="to-base">
              Разница с продажами<span class="unit">, шт./день</span>
            </th>
            <th scope="col" class="suggestion">Рекомендация<span class="unit">, шт.</span></th>
            <th scope="col" class="quantity">К заказу<span class="unit">, шт.</span></th>
          </tr>
        </thead>
        <tbody id="lines">
          <tr
            v-for="line in filtered"
            :key="line.sku"
            :data-row="line.sku"
            :class="{ 'is-selected': activeDetailSku === line.sku }"
          >
            <th scope="row" class="product-cell">
              <button
                type="button"
                class="product-button"
                aria-haspopup="dialog"
                :aria-label="'Расчёт позиции: ' + line.name"
                :aria-expanded="activeDetailSku === line.sku"
                @click="activeDetailSku = activeDetailSku === line.sku ? null : line.sku"
              >
                <span class="product-thumb" aria-hidden="true">
                  <img
                    v-if="getDishPhoto(line.name)"
                    :src="getDishPhoto(line.name)!"
                    alt=""
                    width="36"
                    height="36"
                    loading="lazy"
                    decoding="async"
                  />
                  <AppIcon v-else :name="getDishCategoryIcon(line.category)" :size="15" />
                </span>
                <span class="product-text">
                  <span class="product-name">{{ line.name }}</span>
                  <span
                    v-if="warnings.get(line.sku)"
                    class="badge-pill badge-pill--warning product-warning"
                  >
                    {{ warnings.get(line.sku) }}
                  </span>
                </span>
                <AppIcon name="chevron-right" :size="14" class="row-chevron" />
              </button>
            </th>
            <td class="demand">{{ number(line.demand, 1) }}</td>
            <td v-if="period && hasBaseline" class="to-base" :title="basisTitle(line)">
              {{ compare(line) }}
            </td>
            <td class="suggestion">{{ number(portions(recommendations, line.sku)) }}</td>
            <td class="quantity">
              <strong v-if="plan.order.status === 'confirmed'">{{
                number(quantityInput(rawQuantity(line.sku)))
              }}</strong>
              <QuantityStepper
                v-else
                :input-id="'quantity-' + encodeURIComponent(line.sku)"
                :value="rawQuantity(line.sku)"
                :input-label="'К заказу, шт.: ' + line.name"
                :decrease-label="'Уменьшить количество: ' + line.name"
                :increase-label="'Увеличить количество: ' + line.name"
                :disabled="locked"
                :can-decrease="!!quantityInput(rawQuantity(line.sku))"
                :invalid="invalidQuantities.has(line.sku)"
                :edited="editedSkus.has(line.sku)"
                :error-id="'quantity-error-' + encodeURIComponent(line.sku)"
                @change="emit('quantity', line.sku, $event)"
                @nudge="nudge(line.sku, $event)"
              />
              <span
                v-if="invalidQuantities.has(line.sku)"
                :id="'quantity-error-' + encodeURIComponent(line.sku)"
                class="qty-error critical"
              >
                Введите целое число от 0.
              </span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div id="empty" class="empty-state" :hidden="filtered.length > 0">
      <strong id="empty-title">{{ emptyMessage }}</strong>
      <button
        v-if="lines.length"
        id="clear-filters"
        type="button"
        class="button secondary"
        @click="clearFilters"
      >
        Показать все позиции
      </button>
    </div>

    <AppDrawer
      v-if="activeDetailLine"
      id="line-drawer"
      :title="activeDetailLine.name"
      :subtitle="
        activeDetailLine.sku + (activeDetailLine.category ? ' · ' + activeDetailLine.category : '')
      "
      :view-key="activeDetailLine.sku"
      close-on-backdrop
      @close="activeDetailSku = null"
    >
      <OrderLineDetails
        :line="activeDetailLine"
        :stock="
          Object.hasOwn(pendingStock, activeDetailLine.sku)
            ? pendingStock[activeDetailLine.sku]
            : undefined
        "
        :workshop="
          activeDetailLine.workshopId
            ? workshopName(plan.workshops, activeDetailLine.workshopId)
            : undefined
        "
        :option-quantity="
          editedSkus.has(activeDetailLine.sku) && plan.order.status === 'draft'
            ? portions(optionQuantities, activeDetailLine.sku)
            : null
        "
        :editable="plan.order.status === 'draft' && plan.canEdit !== false"
        :locked="locked"
        :invalid-stock="invalidStockSkus.includes(activeDetailLine.sku)"
        @stock="emit('stock', activeDetailLine.sku, $event)"
        @quantity="emit('quantity', activeDetailLine.sku, $event)"
        @recalculate="emit('recalculate')"
      />
    </AppDrawer>
  </section>
</template>
