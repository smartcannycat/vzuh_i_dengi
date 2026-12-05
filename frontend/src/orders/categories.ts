import type { OrderLine } from './types'

export const demoCategories = ['Основная кухня', 'Роллы', 'Десерты', 'Напитки']

export function orderCategory(line: OrderLine, demo: boolean) {
  if (demo) {
    if (line.workshopId === 'TO_GO') return 'Роллы'
    if (line.workshopId === 'FACTORY') return 'Основная кухня'
  }
  return line.category ?? 'Без категории'
}
