import type { OrderLine } from './types'

export function orderCategory(line: OrderLine) {
  return line.category ?? 'Без категории'
}
