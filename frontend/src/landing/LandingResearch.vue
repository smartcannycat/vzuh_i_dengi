<script setup lang="ts">
import { computed, ref } from 'vue'

type ScenarioId = 'base' | 'weak' | 'strong'

interface ScenarioMetrics {
  id: ScenarioId
  label: string
  vsAsIsPct: string
  vsBasePct: string
  fillModelPct: string
  fillAsIsPct: string
  osaModelPct: string
  osaAsIsPct: string
  osaDeltaPp: string
  wasteModelPct: string
  wasteBasePct: string
  losses: Array<{ label: string; valuePct: number; model?: boolean }>
}

const scenarios: Record<ScenarioId, ScenarioMetrics> = {
  base: {
    id: 'base',
    label: 'Базовый сценарий',
    vsAsIsPct: '−29,3%',
    vsBasePct: '−8,9%',
    fillModelPct: '88,4%',
    fillAsIsPct: '79,9%',
    osaModelPct: '83,8%',
    osaAsIsPct: '72,2%',
    osaDeltaPp: '+11,6 п.п.',
    wasteModelPct: '42,7%',
    wasteBasePct: '45,6%',
    losses: [
      { label: 'Прежние заказы вручную', valuePct: 100 },
      { label: 'Среднее по дням недели', valuePct: 77.5 },
      { label: 'FreshCore', valuePct: 70.7, model: true },
    ],
  },
  weak: {
    id: 'weak',
    label: 'Спокойный спрос',
    vsAsIsPct: '−29,6%',
    vsBasePct: '−10,0%',
    fillModelPct: '88,8%',
    fillAsIsPct: '80,5%',
    osaModelPct: '84,0%',
    osaAsIsPct: '72,4%',
    osaDeltaPp: '+11,6 п.п.',
    wasteModelPct: '42,5%',
    wasteBasePct: '45,7%',
    losses: [
      { label: 'Прежние заказы вручную', valuePct: 100 },
      { label: 'Среднее по дням недели', valuePct: 78.2 },
      { label: 'FreshCore', valuePct: 70.4, model: true },
    ],
  },
  strong: {
    id: 'strong',
    label: 'Сильные колебания',
    vsAsIsPct: '−30,3%',
    vsBasePct: '−10,0%',
    fillModelPct: '88,3%',
    fillAsIsPct: '79,5%',
    osaModelPct: '83,7%',
    osaAsIsPct: '71,9%',
    osaDeltaPp: '+11,8 п.п.',
    wasteModelPct: '42,7%',
    wasteBasePct: '45,9%',
    losses: [
      { label: 'Прежние заказы вручную', valuePct: 100 },
      { label: 'Среднее по дням недели', valuePct: 77.4 },
      { label: 'FreshCore', valuePct: 69.7, model: true },
    ],
  },
}

const scenarioList: Array<{ id: ScenarioId; label: string }> = [
  { id: 'base', label: 'Базовый' },
  { id: 'weak', label: 'Спокойный' },
  { id: 'strong', label: 'Пиковый' },
]

const selectedScenario = ref<ScenarioId>('base')
const active = computed(() => scenarios[selectedScenario.value])
const lossScale = 100
const formatPct = new Intl.NumberFormat('ru-RU', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
})
</script>

