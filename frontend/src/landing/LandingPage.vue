<script setup lang="ts">
import { onMounted } from 'vue'
import '../lib/ui-generation/text-image-generation.css'
import '../lib/ui-generation/ui-generation.css'
import './landing-tokens.css'
import AppIcon from '../ui/AppIcon.vue'
import HeroOrderStage from './HeroOrderStage.vue'
import LandingCasesBento from './LandingCasesBento.vue'
import LandingResearch from './LandingResearch.vue'

const navigation = [
  { id: 'scenarios', label: 'Сценарии' },
  { id: 'results', label: 'Показатели' },
  { id: 'team', label: 'Команда' },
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

onMounted(() => {
  const id = location.hash.slice(1)
  if (id) {
    document.getElementById(id)?.scrollIntoView()
  }
})
</script>

<template>
  <div id="top" class="landing-v2">
    <a class="skip-link" href="#landing-main">К содержанию</a>

    <!-- Sticky Header -->
    <header class="lv2-header">
      <div class="lv2-rail header-inner">
        <a class="brand" href="#top">
          <span class="brand-mark" aria-hidden="true"></span>
          <span>FreshCore</span>
        </a>

        <nav class="header-nav" aria-label="Разделы лендинга">
          <a v-for="item in navigation" :key="item.id" :href="`#${item.id}`">{{ item.label }}</a>
        </nav>

        <div class="header-actions">
          <a class="header-login" href="/app">
            <span>Войти</span>
            <AppIcon name="arrow-right" :size="14" />
          </a>
        </div>
      </div>
    </header>

    <main id="landing-main" tabindex="-1">
      <!-- Hero + Interactive StageShow with ui-generation -->
      <section id="solution" class="lv2-section-wrap" aria-labelledby="solution-title">
        <div class="lv2-rail lv2-crosshair-bottom">
          <div class="hero-copy">
            <h1 id="solution-title">Сколько порций заказать на завтра?</h1>
            <p class="hero-lead">
              Система рассчитывает поставку по 77 блюдам на 20 сценариях спроса, показывает выручку
              и риски.
            </p>
            <div class="hero-cta-row">
              <a class="lv2-btn-primary t-learn" href="/app?branch=demo#order">
                <span>Открыть демо</span>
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
              <a class="lv2-btn-secondary" href="#results">
                <span>Показатели модели</span>
                <AppIcon name="chevron-down" :size="15" />
              </a>
            </div>
          </div>

          <HeroOrderStage />
        </div>
      </section>

      <!-- Breathing band -->
      <div class="lv2-band" aria-hidden="true">
        <div class="lv2-rail lv2-band-inner"></div>
      </div>

      <!-- 2x2 StageShow Bento Cases -->
      <LandingCasesBento />

      <!-- Breathing band -->
      <div class="lv2-band" aria-hidden="true">
        <div class="lv2-rail lv2-band-inner"></div>
      </div>

      <!-- Research / Metrics -->
      <LandingResearch />

      <!-- Breathing band -->
      <div class="lv2-band" aria-hidden="true">
        <div class="lv2-rail lv2-band-inner"></div>
      </div>

      <!-- Team -->
      <section id="team" class="lv2-section-wrap" aria-labelledby="team-title">
        <div class="lv2-rail lv2-crosshair-top">
          <div class="team-header">
            <div>
              <p class="lv2-kicker">КОМАНДА ПРОЕКТА</p>
              <h2 id="team-title" class="lv2-h2">Кто сделал FreshCore</h2>
            </div>
            <p class="team-note">
              Объединили аудит данных точки, модель спроса, серверный расчёт и кабинет ежедневного
              заказа.
            </p>
          </div>

          <ul id="team-members" class="team-grid">
            <li v-for="member in team" :key="member.name" class="team-cell">
              <p class="member-role">{{ member.role }}</p>
              <h3>
                <a :href="member.profile" target="_blank" rel="noopener noreferrer">
                  <span>{{ member.name }}</span>
                  <AppIcon class="member-ext" name="external-link" :size="13" />
                </a>
              </h3>
              <p class="member-work">{{ member.work }}</p>
            </li>
          </ul>
        </div>
      </section>

      <!-- Calm Typographic Closing CTA -->
      <section class="lv2-section-wrap" aria-labelledby="cta-title">
        <div class="lv2-rail lv2-crosshair-top lv2-crosshair-bottom cta-block">
          <p class="lv2-kicker">ДЕМО-СТЕНД</p>
          <h2 id="cta-title" class="lv2-h2">Проверьте расчёт на реальной заявке</h2>
          <p class="cta-desc">
            Откройте черновик поставки на завтра, измените порции и сравните три стратегии.
          </p>
          <div class="cta-actions">
            <a class="lv2-btn-primary" href="/app?branch=demo#order">
              <span>Открыть демо</span>
              <AppIcon name="arrow-right" :size="15" />
            </a>
          </div>
        </div>
      </section>
    </main>

    <!-- Footer -->
    <footer class="lv2-footer-wrap">
      <div class="lv2-rail footer-grid">
        <div class="footer-brand-col">
          <a class="brand" href="#top">
            <span class="brand-mark brand-mark--sm" aria-hidden="true"></span>
            <span>FreshCore</span>
          </a>
          <p class="footer-caption">
            Автозаказ готовой еды для Вжух-Маркета (Владивосток). Демостенд работает на
            синтетической истории 77 блюд.
          </p>
        </div>

        <div class="footer-col">
          <p class="footer-col-title">Разделы</p>
          <a href="#scenarios">Сценарии</a>
          <a href="#results">Показатели</a>
          <a href="#team">Команда</a>
        </div>

        <div class="footer-col">
          <p class="footer-col-title">Проект</p>
          <a href="/app?branch=demo#order">Открыть демо</a>
          <a
            href="https://github.com/smartcannycat/vzuh_i_dengi"
            target="_blank"
            rel="noopener noreferrer"
          >
            GitHub
          </a>
          <a class="footer-top" href="#top">
            <span>Наверх</span>
            <AppIcon name="arrow-up" :size="13" />
          </a>
        </div>
      </div>
    </footer>
  </div>
</template>

<style scoped>
.landing-v2 main {
  padding-bottom: 0;
}

.landing-v2 :deep(section[id]),
.landing-v2 :deep(#research),
#team-members {
  scroll-margin-top: 72px;
}

/* Header */
.lv2-header {
  position: sticky;
  top: 0;
  z-index: var(--z-sticky-panel);
  background: rgba(255, 255, 255, 0.9);
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--lv2-rail);
}

