<script setup lang="ts">
import { onClickOutside } from '@vueuse/core'
import { ref, useTemplateRef } from 'vue'
import type { SessionInfo } from './api/session'
import AppIcon from './ui/AppIcon.vue'
import type { WorkspaceSection } from './workspace'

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

const menuOpen = ref(false)
const profileWrap = useTemplateRef('profileWrap')
onClickOutside(profileWrap, () => {
  menuOpen.value = false
})

function skip() {
  document.querySelector<HTMLElement>('main[tabindex="-1"]')?.focus()
}

function handleLogout() {
  menuOpen.value = false
  emit('logout')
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
        <span class="brand-mark" aria-hidden="true"></span>
        <span class="brand">FreshCore</span>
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
      <div
        v-if="username"
        ref="profileWrap"
        class="profile-wrap"
        @keydown.escape="menuOpen = false"
      >
        <button
          type="button"
          class="profile-capsule"
          aria-haspopup="menu"
          :aria-expanded="menuOpen"
          @click="menuOpen = !menuOpen"
        >
          <span class="profile-avatar" aria-hidden="true">
            <AppIcon name="user" :size="14" />
          </span>
          <span class="profile-name" :title="username">{{ username }}</span>
          <span v-if="role" class="profile-role">
            · {{ role === 'administrator' ? 'Управляющий' : 'Менеджер' }}
          </span>
          <AppIcon
            name="chevron-down"
            :size="13"
            class="profile-chevron"
            :class="{ 'is-open': menuOpen }"
          />
        </button>
        <div
          class="t-dropdown profile-menu"
          data-origin="top-right"
          :class="{ 'is-open': menuOpen }"
          role="menu"
          aria-label="Меню профиля"
        >
          <div class="profile-menu-meta">
            <strong>{{ username }}</strong>
            <span v-if="role" class="muted">{{
              role === 'administrator' ? 'Управляющий' : 'Менеджер'
            }}</span>
          </div>
          <button
            type="button"
            role="menuitem"
            class="profile-menu-action"
            :disabled="signingIn || signingOut"
            @click="handleLogout"
          >
            <AppIcon name="log-out" :size="14" />
            <span>{{ signingOut ? 'Выходим…' : 'Выйти' }}</span>
          </button>
        </div>
      </div>
    </div>
  </header>
</template>

<style scoped>
.brand-mark {
  display: grid;
  width: 24px;
  height: 24px;
  place-items: center;
  border: 2px solid #16a34a;
  border-radius: 50%;
  flex: none;
}
.brand-mark::after {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #16a34a;
  content: '';
}
.profile-wrap {
  position: relative;
}
.profile-capsule {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 36px;
  padding: 3px 12px 3px 4px;
  border-radius: var(--radius-pill);
  background: var(--surface-stage);
  box-shadow: var(--shadow-stage);
  font-size: 13px;
  color: var(--ink);
  transition: background-color var(--duration-quick) var(--ease-smooth-out);
}
.profile-capsule:hover,
.profile-capsule[aria-expanded='true'] {
  background: var(--surface-well);
}
.profile-avatar {
  display: inline-grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: var(--surface);
  color: var(--ink);
  box-shadow:
    0 1px 2px rgba(0, 0, 0, 0.06),
    inset 0 0 0 1px rgba(0, 0, 0, 0.05);
  flex: none;
}
.profile-name {
  max-width: 140px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 500;
}
.profile-role {
  color: var(--muted);
  white-space: nowrap;
}
.profile-chevron {
  color: var(--muted);
  transition: transform var(--duration-quick) var(--ease-smooth-out);
}
.profile-chevron.is-open {
  transform: rotate(180deg);
}
.profile-menu {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  z-index: var(--z-popover);
  min-width: 190px;
  padding: 6px;
  border-radius: var(--radius-md);
  background: var(--surface);
  box-shadow: var(--shadow-material);
  display: grid;
  gap: 4px;
}
.profile-menu-meta {
  display: grid;
  gap: 1px;
  padding: 6px 10px 8px;
  border-bottom: 1px solid var(--line);
  font-size: 12px;
}
.profile-menu-meta strong {
  font-size: 13px;
  font-weight: 500;
  color: var(--ink);
}
.profile-menu-action {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  font-size: 13px;
  font-weight: 500;
  color: var(--ink);
  text-align: left;
  transition: background-color var(--duration-quick) var(--ease-smooth-out);
}
.profile-menu-action:hover:enabled {
  background: var(--surface-stage);
}
@media (max-width: 720px) {
  .profile-role {
    display: none;
  }
}
</style>
