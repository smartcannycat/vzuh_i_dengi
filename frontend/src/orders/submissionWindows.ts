import { onMounted, onUnmounted, ref, watch } from 'vue'

export interface SubmissionWindow {
  opensAt: number
  closesAt: number
}

export type SubmissionWindows = Record<string, SubmissionWindow | null>

type SubmissionWindowState =
  | { kind: 'unconfigured' | 'closed' }
  | { kind: 'upcoming' | 'open'; time: number }

function timestamp(value: unknown) {
  return typeof value === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/.test(value) ? Date.parse(value) : NaN
}

export function readSubmissionWindow(value: unknown): SubmissionWindow | null {
  if (value === null || typeof value !== 'object') return null
  const opensAt = timestamp('opens_at' in value ? value.opens_at : null)
  const closesAt = timestamp('closes_at' in value ? value.closes_at : null)
  return opensAt < closesAt ? { opensAt, closesAt } : null
}

export function submissionWindowState(
  window: SubmissionWindow | null,
  now: number,
): SubmissionWindowState {
  if (!window) return { kind: 'unconfigured' }
  if (now < window.opensAt) return { kind: 'upcoming', time: window.opensAt }
  if (now < window.closesAt) return { kind: 'open', time: window.closesAt }
  return { kind: 'closed' }
}

export function useSubmissionClock(windows: () => SubmissionWindows | undefined) {
  const now = ref(Date.now())
  let timer: ReturnType<typeof setTimeout> | undefined

  function refresh() {
    clearTimeout(timer)
    now.value = Date.now()
    const boundaries = Object.values(windows() ?? {}).flatMap((window) =>
      window ? [window.opensAt, window.closesAt] : [],
    )
    const next = Math.min(...boundaries.filter((boundary) => boundary > now.value))
    if (Number.isFinite(next)) {
      timer = setTimeout(refresh, Math.min(next - now.value, 2_147_483_647))
    }
  }

  onMounted(() => {
    refresh()
    window.addEventListener('focus', refresh)
  })
  watch(windows, refresh)
  onUnmounted(() => {
    clearTimeout(timer)
    window.removeEventListener('focus', refresh)
  })

  return now
}
