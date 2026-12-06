<template>
  <section id="results" class="results" aria-labelledby="results-title">
    <p class="results-label">
      Предварительный расчёт · базовый сценарий на синтетических данных 2026 года
    </p>
    <h2 id="results-title">Что получилось в расчёте</h2>

    <dl id="research" class="results-grid">
      <div>
        <dt>Расчётные потери от дефицита и излишков относительно имитации прежних заказов</dt>
        <dd class="result-value result-value--loss">−29,33<span>%</span></dd>
      </div>
      <div>
        <dt>Доля спроса в порциях, покрытая заказом</dt>
        <dd class="result-value">88,40<span>%</span></dd>
      </div>
      <div>
        <dt>Доля заказанных порций, оставшихся непроданными</dt>
        <dd class="result-value">42,73<span>%</span></dd>
      </div>
    </dl>
  </section>
</template>

<style scoped>
.results {
  padding-block: var(--landing-space);
}
.results-label {
  margin-bottom: 12px;
  color: var(--landing-muted);
  font-weight: 650;
}
.results h2 {
  font-size: clamp(35px, 4.3vw, 61px);
  line-height: 1;
  letter-spacing: -0.06em;
}
.results-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: clamp(16px, 3.5vw, 48px);
  margin-top: clamp(24px, 4vw, 48px);
}
.results-grid > div {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-top: 16px;
  border-top: 1px solid var(--landing-line);
}
.results-grid dt {
  max-width: 32ch;
  color: var(--landing-muted);
  font-size: clamp(15px, 1.4vw, 18px);
}
.result-value {
  order: -1;
  font-size: clamp(42px, 6vw, 86px);
  font-weight: 570;
  line-height: 0.95;
  letter-spacing: -0.075em;
  white-space: nowrap;
}
.result-value--loss {
  color: #2b5638;
}
.result-value span {
  font-size: 0.56em;
  letter-spacing: -0.05em;
}
@media (max-width: 740px) {
  .results-grid {
    grid-template-columns: 1fr;
  }
}
</style>
