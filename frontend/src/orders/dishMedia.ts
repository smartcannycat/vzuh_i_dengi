import type { AppIconName } from '../ui/AppIcon.vue'

const dishAssets = import.meta.glob<string>('../assets/dishes/*.{webp,jpg,jpeg,png}', {
  eager: true,
  import: 'default',
})

const dishPhotoByName: Record<string, string> = {
  'Боул с криспи-курицей спайси': 'dish-09.webp',
  'Вжух ролл с курицей': 'dish-13.webp',
  'Вжух ролл с лососем': 'dish-14.webp',
  'Горячий Краб': 'dish-15.webp',
  Дракон: 'dish-16.webp',
  'Калифорния Классик': 'dish-18.webp',
  Канзас: 'dish-20.webp',
  'Красная Магия Хот': 'dish-23.webp',
  'Ля Кревет': 'dish-31.webp',
  'Набор Прайм': 'dish-37.jpg',
  'Набор Рэд Хот': 'dish-38.jpg',
  'Набор запечённых Суши': 'dish-41.webp',
  'Набор №1': 'dish-42.webp',
  'Поке с креветками': 'dish-44.jpg',
  'Поке с лососем': 'dish-45.jpg',
  Сакура: 'dish-48.webp',
  'Салат Цезарь с креветкой-темпура': 'dish-50.webp',
  'Салат Цезарь с курицей': 'dish-51.webp',
  'Сет Жара': 'dish-54.webp',
  'Суп Том Ям': 'dish-58.webp',
  'Сэндвич ветчина-сыр': 'dish-61.jpg',
  'Сэндвич с креветками': 'dish-63.jpg',
  'Сэндвич с курицей': 'dish-64.jpg',
  'Филадельфия Классик': 'dish-71.webp',
  Фудзи: 'dish-73.webp',
  Чили: 'dish-76.webp',
}

export function getDishPhoto(name: string): string | null {
  const filename = Object.hasOwn(dishPhotoByName, name) ? dishPhotoByName[name] : null
  if (!filename) return null
  return dishAssets[`../assets/dishes/${filename}`] ?? null
}

const categoryIcons: Record<string, AppIconName> = {
  Роллы: 'fish',
  'Роллы в тубусе': 'fish',
  'Вжух-роллы': 'fish',
  'Сеты и наборы': 'fish',
  Боулы: 'salad',
  Поке: 'salad',
  Салаты: 'salad',
  Супы: 'soup',
  Сэндвичи: 'sandwich',
  Завтраки: 'coffee',
  'Горячее и вок': 'flame',
  Бенто: 'flame',
}

export function getDishCategoryIcon(category: string | null): AppIconName {
  if (!category) return 'utensils'
  return Object.hasOwn(categoryIcons, category) ? categoryIcons[category] : 'utensils'
}
