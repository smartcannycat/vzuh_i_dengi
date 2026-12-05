import type { OrderLine } from './types'

const numbers = [0, 1, 2].map(
  (digits) =>
    new Intl.NumberFormat('ru-RU', {
      maximumFractionDigits: digits,
    }),
)
const signedNumbers = [0, 1, 2].map(
  (digits) =>
    new Intl.NumberFormat('ru-RU', {
      signDisplay: 'exceptZero',
      maximumFractionDigits: digits,
    }),
)
const plurals = new Intl.PluralRules('ru-RU')
const shortDate = new Intl.DateTimeFormat('ru-RU', {
  day: 'numeric',
  month: 'short',
  timeZone: 'UTC',
})
const dateFormatter = new Intl.DateTimeFormat('ru-RU', {
  day: 'numeric',
  month: 'long',
  year: 'numeric',
  timeZone: 'UTC',
})
const dayInVladivostok = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Vladivostok',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
})

export function number(value: number | bigint | null | undefined, digits: 0 | 1 | 2 = 0) {
  return value == null ? 'Нет данных' : numbers[digits].format(value)
}

export function signed(value: number, digits: 0 | 1 | 2 = 0) {
  return signedNumbers[digits].format(value).replace('-', '−')
}

export function orderLineWarning(
  line: Pick<OrderLine, 'risk' | 'expectedShortage' | 'expectedWaste'>,
) {
  if (line.risk === 'above_threshold') return 'Риск дефицита выше порога'
  if (line.risk === 'unknown') return 'Риск дефицита неизвестен'
  const shortage = line.expectedShortage ?? 0
  const waste = line.expectedWaste ?? 0
  if (Math.round(Math.max(shortage, waste)) < 1) return ''
  return shortage >= waste
    ? 'Дефицит ≈ ' + number(shortage) + ' шт.'
    : 'К списанию ≈ ' + number(waste) + ' шт.'
}

export function deviationForDisplay(value: number, baseline = 0) {
  const threshold = 0.6
  return baseline > value - threshold && baseline < value + threshold ? 0 : value - baseline
}

export function roundedRubles(value: string) {
  const [whole, fraction] = value.replace(/^-/, '').split('.')
  const amount = BigInt(whole) + (fraction && fraction[0] >= '5' ? 1n : 0n)
  return value.startsWith('-') ? -amount : amount
}

export function money(value: string | null | undefined, digits: 0 | 2 = 0) {
  if (value == null) return 'Нет данных'
  if (digits === 0) return number(roundedRubles(value)) + ' ₽'
  const [whole, fraction = ''] = value.replace(/^-/, '').split('.')
  const cents =
    BigInt(whole) * 100n +
    BigInt(fraction.padEnd(2, '0').slice(0, 2)) +
    (fraction[2] >= '5' ? 1n : 0n)
  const decimals = String(cents % 100n)
    .padStart(2, '0')
    .replace(/0+$/, '')
  const sign = value.startsWith('-') && cents > 0n ? '-' : ''
  return sign + number(cents / 100n) + (decimals ? ',' + decimals : '') + ' ₽'
}

export function date(value: string) {
  return dateFormatter.format(new Date(value + 'T00:00:00Z')).replace(/ г\.$/, '')
}

export function dateRange(start: string, end: string) {
  const first = shortDate.format(new Date(start + 'T00:00:00Z'))
  return start === end ? first : first + ' – ' + shortDate.format(new Date(end + 'T00:00:00Z'))
}

export function itemCount(count: number) {
  const forms = {
    zero: 'позиций',
    one: 'позиция',
    two: 'позиции',
    few: 'позиции',
    many: 'позиций',
    other: 'позиций',
  }
  return number(count) + ' ' + forms[plurals.select(count)]
}

export function vladivostokDate(now: Date) {
  const values = Object.fromEntries(
    dayInVladivostok.formatToParts(now).map(({ type, value }) => [type, value]),
  )
  return [values.year, values.month, values.day].join('-')
}

export function offsetDate(iso: string, offset: number) {
  const day = new Date(iso + 'T00:00:00Z')
  day.setUTCDate(day.getUTCDate() + offset)
  return day.toISOString().slice(0, 10)
}

export function quantityInput(raw: string): number | null {
  const value = Number(raw)
  return /^\d+$/.test(raw) && Number.isSafeInteger(value) ? value : null
}
