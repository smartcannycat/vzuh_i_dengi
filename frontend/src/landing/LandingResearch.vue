<script setup lang="ts">
import { computed, ref } from 'vue'
import PillTabs, { type PillTabItem } from '../ui/PillTabs.vue'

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

const scenarioTabs: PillTabItem[] = [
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
  <section id="results" class="results" aria-labelledby="results-title">
    <div class="results-header">
      <div>
        <p class="section-kicker">ГОДОВАЯ МОДЕЛЬ ТОЧКИ · 2026</p>
        <h2 id="results-title">Что получилось в расчёте</h2>
      </div>
      <PillTabs
        :items="scenarioTabs"
        :model-value="selectedScenario"
        label="Сценарий расчёта"
        mode="tabs"
        @update:model-value="selectedScenario = $event as ScenarioId"
      />
    </div>

    <div class="results-grid">
      <div class="results-emerald">
        <div class="kpi-tags">
          <span class="kpi-tag kpi-tag--solid">{{ active.vsBasePct }} к дням недели</span>
          <span class="kpi-tag">{{ active.osaDeltaPp }} наличия на полке</span>
        </div>
        <p class="results-difference">
          {{ active.vsAsIsPct }}
        </p>
        <p class="results-context">
          Меньше суммарных потерь от дефицита и списаний относительно прежних заказов при полном
          соблюдении правил цехов.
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
        <details class="methodology">
          <summary>Как считали</summary>
          <p>
            Сравнили три подхода на 3-летней модели работы точки с учётом календаря, погоды, выплат
            и сроков годности. За 100% принят уровень потерь при прежних заказах вручную. Итоговый
            эффект проверим на ежедневных продажах.
          </p>
        </details>
      </figure>
    </div>

    <dl class="editorial-metrics">
      <div class="metric-item metric-item--highlight">
        <dt class="metric-value">
          <strong>{{ active.fillModelPct }}</strong>
          <span class="metric-vs">было {{ active.fillAsIsPct }}</span>
        </dt>
        <dd class="metric-desc">
          Спроса покрыто в порциях, списания снижены до {{ active.wasteModelPct }} (против
          {{ active.wasteBasePct }} в простом прогнозе).
        </dd>
      </div>

      <div class="metric-item">
        <dt class="metric-value">
          <strong>{{ active.osaModelPct }}</strong>
          <span class="metric-vs">{{ active.osaDeltaPp }}</span>
        </dt>
        <dd class="metric-desc">
          Доступность блюд на витрине в течение дня — выше прежних {{ active.osaAsIsPct }} за счёт
          точного распределения по позициям.
        </dd>
      </div>

      <div class="metric-item">
        <dt class="metric-value">
          <strong>77 блюд</strong>
          <span class="metric-vs">2 цеха</span>
        </dt>
        <dd class="metric-desc">
          31 позиция цеха роллов и 46 блюд фабрики-кухни в ежедневном расчёте поставки на завтра.
        </dd>
      </div>
    </dl>
  </section>
</template>

<style scoped>
.results {
  padding-block: var(--landing-space);
  border-top: 1px solid var(--line);
}
.results-header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px 24px;
  margin-bottom: 24px;
}
.results-header :deep(.t-tabs) {
  max-width: 100%;
  overflow-x: auto;
  scrollbar-width: none;
}
.results-header :deep(.t-tabs::-webkit-scrollbar) {
  display: none;
}
.section-kicker {
  margin-bottom: 6px;
  color: var(--accent);
  font: 500 11px/1.4 var(--font-mono);
  letter-spacing: 0.06em;
}
.results h2 {
  font-size: clamp(28px, 3.6vw, 42px);
  font-weight: 500;
  line-height: 1.08;
  color: var(--ink);
  text-wrap: balance;
}
.results-grid {
  display: grid;
  grid-template-columns: minmax(0, 0.92fr) minmax(0, 1.08fr);
  gap: 16px;
}
.results-emerald {
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: clamp(24px, 3.4vw, 36px);
  border-radius: var(--radius-xl);
  background: #15803d;
  color: #ffffff;
}
.kpi-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.kpi-tag {
  display: inline-flex;
  align-items: center;
  min-height: 26px;
  padding: 3px 10px;
  border-radius: var(--radius-pill);
  background: #166534;
  color: #dcfce7;
  font: 500 12px/1.2 var(--font-sans);
}
.kpi-tag--solid {
  background: #dcfce7;
  color: #14532d;
}
.results-difference {
  margin-block: 22px 12px;
  color: #ffffff;
  font-size: clamp(54px, 6.8vw, 88px);
  font-weight: 500;
  line-height: 0.95;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.results-context {
  max-width: 38ch;
  color: #dcfce7;
  font-size: 14.5px;
  line-height: 1.5;
  text-wrap: pretty;
}
.loss-chart {
  margin: 0;
  padding: clamp(20px, 3vw, 30px);
  background: var(--surface);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-card);
}
.loss-chart-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px 16px;
}
.loss-chart-head h3 {
  font-size: 18px;
  font-weight: 500;
  color: var(--ink);
}
.loss-subtitle {
  color: var(--accent);
  font: 500 12.5px/1.4 var(--font-sans);
}
.loss-list {
  display: grid;
  gap: 18px;
  margin-block: 22px;
}
.loss-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 7px 12px;
  align-items: baseline;
}
.loss-row dt {
  font-size: 14px;
  color: var(--muted);
}
.loss-row dd {
  font: 500 15px/1.4 var(--font-sans);
  font-variant-numeric: tabular-nums;
  color: var(--ink);
  white-space: nowrap;
}
.loss-track {
  grid-column: 1 / -1;
  height: 11px;
  border-radius: var(--radius-pill);
  background: var(--surface-well);
  overflow: hidden;
}
.loss-bar {
  display: block;
  width: 100%;
  height: 100%;
  border-radius: var(--radius-pill);
  background: #d4d4d8;
  transform-origin: left center;
  transition: transform var(--duration-medium) var(--ease-smooth-out);
}
.loss-row--model dt {
  color: var(--ink);
  font-weight: 600;
}
.loss-row--model dd {
  color: var(--accent);
  font-weight: 600;
}
.loss-row--model .loss-bar {
  background: var(--accent);
}
.methodology {
  padding-top: 14px;
  border-top: 1px solid var(--line);
}
.methodology summary {
  width: fit-content;
  padding-block: 2px;
  color: var(--ink);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}
