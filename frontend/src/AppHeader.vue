<script setup lang="ts">
import OrderIcon from './orders/components/OrderIcon.vue'

defineProps<{
  analytics: boolean
  canViewAnalytics: boolean
  demoData: boolean
  workspace: boolean
  username?: string | null
  signingIn: boolean
  signingOut: boolean
}>()
const emit = defineEmits<{ logout: [] }>()

function skip() {
  document.querySelector<HTMLElement>('main[tabindex="-1"]')?.focus()
}
</script>

<template>
  <a class="skip-link" :href="analytics || !workspace ? '#main' : '#order'" @click.prevent="skip">
    К содержанию
  </a>
  <header class="app-header">
    <div class="frame header-inner">
      <div class="identity">
        <svg class="brand-mark" viewBox="0 0 32 32" width="32" height="32" aria-hidden="true">
          <rect x="1" y="1" width="30" height="30" rx="8" fill="currentColor" />
          <path
            d="m6.8 18 5.3-7.1h4.2L11 18zm6.2 0 5.3-7.1h4.2L17.2 18zm6.2 0 4.7-6.3v6.2l-2.7 3.6h-4.1z"
            fill="#fff"
          />
        </svg>
        <span class="brand">Вжух и Суши</span>
        <span class="module">{{ demoData ? 'Автозаказ · Демо' : 'Автозаказ' }}</span>
      </div>
      <nav v-if="workspace" class="app-nav" aria-label="Основная навигация">
        <a href="#order" :aria-current="analytics ? undefined : 'page'">Заявка</a>
        <a v-if="canViewAnalytics" href="#overview" :aria-current="analytics ? 'page' : undefined">
          Аналитика
        </a>
      </nav>
      <div v-if="username" class="header-controls">
        <span class="role">
          <span class="role-icon" data-icon="user"><OrderIcon name="user" /></span>
          <span class="app-point" :title="username">{{ username }}</span>
        </span>
        <button
          type="button"
          class="text-button"
          :disabled="signingIn || signingOut"
          @click="emit('logout')"
        >
          {{ signingOut ? 'Выходим…' : 'Выйти' }}
        </button>
      </div>
    </div>
  </header>
</template>
