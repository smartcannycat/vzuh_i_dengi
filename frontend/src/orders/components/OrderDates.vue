<script setup lang="ts">
import { computed, ref, shallowRef } from 'vue'
import { ApiError } from '../../api/http'
import { date } from '../format'
import type { OrderDateList, ReadOrderDates } from '../types'
import AppDrawer from '../../ui/AppDrawer.vue'
import AppIcon from '../../ui/AppIcon.vue'

const props = defineProps<{
  branchId: string
  orderId?: string
  deliveryDate?: string
  deliveryTime?: string | null
  read: ReadOrderDates
  disabled: boolean
}>()
const emit = defineEmits<{ select: [id: string] }>()
const open = ref(false)
const data = shallowRef<OrderDateList>()
const from = ref('')
const to = ref('')
const loading = ref(false)
const error = ref('')
const deliveryLabel = computed(() =>
  props.deliveryDate
    ? date(props.deliveryDate) + (props.deliveryTime ? ' · к ' + props.deliveryTime : '')
    : '',
)
const results = computed(() => {
  const page = data.value
  return page?.period.from === from.value && page.period.to === to.value ? page : undefined
})

async function load(more = false) {
  if (loading.value) return
  const period = from.value && to.value ? { from: from.value, to: to.value } : undefined
  const cursor = more ? (results.value?.next_cursor ?? undefined) : undefined
  let append = !!cursor
  if (!append) data.value = undefined
  loading.value = true
  error.value = ''
  try {
    const page = await props.read(props.branchId, period, cursor).catch((cause: unknown) => {
      if (!(cause instanceof ApiError) || !cursor || cause.code !== 'cursor_expired') throw cause
      append = false
      data.value = undefined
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
    class="context-chip date-control"
    :disabled="disabled"
    :aria-label="deliveryLabel ? 'Выбрать дату поставки, ' + deliveryLabel : undefined"
    aria-haspopup="dialog"
    @click="show"
  >
    <AppIcon name="calendar" :size="14" />
    <time v-if="deliveryDate" :datetime="deliveryDate">{{ deliveryLabel }}</time>
    <span v-else>Выбрать дату</span>
    <AppIcon name="chevron-down" :size="14" />
  </button>
  <AppDrawer
    v-if="open"
    id="order-dates"
    title="Заявки по датам поставки"
    subtitle="Переключитесь на черновик или подтверждённый заказ другой даты."
    close-on-backdrop
    @close="open = false"
  >
    <form class="factor-form" @submit.prevent="load()">
      <label>
        С
        <input v-model="from" type="date" :max="to || undefined" :disabled="loading" required />
      </label>
      <label>
        По
        <input v-model="to" type="date" :min="from || undefined" :disabled="loading" required />
      </label>
      <button type="submit" class="button factor-wide" :disabled="loading">Показать заявки</button>
    </form>
    <p v-if="loading" class="muted drawer-state" role="status">Загружаем заявки…</p>
    <p v-if="error" class="critical drawer-state" role="alert">
      {{ error }} <button type="button" class="text-button" @click="load()">Повторить</button>
    </p>
    <p v-if="results && !results.items.length" class="muted drawer-state">За период заявок нет.</p>
    <ul v-if="results?.items.length" class="date-list">
      <li v-for="entry in results.items" :key="entry.order_id">
        <button
          type="button"
          class="date-row"
          :disabled="loading || entry.order_id === orderId"
          :aria-current="entry.order_id === orderId ? 'date' : undefined"
          @click="select(entry.order_id)"
        >
          <time :datetime="entry.delivery_date">{{ date(entry.delivery_date) }}</time>
          <span
            class="badge-pill"
            :class="entry.status === 'confirmed' ? 'badge-pill--resolved' : 'badge-pill--neutral'"
          >
            {{ entry.status === 'confirmed' ? 'Подтверждена' : 'Черновик' }}
          </span>
        </button>
      </li>
    </ul>
    <button
      v-if="results?.next_cursor"
      type="button"
      class="button secondary drawer-more"
      :disabled="loading"
      @click="load(true)"
    >
      {{ loading ? 'Загружаем…' : 'Показать ещё' }}
    </button>
  </AppDrawer>
</template>
