import { expect, test } from 'bun:test'
import { createHttp } from '../src/api/http'
import { createHttpOrders } from '../src/orders/httpOrders'

test('загрузка заявки сразу завершает запрос, если Retry-After выходит за срок ожидания', async () => {
  let requests = 0
  const api = createHttpOrders(
    createHttp(async () => {
      requests++
      return Response.json({}, { status: 503, headers: { 'Retry-After': '86400' } })
    }),
  )
  await expect(api.getPlan('center')).rejects.toMatchObject({ status: 503 })
  expect(requests).toBe(1)
})

test('чтение старой заявки использует один срок для полной и краткой версии', async () => {
  const requests: { path: string; signal?: AbortSignal | null }[] = []
  const api = createHttpOrders(
    createHttp(async (path, init) => {
      requests.push({ path: String(path), signal: init?.signal })
      if (String(path).endsWith('/plan'))
        return Response.json({ code: 'plan_snapshot_unavailable' }, { status: 409 })
      return Response.json({ code: 'branch_access_denied' }, { status: 403 })
    }),
  )
  await expect(api.getOrderPlan('archived')).rejects.toMatchObject({ code: 'branch_access_denied' })
  expect(requests.map(({ path }) => path)).toEqual([
    '/api/v1/orders/archived/plan',
    '/api/v1/orders/archived',
  ])
  expect(requests[0].signal).toBeInstanceOf(AbortSignal)
  expect(requests[1].signal).toBe(requests[0].signal)
})
