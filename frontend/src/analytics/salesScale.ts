export interface SalesScale {
  min: number
  max: number
}

export function salesScale(values: readonly (number | null)[]): SalesScale {
  let min = 0
  let max = 0
  for (const value of values) {
    if (value === null) continue
    min = Math.min(min, value)
    max = Math.max(max, value)
  }
  return { min, max }
}

export function salesBar({ min, max }: SalesScale, value: number) {
  const span = max - min || 1
  return {
    offset: ((Math.min(value, 0) - min) * 100) / span,
    size: (Math.abs(value) * 100) / span,
  }
}
