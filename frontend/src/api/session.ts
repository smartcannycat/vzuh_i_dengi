import { createHttp } from './http'
import type { components } from './manager-v1'

export async function login(
  credentials: components['schemas']['Credentials'],
  request = createHttp(),
) {
  await request('/api/v1/session')
  await request('/api/v1/session/login', { method: 'POST', body: credentials })
}
