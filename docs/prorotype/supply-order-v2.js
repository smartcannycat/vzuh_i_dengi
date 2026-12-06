'use strict'

window.SupplyOverview = {
  create({ byId, number, escape }) {
    const profitStatus = {
      green: 'Лучший результат среди вариантов',
      amber: 'Промежуточный результат',
      red: 'Худший результат среди вариантов',
    }
    const shortDate = new Intl.DateTimeFormat('ru-RU', {
      day: 'numeric',
      month: 'short',
      timeZone: 'UTC',
    })
    const date = (iso) => shortDate.format(Order.day(iso))
    const range = (start, end) => (start === end ? date(start) : date(start) + ' – ' + date(end))
    const money = (value) => (Number.isFinite(value) ? number(value) + ' ₽' : 'Нет данных')
    const signed = (value, digits = 0) => {
      const rounded = Number(value.toFixed(digits))
      return (rounded > 0 ? '+' : rounded < 0 ? '−' : '') + number(Math.abs(rounded), digits)
    }
    const period = (view) => view.overview.periods[byId('basis-period').value]
    const trafficLight = (tone, label) =>
      `<span class="traffic-light traffic-light--${tone}" ${
        label ? `role="img" aria-label="${label}"` : 'aria-hidden="true"'
      }></span>`

    function profitTones(values) {
      const scores = values.map((value) =>
        Number.isFinite(value) ? Math.sign(value) * Math.round(Math.abs(value)) : null,
      )
      const comparable = scores.filter((score) => score !== null)
      const best = Math.max(...comparable)
      const worst = Math.min(...comparable)
      return scores.map((score) => {
        if (score === null || best === worst) return ''
        if (score === best) return 'green'
        return score === worst ? 'red' : 'amber'
      })
    }

    function variants(view) {
      byId('potential').textContent =
        'Потенциальная выручка · ' + money(view.overview.potentialRevenue)
      const tones = profitTones(view.variants.map((item) => item.profit))
      byId('variants').innerHTML = view.variants
        .map((item, index) => {
          const active = item.id === view.variant
          const titleId = 'forecast-' + escape(item.id)
          const tone = tones[index]
          const profitLight = tone ? trafficLight(tone, profitStatus[tone]) : ''
          return `<article class="scenario-card${active ? ' current' : ''}" aria-labelledby="${titleId}">
          <header class="scenario-head">
            <h3 id="${titleId}"><button type="button" class="scenario-choice" data-variant="${escape(item.id)}"
              aria-pressed="${active}" ${view.confirmed ? 'disabled' : ''}>
              <span class="radio-dot" aria-hidden="true"></span>${escape(item.label)}</button></h3>
            ${item.id === view.recommendedVariant ? '<small class="scenario-note">Рекомендуется</small>' : ''}
          </header>
          <dl class="scenario-metrics">
            <div class="scenario-profit"><dt>Валовая прибыль</dt><dd>${money(item.profit)}${profitLight}</dd></div>
            <div><dt>Недополученная выручка</dt><dd>${money(item.lostRevenue)}</dd></div>
            <div><dt>Списания</dt><dd>${money(item.wasteCost)}</dd></div>
          </dl>
        </article>`
        })
        .join('')
    }

    function categories(view) {
      const basis = period(view)
      byId('basis-range').textContent = range(basis.start, basis.end)
      byId('category-basis').textContent =
        'Разница с расчётом по продажам · ' + range(basis.start, basis.end)
      byId('category-total').textContent = number(view.total) + ' шт.'
      byId('category-totals').innerHTML = basis.categories
        .map((item) => {
          const change =
            item.change === null
              ? 'Нет данных'
              : item.change
                ? signed(item.change) + ' шт.'
                : 'Столько же'
          const row = `<span>${escape(item.name)}</span><strong>${number(item.count)} шт.</strong><small>${change}</small>`
          return item.id !== 'drinks'
            ? `<li><button type="button" class="category-total-row" data-items="${escape(item.id)}">${row}</button></li>`
            : `<li class="category-total-row">${row}</li>`
        })
        .join('')
    }

    function signals(view) {
      const { calendar, forecast, payday, signals } = view.overview
      const factorLabels = {
        gathering: 'Мероприятие рядом',
        campaign: 'Рекламная кампания',
        offer: 'Акция',
        social: 'Ролик в соцсетях',
      }
      const descriptions = {
        calendar: ['Календарь', calendar],
        weather: [
          'Погода',
          forecast ? forecast.label + ' · ' + number(forecast.temp) + ' °C' : 'Нет данных',
        ],
        payday: [
          'Выплаты',
          payday === view.date
            ? 'День выплат'
            : payday
              ? 'Ближайшая дата · ' + date(payday)
              : 'Нет данных',
        ],
      }
      byId('signals').innerHTML = signals
        .map((signal) => {
          const event = signal.event
          const [label, title] = event
            ? [
                (!event.demo && factorLabels[event.rule]) ||
                  (event.kind === 'promo' ? 'Продвижение' : 'Событие рядом'),
                event.name,
              ]
            : descriptions[signal.kind]
          const scope = event?.allProducts ? 'Весь ассортимент' : event?.productName
          const context = event
            ? [scope, range(event.start, event.end)].filter(Boolean).join(' · ')
            : ''
          const { change } = signal
          let impact = event && !event.demo ? 'Вне расчёта поставки' : 'Нет оценки'
          if (Number.isFinite(change)) {
            const tone = change > 0 ? 'green' : change < 0 ? 'red' : 'amber'
            const text = change === 0 ? 'Без изменений' : signed(change) + ' шт.'
            impact = text + trafficLight(tone)
          }
          return `<div class="signal-line"><div class="signal-top"><span>${label}</span><span class="signal-impact">${impact}</span></div>
          <strong>${escape(title)}</strong>${context ? `<small>${escape(context)}</small>` : ''}</div>`
        })
        .join('')
    }

    function bindFactors({ store, refresh, validInputs }) {
      const dialog = byId('factor-dialog')
      const form = byId('factor-form')
      const fields = form.elements
      const error = byId('factor-error')
      const examples = {
        gathering: 'Например, городской фестиваль или ярмарка рядом с точкой',
        campaign: 'Например, реклама в городском сообществе',
        offer: 'Например, скидка 20% на сет',
        social: 'Например, популярный Reels с обзором роллов',
      }
      fields.productId.insertAdjacentHTML(
        'beforeend',
        Order.catalog(report)
          .map((item) => `<option value="${escape(item.id)}">${escape(item.name)}</option>`)
          .join(''),
      )

      function syncFields() {
        const isEvent = Order.eventRules[fields.rule.value].kind === 'event'
        fields.productId.disabled = fields.productId.closest('label').hidden = isEvent
        fields.name.placeholder = examples[fields.rule.value]
        fields.end.min = fields.start.value
        error.hidden = true
      }

      byId('add-factor').addEventListener('click', () => {
        if (!validInputs()) return
        form.reset()
        fields.start.value = fields.end.value = store.view().date
        syncFields()
        dialog.showModal()
      })
      byId('cancel-factor').addEventListener('click', () => dialog.close())
      form.addEventListener('change', syncFields)
      form.addEventListener('submit', async (event) => {
        event.preventDefault()
        if (await store.addFactor(Object.fromEntries(new FormData(form)))) {
          dialog.close()
          refresh()
        } else {
          error.textContent = store.view().confirmed
            ? 'Заявка уже подтверждена.'
            : 'Проверьте название, период и товар.'
          error.hidden = false
        }
      })
    }

    function basisReason(row) {
      if (row.reason === 'Высокие продажи') return 'Высокие продажи точки за 30 дней'
      if (row.reason === 'По истории продаж') return 'Продажи точки за 30 дней'
      return row.reason
    }

    function rowRisk(row) {
      const missing = row.missing ?? 0
      const waste = row.waste ?? 0
      if (Math.round(Math.max(missing, waste)) < 1) return ''
      return missing >= waste
        ? 'Дефицит ≈ ' + number(missing) + ' шт.'
        : 'К списанию ≈ ' + number(waste) + ' шт.'
    }

    return {
      bindFactors,
      render(view) {
        variants(view)
        categories(view)
        signals(view)
        byId('add-factor').disabled = view.confirmed
        byId('review-count').textContent = number(view.rows.filter((row) => row.attention).length)
      },
      baselineCell(view, row) {
        const { start, end, rows } = period(view)
        const comparison = rows[row.id]
        const label = start === end ? 'Продажи за день' : 'Средние продажи'
        const title =
          comparison.mean === null
            ? 'Недостаточно данных'
            : label + ' · ' + number(comparison.mean, 2) + ' шт./день'
        return `<td class="to-base" title="${title}">${comparison.change === null ? 'Нет данных' : signed(comparison.change, 2)}</td>`
      },
      rowRisk,
      basisReason,
    }
  },
}
