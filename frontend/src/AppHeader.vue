<script setup lang="ts">
import { defineAsyncComponent, ref, watch } from 'vue'
import OrderIcon from './orders/components/OrderIcon.vue'

const props = defineProps<{
  analytics: boolean
  demo: boolean
  demoData: boolean
  workspace: boolean
  username?: string | null
  signingIn: boolean
  signingOut: boolean
}>()
const emit = defineEmits<{ logout: [] }>()
const AnalyticsModal = defineAsyncComponent(
  () => import('./analytics/components/AnalyticsModal.vue'),
)
const choosingRole = ref(false)
const roles = ['Менеджер точки', 'Управляющий']
const roleKey = 'vzuh-supply-demo-v1:role'
const role = ref(roles[0])
if (props.demo) {
  try {
    const saved = sessionStorage.getItem(roleKey)
    if (saved && roles.includes(saved)) role.value = saved
  } catch (cause) {
    if (!(cause instanceof DOMException && cause.name === 'SecurityError')) throw cause
  }
}

watch(
  () => props.analytics,
  () => {
    choosingRole.value = false
  },
)

function changeRole(selected: string) {
  role.value = selected
  choosingRole.value = false
  try {
    sessionStorage.setItem(roleKey, selected)
  } catch (cause) {
    if (!(
      cause instanceof DOMException && ['SecurityError', 'QuotaExceededError'].includes(cause.name)
    ))
      throw cause
  }
}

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
        <a href="#overview" :aria-current="analytics ? 'page' : undefined">Аналитика</a>
      </nav>
      <div class="header-controls">
        <a v-if="!demo" class="text-button" :href="'/?mode=demo' + (analytics ? '#overview' : '')"
          >Открыть демо</a
        >
        <button
          v-if="demo"
          class="role"
          type="button"
          aria-haspopup="dialog"
          @click="choosingRole = true"
        >
          <span class="role-icon" data-icon="user"><OrderIcon name="user" /></span>
          <span>{{ role }}</span>
        </button>
        <template v-else-if="username">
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
        </template>
      </div>
    </div>
  </header>
  <AnalyticsModal
    v-if="choosingRole"
    id="role-dialog"
    title="Роль в прототипе"
    @close="choosingRole = false"
  >
    <div class="choice-list">
      <button
        v-for="name in roles"
        :key="name"
        type="button"
        class="choice"
        @click="changeRole(name)"
      >
        <span class="factor-icon"><OrderIcon name="user" :size="18" /></span>
        <b>{{ name === 'Менеджер точки' ? 'Менеджер' : name }}</b>
        <svg
          v-if="role === name"
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.7"
          aria-hidden="true"
        >
          <path d="m4 12 5 5L20 6" />
        </svg>
      </button>
    </div>
  </AnalyticsModal>
</template>
