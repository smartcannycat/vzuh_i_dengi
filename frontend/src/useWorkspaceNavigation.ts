import { computed, shallowRef, type Ref } from 'vue'
import type { SessionInfo } from './api/session'
import { workspaceLocation, workspaceSection, type WorkspaceSection } from './workspace'

export function useWorkspaceNavigation(session: Ref<SessionInfo | undefined>) {
  const url = shallowRef(new URL(location.href))
  const section = computed(() => workspaceSection(url.value.hash))
  const branchId = computed(() => url.value.searchParams.get('branch')?.trim() ?? '')
  const orderId = computed(() => url.value.searchParams.get('order') || undefined)
  const orderBranch = shallowRef(branchId.value)

  function sync(next = session.value) {
    const updated = workspaceLocation(location.href, session.value, next)
    const branch = updated.searchParams.get('branch')?.trim() ?? ''
    if (branch !== branchId.value) orderBranch.value = branch
    if (location.href !== updated.href) history.replaceState(history.state, '', updated)
    return update(updated)
  }

  function update(updated: URL) {
    if (url.value.href === updated.href) return false
    url.value = updated
    return true
  }

  function selectSection(section: WorkspaceSection) {
    const target = new URL(url.value)
    target.hash = section
    return goTo(target.href)
  }

  function goTo(href: string) {
    if (href !== location.href) history.pushState(null, '', href)
    return sync()
  }

  function branchLink(branch: string) {
    const target = new URL(url.value)
    target.searchParams.set('branch', branch)
    target.searchParams.delete('order')
    return target.href
  }

  function showOrder(branch: string, order: string) {
    const target = new URL(url.value)
    if (branch) target.searchParams.set('branch', branch)
    target.searchParams.set('order', order)
    if (target.href !== location.href) history.replaceState(history.state, '', target)
    update(target)
  }

  function selectBranch(branch: string) {
    return goTo(branchLink(branch))
  }

  return {
    section,
    branchId,
    orderId,
    orderBranch,
    sync,
    selectSection,
    branchLink,
    selectBranch,
    showOrder,
  }
}
