'use strict'
;(() => {
  const byId = (id) => document.getElementById(id)
  const number = (value, digits = 0) =>
    value.toLocaleString('ru-RU', { maximumFractionDigits: digits })
  const dateFormat = new Intl.DateTimeFormat('ru-RU', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC',
  })
  const formatDate = (iso) => dateFormat.format(Order.day(iso)).replace(/ г\.$/, '')
  const escape = (value) =>
    String(value).replace(
      /[&<>"']/g,
      (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char],
    )
  const paths = {
    user: '<circle cx="12" cy="8" r="3.1"/><path d="M5.5 19c.6-3.4 3-5.3 6.5-5.3s5.9 1.9 6.5 5.3"/>',
    store:
      '<path d="M3 9.5 5 4h14l2 5.5M4.5 12v8h15v-8M3 9.5c0 3.5 4.5 3.5 4.5 0 0 3.5 4.5 3.5 4.5 0 0 3.5 4.5 3.5 4.5 0 0 3.5 4.5 3.5 4.5 0M9 20v-5h6v5"/>',
    calendar:
      '<rect x="3.5" y="5" width="17" height="16" rx="2.5"/><path d="M7.5 3v4m9-4v4m-13 3.5h17"/>',
    'chevron-down': '<path d="m6.5 9.5 5.5 5 5.5-5"/>',
    'chevron-right': '<path d="m9 6 6 6-6 6"/>',
    search: '<circle cx="10.5" cy="10.5" r="6"/><path d="m15 15 5 5"/>',
    plus: '<path d="M12 5v14m-7-7h14"/>',
    minus: '<path d="M5 12h14"/>',
    'arrow-right': '<path d="M4 12h15m-6-6 6 6-6 6"/>',
    close: '<path d="m6 6 12 12M18 6 6 18"/>',
    check: '<path d="m4 12 5 5L20 6"/>',
    download: '<path d="M12 3v12m-4-4 4 4 4-4M4 16v4h16v-4"/>',
  }
  const icon = (name, size = 16) =>
    `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]}</svg>`
  const option = (value, label, selected) =>
    `<option value="${escape(value)}"${selected ? ' selected' : ''}>${escape(label)}</option>`
  const itemCount = (count) =>
    number(count) +
    ' ' +
    { one: 'позиция', few: 'позиции', many: 'позиций', other: 'позиции' }[plural.select(count)]
  const plural = new Intl.PluralRules('ru')
  const overview = window.SupplyOverview.create({ byId, number, escape })
  const store = window.SupplyOrder.create()
  let view = store.view()
  let shop = ''
  const statusFilters = new Set()
  let expanded = null
  let blockedDate = null
  let feedbackTimer

  function showFeedback(text = '', tone = '') {
    clearTimeout(feedbackTimer)
    const feedback = byId('feedback')
    feedback.textContent = text
    feedback.className = 'feedback ' + tone
    feedback.hidden = !text
    if (tone === 'resolved') feedbackTimer = setTimeout(() => showFeedback(), 4200)
  }

  function renderSummary() {
    byId('positions').textContent = itemCount(view.positions)
    overview.render(view)
    byId('review').innerHTML =
      (view.confirmed ? 'Открыть итог' : 'Проверить заявку') + icon('arrow-right')
    byId('all-count').textContent = number(view.rows.length)
    byId('edit-count').textContent = number(view.editedCount)
    const storageNote = byId('storage-error')
    storageNote.hidden = !view.storageError
    storageNote.textContent = view.storageError
      ? 'Сохранение в браузере недоступно. После подтверждения скачайте заявку в CSV.'
      : ''
    if (view.confirmed && !byId('feedback').hidden) {
      showFeedback()
    } else if (blockedDate === view.date && view.canConfirm) {
      blockedDate = null
      showFeedback('Теперь заявку можно подтвердить.', 'resolved')
    } else if (view.total === 0 && byId('feedback').classList.contains('resolved')) {
      showFeedback()
    }
  }

  function quantityControls(row) {
    if (view.confirmed) return `<strong>${number(row.qty)}</strong>`
    const name = escape(row.name)
    return `<div class="stepper">
      <button type="button" data-step="-1" aria-label="Уменьшить количество: ${name}" ${row.qty === 0 ? 'disabled' : ''}>${icon('minus', 12)}</button>
      <input type="number" inputmode="numeric" min="0" max="9999" step="1" required value="${row.qty}" data-qty
        aria-label="К заказу, шт.: ${name}">
      <button type="button" data-step="1" aria-label="Увеличить количество: ${name}" ${row.qty === 9999 ? 'disabled' : ''}>${icon('plus', 12)}</button>
    </div><span class="qty-error critical" id="error-${row.id}" hidden>Введите целое число от 0 до 9 999.</span>`
  }

  function rowHtml(row) {
    return `<tr data-row="${row.id}"><th scope="row" class="product-cell">
      <button type="button" class="product-button" data-expand aria-expanded="false" aria-label="Расчёт позиции: ${escape(row.name)}">
        ${icon('chevron-right', 14)}<span class="product-text"><span class="product-name">${escape(row.name)}</span><span class="product-category">${escape(overview.rowRisk(row))}</span></span>
      </button></th><td class="demand">${number(row.demand, 1)}</td>${overview.baselineCell(view, row)}
      <td class="suggestion">${number(row.recommended)}</td>
      <td class="quantity">${quantityControls(row)}<span class="edited-label" ${row.edited ? '' : 'hidden'}>Вручную</span></td></tr>`
  }

  function renderDetail() {
    byId('row-detail')?.remove()
    const row = view.rows.find((item) => item.id === expanded)
    if (!row) return
    const line = byId('lines').querySelector(`[data-row="${row.id}"]`)
    const product = line.querySelector('[data-expand]')
    product.setAttribute('aria-expanded', 'true')
    product.setAttribute('aria-controls', 'row-detail')
    const estimate = (value) =>
      value === null
        ? 'Нет данных'
        : value > 0 && value < 0.1
          ? '< 0,1 шт.'
          : number(value, 1) + ' шт.'
    const facts = [
      ['Срок годности', row.shelfHours === null ? 'По маркировке' : number(row.shelfHours) + ' ч'],
      ['Спрос по прогнозу', number(row.demand, 1) + ' шт./день'],
      ['Дефицит, прогноз', estimate(row.missing)],
      ['Списание, прогноз', estimate(row.waste)],
    ]
    const stock =
      row.canEditStock && !view.confirmed
        ? `<form class="stock" data-stock-form>
      <label>Годный остаток к поставке, шт.<input class="stock-input" type="number" inputmode="numeric" name="stock" min="0" max="9999" step="1" required value="${row.stock}"></label>
      <button type="submit" class="button">Пересчитать</button></form>`
        : ''
    const factors = row.factors.map(
      (f) => `${escape(f.label)} ${f.change > 0 ? '+' : '−'}${number(Math.abs(f.change))} шт.`,
    )
    const timeLabel = number(row.saleHours) + ' ч' + (row.need === undefined ? '' : ' работы')
    const explanation = `Потребность за ${timeLabel} — ${number(row.need ?? row.gross, 1)} шт.${row.canEditStock ? ' Годный остаток — ' + number(row.stock) + ' шт.' : ''} К поставке рекомендовано ${number(row.recommended)} шт.`
    line.insertAdjacentHTML(
      'afterend',
      `<tr id="row-detail"${line.hidden ? ' hidden' : ''}><td colspan="5" class="detail-cell"><div class="detail-box">
      <h3>Расчёт позиции</h3><p>${explanation}</p><dl class="detail-grid">${facts.map(([key, value]) => `<div><dt>${key}</dt><dd>${escape(value)}</dd></div>`).join('')}</dl>
      <p class="muted">Основание — ${escape(overview.basisReason(row).toLocaleLowerCase('ru'))}.</p>
      <p class="muted">Цех — ${escape(row.groupName)}.</p>
      ${factors.length ? `<p class="factors">Вклад факторов в рекомендацию · ${factors.join(', ')}</p>` : ''}${stock}
      ${row.edited && !view.confirmed ? '<button type="button" class="text-button" data-reset>Вернуть рекомендацию</button>' : ''}
    </div></td></tr>`,
    )
  }

  function filterRows(keepEditing) {
    const query = byId('search').value.trim().toLocaleLowerCase('ru')
    let count = 0
    for (const row of view.rows) {
      const line = byId('lines').querySelector(`[data-row="${row.id}"]`)
      const edited = row.edited || row.id === keepEditing
      const visible =
        row.name.toLocaleLowerCase('ru').includes(query) &&
        (!shop || shop === row.group) &&
        (!statusFilters.size ||
          (statusFilters.has('edits') && edited) ||
          (statusFilters.has('review') && row.attention))
      line.hidden = !visible
      if (row.id === expanded && byId('row-detail')) byId('row-detail').hidden = !visible
      if (visible) count++
    }
    byId('empty').hidden = count > 0
    let emptyTitle = 'Подходящих товаров нет'
    if (statusFilters.size === 1 && statusFilters.has('edits') && !view.editedCount) {
      emptyTitle = 'Ручных изменений пока нет'
    } else if (
      statusFilters.size === 1 &&
      statusFilters.has('review') &&
      !view.rows.some((row) => row.attention)
    ) {
      emptyTitle = 'Позиций для проверки нет'
    }
    byId('empty-title').textContent = emptyTitle
    document
      .querySelectorAll('[data-shop]')
      .forEach((button) =>
        button.setAttribute('aria-pressed', String(shop === button.dataset.shop)),
      )
    document
      .querySelectorAll('[data-filter]')
      .forEach((button) =>
        button.setAttribute('aria-pressed', String(statusFilters.has(button.dataset.filter))),
      )
  }

  function refresh() {
    view = store.view()
    byId('point').textContent = view.point
    byId('status').textContent = view.confirmed ? 'Подтверждена' : 'Черновик'
    byId('date').innerHTML = view.dates
      .map((date) =>
        option(date, formatDate(date) + ' · к ' + view.deliveryTime, date === view.date),
      )
      .join('')
    renderSummary()
    byId('lines').innerHTML = view.rows.map(rowHtml).join('')
    renderDetail()
    filterRows()
  }

  function updateRow(id, preserveInput) {
    view = store.view()
    const row = view.rows.find((item) => item.id === id)
    const line = byId('lines').querySelector(`[data-row="${id}"]`)
    const input = line.querySelector('[data-qty]')
    if (!preserveInput) input.value = row.qty
    input.removeAttribute('aria-invalid')
    input.removeAttribute('aria-describedby')
    line.querySelector('.qty-error').hidden = true
    line.querySelector('.suggestion').textContent = number(row.recommended)
    line.querySelector('.product-category').textContent = overview.rowRisk(row)
    line.querySelector('.edited-label').hidden = !row.edited
    line.querySelector('[data-step="-1"]').disabled = row.qty === 0
    line.querySelector('[data-step="1"]').disabled = row.qty === 9999
    renderSummary()
    if (expanded === id) renderDetail()
    filterRows(preserveInput ? id : null)
  }

  function validInputs() {
    const invalid = byId('lines').querySelector('[data-qty][aria-invalid="true"]')
    if (!invalid) return true
    clearFilters()
    invalid.focus()
    invalid.reportValidity()
    return false
  }

  function clearFilters() {
    shop = ''
    statusFilters.clear()
    byId('search').value = ''
    filterRows()
  }

  const dialogs = window.SupplyDialogs.create({
    dialog: byId('order-dialog'),
    store,
    refresh,
    formatDate,
    formatNumber: number,
    escapeHtml: escape,
    icon,
    onBlocked() {
      blockedDate = view.date
      showFeedback('В заявке 0 шт. Укажите количество хотя бы для одной позиции.', 'critical')
    },
  })
  document.querySelectorAll('[data-icon]').forEach((span) => {
    span.innerHTML = icon(span.dataset.icon)
  })
  byId('review').addEventListener('click', () => {
    if (validInputs()) dialogs.review()
  })
  overview.bindFactors({ store, refresh, validInputs })
  byId('basis-period').addEventListener('change', () => {
    overview.render(view)
    for (const row of view.rows) {
      byId('lines').querySelector(`[data-row="${row.id}"] .to-base`).outerHTML =
        overview.baselineCell(view, row)
    }
  })
  byId('status-filters').addEventListener('click', (event) => {
    const button = event.target.closest('[data-filter]')
    if (!button) return
    const { filter } = button.dataset
    if (!statusFilters.delete(filter)) statusFilters.add(filter)
    filterRows()
  })
  byId('category-totals').addEventListener('click', (event) => {
    const button = event.target.closest('[data-items]')
    if (!button) return
    shop = Order.groups.find((group) => group.category === button.dataset.items).id
    statusFilters.clear()
    byId('search').value = ''
    filterRows()
    byId('items-title').focus({ preventScroll: true })
    byId('items-title').scrollIntoView({ block: 'start' })
  })
  byId('date').addEventListener('change', (event) => {
    if (!validInputs()) {
      event.target.value = view.date
      return
    }
    if (store.selectDate(event.target.value)) {
      blockedDate = null
      expanded = null
      showFeedback()
      clearFilters()
      refresh()
    }
  })
  byId('variants').addEventListener('click', async (event) => {
    const button = event.target.closest('[data-variant]')
    if (button && validInputs() && (await store.setVariant(button.dataset.variant))) {
      refresh()
      byId('variants').querySelector('[aria-pressed="true"]').focus({ preventScroll: true })
    }
  })
  byId('search').addEventListener('input', () => filterRows())
  byId('clear-filters').addEventListener('click', () => {
    clearFilters()
    byId('search').focus()
  })
  document.querySelector('.views').addEventListener('click', (event) => {
    const button = event.target.closest('[data-shop]')
    if (!button) return
    shop = button.dataset.shop
    filterRows()
  })
  const lines = byId('lines')
  lines.addEventListener('input', async (event) => {
    const input = event.target.closest('[data-qty]')
    if (!input) return
    const id = input.closest('[data-row]').dataset.row
    if (!input.validity.valid) {
      input.setAttribute('aria-invalid', 'true')
      input.setAttribute('aria-describedby', 'error-' + id)
      byId('error-' + id).hidden = false
      return
    }
    if (await store.setQty(id, input.valueAsNumber)) updateRow(id, document.activeElement === input)
  })
  lines.addEventListener('change', (event) => {
    if (event.target.matches('[data-qty]') && event.target.validity.valid) filterRows()
  })
  lines.addEventListener('keydown', (event) => {
    if (!event.target.matches('[data-qty]')) return
    if (event.key === 'Escape') updateRow(event.target.closest('[data-row]').dataset.row, false)
    if (event.key === 'Enter' && event.target.reportValidity()) event.target.blur()
  })
  lines.addEventListener('click', async (event) => {
    const button = event.target.closest('button')
    if (!button) return
    const id = button.closest('[data-row]')?.dataset.row
    if (button.hasAttribute('data-expand')) {
      lines.querySelector('[aria-expanded="true"]')?.removeAttribute('aria-controls')
      lines.querySelector('[aria-expanded="true"]')?.setAttribute('aria-expanded', 'false')
      expanded = expanded === id ? null : id
      renderDetail()
    } else if (button.hasAttribute('data-step')) {
      if (await store.nudgeQty(id, Number(button.dataset.step))) updateRow(id, false)
    } else if (button.hasAttribute('data-reset')) {
      const sku = expanded
      if (await store.resetQty(sku)) {
        const product = lines.querySelector(`[data-row="${sku}"] [data-expand]`)
        updateRow(sku, false)
        ;(product.closest('tr').hidden ? byId('search') : product).focus({ preventScroll: true })
      }
    }
  })
  lines.addEventListener('submit', async (event) => {
    if (!event.target.matches('[data-stock-form]')) return
    event.preventDefault()
    const sku = expanded
    if (await store.setStock(sku, event.target.elements.stock.valueAsNumber)) {
      updateRow(sku, false)
      lines.querySelector('[data-stock-form] button')?.focus({ preventScroll: true })
    }
  })
  window.addEventListener('storage', (event) => {
    if (event.key !== null && !event.key.startsWith(store.prefix)) return
    if (byId('order-dialog').open) byId('order-dialog').close()
    refresh()
  })
  refresh()
})()
