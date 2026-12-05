'use strict'

const Order = (() => {
  const home = 'Тухачевского, 31'
  const initialDate = '2026-12-09'
  const deliveryTime = '10:00'
  const categoryColor = '#5ec099'
  const categories = [
    { id: 'kitchen', name: 'Основная кухня', color: categoryColor },
    { id: 'rolls', name: 'Роллы', color: categoryColor },
    { id: 'desserts', name: 'Десерты', color: categoryColor },
    { id: 'drinks', name: 'Напитки', color: categoryColor },
  ]
  const groups = [
    {
      id: 'rolls',
      category: 'rolls',
      name: 'Доставка-роллы',
      short: 'Роллы',
      life: '12–24 ч',
      schedule: 'Ежедневно',
      color: categoryColor,
      names: [
        'Филадельфия Классик',
        'Калифорния Классик',
        'Дракон',
        'Ля Кревет',
        'Фудзи',
        'Горячий Краб',
        'Красная Магия Хот',
        'Ролл Горячий шиитаке',
        'Канзас',
      ],
    },
    {
      id: 'kitchen',
      category: 'kitchen',
      name: 'Центральный',
      short: 'Центральный',
      life: '12–24 ч',
      schedule: 'Ежедневно',
      color: categoryColor,
      names: [
        'Сэндвич с курицей',
        'Сэндвич с креветками',
        'Сэндвич с лососем',
        'Сэндвич с ростбифом',
        'Сэндвич ветчина-сыр',
        'Блины с курицей и грибами',
        'Салат Цезарь с курицей',
        'Салат Нисуаз',
        'Суп Том Ям',
        'Куриная грудка с картофельным пюре',
        'Боул с креветкой и киноа',
      ],
    },
    {
      id: 'pastry',
      category: 'desserts',
      name: 'Кондитеры',
      short: 'Кондитеры',
      life: '72 ч',
      schedule: 'Пн, ср, пт · сценарий',
      color: categoryColor,
      names: [
        'Корпусный манго 1шт',
        'Корпусный лимон 1шт',
        'Корпусный банан 1 шт.',
        'Корпусная малина 1шт',
        'Себастьян Сан с вишнёвым соусом',
        'Себастьян Сан с шоколадным соусом',
      ],
    },
    {
      id: 'stock',
      category: 'drinks',
      name: 'Склад',
      short: 'Склад',
      life: 'По маркировке',
      schedule: 'Каждые 14 дней от 2 декабря · сценарий',
      color: categoryColor,
      names: ['Вода Волна Байкала негаз. 0,5 л', 'Вода Волна Байкала газ. 0,5 л'],
    },
  ]
  const day = (iso) => new Date(iso + 'T12:00:00Z')
  function offset(iso, days) {
    const value = day(iso)
    value.setUTCDate(value.getUTCDate() + days)
    return value.toISOString().slice(0, 10)
  }
  function windowDays(id, date) {
    const weekday = day(date).getUTCDay()
    if (id === 'pastry') return [1, 3, 5].includes(weekday) ? (weekday === 5 ? 3 : 2) : 0
    if (id === 'stock')
      return Math.round((day(date) - day('2026-12-02')) / 86400000) % 14 === 0 ? 14 : 0
    return 1
  }
  const holidays = {
    '01-01': 'Новый год',
    '01-07': 'Рождество',
    '02-23': '23 февраля',
    '03-08': '8 марта',
    '05-01': '1 мая',
    '05-09': 'День Победы',
    '06-12': 'День России',
    '11-04': '4 ноября',
  }
  const forecastDays = 14
  const monthlyTemp = [-10, -7, 1, 8, 14, 18, 22, 23, 19, 12, 3, -3]
  const weekdayWeather = ['fine', 'wet', 'neutral', 'wet', 'neutral', 'fine', 'neutral']
  const weekdayTemp = [2, -1, 0, -2, -1, 1, 0]
  function forecastWindow(date, live = {}) {
    return Object.fromEntries(
      Array.from({ length: forecastDays }, (_, i) => {
        const iso = offset(date, i)
        if (live[iso]) return [iso, live[iso]]
        const d = day(iso),
          weekday = d.getUTCDay()
        const temp = monthlyTemp[d.getUTCMonth()] + weekdayTemp[weekday]
        let type = weekdayWeather[weekday]
        if (type === 'wet') type = temp <= 0 ? 'snow' : 'rain'
        const label = { fine: 'Ясно', neutral: 'Облачно', snow: 'Снег', rain: 'Дождь' }[type]
        return [iso, { type, label, temp, source: 'Демопрогноз' }]
      }),
    )
  }
  const paydays = [10, 15, 20]
  const orderVariants = {
    lean: { label: 'Меньше списаний' },
    balanced: { label: 'Баланс' },
    reserve: { label: 'Больше запаса' },
  }
  const orderVariant = (id) =>
    Object.hasOwn(orderVariants, id) ? orderVariants[id] : orderVariants.balanced
  const eventRules = {
    gathering: {
      kind: 'event',
      label: 'Фестиваль, концерт или ярмарка',
      reason: 'В дни мероприятия рядом с точкой может измениться поток гостей.',
    },
    restricted: {
      kind: 'event',
      label: 'Ограничение прохода или проезда',
      reason: 'Покупателям может быть сложнее добраться до точки.',
    },
    other: {
      kind: 'event',
      label: 'Другое событие рядом',
      reason: 'Даты события помогут сопоставить его с продажами точки.',
    },
    social: {
      kind: 'promo',
      label: 'Публикация или сторис о товаре',
      reason: 'Публикация привлекает внимание к выбранному товару.',
    },
    campaign: {
      kind: 'promo',
      label: 'Рекламная кампания товара',
      reason: 'Даты кампании помогут сопоставить продвижение с продажами товара.',
    },
    offer: {
      kind: 'promo',
      label: 'Акция со специальной ценой',
      reason: 'Специальная цена действует на выбранный товар в дни акции.',
    },
  }
  function calendarEntries(db, point, date) {
    const saved = (db.events || []).filter((e) => e.point === point)
    const records = saved.filter((e) => !e.removed)
    const launch = db.trials.find((t) => t.type === 'point' && t.name === point)
    const productId = launch?.method === 'pilot' ? launch.assortment[0] : 'rolls-1'
    const [group, index] = productId.split('-')
    const productName = groups.find((g) => g.id === group).names[index]
    const last = offset(date, forecastDays - 1)
    const monday = offset(date, -((day(date).getUTCDay() + 6) % 7))
    for (let start = monday; start <= last; start = offset(start, 7)) {
      const examples = [
        {
          rule: 'social',
          name: 'Товар недели в соцсетях',
          start,
          end: offset(start, 3),
          productId,
          productName,
        },
        {
          rule: 'gathering',
          name: 'Ярмарка выходного дня',
          start: offset(start, 4),
          end: offset(start, 6),
        },
      ]
      for (const example of examples) {
        const id = 'demo-' + example.rule + '-' + example.start
        if (example.end < date || example.start > last || saved.some((e) => e.id === id)) continue
        const rule = eventRules[example.rule]
        records.push({ ...example, id, point, demo: true, kind: rule.kind })
      }
    }
    return records
  }
  function calendar(date) {
    const weekday = day(date).getUTCDay()
    const weekend = weekday === 0 || weekday === 6
    const holiday = holidays[date.slice(5)] || ''
    return {
      date,
      weekend,
      holiday,
      payday: paydays.includes(Number(date.slice(8))),
      weather: 'neutral',
    }
  }
  const appliesToProduct = (entry, id) =>
    entry.productId ? entry.productId === id : entry.kind === 'event' || entry.allProducts === true
  const demoWeatherUnits = { snow: -1, rain: -0.5, fine: 0.25, neutral: 0 }
  const demoEventUnits = {
    gathering: 0.5,
    restricted: -0.5,
    other: 0.25,
    social: 2,
    campaign: 3,
    offer: 3,
  }
  const factorKey = (e) => JSON.stringify([e.factor, e.factor === 'entry' ? e.entryId : null])
  const estimateKey = (e) => JSON.stringify([e.productId, factorKey(e)])
  function contextFor(
    date,
    point,
    events = [],
    weather = {},
    aiEstimates = [],
    items = [],
    scenario = {},
  ) {
    const batch = (Array.isArray(aiEstimates) ? aiEstimates : []).filter(
      (e) =>
        e?.point === point &&
        e.delivery === date &&
        typeof e.productId === 'string' &&
        Number.isFinite(e.units),
    )
    const itemsForDay =
      typeof items === 'function'
        ? items
        : (_, index) => items.filter((item) => index < windowDays(item.group, date))
    const horizon = Array.from({ length: forecastDays }, (_, i) => {
      const iso = offset(date, i),
        forecast = weather[iso]
      const conditions = { ...calendar(iso), ...(i === 0 ? scenario : {}) }
      const local = events.filter(
        (e) => !e.removed && e.point === point && e.start <= iso && e.end >= iso,
      )
      const estimates = batch.filter((e) => {
        if (e.date !== iso) return false
        if (e.factor === 'calendar') return i !== 0 || !Object.hasOwn(scenario, 'holiday')
        if (e.factor === 'payday') return i !== 0 || !Object.hasOwn(scenario, 'payday')
        if (e.factor === 'weather')
          return !!forecast && e.weather === forecast.type && e.temp === forecast.temp
        return (
          e.factor === 'entry' &&
          local.some(
            (entry) =>
              entry.id === e.entryId &&
              (entry.revision ?? 0) === (e.revision ?? 0) &&
              appliesToProduct(entry, e.productId),
          )
        )
      })
      const unique = new Map(estimates.map((e) => [estimateKey(e), e]))
      const covered = new Set(estimates.map(factorKey))
      for (const item of itemsForDay(iso, i)) {
        const factors = [
          { factor: 'calendar', units: conditions.holiday ? 1 : conditions.weekend ? 0.5 : 0 },
          { factor: 'weather', units: demoWeatherUnits[forecast?.type] ?? 0 },
          { factor: 'payday', units: conditions.payday ? 0.5 : 0 },
          ...local
            .filter((entry) => appliesToProduct(entry, item.id))
            .map((entry) => ({
              factor: 'entry',
              entryId: entry.id,
              revision: entry.revision ?? 0,
              units: demoEventUnits[entry.rule] ?? (entry.kind === 'promo' ? 2 : 0.5),
            })),
        ]
        for (const factor of factors) {
          const estimate = {
            point,
            delivery: date,
            date: iso,
            productId: item.id,
            demo: true,
            ...factor,
          }
          if (factor.factor === 'weather' && forecast) {
            estimate.weather = forecast.type
            estimate.temp = forecast.temp
          }
          if (covered.has(factorKey(factor))) estimate.units = 0
          const key = estimateKey(estimate)
          if (!unique.has(key)) unique.set(key, estimate)
        }
      }
      return {
        ...conditions,
        weather: forecast?.type || 'neutral',
        forecast,
        events: local,
        aiEstimates: [...unique.values()],
      }
    })
    return { ...horizon[0], horizon }
  }
  function recommendation(row, gross) {
    const limit = row.trial && (row.base.samples ?? 0) < 3 ? row.trial.limit : Infinity
    const stock = allowsStock(row) ? row.stock : 0
    return Math.max(0, Math.min(Math.ceil(Number(gross.toFixed(6))) - stock, limit))
  }
  function demandWindow(rate, days, context, id) {
    let demand = rate * days
    const horizon = context.horizon || [context]
    for (let i = 0; i < Math.min(days, horizon.length); i++) {
      const estimates = horizon[i].aiEstimates || []
      const units = estimates.reduce(
        (sum, e) => sum + (e.productId === id && Number.isFinite(e.units) ? e.units : 0),
        0,
      )
      demand += (Math.max(0, rate + units) - rate) * Math.min(1, days - i)
    }
    return demand
  }
  function forecastDemand(row, context, days = 1, variant = row.variant) {
    let rate = row.base.rate
    if (row.demandRates) {
      const samples = row.demandRates
      if (variant === 'lean') rate = Math.min(rate, samples[0])
      if (variant === 'reserve') rate = Math.max(rate, samples.at(-1))
    }
    return demandWindow(rate, days, context, row.id)
  }
  function factorImpact(list, context, kind, entryId) {
    const horizon = context.horizon || [context]
    const matches = (e) =>
      kind === 'all' || (e.factor === kind && (kind !== 'entry' || e.entryId === entryId))
    const estimates = horizon.flatMap((day, i) =>
      (day.aiEstimates || []).filter(
        (e) =>
          matches(e) &&
          Number.isFinite(e.units) &&
          list.some((row) => row.id === e.productId && i < salesDays(row)),
      ),
    )
    if (!estimates.length) return null
    const affected = new Set(estimates.map((e) => e.productId))
    const compared = {
      horizon: horizon.map((day) => ({
        ...day,
        aiEstimates: day.aiEstimates?.filter((e) => !matches(e)),
      })),
    }
    const items = []
    let before = 0,
      after = 0
    for (const row of list) {
      const qty = affected.has(row.id)
        ? recommendation(row, forecastDemand(row, compared, salesDays(row)))
        : row.recommended
      before += qty
      after += row.recommended
      if (qty !== row.recommended)
        items.push({ id: row.id, name: row.name, before: qty, after: row.recommended })
    }
    return {
      before,
      after,
      change: after - before,
      items,
      demo: estimates.some((e) => e.demo === true),
    }
  }
  const shortLife = new Set([
    'Филадельфия Классик',
    'Калифорния Классик',
    'Дракон',
    'Ля Кревет',
    'Сэндвич с лососем',
    'Сэндвич с креветками',
    'Салат Цезарь с курицей',
    'Салат Нисуаз',
  ])
  function shelfHours(item) {
    if (item.shelfHours != null) return item.shelfHours
    if (item.trial?.type === 'product' && Number.isFinite(item.trial.shelfHours))
      return item.trial.shelfHours
    if (item.group === 'pastry') return 72
    if (item.group === 'stock') return null
    if (item.trial?.method === 'pilot' && item.trial.type === 'product')
      return item.trial.shelfHours ?? 12
    return shortLife.has(item.analogName || item.name) ? 12 : 24
  }
  const allowsStock = (item) => (shelfHours(item) ?? Infinity) > 24
  function expirySalesDays(row) {
    const hours = shelfHours(row)
    if (hours === null) return Infinity
    return Math.floor(hours / 24) + Math.min(1, (hours % 24) / (row.workHours ?? 24))
  }
  const salesDays = (row) => Math.min(row.days, expirySalesDays(row))
  function expiresAt(item, date) {
    const hours = shelfHours(item)
    if (hours === null) return null
    const delivery = Date.parse(date + 'T' + deliveryTime + ':00+10:00')
    return new Date(delivery + hours * 3600000)
  }
  function catalog(report) {
    return groups.flatMap((group) =>
      group.names.map((name, i) => {
        const item = report.items.find((row) => row.name === name)
        if (!item) throw new Error('Нет товара в демоданных: ' + name)
        return { ...item, id: group.id + '-' + i, group: group.id, category: group.category }
      }),
    )
  }
  function suggestTrial(items, launch, withoutAnalog = false) {
    const pilot = { method: 'pilot', analog: null, pilotRate: 2, limit: 8 }
    const fromAnalog = { method: 'analog', limit: 8 }
    if (launch.type === 'point') {
      if (launch.format === 'shop' && items.some((item) => item.sold > 0))
        return {
          ...fromAnalog,
          analog: 'home',
          basis:
            'У этой точки тот же формат магазина готовой еды. Для её ассортимента есть демоистория продаж.',
        }
      return {
        ...pilot,
        basis:
          'Для точки такого формата нет истории продаж. Начнём с малой выкладки по выбранному ассортименту.',
      }
    }
    if (withoutAnalog)
      return { ...pilot, basis: 'Для этой новинки выбрана пробная выкладка без аналога.' }
    const words = (name) =>
      name
        .toLowerCase()
        .replaceAll('ё', 'е')
        .match(/[а-яa-z]{3,}/g) || []
    const requested = new Set(words(launch.name))
    const roll = launch.group === 'rolls' && (requested.has('ролл') || requested.has('роллы'))
    const candidates = items
      .filter((i) => i.group === launch.group && i.sold > 0)
      .map((item) => {
        const tokens = words(item.name).filter(
          (w) => !['ролл', 'классик', 'горячий', 'соусом'].includes(w),
        )
        const matches = tokens.filter((w) => requested.has(w))
        const related = roll || requested.has(tokens[0]) || matches.length >= 2
        const hours = shelfHours(item)
        return {
          item,
          matches,
          related,
          distance:
            hours != null && launch.shelfHours != null
              ? Math.abs(hours - launch.shelfHours)
              : Infinity,
        }
      })
      .filter((c) => c.related)
      .sort((a, b) => b.matches.length - a.matches.length || a.distance - b.distance)
    const best = candidates[0]
    if (!best)
      return {
        ...pilot,
        basis:
          'В выбранной категории не нашли похожего товара с продажами. Начнём с малой выкладки, чтобы проверить спрос.',
      }
    const match = best.matches.length
      ? 'В названиях есть ' + best.matches.map((word) => '«' + word + '»').join(', ') + '.'
      : 'Оба блюда — роллы.'
    const life =
      best.distance === 0 ? ' У обоих товаров срок годности ' + launch.shelfHours + ' ч.' : ''
    return { ...fromAnalog, analog: best.item.id, basis: match + life }
  }
  function trialBase(item, trial, date) {
    const prior = (trial.observations?.[item.id] || []).filter(
      (o) => o.date < offset(date, -2) && !o.soldOut,
    )
    const startingRate = trial.method === 'pilot' ? trial.pilotRate : item.sold / 30
    const rate = prior.length
      ? prior.reduce((sum, o) => sum + o.sold, 0) / prior.length
      : startingRate
    return { rate, samples: prior.length, startingRate }
  }
  const demandBase = (item, date) =>
    item.trial ? trialBase(item, item.trial, date) : { rate: item.sold / 30 }
  function pointItems(report, db, point, date) {
    const all = catalog(report)
    const pointTrial = db.trials.find((t) => t.type === 'point' && t.name === point)
    if (pointTrial && date < pointTrial.start) return []
    const pointItems =
      pointTrial?.method === 'pilot' ? all.filter((i) => pointTrial.assortment.includes(i.id)) : all
    const items = pointItems.map((item) =>
      pointTrial?.method === 'pilot'
        ? {
            id: item.id,
            name: item.name,
            group: item.group,
            category: item.category,
            trial: pointTrial,
          }
        : { ...item, trial: pointTrial },
    )
    for (const trial of db.trials.filter(
      (t) => t.type === 'product' && t.point === point && t.start <= date,
    )) {
      if (trial.method === 'pilot') {
        items.unshift({
          name: trial.name,
          id: trial.id,
          group: trial.group,
          category: trial.category,
          trial,
        })
        continue
      }
      const analog = all.find((item) => item.id === trial.analog)
      if (analog)
        items.unshift({ ...analog, name: trial.name, id: trial.id, trial, analogName: analog.name })
    }
    return items
  }
  function deliveryItems(report, db, point, date) {
    return pointItems(report, db, point, date).filter((item) => windowDays(item.group, date))
  }
  function pointSalesForecast(report, db, point, date, events, weather) {
    const dailyItems = new Map()
    const context = contextFor(date, point, events, weather, report.aiEstimates, (iso) => {
      const items = pointItems(report, db, point, iso)
      dailyItems.set(iso, items)
      return items
    })
    return context.horizon.slice(0, 7).map((day) => {
      const items = dailyItems.get(day.date)
      const sold = items.length
        ? items.reduce(
            (sum, item) => sum + forecastDemand({ ...item, base: demandBase(item, date) }, day),
            0,
          )
        : null
      return { date: day.date, sold }
    })
  }
  function deliveryContext(report, db, point, date, events, weather, scenario) {
    return contextFor(
      date,
      point,
      events,
      weather,
      report.aiEstimates,
      deliveryItems(report, db, point, date),
      scenario,
    )
  }
  function rows(report, db, point, date, draft) {
    const context = draft.context || contextFor(date, point, db.events, {}, report.aiEstimates)
    return deliveryItems(report, db, point, date).map((item) => {
      const life = shelfHours(item)
      const days = Math.min(
        windowDays(item.group, date),
        life === null ? Infinity : Math.ceil(life / 24),
      )
      const base = demandBase(item, date)
      const stock = allowsStock(item) ? (draft.stock?.[item.id] ?? 0) : 0
      const row = {
        ...item,
        base,
        stock,
        days,
        variant: draft.variant,
        ...(draft.workHours && { workHours: draft.workHours }),
      }
      row.demandRates = fitDemandRates(row, date)
      const gross = Math.ceil(Number(forecastDemand(row, context, salesDays(row)).toFixed(6)))
      const recommended = recommendation(row, gross)
      const qty = draft.edits?.[item.id] ?? recommended
      const attention = !!item.trial && base.samples < 3
      const reason = item.trial
        ? base.samples >= 3
          ? 'По своим продажам'
          : 'Пробная партия'
        : stock
          ? 'Учтён остаток'
          : item.sold >= 250
            ? 'Высокие продажи'
            : 'По истории продаж'
      return { ...row, gross, recommended, qty, attention, reason, shelfHours: life }
    })
  }
  const demoEnd = '2026-12-06'
  const demoStart = offset(demoEnd, -29)
  const daysBetween = (start, end) => (day(end) - day(start)) / 86400000 + 1
  function periodSalesReport(report, start, end) {
    const first = start > demoStart ? start : demoStart
    const last = end < demoEnd ? end : demoEnd
    if (first > last) return null
    const coveredDays = daysBetween(first, last)
    const share = coveredDays / daysBetween(demoStart, demoEnd)
    const weights = new Map()
    const firstIndex = daysBetween(demoStart, first) - 1
    let units = 0,
      periodUnits = 0
    for (const group of groups) {
      for (const [index, name] of group.names.entries()) {
        const history = demoSales[group.id + '-' + index]
        const total = history.reduce((sum, sold) => sum + sold, 0)
        const selected = history
          .slice(firstIndex, firstIndex + coveredDays)
          .reduce((sum, sold) => sum + sold, 0)
        if (total > 0) weights.set(name, selected / total)
        units += total
        periodUnits += selected
      }
    }
    const pointWeight = periodUnits / units
    const scale = (record, fields, weight) =>
      Object.fromEntries(
        fields
          .filter((key) => Number.isFinite(record[key]))
          .map((key) => [key, record[key] * weight]),
      )
    const items = report.items.map((item) => ({
      ...item,
      ...scale(
        item,
        ['sold', 'revenue', 'discount', 'costOfSales'],
        weights.get(item.name) ?? pointWeight,
      ),
      ...scale(item, ['written', 'spoiled'], share),
    }))
    const total = (key) =>
      report[key] * pointWeight +
      items.reduce(
        (sum, item, index) =>
          sum + (item[key] ?? 0) - (report.items[index][key] ?? 0) * pointWeight,
        0,
      )
    const revenue = total('revenue'),
      discount = total('discount'),
      receipts = report.receipts * pointWeight
    return {
      ...scale(report, ['written', 'cost'], share),
      revenue,
      discount,
      receipts,
      averageCheck: share === 1 ? report.averageCheck : receipts > 0 ? revenue / receipts : null,
      coveredDays,
      causes: report.causes.map((cause) => ({
        ...cause,
        ...scale(cause, ['units', 'cost'], share),
      })),
      items,
    }
  }
  const demoSales = {
    'rolls-0': [
      12, 13, 7, 9, 8, 10, 10, 14, 12, 8, 8, 10, 9, 12, 13, 14, 7, 9, 9, 11, 11, 15, 13, 9, 9, 8,
      10, 10, 14, 11,
    ],
    'rolls-1': [
      13, 13, 7, 9, 9, 10, 11, 15, 12, 8, 8, 8, 9, 10, 14, 11, 8, 7, 9, 9, 11, 12, 13, 7, 9, 8, 10,
      10, 15, 12,
    ],
    'rolls-2': [
      4, 4, 3, 2, 3, 3, 4, 4, 4, 2, 3, 3, 3, 3, 5, 4, 3, 3, 3, 3, 4, 4, 4, 2, 2, 3, 3, 4, 4, 4,
    ],
    'rolls-3': [
      8, 7, 5, 5, 6, 5, 7, 8, 6, 4, 4, 5, 5, 6, 7, 7, 4, 5, 5, 6, 6, 8, 7, 5, 4, 5, 5, 7, 7, 8,
    ],
    'rolls-4': [
      4, 4, 2, 3, 3, 3, 4, 5, 4, 3, 3, 3, 3, 4, 5, 5, 3, 3, 3, 3, 4, 4, 4, 2, 3, 3, 3, 4, 5, 4,
    ],
    'rolls-5': [
      7, 7, 4, 5, 4, 4, 6, 6, 6, 3, 4, 4, 5, 5, 7, 6, 4, 4, 5, 4, 6, 6, 7, 4, 5, 4, 5, 5, 7, 6,
    ],
    'rolls-6': [
      5, 4, 3, 3, 4, 3, 5, 5, 5, 3, 4, 3, 4, 4, 6, 5, 3, 3, 3, 4, 4, 5, 4, 3, 3, 4, 3, 4, 5, 5,
    ],
    'rolls-7': [
      7, 6, 3, 4, 4, 5, 5, 7, 6, 4, 4, 5, 4, 6, 6, 7, 4, 4, 4, 5, 5, 7, 6, 4, 4, 5, 5, 5, 7, 5,
    ],
    'rolls-8': [
      5, 5, 3, 3, 3, 4, 4, 6, 4, 3, 3, 4, 4, 4, 5, 4, 3, 3, 3, 3, 4, 5, 5, 3, 3, 3, 4, 4, 5, 4,
    ],
    'kitchen-0': [
      7, 7, 10, 11, 9, 11, 9, 8, 7, 12, 10, 11, 10, 10, 7, 8, 11, 12, 10, 11, 9, 8, 7, 12, 11, 9,
      10, 9, 8, 6,
    ],
    'kitchen-1': [
      7, 7, 10, 11, 10, 11, 9, 8, 7, 12, 10, 9, 10, 8, 7, 6, 11, 10, 11, 9, 10, 7, 7, 10, 11, 10,
      11, 9, 8, 7,
    ],
    'kitchen-2': [
      7, 6, 10, 9, 10, 8, 9, 6, 7, 9, 10, 9, 10, 8, 7, 6, 11, 9, 10, 9, 10, 7, 5, 10, 9, 10, 8, 9,
      6, 7,
    ],
    'kitchen-3': [
      7, 6, 10, 9, 10, 9, 9, 6, 5, 10, 8, 9, 8, 9, 6, 6, 9, 10, 8, 9, 8, 7, 6, 10, 9, 10, 9, 9, 6,
      7,
    ],
    'kitchen-4': [
      4, 4, 5, 6, 5, 6, 5, 4, 4, 6, 5, 6, 5, 6, 4, 4, 6, 6, 5, 5, 5, 3, 4, 5, 6, 5, 6, 5, 4, 3,
    ],
    'kitchen-5': [
      2, 2, 2, 3, 2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 2, 1,
    ],
    'kitchen-6': [
      8, 6, 11, 10, 11, 10, 10, 7, 8, 10, 12, 10, 11, 9, 8, 7, 10, 11, 9, 10, 8, 8, 6, 11, 10, 11,
      9, 10, 7, 7,
    ],
    'kitchen-7': [
      2, 2, 3, 3, 2, 3, 2, 2, 2, 3, 3, 3, 2, 3, 2, 2, 3, 3, 3, 3, 2, 2, 2, 3, 3, 3, 3, 2, 2, 2,
    ],
    'kitchen-8': [
      4, 4, 6, 6, 6, 6, 5, 5, 4, 7, 6, 6, 6, 5, 4, 3, 6, 5, 6, 5, 6, 4, 4, 6, 6, 5, 6, 5, 4, 4,
    ],
    'kitchen-9': [
      5, 4, 8, 7, 7, 7, 7, 5, 5, 7, 8, 7, 8, 6, 6, 5, 8, 7, 8, 7, 7, 5, 5, 8, 7, 7, 6, 7, 5, 5,
    ],
    'kitchen-10': [
      1, 1, 2, 2, 2, 2, 2, 1, 1, 2, 2, 2, 2, 2, 1, 1, 2, 2, 2, 2, 2, 1, 1, 2, 2, 2, 2, 2, 1, 1,
    ],
    'pastry-0': [
      5, 6, 3, 4, 3, 4, 5, 6, 5, 3, 3, 4, 4, 5, 6, 6, 3, 4, 4, 5, 5, 7, 6, 4, 4, 3, 4, 4, 6, 5,
    ],
    'pastry-1': [
      2, 2, 1, 1, 1, 2, 2, 2, 2, 1, 1, 1, 1, 2, 2, 2, 1, 1, 1, 1, 2, 2, 2, 1, 1, 1, 2, 2, 2, 2,
    ],
    'pastry-2': [
      4, 4, 2, 2, 3, 3, 3, 4, 4, 2, 3, 2, 3, 3, 4, 4, 2, 2, 3, 3, 4, 4, 3, 2, 2, 3, 3, 3, 4, 4,
    ],
    'pastry-3': [
      9, 8, 5, 5, 6, 6, 8, 8, 7, 4, 4, 5, 5, 7, 8, 8, 4, 5, 5, 6, 6, 9, 8, 5, 5, 6, 6, 7, 8, 9,
    ],
    'pastry-4': [
      1, 1, 0, 0, 0, 1, 1, 1, 1, 0, 0, 1, 1, 1, 1, 1, 0, 1, 0, 0, 1, 1, 1, 0, 0, 0, 1, 1, 1, 1,
    ],
    'pastry-5': [
      2, 3, 1, 2, 2, 2, 2, 2, 2, 1, 2, 1, 2, 2, 3, 2, 1, 1, 2, 2, 2, 2, 3, 1, 2, 2, 2, 2, 3, 2,
    ],
    'stock-0': [
      0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 1, 1, 1, 1,
    ],
    'stock-1': [
      0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 1, 0, 1, 0, 1, 0,
    ],
  }
  function historyWindow(row, delivery, days) {
    const end = offset(delivery, -3)
    const start = offset(end, 1 - days)
    if (row.trial)
      return (row.trial.observations?.[row.id] || []).filter(
        (o) => o.date >= start && o.date <= end && !o.soldOut,
      )
    const sales = demoSales[row.id]
    const first = (day(start) - day(demoStart)) / 86400000
    return Array.from({ length: days }, (_, i) => {
      const index = first + i
      const sold = sales[index] ?? sales[((index % 28) + 28) % 28]
      return { date: offset(start, i), sold }
    })
  }
  function sameWeekdayDemand(row, delivery) {
    const weekday = day(delivery).getUTCDay()
    const history = historyWindow(row, delivery, 30).filter(
      (o) => day(o.date).getUTCDay() === weekday,
    )
    return history.length ? history.reduce((sum, o) => sum + o.sold, 0) / history.length : null
  }
  function fitDemandRates(row, date) {
    const rate = row.base.rate
    if (!rate) return [0]
    let history = historyWindow(row, date, 30).sort((a, b) => a.date.localeCompare(b.date))
    if (history.length < 3 && row.trial && row.trial.method !== 'pilot' && row.base.samples < 3) {
      const id = row.trial.type === 'product' ? row.trial.analog : row.id
      history = historyWindow({ ...row, id, trial: null }, date, 30)
    }
    const weekday = day(date).getUTCDay(),
      windows = []
    for (let i = 0; i + row.days <= history.length; i++) {
      const start = history[i].date,
        last = history[i + row.days - 1].date
      if (offset(start, row.days - 1) !== last) continue
      const distance = Math.abs(day(start).getUTCDay() - weekday)
      const sum = history.slice(i, i + row.days).reduce((n, o) => n + o.sold, 0)
      windows.push({ rate: sum / row.days, distance: Math.min(distance, 7 - distance), start })
    }
    windows.sort((a, b) => a.distance - b.distance || b.start.localeCompare(a.start))
    let samples = windows.slice(0, 12).map((w) => w.rate)
    if (samples.length < 3) {
      const spread = Math.sqrt(rate / row.days)
      samples = [Math.max(0, rate - spread), rate, rate + spread]
    }
    const mean = samples.reduce((n, x) => n + x, 0) / samples.length
    return mean ? samples.map((x) => (rate * x) / mean).sort((a, b) => a - b) : [rate]
  }
  function forecastPrice(row, items) {
    const group = items.filter((i) => i.group === row.group)
    const priced = row.sold > 0 ? row : group.find((i) => i.id === row.id && i.sold > 0)
    const priceItems = priced ? [priced] : group
    const pricedUnits = priceItems.reduce((n, i) => n + i.sold, 0)
    return pricedUnits ? priceItems.reduce((n, i) => n + i.revenue, 0) / pricedUnits : null
  }
  function potentialRevenue(report, list, context, variant) {
    const items = catalog(report)
    let total = 0
    for (const row of list) {
      const demand = forecastDemand(row, context, row.days, variant)
      if (!Number.isFinite(demand)) return null
      if (demand <= 0) continue
      const price = forecastPrice(row, items)
      if (!Number.isFinite(price)) return null
      total += demand * price
    }
    return total
  }
  function forecastUnitCost(report, row) {
    const causeCode = { pastry: '20 ', stock: '06 ' }[row.group] || '01 '
    const cause = report.causes.find((c) => c.name.startsWith(causeCode))
    return cause?.units > 0 && Number.isFinite(cause.cost) ? cause.cost / cause.units : null
  }
  function salesFinancials(report) {
    const groupsByName = new Map(
      groups.flatMap((group) => group.names.map((name) => [name, group.id])),
    )
    const items = report.items.map((item) => {
      const group = groupsByName.get(item.name)
      const actualCost = Number.isFinite(item.costOfSales) ? item.costOfSales : null
      const unitCost =
        actualCost === null && item.sold > 0 && group ? forecastUnitCost(report, { group }) : null
      const cost = actualCost ?? (unitCost === null ? null : unitCost * item.sold)
      return {
        ...item,
        profit: cost === null ? null : item.revenue - cost,
        estimated: unitCost !== null,
      }
    })
    const sold = items.filter((item) => item.sold !== 0 || item.revenue !== 0)
    const covered = sold.filter((item) => Number.isFinite(item.profit))
    const profit = covered.length ? covered.reduce((sum, item) => sum + item.profit, 0) : null
    return {
      items,
      profit,
      covered: covered.length,
      total: sold.length,
      estimated: covered.some((item) => item.estimated),
    }
  }
  function factorValueChanges(report, list, items) {
    const products = catalog(report),
      rows = new Map(list.map((row) => [row.id, row]))
    return items
      .map((item) => {
        const price = forecastPrice(rows.get(item.id), products)
        return { ...item, value: price === null ? null : (item.after - item.before) * price }
      })
      .sort(
        (a, b) =>
          (b.value === null ? -1 : Math.abs(b.value)) - (a.value === null ? -1 : Math.abs(a.value)),
      )
  }
  function variantLostRevenue(report, list, risks) {
    const items = catalog(report),
      rows = new Map(list.map((row) => [row.id, row]))
    let lostRevenue = 0
    for (const risk of risks) {
      if (!(risk.missing > 0)) continue
      const row = rows.get(risk.id),
        price = row ? forecastPrice(row, items) : null
      if (price === null) return null
      lostRevenue += risk.missing * price
    }
    return lostRevenue
  }
  function variantWasteCost(report, list, { waste, risks }) {
    if (waste === 0) return 0
    if (!Number.isFinite(waste) || !risks) return null
    const rows = new Map(list.map((row) => [row.id, row]))
    let units = 0,
      cost = 0
    for (const risk of risks) {
      if (!Number.isFinite(risk.waste)) return null
      if (risk.waste === 0) continue
      const row = rows.get(risk.id),
        unitCost = row ? forecastUnitCost(report, row) : null
      if (unitCost === null) return null
      units += risk.waste
      cost += risk.waste * unitCost
    }
    return Math.abs(waste - units) < 1e-6 ? cost : null
  }
  function demandSamples(row, context, expiryDays) {
    return row.demandRates.map((rate) => ({
      demand: demandWindow(rate, row.days, context, row.id),
      untilExpiry: demandWindow(rate, expiryDays, context, row.id),
    }))
  }
  function quantityOutcome(samples, available) {
    let sales = 0,
      waste = 0,
      missing = 0,
      stockMissing = 0,
      shortageCases = 0,
      stockShortageCases = 0,
      wasteCases = 0
    for (const { demand, untilExpiry } of samples) {
      const sellableDemand = Math.min(demand, untilExpiry)
      const sold = Math.min(available, sellableDemand)
      const remaining = Math.max(0, available - untilExpiry)
      sales += sold / samples.length
      waste += remaining / samples.length
      if (remaining > 1e-6) wasteCases++
      if (sellableDemand > sold + 1e-6) {
        stockShortageCases++
        stockMissing += (sellableDemand - sold) / samples.length
      }
      if (demand > sold + 1e-6) {
        shortageCases++
        missing += (demand - sold) / samples.length
      }
    }
    return { sales, waste, missing, stockMissing, shortageCases, stockShortageCases, wasteCases }
  }
  function variantOutcomes(report, list, context, edits = {}) {
    const outcomes = Object.fromEntries(
      Object.keys(orderVariants).map((id) => [
        id,
        {
          qty: 0,
          shortage: 0,
          waste: 0,
          wasteCost: 0,
          sales: 0,
          revenue: 0,
          profit: 0,
          lostRevenue: 0,
          risks: [],
        },
      ]),
    )
    const items = catalog(report)
    for (const row of list) {
      const price = forecastPrice(row, items)
      const unitCost = forecastUnitCost(report, row)
      const hours = shelfHours(row)
      const expiryDays = hours === null ? row.days : expirySalesDays(row)
      const saleDays = salesDays(row)
      const samples = demandSamples(row, context, expiryDays)
      for (const [id, result] of Object.entries(outcomes)) {
        const qty = edits[row.id] ?? recommendation(row, forecastDemand(row, context, saleDays, id))
        const available = qty + (allowsStock(row) ? row.stock : 0)
        result.qty += qty
        const {
          sales,
          waste,
          missing,
          stockMissing,
          shortageCases,
          stockShortageCases,
          wasteCases,
        } = quantityOutcome(samples, available)
        result.shortage += shortageCases / samples.length
        if (shortageCases || waste > 1e-6 || hours === null) {
          result.risks.push({
            id: row.id,
            name: row.name,
            missing,
            stockMissing,
            stockShortageCases,
            shortageCases,
            samples: samples.length,
            waste: hours === null ? null : waste,
            wasteCases: hours === null ? null : wasteCases,
          })
        }
        result.sales += sales
        if (hours === null) result.waste = null
        if (result.waste !== null) result.waste += waste
        if (hours === null || (unitCost === null && waste > 0)) result.wasteCost = null
        if (result.wasteCost !== null) result.wasteCost += waste * unitCost
        if (price === null && sales > 0) result.revenue = null
        if (result.revenue !== null) result.revenue += sales * price
        if (price === null && missing > 0) result.lostRevenue = null
        if (result.lostRevenue !== null) result.lostRevenue += missing * price
        if (
          result.waste === null ||
          result.revenue === null ||
          (unitCost === null && sales + waste > 0)
        )
          result.profit = null
        if (result.profit !== null) result.profit += sales * price - (sales + waste) * unitCost
      }
    }
    return outcomes
  }
  function recommendVariant(outcomes) {
    const ids = ['balanced', 'lean', 'reserve']
    const hasProfit = ids.every((id) => Number.isFinite(outcomes[id].profit))
    const hasWaste = ids.every((id) => Number.isFinite(outcomes[id].waste))
    const criteria = [hasProfit ? 'profit' : hasWaste ? 'loss' : 'sales']
    if (hasWaste) criteria.push('waste')
    criteria.push('shortage', 'qty')
    function score(id, criterion) {
      const v = outcomes[id]
      if (criterion === 'profit') return -Math.round(v.profit)
      if (criterion === 'loss') return Math.round((v.waste - v.sales) * 10)
      if (criterion === 'sales') return -Math.round(v.sales * 10)
      return Math.round(v[criterion] * 10)
    }
    ids.sort((a, b) => {
      for (const metric of criteria) {
        const diff = score(a, metric) - score(b, metric)
        if (diff) return diff
      }
      return 0
    })
    const [id, alternative] = ids
    const criterion =
      criteria.find((metric) => score(id, metric) !== score(alternative, metric)) || 'tie'
    return { id, alternative, criterion, hasProfit }
  }
  function compare(row, delivery, context, days) {
    const history = historyWindow(row, delivery, days)
    const demand = forecastDemand(row, context)
    const mean = history.length === days ? history.reduce((s, o) => s + o.sold, 0) / days : null
    const change = mean === null ? null : demand - mean
    return { demand, mean, change, count: history.length }
  }
  const categoryOf = (row) => row.category || groups.find((g) => g.id === row.group)?.category
  function categoryVolumes(list, delivery, period) {
    return categories
      .map((category) => {
        const items = list.filter((row) => categoryOf(row) === category.id)
        const count = total(items)
        let baseline = null
        if (delivery && period) {
          const means = items.map((row) => {
            const history = historyWindow(row, delivery, period)
            return history.length === period
              ? history.reduce((s, o) => s + o.sold, 0) / period
              : null
          })
          if (means.every((n) => n !== null))
            baseline = items.reduce(
              (s, row, i) => s + recommendation(row, means[i] * salesDays(row)),
              0,
            )
        }
        return {
          ...category,
          positions: items.length,
          count,
          baseline,
          change: baseline === null ? null : count - baseline,
        }
      })
      .filter((category) => category.positions)
  }
  const total = (list) => list.reduce((sum, r) => sum + r.qty, 0)
  function eventOrderPreview(report, db, date, draft, weather, entry) {
    const events = db.events || []
    const previous = events.find((e) => e.id === entry.id)
    const updated = [...events.filter((e) => e.id !== entry.id), entry]
    const context = (records) => deliveryContext(report, db, entry.point, date, records, weather)
    const proposed = context(updated)
    const before = rows(report, db, entry.point, date, { ...draft, context: context(events) })
    const after = rows(report, db, entry.point, date, { ...draft, context: proposed })
    const effect = factorImpact(after, proposed, 'entry', entry.id)
    const oldRows = new Map(before.map((row) => [row.id, row]))
    const items = []
    for (const row of after) {
      const last = offset(date, row.days - 1)
      const applies = (e) => e && e.start <= last && e.end >= date && appliesToProduct(e, row.id)
      if (!applies(entry) && !applies(previous)) continue
      const old = oldRows.get(row.id)
      items.push({
        name: row.name,
        from: old.qty,
        to: row.qty,
        wasRecommended: old.recommended,
        recommended: row.recommended,
        manual: Object.hasOwn(draft.edits || {}, row.id),
      })
    }
    return { from: total(before), to: total(after), items, events: updated, effect }
  }
  return {
    home,
    initialDate,
    deliveryTime,
    groups,
    categories,
    categoryOf,
    categoryVolumes,
    day,
    offset,
    calendar,
    calendarEntries,
    forecastDays,
    forecastWindow,
    contextFor,
    deliveryContext,
    factorImpact,
    factorValueChanges,
    appliesToProduct,
    orderVariants,
    orderVariant,
    forecastDemand,
    pointSalesForecast,
    salesFinancials,
    potentialRevenue,
    variantOutcomes,
    variantLostRevenue,
    variantWasteCost,
    recommendVariant,
    eventRules,
    eventOrderPreview,
    recommendation,
    demandWindow,
    shelfHours,
    expiresAt,
    allowsStock,
    salesDays,
    windowDays,
    catalog,
    suggestTrial,
    rows,
    total,
    trialBase,
    historyWindow,
    sameWeekdayDemand,
    compare,
    demoStart,
    demoEnd,
    daysBetween,
    periodSalesReport,
  }
})()
if (typeof module !== 'undefined') module.exports = Order
