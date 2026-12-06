<script setup lang="ts">
import { computed, ref } from 'vue'
import AppDateField from '../../ui/AppDateField.vue'
import { ApiError } from '../../api/http'
import { dateRange, deviationForDisplay, number, signed } from '../format'
import type { DemandFactor, NewFactor, OrderPlan } from '../types'
import AppDialog from '../../ui/AppDialog.vue'
import AppDrawer from '../../ui/AppDrawer.vue'
import AppIcon from '../../ui/AppIcon.vue'

const props = defineProps<{
  plan: OrderPlan
  disabled: boolean
  conflict: boolean
  error?: string
  addFactor?: (factor: NewFactor) => boolean | Promise<boolean>
}>()

const drawerOpen = ref(false)
const showing = ref(false)
const saving = ref(false)
const warning = ref('')
const kind = ref<NewFactor['kind']>('event')
const name = ref('')
const start = ref('')
const end = ref('')
const sku = ref('')

const labels: Record<DemandFactor['kind'], string> = {
  calendar: 'Календарь',
  weather: 'Погода',
  payday: 'Выплаты',
  event: 'Мероприятие рядом',
  campaign: 'Рекламная кампания',
  offer: 'Акция',
  social: 'Ролик в соцсетях',
}
const examples: Record<NewFactor['kind'], string> = {
  event: 'Например, городской фестиваль или ярмарка рядом с точкой',
  campaign: 'Например, реклама в городском сообществе',
  offer: 'Например, скидка 20% на сет',
  social: 'Например, популярный Reels с обзором роллов',
}

const factorCount = computed(() => props.plan.factors?.length ?? 0)

function showForm() {
  kind.value = 'event'
  name.value = ''
  start.value = props.plan.deliveryDate
  end.value = props.plan.deliveryDate
  sku.value = ''
  warning.value = ''
  showing.value = true
}

async function save() {
  if (saving.value || props.disabled || !props.addFactor) return
  if (!name.value.trim()) {
    warning.value = 'Введите название фактора.'
    return
  }
  saving.value = true
  warning.value = ''
  try {
    const saved = await props.addFactor({
      kind: kind.value,
      name: name.value,
      start: start.value,
      end: end.value,
      sku: kind.value !== 'event' ? sku.value || null : null,
    })
    if (saved) showing.value = false
    else if (props.conflict)
      warning.value = 'Проверьте фактор и отправьте его для актуальной версии заявки.'
    else warning.value = props.error || 'Проверьте состояние заявки и повторите сохранение.'
  } catch (error) {
    if (!(error instanceof ApiError)) throw error
    warning.value = 'Проверьте название, период и выбранный товар.'
  } finally {
    saving.value = false
  }
}

function target(targetSku: string | null) {
  return targetSku === null
    ? 'Весь ассортимент'
    : (props.plan.order.lines.find((line) => line.sku === targetSku)?.name ?? targetSku)
}

function isEvent(factor: DemandFactor) {
  return factor.kind !== 'calendar' && factor.kind !== 'weather' && factor.kind !== 'payday'
}

function impactLabel(factor: DemandFactor) {
  if (factor.impact === null) return 'Нет оценки'
  return factor.impact ? signed(deviationForDisplay(factor.impact), 2) + ' шт.' : 'Без изменений'
}

function impactTone(value: number) {
  const impact = deviationForDisplay(value)
  return impact > 0 ? 'green' : impact < 0 ? 'red' : 'amber'
}
</script>

