import type { OrderPlan } from './types'

function cell(value: string | number) {
  const text = String(value)
  const escapeFormula = /^[\s\uFEFF]*[=+@-]|^[\t\r\n]/.test(text)
  return '"' + (escapeFormula ? "'" : '') + text.replaceAll('"', '""') + '"'
}

export function orderCsv(plan: OrderPlan) {
  if (plan.order.status !== 'confirmed' || !plan.snapshotAvailable) return null
  const records = [
    ['Получатель', 'Дата перемещения', 'Время', 'Отправитель', 'Номенклатура', 'Количество', 'Ед.'],
  ]
  for (const { sku, name, workshopId } of plan.order.lines) {
    if (!Object.hasOwn(plan.order.quantities, sku) || plan.order.quantities[sku] <= 0) continue
    const workshop =
      workshopId && Object.hasOwn(plan.workshops, workshopId)
        ? plan.workshops[workshopId]
        : workshopId
    records.push([
      plan.branchName,
      plan.deliveryDate,
      workshopId && Object.hasOwn(plan.deliveryTimesByWorkshop, workshopId)
        ? (plan.deliveryTimesByWorkshop[workshopId] ?? '')
        : '',
      workshop ?? '',
      name,
      String(plan.order.quantities[sku]),
      'шт.',
    ])
  }
  return '\uFEFF' + records.map((record) => record.map(cell).join(';')).join('\r\n')
}

export function downloadOrder(plan: OrderPlan, demo: boolean) {
  const csv = orderCsv(plan)
  if (csv === null) return
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.download =
    (demo ? 'Демо · ' : '') + 'Заявка ' + plan.branchName + ' ' + plan.deliveryDate + '.csv'
  link.href = url
  document.body.append(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
