<script setup lang="ts">
import { ref } from 'vue'
import { ApiError } from '../../api/http'
import { dateRange, deviationForDisplay, signed } from '../format'
import type { DemandFactor, NewFactor, OrderPlan } from '../types'
import OrderModal from './OrderModal.vue'
import OrderIcon from './OrderIcon.vue'

const props = defineProps<{
  plan: OrderPlan
  disabled: boolean
  conflict: boolean
  demo?: boolean
  error?: string
  addFactor?: (factor: NewFactor) => boolean | Promise<boolean>
}>()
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

function show() {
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

function target(sku: string | null) {
  return sku === null
    ? 'Весь ассортимент'
    : (props.plan.order.lines.find((line) => line.sku === sku)?.name ?? sku)
}
const examples: Record<NewFactor['kind'], string> = {
  event: 'Например, городской фестиваль или ярмарка рядом с точкой',
  campaign: 'Например, реклама в городском сообществе',
  offer: 'Например, скидка 20% на сет',
  social: 'Например, популярный Reels с обзором роллов',
}
function isEvent(factor: DemandFactor) {
  return factor.kind !== 'calendar' && factor.kind !== 'weather' && factor.kind !== 'payday'
}
function factorLabel(factor: DemandFactor) {
  if (props.demo && isEvent(factor) && factor.impact !== null) {
    return factor.kind === 'event' ? 'Событие рядом' : 'Продвижение'
  }
  return labels[factor.kind]
}
function impactLabel(factor: DemandFactor) {
  if (factor.impact === null)
    return isEvent(factor) && props.demo ? 'Вне расчёта поставки' : 'Нет оценки'
  return factor.impact ? signed(deviationForDisplay(factor.impact), 2) + ' шт.' : 'Без изменений'
}
function impactTone(value: number) {
  const impact = deviationForDisplay(value)
  return impact > 0 ? 'green' : impact < 0 ? 'red' : 'amber'
}
</script>

<template>
  <aside class="sheet overview-panel signal-panel" aria-labelledby="signals-title">
    <div class="block-heading">
      <h2 id="signals-title">Влияние на спрос</h2>
      <button
        v-if="addFactor"
        id="add-factor"
        type="button"
        class="text-button"
        aria-haspopup="dialog"
        :disabled="disabled"
        @click="show"
      >
        <span data-icon="plus"><OrderIcon name="plus" /></span>Добавить фактор
      </button>
    </div>
    <div v-if="plan.factors?.length" id="signals">
      <div v-for="factor in plan.factors" :key="factor.id" class="signal-line">
        <div class="signal-top">
          <span>{{ factorLabel(factor) }}</span>
          <span class="signal-impact"
            >{{ impactLabel(factor) }}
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
    <OrderModal
      v-if="showing && !conflict && addFactor && plan.order.status === 'draft'"
      id="factor-dialog"
      hide-close
      title="Добавить фактор спроса"
      @close="!saving && (showing = false)"
    >
      <form id="factor-form" class="factor-form" @submit.prevent="save">
        <label class="factor-wide"
          >Тип фактора
          <select v-model="kind" name="rule" autofocus>
            <option value="event">Мероприятие рядом с точкой</option>
            <option value="campaign">{{ labels.campaign }}</option>
            <option value="offer">{{ labels.offer }}</option>
            <option value="social">Вирусный ролик в соцсетях</option>
          </select>
        </label>
        <label class="factor-wide"
          >Название
          <input
            v-model="name"
            name="name"
            maxlength="90"
            pattern=".*\S.*"
            :placeholder="examples[kind]"
            required
          />
        </label>
        <label class="factor-wide" :hidden="kind === 'event'"
          >На какие товары влияет
          <select v-model="sku" name="productId" :disabled="kind === 'event'">
            <option value="">Весь ассортимент</option>
            <option v-for="line in plan.order.lines" :key="line.sku" :value="line.sku">
              {{ line.name }}
            </option>
          </select>
        </label>
        <label
          >Начало<input
            v-model="start"
            type="date"
            name="start"
            min="0001-01-01"
            max="9999-12-31"
            required
        /></label>
        <label
          >Окончание<input
            v-model="end"
            type="date"
            name="end"
            :min="start"
            max="9999-12-31"
            required
        /></label>
        <p v-if="warning" id="factor-error" class="factor-wide critical" role="status">
          {{ warning }}
        </p>
      </form>
      <template #actions>
        <button
          id="cancel-factor"
          type="button"
          class="button"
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
    </OrderModal>
  </aside>
</template>
