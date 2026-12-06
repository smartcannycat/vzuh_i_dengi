<script setup lang="ts">
import { computed, nextTick, onMounted, ref, shallowRef, useId, useTemplateRef, watch } from 'vue'
import { ApiError } from '../../api/http'
import {
  createReconciliationApi,
  type BranchReconciliation,
  type OrderReconciliation,
} from '../../api/reconciliation'
import { formattedDate } from '../presentation'
import {
  defaultReconciliationPeriod,
  maxReconciliationDays,
  reconciliationChanges,
  reconciliationFacts,
  reconciliationPeriodError,
  reconciliationPeriodFacts,
  reconciliationReasons,
} from '../reconciliation'
import type { AnalyticsPeriod } from '../types'
import AnalyticsFacts from './AnalyticsFacts.vue'

const props = defineProps<{
  branchId: string
  period?: AnalyticsPeriod
  timezone?: string
  order?: { id: string; version: number; lines: { sku: string; name: string }[] }
  workshops?: Record<string, string>
}>()
const api = createReconciliationApi()
const orderReport = shallowRef<OrderReconciliation>()
const branchReport = shallowRef<BranchReconciliation>()
const initialPeriod =
  props.period ?? (props.timezone ? defaultReconciliationPeriod(props.timezone) : undefined)
const from = ref(initialPeriod?.from ?? '')
const to = ref(initialPeriod?.to ?? '')
const compare = ref(false)
const compareFrom = ref('')
const compareTo = ref('')
const loading = ref(false)
const error = ref('')
const periodError = ref('')
const comparisonError = ref('')
const periodStart = useTemplateRef('periodStart')
const comparisonStart = useTemplateRef('comparisonStart')
const hintId = useId()
const periodErrorId = useId()
const comparisonErrorId = useId()
let generation = 0
const statuses = {
  missing: 'Нет данных о торговом дне',
  closed: 'Точка закрыта',
  pending: 'Данные ещё поступают',
  final: 'День закрыт',
}

watch(
  [from, to, compare, compareFrom, compareTo],
  () => {
    generation++
    loading.value = false
    error.value = ''
    periodError.value = ''
    comparisonError.value = ''
  },
  { flush: 'sync' },
)

const periods = computed(() => {
  const report = branchReport.value
  if (!report) return []
  const entries = [
    {
      name: 'Основной период',
      report: report.period,
      rows: reconciliationPeriodFacts(report.period.metrics),
    },
  ]
  if (report.comparison)
    entries.push({
      name: 'Период сравнения',
      report: report.comparison,
      rows: reconciliationPeriodFacts(report.comparison.metrics),
    })
  return entries
})
const changes = computed(() => reconciliationChanges(branchReport.value?.changes ?? null))
const workshopReports = computed(() => {
  const report = orderReport.value
  if (!report) return []
  return report.workshops.flatMap((workshop) => {
    const rows = [
      { label: 'Документ', value: workshop.document_ref },
      {
        label: 'Отгрузка закрыта',
        value:
          workshop.shipment_closed_at && timestamp(workshop.shipment_closed_at, report.timezone),
      },
      {
        label: 'Приёмка закрыта',
        value: workshop.receipt_closed_at && timestamp(workshop.receipt_closed_at, report.timezone),
      },
    ].flatMap(({ label, value }) => (value === null ? [] : [{ label, value }]))
    return rows.length
      ? [
          {
            id: workshop.submission_id,
            name: props.workshops?.[workshop.workshop_id] ?? workshop.workshop_id,
            rows,
          },
        ]
      : []
  })
})

