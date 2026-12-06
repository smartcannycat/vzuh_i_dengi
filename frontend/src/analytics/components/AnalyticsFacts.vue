<script setup lang="ts">
defineProps<{
  rows: { label: string; value: string; note?: string }[]
  inlineNote?: boolean
}>()
</script>

<template>
  <dl v-if="rows.length" class="facts" :class="{ 'facts--inline-note': inlineNote }">
    <div v-for="row in rows" :key="row.label">
      <dt>{{ row.label }}</dt>
      <dd>
        {{ row.value }}
        <small v-if="row.note" class="fact-note muted">
          {{ inlineNote ? ' · ' : '' }}{{ row.note }}
        </small>
      </dd>
    </div>
  </dl>
</template>

<style scoped>
.facts {
  margin-block: 8px;
}
.facts > div {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 12px;
  border-bottom: 1px solid var(--line);
  padding: 4px 0;
  font-size: 14px;
}
.facts dt {
  color: var(--muted);
}
.facts dd {
  text-align: right;
  font-weight: 550;
  overflow-wrap: anywhere;
}
.fact-note {
  display: block;
}
.facts--inline-note > div {
  gap: 8px;
}
.facts--inline-note .fact-note {
  display: inline;
}
</style>
