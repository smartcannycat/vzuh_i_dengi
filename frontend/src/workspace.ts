import type { AnalyticsSection } from './analytics/useAnalytics'
import type { SessionInfo } from './api/session'

export type WorkspaceSection = AnalyticsSection | 'order' | 'registration'

export function workspaceBranches(session: SessionInfo | undefined, section: WorkspaceSection) {
  if (!session) return []
  return section === 'order' || section === 'registration'
    ? session.branches
    : (session.analytics_branches ?? session.branches)
}

export function canViewAnalytics(session?: SessionInfo) {
  return !!session?.username && session.role === 'administrator'
}

export function canViewOrders(session?: SessionInfo) {
  return !!session?.username && (session.role === 'manager' || session.role === 'administrator')
}

export function workspaceSection(hash: string): WorkspaceSection {
  const section = hash.slice(1)
  if (section === 'registration') return section
  return section === 'overview' ||
    section === 'sales' ||
    section === 'analytics' ||
    section === 'recommendations' ||
    section === 'reconciliation'
    ? section
    : 'order'
}

export function workspaceLocation(href: string, previous?: SessionInfo, next?: SessionInfo) {
  const url = new URL(href)
  if (previous?.username && (previous.username !== next?.username || previous.role !== next.role)) {
    url.searchParams.delete('order')
    url.searchParams.delete('branch')
  }
  if (next?.username) {
    const section = workspaceSection(url.hash)
    if (
      next.role === 'administrator' &&
      !url.hash &&
      !url.searchParams.has('branch') &&
      !url.searchParams.has('order')
    ) {
      url.hash = workspaceBranches(next, 'overview').length
        ? 'overview'
        : next.branches.length
          ? 'order'
          : 'registration'
    } else if (section !== 'order' && next.role !== 'administrator') {
      url.hash = 'order'
    }
    if (!url.searchParams.get('branch')?.trim() && !url.searchParams.get('order')) {
      const { branchId } = workspaceContext(next, '', undefined, workspaceSection(url.hash))
      if (branchId) url.searchParams.set('branch', branchId)
    }
  }
  return url
}

export function workspaceContext(
  session: SessionInfo | undefined,
  branchId: string,
  orderId?: string,
  section: WorkspaceSection = 'order',
) {
  const allowed = section === 'order' ? canViewOrders(session) : canViewAnalytics(session)
  if (!session || !allowed || section === 'registration') {
    return { branchId: '', orderId: undefined }
  }
  const branches = workspaceBranches(session, section)
  const defaultBranch =
    section !== 'order' || !orderId || branches.length === 1 ? branches[0]?.branch_id : undefined
  const selected = branchId || defaultBranch || ''
  if (
    (session.role === 'administrator' || section !== 'order') &&
    !branches.some((branch) => branch.branch_id === selected)
  ) {
    return { branchId: '', orderId: undefined }
  }
  return { branchId: selected, orderId }
}
