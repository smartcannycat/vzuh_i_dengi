import { expect, test } from 'bun:test'
import { readSubmissionWindow, submissionWindowState } from '../src/orders/submissionWindows'

const opened = '2026-12-06T09:00:00+10:00'
const closed = '2026-12-06T13:00:00+10:00'

test('окно включает начало и исключает конец независимо от часового пояса браузера', () => {
  const opensAt = Date.parse('2026-12-05T23:00:00Z')
  const closesAt = Date.parse('2026-12-06T03:00:00Z')
  const window = readSubmissionWindow({ opens_at: opened, closes_at: closed })
  expect(window).toEqual({ opensAt, closesAt })
  expect(submissionWindowState(window, opensAt - 1)).toEqual({ kind: 'upcoming', time: opensAt })
  expect(submissionWindowState(window, opensAt)).toEqual({ kind: 'open', time: closesAt })
  expect(submissionWindowState(window, closesAt - 1)).toEqual({ kind: 'open', time: closesAt })
  expect(submissionWindowState(window, closesAt)).toEqual({ kind: 'closed' })
})

test('отсутствующее окно и неверные границы отображаются как ненастроенные', () => {
  expect(readSubmissionWindow(null)).toBeNull()
  expect(readSubmissionWindow({ opens_at: opened, closes_at: '2026-12-06T13:00:00' })).toBeNull()
  expect(readSubmissionWindow({ opens_at: closed, closes_at: opened })).toBeNull()
  expect(submissionWindowState(null, Date.parse(opened))).toEqual({ kind: 'unconfigured' })
})
