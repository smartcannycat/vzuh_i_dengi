import { expect, test } from 'bun:test'
import type { SessionInfo } from '../src/api/session'
import {
  canViewAnalytics,
  canViewOrders,
  workspaceContext,
  workspaceLocation,
  workspaceSection,
} from '../src/workspace'

const branch = { branch_id: 'center', name: 'Центр', timezone: 'Asia/Vladivostok' }
const second = { ...branch, branch_id: 'west', name: 'Запад' }
const guest: SessionInfo = { username: null, role: null, branches: [] }
const manager: SessionInfo = { username: 'manager', role: 'manager', branches: [branch] }
const administrator: SessionInfo = { username: 'operator', role: 'administrator', branches: [] }
const operator = { ...administrator, analytics_branches: [branch] }
const withoutRole: SessionInfo = { username: 'staff', role: null, branches: [] }

test('первая авторизация сохраняет ссылку, выход и смена роли или аккаунта очищают заявку', () => {
  const link = 'http://localhost/?branch=center&order=123&lang=ru#order'
  const cleared = 'http://localhost/?lang=ru#order'
  expect(workspaceLocation(link, undefined, manager).href).toBe(link)
  expect(workspaceLocation(link, guest, manager).href).toBe(link)
  expect(workspaceLocation(link, manager, manager).href).toBe(link)
  expect(workspaceLocation(link, manager, guest).href).toBe(cleared)
  expect(workspaceLocation(cleared, guest, manager).href).toBe(
    'http://localhost/?lang=ru&branch=center#order',
  )
  expect(workspaceLocation(link, manager, administrator).href).toBe(cleared)
  expect(
    workspaceLocation(link, manager, { ...administrator, username: manager.username }).href,
  ).toBe(cleared)
})

test('прямые ссылки заявок сохраняются для управляющего', () => {
  const home = 'http://localhost/'
  for (const suffix of ['?order=123#order', '?branch=center', '?branch=center&order=123#order']) {
    const link = home + suffix
    expect(workspaceLocation(link, guest, administrator).href).toBe(link)
  }
})

test('регистрация открывается только управляющему', () => {
  const home = 'http://localhost/'
  const registration = home + '#registration'
  expect(workspaceLocation(home, guest, administrator).href).toBe(registration)
  expect(workspaceLocation(registration, guest, operator).href).toBe(registration)
  expect(workspaceLocation(registration, guest, manager).href).toBe(home + '?branch=center#order')
  expect(workspaceLocation(registration, guest, withoutRole).href).toBe(home + '#order')
})

test('после входа управляющего открывается аналитика первого доступного филиала', () => {
  const home = 'http://localhost/'
  const multiple = { ...operator, branches: [branch], analytics_branches: [second, branch] }
  expect(workspaceLocation(home, guest, multiple).href).toBe(home + '?branch=west#overview')
  expect(workspaceLocation(home + '#order', guest, multiple).href).toBe(
    home + '?branch=center#order',
  )
  expect(workspaceLocation(home, guest, { ...operator, analytics_branches: [] }).href).toBe(
    home + '#registration',
  )
  expect(workspaceLocation(home, guest, { ...administrator, branches: [branch] }).href).toBe(
    home + '?branch=center#overview',
  )
  expect(
    workspaceLocation(home, guest, { ...administrator, branches: [branch], analytics_branches: [] })
      .href,
  ).toBe(home + '?branch=center#order')
})

test('после входа менеджера открывается заявка первого назначенного филиала', () => {
  const home = 'http://localhost/app'
  const multiple = { ...manager, branches: [second, branch] }
  expect(workspaceLocation(home, guest, multiple).href).toBe(home + '?branch=west')
  expect(workspaceLocation(home, undefined, multiple).href).toBe(home + '?branch=west')
  expect(workspaceLocation(home, guest, { ...manager, branches: [] }).href).toBe(home)
  const explicit = home + '?branch=center&order=123#order'
  expect(workspaceLocation(explicit, guest, multiple).href).toBe(explicit)
  const orderOnly = home + '?order=123#order'
  expect(workspaceLocation(orderOnly, guest, multiple).href).toBe(orderOnly)
})

