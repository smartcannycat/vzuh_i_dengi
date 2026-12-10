<script setup lang="ts">
import { usePreferredReducedMotion } from '@vueuse/core'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useTemplateRef } from 'vue'
import { generate, type GenerateRun } from '../lib/ui-generation/ui-generation.js'
import { getDishPhoto } from '../orders/dishMedia'
import AppIcon from '../ui/AppIcon.vue'

const photoPhiladelphia = getDishPhoto('Филадельфия Классик')
const photoPoke = getDishPhoto('Поке с лососем')
const photoVzuhRoll = getDishPhoto('Вжух ролл с лососем')

type StrategyId = 'lean' | 'balance' | 'stock'

interface StrategyPreset {
  id: StrategyId
  label: string
  philadelphiaQty: number
  onigiriQty: number
  californiaQty: number
  baseRevenueRub: number
  wastePct: string
  rollsTotal: number
  factoryTotal: number
  onigiriRisk: number
  californiaRisk: number
}

const strategyPresets: Record<StrategyId, StrategyPreset> = {
  lean: {
    id: 'lean',
    label: 'Меньше списаний',
    philadelphiaQty: 14,
    onigiriQty: 18,
    californiaQty: 11,
    baseRevenueRub: 141860,
    wastePct: '38,4%',
    rollsTotal: 196,
    factoryTotal: 274,
    onigiriRisk: 2,
    californiaRisk: 1,
  },
  balance: {
    id: 'balance',
    label: 'Баланс',
    philadelphiaQty: 18,
    onigiriQty: 22,
    californiaQty: 14,
    baseRevenueRub: 148420,
    wastePct: '42,7%',
    rollsTotal: 228,
    factoryTotal: 312,
    onigiriRisk: 1,
    californiaRisk: 0,
  },
  stock: {
    id: 'stock',
    label: 'Запас ходовых',
    philadelphiaQty: 22,
    onigiriQty: 26,
    californiaQty: 16,
    baseRevenueRub: 146190,
    wastePct: '46,8%',
    rollsTotal: 254,
    factoryTotal: 344,
    onigiriRisk: 0,
    californiaRisk: 0,
  },
}

const strategyList: Array<{ id: StrategyId; label: string }> = [
  { id: 'lean', label: 'Меньше списаний' },
  { id: 'balance', label: 'Баланс' },
  { id: 'stock', label: 'Запас ходовых' },
]

const preferredMotion = usePreferredReducedMotion()
const activeStrategy = ref<StrategyId>('balance')
const customDelta = ref(0)
const isConfirmed = ref(false)

const stageSurface = useTemplateRef<HTMLElement>('stageSurface')
let activeRun: GenerateRun | null = null

const preset = computed(() => strategyPresets[activeStrategy.value])

const philadelphiaQty = computed(() =>
  Math.max(8, preset.value.philadelphiaQty + customDelta.value),
)

const philadelphiaRisk = computed(() => {
  const qty = philadelphiaQty.value
  if (qty <= 13) return 4
  if (qty <= 15) return 3
  if (qty <= 17) return 2
  if (qty <= 20) return 1
  return 0
})

const maxRisk = computed(() =>
  Math.max(philadelphiaRisk.value, preset.value.onigiriRisk, preset.value.californiaRisk),
)

const isRiskExceeded = computed(() => maxRisk.value >= 3)

const estimatedRevenueRub = computed(() => {
  const delta = customDelta.value
  const shift = delta < 0 ? delta * 540 : Math.round(delta * 190 - Math.max(0, delta - 2) * 140)
  return preset.value.baseRevenueRub + shift
})

const formattedRevenue = computed(
  () => `${new Intl.NumberFormat('ru-RU').format(estimatedRevenueRub.value)} ₽`,
)

const rollsPortions = computed(() => preset.value.rollsTotal + customDelta.value)

function selectStrategy(id: StrategyId) {
  activeStrategy.value = id
  customDelta.value = 0
  isConfirmed.value = false
}

function stepPhiladelphia(delta: number) {
  const next = philadelphiaQty.value + delta
  if (next < 8 || next > 28) return
  customDelta.value += delta
  isConfirmed.value = false
}

function toggleConfirm() {
  isConfirmed.value = !isConfirmed.value
}

