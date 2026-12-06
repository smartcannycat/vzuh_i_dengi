<script setup lang="ts">
import { ref, shallowRef } from 'vue'
import { ApiError } from '../../api/http'
import {
  availabilityFacts,
  deliveryOutcome,
  formattedDate,
  fulfillmentFacts,
  observedUnits,
  units,
} from '../presentation'
import type { AnalyticsApi, AnalyticsProductDeliveries, AnalyticsProductDetail } from '../types'
import AnalyticsFacts from './AnalyticsFacts.vue'

const props = defineProps<{
  detail: AnalyticsProductDetail
  read: NonNullable<AnalyticsApi['getDeliveries']>
}>()
const data = shallowRef<AnalyticsProductDeliveries>()
const loading = ref(false)
const error = ref('')

async function load() {
  if (loading.value || data.value?.next_cursor === null) return
  loading.value = true
  error.value = ''
  const { branch_id, sku, period } = props.detail
  const cursor = data.value?.next_cursor ?? undefined
  let restart = false
  try {
    const page = await props.read(branch_id, sku, period, cursor).catch((cause: unknown) => {
      if (!(cause instanceof ApiError) || !cursor || cause.code !== 'cursor_expired') throw cause
      restart = true
      return props.read(branch_id, sku, period)
    })
    data.value =
      cursor && data.value && !restart
        ? { ...page, items: [...data.value.items, ...page.items] }
        : page
  } catch (cause) {
    if (!(cause instanceof ApiError)) throw cause
    error.value = 'Не удалось загрузить поставки.'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <details
    @toggle="
      (event) => {
        if ((event.target as HTMLDetailsElement).open && !data && !error) void load()
      }
    "
  >
    <summary>История поставок</summary>
    <p v-if="data && !data.items.length" class="muted">За период поставок нет.</p>
    <details v-for="row in data?.items" :key="row.order_id">
      <summary>
        {{ formattedDate(row.delivery_date, 'numeric') }}
        <template v-if="row.fulfillment.received.units !== null">
          · принято {{ observedUnits(row.fulfillment.received) }}
        </template>
      </summary>
      <AnalyticsFacts :rows="fulfillmentFacts(row.fulfillment)" />
      <template v-if="row.delivery_result">
        <p v-if="deliveryOutcome(row.delivery_result)">
          {{ deliveryOutcome(row.delivery_result)?.text }}
        </p>
        <AnalyticsFacts
          :rows="[
            ...[
              { label: 'Продано', amount: row.delivery_result.sold },
              { label: 'Списано', amount: row.delivery_result.written },
            ].flatMap(({ label, amount }) =>
              amount.units === null ? [] : [{ label, value: observedUnits(amount) }],
            ),
            ...availabilityFacts(row.delivery_result.availability),
          ]"
        />
      </template>
      <ul v-if="row.receipts?.length" aria-label="Приёмки">
        <li v-for="receipt in row.receipts" :key="receipt.receipt_id">
          <time :datetime="receipt.received_at">{{
            new Date(receipt.received_at).toLocaleString('ru-RU', { timeZone: detail.timezone })
          }}</time>
          <template v-if="receipt.units !== null"> · {{ units(receipt.units) }}</template>
        </li>
      </ul>
    </details>
    <p v-if="loading" role="status">Загружаем поставки…</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <button
      v-if="data?.next_cursor || error"
      type="button"
      class="btn"
      :disabled="loading"
      @click="load"
    >
      {{ error ? 'Повторить' : 'Показать ещё' }}
    </button>
  </details>
</template>
