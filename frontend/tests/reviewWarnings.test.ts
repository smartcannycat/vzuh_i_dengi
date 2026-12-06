import { expect, test } from 'bun:test'
import { summarizeWarnings } from '../src/orders/reviewWarnings'

test('снятые предупреждения о дефиците собраны в одну группу с названиями блюд', () => {
  const lines = Array.from({ length: 18 }, (_, index) => ({
    sku: `SKU_${index}`,
    name: `Блюдо ${index + 1}`,
  }))
  const before = lines.map(({ sku }) => `shortage_limit_exceeded:${sku}`)

  const groups = summarizeWarnings([], before, lines)

  expect(groups).toHaveLength(1)
  expect(groups[0]).toMatchObject({ label: 'Позиции с риском нехватки', before: 18, current: 0 })
  expect(groups[0].items.map(({ label }) => label)).toEqual(lines.map(({ name }) => name))
  expect(groups[0].items.every((item) => item.before && !item.current)).toBe(true)
})

test('при равных итогах различаются новые, действующие и снятые предупреждения', () => {
  const before = ['missing_cost:roll', 'missing_cost:rice']
  const current = ['missing_cost:rice', 'missing_cost:soup', 'missing_cost:soup']
  const lines = [{ sku: 'rice', name: 'Рис' }]

  const [group] = summarizeWarnings(current, before, lines)

  expect(group).toMatchObject({ label: 'Не указана себестоимость', before: 2, current: 2 })
  expect(group.items).toMatchObject([
    { label: 'Рис', before: true, current: true },
    { label: 'soup', before: false, current: true },
    { label: 'roll', before: true, current: false },
  ])
})

test('предупреждения об истории и наличии читаемы, незнакомые доступны в деталях', () => {
  const groups = summarizeWarnings(
    [
      'limited_history_days:12/20',
      'insufficient_sku_history:roll:1/5',
      'unknown_availability:roll',
      'missing_price:roll',
      'no_popular_dishes',
      'future_warning',
    ],
    null,
    [{ sku: 'roll', name: 'Ролл' }],
  )

  expect(groups.map(({ label }) => label)).toEqual([
    'Мало истории для прогноза (12 из 20 дней)',
    'Мало истории по блюдам',
    'Нет данных о наличии',
    'Не указана цена',
    'Ходовые блюда не определены',
    'Другие предупреждения',
  ])
  expect(groups[1].items[0].label).toBe('Ролл (1 из 5 дней)')
  expect(groups[5].items[0].label).toBe('future_warning')
  expect(summarizeWarnings([], [], [])).toEqual([])
})
