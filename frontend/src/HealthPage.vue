<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { createHttp } from './api/http'

const request = createHttp()

const status = ref('Проверяем соединение…')
const loading = ref(false)

async function check() {
  loading.value = true
  try {
    const { status: code, body } = await request('/api/health', { accept: [503] })
    const database = body && typeof body === 'object' && 'database' in body ? body.database : null
    if (code === 200 && database === 'ok') status.value = 'API и PostgreSQL доступны'
    else if (code === 503 && database === 'unavailable')
      status.value = 'API доступен, PostgreSQL недоступен'
    else status.value = 'API вернул неожиданный ответ'
  } catch {
    status.value = 'Нет ответа от API'
  } finally {
    loading.value = false
  }
}

onMounted(check)
</script>

<template>
  <main class="frame health-page">
    <h1>Среда разработки</h1>
    <p role="status">{{ status }}</p>
    <button class="button" type="button" :disabled="loading" @click="check">
      Проверить соединение
    </button>
  </main>
</template>
