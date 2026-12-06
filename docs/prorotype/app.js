'use strict'

const paths = {
  store:
    '<path d="M3 9l2-6h14l2 6M4 11v9h16v-9M3 9a3 3 0 0 0 5 2 3 3 0 0 0 4 0 3 3 0 0 0 4 0 3 3 0 0 0 5-2ZM9 20v-6h5v6"/>',
  right: '<path d="m9 6 6 6-6 6"/>',
  check: '<path d="m4 12 5 5L20 6"/>',
  close: '<path d="m5 5 14 14m0-14L5 19"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v1"/>',
  user: '<circle cx="12" cy="8" r="3.5"/><path d="M5 21v-2a7 7 0 0 1 14 0v2"/>',
}
const icon = (name, size = 18) =>
  '<svg aria-hidden="true" width="' +
  size +
  '" height="' +
  size +
  '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">' +
  paths[name] +
  '</svg>'
const esc = (value) =>
  String(value).replace(
    /[&<>"']/g,
    (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char],
  )
const num = (value, digits = 0) =>
  new Intl.NumberFormat('ru-RU', { maximumFractionDigits: digits }).format(value)
function plural(value, forms) {
  const teen = value % 100
  if (teen >= 11 && teen <= 14) return forms[2]
  return value % 10 === 1 ? forms[0] : value % 10 >= 2 && value % 10 <= 4 ? forms[1] : forms[2]
}
const positionCount = (n) => num(n) + ' ' + plural(n, ['позиция', 'позиции', 'позиций'])
const dt = (iso, options = { day: 'numeric', month: 'long' }) =>
  Order.day(iso).toLocaleDateString('ru-RU', { ...options, timeZone: 'UTC' })
const key = 'vzuh-order-prototype-v1'
const navigationKey = key + ':navigation'
let saveError = false
function load() {
  try {
    return JSON.parse(localStorage.getItem(key)) || {}
  } catch (error) {
    if (error instanceof SyntaxError) return {}
    if (error.name !== 'SecurityError') throw error
    saveError = true
    return {}
  }
}
function sharedState({ drafts = {}, trials = [], events = [] }) {
  return { drafts, trials, events }
}
function loadNavigation({ role = 'manager', point = Order.home, date = Order.initialDate }) {
  try {
    return JSON.parse(sessionStorage.getItem(navigationKey)) || { role, point, date }
  } catch (error) {
    if (!(error instanceof SyntaxError) && error.name !== 'SecurityError') throw error
    return { role, point, date }
  }
}
const savedState = load()
const db = { ...sharedState(savedState), ...loadNavigation(savedState) }

function saveNavigation() {
  const { role, point, date } = db
  try {
    sessionStorage.setItem(navigationKey, JSON.stringify({ role, point, date }))
  } catch (error) {
    if (!['QuotaExceededError', 'SecurityError'].includes(error.name)) throw error
  }
}

function save() {
  try {
    localStorage.setItem(key, JSON.stringify(sharedState(db)))
    saveError = false
  } catch (error) {
    if (!['QuotaExceededError', 'SecurityError'].includes(error.name)) throw error
    saveError = true
  }
}
const analyticsSections = {
  overview: 'Точка в целом',
  analytics: 'По товарам',
  recommendations: 'Рекомендации модели',
}
let analyticsPeriod, selectedAnalyticsPeriod, analyticsReport
const sectionPages = {
  overview: overviewPage,
  analytics: productPage,
  recommendations: recommendationsPage,
}
let page = location.hash.slice(1) || 'order'
let metric = 'revenue'
const dialog = document.querySelector('#dialog')
const currentKey = () => JSON.stringify([db.point, db.date])
function draft() {
  const current = (db.drafts[currentKey()] ||= { variant: 'balanced' })
  current.edits ??= {}
  current.stock ??= {}
  current.confirmed ??= false
  return current
}
const initialDates = Array.from({ length: 8 }, (_, index) => Order.offset(Order.initialDate, index))

function pointContext(point, date, state = db) {
  return Order.deliveryContext(
    report,
    state,
    point,
    date,
    Order.calendarEntries(state, point, date),
    Order.forecastWindow(date),
  )
}
function activeContext() {
  const d = draft()
  return d.confirmed && d.context ? d.context : pointContext(db.point, db.date)
}
function rows(context = activeContext()) {
  const d = draft()
  if (!d.confirmed)
    return Order.rows(report, db, db.point, db.date, { ...d, context, workHours: 12 })
  return d.snapshot.map((row) => {
    if (!row.trial && row.attention)
      return { ...row, attention: false, reason: 'Сохранённая рекомендация' }
    return !Order.allowsStock(row) && row.reason === 'Учтён остаток'
      ? { ...row, reason: 'Сохранённая рекомендация' }
      : row
  })
}
function deliveryDates() {
  const dates = new Set(db.point === Order.home ? initialDates : [])
  for (const estimate of Array.isArray(report.aiEstimates) ? report.aiEstimates : []) {
    if (estimate?.point === db.point && Number.isFinite(estimate.units))
      dates.add(estimate.delivery)
  }
  for (const trial of db.trials) {
    if ((trial.type === 'point' ? trial.name : trial.point) === db.point) dates.add(trial.start)
  }
  for (const [draftKey, d] of Object.entries(db.drafts)) {
    const [point, date] = JSON.parse(draftKey)
    if (
      point === db.point &&
      (d.confirmed ||
        Object.hasOwn(Order.orderVariants, d.variant) ||
        Object.keys(d.edits || {}).length ||
        Object.keys(d.stock || {}).length)
    )
      dates.add(date)
  }
  return [...dates]
    .filter(
      (date) => /^\d{4}-\d{2}-\d{2}$/.test(date) && Number.isFinite(Order.day(date).getTime()),
    )
    .sort()
    .filter((date) => {
      const d = db.drafts[JSON.stringify([db.point, date])]
      return (
        (db.point === Order.home && initialDates.includes(date)) ||
        (d?.confirmed ? d.snapshot?.length : Order.rows(report, db, db.point, date, d || {}).length)
      )
    })
}
function syncDeliveryDate() {
  const dates = deliveryDates()
  if (!dates.includes(db.date))
    db.date = dates.includes(Order.initialDate)
      ? Order.initialDate
      : (dates[0] ?? Order.initialDate)
}
const categoryName = (id) => Order.categories.find((c) => c.id === id).name
const groupById = (id) => Order.groups.find((g) => g.id === id)
const action = (id, label, cls = 'btn', glyph = '') =>
  '<button class="' +
  cls +
  '" data-act="' +
  id +
  '">' +
  (glyph ? icon(glyph) : '') +
  label +
  '</button>'
const inputDate = (name, value) =>
  '<input type="date" name="' +
  name +
  '" value="' +
  esc(value) +
  '" min="2020-01-01" max="2099-12-31" required>'
function toast(message) {
  const box = dialog.open ? dialog.querySelector('.modal-status') : document.querySelector('#toast')
  box.textContent = message
  box.classList.add('visible')
  clearTimeout(toast.timer)
  toast.timer = setTimeout(() => box.classList.remove('visible'), 3200)
}
function navigate(target) {
  if (location.hash === '#' + target) {
    page = target
    render()
  } else location.hash = target
}
function render() {
  if (page !== 'order' && !Object.hasOwn(sectionPages, page)) {
    page = 'order'
    history.replaceState(null, '', '#order')
  }
  const inOrder = page === 'order'
  document.querySelector('#order').hidden = !inOrder
  const main = document.querySelector('#main')
  main.hidden = inOrder
  if (Object.hasOwn(analyticsSections, page)) {
    analyticsPeriod = selectedAnalyticsPeriod ?? defaultAnalyticsPeriod()
    analyticsReport =
      db.point === Order.home
        ? Order.periodSalesReport(report, analyticsPeriod.start, analyticsPeriod.end)
        : null
  }
  if (inOrder) main.replaceChildren()
  else main.innerHTML = sectionPages[page]()
  const active = Object.hasOwn(analyticsSections, page) ? 'overview' : page
  for (const link of document.querySelectorAll('.app-nav a')) {
    if (link.hash === '#' + active) link.setAttribute('aria-current', 'page')
    else link.removeAttribute('aria-current')
  }
  document.querySelector('#role-label').textContent =
    db.role === 'lead' ? 'Управляющий' : 'Менеджер точки'
  const point = document.querySelector('.app-point')
  point.hidden = !db.trials.some((t) => t.type === 'point')
  point.textContent = db.point
  document.querySelector('.skip-link').hash = inOrder ? '#order' : '#main'
}
window.addEventListener('hashchange', () => {
  close()
  document
    .querySelectorAll('#order-dialog[open], #factor-dialog[open]')
    .forEach((dialog) => dialog.close())
  page = location.hash.slice(1) || 'order'
  render()
  document.querySelector('main:not([hidden])').focus({ preventScroll: true })
  window.scrollTo(0, 0)
})
const headline = (title, sub, buttons = '') =>
  `<header class="title-row"><div><h1>${title}</h1>${sub ? `<p class="subtitle">${sub}</p>` : ''}</div><div class="actions">${buttons}</div></header>`
function selectedVariantId() {
  const { variant } = draft()
  return Object.hasOwn(Order.orderVariants, variant) ? variant : 'balanced'
}
function deliveryOutcomes(list, context = activeContext()) {
  const d = draft()
  if (!list.length || (d.confirmed && !d.outcomes)) return null
  if (!d.confirmed) return Order.variantOutcomes(report, list, context, d.edits)
  const unknownLife = list.some((r) => Order.shelfHours(r) === null)
  const saved = Object.entries(d.outcomes)
  const selected = selectedVariantId()
  const canRestore = d.context && d.snapshot.every((r) => r.demandRates?.length)
  const restored =
    canRestore && saved.some(([id, v]) => id !== selected && !v.risks)
      ? Order.variantOutcomes(report, d.snapshot, d.context, d.edits)
      : null
  const risks = d.outcomes[selected]?.risks
  const restoredSelected =
    canRestore && (!risks || risks.some((r) => r.stockMissing === undefined))
      ? Order.variantOutcomes(
          report,
          d.snapshot,
          d.context,
          Object.fromEntries(d.snapshot.map((r) => [r.id, r.qty])),
        )[selected]
      : null
  return Object.fromEntries(
    saved.map(([id, v]) => {
      let outcome = unknownLife ? { ...v, profit: null, waste: null, wasteCost: null } : v
      const current = id === selected ? restoredSelected : restored?.[id]
      if (current && (!outcome.risks || id === selected)) {
        const matches = ['qty', 'sales', 'shortage', 'waste'].every(
          (k) =>
            outcome[k] === current[k] ||
            (Number.isFinite(outcome[k]) &&
              Number.isFinite(current[k]) &&
              Math.abs(outcome[k] - current[k]) < 1e-6),
        )
        if (matches) {
          const lostRevenue =
            !outcome.risks &&
            outcome.lostRevenue === undefined &&
            outcome.revenue === current.revenue
              ? current.lostRevenue
              : outcome.lostRevenue
          outcome = { ...outcome, risks: current.risks, lostRevenue }
        }
      }
      if (outcome.lostRevenue === undefined && outcome.risks) {
        outcome = {
          ...outcome,
          lostRevenue: Order.variantLostRevenue(report, d.snapshot, outcome.risks),
        }
      }
      if (outcome.wasteCost === undefined)
        outcome = { ...outcome, wasteCost: Order.variantWasteCost(report, list, outcome) }
      return [id, outcome]
    }),
  )
}
function analyticsHeader(title) {
  const { start, end } = analyticsPeriod
  return (
    headline(title, `${esc(db.point)} · ${analyticsRangeLabel(start, end)}`) +
    `<div id="analytics-period-controls" class="analytics-period" role="group" aria-label="Период аналитики">
    <label>Дата с${inputDate('start', start)}</label><label>Дата по${inputDate('end', end)}</label>
    <small id="analytics-period-error" role="status"></small>
  </div>
  <nav class="analytics-tabs" aria-label="Разделы аналитики">${Object.entries(analyticsSections)
    .map(
      ([id, label]) =>
        `<button data-nav="${id}" aria-current="${page === id ? 'page' : 'false'}">${label}</button>`,
    )
    .join('')}</nav>`
  )
}
function analyticsRangeLabel(start, end) {
  const format = { day: 'numeric', month: 'long', year: 'numeric' }
  return start === end ? dt(start, format) : dt(start, format) + ' – ' + dt(end, format)
}
function pointTrials() {
  return db.trials.filter(
    (trial) => (trial.type === 'point' ? trial.name : trial.point) === db.point,
  )
}
function defaultAnalyticsPeriod() {
  const dates = pointTrials().flatMap((trial) =>
    Object.values(trial.observations || {})
      .flat()
      .map((o) => o.date),
  )
  if (db.point === Order.home) dates.push(Order.demoEnd)
  const end = dates.sort().at(-1) ?? db.date
  return { start: Order.offset(end, -6), end }
}
function inAnalyticsPeriod(date) {
  return date >= analyticsPeriod.start && date <= analyticsPeriod.end
}
function analyticsReportNote() {
  const { start, end } = analyticsPeriod
  const days = Order.daysBetween(start, end)
  return `Оценка за ${num(analyticsReport.coveredDays)} из ${num(days)} дн. периода. Демоданные о продажах распределены по дням, списания — равномерно.`
}
function analyticsSalesChart(values) {
  const { start, end } = analyticsPeriod
  const days = Order.daysBetween(start, end)
  const span = Math.ceil(days / 7)
  const short = (date) => dt(date, { day: '2-digit', month: '2-digit' })
  const buckets = Array.from({ length: Math.ceil(days / span) }, (_, index) => {
    const first = Order.offset(start, index * span),
      last = Order.offset(start, Math.min(days, (index + 1) * span) - 1)
    return { first, last, sold: null }
  })
  for (const [date, sold] of values) {
    const bucket = buckets[Math.floor((Order.day(date) - Order.day(start)) / 86400000 / span)]
    bucket.sold = (bucket.sold ?? 0) + sold
  }
  const max = Math.max(1, ...buckets.map((bucket) => bucket.sold ?? 0))
  return `<div class="week-chart period-chart" style="--period-columns:${buckets.length}">${buckets
    .map(
      ({ first, last, sold }) =>
        `<div><span>${sold === null ? '—' : num(sold, 1)}</span><div class="week-slot"><i style="height:${((sold ?? 0) * 100) / max}%"></i></div>
      <small>${short(first)}${first === last ? '' : ' – ' + short(last)}</small></div>`,
    )
    .join('')}</div>
    <p class="panel-desc">Данные за ${num(values.size)} из ${num(days)} дн.</p>`
}
function analyticsProductHistory() {
  const catalog = Order.catalog(report)
  const names = new Map(catalog.map((item) => [item.id, item.name]))
  const series =
    db.point === Order.home
      ? catalog.map((item) => ({
          name: item.name,
          demo: true,
          records: salesHistory(item),
        }))
      : []
  for (const trial of pointTrials()) {
    for (const [id, records] of Object.entries(trial.observations || {})) {
      const name = trial.type === 'product' ? trial.name : names.get(id)
      if (name) series.push({ name, records })
    }
  }
  return series
    .map(({ records, ...item }) => ({
      ...item,
      records: records.filter(({ date }) => inAnalyticsPeriod(date)),
    }))
    .filter((item) => item.records.length)
}
function summedSales(records) {
  const values = new Map()
  for (const { date, sold } of records) values.set(date, (values.get(date) ?? 0) + sold)
  return values
}
function pointDays() {
  const { point, date } = db
  const products = analyticsProductHistory()
  const actual = summedSales(products.flatMap((item) => item.records))
  const forecast = Order.pointSalesForecast(
    report,
    db,
    point,
    date,
    Order.calendarEntries(db, point, date),
    Order.forecastWindow(date),
  ).filter((day) => day.sold !== null && inAnalyticsPeriod(day.date))
  const total = (values) =>
    num(
      [...values].reduce((sum, sold) => sum + sold, 0),
      1,
    ) + ' шт.'
  return `<section class="panel chart-panel point-days"><h2>Продажи за период</h2>
    ${
      actual.size
        ? `<p class="panel-desc">${total(actual.values())} по дневной истории${products.some((item) => item.demo) ? ' · в том числе демоданные' : ''}</p>
      <div class="sales-actual">${analyticsSalesChart(actual)}</div>`
        : '<p class="panel-desc">Нет дневных данных о продажах за выбранный период.</p>'
    }
    ${
      forecast.length
        ? `<p class="panel-desc">Прогноз · ${total(forecast.map((day) => day.sold))}</p>
      <div class="sales-forecast">${analyticsSalesChart(summedSales(forecast))}</div>`
        : ''
    }
  </section>`
}
function productPage() {
  const sales = analyticsReport ? productSalesTable() : productPeriodSalesTable()
  return analyticsHeader('Аналитика по товарам') + sales
}
const salesMetrics = { sold: 'Шт.', revenue: '₽ Выручка', profit: '₽ Прибыль' }
const salesProfit = ({ profit, estimated }) =>
  profit === null ? 'Нет данных' : (estimated ? '≈ ' : '') + num(profit) + ' ₽'
function rankedSalesItems(items, key) {
  return items
    .map((item, index) => ({ item, index }))
    .sort((a, b) => (b.item[key] ?? -Infinity) - (a.item[key] ?? -Infinity) || a.index - b.index)
    .map((entry, index) => ({
      ...entry,
      place: Number.isFinite(entry.item[key]) ? index + 1 : null,
    }))
}
function salesLeaders(financials, profitScope) {
  const leaders = rankedSalesItems(financials.items, metric)
    .filter((entry) => entry.place !== null)
    .slice(0, 6)
  const max = leaders[0]?.item[metric] || 0
  return `<section class="panel chart-panel sales-leaders">
    <div class="panel-heading"><h2>Лидеры продаж</h2>
      <div class="segment" role="group" aria-label="Сортировка">${Object.entries(salesMetrics)
        .map(
          ([id, label]) =>
            `<button data-metric="${id}" aria-pressed="${metric === id}">${label}</button>`,
        )
        .join('')}</div></div>
    ${metric === 'profit' && profitScope ? `<p class="panel-desc">${profitScope}</p>` : ''}
    ${
      leaders.length
        ? `<div class="rank-chart">${leaders
            .map(({ item, index }) => {
              const value =
                metric === 'profit'
                  ? salesProfit(item)
                  : num(item[metric]) + (metric === 'revenue' ? ' ₽' : ' шт.')
              const width = max > 0 ? Math.max(0, (100 * item[metric]) / max) : 0
              return `<div><div class="rank-label"><button data-sales-item="${index}">${esc(item.name)}</button><b>${value}</b></div>
        <div class="track"><i style="width:${width}%"></i></div></div>`
            })
            .join('')}</div>`
        : '<p class="panel-desc">Нет данных для рейтинга</p>'
    }
  </section>`
}
function pointSpoilage() {
  const causes = (analyticsReport?.causes || []).filter((c) =>
    /^(?:\d+ )?Порча(?:\s|$)/iu.test(c.name),
  )
  const units = causes.reduce((sum, c) => sum + c.units, 0)
  const cost = causes.reduce((sum, c) => sum + c.cost, 0)
  const main = causes.sort((a, b) => b.cost - a.cost)[0]
  const share = cost > 0 ? main.cost / cost : 0
  const title = main?.name
    .replace(/^\d+ /, '')
    .replace('Порча десерты', 'Порча десертов')
    .replace('Порча морсы напитки', 'Порча напитков')
  return { units, cost, main, share, title }
}
function pointInsights({ main, share, title }) {
  if (share <= 0.5 || main.units < 20) return ''
  return `<section class="panel chart-panel point-insights" aria-labelledby="point-insights-title"><h2 id="point-insights-title">Что проверить</h2>
    <div class="signal-grid"><button type="button" class="panel signal" data-act="spoilage-signal" aria-haspopup="dialog">
      <span class="point-signal-title"><b>${esc(title)}</b>${icon('right')}</span>
      <span class="point-signal-value"><strong>${num(100 * share)}%</strong> стоимости порчи</span>
      <small>${num(main.cost)} ₽ · ${num(main.units)} шт.</small>
    </button></div></section>`
}
function showSpoilageSignal() {
  const { main, share, title, units, cost } = pointSpoilage()
  if (!main) return
  modal(
    title,
    facts([
      ['По этой причине', num(main.units) + ' шт. · ' + num(main.cost, 2) + ' ₽'],
      ['Порча по всей точке', num(units) + ' шт. · ' + num(cost, 2) + ' ₽'],
      ['Доля в стоимости порчи', num(100 * share, 1) + '%'],
    ]) +
      notice(analyticsReportNote()) +
      '<div class="form-end">' +
      action('spoilage-products', 'Товары с порчей', 'btn', 'right') +
      '</div>',
  )
}
function overviewPage() {
  const title = analyticsHeader('Обзор точки')
  if (!analyticsReport)
    return title + notice('Финансовых данных за выбранный период нет.') + pointDays()
  const financials = Order.salesFinancials(analyticsReport)
  const profitScope =
    financials.covered && financials.covered < financials.total
      ? `${financials.estimated ? 'Оценка по' : 'По'} ${financials.covered} из ${financials.total} товаров`
      : financials.estimated
        ? 'Оценка себестоимости'
        : ''
  const profitNote = financials.profit === null ? 'Нужна себестоимость продаж' : profitScope
  const { revenue, discount, receipts, averageCheck, cost, written, items } = analyticsReport
  const beforeDiscounts = revenue + discount
  const saleThreshold = 99
  const soldTotal = items.reduce((sum, item) => sum + item.sold, 0)
  const soldAboveThreshold = report.items.reduce(
    (sum, { sold, revenue, discount }, index) =>
      sum +
      (sold > 0 && Math.round((revenue + (discount ?? 0)) * 100) > sold * saleThreshold * 100
        ? items[index].sold
        : 0),
    0,
  )
  const stats = [
    ['Выручка', num(revenue) + ' ₽', 'После скидок'],
    [
      `Продано дороже ${saleThreshold} ₽`,
      num(soldAboveThreshold) + ' шт.',
      'Всего ' + num(soldTotal) + ' шт.',
    ],
    [
      'Чеки',
      num(receipts),
      averageCheck === null ? '' : 'Средний чек ' + num(averageCheck, 2) + ' ₽',
    ],
    ['Валовая прибыль', salesProfit(financials), profitNote],
    [
      'Скидки',
      num(discount) + ' ₽',
      beforeDiscounts > 0
        ? num((100 * discount) / beforeDiscounts, 1) + '% от суммы до скидок'
        : '',
    ],
    [
      'Стоимость списаний',
      num(cost) + ' ₽',
      num(written) + ' шт.' + action('causes', 'Все списания', 'subtle'),
    ],
  ]
  return (
    title +
    `<div class="kpi-grid" tabindex="0" role="group" aria-label="Показатели точки">${stats
      .map(
        ([
          label,
          value,
          note,
        ]) => `<div class="panel kpi"><small>${label}</small><strong>${value}</strong>
    ${note ? `<span>${note}</span>` : ''}</div>`,
      )
      .join('')}</div>
    ${pointInsights(pointSpoilage())}
    <div class="analysis-grid point-analysis">${pointDays()}${salesLeaders(financials, profitScope)}</div>`
  )
}
function recommendationOutcome(text, tone) {
  return `<small class="recommendation-outcome"><span class="traffic-light traffic-light--${tone}" aria-hidden="true"></span>${text}</small>`
}
function observedSales(row, date) {
  if (!row.trial) return 'Нет данных'
  const trial = db.trials.find((t) => t.id === row.trial.id) ?? row.trial
  const days = Math.ceil(Order.salesDays(row))
  const end = Order.offset(date, days - 1)
  const observations = (trial?.observations?.[row.id] || []).filter(
    (o) => o.date >= date && o.date <= end && inAnalyticsPeriod(o.date),
  )
  if (!observations.length) return 'Нет данных'
  const sold = observations.reduce((sum, o) => sum + o.sold, 0)
  const stockouts = observations.filter((o) => o.soldOut).length
  return `Продано ${num(sold)} шт.${stockouts ? recommendationOutcome(`Дефицит · ${num(stockouts)} дн.`, 'red') : ''}
    ${observations.length < days ? `<small>Данные за ${num(observations.length)} из ${num(days)} дн.</small>` : ''}`
}
function exampleSales(row, { sold, written, soldOut }) {
  const sales = `Продано ${num(sold)} шт.`
  const losses = [
    soldOut ? 'Товар закончился до закрытия' : '',
    written > 0 ? `Списано ${num(written)} шт.` : '',
  ].filter(Boolean)
  if (losses.length) return sales + recommendationOutcome(losses.join(' · '), 'red')
  if (sold !== row.qty) return sales
  const outcome =
    sold > row.recommended
      ? `На ${num(sold - row.recommended)} шт. больше рекомендации`
      : 'Вся партия продана к закрытию'
  return sales + recommendationOutcome(outcome, 'green')
}
function recommendationTable(orders) {
  return `<div class="recommendation-table" tabindex="0" role="group" aria-labelledby="recommendation-title">
    <table><thead><tr>
      <th scope="col">Дата поставки</th><th scope="col">Товар</th><th scope="col">Рекомендация, шт.</th>
      <th scope="col">Заказано, шт.</th><th scope="col">Разница, шт.</th>
      <th scope="col">Результат поставки</th>
    </tr></thead><tbody>${orders
      .flatMap(({ date, rows, results }) =>
        rows.map((row) => {
          const result = results?.[row.id]
          return `<tr><td><time datetime="${esc(date)}">${dt(date, { day: '2-digit', month: '2-digit', year: 'numeric' })}</time></td>
        <th scope="row">${esc(row.name)}</th><td>${num(row.recommended)}</td><td>${num(row.qty)}</td><td>${signed(row.qty - row.recommended)}</td>
        <td>${result ? exampleSales(row, result) : observedSales(row, date)}</td></tr>`
        }),
      )
      .join('')}</tbody></table>
  </div>`
}
function recommendationExamples() {
  if (db.point !== Order.home) return []
  const state = { trials: [], events: [] }
  return (report.recommendationExamples || [])
    .filter((order) => inAnalyticsPeriod(order.date))
    .map(({ date, results }) => {
      const context = pointContext(Order.home, date, state)
      const edits = Object.fromEntries(
        Object.entries(results).map(([id, result]) => [id, result.qty]),
      )
      const rows = Order.rows(report, state, Order.home, date, {
        variant: 'balanced',
        context,
        edits,
        workHours: 12,
      }).filter((row) => row.qty !== row.recommended)
      return { date, rows, results }
    })
}
function recommendationsPage() {
  const top = analyticsHeader('Работа с рекомендациями')
  const orders = new Map(recommendationExamples().map((order) => [order.date, order]))
  for (const [id, d] of Object.entries(db.drafts)) {
    if (!d.confirmed) continue
    const [point, date] = JSON.parse(id)
    if (point !== db.point || !inAnalyticsPeriod(date)) continue
    const rows = (d.snapshot || []).filter(
      (row) =>
        Number.isFinite(row.recommended) && Number.isFinite(row.qty) && row.qty !== row.recommended,
    )
    orders.set(date, { date, rows })
  }
  const changed = [...orders.values()]
    .filter((order) => order.rows.length)
    .sort((a, b) => b.date.localeCompare(a.date))
  if (!changed.length) {
    return (
      top +
      `<section class="panel empty"><h2>Нет правок количества за выбранный период</h2><p>Здесь появляются правки из подтверждённых заявок выбранной точки.</p><a class="btn" href="#order">К заявкам</a></section>`
    )
  }
  const positions = changed.reduce((sum, order) => sum + order.rows.length, 0)
  return (
    top +
    `<section class="panel recommendation-review" aria-labelledby="recommendation-title">
    <header class="panel-heading">
      <div><h2 id="recommendation-title">Изменения в заявках</h2>
        <p class="panel-desc">${positionCount(positions)} · Правки в ${num(changed.length)} из ${num(orders.size)} подтверждённых заявок</p></div>
      <div class="recommendation-legend" role="group" aria-label="Легенда светофора">
        ${recommendationOutcome('Вся партия продана без дефицита', 'green')}
        ${recommendationOutcome('Дефицит или списание', 'red')}
      </div>
    </header>
    ${recommendationTable(changed)}
  </section>`
  )
}
const facts = (pairs) =>
  '<dl class="facts">' +
  pairs
    .map(([label, value]) => '<div><dt>' + esc(label) + '</dt><dd>' + esc(value) + '</dd></div>')
    .join('') +
  '</dl>'
function modal(title, content) {
  dialog.innerHTML = `<div class="modal-head"><div><h2 id="modal-title">${esc(title)}</h2></div><button class="icon-btn" data-act="close" aria-label="Закрыть">${icon('close')}</button></div><div class="modal-content">${content}</div><div class="modal-status" role="status" aria-live="polite"></div>`
  dialog.setAttribute('aria-labelledby', 'modal-title')
  if (!dialog.open) dialog.showModal()
  dialog.querySelector('button')?.focus({ preventScroll: true })
  dialog.querySelector('.modal-content').scrollTop = 0
}
const close = () => {
  if (dialog.open) dialog.close()
}
const notice = (text) =>
  '<div class="notice">' + icon('info', 17) + '<span>' + esc(text) + '</span></div>'
const signed = (value, digits = 1) =>
  (value > 0 ? '+' : value < 0 ? '−' : '') + num(Math.abs(value), digits)
const searchText = (value) => value.trim().toLocaleLowerCase('ru').replaceAll('ё', 'е')
const salesHistory = (item) =>
  Order.historyWindow(
    item,
    Order.offset(Order.demoEnd, 3),
    Order.daysBetween(Order.demoStart, Order.demoEnd),
  )
let analyticsQuery = '',
  catalogMetric = 'revenue',
  productQuery = ''
let productSort = { key: 'revenue', ascending: false, rankBy: 'revenue' }
const productSortDirection = () => (productSort.ascending ? 'ascending' : 'descending')
function productSortHeader(key, label) {
  const sort = productSort.key === key ? ` aria-sort="${productSortDirection()}"` : ''
  return `<th scope="col"${sort}><button type="button" data-product-sort="${key}">${label}<span class="sort-arrow" aria-hidden="true"></span></button></th>`
}
function sortProductSales(button) {
  const key = button.dataset.productSort
  const ascending = key === productSort.key ? !productSort.ascending : key === 'place'
  productSort = { key, ascending, rankBy: key === 'place' ? productSort.rankBy : key }
  const header = button.closest('th')
  header.parentElement.querySelector('[aria-sort]').removeAttribute('aria-sort')
  header.setAttribute('aria-sort', productSortDirection())
  document.querySelector('#product-sales-results').innerHTML = productSalesRows()
}
function productSalesRows() {
  const { start, end } = analyticsPeriod
  const days = Order.daysBetween(start, end)
  const previousStart = Order.offset(start, -days)
  const changes = new Map(
    Order.catalog(report).map((item) => {
      const history = salesHistory(item)
      const previous = history.filter((day) => day.date >= previousStart && day.date < start)
      const current = history.filter((day) => inAnalyticsPeriod(day.date))
      const total = previous.reduce((sum, day) => sum + day.sold, 0)
      const sold = current.reduce((sum, day) => sum + day.sold, 0)
      return [
        item.name,
        previous.length === days && current.length === days && total > 0
          ? (100 * (sold - total)) / total
          : null,
      ]
    }),
  )
  const items = Order.salesFinancials(analyticsReport).items.map((item) => ({
    ...item,
    change: changes.get(item.name) ?? null,
  }))
  const { key, ascending, rankBy } = productSort
  const ranked = rankedSalesItems(items, rankBy)
  if (key === 'place' && !ascending)
    ranked.sort((a, b) => (b.place ?? -Infinity) - (a.place ?? -Infinity))
  if (key !== 'place' && ascending)
    ranked.sort((a, b) => (a.item[rankBy] ?? Infinity) - (b.item[rankBy] ?? Infinity))
  const query = searchText(productQuery)
  return (
    ranked
      .filter(({ item }) => searchText(item.name).includes(query))
      .map(
        ({ item, index, place }) =>
          `<tr><td class="product-place">${place ?? '—'}</td><th scope="row"><button data-sales-item="${index}" data-sales-origin="products">${esc(item.name)}</button></th>
      <td>${num(item.revenue)}</td><td>${item.change === null ? '—' : signed(Math.round(item.change), 0) + '%'}</td>
      <td>${num(item.spoiled)}</td><td>${item.profit === null ? '—' : (item.estimated ? '≈ ' : '') + num(item.profit)}</td></tr>`,
      )
      .join('') || '<tr><td colspan="6" class="empty">Товаров по запросу нет</td></tr>'
  )
}
function productPeriodSalesRows() {
  const items = analyticsProductHistory().map((item) => ({
    ...item,
    sold: item.records.reduce((sum, day) => sum + day.sold, 0),
  }))
  const query = searchText(productQuery)
  return (
    rankedSalesItems(items, 'sold')
      .filter(({ item }) => searchText(item.name).includes(query))
      .map(
        ({ item, index, place }) =>
          `<tr><td class="product-place">${place}</td><th scope="row"><button data-period-product="${index}">${esc(item.name)}</button></th><td>${num(item.sold)}</td></tr>`,
      )
      .join('') ||
    '<tr><td colspan="3" class="empty">Товаров с дневными данными за выбранный период нет</td></tr>'
  )
}
function productPeriodSalesTable() {
  return `<section class="panel product-sales" aria-labelledby="product-sales-title">
    <header class="panel-heading"><h2 id="product-sales-title">Продажи по товарам за период</h2>
      <label class="product-sales-search">Найти товар<input type="search" id="product-sales-query" value="${esc(productQuery)}"></label></header>
    <div class="product-sales-table product-period-table" tabindex="0" role="group" aria-labelledby="product-sales-title">
      <table><thead><tr><th scope="col">Место</th><th scope="col">Товар</th><th scope="col" aria-sort="descending">Продано, шт.</th></tr></thead>
      <tbody id="product-sales-results">${productPeriodSalesRows()}</tbody></table></div>
  </section>`
}
function showPeriodProduct(index) {
  const item = analyticsProductHistory()[index]
  if (!item) return
  modal(
    item.name,
    `<h3>Продажи за ${analyticsRangeLabel(analyticsPeriod.start, analyticsPeriod.end)}, шт.</h3>
    ${analyticsSalesChart(summedSales(item.records))}${item.demo ? '<p class="panel-desc">Демо-история</p>' : ''}`,
  )
}
function productSalesTable() {
  return `<section class="panel product-sales" aria-labelledby="product-sales-title">
    <header class="panel-heading"><h2 id="product-sales-title">Товары точки</h2>
      <label class="product-sales-search">Найти товар<input type="search" id="product-sales-query" value="${esc(productQuery)}"></label></header>
    <div class="product-sales-table" tabindex="0" role="group" aria-labelledby="product-sales-title">
      <table><thead><tr>${productSortHeader('place', 'Место')}<th scope="col">Товар</th>
        ${productSortHeader('revenue', 'Выручка, ₽')}${productSortHeader('change', 'К предыдущему периоду')}
        ${productSortHeader('spoiled', 'Порча, шт.')}${productSortHeader('profit', 'Прибыль, ₽')}</tr></thead>
      <tbody id="product-sales-results">${productSalesRows()}</tbody></table></div>
  </section>`
}
function catalogResults() {
  const match = searchText(analyticsQuery)
  const spoilage = catalogMetric === 'spoiled'
  const matches = rankedSalesItems(analyticsReport?.items || [], catalogMetric).filter(
    ({ item }) => (!spoilage || item.spoiled > 0) && searchText(item.name).includes(match),
  )
  return (
    matches
      .map(
        ({
          item,
          index,
          place,
        }) => `<button class="recent-row catalog-row" data-sales-item="${index}"${spoilage ? ' data-spoilage' : ''}>
    <span class="catalog-place">${place}</span><strong>${esc(item.name)}</strong>
    <b>${spoilage ? num(item.spoiled) + ' шт. порчи' : num(item.revenue, 2) + ' ₽'}</b></button>`,
      )
      .join('') || '<p class="empty">Таких позиций в отчёте нет.</p>'
  )
}
function showCatalog(nextMetric = 'revenue') {
  if (catalogMetric !== nextMetric) analyticsQuery = ''
  catalogMetric = nextMetric
  const spoilage = catalogMetric === 'spoiled'
  modal(
    spoilage ? 'Товары с порчей' : 'Товары точки',
    '<label>Найти товар<input type="search" id="analytics-query" value="' +
      esc(analyticsQuery) +
      '"></label><small>Места ' +
      (spoilage ? 'по количеству порчи' : 'по выручке') +
      '</small><div id="catalog-results">' +
      catalogResults() +
      '</div>',
  )
  dialog.querySelector('#analytics-query')?.focus({ preventScroll: true })
}
function showSalesItem(index, origin) {
  if (!analyticsReport) return
  const item = Order.salesFinancials(analyticsReport).items[index]
  if (!item) return
  const sales = [
    ['Выручка', num(item.revenue, 2) + ' ₽'],
    ['Скидки', num(item.discount, 2) + ' ₽'],
  ]
  if (item.profit !== null) sales.push(['Валовая прибыль', salesProfit(item)])
  const product = Order.catalog(report).find((row) => row.name === item.name)
  const series = product ? salesHistory(product).filter((day) => inAnalyticsPeriod(day.date)) : []
  const history = series.length
    ? '<section><h3>Продажи по дням, шт.</h3>' +
      analyticsSalesChart(summedSales(series)) +
      '</section>'
    : ''
  const delivery =
    product &&
    report.recommendationExamples?.find(
      (entry) =>
        inAnalyticsPeriod(entry.date) &&
        entry.results[product.id] &&
        !db.drafts[JSON.stringify([db.point, entry.date])]?.confirmed,
    )
  const result = delivery?.results[product.id]
  const supply = result
    ? `<section><h3>Поставка ${dt(delivery.date)}</h3>${facts([
        ['Заказано', num(result.qty) + ' шт.'],
        ['Списано', num(result.written) + ' шт.'],
        [
          'Наличие',
          result.soldOut === true
            ? 'Товар закончился до закрытия'
            : result.soldOut === false
              ? 'Товара хватило до закрытия'
              : 'Нет данных',
        ],
      ])}</section>`
    : ''
  const back =
    origin === 'products'
      ? ''
      : '<div class="form-end">' +
        action(origin === 'spoilage' ? 'spoilage-products' : 'catalog', 'К списку товаров') +
        '</div>'
  const note = origin === 'products' ? '' : notice(analyticsReportNote())
  modal(
    item.name,
    note +
      '<h3>Продажи</h3>' +
      facts(sales) +
      '<h3>Списания</h3>' +
      facts([
        ['Списано', num(item.written) + ' шт.'],
        ['Из них порча', num(item.spoiled) + ' шт.'],
      ]) +
      history +
      supply +
      back,
  )
}
function showRole() {
  modal(
    'Роль в прототипе',
    '<div class="choice-list">' +
      [
        ['manager', 'Менеджер'],
        ['lead', 'Управляющий'],
      ]
        .map(
          ([id, name]) =>
            `<button data-role="${id}" class="choice"><span class="factor-icon">${icon('user')}</span><b>${name}</b>${id === db.role ? icon('check') : ''}</button>`,
        )
        .join('') +
      '</div>',
  )
}
function showPoint() {
  modal(
    'Торговая точка',
    '<div class="choice-list">' +
      [Order.home, ...db.trials.filter((t) => t.type === 'point').map((t) => t.name)]
        .map(
          (name) =>
            `<button class="choice" data-point="${esc(name)}">${icon('store')}<b>${esc(name)}</b>${db.point === name ? icon('check') : ''}</button>`,
        )
        .join('') +
      '</div>',
  )
}
function orderOverview(list, context, outcomes, variant) {
  const { edits } = draft()
  const factors = new Map(list.map((row) => [row.id, []]))
  const events = Order.calendarEntries(db, db.point, db.date).filter(
    (entry) =>
      !entry.demo ||
      list.some(
        (row) =>
          Order.appliesToProduct(entry, row.id) &&
          entry.start <= Order.offset(db.date, row.days - 1) &&
          entry.end >= db.date,
      ),
  )
  const definitions = [
    { kind: 'calendar', label: 'Календарь' },
    { kind: 'weather', label: 'Погода' },
    { kind: 'payday', label: 'День выплат' },
    ...events.map((event) => ({ kind: 'entry', label: event.name, event })),
  ]
  const signals = definitions.map(({ kind, label, event }) => {
    const impact = Order.factorImpact(list, context, kind, event?.id)
    for (const item of impact?.items || []) {
      factors.get(item.id).push({ label, change: item.after - item.before })
    }
    return { kind, ...(event && { event }), change: impact?.change ?? null }
  })
  const end = Order.offset(db.date, -3)
  const periods = Object.fromEntries(
    [1, 7, 30].map((days) => [
      days,
      {
        start: Order.offset(end, 1 - days),
        end,
        categories: Order.categoryVolumes(list, db.date, days).map(
          ({ id, name, count, change }) => ({ id, name, count, change }),
        ),
        rows: Object.fromEntries(
          list.map((row) => [row.id, Order.compare(row, db.date, context, days)]),
        ),
      },
    ]),
  )
  const risks = new Map((outcomes[variant].risks || []).map((risk) => [risk.id, risk]))
  const variants = Object.entries(outcomes).map(([id, outcome]) => ({
    id,
    label: Order.orderVariants[id].label,
    qty: outcome.qty,
    waste: outcome.waste,
    shortage: outcome.shortage,
    sales: outcome.sales,
    profit: outcome.profit,
    revenue: outcome.revenue,
    lostRevenue: outcome.lostRevenue,
    wasteCost: outcome.wasteCost,
    missing: (outcome.risks || []).reduce((sum, risk) => sum + (risk.stockMissing ?? 0), 0),
  }))
  const rows = list.map((row) => {
    const category = Order.categoryOf(row),
      risk = risks.get(row.id)
    const saleDays = Order.salesDays(row)
    const sold = Order.historyWindow(row, db.date, 14).reduce((sum, day) => sum + day.sold, 0)
    const reason = row.trial
      ? row.reason
      : sold / 14 >= 250 / 30
        ? `Высокие продажи на точке за последние 2 недели (${sold} шт.)`
        : 'Демоистория продаж за 30 дней'
    return {
      id: row.id,
      name: row.name,
      category,
      group: row.group,
      categoryName: categoryName(category),
      groupName: groupById(row.group).name,
      qty: row.qty,
      recommended: row.recommended,
      edited: Object.hasOwn(edits, row.id),
      gross: row.gross,
      demand: Order.forecastDemand(row, context),
      saleHours: saleDays * (row.workHours ?? 24),
      shelfHours: row.shelfHours,
      need: Order.forecastDemand(row, context, saleDays),
      stock: row.stock,
      canEditStock: Order.allowsStock(row),
      reason,
      attention: row.attention,
      factors: factors.get(row.id),
      missing: risk?.stockMissing || 0,
      waste: risk ? risk.waste : 0,
    }
  })
  const positions = rows.filter((row) => row.qty > 0)
  const groups = Order.groups
    .filter((group) => rows.some((row) => row.group === group.id))
    .map((group) => {
      const items = positions.filter((row) => row.group === group.id)
      return { id: group.id, name: group.name, positions: items.length, qty: Order.total(items) }
    })
  return {
    overview: {
      periods,
      signals,
      potentialRevenue: Order.potentialRevenue(report, list, context, variant),
      calendar: context.holiday || (context.weekend ? 'Выходной' : 'Будний день'),
      forecast: context.forecast,
      payday: context.horizon?.find((day) => day.payday)?.date,
    },
    variant,
    recommendedVariant: Order.recommendVariant(outcomes).id,
    variants,
    rows,
    groups,
    total: Order.total(positions),
    positions: positions.length,
    editedCount: rows.filter((row) => row.edited).length,
  }
}
const validQuantity = (value) => Number.isInteger(value) && value >= 0 && value <= 9999
function validDate(value) {
  const date = Order.day(value)
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value
}
function orderView() {
  const d = draft()
  let view = d.orderOverview
  if (!view) {
    const context = activeContext(),
      list = rows(context)
    view = orderOverview(
      list,
      context,
      deliveryOutcomes(list, context) || Order.variantOutcomes(report, list, context, d.edits),
      selectedVariantId(),
    )
  } else if (view.overview.potentialRevenue === undefined && d.context && d.snapshot) {
    const potentialRevenue = Order.potentialRevenue(report, d.snapshot, d.context, view.variant)
    view = { ...view, overview: { ...view.overview, potentialRevenue } }
  }
  return {
    ...view,
    point: db.point,
    date: db.date,
    dates: deliveryDates(),
    deliveryTime: Order.deliveryTime,
    confirmed: d.confirmed,
    canConfirm: !d.confirmed && view.total > 0,
    storageError: saveError,
  }
}
function updateDraft(change) {
  const id = currentKey()
  function write() {
    if (id !== currentKey()) return false
    const current = draft()
    if (current.confirmed) return false
    const latest = sharedState(load())
    const stored = latest.drafts[id]
    if (stored?.confirmed || (!saveError && (stored?.version ?? 0) !== (current.version ?? 0))) {
      Object.assign(db, latest)
      refreshOrder()
      render()
      toast('Заявка изменилась в другой вкладке. Проверьте актуальные данные.')
      return false
    }
    if (!saveError) Object.assign(db, { ...latest, drafts: { ...latest.drafts, [id]: current } })
    if (!change(current)) return false
    current.version = (current.version ?? 0) + 1
    save()
    return true
  }
  return navigator.locks?.request(key, write) ?? Promise.resolve(write())
}
function editOrderQuantity(id, value, field, relative = false) {
  return updateDraft((d) => {
    const row = rows().find((item) => item.id === id)
    if (!row || (field === 'stock' && !Order.allowsStock(row))) return false
    const qty = relative ? row.qty + value : value
    if (!validQuantity(qty)) return false
    if (field === 'edits' && qty === row.recommended) delete d.edits[id]
    else d[field][id] = qty
    return true
  })
}
window.SupplyOrder = {
  create() {
    return {
      view: orderView,
      prefix: key,
      selectDate(date) {
        if (!deliveryDates().includes(date)) return false
        db.date = date
        saveNavigation()
        return true
      },
      setVariant(variant) {
        return updateDraft((d) => {
          if (!Object.hasOwn(Order.orderVariants, variant)) return false
          d.variant = variant
          return true
        })
      },
      setQty: (id, qty) => editOrderQuantity(id, qty, 'edits'),
      nudgeQty: (id, delta) => editOrderQuantity(id, delta, 'edits', true),
      setStock: (id, qty) => editOrderQuantity(id, qty, 'stock'),
      resetQty(id) {
        return updateDraft((d) => {
          if (!Object.hasOwn(d.edits, id)) return false
          delete d.edits[id]
          return true
        })
      },
      addFactor({ rule, name, start, end, productId }) {
        if (!Object.hasOwn(Order.eventRules, rule) || typeof name !== 'string') return false
        const title = name.trim()
        if (!title || title.length > 90 || !validDate(start) || !validDate(end) || start > end)
          return false
        const { kind } = Order.eventRules[rule]
        const product =
          productId && kind === 'promo'
            ? Order.catalog(report).find((item) => item.id === productId)
            : null
        if (productId && !product) return false
        const factor = {
          id: crypto.randomUUID(),
          point: db.point,
          kind,
          rule,
          name: title,
          start,
          end,
        }
        if (product) {
          factor.productId = product.id
          factor.productName = product.name
        } else if (kind === 'promo') factor.allProducts = true
        return updateDraft(() => {
          db.events = [...db.events, factor]
          return true
        })
      },
      confirm() {
        return updateDraft((d) => {
          const context = activeContext(),
            list = rows(context)
          if (!Order.total(list)) return false
          const outcomes = Order.variantOutcomes(report, list, context, d.edits)
          d.orderOverview = orderOverview(list, context, outcomes, selectedVariantId())
          d.snapshot = structuredClone(list)
          d.context = structuredClone(context)
          d.outcomes = outcomes
          d.confirmed = true
          return true
        })
      },
    }
  },
}
function collapseOrderDetail() {
  document.querySelector('#lines [data-expand][aria-expanded=true]')?.click()
}
function resetOrderControls() {
  collapseOrderDetail()
  document.querySelector('#clear-filters')?.click()
}
function refreshOrder() {
  window.dispatchEvent(new StorageEvent('storage', { key }))
}
function runAction(act) {
  switch (act) {
    case 'close':
      close()
      break
    case 'role':
      showRole()
      break
    case 'point':
      showPoint()
      break
    case 'catalog':
      showCatalog()
      break
    case 'spoilage-signal':
      showSpoilageSignal()
      break
    case 'spoilage-products':
      showCatalog('spoiled')
      break
    case 'causes':
      if (analyticsReport) {
        const { causes, written, cost } = analyticsReport
        modal(
          'Все причины списаний',
          notice(analyticsReportNote()) +
            facts(
              [...causes]
                .sort((a, b) => b.units - a.units)
                .map((c) => [c.name, num(c.units) + ' шт. · ' + num(c.cost, 2) + ' ₽']),
            ) +
            notice('Итого за период: ' + num(written) + ' шт. на ' + num(cost, 2) + ' ₽.'),
        )
      }
      break
  }
}
document.addEventListener('click', (event) => {
  const skip = event.target.closest('.skip-link')
  if (skip) {
    event.preventDefault()
    document.querySelector(skip.hash).focus()
    return
  }
  if (event.target === dialog) {
    const rect = dialog.getBoundingClientRect()
    if (
      event.clientX < rect.left ||
      event.clientX > rect.right ||
      event.clientY < rect.top ||
      event.clientY > rect.bottom
    )
      close()
    return
  }
  const b = event.target.closest('button, a[data-nav]')
  if (!b || !b.closest('#main, #dialog, .app-header')) return
  const a = b.dataset
  if (a.act) {
    event.preventDefault()
    runAction(a.act)
  } else if (a.nav) {
    event.preventDefault()
    navigate(a.nav)
  } else if (a.salesItem !== undefined)
    showSalesItem(
      Number(a.salesItem),
      a.salesOrigin || (a.spoilage !== undefined ? 'spoilage' : 'catalog'),
    )
  else if (a.periodProduct !== undefined) showPeriodProduct(Number(a.periodProduct))
  else if (a.productSort) sortProductSales(b)
  else if (a.metric) {
    metric = a.metric
    render()
    document.querySelector(`[data-metric="${metric}"]`)?.focus({ preventScroll: true })
  } else if (a.role) {
    db.role = a.role
    saveNavigation()
    close()
    render()
  } else if (a.point) {
    resetOrderControls()
    db.point = a.point
    syncDeliveryDate()
    saveNavigation()
    close()
    refreshOrder()
    render()
  }
})
document.addEventListener('input', (event) => {
  if (event.target.id === 'analytics-query') {
    analyticsQuery = event.target.value
    document.querySelector('#catalog-results').innerHTML = catalogResults()
  }
  if (event.target.id === 'product-sales-query') {
    productQuery = event.target.value
    document.querySelector('#product-sales-results').innerHTML = analyticsReport
      ? productSalesRows()
      : productPeriodSalesRows()
  }
})
document.addEventListener('change', (event) => {
  const el = event.target
  const analyticsControls = el.closest('#analytics-period-controls')
  if (analyticsControls) {
    const start = analyticsControls.querySelector('[name="start"]')
    const end = analyticsControls.querySelector('[name="end"]')
    const error = analyticsControls.querySelector('#analytics-period-error')
    if (
      !start.validity.valid ||
      !end.validity.valid ||
      !validDate(start.value) ||
      !validDate(end.value)
    ) {
      error.textContent = 'Укажите обе даты.'
    } else if (start.value > end.value) {
      error.textContent = 'Дата начала должна быть не позже даты окончания.'
    } else {
      const focused = document.activeElement === el
      selectedAnalyticsPeriod = { start: start.value, end: end.value }
      render()
      if (focused)
        document
          .querySelector(`#analytics-period-controls [name="${el.name}"]`)
          ?.focus({ preventScroll: true })
    }
  }
})
window.addEventListener('storage', (event) => {
  if (event.key !== key || !event.newValue) return
  collapseOrderDetail()
  Object.assign(db, sharedState(load()))
  syncDeliveryDate()
  close()
  render()
})
syncDeliveryDate()
render()
