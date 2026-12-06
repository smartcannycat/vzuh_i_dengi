<script setup lang="ts">
import AppIcon from '../../ui/AppIcon.vue'
</script>

<template>
  <div class="notice">
    <AppIcon name="info" :size="16" />
    <span><slot /></span>
  </div>
</template>