<template>
  <button
    type="button"
    class="context-chip factors-trigger"
    aria-haspopup="dialog"
    @click="drawerOpen = true"
  >
    <AppIcon name="sparkles" :size="14" />
    <span>Факторы спроса</span>
    <span class="chip-count">{{ number(factorCount) }}</span>
  </button>

  <AppDrawer
    v-if="drawerOpen"
    id="factors-drawer"
    title="Влияние на спрос"
    subtitle="События, погода, календарь и маркетинговые акции на дату поставки."
    close-on-backdrop
    @close="drawerOpen = false"
  >
    <div v-if="plan.factors?.length" id="signals" class="signals-list">
      <div v-for="factor in plan.factors" :key="factor.id" class="signal-card">
        <div class="signal-top">
          <span>{{ labels[factor.kind] }}</span>
          <span class="signal-impact">
            {{ impactLabel(factor) }}
            <span
              v-if="factor.impact !== null"
              class="traffic-light"
              :class="'traffic-light--' + impactTone(factor.impact)"
              aria-hidden="true"
            ></span>
          </span>
        </div>
        <strong>{{ factor.name }}</strong>
        <small v-if="isEvent(factor) && factor.start && factor.end">
          {{ target(factor.sku) }} · {{ dateRange(factor.start, factor.end) }}
        </small>
      </div>
    </div>
    <p v-else class="muted">
      {{
        plan.factors === null ? 'Нет данных о факторах спроса.' : 'Нет факторов на дату поставки.'
      }}
    </p>
    <template v-if="addFactor" #actions>
      <button
        id="add-factor"
        type="button"
        class="button primary"
        aria-haspopup="dialog"
        :disabled="disabled"
        @click="showForm"
      >
        <AppIcon name="plus" :size="14" />
        Добавить фактор
      </button>
    </template>
  </AppDrawer>

  <AppDialog
    v-if="showing && !conflict && addFactor && plan.order.status === 'draft'"
    id="factor-dialog"
    hide-close
    title="Добавить фактор спроса"
    @close="!saving && (showing = false)"
  >
    <form id="factor-form" class="factor-form" @submit.prevent="save">
      <label class="factor-wide">
        Тип фактора
        <select v-model="kind" name="rule" autofocus>
          <option value="event">Мероприятие рядом с точкой</option>
          <option value="campaign">{{ labels.campaign }}</option>
          <option value="offer">{{ labels.offer }}</option>
          <option value="social">Вирусный ролик в соцсетях</option>
        </select>
      </label>
      <label class="factor-wide">
        Название
        <input
          v-model="name"
          name="name"
          maxlength="90"
          pattern=".*\S.*"
          :placeholder="examples[kind]"
          required
        />
      </label>
      <label class="factor-wide" :hidden="kind === 'event'">
        На какие товары влияет
        <select v-model="sku" name="productId" :disabled="kind === 'event'">
          <option value="">Весь ассортимент</option>
          <option v-for="line in plan.order.lines" :key="line.sku" :value="line.sku">
            {{ line.name }}
          </option>
        </select>
      </label>
      <AppDateField
        v-model="start"
        label="Начало"
        name="start"
        min="0001-01-01"
        max="9999-12-31"
        required
      />
      <AppDateField
        v-model="end"
        label="Окончание"
        name="end"
        :min="start"
        max="9999-12-31"
        required
      />
      <p v-if="warning" id="factor-error" class="factor-wide critical" role="status">
        {{ warning }}
      </p>
    </form>
    <template #actions>
      <button
        id="cancel-factor"
        type="button"
        class="button secondary"
        :disabled="saving"
        @click="showing = false"
      >
        Отмена
      </button>
      <button
        type="submit"
        class="button primary"
        form="factor-form"
        :disabled="saving || disabled"
      >
        {{ saving ? 'Сохраняем…' : 'Добавить фактор' }}
      </button>
    </template>
  </AppDialog>
</template>

<style scoped>
.chip-count {
  font-family: var(--font-mono);
  font-size: 11px;
  padding: 2px 6px;
  border-radius: var(--radius-pill);
  background: var(--surface-well);
  color: var(--ink);
}
.signals-list {
  display: grid;
  gap: 10px;
}
.signal-card {
  padding: 12px 14px;
  border-radius: var(--radius-md);
  background: var(--surface-stage);
  box-shadow: var(--shadow-stage);
}
.signal-top {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  color: var(--muted);
  font-size: 12px;
  margin-bottom: 4px;
}
.signal-impact {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 500;
  color: var(--ink);
}
.signal-card strong {
  display: block;
  font-size: 14px;
  font-weight: 500;
  color: var(--ink);
}
.signal-card small {
  display: block;
  font-size: 12px;
  color: var(--muted);
  margin-top: 4px;
}
</style>
