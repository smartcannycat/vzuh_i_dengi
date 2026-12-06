import { ApiError, createHttp } from './http'

export interface HealthStatus {
  message: string
  failed: boolean
}

const unexpected: HealthStatus = { message: 'API вернул неожиданный ответ', failed: true }

export async function checkHealth(request = createHttp()): Promise<HealthStatus> {
  try {
    const { status, body } = await request('/api/health', { accept: [503] })
    const database = body && typeof body === 'object' && 'database' in body ? body.database : null
    if (status === 200 && database === 'ok') {
      return { message: 'API и PostgreSQL доступны', failed: false }
    }
    if (status === 503 && database === 'unavailable') {
      return { message: 'API доступен, PostgreSQL недоступен', failed: true }
    }
    return unexpected
  } catch (cause) {
    if (!(cause instanceof ApiError)) throw cause
    if (cause.code === 'invalid_response') return unexpected
    return {
      message: cause.status === null ? 'Нет ответа от API' : `Ошибка API · HTTP ${cause.status}`,
      failed: true,
    }
  }
}
