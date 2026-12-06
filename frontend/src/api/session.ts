import { ApiError, createHttp } from './http'
import type { components } from './manager-v1'

export type SessionInfo = components['schemas']['SessionInfo']
export type BranchInfo = components['schemas']['BranchInfo']

export function isBranch(body: unknown): body is BranchInfo {
  return (
    typeof body === 'object' &&
    body !== null &&
    'branch_id' in body &&
    typeof body.branch_id === 'string' &&
    'name' in body &&
    typeof body.name === 'string' &&
    'timezone' in body &&
    typeof body.timezone === 'string'
  )
}

function parseSession(body: unknown): SessionInfo {
  if (
    typeof body !== 'object' ||
    body === null ||
    !('username' in body) ||
    (body.username !== null && typeof body.username !== 'string') ||
    !('role' in body) ||
    (body.role !== null && body.role !== 'manager' && body.role !== 'administrator') ||
    !('branches' in body) ||
    !Array.isArray(body.branches) ||
    !body.branches.every(isBranch)
  ) {
    throw new ApiError(200, 'invalid_response')
  }
  const analyticsBranches = 'analytics_branches' in body ? body.analytics_branches : undefined
  if (
    analyticsBranches !== undefined &&
    (!Array.isArray(analyticsBranches) || !analyticsBranches.every(isBranch))
  ) {
    throw new ApiError(200, 'invalid_response')
  }
  return {
    username: body.username,
    role: body.role,
    branches: body.branches,
    analytics_branches: analyticsBranches,
  }
}

export async function getSession(request = createHttp()): Promise<SessionInfo> {
  const { body } = await request('/api/v1/session')
  return parseSession(body)
}

export async function login(
  credentials: components['schemas']['Credentials'],
  request = createHttp(),
): Promise<SessionInfo> {
  await getSession(request)
  const { body } = await request('/api/v1/session/login', {
    method: 'POST',
    body: { ...credentials, username: credentials.username.trim() },
  })
  const session = parseSession(body)
  if (!session.username) throw new ApiError(200, 'invalid_response')
  return session
}

export async function logout(request = createHttp()) {
  try {
    const { body } = await request('/api/v1/session/logout', { method: 'POST' })
    if (parseSession(body).username !== null) throw new ApiError(200, 'invalid_response')
  } catch (cause) {
    if (!(cause instanceof ApiError && cause.status === 401)) throw cause
  }
}
