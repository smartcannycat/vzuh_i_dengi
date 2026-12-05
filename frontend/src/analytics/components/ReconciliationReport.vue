<script setup lang="ts">
import { ref, shallowRef, watch } from 'vue'
import { ApiError } from '../../api/http'
import {
  createReconciliationApi,
  type BranchReconciliation,
  type OrderReconciliation,
} from '../../api/reconciliation'
import { number } from '../../orders/format'
import { formattedDate } from '../presentation'
import type { AnalyticsPeriod } from '../types'
import AnalyticsFacts from './AnalyticsFacts.vue'

const props = defineProps<{
  branchId: string
  period?: AnalyticsPeriod
  order?: { id: string; version: number; lines: { sku: string; name: string }[] }
  workshops?: Record<string, string>
}>()
const api = createReconciliationApi()
const orderReport = shallowRef<OrderReconciliation>()
const branchReport = shallowRef<BranchReconciliation>()
const from = ref('')
const to = ref('')
const compareFrom = ref('')
const compareTo = ref('')
const loading = ref(false)
const error = ref('')
let generation = 0
const statuses = {
  missing: 'Нет данных',
  closed: 'Точка закрыта',
  pending: 'Данные ещё поступают',
  final: 'День закрыт',
}
const labels: Record<string, string> = {
  ordered_units: 'Заказано',
  shipped_units: 'Отгружено',
  received_units: 'Принято',
  shortfall_units: 'Недопоставка',
  sold_units: 'Продано',
  revenue_kopecks: 'Выручка',
  writeoff_units: 'Списано',
  writeoff_cost_kopecks: 'Стоимость списаний',
  sold_regular_units: 'По обычной цене',
  sold_promo_units: 'По акции',
  sold_markdown_units: 'По вечерней цене',
  popular_unavailable_seconds: 'Отсутствие ходовых товаров',
}
const reasons: Record<string, string> = {
  surplus: 'Излишки',
  damage: 'Брак',
  shortage: 'Недостача',
  marketing: 'Маркетинг',
  staff: 'Питание сотрудников',
  other: 'Прочие',
}

watch(
  () => props.period,
  (period) => {
    from.value = period?.from ?? ''
    to.value = period?.to ?? ''
  },
  { immediate: true },
)

watch(
  [from, to, compareFrom, compareTo],
  () => {
    generation++
    branchReport.value = undefined
    loading.value = false
    error.value = ''
  },
  { flush: 'sync' },
)

function label(key: string) {
  const reason = /^writeoff_(.+)_(units|cost_kopecks)$/.exec(key)
  return (
    labels[key] ??
    (reason
      ? (reasons[reason[1]] ?? reason[1]) + (reason[2] === 'units' ? ' · порции' : ' · стоимость')
      : key)
  )
}

function value(key: string, raw: number | string | null) {
  if (raw === null) return 'Нет данных'
  const amount = Number(raw)
  if (key.endsWith('_kopecks')) return number(amount / 100, 2) + ' ₽'
  if (key.endsWith('_seconds')) return number(amount / 3600, 2) + ' ч'
  return number(amount, 2) + ' шт.'
}

function facts(metrics: Record<string, { value: number | null; complete: boolean }>) {
  return Object.entries(metrics).map(([key, measure]) => ({
    label: label(key),
    value:
      value(key, measure.value) +
      (measure.value !== null && !measure.complete ? ' · частично' : ''),
  }))
}

async function load() {
  if (loading.value) return
  branchReport.value = undefined
  error.value = ''
  if (
    !props.order &&
    (!from.value ||
      !to.value ||
      from.value > to.value ||
      !!compareFrom.value !== !!compareTo.value ||
      compareFrom.value > compareTo.value)
  ) {
    error.value = 'Укажите обе границы каждого периода.'
    return
  }
  const selected = props.order
  const branch = props.branchId
  const selection = { from: from.value, to: to.value }
  const request = generation
  loading.value = true
  try {
    if (selected) {
      const report = await api.getOrder(selected.id)
      if (props.order?.id !== selected.id || props.order.version !== selected.version) return
      if (report.version !== selected.version || report.branch_id !== branch)
        throw new ApiError(200, 'invalid_response')
      orderReport.value = report
    } else {
      const comparison = compareFrom.value
        ? { from: compareFrom.value, to: compareTo.value }
        : undefined
      const report = await api.getBranch(branch, selection.from, selection.to, comparison)
      if (request === generation && props.branchId === branch) branchReport.value = report
    }
  } catch (cause) {
    if (!(cause instanceof ApiError)) throw cause
    if (request !== generation) return
    error.value =
      cause.status === 404
        ? 'Сверка пока недоступна на стенде.'
        : cause.status === 401 || cause.status === 403
          ? 'Нет доступа к сверке.'
          : 'Не удалось загрузить сверку.'
  } finally {
    if (request === generation) loading.value = false
  }
}

