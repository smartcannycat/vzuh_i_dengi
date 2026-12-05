import { computed, ref, shallowRef } from 'vue'
import { ApiError } from '../api/http'
import { quantityInput } from './format'
import {
  type ConfirmReasons,
  type DraftPatch,
  type OrderPlan,
  type OrderSnapshot,
  type OrderState,
  type OrdersApi,
  type Quantities,
} from './types'

interface Conflict {
  version: number
  compatible: boolean
  pendingCheck?: boolean
  needsPlan?: boolean
}

const rejectionMessages: Record<string, string> = {
  empty_order: 'В заявке 0 шт. Укажите количество хотя бы для одной позиции.',
  risk_reason_required: 'Укажите причину превышения порога риска.',
  unknown_risk_reason_required: 'Укажите обоснование для блюд с неизвестным риском.',
  window_closed: 'Окно подачи закрыто.',
  window_unconfigured: 'Окно подачи не настроено.',
  route_changed: 'Изменился цех отправления.',
  routing_unavailable: 'Цех отправления недоступен.',
  unknown_sku: 'Позиция отсутствует в текущем плане.',
}

export function useSupplyOrder(api: OrdersApi, branchId: string, orderId?: string) {
  const plan = shallowRef<OrderPlan | null>(null)
  const pending = ref<Record<string, string>>({})
  const conflict = ref<Conflict | null>(null)
  const accessIssue = ref<'login' | 'denied' | 'retry' | null>(null)
  const previousDraftVersion = ref<number | null>(null)
  const error = ref('')
  const notice = ref('')
  const busy = ref(false)
  const checked = ref(false)
  const checkingConfirmation = ref(false)
  const reasons = ref<ConfirmReasons>({})
  const review = ref(false)
  let lastDeliveryDate: string | undefined
  let pendingPatch: { before: OrderSnapshot; patch: DraftPatch; expected: Quantities } | null = null
  let reading: { id: string; request: Promise<OrderState> } | null = null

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
  const recommended = computed(() =>
    plan.value?.options.find((option) => option.id === plan.value?.recommendedId),
  )
  const total = computed(() =>
    Object.values(order.value?.quantities ?? {}).reduce((sum, qty) => sum + qty, 0),
  )

  function setOrderState(next: OrderState) {
    const current = plan.value
    if (!current) return
    const { id, version, calculationId, status, quantities, submissions } = next
    plan.value =
      current.order.version === version && current.order.calculationId === calculationId
        ? { ...current, order: { ...current.order, status, quantities, submissions } }
        : {
            ...current,
            snapshotAvailable: false,
            deliveryTime: null,
            deliveryTimesByWorkshop: {},
            options: [],
            recommendedId: null,
            recommendationReason: null,
            comparisonPeriods: [],
            factors: null,
            order: {
              id,
              version,
              calculationId,
              status,
              quantities,
              submissions,
              optionId: null,
              manualQuantities: {},
              lines: [],
              metrics: null,
              previousMetrics: null,
              previousWarnings: null,
              warnings: [],
              reasonKinds: [],
            },
          }
  }

  function setError(cause: unknown) {
    if (!(cause instanceof ApiError)) throw cause
    if (Object.hasOwn(rejectionMessages, cause.code)) {
      const { skus = [], workshopId } = cause.rejection ?? {}
      const workshops = plan.value?.workshops ?? {}
      const labels = skus.map(
        (sku) => order.value?.lines.find((line) => line.sku === sku)?.name ?? sku,
      )
      if (workshopId)
        labels.push(Object.hasOwn(workshops, workshopId) ? workshops[workshopId] : workshopId)
      error.value =
        rejectionMessages[cause.code] + (labels.length ? ' ' + labels.join(', ') + '.' : '')
    } else if (cause.code === 'invalid_response')
      error.value = 'API вернул неполные или некорректные данные.'
    else if (cause.status === 401) {
      accessIssue.value = 'login'
    } else if (cause.status === 403) {
      accessIssue.value = 'denied'
      error.value = 'Нет доступа к заявке филиала.'
    } else if (cause.status === 404)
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

  async function load(deliveryDate = lastDeliveryDate, id = orderId) {
    if ((!branchId && !id) || busy.value) return
    lastDeliveryDate = deliveryDate
    await run(async () => {
      const next = id ? await api.getOrderPlan(id) : await api.getPlan(branchId, deliveryDate)
      plan.value = next
      previousDraftVersion.value = null
      pendingPatch = null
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
      !plan.value?.snapshotAvailable ||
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

  function discardConflict() {
    if (busy.value || conflict.value?.pendingCheck) return
    pending.value = {}
    conflict.value = null
  }

  function keepChanges() {
    if (conflict.value?.compatible) {
      conflict.value = null
      notice.value = 'Проверьте сохранённый ввод перед повторной проверкой заявки.'
    }
  }

  function resolveRevision(before: OrderSnapshot, compatible: boolean, failure?: ApiError) {
    const next = order.value!
    checkingConfirmation.value = false
    if (next.status === 'confirmed') {
      if (before.status === 'draft' && before.version !== next.version)
        previousDraftVersion.value = before.version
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
    if (
      before.version !== next.version ||
      before.calculationId !== next.calculationId ||
      conflict.value?.needsPlan ||
      (!compatible && (failure || hasPending.value))
    ) {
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
        if (Object.hasOwn(rejectionMessages, failure.code)) setError(failure)
        else error.value = 'Сервер отклонил операцию. Проверьте условия и окно подачи.'
      } else {
        notice.value = 'Заказ ещё не подтверждён. Можно повторить подтверждение этой версии.'
      }
    }
  }

  async function reconcile(before: OrderSnapshot, failure?: ApiError) {
    const next = await readOrderState(before.id)
    if (
      next.id !== before.id ||
      next.version < before.version ||
      (next.version === before.version && !sameQuantities(next.quantities, before.quantities)) ||
      (before.status === 'confirmed' && next.status !== 'confirmed')
    )
      throw new ApiError(null, 'invalid_response')

    if (
      next.calculationId !== before.calculationId ||
      next.version !== before.version ||
      !plan.value?.snapshotAvailable
    ) {
      const updated = await api.getOrderPlan(before.id).catch((cause: unknown) => {
        if (next.status === 'confirmed' && cause instanceof ApiError) return null
        throw cause
      })
      if (
        updated?.order.id === next.id &&
        updated.order.version >= next.version &&
        (next.status === 'draft' || updated.order.status === 'confirmed')
      ) {
        plan.value = updated
      } else {
        setOrderState(next)
      }
    } else {
      setOrderState(next)
    }
    resolveRevision(before, !!plan.value?.snapshotAvailable, failure)
  }

  async function reloadConflict(before: OrderSnapshot, failure: ApiError) {
    conflict.value = { version: before.version, compatible: false, pendingCheck: true }
    review.value = false
    await reconcile(before, failure)
  }

  function applySaved(next: OrderPlan) {
    plan.value = next
    pending.value = {}
    reasons.value = {}
    conflict.value = null
  }

  async function reconcilePatch() {
    if (!pendingPatch) return false
    const { before, patch, expected } = pendingPatch
    const next = await api.getOrderPlan(before.id)
    if (next.order.id !== before.id || next.order.version < before.version)
      throw new ApiError(null, 'invalid_response')
    pendingPatch = null
    if (
      next.snapshotAvailable &&
      next.order.version > before.version &&
      next.order.calculationId === before.calculationId &&
      next.order.status === 'draft' &&
      next.order.optionId === patch.optionId &&
      sameQuantities(next.order.quantities, expected)
    ) {
      applySaved(next)
      return true
    }
    plan.value = next
    if (
      next.order.version === before.version &&
      next.order.status === 'draft' &&
      next.snapshotAvailable
    ) {
      conflict.value = null
      notice.value = 'Правки ещё не сохранены. Можно повторить сохранение.'
    } else {
      resolveRevision(before, next.snapshotAvailable)
    }
    return false
  }

  async function save(optionId: string, quantities: Quantities) {
    const before = order.value
    if (!before) return false
    const patch = { version: before.version, optionId, quantities }
    try {
      const next = await api.patchDraft(before.id, patch)
      if (next.order.calculationId !== before.calculationId) {
        await reconcile(before)
        return false
      }
      applySaved(next)
      return true
    } catch (cause) {
      if (!(cause instanceof ApiError)) throw cause
      if (cause.status === 409) {
        await reloadConflict(before, cause)
        return false
      }
      if (!uncertainWrite(cause)) throw cause
      const base =
        optionId === before.optionId
          ? before.quantities
          : plan.value?.options.find((option) => option.id === optionId)?.quantities
      pendingPatch = { before, patch, expected: { ...base, ...quantities } }
      conflict.value = { version: before.version, compatible: false, pendingCheck: true }
      return await reconcilePatch()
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
    const justification = Object.fromEntries(
      before.reasonKinds.map((kind) => [kind, reasons.value[kind]!.trim()]),
    )
    await run(async () => {
      try {
        const next = await api.confirm(before.id, before.version, justification)
        if (
          next.calculationId !== before.calculationId ||
          !sameQuantities(next.quantities, before.quantities)
        )
          throw new ApiError(null, 'invalid_response')
        setOrderState(next)
        reasons.value = {}
      } catch (cause) {
        if (!(cause instanceof ApiError)) throw cause
        if (cause.status === 409) {
          await reloadConflict(before, cause)
        } else if (uncertainWrite(cause)) {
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
      if (pendingPatch) {
        if (await reconcilePatch()) notice.value = 'Правки сохранены. Проверьте заявку.'
        return
      }
      const failure = checkingConfirmation.value
        ? new ApiError(null, 'network')
        : conflict.value?.pendingCheck
          ? new ApiError(409, 'version_conflict')
          : undefined
      await reconcile(before, failure)
      if (before.status === 'confirmed') notice.value = 'Статусы обновлены.'
    })
  }

  function readOrderState(id: string) {
    if (reading?.id === id) return reading.request
    const request = api.getOrder(id).finally(() => {
      if (reading?.request === request) reading = null
    })
    reading = { id, request }
    return request
  }

  async function restoreAccess() {
    if (busy.value) return
    accessIssue.value = 'retry'
    if (order.value) await refreshOrder()
    else await load()
    if (accessIssue.value === 'retry' && !error.value) accessIssue.value = null
  }

  async function pollStatuses() {
    const before = order.value
    if (busy.value || before?.status !== 'confirmed') return true
    try {
      const next = await readOrderState(before.id)
      if (
        order.value === before &&
        next.id === before.id &&
        next.version === before.version &&
        next.calculationId === before.calculationId &&
        next.status === 'confirmed'
      )
        setOrderState(next)
      return true
    } catch (cause) {
      if (!(cause instanceof ApiError)) throw cause
      if (order.value === before && (cause.status === 401 || cause.status === 403)) setError(cause)
      return cause.status !== 401 && cause.status !== 403 && cause.status !== 404
    }
  }

  return {
    plan,
    order,
    selected,
    recommended,
    previousDraftVersion,
    accessIssue,
    restoreAccess,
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
    pollStatuses,
  }
}

function sameQuantities(left: Quantities, right: Quantities) {
  return (
    Object.keys(left).length === Object.keys(right).length &&
    Object.entries(left).every(
      ([sku, quantity]) => Object.hasOwn(right, sku) && right[sku] === quantity,
    )
  )
}

function uncertainWrite(cause: ApiError) {
  return cause.status === null || cause.status >= 500 || cause.code === 'invalid_response'
}
