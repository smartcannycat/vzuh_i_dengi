<script setup lang="ts">
import { onMounted } from 'vue'
import AppIcon from '../ui/AppIcon.vue'
import LandingResearch from './LandingResearch.vue'
import orderScreenshot from './supply-order.png'

const navigation = [
  { id: 'solution', label: 'Решение' },
  { id: 'results', label: 'Показатели' },
  { id: 'team', label: 'Команда' },
]

const team = [
  {
    name: 'klontaler',
    role: 'Фронтенд',
    work: 'Кабинет менеджера, заявка и аналитика точки',
    profile: 'https://github.com/klontaler',
  },
  {
    name: 'FFkulator',
    role: 'Бэкенд',
    work: 'API заказов, сверка продаж и имитатор 1С',
  },
  {
    name: 'noobweer',
    role: 'Данные и инфраструктура',
    work: 'Аудит данных, генератор истории и подключение модели',
    profile: 'https://github.com/noobweer',
  },
  {
    name: 'Alexhoup27',
    role: 'Машинное обучение',
    work: 'Прогноз спроса и подбор объёмов заказа',
    profile: 'https://github.com/Alexhoup27',
  },
]

onMounted(() => {
  const id = location.hash.slice(1)
  document.getElementById(id)?.scrollIntoView()
})
</script>

<template>
  <div id="top" class="landing">
    <a class="skip-link" href="#landing-main">К содержанию</a>
    <header class="landing-header">
      <div class="landing-frame header-content">
        <a class="landing-brand" href="#top">
          <span class="landing-mark" aria-hidden="true"></span>
          FreshCore
        </a>
        <nav class="landing-nav" aria-label="Разделы лендинга">
          <a v-for="item in navigation" :key="item.id" :href="`#${item.id}`">{{ item.label }}</a>
        </nav>
        <a class="landing-button landing-button--outline" href="/app">
          Войти <AppIcon name="arrow-right" />
        </a>
      </div>
    </header>

    <main id="landing-main" tabindex="-1">
      <section id="solution" class="hero" aria-labelledby="solution-title">
        <div class="landing-frame hero-layout">
          <div class="hero-copy">
            <p class="hero-label">Автозаказ готовой еды</p>
            <h1 id="solution-title">Сколько порций заказать <span>на завтра?</span></h1>
            <p class="hero-description">
              FreshCore прогнозирует спрос и сравнивает три варианта поставки по риску дефицита,
              стоимости списаний и ожидаемой прибыли. Менеджер правит порции и подтверждает заказ
              для всех цехов.
            </p>
            <a class="landing-button" href="#results">
              Посмотреть показатели <AppIcon name="chevron-down" :size="18" />
            </a>
          </div>
          <img
            class="hero-image"
            :src="orderScreenshot"
            alt="Демозаявка FreshCore с тремя вариантами поставки, финансовой оценкой и порциями по блюдам"
            width="2176"
            height="1620"
            fetchpriority="high"
          />
        </div>
      </section>

      <LandingResearch class="landing-frame" />

      <section id="team" class="team" aria-labelledby="team-title">
        <div class="landing-frame">
          <div class="team-heading">
            <h2 id="team-title">Кто сделал FreshCore</h2>
            <p>
              Мы разобрали, как магазин заказывает еду и ведёт учёт в 1С, собрали прогноз спроса и
              довели его до рабочего кабинета, где менеджер может изменить и подтвердить заказ.
            </p>
          </div>
          <ul id="team-members" class="team-grid">
            <li v-for="member in team" :key="member.name">
              <p class="member-role">{{ member.role }}</p>
              <h3>
                <a v-if="member.profile" :href="member.profile">
                  {{ member.name }} <AppIcon name="arrow-right" />
                </a>
                <template v-else>{{ member.name }}</template>
              </h3>
              <p class="member-work">{{ member.work }}</p>
            </li>
          </ul>

          <div class="collaboration">
            <h2>Начнём с одной точки?</h2>
            <div class="collaboration-copy">
              <p>
                Готовы проверить FreshCore вместе с вами. Начнём с истории одной точки и заранее
                договоримся, как сравнивать продажи, списания и дефицит. Открыты и к другим задачам
                — от веб-сервисов и аналитики до интеграций с учётными системами.
              </p>
              <a class="landing-link" href="#team-members">
                Профили команды на GitHub <AppIcon name="arrow-right" />
              </a>
            </div>
          </div>
        </div>
      </section>
    </main>

    <footer class="landing-frame landing-footer">
      <span>FreshCore</span>
      <a class="landing-link" href="#top">Наверх <AppIcon name="chevron-down" /></a>
    </footer>
  </div>
</template>

