<script setup lang="ts">
import { onMounted, ref } from 'vue'

const status = ref('Проверяем соединение…')
const loading = ref(false)

async function check() {
  loading.value = true
  try {
    const response = await fetch('/api/health', { cache: 'no-store' })
    const body = await response.json()
    if (response.ok && body.database === 'ok') status.value = 'API и PostgreSQL доступны'
    else if (response.status === 503 && body.database === 'unavailable')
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
  <h1>Среда разработки</h1>
  <p role="status">{{ status }}</p>
  <button :disabled="loading" @click="check">Проверить соединение</button>
</template>
