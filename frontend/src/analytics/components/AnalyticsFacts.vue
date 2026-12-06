<script setup lang="ts">
defineProps<{ rows: { label: string; value: string; note?: string }[] }>()
</script>

<template>
  <dl class="facts">
    <div v-for="row in rows" :key="row.label">
      <dt>{{ row.label }}</dt>
      <dd>
        {{ row.value }}
        <small v-if="row.note" class="fact-note muted">{{ row.note }}</small>
      </dd>
    </div>
  </dl>
</template>

<style scoped>
.fact-note {
  display: block;
}
</style>
