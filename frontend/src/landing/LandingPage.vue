<script setup lang="ts">
import { usePreferredReducedMotion } from '@vueuse/core'
import { onMounted, useTemplateRef } from 'vue'
import AppIcon from '../ui/AppIcon.vue'
import LandingResearch from './LandingResearch.vue'
import orderPoster from './supply-order-poster.webp'
import orderVideoMp4 from './supply-order-demo.mp4'
import orderVideoWebm from './supply-order-demo.webm'

const navigation = [
  { id: 'solution', label: 'Решение' },
  { id: 'results', label: 'Показатели' },
  { id: 'team', label: 'Команда' },
]

const workflowSteps = [
  {
    num: '01',
    title: 'Три варианта расчёта',
    body: '«Меньше списаний», «Баланс» и «Запас ходовых блюд» сразу показывают выручку и размер партии.',
  },
  {
    num: '02',
    title: 'Два цеха в одном окне',
    body: '31 блюдо цеха роллов и 46 с фабрики-кухни. Заявки по цехам уходят в один клик.',
  },
  {
    num: '03',
    title: 'Итоги каждой смены',
    body: 'Сверка показывает реальные продажи, остатки и то, как отработал выбранный прогноз.',
  },
]

const team = [
  {
    name: 'Иван Колупаев',
    role: 'Фронтенд',
    work: 'Кабинет менеджера и аналитика',
    profile: 'https://github.com/klontaler',
  },
  {
    name: 'Дмитрий Воднев',
    role: 'Бэкенд',
    work: 'Заказы, расчёт и интеграция с 1С',
    profile: 'https://github.com/FFkuralator',
  },
  {
    name: 'Дмитрий Кантур',
    role: 'Данные',
    work: 'Аудит выгрузок и история точки',
    profile: 'https://github.com/noobweer',
  },
  {
    name: 'Александр Евдокимов',
    role: 'Прогноз',
    work: 'Оценка спроса и подбор порций',
    profile: 'https://github.com/Alexhoup27',
  },
]

const preferredMotion = usePreferredReducedMotion()
const demoVideo = useTemplateRef<HTMLVideoElement>('demoVideo')

onMounted(() => {
  const id = location.hash.slice(1)
  if (id) {
    document.getElementById(id)?.scrollIntoView()
  }
  const video = demoVideo.value
  if (video && preferredMotion.value !== 'reduce') {
    video.muted = true
    void video.play().catch(() => {})
  }
})
</script>

