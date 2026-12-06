<script setup lang="ts">
const losses = [
  { label: 'Имитация прежних заказов', value: 9.05 },
  { label: 'Прогноз по дням недели', value: 7.02 },
  { label: 'FreshCore', value: 6.4, model: true },
]
const lossScale = 10
const formatLoss = new Intl.NumberFormat('ru-RU', { minimumFractionDigits: 2 })
</script>

<template>
  <section id="results" class="results" aria-labelledby="results-title">
    <div class="results-grid">
      <div>
        <p class="results-label">Проверка на синтетических данных · 2026</p>
        <h2 id="results-title">Что получилось в расчёте</h2>
        <p class="results-difference">−2,65 <span>млн ₽</span></p>
        <p class="results-context">
          На столько меньше расчётные потери по сравнению с имитацией прежних заказов (−29,3%).
          Относительно прогноза по дням недели потери снизились на 8,9%.
        </p>
      </div>

      <figure id="research" class="loss-chart">
        <figcaption>
          <h3>Потери от дефицита и излишков, млн ₽</h3>
        </figcaption>
        <dl>
          <div
            v-for="loss in losses"
            :key="loss.label"
            class="loss-row"
            :class="{ 'loss-row--model': loss.model }"
            :style="{ '--loss-width': `${(loss.value / lossScale) * 100}%` }"
          >
            <dt>{{ loss.label }}</dt>
            <dd>{{ formatLoss.format(loss.value) }}</dd>
          </div>
        </dl>
        <details>
          <summary>Как считали</summary>
          <p>
            Смоделировали три года продаж на ассортименте «Вжух-Маркета» с учётом календаря, погоды
            и акций. Три подхода сравнили на одних и тех же днях 2026 года. Эффект от внедрения ещё
            предстоит измерить на реальных продажах.
          </p>
        </details>
      </figure>
    </div>

    <dl class="other-metrics">
      <div>
        <dt><strong>88,4%</strong> спроса в порциях удалось покрыть</dt>
        <dd>В модели FreshCore против 88,0% у прогноза по дням недели</dd>
      </div>
      <div>
        <dt><strong>77</strong> блюд в каталоге для проверки</dt>
        <dd>31 позиция из цеха роллов и 46 с фабрики</dd>
      </div>
    </dl>
  </section>
</template>

<style scoped>
.results {
  padding-block: var(--landing-space);
}
.results-grid,
.other-metrics {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: clamp(24px, 5vw, 68px);
}
.results-label {
  margin-bottom: 12px;
  color: var(--landing-muted);
  font-weight: 650;
}
.results h2 {
  max-width: 16ch;
  font-size: clamp(35px, 4.3vw, 61px);
  line-height: 1;
  letter-spacing: -0.06em;
  text-wrap: balance;
}
.results-difference {
  margin-block: clamp(18px, 3vw, 34px) 6px;
  color: #2b5638;
  font-size: clamp(58px, 8.6vw, 118px);
  font-weight: 570;
  line-height: 0.95;
  letter-spacing: -0.085em;
  white-space: nowrap;
}
.results-difference span {
  font-size: 0.39em;
  letter-spacing: -0.05em;
}
.results-context {
  max-width: 49ch;
  color: var(--landing-muted);
  font-size: clamp(15px, 1.4vw, 18px);
  line-height: 1.55;
}
.loss-chart {
  align-self: start;
  margin: 0;
  padding: clamp(16px, 3.2vw, 38px);
  border: 1px solid var(--landing-line);
  border-radius: 8px;
  background: #fffef7;
}
.loss-chart h3 {
  font-size: clamp(18px, 2.1vw, 27px);
  font-weight: 650;
  letter-spacing: -0.035em;
}
.loss-chart dl {
  display: grid;
  gap: 16px;
  margin-block: clamp(16px, 2.5vw, 30px);
}
.loss-row {
  --loss-color: #a0ad95;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 5px 12px;
  align-items: baseline;
}
.loss-row dd {
  font-weight: 650;
}
.loss-row::after {
  grid-column: 1 / -1;
  height: 10px;
  border-radius: 2px;
  background: linear-gradient(90deg, var(--loss-color) var(--loss-width), #eeeee4 0);
  content: '';
}
.loss-row--model {
  --loss-color: #37704a;
  font-weight: 700;
}
.loss-chart details {
  padding-top: 12px;
  border-top: 1px solid var(--landing-line);
}
.loss-chart summary {
  width: fit-content;
  padding-block: 4px;
  font-weight: 650;
  cursor: pointer;
}
.loss-chart details p {
  margin-top: 7px;
  color: var(--landing-muted);
}
.other-metrics {
  margin-top: clamp(24px, 4vw, 50px);
}
.other-metrics > div {
  padding-top: 14px;
  border-top: 1px solid #979f8f;
}
.other-metrics dt {
  color: var(--landing-ink);
  font-size: clamp(16px, 1.65vw, 22px);
}
.other-metrics strong {
  margin-right: 4px;
  font-size: clamp(31px, 4vw, 49px);
  font-weight: 570;
  line-height: 1.05;
  letter-spacing: -0.06em;
}
.other-metrics dd {
  margin-top: 4px;
  color: var(--landing-muted);
}
@media (max-width: 740px) {
  .results-grid,
  .other-metrics {
    grid-template-columns: 1fr;
  }
}
</style>