.header-inner {
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  align-items: center;
  gap: 16px;
  min-height: 56px;
  padding-inline: clamp(16px, 2.5vw, 28px);
}

.brand {
  display: inline-flex;
  align-items: center;
  justify-self: start;
  gap: 9px;
  color: var(--lv2-ink);
  font-size: 16px;
  font-weight: 600;
  letter-spacing: -0.02em;
}

.brand-mark {
  display: grid;
  place-items: center;
  width: 20px;
  height: 20px;
  border: 1.75px solid var(--lv2-ink);
  border-radius: 50%;
  flex: none;
}

.brand-mark::after {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--lv2-signal-ok);
  content: '';
}

.brand-mark--sm {
  width: 17px;
  height: 17px;
  border-width: 1.5px;
}

.brand-mark--sm::after {
  width: 5px;
  height: 5px;
}

.header-nav {
  display: flex;
  flex-wrap: wrap;
  gap: 4px clamp(16px, 2.6vw, 32px);
}

.header-nav a {
  padding: 6px 2px;
  color: var(--lv2-muted);
  font-size: 13.5px;
  font-weight: 500;
  transition: color var(--duration-quick) var(--ease-smooth-out);
}

.header-nav a:hover {
  color: var(--lv2-ink);
}

.header-actions {
  justify-self: end;
}

.header-login {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 34px;
  padding: 0 13px;
  border-radius: var(--lv2-radius-pill);
  border: 1px solid var(--lv2-border-strong);
  background: var(--lv2-surface);
  color: var(--lv2-ink);
  font-size: 13px;
  font-weight: 500;
  transition:
    background-color var(--duration-quick) var(--ease-smooth-out),
    border-color var(--duration-quick) var(--ease-smooth-out);
}

.header-login:hover {
  background: var(--lv2-surface-subtle);
  border-color: rgba(0, 0, 0, 0.28);
}

/* Hero Copy */
.hero-copy {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  padding: clamp(48px, 6.6vw, 84px) clamp(18px, 3vw, 36px) clamp(36px, 4.8vw, 56px);
}

.hero-copy h1 {
  margin: 0;
  max-width: 17ch;
  color: var(--lv2-ink);
  font-size: clamp(36px, 4.8vw, 56px);
  font-weight: 500;
  line-height: 1.04;
  letter-spacing: -0.032em;
  text-wrap: balance;
}

.hero-lead {
  margin: 18px 0 28px;
  max-width: 50ch;
  color: var(--lv2-muted);
  font-size: clamp(15px, 1.3vw, 17px);
  line-height: 1.55;
  text-wrap: pretty;
}

.hero-cta-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 10px;
}

/* Learn-more chevron hover (transitions-dev #24) */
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

