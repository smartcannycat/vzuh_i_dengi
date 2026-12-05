<script setup lang="ts">
const paths = {
  store:
    'M3 9.5 5 4h14l2 5.5M4.5 12v8h15v-8M3 9.5c0 3.5 4.5 3.5 4.5 0 0 3.5 4.5 3.5 4.5 0 0 3.5 4.5 3.5 4.5 0 0 3.5 4.5 3.5 4.5 0M9 20v-5h6v5',
  'chevron-down': 'm6.5 9.5 5.5 5 5.5-5',
  'chevron-right': 'm9 6 6 6-6 6',
  plus: 'M12 5v14m-7-7h14',
  minus: 'M5 12h14',
  'arrow-right': 'M4 12h15m-6-6 6 6-6 6',
  close: 'm6 6 12 12M18 6 6 18',
  download: 'M12 3v12m-4-4 4 4 4-4M4 16v4h16v-4',
}
defineProps<{ name: keyof typeof paths | 'user' | 'search' | 'calendar'; size?: number }>()
</script>

<template>
  <svg
    :width="size ?? 16"
    :height="size ?? 16"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.65"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <template v-if="name === 'user'">
      <circle cx="12" cy="8" r="3.1" />
      <path d="M5.5 19c.6-3.4 3-5.3 6.5-5.3s5.9 1.9 6.5 5.3" />
    </template>
    <template v-else-if="name === 'search'">
      <circle cx="10.5" cy="10.5" r="6" />
      <path d="m15 15 5 5" />
    </template>
    <template v-else-if="name === 'calendar'">
      <rect x="3.5" y="5" width="17" height="16" rx="2.5" />
      <path d="M7.5 3v4m9-4v4m-13 3.5h17" />
    </template>
    <path v-else :d="paths[name]" />
  </svg>
</template>
