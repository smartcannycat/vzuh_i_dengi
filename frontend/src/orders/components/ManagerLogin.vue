<script setup lang="ts">
import { onMounted, ref, useTemplateRef } from 'vue'
import { ApiError } from '../../api/http'
import { login } from '../../api/session'

const emit = defineEmits<{ authenticated: [] }>()
const username = ref('')
const password = ref('')
const usernameInput = useTemplateRef('usernameInput')
const busy = ref(false)
const error = ref('')

onMounted(() => usernameInput.value?.focus())

async function submit() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await login({ username: username.value, password: password.value })
    emit('authenticated')
  } catch (cause) {
    if (!(cause instanceof ApiError)) throw cause
    error.value =
      cause.status === 401 ? 'Проверьте логин и пароль.' : 'Не удалось войти. Повторите попытку.'
  } finally {
    password.value = ''
    busy.value = false
  }
}
</script>

<template>
  <section class="sheet overview-panel order-state" aria-labelledby="login-title">
    <h2 id="login-title">Войдите, чтобы открыть заявку</h2>
    <form class="manager-login" @submit.prevent="submit">
      <label>
        Логин
        <input
          ref="usernameInput"
          v-model="username"
          name="username"
          autocomplete="username"
          required
          :disabled="busy"
        />
      </label>
      <label>
        Пароль
        <input
          v-model="password"
          name="password"
          type="password"
          autocomplete="current-password"
          required
          :disabled="busy"
        />
      </label>
      <p v-if="error" class="critical" role="alert">{{ error }}</p>
      <button type="submit" class="button primary" :disabled="busy">
        {{ busy ? 'Входим…' : 'Войти' }}
      </button>
    </form>
  </section>
</template>
