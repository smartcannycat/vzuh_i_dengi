<script setup lang="ts">
import { computed } from 'vue'
import { coverageNote } from '../presentation'
import type { AnalyticsPeriod, DayCoverage } from '../types'

const props = defineProps<{ coverage?: DayCoverage; period: AnalyticsPeriod }>()
const note = computed(() => coverageNote(props.coverage, props.period))
</script>

<template>
  <small v-if="note" class="metric-coverage muted">{{ note }}</small>
</template>

<style scoped>
.metric-coverage {
  display: block;
  white-space: normal;
}
</style>
