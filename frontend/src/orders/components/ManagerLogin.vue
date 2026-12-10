<script setup lang="ts">
import { nextTick, onMounted, ref, useTemplateRef } from 'vue'
import '../../landing/landing-tokens.css'
import { ApiError } from '../../api/http'
import type { login, SessionInfo } from '../../api/session'
import AppIcon from '../../ui/AppIcon.vue'

const props = withDefaults(
  defineProps<{
    authenticate: typeof login
    disabled?: boolean
    standalone?: boolean
    title?: string
    sessionError?: string
    checkingSession?: boolean
  }>(),
  {
    title: 'Войдите, чтобы открыть заявку',
    sessionError: '',
    checkingSession: false,
  },
)
const emit = defineEmits<{
  authenticated: [session: SessionInfo]
  'retry-session': []
}>()

const username = ref('')
const password = ref('')
const usernameInput = useTemplateRef('usernameInput')
const passwordInput = useTemplateRef('passwordInput')
const busy = ref(false)
const error = ref('')

onMounted(() => {
  if (!props.checkingSession) {
    usernameInput.value?.focus()
  }
})

async function submit() {
  if (busy.value || props.disabled || props.checkingSession) return
  busy.value = true
  error.value = ''
  try {
    const session = await props.authenticate({ username: username.value, password: password.value })
    emit('authenticated', session)
  } catch (cause) {
    if (!(cause instanceof ApiError)) throw cause
    error.value =
      cause.status === 401 ? 'Проверьте логин и пароль.' : 'Не удалось войти. Повторите попытку.'
  } finally {
    password.value = ''
    busy.value = false
    if (error.value) void nextTick(() => passwordInput.value?.focus())
  }
}
</script>

<template>
  <!-- Standalone Login Page in Landing v2 Technical Minimalism -->
  <div v-if="standalone" class="landing-v2 auth-shell">
    <header class="auth-header">
      <div class="lv2-rail auth-header-inner">
        <a class="auth-brand" href="/">
          <span class="auth-brand-mark" aria-hidden="true"></span>
          <span>FreshCore</span>
        </a>
        <a class="auth-back" href="/">
          <AppIcon name="arrow-left" :size="14" />
          <span>На главную</span>
        </a>
      </div>
    </header>

    <div class="auth-main-wrap">
      <div class="lv2-section-wrap auth-stage-band">
        <div class="lv2-rail lv2-crosshair-top lv2-crosshair-bottom auth-grid">
          <!-- Left: Login Form -->
          <section class="auth-form-col" aria-labelledby="login-title">
            <p class="lv2-kicker">ДОСТУП В КАБИНЕТ</p>
            <h1 id="login-title" class="auth-h1">{{ title }}</h1>

            <div v-if="sessionError" class="auth-notice" role="alert">
              <span>{{ sessionError }}</span>
              <button type="button" class="auth-retry" @click="emit('retry-session')">
                Повторить
              </button>
            </div>

            <form class="auth-form" @submit.prevent="submit">
              <label class="auth-field">
                <span>Логин</span>
                <input
                  ref="usernameInput"
                  v-model="username"
                  name="username"
                  autocomplete="username"
                  placeholder="manager"
                  required
                  :disabled="busy || disabled || checkingSession"
                />
              </label>

              <label class="auth-field">
                <span>Пароль</span>
                <input
                  ref="passwordInput"
                  v-model="password"
                  name="password"
                  type="password"
                  autocomplete="current-password"
                  placeholder="••••••••"
                  required
                  :disabled="busy || disabled || checkingSession"
                />
              </label>

              <p v-if="error" class="auth-error" role="alert">{{ error }}</p>

              <button
                type="submit"
                class="lv2-btn-primary auth-submit"
                :disabled="busy || disabled || checkingSession"
              >
                <span>{{
                  checkingSession ? 'Проверяем сессию…' : busy ? 'Входим…' : 'Войти'
                }}</span>
                <AppIcon v-if="!busy && !checkingSession" name="arrow-right" :size="15" />
              </button>
            </form>
          </section>

          <!-- Right: Contact & Demo Access -->
          <aside class="auth-contact-col" aria-labelledby="demo-access-title">
            <p class="lv2-kicker">ДЕМО И ПИЛОТ</p>
            <h2 id="demo-access-title" class="auth-h2">Нужен доступ или есть вопросы?</h2>
            <p class="auth-copy">
              Демо-стенд закрыт паролем. Напишите в Telegram — выдадим тестовый доступ и обсудим
              детали внедрения.
            </p>

            <a
              class="contact-card"
              href="https://t.me/houp_27"
              target="_blank"
              rel="noopener noreferrer"
            >
              <div class="contact-meta">
                <span class="contact-label">Telegram</span>
                <strong class="contact-handle">@houp_27</strong>
              </div>
              <AppIcon class="contact-ext" name="external-link" :size="15" />
            </a>

            <p class="auth-footnote">Аккаунты менеджеров для точек выдаёт администратор.</p>
          </aside>
        </div>
      </div>
    </div>
  </div>

  <!-- Embedded re-auth card inside workspace -->
  <section v-else class="sheet overview-panel order-state" aria-labelledby="login-title">
    <h2 id="login-title">{{ title }}</h2>
    <form class="account-form" @submit.prevent="submit">
      <label>
        Логин
        <input
          ref="usernameInput"
          v-model="username"
          name="username"
          autocomplete="username"
          required
          :disabled="busy || disabled"
        />
      </label>
      <label>
        Пароль
        <input
          ref="passwordInput"
          v-model="password"
          name="password"
          type="password"
          autocomplete="current-password"
          required
          :disabled="busy || disabled"
        />
      </label>
      <p v-if="error" class="critical" role="alert">{{ error }}</p>
      <button type="submit" class="button primary" :disabled="busy || disabled">
        {{ busy ? 'Входим…' : 'Войти' }}
      </button>
    </form>
  </section>
