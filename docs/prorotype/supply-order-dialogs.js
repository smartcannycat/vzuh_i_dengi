'use strict'

window.SupplyDialogs = (() => {
  function create({
    dialog,
    store,
    refresh,
    formatDate,
    formatNumber,
    escapeHtml,
    icon,
    onBlocked,
  }) {
    const number = formatNumber
    const escape = escapeHtml

    function open(title, subtitle, body, footer) {
      dialog.setAttribute('aria-labelledby', 'supply-dialog-title')
      dialog.innerHTML = `
        <div class="dialog-head">
          <div><h2 id="supply-dialog-title" tabindex="-1">${title}</h2><p class="muted">${subtitle}</p></div>
          <button type="button" class="icon-button" data-dialog-action="close" aria-label="Закрыть">${icon('close', 18)}</button>
        </div>
        <div class="dialog-body">${body}</div>
        <div class="dialog-footer">${footer}</div>`
      if (!dialog.open) dialog.showModal()
      dialog.querySelector('#supply-dialog-title').focus()
    }

    function review() {
      const view = store.view()
      const blocked = !view.confirmed && !view.canConfirm
      if (blocked) onBlocked?.()
      const groups = view.groups.filter((group) => group.positions > 0)
      const shipments = groups
        .map((group) => {
          const items = view.rows.filter((row) => row.group === group.id && row.qty > 0)
          const lines = items
            .map(
              (row) =>
                `<li><span>${escape(row.name)}</span><span>${number(row.qty)} шт.</span></li>`,
            )
            .join('')
          return `<details class="supply-shipment">
          <summary><span>${escape(group.name)}</span><span>${number(group.qty)} шт. ${icon('chevron-down', 14)}</span></summary>
          <ul class="supply-review-lines">${lines}</ul>
        </details>`
        })
        .join('')
      const changes = view.rows
        .filter((row) => row.edited)
        .map(
          (row) => `
        <li><span>${escape(row.name)}</span><span>${number(row.recommended)} → ${number(row.qty)} шт.</span></li>`,
        )
        .join('')
      const variant = view.variants.find((item) => item.id === view.variant)
      const body = `
        <dl class="supply-review-totals">
          <div><dt>К поставке</dt><dd>${number(view.total)} <small>шт.</small></dd></div>
          <div><dt>Позиций</dt><dd>${number(view.positions)}</dd></div>
          <div><dt>Вариант прогноза</dt><dd>${escape(variant.label)}</dd></div>
        </dl>
        ${shipments ? `<section class="supply-review-section"><h3>По отправителям</h3>${shipments}</section>` : ''}
        ${changes ? `<section class="supply-review-section"><h3>Ручные изменения</h3><p class="muted">Рекомендация → к заказу</p><ul class="supply-review-lines">${changes}</ul></section>` : ''}
        ${view.confirmed ? `<p class="supply-delivery-note muted">${view.storageError ? 'Итог доступен только в этой вкладке. Скачайте CSV, чтобы сохранить заявку.' : 'Итог сохранён в этом браузере. Для передачи отправителям скачайте CSV.'}</p>` : ''}`
      const footer = view.confirmed
        ? `<button class="button" data-dialog-action="reopen">Вернуть в работу</button>
           <button class="button primary" data-dialog-action="download">${icon('download')} Скачать CSV</button>`
        : `${blocked ? '<p class="supply-blocked critical" id="supply-blocked">В заявке 0 шт. Укажите количество хотя бы для одной позиции.</p>' : ''}
           <button class="button primary" data-dialog-action="confirm" ${blocked ? 'disabled aria-describedby="supply-blocked"' : ''}>Подтвердить заявку</button>`
      open(
        view.confirmed ? 'Заявка подтверждена' : 'Проверка заявки',
        `${escape(view.point)} · ${escape(formatDate(view.date))} к ${escape(view.deliveryTime)}`,
        body,
        footer,
      )
    }

    function download() {
      const view = store.view()
      if (!view.confirmed) return
      const records = [
        [
          'Получатель',
          'Дата перемещения',
          'Время',
          'Отправитель',
          'Номенклатура',
          'Количество',
          'Ед.',
        ],
      ]
      for (const row of view.rows.filter((item) => item.qty > 0)) {
        records.push([
          view.point,
          view.date,
          view.deliveryTime,
          row.groupName,
          row.name,
          row.qty,
          'шт.',
        ])
      }
      function cell(value) {
        const text = String(value)
        const prefix = /^[=+@\-\t\r]/.test(text) ? "'" : ''
        return '"' + prefix + text.replaceAll('"', '""') + '"'
      }
      const csv = records.map((record) => record.map(cell).join(';')).join('\r\n')
      const url = URL.createObjectURL(new Blob(['\uFEFF', csv], { type: 'text/csv;charset=utf-8' }))
      const link = document.createElement('a')
      link.href = url
      link.download = `Заявка ${view.point} ${view.date}.csv`
      document.body.append(link)
      link.click()
      link.remove()
      setTimeout(() => URL.revokeObjectURL(url), 2000)
    }

    dialog.addEventListener('click', (event) => {
      const action = event.target.closest('[data-dialog-action]')?.dataset.dialogAction
      if (action === 'close') dialog.close()
      if (action === 'download') download()
      if (action === 'confirm') {
        store.confirm()
        refresh()
        review()
      }
      if (action === 'reopen' && store.reopen()) {
        dialog.close()
        refresh()
      }
    })
    return { review }
  }
  return { create }
})()
