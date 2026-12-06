<script setup lang="ts">
import type { SessionInfo } from './api/session'
import type { WorkspaceSection } from './workspace'
import AppIcon from './ui/AppIcon.vue'

defineProps<{
  section: WorkspaceSection
  canViewOrders: boolean
  canViewAnalytics: boolean
  role: SessionInfo['role']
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
  <a
    class="skip-link"
    :href="role && section === 'order' ? '#order' : '#main'"
    @click.prevent="skip"
  >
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
        <span class="brand">FreshCore</span>
        <span class="module">Автозаказ</span>
      </div>
      <nav v-if="role" class="app-nav" aria-label="Основная навигация">
        <a
          v-if="canViewOrders"
          href="#order"
          :aria-current="section === 'order' ? 'page' : undefined"
        >
          {{ role === 'administrator' ? 'Заявки' : 'Заявка' }}
        </a>
        <a
          v-if="canViewAnalytics"
          href="#overview"
          :aria-current="section !== 'order' && section !== 'registration' ? 'page' : undefined"
        >
          Аналитика
        </a>
        <a
          v-if="role === 'administrator'"
          href="#registration"
          :aria-current="section === 'registration' ? 'page' : undefined"
        >
          Регистрация
        </a>
      </nav>
      <div v-if="username" class="header-controls">
        <span class="role">
          <span class="role-icon" data-icon="user"><AppIcon name="user" /></span>
          <span>
            <span class="app-point" :title="username">{{ username }}</span>
            <span v-if="role">{{ role === 'administrator' ? 'Управляющий' : 'Менеджер' }}</span>
          </span>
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