.methodology p {
  margin-top: 8px;
  color: var(--muted);
  font-size: 13.5px;
  line-height: 1.5;
  text-wrap: pretty;
}
.editorial-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  margin-top: 16px;
}
.metric-item {
  padding: 20px 22px;
  background: var(--surface);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
}
.metric-item--highlight {
  background: #ecfdf3;
  box-shadow:
    0 1px 3px 0 rgba(21, 128, 61, 0.06),
    inset 0 0 0 1px rgba(21, 128, 61, 0.18);
}
.metric-value {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 10px;
  margin-bottom: 8px;
}
.metric-value strong {
  font-size: clamp(26px, 2.8vw, 34px);
  font-weight: 500;
  line-height: 1.05;
  font-variant-numeric: tabular-nums;
  color: var(--ink);
}
.metric-item--highlight .metric-value strong {
  color: var(--accent);
}
.metric-vs {
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  background: var(--surface-well);
  color: var(--muted);
  font: 500 12px/1.3 var(--font-sans);
}
.metric-item--highlight .metric-vs {
  background: #dcfce7;
  color: #14532d;
}
.metric-desc {
  color: var(--muted);
  font-size: 13.5px;
  line-height: 1.48;
  text-wrap: pretty;
}
@media (max-width: 960px) {
  .results-grid,
  .editorial-metrics {
    grid-template-columns: 1fr;
  }
}
@media (prefers-reduced-motion: reduce) {
  .loss-bar {
    transition: none;
  }
}
</style>