</template>

<style scoped>
.auth-shell {
  min-height: 100dvh;
  display: flex;
  flex-direction: column;
  background: var(--lv2-canvas);
}

.auth-header {
  border-bottom: 1px solid var(--lv2-rail);
  background: rgba(255, 255, 255, 0.9);
  backdrop-filter: blur(10px);
}

.auth-header-inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  min-height: 56px;
  padding-inline: clamp(16px, 2.5vw, 28px);
}

.auth-brand {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  color: var(--lv2-ink);
  font-size: 16px;
  font-weight: 600;
  letter-spacing: -0.02em;
}

.auth-brand-mark {
  display: grid;
  place-items: center;
  width: 20px;
  height: 20px;
  border: 1.75px solid var(--lv2-ink);
  border-radius: 50%;
}

.auth-brand-mark::after {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--lv2-signal-ok);
  content: '';
}

.auth-back {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--lv2-muted);
  font-size: 13.5px;
  font-weight: 500;
  transition: color var(--duration-quick) var(--ease-smooth-out);
}

.auth-back:hover {
  color: var(--lv2-ink);
}

.auth-main-wrap {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding-block: clamp(28px, 6vw, 64px);
}

.auth-stage-band {
  border-top: 1px solid var(--lv2-rail);
}

.auth-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
  background: var(--lv2-surface);
}

.auth-form-col {
  padding: clamp(28px, 4.2vw, 48px) clamp(20px, 3.6vw, 44px);
  border-right: 1px solid var(--lv2-rail);
}

.auth-contact-col {
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: clamp(28px, 4.2vw, 48px) clamp(20px, 3.6vw, 44px);
  background: var(--lv2-surface-subtle);
}

.auth-h1 {
  margin: 10px 0 0;
  color: var(--lv2-ink);
  font-size: clamp(26px, 3vw, 34px);
  font-weight: 500;
  line-height: 1.1;
  letter-spacing: -0.028em;
}

.auth-h2 {
  margin: 10px 0 0;
  color: var(--lv2-ink);
  font-size: clamp(20px, 2.2vw, 24px);
  font-weight: 500;
  line-height: 1.2;
  letter-spacing: -0.02em;
}

.auth-notice {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
  margin-top: 18px;
  padding: 10px 12px;
  border-radius: var(--lv2-radius-sm);
  border: 1px solid rgba(220, 38, 38, 0.22);
  background: var(--lv2-signal-risk-tint);
  color: var(--lv2-signal-risk);
  font-size: 13px;
}

.auth-retry {
  color: var(--lv2-ink);
  font-size: 12.5px;
  font-weight: 500;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.auth-form {
  display: grid;
  gap: 16px;
  margin-top: 24px;
  max-width: 380px;
}

.auth-field {
  display: grid;
  gap: 6px;
}

.auth-field span {
  color: var(--lv2-ink-secondary);
  font-size: 13px;
  font-weight: 500;
}

.auth-field input {
  width: 100%;
  min-height: 42px;
  padding: 0 12px;
  border: 1px solid var(--lv2-border-strong);
  border-radius: var(--lv2-radius-sm);
  background: var(--lv2-surface);
  color: var(--lv2-ink);
  font-size: 14.5px;
  transition:
    border-color var(--duration-quick) var(--ease-smooth-out),
    background-color var(--duration-quick) var(--ease-smooth-out);
}

.auth-field input::placeholder {
  color: var(--lv2-faint);
}

.auth-field input:focus {
  outline: none;
  border-color: var(--lv2-ink);
}

.auth-field input:disabled {
  background: var(--lv2-surface-subtle);
  color: var(--lv2-muted);
}

.auth-error {
  margin: 0;
  color: var(--lv2-signal-risk);
  font-size: 13px;
}

.auth-submit {
  width: 100%;
  min-height: 42px;
  margin-top: 4px;
}

.auth-submit:disabled {
  opacity: 0.6;
}

.auth-copy {
  margin: 12px 0 22px;
  color: var(--lv2-muted);
  font-size: 14px;
  line-height: 1.55;
  text-wrap: pretty;
}

.contact-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px;
  border: 1px solid var(--lv2-border-strong);
  border-radius: var(--lv2-radius-md);
  background: var(--lv2-surface);
  color: var(--lv2-ink);
  transition:
    border-color var(--duration-quick) var(--ease-smooth-out),
    background-color var(--duration-quick) var(--ease-smooth-out);
}

.contact-card:hover {
  border-color: var(--lv2-ink);
  background: var(--lv2-surface);
}

.contact-meta {
  display: grid;
  gap: 3px;
}

.contact-label {
  color: var(--lv2-muted);
  font: 500 11px/1.2 var(--font-mono);
  letter-spacing: 0.05em;
  text-transform: uppercase;
}

.contact-handle {
  font: 500 16px/1.2 var(--font-mono);
  color: var(--lv2-ink);
}

.contact-ext {
  color: var(--lv2-muted);
  transition:
    transform var(--duration-quick) var(--ease-smooth-out),
    color var(--duration-quick) var(--ease-smooth-out);
}

.contact-card:hover .contact-ext {
  color: var(--lv2-ink);
  transform: translate(2px, -2px);
}

.auth-footnote {
  margin: 18px 0 0;
  color: var(--lv2-faint);
  font-size: 12.5px;
  line-height: 1.45;
}

@media (max-width: 820px) {
  .auth-grid {
    grid-template-columns: 1fr;
  }

  .auth-form-col {
    border-right: 0;
    border-bottom: 1px solid var(--lv2-rail);
  }

  .auth-form {
    max-width: none;
  }
}
</style>
