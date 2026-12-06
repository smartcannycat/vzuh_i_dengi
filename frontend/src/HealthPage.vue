<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { checkHealth, type HealthStatus } from './api/health'

const status = ref<HealthStatus | null>(null)
const loading = ref(false)

async function check() {
  if (loading.value) return
  loading.value = true
  status.value = null
  try {
    status.value = await checkHealth()
  } finally {
    loading.value = false
  }
}

onMounted(check)
</script>

<template>
  <main class="frame health-page">
    <h1>Состояние сервиса</h1>
    <p role="status" :class="{ critical: status?.failed }">
      {{ status?.message ?? 'Проверяем соединение…' }}
    </p>
    <button class="button" type="button" :aria-disabled="loading" @click="check">
      Проверить соединение
    </button>
  </main>
</template>

<style scoped>
button[aria-disabled='true'] {
  opacity: 0.6;
  cursor: default;
}
</style>