<style scoped>
.landing {
  --landing-gutter: clamp(18px, 5vw, 72px);
  --landing-space: clamp(52px, 7vw, 96px);
  --landing-paper: #f7f5eb;
  --landing-green: #14281e;
  --landing-ink: #1b2b20;
  --landing-muted: #505d51;
  --landing-line: #d7d9ca;
  --landing-accent: #d7ef9a;
  color: var(--landing-ink);
  background: var(--landing-paper);
}
.landing-frame {
  width: min(1240px, calc(100% - 2 * var(--landing-gutter)));
  margin-inline: auto;
}
.landing main {
  padding-bottom: 0;
}
.landing a {
  color: inherit;
}
.landing :focus-visible {
  outline: 2px solid currentColor;
  outline-offset: 4px;
}
.landing :deep(section[id]),
.landing :deep(#research),
#team-members {
  scroll-margin-top: 16px;
}
.landing-header,
.hero {
  background: var(--landing-green);
  color: var(--landing-paper);
}
.landing-header {
  border-bottom: 1px solid #ffffff29;
}
.header-content {
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  align-items: center;
  gap: 20px;
  min-height: 72px;
}
.landing-brand {
  display: inline-flex;
  align-items: center;
  justify-self: start;
  gap: 10px;
  font-size: 24px;
  font-weight: 720;
  letter-spacing: -0.06em;
  text-decoration: none;
}
.landing-mark {
  display: grid;
  width: 25px;
  height: 25px;
  place-items: center;
  border: 2px solid currentColor;
  border-radius: 50%;
  color: var(--landing-accent);
}
.landing-mark::after {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: currentColor;
  content: '';
}
.landing-nav {
  display: flex;
  flex-wrap: wrap;
  gap: 4px clamp(15px, 3vw, 40px);
}
.landing-nav a {
  padding-block: 9px;
  text-decoration: none;
}
.landing-button,
.landing-link {
  display: inline-flex;
  width: fit-content;
  min-height: 44px;
  align-items: center;
  justify-content: center;
  gap: 10px;
  font-weight: 650;
}
.landing a.landing-button {
  padding: 8px 18px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: var(--landing-accent);
  color: var(--landing-green);
  text-decoration: none;
}
.landing a.landing-button:hover {
  background: #e6f8bd;
}
.landing a.landing-button--outline {
  justify-self: end;
  border-color: #ffffff61;
  background: transparent;
  color: inherit;
}
.landing a.landing-button--outline:hover {
  background: #ffffff12;
}
.landing .landing-button:focus-visible {
  outline-color: var(--landing-accent);
}
.landing-link,
.landing-nav a:hover,
.team-grid a:hover {
  text-decoration: underline;
  text-underline-offset: 4px;
}
.hero {
  padding-block: clamp(28px, 4vw, 56px) clamp(36px, 5vw, 70px);
}
.hero-layout {
  display: grid;
  grid-template-columns: minmax(0, 0.96fr) minmax(0, 1fr);
  align-items: center;
  gap: clamp(24px, 5vw, 70px);
}
.hero-label {
  margin-bottom: clamp(10px, 2vw, 20px);
  color: var(--landing-accent);
  font-weight: 650;
}
.hero h1 {
  max-width: 13ch;
  font-size: clamp(40px, 5.65vw, 84px);
  font-weight: 570;
  line-height: 0.99;
  letter-spacing: -0.065em;
  text-wrap: balance;
}
.hero h1 span {
  color: var(--landing-accent);
  white-space: nowrap;
}
.hero-description {
  max-width: 48ch;
  margin-block: clamp(14px, 2vw, 25px) clamp(19px, 2.4vw, 32px);
  color: #dce5d8;
  font-size: clamp(15px, 1.4vw, 19px);
  line-height: 1.55;
}
.hero-image {
  display: block;
  width: 100%;
  height: auto;
  border: 1px solid #ffffff40;
  border-radius: 8px;
}
.team {
  padding-block: var(--landing-space);
  border-top: 1px solid var(--landing-line);
  background: #eeeee3;
}
.team-heading,
.collaboration {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  align-items: start;
  gap: 16px clamp(24px, 5vw, 68px);
}
.team h2 {
  max-width: 15ch;
  font-size: clamp(35px, 4.3vw, 61px);
  line-height: 1;
  letter-spacing: -0.06em;
  text-wrap: balance;
}
.team-heading p,
.collaboration-copy p {
  max-width: 56ch;
  color: var(--landing-muted);
  font-size: clamp(16px, 1.4vw, 19px);
  line-height: 1.55;
}
.team-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 22px clamp(16px, 3vw, 40px);
  margin: clamp(24px, 4vw, 52px) 0 0;
  padding: 0;
  list-style: none;
}
.team-grid > li {
  padding-top: 16px;
  border-top: 1px solid #979f8f;
}
.team-grid h3 {
  margin-block: 4px 8px;
  font-size: clamp(20px, 2.1vw, 29px);
  font-weight: 630;
  letter-spacing: -0.04em;
}
.team-grid a {
  display: inline-flex;
  min-height: 34px;
  align-items: center;
  gap: 5px;
  text-decoration: none;
}
.member-role,
.member-work {
  color: var(--landing-muted);
}
.member-role {
  font-size: 13px;
  font-weight: 650;
}
.collaboration {
  margin-top: clamp(34px, 6vw, 75px);
  padding: clamp(22px, 4vw, 56px);
  border-radius: 8px;
  background: var(--landing-green);
  color: var(--landing-accent);
}
.collaboration-copy p {
  color: var(--landing-paper);
}
.collaboration .landing-link {
  margin-top: 12px;
}
.landing-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 64px;
  gap: 12px;
}
.landing-footer span {
  font-size: 18px;
  font-weight: 720;
  letter-spacing: -0.05em;
}
.landing-footer svg {
  transform: rotate(180deg);
}
@media (max-width: 920px) {
  .team-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 740px) {
  .header-content {
    grid-template-columns: 1fr auto;
    gap: 4px 12px;
    padding-block: 8px 4px;
  }
  .landing-nav {
    grid-row: 2;
    grid-column: 1 / -1;
    font-size: 14px;
  }
  .hero-layout,
  .team-heading,
  .collaboration {
    grid-template-columns: 1fr;
  }
  .hero h1 {
    font-size: clamp(39px, 9.6vw, 64px);
  }
}
@media (max-width: 370px) {
  .hero {
    padding-block: 20px 24px;
  }
  .hero-image {
    aspect-ratio: 1.7;
    object-fit: cover;
    object-position: center top;
  }
  .team-grid {
    grid-template-columns: 1fr;
  }
}
</style>
