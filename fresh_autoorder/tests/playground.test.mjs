import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { test } from 'node:test'
import { setImmediate } from 'node:timers/promises'
import { createContext, runInContext } from 'node:vm'

const html = await readFile(new URL('../app/api/static/playground.html', import.meta.url), 'utf8')
const script = html.match(/<script>([\s\S]*?)<\/script>/)?.[1]
assert.ok(script, 'Playground script is missing')
process.env.TZ = 'Asia/Vladivostok'

function playground(summary = Response.json({ available_scenarios: ['weak'], fva_reports: {} })) {
  const elements = new Map()
  function element(id) {
    if (!elements.has(id)) {
      elements.set(id, {
        value: '',
        textContent: '',
        innerHTML: '',
        classList: { toggle() {} },
        replaceChildren() {
          this.innerHTML = ''
        },
      })
    }
    return elements.get(id)
  }

  const delivery = Object.assign(element('delivery-date'), {
    value: '2026-03-01',
    validity: { valid: true },
    reportValidity() {
      this.reported = true
    },
  })
  Object.defineProperty(delivery, 'valueAsNumber', { get: () => Date.parse(delivery.value) })
  element('scenario-select').value = 'base'
  element('ws-filter').value = 'ALL'
  const requests = []
  const context = createContext({
    AbortController,
    AbortSignal,
    document: { getElementById: element },
    async fetch(path, options) {
      if (path === '/health/ready') return Response.json({ status: 'ready' })
      if (path === '/api/v1/demo/summary') return summary
      assert.equal(path, '/api/v1/orders/calculate')
      assert.equal(options.method, 'POST')
      const { promise, resolve, reject } = Promise.withResolvers()
      requests.push({ resolve, reject, signal: options.signal, payload: JSON.parse(options.body) })
      return promise
    },
  })
  runInContext(script, context)
  return { element, delivery, requests, run: (source) => runInContext(source, context) }
}

function result(deliveryDate) {
  return Response.json({
    delivery_date: deliveryDate,
    model_version: 'fixture',
    variants: { balance: { total_units: 0, expected_nv_loss_rub: 0 } },
    workshops: [],
  })
}

test('при открытии предупреждает об отсутствии сценария без автоматического расчёта', async () => {
  const { element, requests, run } = playground()
  await setImmediate()
  assert.equal(requests.length, 0)
  assert.match(element('scenario-status').textContent, /«base» не найдены/)
  element('scenario-select').value = 'weak'
  const scenarioChange = html.match(/id="scenario-select"[^>]*onchange="([^"]*)"/)?.[1]
  assert.ok(scenarioChange, 'Scenario change handler is missing')
  run(scenarioChange)
  assert.equal(element('scenario-status').textContent, '')
})

test('сбой сводки не сообщает об отсутствии данных сценария', async () => {
  const { element } = playground(Response.json({}, { status: 503 }))
  await setImmediate()
  assert.equal(element('status-badge').textContent, 'Сервис доступен')
  assert.equal(element('model-badge').textContent, 'Не удалось загрузить сведения о модели')
  assert.equal(element('scenario-status').textContent, '')
})

test('подача по T+1 остаётся на предыдущей календарной дате в UTC+10', async () => {
  const { requests, run } = playground()
  assert.equal(new Date('2026-03-01T00:00:00Z').getTimezoneOffset(), -600)
  const calculation = run('calculateDay()')
  assert.equal(requests.length, 1)
  assert.equal(requests[0].payload.delivery_date, '2026-03-01')
  assert.equal(requests[0].payload.order_date, '2026-02-28')
  requests[0].resolve(result('2026-03-01'))
  await calculation
})

test('поздний расчёт не заменяет новый, а сбой убирает предыдущие карточки', async () => {
  const { delivery, element, requests, run } = playground()
  const older = run('calculateDay()')
  delivery.value = '2026-03-02'
  const newer = run('calculateDay()')
  assert.equal(requests[0].signal.aborted, true)
  requests[1].resolve(result('2026-03-02'))
  await newer
  requests[0].resolve(result('2026-03-01'))
  await older
  assert.match(element('orders-meta').textContent, /Поставка: 2026-03-02/)
  assert.match(element('variants-cards').innerHTML, /0 порций/)

  const failed = run('calculateDay()')
  requests[2].reject(new Error('Network unavailable'))
  await failed
  assert.match(element('orders-meta').textContent, /Нет связи с сервисом/)
  assert.equal(element('variants-cards').innerHTML, '')

  delivery.value = ''
  await run('calculateDay()')
  assert.equal(requests.length, 3)
  assert.equal(delivery.reported, true)
  assert.match(element('orders-meta').textContent, /Укажите дату поставки/)
})
