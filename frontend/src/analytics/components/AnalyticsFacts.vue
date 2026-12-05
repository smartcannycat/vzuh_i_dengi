<script setup lang="ts">
defineProps<{ rows: { label: string; value: string }[] }>()
</script>

<template>
  <dl class="facts">
    <div v-for="row in rows" :key="row.label">
      <dt>{{ row.label }}</dt>
      <dd>{{ row.value }}</dd>
    </div>
  </dl>
</template>