async function load() {
  if (loading.value) return
  error.value = ''
  const selected = props.order
  const branch = props.branchId
  const selection = { from: from.value, to: to.value }
  const comparison = compare.value ? { from: compareFrom.value, to: compareTo.value } : undefined
  if (!selected) {
    periodError.value = reconciliationPeriodError(selection)
    comparisonError.value = comparison ? reconciliationPeriodError(comparison) : ''
    if (periodError.value || comparisonError.value) {
      await focusInvalidPeriod()
      return
    }
  }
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
      const report = await api.getBranch(branch, selection.from, selection.to, comparison)
      if (request === generation && props.branchId === branch) branchReport.value = report
    }
  } catch (cause) {
    if (!(cause instanceof ApiError)) throw cause
    if (request !== generation) return
    if (
      !selected &&
      (cause.code === 'invalid_period' || cause.code === 'invalid_comparison_period')
    ) {
      const target = cause.code === 'invalid_period' ? periodError : comparisonError
      target.value = `Проверьте даты. Допустимо до ${maxReconciliationDays} дней включительно.`
      await focusInvalidPeriod()
      return
    }
    error.value =
      cause.status === 401 || cause.status === 403
        ? 'Нет доступа к сверке.'
        : cause.status === 404
          ? 'Сверка недоступна.'
          : 'Не удалось загрузить сверку.'
  } finally {
    if (request === generation) loading.value = false
  }
}

async function focusInvalidPeriod() {
  await nextTick()
  if (periodError.value) periodStart.value?.focus()
  else if (comparisonError.value) comparisonStart.value?.focus()
}

function loadOrderOnOpen(event: Event) {
  if (
    props.order &&
    (event.target as HTMLDetailsElement).open &&
    !orderReport.value &&
    !error.value
  )
    void load()
}

function timestamp(raw: string, timezone: string) {
  return new Date(raw).toLocaleString('ru-RU', { timeZone: timezone })
}

onMounted(() => {
  if (!props.order && initialPeriod) void load()
})
</script>

