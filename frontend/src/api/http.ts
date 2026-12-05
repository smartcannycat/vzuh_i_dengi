export class ApiError extends Error {
  constructor(
    public readonly status: number | null,
    public readonly code: string,
  ) {
    super(code)
    this.name = 'ApiError'
  }
}

export function createHttp(fetcher: typeof fetch = globalThis.fetch.bind(globalThis)) {
  return async function request(
    path: string,
    options: { method?: 'GET' | 'PATCH' | 'POST'; body?: object; accept?: number[] } = {},
  ): Promise<{ status: number; body: unknown }> {
    const { method = 'GET', body, accept = [] } = options
    let response: Response
    try {
      response = await fetcher(path, {
        method,
        cache: 'no-store',
        credentials: 'same-origin',
        signal: AbortSignal.timeout(15000),
        headers: {
          Accept: 'application/json',
          ...(body ? { 'Content-Type': 'application/json' } : {}),
        },
        body: body ? JSON.stringify(body) : undefined,
      })
    } catch {
      throw new ApiError(null, 'network')
    }

    const json: unknown = /(?:application\/json|\+json)\b/i.test(
      response.headers.get('content-type') ?? '',
    )
      ? await response.json().catch(() => undefined)
      : undefined
    if (!response.ok && !accept.includes(response.status)) {
      const code = errorCode(json)
      throw new ApiError(response.status, code ?? 'http')
    }
    if (response.status !== 204 && json === undefined) {
      throw new ApiError(response.status, 'invalid_response')
    }
    return { status: response.status, body: json }
  }
}

function errorCode(body: unknown) {
  if (typeof body !== 'object' || body === null || !('code' in body)) return null
  return typeof body.code === 'string' ? body.code : null
}