<template>
  <div id="top" class="landing">
    <a class="skip-link" href="#landing-main">К содержанию</a>

    <header class="landing-header">
      <div class="landing-frame header-content">
        <a class="landing-brand" href="#top">
          <span class="brand-mark" aria-hidden="true"></span>
          <span>FreshCore</span>
        </a>
        <nav class="landing-nav" aria-label="Разделы лендинга">
          <a v-for="item in navigation" :key="item.id" :href="`#${item.id}`">{{ item.label }}</a>
        </nav>
        <div class="header-actions">
          <a class="btn-bevel" href="/app">
            Войти
            <AppIcon name="arrow-right" :size="15" />
          </a>
        </div>
      </div>
    </header>

    <main id="landing-main" tabindex="-1">
      <section id="solution" class="hero-section" aria-labelledby="solution-title">
        <div class="landing-frame">
          <div class="hero-layout">
            <div class="hero-copy">
              <p class="hero-kicker">ВЖУХ-МАРКЕТ · ТУХАЧЕВСКОГО, 31</p>
              <h1 id="solution-title">Сколько порций заказать <span>на завтра?</span></h1>
              <p class="hero-description">
                Сервис рассчитывает, сколько порций привезти по каждому из 77 блюд: ходовые позиции
                остаются на витрине до закрытия, а выручка и распределение по цехам видны заранее.
              </p>
              <div class="hero-cta-row">
                <a class="btn-emerald t-learn" href="/app?branch=demo#order">
                  <span>Открыть демозаявку</span>
                  <span class="t-learn-chevron" aria-hidden="true">
                    <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
                      <path
                        class="t-learn-arm t-learn-arm-top"
                        d="M6 4L10 8"
                        stroke="currentColor"
                        stroke-width="1.75"
                        stroke-linecap="round"
                      />
                      <path
                        class="t-learn-arm t-learn-arm-bot"
                        d="M10 8L6 12"
                        stroke="currentColor"
                        stroke-width="1.75"
                        stroke-linecap="round"
                      />
                    </svg>
                  </span>
                </a>
                <a class="text-action" href="#results">
                  Показатели
                  <AppIcon name="chevron-down" :size="15" />
                </a>
              </div>
            </div>

            <div class="tablet-mock">
              <span class="tablet-camera" aria-hidden="true"></span>
              <div class="tablet-screen">
                <img
                  v-if="preferredMotion === 'reduce'"
                  class="hero-media"
                  :src="orderPoster"
                  alt="Экран заявки на поставку FreshCore с тремя вариантами прогноза, итогом по цехам и фотографиями блюд"
                  width="1360"
                  height="660"
                  fetchpriority="high"
                />
                <video
                  v-else
                  ref="demoVideo"
                  class="hero-media"
                  :poster="orderPoster"
                  width="1360"
                  height="660"
                  autoplay
                  loop
                  muted
                  playsinline
                  preload="metadata"
                  aria-label="Сценарий работы в FreshCore: выбор варианта прогноза, изменение количества порций и проверка заявки"
                >
                  <source :src="orderVideoWebm" type="video/webm" />
                  <source :src="orderVideoMp4" type="video/mp4" />
                </video>
              </div>
            </div>
          </div>

          <ol class="rule-strip">
            <li v-for="step in workflowSteps" :key="step.num" class="rule-item">
              <span class="rule-num">{{ step.num }}</span>
              <h2>{{ step.title }}</h2>
              <p>{{ step.body }}</p>
            </li>
          </ol>
        </div>
      </section>

      <LandingResearch class="landing-frame" />

      <section id="team" class="team-section" aria-labelledby="team-title">
        <div class="landing-frame">
          <div class="team-heading">
            <div>
              <p class="section-kicker">КОМАНДА ПРОЕКТА</p>
              <h2 id="team-title">Кто сделал FreshCore</h2>
            </div>
            <p class="section-note">
              Объединили расчёт спроса, сценарии поставки и рабочий кабинет для ежедневного заказа.
            </p>
          </div>

          <ul id="team-members" class="team-list">
            <li v-for="member in team" :key="member.name" class="team-column">
              <p class="member-role">{{ member.role }}</p>
              <h3>
                <a :href="member.profile" target="_blank" rel="noopener noreferrer">
                  <span>{{ member.name }}</span>
                  <AppIcon name="external-link" :size="14" />
                </a>
              </h3>
              <p class="member-work">{{ member.work }}</p>
            </li>
          </ul>

          <div class="cta-emerald">
            <div class="cta-copy">
              <p class="cta-kicker">ДЕМО-СТЕНД</p>
              <h2>Попробовать на одной точке?</h2>
              <p>
                Откройте заявку по Тухачевского, 31 — можно изменить порции, сравнить три сценария и
                посмотреть аналитику.
              </p>
            </div>
            <div class="cta-actions">
              <a class="btn-white" href="/app?branch=demo#order">
                Открыть демозаявку
                <AppIcon name="arrow-right" :size="16" />
              </a>
              <a class="btn-ghost-light" href="/app?branch=demo#overview">Аналитика точки</a>
            </div>
          </div>
        </div>
      </section>
    </main>

    <footer class="landing-frame landing-footer">
      <div class="footer-brand">
        <span class="brand-mark brand-mark--sm" aria-hidden="true"></span>
        <span>FreshCore · Вжух-Маркет</span>
      </div>
      <div class="footer-links">
        <a href="/app">Кабинет</a>
        <a class="footer-top" href="#top">
          Наверх
          <AppIcon name="arrow-up" :size="14" />
        </a>
      </div>
    </footer>
  </div>
</template>

<style scoped>
.landing {
  --landing-gutter: clamp(18px, 4.5vw, 56px);
  --landing-space: clamp(40px, 5.5vw, 72px);
  color: var(--ink);
  background: var(--canvas);
}
.landing-frame {
  width: min(1240px, calc(100% - 2 * var(--landing-gutter)));
  margin-inline: auto;
}
.landing main {
  padding-bottom: 0;
}
.landing a {
  text-decoration: none;
}
.landing :focus-visible {
  outline: 2px solid var(--focus);
  outline-offset: 2px;
}
.landing :deep(section[id]),
.landing :deep(#research),
#team-members {
  scroll-margin-top: 80px;
}