<template>
  <section id="results" class="lv2-section-wrap" aria-labelledby="results-title">
    <div class="lv2-rail lv2-crosshair-top">
      <div class="results-header">
        <div>
          <p class="lv2-kicker">ГОДОВАЯ МОДЕЛЬ ТОЧКИ · 2026</p>
          <h2 id="results-title" class="lv2-h2">Что получилось в расчёте</h2>
        </div>

        <div class="lv2-seg" role="tablist" aria-label="Сценарий расчёта">
          <button
            v-for="item in scenarioList"
            :key="item.id"
            type="button"
            role="tab"
            class="lv2-seg-btn"
            :class="{ 'lv2-seg-btn--active': selectedScenario === item.id }"
            :aria-selected="selectedScenario === item.id"
            @click="selectedScenario = item.id"
          >
            {{ item.label }}
          </button>
        </div>
      </div>

      <div class="results-main">
        <div class="results-kpi-cell">
          <div class="kpi-tags">
            <span class="kpi-tag kpi-tag--ok">
              <span class="lv2-dot lv2-dot--ok" aria-hidden="true"></span>
              {{ active.vsBasePct }} к дням недели
            </span>
            <span class="kpi-tag">{{ active.osaDeltaPp }} наличия на полке</span>
          </div>

          <div class="kpi-giant-slot">
            <Transition name="lv2-num" mode="out-in">
              <p :key="active.vsAsIsPct" class="kpi-giant">{{ active.vsAsIsPct }}</p>
            </Transition>
          </div>

          <p class="kpi-context">
            Меньше суммарных потерь от дефицита и списаний относительно прежних заказов вручную при
            полном соблюдении правил цехов.
          </p>
        </div>

        <figure id="research" class="loss-chart">
          <figcaption class="loss-chart-head">
            <h3>Индекс потерь от дефицита и излишков, %</h3>
            <span class="loss-subtitle">{{ active.label }}</span>
          </figcaption>

          <dl class="loss-list">
            <div
              v-for="loss in active.losses"
              :key="loss.label"
              class="loss-row"
              :class="{ 'loss-row--model': loss.model }"
            >
              <dt>{{ loss.label }}</dt>
              <dd>{{ loss.valuePct === 100 ? '100%' : `${formatPct.format(loss.valuePct)}%` }}</dd>
              <div class="loss-track" aria-hidden="true">
                <span
                  class="loss-bar"
                  :style="{ transform: `scaleX(${loss.valuePct / lossScale})` }"
                ></span>
              </div>
            </div>
          </dl>
        </figure>
      </div>

      <dl class="stats-strip">
        <div class="stat-cell">
          <dt class="stat-value">
            <Transition name="lv2-num" mode="out-in">
              <strong :key="active.fillModelPct">{{ active.fillModelPct }}</strong>
            </Transition>
            <span class="stat-delta stat-delta--ok">было {{ active.fillAsIsPct }}</span>
          </dt>
          <dd class="stat-desc">
            Спроса покрыто в порциях, списания снижены до {{ active.wasteModelPct }} (против
            {{ active.wasteBasePct }} в простом прогнозе).
          </dd>
        </div>

        <div class="stat-cell">
          <dt class="stat-value">
            <Transition name="lv2-num" mode="out-in">
              <strong :key="active.osaModelPct">{{ active.osaModelPct }}</strong>
            </Transition>
            <span class="stat-delta">{{ active.osaDeltaPp }}</span>
          </dt>
          <dd class="stat-desc">
            Доступность блюд на витрине в течение дня — выше прежних {{ active.osaAsIsPct }} за счёт
            точного распределения по позициям.
          </dd>
        </div>

        <div class="stat-cell">
          <dt class="stat-value">
            <strong>77 блюд</strong>
            <span class="stat-delta">2 цеха</span>
          </dt>
          <dd class="stat-desc">
            31 позиция цеха роллов и 46 блюд фабрики-кухни в ежедневном расчёте поставки на завтра.
          </dd>
        </div>
      </dl>
    </div>
  </section>
</template>

<style scoped>
.results-header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px 24px;
  padding: clamp(32px, 4.5vw, 52px) clamp(18px, 3vw, 36px) clamp(24px, 3.2vw, 32px);
  border-bottom: 1px solid var(--lv2-rail);
}

.results-header .lv2-h2 {
  margin-top: 8px;
}

.results-main {
  display: grid;
  grid-template-columns: minmax(0, 0.9fr) minmax(0, 1.1fr);
  border-bottom: 1px solid var(--lv2-rail);
}

.results-kpi-cell {
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: clamp(24px, 3.4vw, 40px) clamp(18px, 3vw, 36px);
  border-right: 1px solid var(--lv2-rail);
  background: var(--lv2-surface);
}

.kpi-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.kpi-tag {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 26px;
  padding: 2px 10px;
  border-radius: var(--lv2-radius-pill);
  border: 1px solid var(--lv2-border);
  background: var(--lv2-surface-subtle);
  color: var(--lv2-ink-secondary);
  font: 500 12px/1.2 var(--font-sans);
}

