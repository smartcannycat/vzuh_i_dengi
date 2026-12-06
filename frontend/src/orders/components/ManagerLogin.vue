<script setup lang="ts">
import { nextTick, onMounted, ref, useTemplateRef } from 'vue'
import { ApiError } from '../../api/http'
import type { login, SessionInfo } from '../../api/session'

const props = withDefaults(
  defineProps<{
    authenticate: typeof login
    disabled?: boolean
    standalone?: boolean
    title?: string
  }>(),
  { title: 'Войдите, чтобы открыть заявку' },
)
const emit = defineEmits<{ authenticated: [session: SessionInfo] }>()
const username = ref('')
const password = ref('')
const usernameInput = useTemplateRef('usernameInput')
const passwordInput = useTemplateRef('passwordInput')
const busy = ref(false)
const error = ref('')

onMounted(() => usernameInput.value?.focus())

async function submit() {
  if (busy.value || props.disabled) return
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
  <section
    class="sheet"
    :class="standalone ? 'login-card' : 'overview-panel order-state'"
    aria-labelledby="login-title"
  >
    <p v-if="standalone" class="login-brand">FreshCore</p>
    <component :is="standalone ? 'h1' : 'h2'" id="login-title">{{ title }}</component>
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
      <p v-if="standalone" class="muted">Аккаунт менеджера создаёт администратор.</p>
    </form>
  </section>
</template>

<style scoped>
.login-card {
  padding: clamp(20px, 5vw, 32px);
}
.login-brand {
  margin-bottom: 8px;
  color: var(--muted);
  font-size: 13px;
}
.login-card .account-form {
  gap: 16px;
  max-width: none;
  margin-top: 24px;
}
.login-card :is(input, .button) {
  min-height: 44px;
}
</style>