/* Header */
.landing-header {
  position: sticky;
  top: 0;
  z-index: var(--z-sticky-panel);
  background: rgba(253, 253, 253, 0.94);
  border-bottom: 1px solid var(--line);
}
.header-content {
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  align-items: center;
  gap: 16px;
  min-height: 62px;
}
.landing-brand {
  display: inline-flex;
  align-items: center;
  justify-self: start;
  gap: 10px;
  color: var(--ink);
  font-size: 18px;
  font-weight: 600;
}
.brand-mark {
  display: grid;
  width: 24px;
  height: 24px;
  place-items: center;
  border: 2px solid #16a34a;
  border-radius: 50%;
  flex: none;
}
.brand-mark::after {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #16a34a;
  content: '';
}
.brand-mark--sm {
  width: 18px;
  height: 18px;
  border-width: 1.75px;
}
.brand-mark--sm::after {
  width: 6px;
  height: 6px;
}
.landing-nav {
  display: flex;
  flex-wrap: wrap;
  gap: 4px clamp(14px, 2.5vw, 32px);
}
.landing-nav a {
  padding: 6px 4px;
  color: var(--muted);
  font-size: 14px;
  font-weight: 500;
  transition: color var(--duration-quick) var(--ease-smooth-out);
}
.landing-nav a:hover {
  color: var(--ink);
}
.header-actions {
  justify-self: end;
}

/* Buttons & Interactive Affordances */
.btn-bevel,
.btn-emerald,
.btn-white,
.btn-ghost-light {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 40px;
  padding: 8px 18px;
  border-radius: var(--radius-pill);
  font-size: 14px;
  font-weight: 500;
  white-space: nowrap;
  transition:
    background-color var(--duration-quick) var(--ease-smooth-out),
    transform var(--duration-micro) var(--ease-smooth-out);
}
.btn-bevel {
  min-height: 36px;
  padding: 7px 15px;
  background: var(--surface);
  color: var(--ink);
  font-size: 13.5px;
  box-shadow: var(--shadow-bevel);
}
.btn-bevel:hover {
  background: var(--surface-stage);
}
.btn-emerald {
  background: #15803d;
  color: #ffffff;
}
.btn-emerald:hover {
  background: #166534;
}
.btn-white {
  background: #ffffff;
  color: #14532d;
}
.btn-white:hover {
  background: #f0fdf4;
}
.btn-ghost-light {
  background: #166534;
  color: #ffffff;
}
.btn-ghost-light:hover {
  background: #14532d;
}
.btn-emerald:active,
.btn-white:active,
.btn-ghost-light:active,
.btn-bevel:active {
  transform: scale(0.98);
}

/* 24 Learn-more hover motion on primary chevron */
.t-learn-chevron {
  display: inline-flex;
  transform: translateX(0);
  transition: transform 350ms var(--ease-smooth-out);
}
.t-learn-arm {
  transform-box: view-box;
  transform-origin: 10px 8px;
  transition: transform 350ms var(--ease-smooth-out);
}
.t-learn:hover .t-learn-chevron {
  transform: translateX(2px);
}
.t-learn:hover .t-learn-arm-top {
  transform: rotate(8deg);
}
.t-learn:hover .t-learn-arm-bot {
  transform: rotate(-8deg);
}

.text-action {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 40px;
  padding: 8px 6px;
  color: var(--ink);
  font-size: 14px;
  font-weight: 500;
}
.text-action:hover {
  color: var(--accent);
}

/* Hero */
.hero-section {
  padding-block: clamp(28px, 4vw, 52px) clamp(32px, 4.5vw, 52px);
}
.hero-layout {
  display: grid;
  grid-template-columns: minmax(0, 0.96fr) minmax(0, 1.04fr);
  align-items: center;
  gap: clamp(24px, 4vw, 48px);
}
.hero-kicker,
.section-kicker {
  color: var(--accent);
  font: 500 11px/1.4 var(--font-mono);
  letter-spacing: 0.06em;
}
.hero-copy h1 {
  margin-top: 12px;
  max-width: 16ch;
  font-size: clamp(34px, 4.1vw, 54px);
  font-weight: 500;
  line-height: 1.04;
  color: var(--ink);
  text-wrap: balance;
}
.hero-copy h1 span {
  color: var(--accent);
  white-space: nowrap;
}
.hero-description {
  margin-block: 16px 24px;
  max-width: 44ch;
  color: var(--muted);
  font-size: 16px;
  line-height: 1.5;
  text-wrap: pretty;
}
.hero-cta-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 14px;
}

/* Tablet Hardware Mockup */
.tablet-mock {
  position: relative;
  padding: 8px;
  border-radius: 20px;
  background: #141416;
  box-shadow:
    0 24px 48px -12px rgba(0, 0, 0, 0.2),
    0 8px 18px -6px rgba(0, 0, 0, 0.1),
    inset 0 0 0 1px rgba(255, 255, 255, 0.14),
    0 0 0 1px rgba(0, 0, 0, 0.18);
}
.tablet-camera {
  position: absolute;
  top: 2px;
  left: 50%;
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: #27272a;
  box-shadow:
    inset 0 0 0 1px #09090b,
    0 0 0 1px rgba(255, 255, 255, 0.08);
  transform: translateX(-50%);
}
.tablet-screen {
  border-radius: 13px;
  background: #ffffff;
  overflow: hidden;
}
.hero-media {
  display: block;
  width: 100%;
  height: auto;
  aspect-ratio: 1360 / 660;
}

