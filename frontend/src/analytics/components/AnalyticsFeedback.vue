<script setup lang="ts">
defineProps<{ error?: string | null; pending?: string }>()
defineEmits<{ retry: [] }>()
</script>

<template>
  <div class="analytics-feedback">
    <template v-if="error">
      <p class="critical" role="alert">{{ error }}</p>
      <button class="btn" type="button" @click="$emit('retry')">Повторить</button>
    </template>
    <p v-else role="status">{{ pending }}</p>
  </div>
</template>
