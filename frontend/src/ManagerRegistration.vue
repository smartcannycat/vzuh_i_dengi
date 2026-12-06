<script setup lang="ts">
import { nextTick, onMounted, ref, shallowRef, useTemplateRef } from 'vue'
import { createManager, listBranches } from './api/administration'
import { ApiError } from './api/http'
import type { BranchInfo } from './api/session'

const props = defineProps<{ disabled: boolean }>()
const branches = shallowRef<BranchInfo[]>()
const loadError = ref('')
const busy = ref(false)
const username = ref('')
const password = ref('')
const branchIds = ref<string[]>([])
const usernameInput = useTemplateRef('usernameInput')
const branchGroup = useTemplateRef('branchGroup')
const error = ref('')
const createdUsername = ref('')

async function loadBranches() {
  loadError.value = ''
  try {
    branches.value = await listBranches()
  } catch (cause) {
    if (!(cause instanceof ApiError)) throw cause
    loadError.value = registrationError(cause) ?? 'Не удалось загрузить список филиалов.'
  }
}

function registrationError(cause: ApiError) {
  if (cause.status === 401) return 'Сессия истекла. Войдите снова.'
  if (cause.status === 403) return 'Нет доступа. Проверьте права администратора и войдите снова.'
  if (cause.status === 409) return 'Этот логин уже занят.'
  if (cause.status === 422) return 'Проверьте логин, надёжность пароля и выбранные филиалы.'
}

async function submit() {
  if (busy.value || props.disabled) return
  createdUsername.value = ''
  error.value = ''
  if (!username.value) {
    error.value = 'Введите логин.'
    usernameInput.value?.focus()
    return
  }
  if (!branchIds.value.length) {
    error.value = 'Выберите хотя бы один филиал.'
    branchGroup.value?.querySelector('input')?.focus()
    return
  }
  busy.value = true
  try {
    const manager = await createManager({
      username: username.value,
      password: password.value,
      branch_ids: branchIds.value,
    })
    createdUsername.value = manager.username
    username.value = ''
    password.value = ''
    branchIds.value = []
  } catch (cause) {
    if (!(cause instanceof ApiError)) throw cause
    error.value = registrationError(cause) ?? 'Не удалось подтвердить создание аккаунта.'
  } finally {
    busy.value = false
    if (createdUsername.value) void nextTick(() => usernameInput.value?.focus())
  }
}

onMounted(loadBranches)
</script>

<template>
  <section class="sheet overview-panel order-state" aria-labelledby="registration-title">
    <h1 id="registration-title">Регистрация менеджера</h1>
    <template v-if="loadError">
      <p class="critical" role="alert">{{ loadError }}</p>
      <button type="button" class="text-button" :disabled="disabled" @click="loadBranches">
        Повторить
      </button>
    </template>
    <p v-else-if="!branches" role="status">Загружаем филиалы…</p>
    <p v-else-if="!branches.length">Нет активных филиалов для назначения.</p>
    <form v-else class="account-form registration-form" @submit.prevent="submit">
      <label>
        Логин
        <input
          ref="usernameInput"
          v-model.trim="username"
          name="username"
          autocomplete="username"
          maxlength="150"
          :disabled="busy || disabled"
          required
        />
      </label>
      <label>
        Пароль
        <input
          v-model="password"
          name="password"
          type="password"
          autocomplete="new-password"
          minlength="8"
          :disabled="busy || disabled"
          required
        />
        <span>Минимум 8 символов</span>
      </label>
      <fieldset ref="branchGroup" class="branch-options" :disabled="busy || disabled">
        <legend>Филиалы</legend>
        <label v-for="branch in branches" :key="branch.branch_id">
          <input v-model="branchIds" type="checkbox" name="branch_ids" :value="branch.branch_id" />
          {{ branch.name }}
        </label>
      </fieldset>
      <p v-if="error" class="critical registration-feedback" role="alert">{{ error }}</p>
      <p v-if="createdUsername" class="resolved registration-feedback" role="status">
        Аккаунт «{{ createdUsername }}» создан. Менеджер может войти с заданным паролем.
      </p>
      <button type="submit" class="button primary" :disabled="busy || disabled">
        {{ busy ? 'Создаём…' : 'Создать аккаунт' }}
      </button>
    </form>
  </section>
</template>

<style scoped>
.registration-form {
  max-width: none;
}
.branch-options {
  display: grid;
  gap: 4px;
  min-width: 0;
  margin: 0;
  padding: 0;
  border: 0;
}
.branch-options legend {
  margin-bottom: 4px;
  padding: 0;
  color: var(--muted);
  font-size: 13px;
}
.branch-options label {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 28px;
  color: var(--ink);
  font-size: 15px;
}
.branch-options input {
  margin: 0;
}
.registration-feedback {
  overflow-wrap: anywhere;
}
</style>