/* Unified Horizontal Rule Strip */
.rule-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin: clamp(32px, 4.5vw, 52px) 0 0;
  padding: 0;
  list-style: none;
  background: var(--surface);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-card);
  overflow: hidden;
}
.rule-item {
  padding: 22px 24px;
}
.rule-item + .rule-item {
  border-left: 1px solid var(--line);
}
.rule-num {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 28px;
  height: 24px;
  padding-inline: 8px;
  border-radius: var(--radius-pill);
  background: var(--accent-tint);
  color: var(--accent-ink);
  font: 500 12px/1 var(--font-mono);
}
.rule-item h2 {
  margin-top: 12px;
  font-size: 16.5px;
  font-weight: 500;
  color: var(--ink);
}
.rule-item p {
  margin-top: 6px;
  color: var(--muted);
  font-size: 13.5px;
  line-height: 1.48;
  text-wrap: pretty;
}

/* Team */
.team-section {
  padding-block: var(--landing-space);
  border-top: 1px solid var(--line);
  background: var(--surface-stage);
}
.team-heading {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  align-items: end;
  gap: 12px clamp(20px, 4vw, 48px);
  margin-bottom: 26px;
}
.team-heading h2 {
  margin-top: 6px;
  font-size: clamp(26px, 3.3vw, 38px);
  font-weight: 500;
  line-height: 1.08;
}
.section-note {
  color: var(--muted);
  font-size: 14.5px;
  line-height: 1.5;
  text-wrap: pretty;
}
.team-list {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 20px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.team-column {
  padding-top: 16px;
  border-top: 2px solid var(--line-strong);
  transition: border-color var(--duration-quick) var(--ease-smooth-out);
}
.team-column:hover {
  border-top-color: var(--accent);
}
.member-role {
  color: var(--accent);
  font-size: 12.5px;
  font-weight: 500;
}
.team-column h3 {
  margin-block: 6px 6px;
  font-size: 18px;
  line-height: 1.25;
  font-weight: 500;
}
.team-column h3 a {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--ink);
}
.team-column h3 a:hover {
  text-decoration: underline;
  text-underline-offset: 4px;
}
.member-work {
  color: var(--muted);
  font-size: 13.5px;
  line-height: 1.45;
  text-wrap: pretty;
}

/* Solid Emerald CTA Block */
.cta-emerald {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 20px 32px;
  margin-top: 36px;
  padding: clamp(24px, 3.6vw, 36px);
  border-radius: var(--radius-xl);
  background: #14532d;
  color: #ffffff;
}
.cta-copy {
  max-width: 48ch;
}
.cta-kicker {
  color: #86efac;
  font: 500 11px/1.4 var(--font-mono);
  letter-spacing: 0.06em;
}
.cta-emerald h2 {
  margin-block: 6px 8px;
  font-size: clamp(24px, 3vw, 32px);
  font-weight: 500;
}
.cta-copy p:last-child {
  color: #dcfce7;
  font-size: 14.5px;
  line-height: 1.48;
  text-wrap: pretty;
}
.cta-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

/* Footer */
.landing-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px 24px;
  min-height: 64px;
}
.footer-brand {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
}
.footer-links {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 18px;
  font-size: 13.5px;
  color: var(--muted);
}
.footer-links a {
  color: inherit;
}
.footer-links a:hover {
  color: var(--ink);
}
.footer-links .footer-top {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--ink);
  font-weight: 500;
}

@media (max-width: 980px) {
  .hero-layout,
  .team-heading,
  .rule-strip {
    grid-template-columns: 1fr;
  }
  .rule-item + .rule-item {
    border-left: 0;
    border-top: 1px solid var(--line);
  }
  .team-list {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 720px) {
  .header-content {
    grid-template-columns: 1fr auto;
    gap: 6px 12px;
    padding-block: 8px;
  }
  .landing-nav {
    grid-row: 2;
    grid-column: 1 / -1;
  }
  .team-list {
    grid-template-columns: 1fr;
  }
  .tablet-mock {
    padding: 6px;
    border-radius: 16px;
  }
  .tablet-camera {
    top: 1.5px;
    width: 3.5px;
    height: 3.5px;
  }
  .tablet-screen {
    border-radius: 10px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .t-learn-chevron,
  .t-learn-arm {
    transition: none;
  }
}
</style>
