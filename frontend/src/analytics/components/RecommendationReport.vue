<script setup lang="ts">
import { computed } from 'vue'
import { number, signed, itemCount } from '../../orders/format'
import { formattedDate, observedUnits, recommendationOutcome, units } from '../presentation'
import type { AnalyticsRecommendations } from '../types'

const props = defineProps<{
  report: AnalyticsRecommendations
  moreLoading: boolean
  moreError: string | null
}>()
defineEmits<{ more: [] }>()
const legend = [
  { tone: 'green', label: 'Вся партия продана без дефицита' },
  { tone: 'red', label: 'Дефицит или списание' },
]
const rows = computed(() =>
  props.report.items.map((item) => ({ item, outcome: recommendationOutcome(item) })),
)
const full = computed(() => props.report.scope !== undefined)
function difference(ordered: number, base: number | null | undefined) {
  return base == null ? '—' : signed(ordered - base)
}
</script>

<template>
  <section v-if="!full && !report.items.length" class="panel empty">
    <h2>Нет правок количества за выбранный период</h2>
    <p>Подтверждённых заявок за период · {{ number(report.confirmed_orders) }}</p>
    <a class="btn" href="#order">К заявкам</a>
  </section>
  <section v-else class="panel recommendation-review" aria-labelledby="recommendation-title">
    <header class="panel-heading">
      <div>
        <h2 id="recommendation-title">Изменения в заявках</h2>
        <p class="panel-desc">
          {{ itemCount(report.changed_positions) }} · Правки в
          {{ number(report.changed_orders) }} из
          {{ number(report.confirmed_orders) }} подтверждённых заявок
        </p>
        <p v-if="full" class="panel-desc">
          Позиций · {{ number(report.confirmed_positions) }} · Сравнимых с выбранным вариантом ·
          {{ number(report.manual_comparable_positions) }}
        </p>
        <p v-if="full" class="panel-desc">
          Отклонения от модели · {{ number(report.model_changed_positions) }} из
          {{ number(report.model_comparable_positions) }} сравнимых позиций ·
          {{ number(report.model_changed_orders) }} заявок
        </p>
      </div>
      <div class="recommendation-legend" role="group" aria-label="Легенда светофора">
        <small v-for="entry in legend" :key="entry.tone" class="recommendation-outcome"
          ><span
            class="traffic-light"
            :class="'traffic-light--' + entry.tone"
            aria-hidden="true"
          ></span
          >{{ entry.label }}</small
        >
      </div>
    </header>
    <p v-if="!report.items.length" class="panel-desc">В этой выборке нет позиций.</p>
    <div
      v-else
      class="recommendation-table"
      tabindex="0"
      role="group"
      aria-labelledby="recommendation-title"
    >
      <table>
        <thead>
          <tr>
            <th scope="col">Дата поставки</th>
            <th scope="col">Товар</th>
            <th scope="col">{{ full ? 'Выбранный вариант, шт.' : 'Исходное количество, шт.' }}</th>
            <th v-if="full" scope="col">Модель, шт.</th>
            <th scope="col">Заказано, шт.</th>
            <th scope="col">{{ full ? 'К варианту, шт.' : 'Разница, шт.' }}</th>
            <th v-if="full" scope="col">К модели, шт.</th>
            <th scope="col">Результат поставки</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="{ item, outcome } in rows" :key="JSON.stringify([item.order_id, item.sku])">
            <td>
              <time :datetime="item.delivery_date">{{
                formattedDate(item.delivery_date, 'numeric')
              }}</time>
            </td>
            <th scope="row">{{ item.name }}</th>
            <td>{{ number(full ? item.selected_option_units : item.recommended_units) }}</td>
            <td v-if="full">{{ number(item.model_recommended_units) }}</td>
            <td>{{ number(item.ordered_units) }}</td>
            <td>
              {{
                difference(
                  item.ordered_units,
                  full ? item.selected_option_units : item.recommended_units,
                )
              }}
            </td>
            <td v-if="full">{{ difference(item.ordered_units, item.model_recommended_units) }}</td>
            <td>
              <template v-if="full">
                <small v-if="item.fulfillment"
                  >Отгружено {{ observedUnits(item.fulfillment.shipped) }} · Принято
                  {{ observedUnits(item.fulfillment.received) }} · Недопоставка
                  {{ units(item.fulfillment.shortfall_units) }}</small
                >
                <small v-if="item.delivery_result"
                  >Продано {{ observedUnits(item.delivery_result.sold) }} · Списано
                  {{ observedUnits(item.delivery_result.written) }}</small
                >
                <small v-else>Нет наблюдений реализации.</small>
              </template>
              <template v-else>
                {{
                  item.result?.sold_units == null
                    ? 'Нет данных'
                    : 'Продано ' + units(item.result.sold_units)
                }}
              </template>
              <small v-if="outcome" class="recommendation-outcome"
                ><span
                  class="traffic-light"
                  :class="'traffic-light--' + outcome.tone"
                  aria-hidden="true"
                ></span
                >{{ outcome.text }}</small
              >
              <small
                v-if="
                  item.delivery_result?.expected_days != null &&
                  item.delivery_result.covered_days < item.delivery_result.expected_days
                "
                >Данные за {{ number(item.delivery_result.covered_days) }} из
                {{ number(item.delivery_result.expected_days) }} дн.</small
              >
              <small
                v-else-if="
                  !full && item.result && item.result.covered_days < item.result.expected_days
                "
                >Данные за {{ number(item.result.covered_days) }} из
                {{ number(item.result.expected_days) }} дн.</small
              >
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div v-if="report.next_cursor" class="form-end">
      <span v-if="moreError" class="critical" role="alert">{{ moreError }}</span>
      <button type="button" class="btn" :disabled="moreLoading" @click="$emit('more')">
        {{ moreLoading ? 'Загружаем…' : moreError ? 'Повторить' : 'Показать ещё' }}
      </button>
    </div>
  </section>
</template>