function timestamp(raw: string | null, timezone: string) {
  return raw ? new Date(raw).toLocaleString('ru-RU', { timeZone: timezone }) : 'Нет данных'
}
</script>

<template>
  <details
    @toggle="
      (event) => {
        if (order && (event.target as HTMLDetailsElement).open && !orderReport && !error)
          void load()
      }
    "
  >
    <summary>{{ order ? 'Сверка заявки с фактом' : 'Сверка филиала по торговым дням' }}</summary>
    <form v-if="!order" class="factor-form" @submit.prevent="load">
      <label
        >Начало периода <input v-model="from" type="date" :max="to || undefined" required
      /></label>
      <label
        >Конец периода <input v-model="to" type="date" :min="from || undefined" required
      /></label>
      <label
        >Начало сравнения <input v-model="compareFrom" type="date" :max="compareTo || undefined"
      /></label>
      <label
        >Конец сравнения <input v-model="compareTo" type="date" :min="compareFrom || undefined"
      /></label>
      <button type="submit" class="btn" :disabled="loading">Показать сверку</button>
    </form>
    <p v-if="loading" role="status">Загружаем сверку…</p>
    <p v-if="error" role="alert" class="critical">
      {{ error }} <button v-if="order" type="button" class="btn" @click="load">Повторить</button>
    </p>
    <template v-if="orderReport">
      <p>{{ statuses[orderReport.day_status] }}</p>
      <details v-for="item in orderReport.items" :key="item.sku">
        <summary>
          {{ order?.lines.find((line) => line.sku === item.sku)?.name ?? item.sku }}
        </summary>
        <AnalyticsFacts :rows="facts(item.metrics)" />
        <ul v-if="item.unavailability.length" aria-label="Интервалы отсутствия">
          <li v-for="interval in item.unavailability" :key="interval.start">
            {{ timestamp(interval.start, orderReport.timezone) }} –
            {{ timestamp(interval.end, orderReport.timezone) }}
          </li>
        </ul>
      </details>
      <details v-for="workshop in orderReport.workshops" :key="workshop.submission_id">
        <summary>{{ workshops?.[workshop.workshop_id] ?? workshop.workshop_id }}</summary>
        <AnalyticsFacts
          :rows="[
            { label: 'Документ', value: workshop.document_ref ?? 'Нет данных' },
            {
              label: 'Отгрузка закрыта',
              value: timestamp(workshop.shipment_closed_at, orderReport.timezone),
            },
            {
              label: 'Приёмка закрыта',
              value: timestamp(workshop.receipt_closed_at, orderReport.timezone),
            },
          ]"
        />
      </details>
    </template>
    <template v-if="branchReport">
      <section
        v-for="period in [branchReport.period, branchReport.comparison]"
        :key="period ? `${period.date_from}/${period.date_to}` : 'none'"
      >
        <template v-if="period">
          <h3>
            {{ formattedDate(period.date_from, 'numeric') }} –
            {{ formattedDate(period.date_to, 'numeric') }}
          </h3>
          <p>Рабочих дней · {{ period.working_days }} · Неизвестных · {{ period.unknown_days }}</p>
          <AnalyticsFacts
            :rows="
              Object.entries(period.metrics).map(([key, metric]) => ({
                label: label(key),
                value:
                  value(key, metric.total) +
                  (metric.total !== null && !metric.complete ? ' · частично' : '') +
                  ' · В среднем ' +
                  value(key, metric.mean_per_working_day) +
                  ' · ' +
                  metric.complete_days +
                  ' дн.',
              }))
            "
          />
          <details v-for="day in period.days" :key="day.date">
            <summary>{{ formattedDate(day.date, 'numeric') }} · {{ statuses[day.status] }}</summary>
            <AnalyticsFacts :rows="facts(day.metrics)" />
            <ul v-if="Object.keys(day.incomplete_reasons).length" class="muted">
              <li v-for="(reason, key) in day.incomplete_reasons" :key="key">
                {{ label(key) }} · {{ reason }}
              </li>
            </ul>
          </details>
        </template>
      </section>
      <template v-if="branchReport.changes">
        <h3>Изменения среднего за день</h3>
        <AnalyticsFacts
          :rows="
            Object.entries(branchReport.changes).map(([key, change]) => ({
              label: label(key),
              value:
                value(key, change.mean_delta) +
                (change.percent_delta === null
                  ? ''
                  : ' · ' + number(Number(change.percent_delta), 2) + '%'),
            }))
          "
        />
      </template>
    </template>
  </details>
</template>
