import { watch } from 'vue'

export function useOrderStatusPolling(shouldPoll: () => boolean, poll: () => Promise<boolean>) {
  watch(
    shouldPoll,
    (enabled, _, onCleanup) => {
      if (!enabled) return
      let timer: ReturnType<typeof setTimeout>
      let stopped = false
      function schedule() {
        timer = setTimeout(async () => {
          if ((await poll()) && !stopped) schedule()
        }, 5000)
      }
      schedule()
      onCleanup(() => {
        stopped = true
        clearTimeout(timer)
      })
    },
    { immediate: true },
  )
}
