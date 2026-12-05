import { computed, ref, shallowRef } from 'vue'
import { ApiError } from '../api/http'
import { quantityInput } from './format'
import {
  reasonLabels,
  type OrderPlan,
  type OrderSnapshot,
  type OrdersApi,
  type Quantities,
  type ReasonKind,
} from './types'

interface Conflict {
  version: number
  compatible: boolean
  pendingCheck?: boolean
  needsPlan?: boolean
}

export function useSupplyOrder(api: OrdersApi, branchId: string) {
  const plan = shallowRef<OrderPlan | null>(null)
  const pending = ref<Record<string, string>>({})
  const conflict = ref<Conflict | null>(null)
  const error = ref('')
  const notice = ref('')
  const busy = ref(false)
  const checked = ref(false)
  const checkingConfirmation = ref(false)
  const reasons = ref<Partial<Record<ReasonKind, string>>>({})
  const review = ref(false)
  let lastDeliveryDate: string | undefined

  const order = computed(() => plan.value?.order)
  const pendingEntries = computed(() => Object.entries(pending.value))
  const invalidSkus = computed(() =>
    pendingEntries.value.filter(([, value]) => quantityInput(value) === null).map(([sku]) => sku),
  )
  const pendingNames = computed(() =>
    pendingEntries.value.map(([sku, value]) => ({
      sku,
      value,
      name: order.value?.lines.find((line) => line.sku === sku)?.name ?? sku,
    })),
  )
  const hasPending = computed(() => pendingEntries.value.length > 0)
  const selected = computed(() =>
    plan.value?.options.find((option) => option.id === order.value?.optionId),
  )
  const total = computed(() =>
    Object.values(order.value?.quantities ?? {}).reduce((sum, qty) => sum + qty, 0),
  )

  function setOrder(next: OrderSnapshot) {
    if (plan.value) plan.value = { ...plan.value, order: next }
  }

  function setError(cause: unknown) {
    if (!(cause instanceof ApiError)) throw cause
    if (cause.code === 'invalid_response')
      error.value = 'API вернул неполные или некорректные данные.'
    else if (cause.status === 401 || cause.status === 403)
      error.value = 'Нет доступа к заявке филиала.'
    else if (cause.status === 404)
      error.value = 'Заявка недоступна. Проверьте филиал и подключение API заявок.'
    else if (cause.status === 422)
      error.value = 'Не удалось сохранить данные. Проверьте порции или обоснование.'
    else if (cause.status === 409)
      error.value = 'Операция сейчас недоступна. Проверьте состояние заявки.'
    else error.value = 'Не удалось связаться с API. Повторите попытку.'
  }

  async function run(action: () => Promise<void>) {
    if (busy.value) return
    busy.value = true
    error.value = ''
    notice.value = ''
    try {
      await action()
    } catch (cause) {
      setError(cause)
    } finally {
      busy.value = false
    }
  }

  async function load(deliveryDate = lastDeliveryDate) {
    if (!branchId || busy.value) return
    lastDeliveryDate = deliveryDate
    await run(async () => {
      const next = await api.getPlan(branchId, deliveryDate)
      plan.value = next
      pending.value = {}
      conflict.value = null
      checkingConfirmation.value = false
      reasons.value = {}
      review.value = false
    })
    checked.value = true
  }

  function setQuantity(sku: string, value: string) {
    if (
      !order.value ||
      order.value.status !== 'draft' ||
      busy.value ||
      conflict.value ||
      checkingConfirmation.value
    )
      return
    if (!order.value.lines.some((line) => line.sku === sku)) return
    const saved = Object.hasOwn(order.value.quantities, sku) ? order.value.quantities[sku] : null
    if (quantityInput(value) !== null && quantityInput(value) === saved) {
      delete pending.value[sku]
    } else {
      pending.value = { ...pending.value, [sku]: value }
    }
  }

  async function discardConflict() {
    if (busy.value || conflict.value?.pendingCheck) return
    const needsPlan = conflict.value?.needsPlan
    pending.value = {}
    if (needsPlan) await load()
    else conflict.value = null
  }

  function keepChanges() {
    if (conflict.value?.compatible) {
      conflict.value = null
      notice.value = 'Проверьте сохранённый ввод перед повторной проверкой заявки.'
    }
  }

  async function reconcile(before: OrderSnapshot, failure?: ApiError) {
    let next = await api.getOrder(before.id)
    if (
      next.version < before.version ||
      (before.status === 'confirmed' && next.status !== 'confirmed')
    ) {
      throw new ApiError(null, 'invalid_response')
    }
    let compatible = true
    if (next.calculationId !== before.calculationId) {
      const updatedPlan = await api.getPlan(branchId, plan.value?.deliveryDate)
      if (
        updatedPlan?.order.id === next.id &&
        updatedPlan.order.calculationId === next.calculationId
      ) {
        plan.value = updatedPlan
        if (updatedPlan.order.version >= next.version) next = updatedPlan.order
      } else {
        compatible = false
      }
    }
    if (plan.value && plan.value.order.version > next.version && plan.value.order.id === next.id) {
      throw new ApiError(null, 'invalid_response')
    }
    setOrder(next)
    checkingConfirmation.value = false
    if (next.status === 'confirmed') {
      reasons.value = {}
      if (hasPending.value) {
        review.value = false
        conflict.value = { version: next.version, compatible: false }
      } else {
        conflict.value = null
        if (failure) review.value = true
      }
      return
    }
    if (before.version !== next.version || !compatible) {
      review.value = false
      reasons.value = {}
      conflict.value = {
        version: next.version,
        compatible:
          compatible &&
          pendingEntries.value.every(([sku]) => next.lines.some((line) => line.sku === sku)),
        needsPlan: !compatible,
      }
    } else if (failure) {
      if (conflict.value?.pendingCheck) conflict.value = null
      if (failure.status === 409) {
        error.value = 'Сервер отклонил операцию. Проверьте условия и окно подачи.'
      } else {
        notice.value = 'Заказ ещё не подтверждён. Можно повторить подтверждение этой версии.'
      }
    }
  }

  async function reloadConflict(before: OrderSnapshot, failure: ApiError) {
    conflict.value = { version: before.version, compatible: false, pendingCheck: true }
    review.value = false
    await reconcile(before, failure)
  }

  async function save(optionId: string, quantities: Quantities) {
    const before = order.value
    if (!before) return false
    try {
      const next = await api.patchDraft(before.id, {
        version: before.version,
        optionId,
        quantities,
      })
      if (next.calculationId !== before.calculationId) {
        await reconcile(before)
        return false
      }
      setOrder(next)
      pending.value = {}
      reasons.value = {}
      return true
    } catch (cause) {
      if (!(cause instanceof ApiError) || cause.status !== 409) throw cause
      await reloadConflict(before, cause)
      return false
    }
  }

  async function switchOption(id: string) {
    if (
      !order.value ||
      order.value.status !== 'draft' ||
      order.value.optionId === id ||
      conflict.value ||
      checkingConfirmation.value
    )
      return
    await run(async () => {
      if (await save(id, {})) notice.value = 'Выбран другой вариант прогноза.'
    })
  }

  async function openReview() {
    if (!order.value || conflict.value || checkingConfirmation.value) return
    if (order.value.status === 'confirmed') {
      review.value = true
      return
    }
    if (!selected.value?.id) {
      error.value = 'Выберите вариант прогноза.'
      return
    }
    if (invalidSkus.value.length) {
      error.value = 'Исправьте количество в отмеченных позициях.'
      return
    }
    await run(async () => {
      const quantities = Object.fromEntries(
        pendingEntries.value.map(([sku, value]) => [sku, quantityInput(value)!]),
      )
      if (hasPending.value && !(await save(selected.value!.id, quantities))) return
      review.value = true
    })
  }

  async function confirm() {
    if (
      !order.value ||
      order.value.status !== 'draft' ||
      !review.value ||
      conflict.value ||
      checkingConfirmation.value ||
      hasPending.value ||
      !selected.value ||
      total.value === 0
    )
      return
    const before = order.value
    if (before.reasonKinds.some((kind) => !reasons.value[kind]?.trim())) return
    const reason = before.reasonKinds
      .map(
        (kind) =>
          reasonLabels[kind] + ' — ' + reasons.value[kind]!.trim().replace(/\s*\n\s*/g, ' '),
      )
      .join('\n')
    await run(async () => {
      try {
        const submissions = await api.confirm(before.id, before.version, reason || undefined)
        setOrder({ ...before, status: 'confirmed', submissions })
        reasons.value = {}
      } catch (cause) {
        if (!(cause instanceof ApiError)) throw cause
        if (cause.status === 409) {
          await reloadConflict(before, cause)
        } else if (
          cause.status === null ||
          cause.status >= 500 ||
          cause.code === 'invalid_response'
        ) {
          checkingConfirmation.value = true
          await reloadConflict(before, cause)
        } else {
          throw cause
        }
      }
    })
  }

  async function refreshOrder() {
    const before = order.value
    if (!before) return
    await run(async () => {
      const failure = checkingConfirmation.value
        ? new ApiError(null, 'network')
        : conflict.value?.pendingCheck
          ? new ApiError(409, 'version_conflict')
          : undefined
      await reconcile(before, failure)
      if (before.status === 'confirmed') notice.value = 'Статусы обновлены.'
    })
  }

  return {
    plan,
    order,
    selected,
    total,
    pending,
    pendingNames,
    hasPending,
    invalidSkus,
    conflict,
    error,
    notice,
    busy,
    checked,
    reasons,
    review,
    checkingConfirmation,
    load,
    setQuantity,
    discardConflict,
    keepChanges,
    switchOption,
    openReview,
    confirm,
    refreshOrder,
  }
}
