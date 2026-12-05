<script setup lang="ts">
import { computed } from 'vue'
import { number, roundedRubles, signed } from '../../orders/format'
import {
  observedUnits,
  searchText,
  sortedProducts,
  units,
  type ProductSort,
  type SortColumn,
} from '../presentation'
import type { AnalyticsProducts } from '../types'

const props = defineProps<{ report: AnalyticsProducts }>()
const query = defineModel<string>('query', { required: true })
const sort = defineModel<ProductSort>('sort', { required: true })
defineEmits<{ product: [sku: string, name: string] }>()

const columns: { key: SortColumn | 'name'; label: string }[] = [
  { key: 'place', label: 'Место' },
  { key: 'name', label: 'Товар' },
  { key: 'revenue_rub', label: 'Выручка, ₽' },
  { key: 'change_percent', label: 'К предыдущему периоду' },
  { key: 'spoiled_units', label: 'Порча, шт.' },
  { key: 'profit_rub', label: 'Прибыль, ₽' },
]
const financial = computed(() => props.report.mode === 'financial')
const operations = computed(() => props.report.items.some((item) => item.fulfillment))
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
      <label class="product-sales-search"
        >Найти товар<input id="product-sales-query" v-model="query" type="search"
      /></label>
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
            <template v-if="operations">
              <th scope="col">Заказано</th>
              <th scope="col">Принято</th>
              <th v-if="financial" scope="col">Продано</th>
              <th scope="col">Списано</th>
            </template>
          </tr>
        </thead>
        <tbody>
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
                {{ item.revenue_rub === null ? '—' : number(roundedRubles(item.revenue_rub)) }}
              </td>
              <td>
                {{
                  item.change_percent === null
                    ? '—'
                    : signed(Math.round(item.change_percent), 0) + '%'
                }}
              </td>
              <td>{{ item.spoiled_units === null ? '—' : number(item.spoiled_units) }}</td>
              <td>
                {{
                  item.profit_rub === null
                    ? '—'
                    : (item.profit_estimated ? '≈ ' : '') + number(roundedRubles(item.profit_rub))
                }}
              </td>
            </template>
            <td v-else>{{ item.sold_units === null ? '—' : number(item.sold_units) }}</td>
            <template v-if="operations">
              <td>{{ item.fulfillment ? observedUnits(item.fulfillment.ordered) : '—' }}</td>
              <td>{{ item.fulfillment ? observedUnits(item.fulfillment.received) : '—' }}</td>
              <td v-if="financial">{{ units(item.sold_units) }}</td>
              <td>{{ units(item.written_units ?? null) }}</td>
            </template>
          </tr>
          <tr v-if="!matches.length">
            <td
              :colspan="(financial ? 6 : 3) + (operations ? (financial ? 4 : 3) : 0)"
              class="empty"
            >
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