.kpi-tag--ok {
  border-color: rgba(21, 128, 61, 0.22);
  background: var(--lv2-signal-ok-tint);
  color: var(--lv2-signal-ok);
}

.kpi-giant-slot {
  min-height: clamp(58px, 6.5vw, 84px);
  margin-block: 22px 14px;
  display: flex;
  align-items: center;
}

.kpi-giant {
  margin: 0;
  color: var(--lv2-ink);
  font-size: clamp(52px, 6vw, 80px);
  font-weight: 500;
  line-height: 0.96;
  letter-spacing: -0.04em;
  white-space: nowrap;
}

.kpi-context {
  margin: 0;
  max-width: 38ch;
  color: var(--lv2-muted);
  font-size: 14.5px;
  line-height: 1.52;
  text-wrap: pretty;
}

.loss-chart {
  display: flex;
  flex-direction: column;
  justify-content: center;
  margin: 0;
  padding: clamp(24px, 3.4vw, 40px) clamp(18px, 3vw, 36px);
  background: var(--lv2-surface-subtle);
}

.loss-chart-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px 16px;
}

.loss-chart-head h3 {
  margin: 0;
  font-size: 16.5px;
  font-weight: 500;
  letter-spacing: -0.015em;
  color: var(--lv2-ink);
}

.loss-subtitle {
  color: var(--lv2-muted);
  font: 400 12px/1.3 var(--font-mono);
}

.loss-list {
  display: grid;
  gap: 20px;
  margin: 24px 0 0;
}

.loss-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 7px 12px;
  align-items: baseline;
}

.loss-row dt {
  font-size: 13.5px;
  color: var(--lv2-muted);
}

.loss-row dd {
  margin: 0;
  font: 500 14px/1.3 var(--font-mono);
  color: var(--lv2-ink-secondary);
  white-space: nowrap;
}

.loss-track {
  grid-column: 1 / -1;
  height: 8px;
  border-radius: var(--lv2-radius-pill);
  background: var(--lv2-surface-well);
  overflow: hidden;
}

.loss-bar {
  display: block;
  width: 100%;
  height: 100%;
  border-radius: var(--lv2-radius-pill);
  background: #c7c7cc;
  transform-origin: left center;
  transition: transform var(--duration-medium) var(--ease-smooth-out);
}

.loss-row--model dt {
  color: var(--lv2-ink);
  font-weight: 500;
}

.loss-row--model dd {
  color: var(--lv2-signal-ok);
  font-weight: 600;
}

.loss-row--model .loss-bar {
  background: var(--lv2-signal-ok);
}

.stats-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin: 0;
}

.stat-cell {
  padding: 24px clamp(18px, 2.6vw, 30px);
  background: var(--lv2-surface);
}

.stat-cell + .stat-cell {
  border-left: 1px solid var(--lv2-rail);
}

.stat-value {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px 10px;
  margin-bottom: 10px;
}

.stat-value strong {
  font-size: clamp(26px, 2.5vw, 34px);
  font-weight: 500;
  line-height: 1.06;
  letter-spacing: -0.025em;
  color: var(--lv2-ink);
}

.stat-delta {
  padding: 2px 8px;
  border-radius: var(--lv2-radius-pill);
  border: 1px solid var(--lv2-border);
  background: var(--lv2-surface-subtle);
  color: var(--lv2-muted);
  font: 500 11.5px/1.3 var(--font-mono);
}

.stat-delta--ok {
  border-color: rgba(21, 128, 61, 0.22);
  background: var(--lv2-signal-ok-tint);
  color: var(--lv2-signal-ok);
}

.stat-desc {
  margin: 0;
  color: var(--lv2-muted);
  font-size: 13.5px;
  line-height: 1.5;
  text-wrap: pretty;
}

@media (max-width: 900px) {
  .results-main,
  .stats-strip {
    grid-template-columns: 1fr;
  }

  .results-kpi-cell {
    border-right: 0;
    border-bottom: 1px solid var(--lv2-rail);
  }

  .stat-cell + .stat-cell {
    border-left: 0;
    border-top: 1px solid var(--lv2-rail);
  }
}

@media (prefers-reduced-motion: reduce) {
  .loss-bar {
    transition: none;
  }
}
</style>