<template>
  <component
    :is="order ? 'details' : 'section'"
    class="reconciliation-report"
    @toggle.self="loadOrderOnOpen"
  >
    <summary v-if="order">Сверка заявки с фактом</summary>
    <form v-if="!order" class="reconciliation-form" novalidate @submit.prevent="load">
      <div class="reconciliation-periods">
        <fieldset :aria-describedby="hintId">
          <legend>Период сверки</legend>
          <div class="reconciliation-dates">
            <label>
              Начало
              <input
                ref="periodStart"
                v-model="from"
                type="date"
                :max="to || undefined"
                required
                :aria-invalid="!!periodError"
                :aria-describedby="periodError ? periodErrorId : undefined"
              />
            </label>
            <label>
              Конец
              <input
                v-model="to"
                type="date"
                :min="from || undefined"
                required
                :aria-invalid="!!periodError"
                :aria-describedby="periodError ? periodErrorId : undefined"
              />
            </label>
          </div>
          <p v-if="periodError" :id="periodErrorId" class="critical" role="alert">
            {{ periodError }}
          </p>
        </fieldset>
        <label class="reconciliation-compare">
          <input v-model="compare" type="checkbox" />
          Сравнить с другим периодом
        </label>
        <fieldset v-if="compare" :aria-describedby="hintId">
          <legend>Период сравнения</legend>
          <div class="reconciliation-dates">
            <label>
              Начало
              <input
                ref="comparisonStart"
                v-model="compareFrom"
                type="date"
                :max="compareTo || undefined"
                required
                :aria-invalid="!!comparisonError"
                :aria-describedby="comparisonError ? comparisonErrorId : undefined"
              />
            </label>
            <label>
              Конец
              <input
                v-model="compareTo"
                type="date"
                :min="compareFrom || undefined"
                required
                :aria-invalid="!!comparisonError"
                :aria-describedby="comparisonError ? comparisonErrorId : undefined"
              />
            </label>
          </div>
          <p v-if="comparisonError" :id="comparisonErrorId" class="critical" role="alert">
            {{ comparisonError }}
          </p>
        </fieldset>
      </div>
      <p :id="hintId" class="muted">
        До {{ maxReconciliationDays }} дней включительно в каждом периоде.
      </p>
      <button type="submit" class="btn" :disabled="loading">
        {{ error ? 'Повторить' : 'Показать сверку' }}
      </button>
    </form>
    <p v-if="loading" role="status">Загружаем сверку…</p>
    <p v-if="error" role="alert" class="critical">{{ error }}</p>
    <button v-if="order && error" type="button" class="button" @click="load">Повторить</button>
    <div v-if="orderReport" class="reconciliation-results">
      <div class="reconciliation-heading">
        <p>{{ statuses[orderReport.day_status] }}</p>
        <button v-if="!error" type="button" class="button" :disabled="loading" @click="load">
          Обновить сверку
        </button>
      </div>
      <details v-for="item in orderReport.items" :key="item.sku">
        <summary>
          {{ order?.lines.find((line) => line.sku === item.sku)?.name ?? item.sku }}
        </summary>
        <AnalyticsFacts :rows="reconciliationFacts(item.metrics)" />
        <ul v-if="item.unavailability.length" aria-label="Интервалы отсутствия">
          <li v-for="interval in item.unavailability" :key="interval.start">
            {{ timestamp(interval.start, orderReport.timezone) }} –
            {{ timestamp(interval.end, orderReport.timezone) }}
          </li>
        </ul>
      </details>
      <details v-for="workshop in workshopReports" :key="workshop.id">
        <summary>{{ workshop.name }}</summary>
        <AnalyticsFacts :rows="workshop.rows" />
      </details>
      <p v-if="!orderReport.items.length && !workshopReports.length" class="muted">
        По заявке пока нет данных для сверки.
      </p>
    </div>
    <div v-if="branchReport" class="reconciliation-results">
      <section
        v-for="{ name, report: period, rows } in periods"
        :key="name"
        class="reconciliation-period"
      >
        <header>
          <p v-if="branchReport.comparison" class="muted">{{ name }}</p>
          <h2>
            {{ formattedDate(period.date_from, 'numeric') }} –
            {{ formattedDate(period.date_to, 'numeric') }}
          </h2>
          <p class="muted">
            Рабочих дней: {{ period.working_days }}
            <template v-if="period.unknown_days"> · Без данных: {{ period.unknown_days }}</template>
          </p>
        </header>
        <AnalyticsFacts v-if="rows.length" :rows="rows" inline-note />
        <p v-else class="muted">За период пока нет данных для сверки.</p>
        <details v-if="period.days.length">
          <summary>По дням</summary>
          <div class="reconciliation-results">
            <details v-for="day in period.days" :key="day.date">
              <summary>
                {{ formattedDate(day.date, 'numeric') }} · {{ statuses[day.status] }}
              </summary>
              <AnalyticsFacts :rows="reconciliationFacts(day.metrics)" />
              <ul v-if="Object.keys(day.incomplete_reasons).length" class="muted">
                <li v-for="reason in reconciliationReasons(day.incomplete_reasons)" :key="reason">
                  {{ reason }}
                </li>
              </ul>
            </details>
          </div>
        </details>
      </section>
      <section v-if="branchReport.comparison" class="reconciliation-period">
        <h2>Изменения среднего за день</h2>
        <AnalyticsFacts v-if="changes.length" :rows="changes" />
        <p v-else class="muted">Нет показателей с данными за оба периода.</p>
      </section>
    </div>
  </component>
</template>

<style scoped>
.reconciliation-form {
  display: grid;
  justify-items: start;
  gap: 12px;
  margin-bottom: 16px;
}
.reconciliation-dates {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
}
.reconciliation-periods {
  display: grid;
  justify-items: start;
  gap: 12px;
}
.reconciliation-periods fieldset {
  min-width: 0;
  margin: 0;
  padding: 0;
  border: 0;
}
.reconciliation-periods legend {
  margin-bottom: 4px;
  padding: 0;
}
.reconciliation-dates label {
  display: grid;
  gap: 4px;
}
.reconciliation-compare {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}
.reconciliation-results,
.reconciliation-period {
  display: grid;
  gap: 8px;
}
.reconciliation-results {
  margin-top: 12px;
}
.reconciliation-period {
  padding-block: 12px;
  border-top: 1px solid var(--line);
}
.reconciliation-heading {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px;
}
.reconciliation-report summary {
  cursor: pointer;
}
.reconciliation-form p {
  margin-top: 4px;
  font-size: 13px;
}
</style>