test('пункт заявок доступен менеджеру и управляющему', () => {
  expect(canViewOrders(operator)).toBe(true)
  expect(canViewOrders({ ...operator, branches: [branch] })).toBe(true)
  expect(canViewOrders(manager)).toBe(true)
  expect(canViewOrders({ ...manager, branches: [] })).toBe(true)
  expect(canViewOrders(withoutRole)).toBe(false)
  expect(canViewOrders(guest)).toBe(false)
})

test('прямые ссылки аналитики открываются только у управляющего', () => {
  expect(canViewAnalytics(manager)).toBe(false)
  expect(canViewAnalytics(administrator)).toBe(true)
  expect(canViewAnalytics(withoutRole)).toBe(false)
  for (const hash of [
    '#overview',
    '#sales',
    '#analytics',
    '#recommendations',
    '#reconciliation',
  ] as const) {
    const base = 'http://localhost/?branch=center'
    expect(workspaceSection(hash)).toBe(hash.slice(1))
    expect(workspaceLocation(base + hash, guest, administrator).href).toBe(base + hash)
    expect(workspaceLocation(base + hash, undefined, guest).href).toBe(base + hash)
    expect(workspaceLocation(base + hash, guest, manager).href).toBe(base + '#order')
    expect(workspaceLocation(base + hash, guest, withoutRole).href).toBe(base + '#order')
  }
})

test('управляющему доступны заявки и аналитика только филиалов из сессии', () => {
  const closed = { branchId: '', orderId: undefined }
  const assigned = { ...administrator, branches: [branch] }
  const multiple = { ...administrator, branches: [branch, second] }
  expect(workspaceContext(administrator, 'center', '123')).toEqual(closed)
  expect(workspaceContext(administrator, 'center', undefined, 'overview')).toEqual(closed)
  expect(workspaceContext(administrator, '', '123')).toEqual(closed)
  expect(workspaceContext(assigned, 'west', '123')).toEqual(closed)
  expect(workspaceContext(assigned, 'west', undefined, 'analytics')).toEqual(closed)
  expect(workspaceContext(assigned, '', '123')).toEqual({ branchId: 'center', orderId: '123' })
  expect(workspaceContext(assigned, '', undefined, 'overview').branchId).toBe('center')
  expect(workspaceContext(multiple, '', '123')).toEqual(closed)
  expect(workspaceContext(multiple, 'west', undefined, 'overview').branchId).toBe('west')
  expect(workspaceContext(multiple, 'west', '123')).toEqual({ branchId: 'west', orderId: '123' })
  expect(workspaceContext(multiple, 'west', '123', 'registration')).toEqual(closed)
})

test('прямые ссылки на старые заявки менеджера по-прежнему проверяет сервер', () => {
  const legacyManager = { ...manager, branches: [] }
  expect(workspaceContext(legacyManager, 'legacy', '123')).toEqual({
    branchId: 'legacy',
    orderId: '123',
  })
  expect(workspaceContext(legacyManager, '', '123')).toEqual({ branchId: '', orderId: '123' })
  expect(workspaceContext(withoutRole, 'legacy', '123')).toEqual({
    branchId: '',
    orderId: undefined,
  })
})

test('филиалы аналитики управляющего доступны в отчётах', () => {
  expect(workspaceContext(operator, '', undefined, 'overview').branchId).toBe('center')
  expect(workspaceContext(operator, 'center', undefined, 'reconciliation').branchId).toBe('center')
  expect(workspaceContext(operator, 'west', undefined, 'overview').branchId).toBe('')
  expect(workspaceContext(operator, 'center', '123', 'order')).toEqual({
    branchId: '',
    orderId: undefined,
  })
})

test('у менеджера с несколькими филиалами контекст заявки меняется при выборе филиала', () => {
  const multiple = { ...manager, branches: [branch, second] }
  expect(workspaceContext(multiple, '').branchId).toBe('center')
  expect(workspaceContext(multiple, '', '123')).toEqual({ branchId: '', orderId: '123' })
  expect(workspaceContext(multiple, 'center', '123')).toEqual({
    branchId: 'center',
    orderId: '123',
  })
  expect(workspaceContext(multiple, 'west')).toEqual({
    branchId: 'west',
    orderId: undefined,
  })
  expect(workspaceContext(multiple, 'center', '123', 'reconciliation')).toEqual({
    branchId: '',
    orderId: undefined,
  })
})
