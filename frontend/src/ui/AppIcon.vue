<script setup lang="ts">
import { computed } from 'vue'
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  BarChart3,
  Calendar,
  Check,
  ChevronDown,
  ChevronRight,
  Coffee,
  Database,
  Download,
  ExternalLink,
  Filter,
  Fish,
  Flame,
  Info,
  LogOut,
  Minus,
  Plus,
  RefreshCw,
  RotateCcw,
  Salad,
  Sandwich,
  Search,
  SlidersHorizontal,
  Soup,
  Sparkles,
  Store,
  User,
  Utensils,
  X,
} from '@lucide/vue'

const icons = {
  alert: AlertTriangle,
  store: Store,
  'chevron-down': ChevronDown,
  'chevron-right': ChevronRight,
  plus: Plus,
  minus: Minus,
  'arrow-right': ArrowRight,
  'arrow-left': ArrowLeft,
  'arrow-up': ArrowUp,
  'bar-chart': BarChart3,
  close: X,
  coffee: Coffee,
  database: Database,
  download: Download,
  'external-link': ExternalLink,
  filter: Filter,
  fish: Fish,
  flame: Flame,
  'log-out': LogOut,
  refresh: RefreshCw,
  'rotate-ccw': RotateCcw,
  salad: Salad,
  sandwich: Sandwich,
  sliders: SlidersHorizontal,
  soup: Soup,
  user: User,
  utensils: Utensils,
  search: Search,
  calendar: Calendar,
  info: Info,
  sparkles: Sparkles,
  check: Check,
} as const

export type AppIconName = keyof typeof icons

const props = withDefaults(
  defineProps<{
    name: AppIconName
    size?: number
    strokeWidth?: number | string
  }>(),
  { size: 16, strokeWidth: 1.75 },
)

const icon = computed(() => icons[props.name])
</script>

<template>
  <component :is="icon" :size="size" :stroke-width="strokeWidth" aria-hidden="true" />
</template>
