<script setup lang="ts">
import { computed, ref } from 'vue'

/* Case 01: 20-scenario risk threshold */
type RiskCaseId = 'lean' | 'balance' | 'stock'
const riskCase = ref<RiskCaseId>('balance')
const riskCases: Record<
  RiskCaseId,
  { label: string; misses: number; badge: string; excluded: boolean; margin: string }
> = {
  lean: {
    label: 'Меньше списаний',
    misses: 3,
    badge: 'Исключён',
    excluded: true,
    margin: '+44 900 ₽',
  },
  balance: {
    label: 'Баланс',
    misses: 1,
    badge: 'Рекомендован',
    excluded: false,
    margin: '+48 210 ₽',
  },
  stock: {
    label: 'Запас ходовых',
    misses: 0,
    badge: 'В норме',
    excluded: false,
    margin: '+45 640 ₽',
  },
}
const activeRisk = computed(() => riskCases[riskCase.value])

/* Case 02: 77 dishes -> 2 workshops & 1C */
type WorkshopFilter = 'all' | 'rolls' | 'factory'
const workshopFilter = ref<WorkshopFilter>('all')

/* Case 03: Evening markdown 21:00 */
const isMarkdownExcluded = ref(false)

/* Case 04: Post-sales reconciliation */
type ReconDishId = 'philadelphia' | 'onigiri'
const reconDish = ref<ReconDishId>('philadelphia')
const reconData: Record<
  ReconDishId,
  {
    ordered: number
    delivered: number
    shortfall: number
    soldFull: number
    soldMarkdown: number
    writeoff: number
  }