/* Team */
.team-header {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(0, 0.9fr);
  align-items: end;
  gap: 14px 36px;
  padding: clamp(32px, 4.5vw, 52px) clamp(18px, 3vw, 36px) clamp(24px, 3.2vw, 32px);
  border-bottom: 1px solid var(--lv2-rail);
}

.team-header .lv2-h2 {
  margin-top: 8px;
}

.team-note {
  margin: 0;
  color: var(--lv2-muted);
  font-size: 14.5px;
  line-height: 1.52;
  max-width: 46ch;
  justify-self: end;
  text-wrap: pretty;
}

.team-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin: 0;
  padding: 0;
  list-style: none;
}

.team-cell {
  padding: 22px clamp(16px, 2.2vw, 24px) 26px;
  background: var(--lv2-surface);
  transition: background-color var(--duration-quick) var(--ease-smooth-out);
}

.team-cell + .team-cell {
  border-left: 1px solid var(--lv2-rail);
}

.team-cell:hover {
  background: var(--lv2-surface-subtle);
}

.member-role {
  margin: 0;
  color: var(--lv2-faint);
  font: 500 11px/1.3 var(--font-mono);
  letter-spacing: 0.05em;
  text-transform: uppercase;
}

.team-cell h3 {
  margin: 8px 0 6px;
  font-size: 16.5px;
  font-weight: 500;
  line-height: 1.25;
  letter-spacing: -0.015em;
}

.team-cell h3 a {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--lv2-ink);
}

.team-cell h3 a:hover {
  text-decoration: underline;
  text-underline-offset: 4px;
}

.member-ext {
  color: var(--lv2-faint);
  transition:
    transform var(--duration-quick) var(--ease-smooth-out),
    color var(--duration-quick) var(--ease-smooth-out);
}

.team-cell h3 a:hover .member-ext {
  color: var(--lv2-ink);
  transform: translate(2px, -2px);
}

.member-work {
  margin: 0;
  color: var(--lv2-muted);
  font-size: 13.5px;
  line-height: 1.46;
  text-wrap: pretty;
}

/* Closing CTA */
.cta-block {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  padding: clamp(48px, 6.4vw, 80px) clamp(18px, 3vw, 36px);
  background: var(--lv2-surface);
}

.cta-block .lv2-h2 {
  margin-top: 10px;
  max-width: 20ch;
}

.cta-desc {
  margin: 14px 0 26px;
  max-width: 44ch;
  color: var(--lv2-muted);
  font-size: 15px;
  line-height: 1.54;
  text-wrap: pretty;
}

.cta-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 10px;
}

/* Footer */
.lv2-footer-wrap {
  background: var(--lv2-surface-subtle);
}

.footer-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.6fr) repeat(2, minmax(0, 0.75fr));
  gap: 28px 24px;
  padding: clamp(32px, 4vw, 48px) clamp(18px, 3vw, 36px);
}

.footer-brand-col {
  display: grid;
  align-content: start;
  gap: 10px;
}

.footer-caption {
  margin: 0;
  max-width: 36ch;
  color: var(--lv2-muted);
  font-size: 13px;
  line-height: 1.5;
}

.footer-col {
  display: grid;
  align-content: start;
  gap: 9px;
}

.footer-col-title {
  margin: 0 0 2px;
  color: var(--lv2-ink);
  font: 500 11px/1.3 var(--font-mono);
  letter-spacing: 0.05em;
  text-transform: uppercase;
}

.footer-col a {
  width: fit-content;
  color: var(--lv2-muted);
  font-size: 13.5px;
  transition: color var(--duration-quick) var(--ease-smooth-out);
}

.footer-col a:hover {
  color: var(--lv2-ink);
}

.footer-top {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--lv2-ink) !important;
  font-weight: 500;
}

@media (max-width: 960px) {
  .team-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .team-cell:nth-child(odd) {
    border-left: 0;
  }

  .team-cell:nth-child(n + 3) {
    border-top: 1px solid var(--lv2-rail);
  }

  .team-header {
    grid-template-columns: 1fr;
  }

  .team-note {
    justify-self: start;
  }

  .footer-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .footer-brand-col {
    grid-column: 1 / -1;
  }
}

@media (max-width: 640px) {
  .header-inner {
    grid-template-columns: 1fr auto;
    padding-block: 8px;
    gap: 8px 12px;
  }

  .header-nav {
    grid-row: 2;
    grid-column: 1 / -1;
  }

  .team-grid {
    grid-template-columns: 1fr;
  }

  .team-cell + .team-cell {
    border-left: 0;
    border-top: 1px solid var(--lv2-rail);
  }

  .footer-grid {
    grid-template-columns: 1fr;
  }
}

@media (prefers-reduced-motion: reduce) {
  .t-learn-chevron,
  .t-learn-arm {
    transition: none;
  }
}
</style>
