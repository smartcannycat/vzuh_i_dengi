<script setup lang="ts">
import { computed } from 'vue'
import { number, roundedRubles, signed } from '../../orders/format'
import AppIcon from '../../ui/AppIcon.vue'
import { searchText, sortedProducts, type ProductSort, type SortColumn } from '../presentation'
import type { AnalyticsProducts } from '../types'
import AnalyticsCoverage from './AnalyticsCoverage.vue'

const props = defineProps<{ report: AnalyticsProducts }>()
const query = defineModel<string>('query', { required: true })
const sort = defineModel<ProductSort>('sort', { required: true })
defineEmits<{ product: [sku: string, name: string] }>()

const hasSpoilage = computed(() => props.report.items.some((item) => item.spoiled_units !== null))
const hasProfit = computed(() => props.report.items.some((item) => item.profit_rub !== null))

const columns = computed<{ key: SortColumn | 'name'; label: string }[]>(() => {
  const list: { key: SortColumn | 'name'; label: string }[] = [
    { key: 'place', label: 'Место' },
    { key: 'name', label: 'Товар' },
    { key: 'revenue_rub', label: 'Выручка, ₽' },
    { key: 'change_percent', label: 'К предыдущему периоду' },
  ]
  if (hasSpoilage.value) list.push({ key: 'spoiled_units', label: 'Порча, шт.' })
  if (hasProfit.value) list.push({ key: 'profit_rub', label: 'Прибыль, ₽' })
  return list
})

const financial = computed(() => props.report.mode === 'financial')
const ranked = computed(() =>
  sortedProducts(
    props.report.items,
    financial.value ? sort.value : { column: 'sold_units', rankBy: 'sold_units', ascending: false },
  ),
)
const matches = computed(() => {
  const match = searchText(query.value)
  return ranked.value.filter(({ item }) => searchText(item.name).includes(match))
})

function sortBy(key: SortColumn) {
  sort.value = {
    column: key,
    ascending: key === sort.value.column ? !sort.value.ascending : key === 'place',
    rankBy: key === 'place' ? sort.value.rankBy : key,
  }
}
</script>

<template>
  <section class="panel product-sales" aria-labelledby="product-sales-title">
    <header class="panel-heading">
      <h2 id="product-sales-title">
        {{ financial ? 'Товары точки' : 'Продажи по товарам за период' }}
      </h2>
      <label class="search-field product-sales-search">
        <span data-icon="search"><AppIcon name="search" :size="15" /></span>
        <input
          id="product-sales-query"
          v-model="query"
          type="search"
          placeholder="Найти товар"
          aria-label="Найти товар"
          autocomplete="off"
        />
      </label>
    </header>
    <div
      class="product-sales-table"
      :class="{ 'product-period-table': !financial }"
      tabindex="0"
      role="group"
      aria-labelledby="product-sales-title"
    >
      <table>
        <thead>
          <tr>
            <template v-if="financial">
              <th
                v-for="column in columns"
                :key="column.key"
                scope="col"
                :aria-sort="
                  column.key === sort.column
                    ? sort.ascending
                      ? 'ascending'
                      : 'descending'
                    : undefined
                "
              >
                <template v-if="column.key === 'name'">{{ column.label }}</template>
                <button
                  v-else
                  type="button"
                  :data-product-sort="column.key"
                  @click="sortBy(column.key)"
                >
                  {{ column.label }}<span class="sort-arrow" aria-hidden="true"></span>
                </button>
              </th>
            </template>
            <template v-else>
              <th scope="col">Место</th>
              <th scope="col">Товар</th>
              <th scope="col" aria-sort="descending">Продано, шт.</th>
            </template>
          </tr>
        </thead>
        <tbody id="product-sales-results">
          <tr v-for="{ item, place } in matches" :key="item.sku">
            <td class="product-place">{{ place ?? '—' }}</td>
            <th scope="row">
              <button
                type="button"
                aria-haspopup="dialog"
                @click="$emit('product', item.sku, item.name)"
              >
                {{ item.name }}
              </button>
            </th>
            <template v-if="financial">
              <td>
                {{
                  item.revenue_rub === null ? 'Нет данных' : number(roundedRubles(item.revenue_rub))
                }}
                <AnalyticsCoverage
                  v-if="item.revenue_rub !== null"
                  :coverage="item.coverage?.revenue_rub"
                  :period="report.period"
                />
              </td>
              <td>
                {{
                  item.change_percent === null
                    ? 'Нет данных'
                    : signed(Math.round(item.change_percent), 0) + '%'
                }}
              </td>
              <td v-if="hasSpoilage">
                {{ item.spoiled_units === null ? 'Нет данных' : number(item.spoiled_units) }}
                <AnalyticsCoverage
                  v-if="item.spoiled_units !== null"
                  :coverage="item.coverage?.spoiled_units"
                  :period="report.period"
                />
              </td>
              <td v-if="hasProfit">
                {{
                  item.profit_rub === null
                    ? 'Нет данных'
                    : (item.profit_estimated ? '≈ ' : '') + number(roundedRubles(item.profit_rub))
                }}
                <AnalyticsCoverage
                  v-if="item.profit_rub !== null"
                  :coverage="item.coverage?.profit_rub"
                  :period="report.period"
                />
              </td>
            </template>
            <td v-else>
              {{ number(item.sold_units) }}
              <AnalyticsCoverage
                v-if="item.sold_units !== null"
                :coverage="item.coverage?.sold_units"
                :period="report.period"
              />
            </td>
          </tr>
          <tr v-if="!matches.length">
            <td :colspan="financial ? columns.length : 3" class="empty">
              {{
                financial || props.report.items.length
                  ? 'Товаров по запросу нет'
                  : 'Товаров с дневными данными за выбранный период нет'
              }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
