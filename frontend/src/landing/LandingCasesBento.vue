<script setup lang="ts">
import { computed, ref } from 'vue'
import { getDishPhoto } from '../orders/dishMedia'

const photos = {
  philadelphia: getDishPhoto('Филадельфия Классик'),
  vzuhRoll: getDishPhoto('Вжух ролл с лососем'),
  california: getDishPhoto('Калифорния Классик'),
  poke: getDishPhoto('Поке с лососем'),
  tomYum: getDishPhoto('Суп Том Ям'),
  sandwich: getDishPhoto('Сэндвич с креветками'),
}

/* Case 01: 20-scenario risk threshold */
type RiskCaseId = 'lean' | 'balance' | 'stock'
const riskCase = ref<RiskCaseId>('balance')
const riskCases: Record<
  RiskCaseId,
  { label: string; misses: number; badge: string; excluded: boolean; qty: number }
> = {
  lean: {
    label: 'Меньше списаний',
    misses: 3,
    badge: 'Исключён',
    excluded: true,
    qty: 14,
  },
  balance: {
    label: 'Баланс',
    misses: 1,
    badge: 'Рекомендован',
    excluded: false,
    qty: 18,
  },
  stock: {
    label: 'Запас ходовых',
    misses: 0,
    badge: 'В норме',
    excluded: false,
    qty: 22,
  },
}
const activeRisk = computed(() => riskCases[riskCase.value])

/* Case 02: 77 dishes -> 2 workshops & 1C */
type WorkshopFilter = 'all' | 'rolls' | 'factory'
const workshopFilter = ref<WorkshopFilter>('all')

/* Case 03: Real demand factors (weather, calendar, paydays) */
const activeFactors = ref({
  friday: true,
  rain: false,
  payday: true,
})

function toggleFactor(key: 'friday' | 'rain' | 'payday') {
  activeFactors.value[key] = !activeFactors.value[key]
}

const factorMultiplier = computed(() => {
  let mult = 1
  if (activeFactors.value.friday) mult += 0.18
  if (activeFactors.value.rain) mult -= 0.12
  if (activeFactors.value.payday) mult += 0.14
  return mult
})

const forecastPortions = computed(() => Math.round(16 * factorMultiplier.value))

const forecastDeltaLabel = computed(() => {
  const pct = Math.round((factorMultiplier.value - 1) * 100)
  if (pct > 0) return `+${pct}% к базе`
  if (pct < 0) return `${pct}% к базе`
  return 'базовый день'
})

// Hourly demand profile (09:00 -> 22:00) mapped to SVG coordinates (width 280, height 88)
const baseProfile = [10, 18, 34, 58, 46, 38, 52, 72, 64, 30]
const curvePoints = computed(() => {
  const m = factorMultiplier.value
  return baseProfile.map((val, idx) => {
    const x = Math.round((idx / (baseProfile.length - 1)) * 280)
    const scaled = Math.min(96, Math.max(8, val * m))
    const y = Math.round(84 - (scaled / 100) * 74)
    return { x, y }
  })
})