> = {
  philadelphia: {
    ordered: 18,
    delivered: 16,
    shortfall: 2,
    soldFull: 12,
    soldMarkdown: 3,
    writeoff: 1,
  },
  onigiri: {
    ordered: 22,
    delivered: 22,
    shortfall: 0,
    soldFull: 17,
    soldMarkdown: 4,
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
        <!-- CASE 01 -->
        <article class="bento-cell">
          <div class="cell-stage">
            <div class="mini-panel">
              <div class="mini-head">
                <div class="mini-pills" role="group" aria-label="Сравнение стратегий по риску">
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
              </div>

              <div class="focal-stat-row">
                <div class="focal-value-group">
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
                <span class="focal-aside">{{ activeRisk.margin }}</span>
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

        <!-- CASE 02 -->
        <article class="bento-cell">
          <div class="cell-stage">
            <div class="mini-panel">
              <div class="mini-head">
                <div class="mini-pills" role="group" aria-label="Фильтр цеха">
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

              <div class="route-flow">
                <div class="route-source">
                  <div
                    class="route-row"
                    :class="{ 'route-row--dim': workshopFilter === 'factory' }"
                  >
                    <span>Филадельфия</span>
                    <code>18 шт.</code>
                  </div>
                  <div class="route-row" :class="{ 'route-row--dim': workshopFilter === 'rolls' }">
                    <span>Онигири лосось</span>
                    <code>22 шт.</code>
                  </div>
                  <div class="route-row route-row--zero">
                    <span>Сет сезонный</span>
                    <code>0 · не уходит</code>
                  </div>
                </div>

                <div class="route-arrow" aria-hidden="true">→</div>

                <div class="route-targets">
                  <div
                    class="doc-card"
                    :class="{
                      'doc-card--active': workshopFilter === 'rolls',
                      'doc-card--dim': workshopFilter === 'factory',
                    }"
                  >
                    <div class="doc-top">
                      <strong>Цех роллов</strong>
                      <span class="doc-count">31</span>
                    </div>
                    <span>228 порций · 1 заявка</span>
                  </div>
                  <div
                    class="doc-card"
                    :class="{
                      'doc-card--active': workshopFilter === 'factory',
                      'doc-card--dim': workshopFilter === 'rolls',
                    }"
                  >
                    <div class="doc-top">
                      <strong>Фабрика-кухня</strong>
                      <span class="doc-count">46</span>
                    </div>
                    <span>312 порций · 1 заявка</span>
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

        <!-- CASE 03 -->
        <article class="bento-cell">
          <div class="cell-stage">
            <div class="mini-panel">
              <div class="mini-head">
                <div class="mini-pills" role="group" aria-label="Режим вечерней уценки">
                  <button
                    type="button"
                    class="mini-chip"
                    :class="{ 'mini-chip--active': !isMarkdownExcluded }"
                    @click="isMarkdownExcluded = false"
                  >
                    Участвует (69)
                  </button>
                  <button
                    type="button"
                    class="mini-chip"
                    :class="{ 'mini-chip--active': isMarkdownExcluded }"
                    @click="isMarkdownExcluded = true"
                  >
                    Исключение (8)
                  </button>
                </div>
                <code class="formula-pill">
                  {{ isMarkdownExcluded ? 'без скидки' : '(p + 1) // 2' }}
                </code>
              </div>

              <div class="price-focal">
                <span class="price-old">
                  {{ isMarkdownExcluded ? '389,00 ₽' : '514,29 ₽' }}
                </span>
                <span class="price-arrow" aria-hidden="true">→</span>
                <strong class="price-new" :class="{ 'price-new--warn': !isMarkdownExcluded }">
                  {{ isMarkdownExcluded ? '389,00 ₽' : '257,15 ₽' }}
                </strong>
                <span
                  class="mini-badge"
                  :class="isMarkdownExcluded ? 'mini-badge--neutral' : 'mini-badge--warn'"
                >
                  {{ isMarkdownExcluded ? '0%' : '−50%' }}
                </span>
              </div>

              <div class="timeline-bar" aria-hidden="true">
                <div class="tl-full">09:00 — 21:00 · Полная цена</div>
                <div class="tl-evening" :class="{ 'tl-evening--off': isMarkdownExcluded }">
                  {{ isMarkdownExcluded ? '21:00 · Без скидки' : '21:00 · Уценка' }}
                </div>
              </div>
            </div>
          </div>

          <div class="cell-copy">
            <span class="cell-tag">
              <span class="lv2-dot lv2-dot--warn" aria-hidden="true"></span>
              03 · ВЕЧЕРНЯЯ УЦЕНКА
            </span>
            <h3>Скидка −50% после 21:00</h3>
            <p>
              Расчёт ведётся в целых копейках с учётом 8 исключений из скидки. Половина копейки
              округляется вверх по правилам кассы.
            </p>
          </div>
        </article>

        <!-- CASE 04 -->
        <article class="bento-cell">
          <div class="cell-stage">
            <div class="mini-panel">
              <div class="mini-head">
                <div class="mini-pills" role="group" aria-label="Выбор блюда для сверки">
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
                    :class="{ 'mini-chip--active': reconDish === 'onigiri' }"
                    @click="reconDish = 'onigiri'"
                  >
                    Онигири
                  </button>
                </div>
                <span v-if="activeRecon.shortfall > 0" class="mini-badge mini-badge--risk">
                  −{{ activeRecon.shortfall }} недопоставка
                </span>
                <span v-else class="mini-badge mini-badge--ok">Довезено 100%</span>
              </div>

              <!-- Visual shift breakdown bar -->
              <div class="recon-bar" aria-hidden="true">
                <span
                  class="rb-seg rb-seg--full"
                  :style="{ flex: activeRecon.soldFull }"
                  title="Продано по полной цене"
                ></span>
                <span
                  class="rb-seg rb-seg--md"
                  :style="{ flex: activeRecon.soldMarkdown }"
                  title="Продано по уценке"
                ></span>
                <span
                  class="rb-seg rb-seg--wo"
                  :style="{ flex: activeRecon.writeoff }"
                  title="Списание"
                ></span>
                <span
                  v-if="activeRecon.shortfall > 0"
                  class="rb-seg rb-seg--short"
                  :style="{ flex: activeRecon.shortfall }"
                  title="Недопоставка"
                ></span>
              </div>

              <dl class="recon-stats">
                <div class="recon-stat">
                  <dt>Заказано</dt>
                  <dd>{{ activeRecon.ordered }} шт.</dd>
                </div>
                <div class="recon-stat">
                  <dt>Довезено</dt>
                  <dd>{{ activeRecon.delivered }} шт.</dd>
                </div>
                <div class="recon-stat">
                  <dt>Продано</dt>
                  <dd>{{ activeRecon.soldFull }} + {{ activeRecon.soldMarkdown }} уцен.</dd>
                </div>
                <div class="recon-stat">
                  <dt>Списание</dt>
                  <dd>{{ activeRecon.writeoff }} шт.</dd>
                </div>
              </dl>
            </div>
          </div>

          <div class="cell-copy">
            <span class="cell-tag">
              <span class="lv2-dot lv2-dot--risk" aria-hidden="true"></span>
              04 · СВЕРКА СМЕНЫ
            </span>
            <h3>План заказа против факта</h3>
            <p>
              Отчёт разделяет недопоставку цеха, продажи по полной и уценённой цене и списания — не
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

