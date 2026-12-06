import { ApiError, createHttp } from './http'
import type { components } from './manager-v1'
import { isBranch, type BranchInfo } from './session'

type CreateManagerRequest = components['schemas']['CreateManagerRequest']
type ManagerAccount = components['schemas']['ManagerAccount']

export async function listBranches(request = createHttp()): Promise<BranchInfo[]> {
  const { status, body } = await request('/api/v1/admin/branches')
  if (!Array.isArray(body) || !body.every(isBranch)) {
    throw new ApiError(status, 'invalid_response')
  }
  return body
}

export async function createManager(
  manager: CreateManagerRequest,
  request = createHttp(),
): Promise<ManagerAccount> {
  const { status, body } = await request('/api/v1/admin/managers', {
    method: 'POST',
    body: manager,
  })
  if (
    status !== 201 ||
    typeof body !== 'object' ||
    body === null ||
    !('manager_id' in body) ||
    typeof body.manager_id !== 'number' ||
    !Number.isSafeInteger(body.manager_id) ||
    !('username' in body) ||
    typeof body.username !== 'string' ||
    !body.username ||
    !('branch_ids' in body) ||
    !Array.isArray(body.branch_ids) ||
    !body.branch_ids.every((branch) => typeof branch === 'string')
  ) {
    throw new ApiError(status, 'invalid_response')
  }
  return { manager_id: body.manager_id, username: body.username, branch_ids: body.branch_ids }
}