async function runGeneration() {
  if (preferredMotion.value === 'reduce') return
  await document.fonts.ready
  await nextTick()
  const el = stageSurface.value
  if (!el) return
  const run = generate(el, { variant: 'ui', mode: 'skeleton' })
  activeRun = run
  try {
    await run.finished
  } finally {
    if (activeRun === run) {
      activeRun = null
    }
  }
}

onMounted(() => {
  void runGeneration()
})

onBeforeUnmount(() => {
  if (activeRun) {
    activeRun.cancel()
    activeRun = null
  }
})
</script>

<template>
  <div class="hero-stage-shell">
    <div class="stage-viewport">
      <div
        ref="stageSurface"
        class="order-window"
        aria-label="Интерактивная модель заявки FreshCore"
      >
        <!-- Window Chrome -->
        <div class="win-bar">
          <div class="win-title">
            <span class="win-dots" aria-hidden="true"><i></i><i></i><i></i></span>
            <span class="win-name">FreshCore</span>
            <span class="win-sep">/</span>
            <span class="win-crumb">Заявка на завтра</span>
          </div>
          <div class="win-right">
            <span class="win-tag">single-batch-v1</span>
            <span class="win-status" :class="{ 'win-status--confirmed': isConfirmed }">
              <span
                class="lv2-dot"
                :class="isConfirmed ? 'lv2-dot--ok' : 'lv2-dot--warn'"
                aria-hidden="true"
              ></span>
              {{ isConfirmed ? 'Отправлено в 1С' : 'Черновик' }}
            </span>
          </div>
        </div>

        <!-- Workspace Body -->
        <div class="win-body">
          <!-- Main Order Pane -->
          <div class="win-main">
            <div class="win-main-head">
              <p class="win-label">СТРАТЕГИЯ · 20 СЦЕНАРИЕВ</p>
              <div class="lv2-seg" role="tablist" aria-label="Стратегия расчёта">
                <button
                  v-for="item in strategyList"
                  :key="item.id"
                  type="button"
                  role="tab"
                  class="lv2-seg-btn"
                  :class="{ 'lv2-seg-btn--active': activeStrategy === item.id }"
                  :aria-selected="activeStrategy === item.id"
                  @click="selectStrategy(item.id)"
                >
                  {{ item.label }}
                </button>
              </div>
            </div>

            <div class="sku-table" role="table" aria-label="Ключевые позиции заказа">
              <div class="sku-head" role="row">
                <span role="columnheader">Блюдо</span>
                <span role="columnheader">Цех</span>
                <span role="columnheader" class="col-right">Порции</span>
                <span role="columnheader" class="col-right">Риск</span>
              </div>

              <!-- Focal Row 1 (Interactive) -->
              <div class="sku-row sku-row--focal" role="row">
                <div class="sku-cell-name" role="cell">
                  <img
                    v-if="photoPhiladelphia"
                    class="sku-thumb"
                    :src="photoPhiladelphia"
                    alt=""
                    width="34"
                    height="34"
                  />
                  <div class="sku-title-wrap">
                    <strong>Филадельфия Классик</strong>
                    <span class="sku-hit">Ходовое</span>
                  </div>
                </div>
                <span class="sku-workshop" role="cell">Цех роллов</span>
                <div class="sku-stepper" role="cell">
                  <button
                    type="button"
                    class="step-btn"
                    aria-label="Уменьшить порции Филадельфия Классик"
                    @click="stepPhiladelphia(-1)"
                  >
                    <AppIcon name="minus" :size="12" />
                  </button>
                  <span class="step-val">{{ philadelphiaQty }}</span>
                  <button
                    type="button"
                    class="step-btn"
                    aria-label="Увеличить порции Филадельфия Классик"
                    @click="stepPhiladelphia(1)"
                  >
                    <AppIcon name="plus" :size="12" />
                  </button>
                </div>
                <div class="col-right" role="cell">
                  <span
                    class="risk-pill"
                    :class="philadelphiaRisk >= 3 ? 'risk-pill--high' : 'risk-pill--ok'"
                  >
                    {{ philadelphiaRisk }}/20
                  </span>
                </div>
              </div>

              <!-- Focal Row 2 -->
              <div class="sku-row" role="row">
                <div class="sku-cell-name" role="cell">
                  <img
                    v-if="photoPoke"
                    class="sku-thumb"
                    :src="photoPoke"
                    alt=""
                    width="34"
                    height="34"
                  />
                  <strong>Поке с лососем</strong>
                </div>
                <span class="sku-workshop" role="cell">Фабрика-кухня</span>
                <span class="sku-qty col-right" role="cell">{{ preset.onigiriQty }}</span>
                <div class="col-right" role="cell">
                  <span class="risk-pill risk-pill--ok">{{ preset.onigiriRisk }}/20</span>
                </div>
              </div>

              <!-- Focal Row 3 -->
              <div class="sku-row" role="row">
                <div class="sku-cell-name" role="cell">
                  <img
                    v-if="photoVzuhRoll"
                    class="sku-thumb"
                    :src="photoVzuhRoll"
                    alt=""
                    width="34"
                    height="34"
                  />
                  <strong>Вжух ролл с лососем</strong>
                </div>
                <span class="sku-workshop" role="cell">Цех роллов</span>
                <span class="sku-qty col-right" role="cell">{{ preset.californiaQty }}</span>
                <div class="col-right" role="cell">
                  <span class="risk-pill risk-pill--ok">{{ preset.californiaRisk }}/20</span>
                </div>
              </div>

              <!-- Quiet StageShow filler rows -->
              <div class="sku-filler-wrap" aria-hidden="true">
                <div class="sku-row sku-row--filler">
                  <span class="lv2-bar" style="width: 58%"></span>
                  <span class="lv2-bar lv2-bar--sm" style="width: 66%"></span>
                  <span class="lv2-bar lv2-bar--sm col-right-bar" style="width: 28px"></span>
                  <span class="lv2-bar lv2-bar--sm col-right-bar" style="width: 34px"></span>
                </div>
                <div class="sku-row sku-row--filler">
                  <span class="lv2-bar" style="width: 46%"></span>
                  <span class="lv2-bar lv2-bar--sm" style="width: 74%"></span>
                  <span class="lv2-bar lv2-bar--sm col-right-bar" style="width: 24px"></span>
                  <span class="lv2-bar lv2-bar--sm col-right-bar" style="width: 34px"></span>
                </div>
                <div class="sku-fade" aria-hidden="true"></div>
              </div>
            </div>
          </div>

          <!-- Right Summary Panel -->
          <aside class="win-summary" aria-label="Сводка по заявке">
            <div class="sum-block">
              <span class="sum-label">Прогноз выручки</span>
              <div class="sum-value-slot">
                <Transition name="lv2-num" mode="out-in">
                  <strong :key="formattedRevenue" class="sum-kpi">{{ formattedRevenue }}</strong>
                </Transition>
              </div>
              <span class="sum-sub">Списания по модели: {{ preset.wastePct }}</span>
            </div>

            <div class="sum-block">
              <span class="sum-label">Порог риска (макс. 2/20)</span>
              <div class="sum-risk-row">
                <span
                  class="lv2-dot"
                  :class="isRiskExceeded ? 'lv2-dot--risk' : 'lv2-dot--ok'"
                  aria-hidden="true"
                ></span>
                <span class="sum-risk-text" :class="{ 'sum-risk-text--high': isRiskExceeded }">
                  {{ maxRisk }}/20 · {{ isRiskExceeded ? 'Выше порога' : 'В норме' }}
                </span>
              </div>
            </div>

            <div class="sum-block">
              <span class="sum-label">Маршрутизация в 1С</span>
              <ul class="sum-workshops">
                <li>
                  <span>Цех роллов · 31</span>
                  <strong>{{ rollsPortions }} шт.</strong>
                </li>
                <li>
                  <span>Фабрика-кухня · 46</span>
                  <strong>{{ preset.factoryTotal }} шт.</strong>
                </li>
              </ul>
            </div>

            <button
              type="button"
              class="sum-confirm"
              :class="{ 'sum-confirm--done': isConfirmed }"
              @click="toggleConfirm"
            >
              <AppIcon :name="isConfirmed ? 'check' : 'arrow-right'" :size="14" />
              <span>{{ isConfirmed ? '2 заявки в 1С созданы' : 'Подтвердить заказ' }}</span>
            </button>
          </aside>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.hero-stage-shell {
  border-top: 1px solid var(--lv2-rail);
  background: var(--lv2-surface-subtle);
}

