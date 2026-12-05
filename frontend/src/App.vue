<script setup lang="ts">
import { defineAsyncComponent, h, ref } from 'vue'
import HealthPage from './HealthPage.vue'
import SupplyOrderPage from './orders/SupplyOrderPage.vue'
import './orders/supply.css'

const params = new URLSearchParams(location.search)
const isHealth = /^\/health\/?$/.test(location.pathname)
const isDemo = params.get('mode') === 'demo'
const branchId = params.get('branch')?.trim() ?? ''
const orderId = params.get('order') || undefined

const DemoPage = defineAsyncComponent(async () => {
  const { createDemoOrders } = await import('./orders/demo/demoOrders')
  const storageError = ref(false)
  const reportStorageError = () => {
    storageError.value = true
  }
  let storage: Storage | undefined
  try {
    storage = sessionStorage
  } catch {
    reportStorageError()
  }
  const demo = createDemoOrders(storage, reportStorageError)
  return () => h(SupplyOrderPage, { branchId: 'demo', demo, storageError: storageError.value })
})
</script>

<template>
  <HealthPage v-if="isHealth" />
  <DemoPage v-else-if="isDemo" />
  <SupplyOrderPage v-else :branch-id="branchId" :order-id="orderId" />
</template>
