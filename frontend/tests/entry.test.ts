import { expect, test } from 'bun:test'
import { entryLocation } from '../src/entry'

const origin = 'http://localhost:5173'

test('opens the public homepage and retains its section links', () => {
  for (const path of ['/', '/#solution', '/#team', '/#team-members', '/?utm_source=newsletter']) {
    expect(entryLocation(origin + path).href).toBe(origin + path)
  }
})

test('moves legacy workspace links to the app with their branch, order and section intact', () => {
  for (const path of [
    '?branch=center',
    '?order=order%2F1',
    '?branch=center&order=order%2F1#order',
    '#overview',
    '#sales',
    '#analytics',
    '#recommendations',
    '#reconciliation',
    '#registration',
  ]) {
    expect(entryLocation(origin + '/' + path).href).toBe(origin + '/app' + path)
  }
})

test('retains the app and health entry points', () => {
  for (const path of [
    '/app',
    '/app?branch=center#order',
    '/app?branch=center#reconciliation',
    '/health',
  ]) {
    expect(entryLocation(origin + path).href).toBe(origin + path)
  }
})