.stage-viewport {
  padding: clamp(16px, 2.6vw, 28px);
}

/* StageShow Window */
.order-window {
  border: 1px solid var(--lv2-border);
  border-radius: var(--lv2-radius-lg);
  background: var(--lv2-surface);
  overflow: hidden;
}

.win-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 16px;
  padding: 11px 16px;
  border-bottom: 1px solid var(--lv2-rail);
  background: var(--lv2-surface-subtle);
}

.win-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}

.win-dots {
  display: inline-flex;
  gap: 5px;
  margin-right: 4px;
}

.win-dots i {
  display: block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.12);
}

.win-name {
  font-weight: 600;
  color: var(--lv2-ink);
}

.win-sep {
  color: var(--lv2-faint);
}

.win-crumb {
  color: var(--lv2-muted);
}

.win-right {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}

.win-tag {
  color: var(--lv2-faint);
  font: 400 11.5px/1 var(--font-mono);
}

.win-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 9px;
  border-radius: var(--lv2-radius-pill);
  border: 1px solid var(--lv2-border);
  background: var(--lv2-surface);
  color: var(--lv2-ink-secondary);
  font-size: 12px;
  font-weight: 500;
}

.win-status--confirmed {
  border-color: rgba(21, 128, 61, 0.24);
  background: var(--lv2-signal-ok-tint);
  color: var(--lv2-signal-ok);
}

