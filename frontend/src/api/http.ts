export class ApiError extends Error {
  constructor(
    public readonly status: number | null,
    public readonly code: string,
    public readonly retryAfterMs = 0,
    public readonly rejection?: { skus: string[]; workshopId: string | null },
  ) {
    super(code)
    this.name = 'ApiError'
  }
}

export function createHttp(
  fetcher: typeof fetch = globalThis.fetch.bind(globalThis),
  readCookie = () => globalThis.document?.cookie ?? '',
) {
  return async function request(
    path: string,
    options: {
      method?: 'GET' | 'PATCH' | 'POST'
      body?: object
      accept?: number[]
      signal?: AbortSignal
    } = {},
  ): Promise<{ status: number; body: unknown }> {
    const { method = 'GET', body, accept = [] } = options
    const csrf =
      method === 'GET' ? undefined : readCookie().match(/(?:^|;\s*)csrftoken=([^;]+)/)?.[1]
    let response: Response
    try {
      response = await fetcher(path, {
        method,
        cache: 'no-store',
        credentials: 'same-origin',
        signal: options.signal ?? AbortSignal.timeout(15000),
        headers: {
          Accept: 'application/json',
          ...(body ? { 'Content-Type': 'application/json' } : {}),
          ...(csrf ? { 'X-CSRFToken': csrf } : {}),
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
      const error = rejection(json)
      throw new ApiError(
        response.status,
        error?.code ?? 'http',
        retryAfter(response.headers),
        error,
      )
    }
    if (response.status !== 204 && json === undefined) {
      throw new ApiError(response.status, 'invalid_response')
    }
    return { status: response.status, body: json }
  }
}

function retryAfter(headers: Headers) {
  const value = headers.get('retry-after')
  if (!value) return 0
  const delay = /^\d+$/.test(value) ? Number(value) * 1000 : Date.parse(value) - Date.now()
  return Number.isFinite(delay) ? Math.min(2147483647, Math.max(0, delay)) : 0
}

function rejection(body: unknown) {
  if (
    typeof body !== 'object' ||
    body === null ||
    !('code' in body) ||
    typeof body.code !== 'string'
  )
    return undefined
  const skus =
    'skus' in body && Array.isArray(body.skus)
      ? body.skus.filter((sku): sku is string => typeof sku === 'string')
      : []
  const workshopId =
    'workshop_id' in body && typeof body.workshop_id === 'string' ? body.workshop_id : null
  return { code: body.code, skus, workshopId }
}
