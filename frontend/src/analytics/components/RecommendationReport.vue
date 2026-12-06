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
const model = computed(() => props.report.scope === 'model')
const all = computed(() => props.report.scope === 'all')
const changedPositions = computed(() =>
  model.value ? props.report.model_changed_positions : props.report.changed_positions,
)
const rows = computed(() =>
  props.report.items.map((item) => {
    const base = model.value
      ? item.model_recommended_units
      : item.selected_option_units === undefined
        ? item.recommended_units
        : item.selected_option_units
    const result = item.delivery_result ?? item.result
    return {
      item,
      base,
      difference: base == null ? '' : signed(item.ordered_units - base),
      sold: item.delivery_result
        ? item.delivery_result.sold.units === null
          ? ''
          : 'Продано ' + observedUnits(item.delivery_result.sold)
        : item.result?.sold_units == null
          ? ''
          : 'Продано ' + units(item.result.sold_units),
      outcome: recommendationOutcome({ ...item, recommended_units: base ?? null }),
      coverage:
        result?.expected_days != null && result.covered_days < result.expected_days
          ? `Данные за ${number(result.covered_days)} из ${number(result.expected_days)} дн.`
          : '',
    }
  }),
)
const hasBaseline = computed(() =>
  rows.value.some(
    ({ base, item }) => base != null || (all.value && item.model_recommended_units != null),
  ),
)
const hasResult = computed(() =>
  rows.value.some(({ sold, outcome, coverage }) => sold || outcome || coverage),
)
</script>

<template>
  <section v-if="!report.items.length" class="panel empty">
    <h2>Нет правок количества за выбранный период</h2>
    <p>Здесь появляются правки из подтверждённых заявок выбранной точки.</p>
    <a class="btn" href="#order">К заявкам</a>
  </section>
  <section v-else class="panel recommendation-review" aria-labelledby="recommendation-title">
    <header class="panel-heading">
      <div>
        <h2 id="recommendation-title">Изменения в заявках</h2>
        <p class="panel-desc">
          <template v-if="changedPositions !== undefined"
            >{{ itemCount(changedPositions) }} ·
          </template>
          Правки в
          {{ number(model ? report.model_changed_orders : report.changed_orders) }} из
          {{ number(report.confirmed_orders) }} подтверждённых заявок
        </p>
        <p v-if="all" class="panel-desc">
          Позиций в подтверждённых заявках · {{ number(report.confirmed_positions) }}
        </p>
      </div>
      <div
        v-if="rows.some(({ outcome }) => outcome)"
        class="recommendation-legend"
        role="group"
        aria-label="Легенда светофора"
      >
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
    <div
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
            <th v-if="hasBaseline" scope="col">Рекомендация, шт.</th>
            <th scope="col">Заказано, шт.</th>
            <th v-if="hasBaseline" scope="col">Разница, шт.</th>
            <th v-if="hasResult" scope="col">Результат поставки</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="{ item, base, difference, sold, outcome, coverage } in rows"
            :key="JSON.stringify([item.order_id, item.sku])"
          >
            <td>
              <time :datetime="item.delivery_date">{{
                formattedDate(item.delivery_date, 'numeric')
              }}</time>
            </td>
            <th scope="row">{{ item.name }}</th>
            <td v-if="hasBaseline">
              {{ base == null ? '' : number(base) }}
              <small v-if="all && item.model_recommended_units != null">
                Модель · {{ number(item.model_recommended_units) }}
              </small>
            </td>
            <td>{{ number(item.ordered_units) }}</td>
            <td v-if="hasBaseline">
              {{ difference }}
              <small v-if="all && item.model_recommended_units != null">
                К модели · {{ signed(item.ordered_units - item.model_recommended_units) }}
              </small>
            </td>
            <td v-if="hasResult">
              {{ sold }}
              <small v-if="outcome" class="recommendation-outcome"
                ><span
                  class="traffic-light"
                  :class="'traffic-light--' + outcome.tone"
                  aria-hidden="true"
                ></span
                >{{ outcome.text }}</small
              >
              <small v-if="coverage">{{ coverage }}</small>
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