.win-body {
  display: grid;
  grid-template-columns: minmax(0, 1.85fr) minmax(248px, 0.95fr);
}

.win-main {
  padding: 18px 20px 0;
  border-right: 1px solid var(--lv2-rail);
}

.win-main-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 14px;
  margin-bottom: 16px;
}

.win-label {
  margin: 0;
  color: var(--lv2-muted);
  font: 500 10.5px/1.3 var(--font-mono);
  letter-spacing: 0.06em;
}

/* Order Table */
.sku-table {
  display: grid;
}

.sku-head,
.sku-row {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(0, 0.9fr) 92px 68px;
  align-items: center;
  gap: 12px;
}

.sku-head {
  padding: 0 10px 9px;
  border-bottom: 1px solid var(--lv2-rail);
  color: var(--lv2-faint);
  font: 500 11px/1.2 var(--font-mono);
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.sku-row {
  min-height: 48px;
  padding: 8px 10px;
  border-bottom: 1px solid var(--lv2-rail);
  font-size: 13.5px;
}

.sku-row--focal {
  background: var(--lv2-surface-subtle);
}

.sku-cell-name {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.sku-thumb {
  width: 34px;
  height: 34px;
  border-radius: 8px;
  object-fit: cover;
  border: 1px solid var(--lv2-border);
  flex: none;
  background: var(--lv2-surface-well);
}

.sku-title-wrap {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.sku-cell-name strong {
  font-weight: 500;
  color: var(--lv2-ink);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.sku-hit {
  padding: 1px 6px;
  border-radius: var(--lv2-radius-pill);
  border: 1px solid var(--lv2-border);
  background: var(--lv2-surface);
  color: var(--lv2-muted);
  font: 500 10.5px/1.4 var(--font-mono);
}

.sku-workshop {
  color: var(--lv2-muted);
  font-size: 12.5px;
  white-space: nowrap;
}

.sku-stepper {
  display: inline-flex;
  align-items: center;
  justify-self: end;
  gap: 4px;
  padding: 2px;
  border: 1px solid var(--lv2-border-strong);
  border-radius: var(--lv2-radius-pill);
  background: var(--lv2-surface);
}

.step-btn {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  color: var(--lv2-ink-secondary);
  transition: background-color var(--duration-quick) var(--ease-smooth-out);
}

.step-btn:hover {
  background: var(--lv2-surface-well);
  color: var(--lv2-ink);
}

.step-val {
  min-width: 24px;
  text-align: center;
  font: 500 13px/1 var(--font-mono);
  color: var(--lv2-ink);
}

.sku-qty {
  font: 500 13.5px/1 var(--font-mono);
  color: var(--lv2-ink);
}

.col-right {
  text-align: right;
  justify-self: end;
}

.col-right-bar {
  justify-self: end;
}

.risk-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 44px;
  padding: 2px 7px;
  border-radius: var(--lv2-radius-pill);
  font: 500 11.5px/1.4 var(--font-mono);
}

.risk-pill--ok {
  background: var(--lv2-signal-ok-tint);
  color: var(--lv2-signal-ok);
}

.risk-pill--high {
  background: var(--lv2-signal-risk-tint);
  color: var(--lv2-signal-risk);
}

/* Quiet filler continuation with soft fade crop */
.sku-filler-wrap {
  position: relative;
}

.sku-row--filler {
  min-height: 42px;
  border-bottom-color: rgba(0, 0, 0, 0.04);
}

.sku-row--filler:last-of-type {
  border-bottom: 0;
}

.sku-fade {
  position: absolute;
  inset: 0;
  background: linear-gradient(to bottom, rgba(255, 255, 255, 0) 15%, var(--lv2-surface) 95%);
  pointer-events: none;
}

/* Right Summary */
.win-summary {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 16px;
  padding: 18px 20px;
  background: var(--lv2-surface-subtle);
}

.sum-block {
  display: grid;
  gap: 5px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--lv2-rail);
}

.sum-block:last-of-type {
  padding-bottom: 0;
  border-bottom: 0;
}

.sum-label {
  color: var(--lv2-muted);
  font: 500 11px/1.3 var(--font-mono);
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.sum-value-slot {
  min-height: 34px;
  display: flex;
  align-items: baseline;
}

.sum-kpi {
  font-size: 28px;
  font-weight: 500;
  line-height: 1.1;
  letter-spacing: -0.03em;
  color: var(--lv2-ink);
}

.sum-sub {
  color: var(--lv2-muted);
  font-size: 12.5px;
}

.sum-risk-row {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  margin-top: 2px;
}

.sum-risk-text {
  font-size: 13px;
  font-weight: 500;
  color: var(--lv2-signal-ok);
}

.sum-risk-text--high {
  color: var(--lv2-signal-risk);
}

.sum-workshops {
  display: grid;
  gap: 6px;
  margin: 2px 0 0;
  padding: 0;
  list-style: none;
  font-size: 13px;
}

.sum-workshops li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: var(--lv2-ink-secondary);
}

.sum-workshops strong {
  font: 500 12.5px/1 var(--font-mono);
  color: var(--lv2-ink);
}

.sum-confirm {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  width: 100%;
  min-height: 38px;
  padding: 0 14px;
  border-radius: var(--lv2-radius-pill);
  background: var(--lv2-primary);
  color: var(--lv2-primary-ink);
  font-size: 13px;
  font-weight: 500;
  transition:
    background-color var(--duration-quick) var(--ease-smooth-out),
    color var(--duration-quick) var(--ease-smooth-out),
    transform var(--duration-micro) var(--ease-smooth-out);
}

.sum-confirm:hover {
  background: var(--lv2-primary-hover);
}

.sum-confirm--done {
  background: var(--lv2-signal-ok);
  color: #ffffff;
}

.sum-confirm--done:hover {
  background: #166534;
}

.sum-confirm:active {
  transform: scale(0.98);
}

@media (max-width: 900px) {
  .win-body {
    grid-template-columns: 1fr;
  }

  .win-main {
    border-right: 0;
    border-bottom: 1px solid var(--lv2-rail);
  }
}

@media (max-width: 600px) {
  .stage-viewport {
    padding: 12px;
  }

  .win-main {
    padding: 12px 10px 0;
  }

  .sku-head,
  .sku-row {
    grid-template-columns: minmax(0, 1fr) 74px 46px;
    gap: 6px;
    padding-inline: 6px;
  }

  .step-btn {
    width: 20px;
    height: 20px;
  }

  .step-val {
    min-width: 20px;
    font-size: 12px;
  }

  .risk-pill {
    min-width: 38px;
    padding: 2px 5px;
    font-size: 11px;
  }

  .sku-head > :nth-child(2),
  .sku-row > :nth-child(2) {
    display: none;
  }

  .win-tag {
    display: none;
  }
}
</style>
