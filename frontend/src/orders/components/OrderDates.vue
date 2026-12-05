<script setup lang="ts">
import { ref, shallowRef } from 'vue'
import { ApiError } from '../../api/http'
import { date } from '../format'
import type { OrderDateList, OrdersApi } from '../types'
import OrderModal from './OrderModal.vue'

const props = defineProps<{
  branchId: string
  orderId?: string
  read: NonNullable<OrdersApi['getOrderDates']>
  disabled: boolean
}>()
const emit = defineEmits<{ select: [id: string] }>()
const open = ref(false)
const data = shallowRef<OrderDateList>()
const from = ref('')
const to = ref('')
const loading = ref(false)
const error = ref('')

async function load(more = false) {
  if (loading.value) return
  const selection = from.value && to.value ? { from: from.value, to: to.value } : undefined
  const cursor = more ? (data.value?.next_cursor ?? undefined) : undefined
  const period = cursor ? data.value?.period : selection
  let append = !!cursor
  loading.value = true
  error.value = ''
  try {
    const page = await props.read(props.branchId, period, cursor).catch((cause: unknown) => {
      if (!(cause instanceof ApiError) || !cursor || cause.code !== 'cursor_expired') throw cause
      append = false
      return props.read(props.branchId, period)
    })
    data.value =
      append && data.value ? { ...page, items: [...data.value.items, ...page.items] } : page
    from.value = page.period.from
    to.value = page.period.to
  } catch (cause) {
    if (!(cause instanceof ApiError)) throw cause
    error.value =
      cause.status === 422 ? 'Проверьте даты поставки.' : 'Не удалось загрузить список заявок.'
  } finally {
    loading.value = false
  }
}

function show() {
  open.value = true
  void load()
}

function select(id: string) {
  open.value = false
  emit('select', id)
}
</script>

<template>
  <button
    type="button"
    class="text-button"
    :disabled="disabled"
    aria-haspopup="dialog"
    @click="show"
  >
    Выбрать дату
  </button>
  <OrderModal v-if="open" id="order-dates" title="Заявки по датам поставки" @close="open = false">
    <form class="factor-form" @submit.prevent="load()">
      <label>С <input v-model="from" type="date" :max="to || undefined" required /></label>
      <label>По <input v-model="to" type="date" :min="from || undefined" required /></label>
      <button type="submit" class="button" :disabled="loading">Показать заявки</button>
    </form>
    <p v-if="loading" role="status">Загружаем заявки…</p>
    <p v-if="error" class="critical" role="alert">
      {{ error }} <button type="button" class="text-button" @click="load()">Повторить</button>
    </p>
    <p v-if="data && !data.items.length" class="muted">За период заявок нет.</p>
    <ul v-if="data?.items.length">
      <li v-for="entry in data.items" :key="entry.order_id">
        <button
          type="button"
          class="text-button"
          :disabled="entry.order_id === orderId"
          @click="select(entry.order_id)"
        >
          {{ date(entry.delivery_date) }} ·
          {{ entry.status === 'confirmed' ? 'Подтверждена' : 'Черновик' }}
        </button>
      </li>
    </ul>
    <button
      v-if="data?.next_cursor"
      type="button"
      class="button"
      :disabled="loading"
      @click="load(true)"
    >
      Показать ещё
    </button>
  </OrderModal>
</template>