const linePath = computed(() =>
  curvePoints.value.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x},${p.y}`).join(' '),
)

const areaPath = computed(() => `${linePath.value} L280,88 L0,88 Z`)

const basePath = computed(() =>
  baseProfile
    .map((val, idx) => {
      const x = Math.round((idx / (baseProfile.length - 1)) * 280)
      const y = Math.round(84 - (val / 100) * 74)
      return `${idx === 0 ? 'M' : 'L'}${x},${y}`
    })
    .join(' '),
)

/* Case 04: Post-sales reconciliation */
type ReconDishId = 'philadelphia' | 'poke'
const reconDish = ref<ReconDishId>('philadelphia')
const reconData: Record<
  ReconDishId,
  {
    name: string
    photo: string | null
    ordered: number
    delivered: number
    shortfall: number
    sold: number
    writeoff: number
  }
> = {
  philadelphia: {
    name: 'Филадельфия Классик',
    photo: photos.philadelphia,
    ordered: 18,
    delivered: 16,
    shortfall: 2,
    sold: 15,
    writeoff: 1,
  },
  poke: {
    name: 'Поке с лососем',
    photo: photos.poke,
    ordered: 22,
    delivered: 22,
    shortfall: 0,
    sold: 21,
    writeoff: 1,
  },
}
const activeRecon = computed(() => reconData[reconDish.value])
</script>

<template>
  <section id="scenarios" class="lv2-section-wrap" aria-labelledby="scenarios-title">
    <div class="lv2-rail lv2-crosshair-top">
      <div class="bento-header">
        <div>
          <p class="lv2-kicker">КАК РАБОТАЕТ СИСТЕМА</p>
          <h2 id="scenarios-title" class="lv2-h2">Четыре задачи ежедневного заказа</h2>
        </div>
        <p class="bento-lead">
          Каждое правило проверяется на сервере до отправки заявок — без ручных таблиц и скрытых
          допущений.
        </p>
      </div>

      <div class="bento-grid">
        <!-- CASE 01: Dish photo + oversized risk gauge + 20-scenario strip -->
        <article class="bento-cell">
          <div class="cell-stage">
            <div class="stage-card">
              <div class="stage-top-pills" role="group" aria-label="Сравнение стратегий по риску">
                <button
                  v-for="(item, id) in riskCases"
                  :key="id"
                  type="button"
                  class="mini-chip"
                  :class="{ 'mini-chip--active': riskCase === id }"
                  @click="riskCase = id as RiskCaseId"
                >
                  {{ item.label }}
                </button>
              </div>

              <div class="risk-hero-row">
                <div class="dish-hero">
                  <img
                    v-if="photos.philadelphia"
                    class="dish-photo-lg"
                    :src="photos.philadelphia"
                    alt="Филадельфия Классик"
                    width="52"
                    height="52"
                  />
                  <div class="dish-meta">
                    <strong>Филадельфия</strong>
                    <span>{{ activeRisk.qty }} порций</span>
                  </div>
                </div>

                <div class="risk-readout">
                  <strong
                    class="focal-num"
                    :class="activeRisk.excluded ? 'focal-num--risk' : 'focal-num--ok'"
                  >
                    {{ activeRisk.misses }}/20
                  </strong>
                  <span
                    class="mini-badge"
                    :class="activeRisk.excluded ? 'mini-badge--risk' : 'mini-badge--ok'"
                  >
                    {{ activeRisk.badge }}
                  </span>
                </div>
              </div>

              <div class="risk-dots" aria-hidden="true">
                <span
                  v-for="idx in 20"
                  :key="idx"
                  class="r-dot"
                  :class="{
                    'r-dot--miss': idx <= activeRisk.misses,
                    'r-dot--excluded': activeRisk.excluded && idx <= activeRisk.misses,
                    'r-dot--threshold': idx === 2,
                  }"
                ></span>
              </div>
            </div>
          </div>

          <div class="cell-copy">
            <span class="cell-tag">
              <span class="lv2-dot lv2-dot--ok" aria-hidden="true"></span>
              01 · ПОРОГ РИСКА
            </span>
            <h3>Три стратегии и порог 2/20</h3>
            <p>
              Все варианты проверяются на 20 сценариях спроса. При риске 3/20 по ходовому блюду
              вариант исключается из рекомендации.
            </p>
          </div>
        </article>

        <!-- CASE 02: Real dish photo piles splitting into 2 workshops -> 1C -->
        <article class="bento-cell">
          <div class="cell-stage">
            <div class="stage-card">
              <div class="stage-top-row">
                <div class="stage-top-pills" role="group" aria-label="Фильтр цеха">
                  <button
                    type="button"
                    class="mini-chip"
                    :class="{ 'mini-chip--active': workshopFilter === 'all' }"
                    @click="workshopFilter = 'all'"
                  >
                    Все (77)
                  </button>
                  <button
                    type="button"
                    class="mini-chip"
                    :class="{ 'mini-chip--active': workshopFilter === 'rolls' }"
                    @click="workshopFilter = 'rolls'"
                  >
                    Цех роллов
                  </button>
                  <button
                    type="button"
                    class="mini-chip"
                    :class="{ 'mini-chip--active': workshopFilter === 'factory' }"
                    @click="workshopFilter = 'factory'"
                  >
                    Фабрика
                  </button>
                </div>
                <span class="mini-badge mini-badge--ok">1С · OK</span>
              </div>

              <div class="workshop-split">
                <div
                  class="ws-card"
                  :class="{
                    'ws-card--active': workshopFilter === 'rolls',
                    'ws-card--dim': workshopFilter === 'factory',
                  }"
                >
                  <div class="photo-stack" aria-hidden="true">
                    <img v-if="photos.philadelphia" :src="photos.philadelphia" alt="" />
                    <img v-if="photos.vzuhRoll" :src="photos.vzuhRoll" alt="" />
                    <img v-if="photos.california" :src="photos.california" alt="" />
                  </div>
                  <div class="ws-info">
                    <strong>Цех роллов</strong>
                    <span>31 блюдо → заявка #1</span>
                  </div>
                </div>

                <div
                  class="ws-card"
                  :class="{
                    'ws-card--active': workshopFilter === 'factory',
                    'ws-card--dim': workshopFilter === 'rolls',
                  }"
                >
                  <div class="photo-stack" aria-hidden="true">
                    <img v-if="photos.poke" :src="photos.poke" alt="" />
                    <img v-if="photos.tomYum" :src="photos.tomYum" alt="" />
                    <img v-if="photos.sandwich" :src="photos.sandwich" alt="" />
                  </div>
                  <div class="ws-info">
                    <strong>Фабрика-кухня</strong>
                    <span>46 блюд → заявка #2</span>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div class="cell-copy">
            <span class="cell-tag">
              <span class="lv2-dot lv2-dot--ok" aria-hidden="true"></span>
              02 · МАРШРУТИЗАЦИЯ 1С
            </span>
            <h3>77 блюд → два цеха и 1С</h3>
            <p>
              Заказ делится по справочнику цехов на дату поставки. Нулевые позиции отсеиваются, а
              повторная отправка не создаёт дублей.
            </p>
          </div>
        </article>

        <!-- CASE 03: Real Demand Factors (Weather, Calendar, Paydays) + live SVG curve -->
        <article class="bento-cell">
          <div class="cell-stage">
            <div class="stage-card">
              <div class="stage-top-row">
                <div class="stage-top-pills" role="group" aria-label="Факторы спроса">
                  <button
                    type="button"
                    class="mini-chip"
                    :class="{ 'mini-chip--active': activeFactors.friday }"
                    @click="toggleFactor('friday')"
                  >
                    Пятница
                  </button>
                  <button
                    type="button"
                    class="mini-chip"
                    :class="{ 'mini-chip--active': activeFactors.rain }"
                    @click="toggleFactor('rain')"
                  >
                    Дождь +8°
                  </button>
                  <button
                    type="button"
                    class="mini-chip"
                    :class="{ 'mini-chip--active': activeFactors.payday }"
                    @click="toggleFactor('payday')"
                  >
                    Зарплата 25-е
                  </button>
                </div>
                <strong class="curve-kpi">{{ forecastPortions }} шт.</strong>
              </div>

              <div class="curve-wrap">
                <svg
                  class="demand-svg"
                  viewBox="0 0 280 88"
                  preserveAspectRatio="none"
                  aria-hidden="true"
                >
                  <defs>
                    <linearGradient id="lv2-curve-fill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stop-color="#15803d" stop-opacity="0.22" />
                      <stop offset="100%" stop-color="#15803d" stop-opacity="0.02" />
                    </linearGradient>
                  </defs>
                  <path class="curve-base" :d="basePath" />
                  <path class="curve-area" :d="areaPath" />
                  <path class="curve-line" :d="linePath" />
                </svg>
                <div class="curve-axis">
                  <span>09:00</span>
                  <span class="curve-delta">{{ forecastDeltaLabel }}</span>
                  <span>22:00</span>
                </div>
              </div>
            </div>
          </div>

          <div class="cell-copy">
            <span class="cell-tag">
              <span class="lv2-dot lv2-dot--ok" aria-hidden="true"></span>
              03 · ФАКТОРЫ СПРОСА
            </span>
            <h3>Погода, календарь и выплаты</h3>
            <p>
              Модель учитывает день недели, праздники, дни зарплат и погоду во Владивостоке,
              корректируя прогноз по каждой позиции.
            </p>
          </div>
        </article>

        <!-- CASE 04: Visual shift reconciliation with dish photo + vertical bars -->
        <article class="bento-cell">
          <div class="cell-stage">
            <div class="stage-card">
              <div class="stage-top-row">
                <div class="stage-top-pills" role="group" aria-label="Выбор блюда для сверки">
                  <button
                    type="button"
                    class="mini-chip"
                    :class="{ 'mini-chip--active': reconDish === 'philadelphia' }"
                    @click="reconDish = 'philadelphia'"
                  >
                    Филадельфия
                  </button>
                  <button
                    type="button"
                    class="mini-chip"
                    :class="{ 'mini-chip--active': reconDish === 'poke' }"
                    @click="reconDish = 'poke'"
                  >
                    Поке с лососем
                  </button>
                </div>
                <span v-if="activeRecon.shortfall > 0" class="mini-badge mini-badge--risk">
                  −{{ activeRecon.shortfall }} недопоставка
                </span>
                <span v-else class="mini-badge mini-badge--ok">Довезено 100%</span>
              </div>

              <div class="recon-visual">
                <img
                  v-if="activeRecon.photo"
                  class="dish-photo-lg"
                  :src="activeRecon.photo"
                  :alt="activeRecon.name"
                  width="52"
                  height="52"
                />

                <div class="recon-bars">
                  <div class="rb-col">
                    <span class="rb-val">{{ activeRecon.ordered }}</span>
                    <div class="rb-track">
                      <span class="rb-fill rb-fill--plan" style="height: 100%"></span>
                    </div>
                    <span class="rb-lbl">План</span>
                  </div>

                  <div class="rb-col">
                    <span class="rb-val">{{ activeRecon.delivered }}</span>
                    <div class="rb-track">
                      <span
                        class="rb-fill rb-fill--deliv"
                        :style="{
                          height: `${Math.round((activeRecon.delivered / activeRecon.ordered) * 100)}%`,
                        }"
                      ></span>
                    </div>
                    <span class="rb-lbl">Факт</span>
                  </div>

                  <div class="rb-col">
                    <span class="rb-val">{{ activeRecon.sold }}</span>
                    <div class="rb-track">
                      <span
                        class="rb-fill rb-fill--sold"
                        :style="{
                          height: `${Math.round((activeRecon.sold / activeRecon.ordered) * 100)}%`,
                        }"
                      ></span>
                    </div>
                    <span class="rb-lbl">Продано</span>
                  </div>

                  <div class="rb-col">
                    <span class="rb-val">{{ activeRecon.writeoff }}</span>
                    <div class="rb-track">
                      <span
                        class="rb-fill rb-fill--wo"
                        :style="{
                          height: `${Math.max(12, Math.round((activeRecon.writeoff / activeRecon.ordered) * 100))}%`,
                        }"
                      ></span>
                    </div>
                    <span class="rb-lbl">Списано</span>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div class="cell-copy">
            <span class="cell-tag">
              <span class="lv2-dot lv2-dot--risk" aria-hidden="true"></span>
              04 · СВЕРКА СМЕНЫ
            </span>
            <h3>План заказа против факта</h3>
            <p>
              После продаж отчёт разделяет недопоставку цеха, фактические продажи и списания — не
              меняя подтверждённый заказ.
            </p>
          </div>
        </article>
      </div>
    </div>
  </section>
</template>

<style scoped>
.bento-header {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(0, 0.9fr);
  align-items: end;
  gap: 16px 36px;
  padding: clamp(32px, 4.5vw, 52px) clamp(18px, 3vw, 36px) clamp(24px, 3.2vw, 36px);
  border-bottom: 1px solid var(--lv2-rail);
}

.bento-header .lv2-h2 {
  margin-top: 8px;
}

.bento-lead {
  margin: 0;
  color: var(--lv2-muted);
  font-size: 14.5px;
  line-height: 1.52;
  max-width: 46ch;
  justify-self: end;
  text-wrap: pretty;
}

.bento-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.bento-cell {
  display: flex;
  flex-direction: column;
  background: var(--lv2-surface);
  border-bottom: 1px solid var(--lv2-rail);
}

.bento-cell:nth-child(odd) {
  border-right: 1px solid var(--lv2-rail);
}

.bento-cell:nth-last-child(-n + 2) {
  border-bottom: 0;
}

/* Distinct technical dot-grid stage separating visuals clearly from copy below */
.cell-stage {
  padding: clamp(20px, 2.8vw, 30px);
  background-color: #f4f4f6;
  background-image: radial-gradient(rgba(0, 0, 0, 0.09) 0.8px, transparent 0.8px);
  background-size: 14px 14px;
  border-bottom: 1px solid var(--lv2-rail);
  height: 256px;
  display: flex;
  align-items: center;
}

.stage-card {
  width: 100%;
  border: 1px solid rgba(0, 0, 0, 0.08);
  border-radius: 14px;
  background: var(--lv2-surface);
  box-shadow: 0 2px 10px -4px rgba(0, 0, 0, 0.06);
  padding: 16px 18px;
  display: grid;
  gap: 14px;
}

.stage-top-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.stage-top-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.mini-chip {
  padding: 4px 10px;
  border-radius: var(--lv2-radius-pill);
  border: 1px solid var(--lv2-border);
  background: var(--lv2-surface);
  color: var(--lv2-muted);
  font-size: 11.5px;
  font-weight: 500;
  transition:
    background-color var(--duration-quick) var(--ease-smooth-out),
    color var(--duration-quick) var(--ease-smooth-out),
    border-color var(--duration-quick) var(--ease-smooth-out);
}

.mini-chip:hover {
  color: var(--lv2-ink);
  border-color: var(--lv2-border-strong);
}

.mini-chip--active {
  background: var(--lv2-ink);
  border-color: var(--lv2-ink);
  color: var(--lv2-primary-ink);
}

.mini-chip--active:hover {
  color: var(--lv2-primary-ink);
}

.mini-badge {
  padding: 3px 9px;
  border-radius: var(--lv2-radius-pill);
  font: 500 11px/1.3 var(--font-mono);
  white-space: nowrap;
}

.mini-badge--ok {
  background: var(--lv2-signal-ok-tint);
  color: var(--lv2-signal-ok);
}

.mini-badge--risk {
  background: var(--lv2-signal-risk-tint);
  color: var(--lv2-signal-risk);
}

/* Shared dish photo styling */
.dish-photo-lg {
  width: 52px;
  height: 52px;
  border-radius: 12px;
  object-fit: cover;
  border: 1px solid var(--lv2-border);
  flex: none;
  background: var(--lv2-surface-well);
}

/* Case 01: Dish + Risk */
.risk-hero-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.dish-hero {
  display: flex;
  align-items: center;
  gap: 12px;
}

.dish-meta {
  display: grid;
  gap: 3px;
}

.dish-meta strong {
  font-size: 14.5px;
  font-weight: 500;
  color: var(--lv2-ink);
}

.dish-meta span {
  font: 400 12px/1 var(--font-mono);
  color: var(--lv2-muted);
}

.risk-readout {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 4px;
}

.focal-num {
  font: 600 28px/1 var(--font-mono);
  letter-spacing: -0.04em;
}

.focal-num--ok {
  color: var(--lv2-signal-ok);
}

.focal-num--risk {
  color: var(--lv2-signal-risk);
}

.risk-dots {
  display: grid;
  grid-template-columns: repeat(10, minmax(0, 1fr));
  gap: 5px;
  padding: 9px;
  border-radius: 9px;
  background: var(--lv2-surface-subtle);
  border: 1px solid var(--lv2-rail);
}

.r-dot {
  height: 10px;
  border-radius: 3px;
  background: rgba(21, 128, 61, 0.2);
  transition: background-color var(--duration-fast) var(--ease-smooth-out);
}

.r-dot--miss {
  background: var(--lv2-signal-warn);
}

.r-dot--excluded {
  background: var(--lv2-signal-risk);
}

.r-dot--threshold {
  box-shadow: 2.5px 0 0 0 rgba(0, 0, 0, 0.3);
}

/* Case 02: Photo stacks -> 2 workshops */
.workshop-split {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.ws-card {
  display: grid;
  gap: 12px;
  padding: 13px;
  border-radius: 11px;
  border: 1px solid var(--lv2-border);
  background: var(--lv2-surface-subtle);
  transition:
    opacity var(--duration-quick) var(--ease-smooth-out),
    border-color var(--duration-quick) var(--ease-smooth-out),
    background-color var(--duration-quick) var(--ease-smooth-out);
}

.ws-card--active {
  border-color: var(--lv2-signal-ok);
  background: var(--lv2-signal-ok-tint);
}

.ws-card--dim {
  opacity: 0.34;
}

.photo-stack {
  display: flex;
  align-items: center;
}

.photo-stack img {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  object-fit: cover;
  border: 2px solid var(--lv2-surface);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.12);
}

.photo-stack img + img {
  margin-left: -10px;
}

.ws-info {
  display: grid;
  gap: 3px;
}

.ws-info strong {
  font-size: 13.5px;
  font-weight: 500;
  color: var(--lv2-ink);
}

.ws-info span {
  font: 400 11.5px/1.2 var(--font-mono);
  color: var(--lv2-muted);
}

/* Case 03: Interactive Demand Curve SVG */
.curve-kpi {
  font: 600 18px/1 var(--font-mono);
  color: var(--lv2-signal-ok);
  white-space: nowrap;
}

.curve-wrap {
  display: grid;
  gap: 6px;
}

.demand-svg {
  display: block;
  width: 100%;
  height: 88px;
  border-radius: 8px;
  background: var(--lv2-surface-subtle);
  border: 1px solid var(--lv2-rail);
}

.curve-base {
  fill: none;
  stroke: rgba(0, 0, 0, 0.16);
  stroke-width: 1.5;
  stroke-dasharray: 4 4;
}

.curve-area {
  fill: url(#lv2-curve-fill);
  transition: d var(--duration-medium) var(--ease-smooth-out);
}

.curve-line {
  fill: none;
  stroke: var(--lv2-signal-ok);
  stroke-width: 2.25;
  stroke-linecap: round;
  stroke-linejoin: round;
  transition: d var(--duration-medium) var(--ease-smooth-out);
}

.curve-axis {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font: 400 11px/1 var(--font-mono);
  color: var(--lv2-faint);
}

.curve-delta {
  color: var(--lv2-ink-secondary);
  font-weight: 500;
}

/* Case 04: Visual vertical bars reconciliation */
.recon-visual {
  display: flex;
  align-items: flex-end;
  gap: 18px;
}

.recon-bars {
  flex: 1;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  align-items: end;
}

.rb-col {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 5px;
}

.rb-val {
  font: 600 12px/1 var(--font-mono);
  color: var(--lv2-ink);
}

.rb-track {
  width: 100%;
  height: 68px;
  border-radius: 6px;
  background: var(--lv2-surface-well);
  display: flex;
  align-items: flex-end;
  overflow: hidden;
}

.rb-fill {
  width: 100%;
  border-radius: 6px;
  transition: height var(--duration-medium) var(--ease-smooth-out);
}

.rb-fill--plan {
  background: #d4d4d8;
}

.rb-fill--deliv {
  background: #0d0d0d;
}

.rb-fill--sold {
  background: var(--lv2-signal-ok);
}

.rb-fill--wo {
  background: var(--lv2-signal-risk);
}

.rb-lbl {
  font-size: 11px;
  color: var(--lv2-muted);
}

/* Copy — uniform height & clean separation */
.cell-copy {
  flex: 1;
  display: grid;
  align-content: start;
  gap: 8px;
  padding: 24px clamp(18px, 2.6vw, 28px) 28px;
}

.cell-tag {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--lv2-muted);
  font: 500 11px/1 var(--font-mono);
  letter-spacing: 0.05em;
}

.cell-copy h3 {
  margin: 2px 0 0;
  color: var(--lv2-ink);
  font-size: 17.5px;
  font-weight: 500;
  line-height: 1.25;
  letter-spacing: -0.018em;
}

.cell-copy p {
  margin: 0;
  color: var(--lv2-muted);
  font-size: 14px;
  line-height: 1.5;
  text-wrap: pretty;
}

@media (max-width: 860px) {
  .bento-header {
    grid-template-columns: 1fr;
  }

  .bento-lead {
    justify-self: start;
  }

  .bento-grid {
    grid-template-columns: 1fr;
  }

  .bento-cell:nth-child(odd) {
    border-right: 0;
  }

  .bento-cell:nth-last-child(-n + 2) {
    border-bottom: 1px solid var(--lv2-rail);
  }

  .bento-cell:last-child {
    border-bottom: 0;
  }

  .cell-stage {
    height: auto;
    min-height: 224px;
  }
}

@media (max-width: 520px) {
  .workshop-split {
    grid-template-columns: 1fr;
  }

  .recon-visual .dish-photo-lg {
    display: none;
  }
}
</style>
