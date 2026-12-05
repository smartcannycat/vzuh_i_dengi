<script setup lang="ts">
import { computed } from 'vue'
import { number, signed, itemCount } from '../../orders/format'
import { formattedDate, recommendationOutcome, units } from '../presentation'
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
</script>

<template>
  <section v-if="!report.changed_positions" class="panel empty">
    <h2>Нет правок количества за выбранный период</h2>
    <p>Здесь появляются правки из подтверждённых заявок выбранной точки.</p>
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
            <th scope="col">Рекомендация, шт.</th>
            <th scope="col">Заказано, шт.</th>
            <th scope="col">Разница, шт.</th>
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
            <td>{{ number(item.recommended_units) }}</td>
            <td>{{ number(item.ordered_units) }}</td>
            <td>{{ signed(item.ordered_units - item.recommended_units) }}</td>
            <td>
              {{
                item.result?.sold_units == null
                  ? 'Нет данных'
                  : 'Продано ' + units(item.result.sold_units)
              }}
              <small v-if="outcome" class="recommendation-outcome"
                ><span
                  class="traffic-light"
                  :class="'traffic-light--' + outcome.tone"
                  aria-hidden="true"
                ></span
                >{{ outcome.text }}</small
              >
              <small v-if="item.result && item.result.covered_days < item.result.expected_days"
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