.cell-stage {
  padding: clamp(18px, 2.6vw, 28px);
  background: var(--lv2-surface-subtle);
  border-bottom: 1px solid var(--lv2-rail);
  height: 240px;
  display: flex;
  align-items: center;
}

.mini-panel {
  width: 100%;
  border: 1px solid var(--lv2-border);
  border-radius: var(--lv2-radius-md);
  background: var(--lv2-surface);
  padding: 15px 16px;
  display: grid;
  gap: 14px;
}

.mini-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.mini-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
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
  padding: 2px 8px;
  border-radius: var(--lv2-radius-pill);
  font: 500 11px/1.4 var(--font-mono);
  white-space: nowrap;
}

.mini-badge--ok {
  background: var(--lv2-signal-ok-tint);
  color: var(--lv2-signal-ok);
}

.mini-badge--warn {
  background: var(--lv2-signal-warn-tint);
  color: var(--lv2-signal-warn);
}

.mini-badge--risk {
  background: var(--lv2-signal-risk-tint);
  color: var(--lv2-signal-risk);
}

.mini-badge--neutral {
  background: var(--lv2-surface-well);
  color: var(--lv2-muted);
}

/* Case 01: Focal risk readout + 20-dot strip */
.focal-stat-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.focal-value-group {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}

.focal-num {
  font: 500 26px/1 var(--font-mono);
  letter-spacing: -0.03em;
}

.focal-num--ok {
  color: var(--lv2-signal-ok);
}

.focal-num--risk {
  color: var(--lv2-signal-risk);
}

.focal-aside {
  font: 500 13px/1 var(--font-mono);
  color: var(--lv2-ink-secondary);
}

.risk-dots {
  display: grid;
  grid-template-columns: repeat(10, minmax(0, 1fr));
  gap: 6px;
  padding: 10px;
  border-radius: var(--lv2-radius-sm);
  background: var(--lv2-surface-subtle);
  border: 1px solid var(--lv2-rail);
}

.r-dot {
  height: 11px;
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
  box-shadow: 3px 0 0 0 rgba(0, 0, 0, 0.28);
}

/* Case 02: Workshop routing */
.route-flow {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1.05fr);
  align-items: center;
  gap: 10px;
}

.route-source,
.route-targets {
  display: grid;
  gap: 6px;
}

.route-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 9px;
  border-radius: var(--lv2-radius-sm);
  border: 1px solid var(--lv2-rail);
  background: var(--lv2-surface-subtle);
  font-size: 12px;
  color: var(--lv2-ink);
  transition: opacity var(--duration-quick) var(--ease-smooth-out);
}

.route-row code {
  font: 500 11px/1 var(--font-mono);
  color: var(--lv2-ink-secondary);
}

.route-row--zero {
  border-style: dashed;
  color: var(--lv2-faint);
}

.route-row--zero span {
  text-decoration: line-through;
}

.route-row--zero code {
  color: var(--lv2-faint);
}

.route-row--dim,
.doc-card--dim {
  opacity: 0.32;
}

.route-arrow {
  color: var(--lv2-ink);
  font: 500 14px/1 var(--font-mono);
}

