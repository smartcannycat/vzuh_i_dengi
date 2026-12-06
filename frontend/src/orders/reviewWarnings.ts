import type { OrderLine } from './types'

const skuWarnings: Record<string, string> = {
  shortage_limit_exceeded: 'Позиции с риском нехватки',
  unknown_availability: 'Нет данных о наличии',
  insufficient_sku_history: 'Мало истории по блюдам',
  missing_price: 'Не указана цена',
  missing_cost: 'Не указана себестоимость',
}

function describeWarning(warning: string, names: Map<string, string>) {
  const [code, sku, days] = warning.split(':')
  if (sku && Object.hasOwn(skuWarnings, code)) {
    const name = names.get(sku) ?? sku
    return {
      label: skuWarnings[code],
      bySku: true,
      detail: code === 'insufficient_sku_history' && days ? `${name} (${historyDays(days)})` : name,
    }
  }
  if (warning === 'no_popular_dishes') return { label: 'Ходовые блюда не определены', bySku: false }
  if (code === 'limited_history_days' && sku)
    return { label: `Мало истории для прогноза (${historyDays(sku)})`, bySku: false }
  return { label: 'Другие предупреждения', bySku: false, detail: warning }
}

function historyDays(days: string) {
  return days.replace('/', ' из ') + ' дней'
}

export function summarizeWarnings(
  current: string[],
  before: string[] | null,
  lines: Pick<OrderLine, 'sku' | 'name'>[],
) {
  const names = new Map(lines.map(({ sku, name }) => [sku, name]))
  const previous = new Set(before)
  const active = new Set(current)
  const groups = new Map<
    string,
    {
      label: string
      bySku: boolean
      before: number
      current: number
      items: { key: string; label: string; before: boolean; current: boolean }[]
    }
  >()
  for (const warning of new Set([...active, ...previous])) {
    const { label, bySku, detail } = describeWarning(warning, names)
    const group = groups.get(label) ?? { label, bySku, before: 0, current: 0, items: [] }
    const wasActive = previous.has(warning)
    const isActive = active.has(warning)
    if (wasActive) group.before++
    if (isActive) group.current++
    if (detail)
      group.items.push({ key: warning, label: detail, before: wasActive, current: isActive })
    groups.set(label, group)
  }
  return [...groups.values()]
}
