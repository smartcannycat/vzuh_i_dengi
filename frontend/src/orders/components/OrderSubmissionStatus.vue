<script setup lang="ts">
import type { Submission } from '../types'
import { workshopName } from '../workshops'

defineProps<{ submissions: Submission[]; workshops: Record<string, string> }>()
const statusText: Record<string, string> = {
  queued: 'В очереди',
  sending: 'Отправляется',
  registered: 'Зарегистрирована',
  failed: 'Ошибка отправки',
  unknown: 'Результат неизвестен',
}
function documentHref(reference: string | null) {
  if (reference === null || !/^(https?:\/\/|\/(?![\\/]))/i.test(reference)) return null
  return reference
}
const statusLabel = (value: string) =>
  Object.hasOwn(statusText, value) ? statusText[value] : value
</script>

<template>
  <section class="supply-review-section">
    <h3>Статусы отправки</h3>
    <ul v-if="submissions.length" class="supply-review-lines">
      <li v-for="submission in submissions" :key="submission.id">
        <span>{{ workshopName(workshops, submission.workshopId) }}</span>
        <span
          :class="{ critical: submission.status === 'failed' || submission.status === 'unknown' }"
        >
          {{ statusLabel(submission.status) }}
          <template v-if="documentHref(submission.documentRef)">
            ·
            <a
              :href="documentHref(submission.documentRef)!"
              target="_blank"
              rel="noopener noreferrer"
              >{{ submission.documentNumber || 'Открыть документ' }}</a
            >
          </template>
          <template v-else-if="submission.documentNumber || submission.documentRef">
            · {{ submission.documentNumber || submission.documentRef }}
          </template>
          <template v-if="submission.errorCode"> · {{ submission.errorCode }}</template>
        </span>
      </li>
    </ul>
    <p v-else class="muted">Нет данных об отправке.</p>
  </section>
</template>