.doc-card {
  display: grid;
  gap: 3px;
  padding: 8px 10px;
  border-radius: var(--lv2-radius-sm);
  border: 1px solid var(--lv2-border-strong);
  background: var(--lv2-surface);
  font-size: 11.5px;
  color: var(--lv2-muted);
  transition:
    opacity var(--duration-quick) var(--ease-smooth-out),
    border-color var(--duration-quick) var(--ease-smooth-out),
    background-color var(--duration-quick) var(--ease-smooth-out);
}

.doc-card--active {
  border-color: var(--lv2-signal-ok);
  background: var(--lv2-signal-ok-tint);
}

.doc-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.doc-top strong {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--lv2-ink);
}

.doc-count {
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--lv2-surface-well);
  color: var(--lv2-ink);
  font: 500 11px/1.3 var(--font-mono);
}

/* Case 03: Markdown 21:00 */
.formula-pill {
  padding: 3px 7px;
  border-radius: 4px;
  background: var(--lv2-surface-subtle);
  border: 1px solid var(--lv2-rail);
  color: var(--lv2-muted);
  font: 400 11px/1 var(--font-mono);
}

.price-focal {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 10px;
}

.price-old {
  font: 400 15px/1 var(--font-mono);
  color: var(--lv2-faint);
  text-decoration: line-through;
}

.price-arrow {
  color: var(--lv2-faint);
  font-family: var(--font-mono);
}

.price-new {
  font: 500 24px/1 var(--font-mono);
  letter-spacing: -0.03em;
  color: var(--lv2-ink);
}

.price-new--warn {
  color: var(--lv2-signal-warn);
}

.timeline-bar {
  display: grid;
  grid-template-columns: 1.55fr 1fr;
  border-radius: var(--lv2-radius-sm);
  overflow: hidden;
  border: 1px solid var(--lv2-border);
  font: 500 11px/1 var(--font-mono);
}

.tl-full {
  padding: 9px 10px;
  background: var(--lv2-surface-subtle);
  color: var(--lv2-muted);
}

.tl-evening {
  padding: 9px 10px;
  background: var(--lv2-signal-warn-tint);
  color: var(--lv2-signal-warn);
  border-left: 1px solid rgba(180, 83, 9, 0.25);
  text-align: center;
  transition:
    background-color var(--duration-quick) var(--ease-smooth-out),
    color var(--duration-quick) var(--ease-smooth-out);
}

.tl-evening--off {
  background: var(--lv2-surface-well);
  color: var(--lv2-muted);
  border-left-color: var(--lv2-rail);
}

/* Case 04: Reconciliation */
.recon-bar {
  display: flex;
  gap: 3px;
  height: 12px;
  width: 100%;
  border-radius: var(--lv2-radius-sm);
  overflow: hidden;
}

.rb-seg {
  display: block;
  height: 100%;
  border-radius: 2px;
  transition: flex var(--duration-medium) var(--ease-smooth-out);
}

.rb-seg--full {
  background: var(--lv2-signal-ok);
}

.rb-seg--md {
  background: #d97706;
}

.rb-seg--wo {
  background: #d4d4d8;
}

.rb-seg--short {
  background: var(--lv2-signal-risk);
}

.recon-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  margin: 0;
  padding-top: 2px;
}

.recon-stat {
  display: grid;
  gap: 3px;
}

.recon-stat dt {
  font-size: 11px;
  color: var(--lv2-muted);
}

.recon-stat dd {
  margin: 0;
  font: 500 12.5px/1.25 var(--font-mono);
  color: var(--lv2-ink);
}

/* Copy — uniform height & crisp accent tag */
.cell-copy {
  flex: 1;
  display: grid;
  align-content: start;
  gap: 8px;
  padding: 22px clamp(18px, 2.6vw, 28px) 28px;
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
    min-height: 210px;
  }
}

@media (max-width: 520px) {
  .route-flow {
    grid-template-columns: 1fr;
  }

  .route-arrow {
    text-align: center;
    transform: rotate(90deg);
  }

  .recon-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
