import { expect, test } from 'bun:test'
import { checkHealth } from '../src/api/health'
import { createHttp } from '../src/api/http'

test.each([
  [200, { database: 'ok' }, 'API и PostgreSQL доступны', false],
  [503, { database: 'unavailable' }, 'API доступен, PostgreSQL недоступен', true],
  [200, { database: 'unknown' }, 'API вернул неожиданный ответ', true],
] as const)('проверяет ответ диагностики HTTP %i %o', async (status, body, message, failed) => {
  const request = createHttp(async (path) => {
    expect(path).toBe('/api/health')
    return Response.json(body, { status })
  })
  expect(await checkHealth(request)).toEqual({ message, failed })
})

test.each([500, 502])('различает HTTP %i и отсутствие ответа', async (status) => {
  const request = createHttp(async () => new Response('<h1>Ошибка</h1>', { status }))
  expect(await checkHealth(request)).toEqual({
    message: `Ошибка API · HTTP ${status}`,
    failed: true,
  })
})

test('распознаёт ответ вне контракта диагностики', async () => {
  const request = createHttp(async () => new Response('<h1>Другой сервис</h1>'))
  expect(await checkHealth(request)).toEqual({
    message: 'API вернул неожиданный ответ',
    failed: true,
  })
})

test('отличает отказ соединения от ответа API', async () => {
  const request = createHttp(async () => {
    throw new TypeError('Failed to fetch')
  })
  expect(await checkHealth(request)).toEqual({ message: 'Нет ответа от API', failed: true })
})
