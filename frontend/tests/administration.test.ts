import { expect, test } from 'bun:test'
import { createManager, listBranches } from '../src/api/administration'
import { createHttp } from '../src/api/http'
import { login } from '../src/api/session'

const branch = { branch_id: 'center', name: 'Центр', timezone: 'Asia/Vladivostok' }
const guest = { username: null, role: null, branches: [] }
const administrator = { username: 'operator', role: 'administrator', branches: [] }
const manager = { username: 'manager', password: ' test-password ', branch_ids: [branch.branch_id] }
const account = { manager_id: 1, username: manager.username, branch_ids: manager.branch_ids }

test('регистрация использует токен сессии администратора после входа и сохраняет назначения', async () => {
  let token = ''
  const request = createHttp(
    async (url, init) => {
      switch (url) {
        case '/api/v1/session':
          token = 'guest-token'
          return Response.json(guest)
        case '/api/v1/session/login':
          expect(new Headers(init?.headers).get('X-CSRFToken')).toBe('guest-token')
          expect(JSON.parse(String(init?.body))).toEqual({
            username: 'operator',
            password: ' test-password ',
          })
          token = 'admin-token'
          return Response.json(administrator)
        case '/api/v1/admin/branches':
          expect(init?.method).toBe('GET')
          return Response.json([branch])
        case '/api/v1/admin/managers':
          expect(init?.method).toBe('POST')
          expect(init?.credentials).toBe('same-origin')
          expect(new Headers(init?.headers).get('X-CSRFToken')).toBe('admin-token')
          expect(JSON.parse(String(init?.body))).toEqual(manager)
          return Response.json(account, { status: 201 })
        default:
          throw new Error('Unexpected request')
      }
    },
    () => `csrftoken=${token}`,
  )
  expect(await login({ username: ' operator ', password: ' test-password ' }, request)).toEqual(
    administrator,
  )
  expect(await listBranches(request)).toEqual([branch])
  expect(await createManager(manager, request)).toEqual(account)
})

test('отказ сервера при регистрации возвращается без повторной отправки', async () => {
  for (const status of [401, 403, 409, 422, 503]) {
    let attempts = 0
    const request = createHttp(async () => {
      attempts++
      return Response.json({ detail: 'Rejected' }, { status })
    })
    await expect(createManager(manager, request)).rejects.toMatchObject({ status })
    expect(attempts).toBe(1)
  }
})

test('регистрация отклоняет некорректный список филиалов и неполное подтверждение', async () => {
  const invalidBranches = createHttp(async () => Response.json([{ branch_id: 'center' }]))
  const incompleteAccount = createHttp(async () => Response.json({}, { status: 201 }))
  await expect(listBranches(invalidBranches)).rejects.toMatchObject({ code: 'invalid_response' })
  await expect(createManager(manager, incompleteAccount)).rejects.toMatchObject({
    code: 'invalid_response',
  })
})
