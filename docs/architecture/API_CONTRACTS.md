# API статистики и аналитики филиала · v1

Все пять операций аналитики доступны через API менеджера. Клиентские типы и HTTP-адаптер находятся в `frontend/src/analytics/`. Схемы аналитики входят в [спецификацию OpenAPI](../../backend/api/manager-v1.json). [Контракт менеджера](MANAGER_API.md) описывает операции заказа и сессии, а [сверка после продаж](POST_SALES_RECONCILIATION.md) — загрузку фактов.

## Запрос периода

Префикс `/api/v1/branches/{branch_id}/analytics`. Используется существующая сессия Django. Каждый GET проверяет право пользователя читать указанный филиал. Список доступных филиалов возвращает `GET /api/v1/session`. Филиал и SKU кодируются как отдельные сегменты пути, параметры строки запроса — через URLSearchParams.

| GET | Параметры | Тип успешного ответа |
| --- | --- | --- |
| `/overview` | `from`, `to` | `AnalyticsOverview` |
| `/products` | `from`, `to` | `AnalyticsProducts` |
| `/products/{sku}` | `from`, `to` | `AnalyticsProductDetail` |
| `/products/{sku}/deliveries` | `from`, `to`, `cursor` | `AnalyticsProductDeliveries` |
| `/recommendations` | `from`, `to`, `scope`, `cursor` | `AnalyticsRecommendations` |

- Границы включительны. Обе передаются как `YYYY-MM-DD` с `2020-01-01` по `2099-12-31` либо обе опускаются. Один день допустим. Даты относятся к часовому поясу филиала.
- По умолчанию конец периода — последняя местная дата фактического наблюдения продаж, списаний, наличия, отгрузки или приёмки филиала в поддерживаемом диапазоне. При отсутствии таких наблюдений используется текущая местная дата. Период включает эту дату и шесть предыдущих, начиная не раньше `2020-01-01`. Все маршруты используют одно правило. Первая открытая ручка возвращает разрешённый период, клиент передаёт его явно до следующей смены периода или филиала.
- Каждая вкладка загружается при первом открытии периода. Карточка SKU и история поставок загружаются при открытии соответствующего раздела. Поиск, сортировка, переходы между диалогами и переключение рейтинга товаров используют уже загруженные данные. Смена выборки рекомендаций загружает её первую страницу.
- Один курсор привязан к маршруту, филиалу, явному периоду, снимку выборки и позиции в нём. Для истории поставок он привязан также к SKU, для рекомендаций — к `scope`. Продолжение передаёт те же параметры и курсор. Страница содержит от 1 до 100 строк, пустая выборка возвращает `items: []` и `next_cursor: null`. Последняя страница возвращает `next_cursor: null`. При истечении курсора клиент заменяет список первой страницей с теми же параметрами.
- Продажи, возвраты, чеки, наличие и списания входят в сводку по местной дате события. Показатели исполнения заявки относятся к местной плановой дате поставки. Сводка и детализация используют одну версию фактов для одних и тех же операций. События и повторно загруженные документы учитываются однократно. См. [правила источников и сверки](SYSTEM_OVERVIEW.md#оценка-результата).

### Общие типы и покрытие

`LocalDate` — дата в формате `YYYY-MM-DD` в часовом поясе филиала. `DateTime` — ISO 8601 со смещением или `Z`. `Rubles` — десятичная строка в рублях с четырьмя знаками, включая `"0.0000"`. Денежные результаты округляются один раз после расчёта до четырёх знаков, при точной половине — от нуля. Пороговые сравнения выполняются до округления. Выручка, скидка и прибыль могут быть отрицательными вследствие возвратов или затрат. `Count` — неотрицательное целое число в безопасном диапазоне JSON/JavaScript. Фактические порции в `live` целые, чистые продажи могут быть отрицательными. Прогнозные порции и пропорциональные оценки по демоотчёту допускают дроби. Доли с суффиксом `_percent` передаются в процентах. Все поля схем обязательны.

```ts
type LocalDate = string
type DateTime = string
type Rubles = string
type Count = number
type Coverage = 'none' | 'partial' | 'complete'
type Period = { from: LocalDate; to: LocalDate }
type AnalyticsContext = {
  branch_id: string
  branch_name: string
  timezone: string // IANA
  data_mode: 'live' | 'demo'
  period: Period
}
type ProductRef = { sku: string; name: string }
type DayCoverage = { covered_days: Count; complete_days: Count }
type ObservedUnits = { units: number | null; coverage: Coverage }
type DailySale = { date: LocalDate; sold_units: number; coverage: 'partial' | 'complete' }
type SalesSeries = DayCoverage & {
  total_units: number | null
  buckets: (Period & DayCoverage & { sold_units: number | null })[]
}
type SalesMixMetric =
  | 'full_price_units' | 'promo_units' | 'markdown_units' | 'returned_units' | 'net_sold_units'
type SalesMix = Record<SalesMixMetric, number | null> & {
  coverage: Record<SalesMixMetric, DayCoverage>
}
type Availability = {
  coverage: Coverage
  stockout_days: Count | null
  unavailable_minutes: Count | null
  observed_minutes: Count | null
  expected_minutes: Count | null
}
type Fulfillment = {
  ordered: ObservedUnits
  shipped: ObservedUnits
  received: ObservedUnits
  reconciliation_status: 'unknown' | 'open' | 'closed' | 'not_applicable'
  shortfall_units: Count | null
}
```

- `null` означает отсутствие сведений или невозможность расчёта по правилам показателя. Известный ноль учитывается как наблюдение. Закрытая отчётная дата с подтверждённым отсутствием операций даёт ноль по соответствующему показателю. Пропущенная дата или отсутствующее поле источника сами по себе ничего не говорят о наличии операций.
- Для каждой метрики `covered_days` считает местные даты с известным значением, включая известную часть дня. `complete_days` считает даты с полным набором данных для этой метрики по всему филиалу или одному SKU соответственно. Для календарного периода длиной D выполняется `0 ≤ complete_days ≤ covered_days ≤ D`. Итог аддитивной метрики суммирует известную часть, при нуле дат с известным значением итог равен `null`. Для отношений, изменений и флагов применяются их отдельные правила.
- Для `ObservedUnits` покрытие `none` означает `units: null`, `partial` — сумму известной части, `complete` — полный итог, включая известный ноль. Это правило применяется и к чистым продажам партии, где допустим отрицательный итог.
- Для ряда за D дней интервалы идут от `from` по порядку, без разрывов, шириной `ceil(D / 7)` дней. Последний интервал обрезается по `to`. Значение и покрытие ряда совпадают с суммой по интервалам. Интервал без наблюдений возвращает `sold_units: null` и оба счётчика покрытия по нулям. Ряд без наблюдений сохраняет все интервалы. Дневные строки идут по возрастанию даты, по одной на каждый известный день, включая нулевые продажи.
- Для исторических SKU используется имя из снимка соответствующего заказа, если отчёт строится по этому заказу. Далее используется последнее известное имя из каталога, при его отсутствии — значение `sku`.

## Обзор точки

```ts
type OverviewMetric =
  | 'revenue_rub' | 'discount_rub' | 'receipts' | 'profit_rub'
  | 'sold_units' | 'sold_above_99_units'
type WriteoffCategory =
  | 'surplus' | 'damage' | 'marketing' | 'staff_meals' | 'other' | 'unclassified'
type WriteoffTotals = {
  units: number | null
  cost_rub: Rubles | null
  coverage: { units: DayCoverage; cost_rub: DayCoverage }
}
type WriteoffCause = WriteoffTotals & {
  cause_code: string
  name: string
  category: WriteoffCategory
  is_spoilage: boolean | null
}
type SpoilageSignal = {
  cause_code: string
  title: string
  units: number
  cost_rub: Rubles
  share_percent: number
  total_units: number
  total_cost_rub: Rubles
}
type OverviewWriteoffs = {
  written_units: number | null
  writeoff_cost_rub: Rubles | null
  coverage: { written_units: DayCoverage; writeoff_cost_rub: DayCoverage }
  causes: WriteoffCause[]
  spoilage_signal: SpoilageSignal | null
  writeoffs_by_category: Record<WriteoffCategory, WriteoffTotals>
}
type OverviewFinancials = {
  covered_days: Count
  coverage: Record<OverviewMetric, DayCoverage>
  revenue_rub: Rubles | null
  discount_rub: Rubles | null
  discount_percent: number | null
  receipts: Count | null
  average_check_rub: Rubles | null
  profit_rub: Rubles | null
  profit_estimated: boolean
  profit_covered_products: Count
  profit_total_products: Count
  sold_units: number | null
  sold_above_99_units: number | null
} & Omit<OverviewWriteoffs, 'coverage'>
type ForecastSource = {
  date: LocalDate
  calculation_id: string
  issued_at: DateTime
  as_of: DateTime
  sold_units: number
}
type ForecastComparison = {
  comparable_days: Count
  actual_units: number | null
  forecast_units: number | null
}
type AnalyticsOverview = AnalyticsContext & {
  financials: OverviewFinancials | null
  writeoffs: OverviewWriteoffs
  sales_mix: SalesMix
  popular_availability: Availability
  fulfillment: Fulfillment
  actual: SalesSeries
  forecast: SalesSeries
  daily_actual: DailySale[]
  forecast_sources: ForecastSource[]
  forecast_comparison: ForecastComparison
  leaders: {
    sold: (ProductRef & { sold_units: number })[]
    revenue: (ProductRef & { revenue_rub: Rubles })[]
    profit: (ProductRef & { profit_rub: Rubles; profit_estimated: boolean })[]
  }
}
```

- `financials` возвращается при известном значении выручки, скидки, валовой прибыли или числа чеков. Неизвестные значения остаются `null`. `financials.covered_days` — число различных дат с данными хотя бы по одной метрике из `financials.coverage`. Поля списаний внутри `financials` повторяют одноимённые значения из `writeoffs` для базового клиента. Блок `writeoffs` заполняется независимо и при `financials: null`. Общие продажи доступны в `actual.total_units` при любом состоянии финансового отчёта. Если `financials` доступен, его `sold_units` и покрытие совпадают с рядом `actual`.
- Выручка учитывает скидки. Возврат уменьшает выручку, скидку и себестоимость реализованного товара на дату возврата. Чеки считаются по уникальным идентификаторам чеков продажи. Для доли скидок и среднего чека используются соответствующие показанные итоги, только если они покрывают сопоставимый набор операций на одних и тех же полностью наблюдаемых датах. Доля скидок равна `100 × discount_rub / (revenue_rub + discount_rub)` при положительном знаменателе и результате в диапазоне от 0 до 100. Средний чек равен `revenue_rub / receipts` при положительном числе чеков. Если условия не выполнены, соответствующий результат равен `null`.
- `sold_above_99_units` суммирует проданные до возвратов порции SKU, чья средняя цена порции до скидки в периоде строго выше 99 ₽. Для SKU сравниваются сумма продаж до скидки и возвратов и `99 × sold_units` по одному полному набору продаж. SKU с неизвестной ценой исключается из известной части итога и делает покрытие неполным. SKU с известным нулём продаж даёт ноль. Если классификация всех возможных продававшихся SKU неизвестна, итог равен `null`. Для пропорциональной демооценки ценовой класс SKU берётся из исходного демоотчёта.
- Валовая прибыль равна сопоставимой выручке за вычетом себестоимости проданных порций с учётом возвратов. Используется себестоимость на момент продажи, для возврата — себестоимость возвращённой порции по исходной продаже. Допустима помеченная оценка. В расчёт SKU входят операции с известными обеими величинами. `profit_covered_products` считает SKU с доступным расчётом, `profit_total_products` — SKU с известными продажами, возвратом или ненулевой выручкой. Нулевое покрытие даёт `profit_rub: null`. При участии оценочной себестоимости `profit_estimated` равно `true`, иначе `false`.
- `leaders` содержит до шести SKU для каждой метрики по убыванию её значения по тем же данным, что в списке товаров. Известные нули и отрицательная прибыль участвуют, неизвестные значения пропускаются. При равенстве используется сравнение `sku ASC` по кодовым точкам Unicode. Рейтинг штук доступен по истории при отсутствии финансовых данных. Переход из любого рейтинга открывает карточку SKU.
- `actual` использует `daily_actual`. Факт равен продажам за вычетом возвратов, как в сверке. Если возвратов больше, чем продаж за дату, количество отрицательное. Известный ноль показывается как `0`, а день без наблюдений отсутствует в `daily_actual`. Для каждой даты `forecast` использует первый опубликованный план T+1, зафиксированный до начала местного дня поставки. `issued_at` — публикация, `as_of` — срез входных данных на момент публикации или раньше. `sold_units` прогноза — среднее ожидаемых продаж рекомендованного варианта на эту дату, включая продажи с уценкой. Для действующего калькулятора это сумма `mean_full_price_sales` и `mean_discount_sales` из исходной оценки этого варианта. Снимок публикации сохраняется отдельно от последующих пересчётов. Если снимка, рекомендации или оценки продаж нет, прогноз за дату неизвестен. `forecast_sources` перечисляет известные даты по возрастанию, каждая из них даёт один полный день прогноза.
- `forecast_comparison` считает сумму факта и прогноза только по датам с полным фактом филиала и известным прогнозом, включая известные нули. При `comparable_days: 0` обе суммы равны `null`. Абсолютные графики отображают своё покрытие, сравнение использует отдельные сопоставимые итоги.

Текущий источник фактов поддерживает количество порций, выручку, состав продаж из детальных записей, списания, сведения о поставках и подтверждённых интервалах отсутствия. Для доступности наблюдённая длительность охватывает эти интервалы, а ожидаемая пока неизвестна. Для скидок в рублях, чеков, ценового класса и валовой прибыли нужны дополнительные реквизиты. Пока эти поля возвращаются как `null`. Исторические планы без зафиксированного времени публикации также дают `null` в ряду прогноза.

## Товары и карточка

```ts
type ProductMetric =
  | 'sold_units' | 'revenue_rub' | 'profit_rub' | 'written_units' | 'spoiled_units'
type AnalyticsProduct = ProductRef & {
  sold_units: number | null
  revenue_rub: Rubles | null
  change_percent: number | null
  profit_rub: Rubles | null
  profit_estimated: boolean
  written_units: number | null
  spoiled_units: number | null
  coverage: Record<ProductMetric, DayCoverage>
  fulfillment: Fulfillment
  availability: Availability
}
type AnalyticsProducts = AnalyticsContext & {
  mode: 'financial' | 'history'
  items: AnalyticsProduct[]
}
type ProductFinancials = {
  covered_days: Count
  coverage: Record<'revenue_rub' | 'discount_rub' | 'profit_rub', DayCoverage>
  revenue_rub: Rubles | null
  discount_rub: Rubles | null
  profit_rub: Rubles | null
  profit_estimated: boolean
  written_units: number | null
  spoiled_units: number | null
}
type AnalyticsProductDetail = AnalyticsContext & ProductRef & {
  financials: ProductFinancials | null
  history: SalesSeries
  daily_sales: DailySale[]
  sales_mix: SalesMix
  written_units: number | null
  spoiled_units: number | null
  writeoff_cost_rub: Rubles | null
  writeoff_coverage: Record<'written_units' | 'spoiled_units' | 'writeoff_cost_rub', DayCoverage>
  fulfillment: Fulfillment
  availability: Availability
  delivery: {
    date: LocalDate
    ordered_units: Count
    written_units: Count | null
    sold_out: boolean | null
  } | null
}
```

- Список содержит одну строку на каждый SKU с известным показателем продаж, финансов, поставки, наличия или списаний в периоде, включая известный ноль. Исходный порядок `sku ASC`. `mode: "financial"` используется при наличии выручки или прибыли хотя бы для одного SKU. В остальных случаях используется `mode: "history"`. Все поля и известные значения, в том числе `spoiled_units`, сохраняются в обоих режимах. Например, SKU со списанием и без факта продаж имеет `sold_units: null` и открываемую карточку.
- Поиск по имени, фильтр товаров с `spoiled_units > 0` и переключение направления сортировки работают на клиенте. Место — порядковый номер среди SKU с известным значением выбранной метрики в порядке убывания, при равенстве — по SKU. Места определяются до фильтрации и сохраняются при обратной сортировке. Неизвестное значение не имеет места и идёт в конец списка. Сортировка по колонке места использует места последней выбранной метрики.
- В финансовой таблице `change_percent` сравнивает продажи до вычета возвратов с непосредственно предшествующим периодом той же длины: `100 × (текущие − предыдущие) / предыдущие`. Изменение доступно при полном покрытии продаж SKU в обоих периодах и предыдущем объёме больше нуля. При известном текущем нуле это `-100`. При неполном покрытии, предыдущем нуле или `mode: "history"` возвращается `null`.
- Карточка известного SKU с пустым периодом возвращает `200` с пустыми рядами и недоступными метриками. `daily_sales` питает подробную дневную историю, `history` — компактный интервальный график по тому же ряду. `financials` доступен при известной выручке, скидке или прибыли, его `covered_days` считает объединение дат этих метрик. Списания сохраняются на верхнем уровне при любом состоянии финансов. Список, карточка и обзор используют одинаковые значения совпадающих метрик при той же области агрегации.
- `delivery` — сводка последней по плановой дате поставки SKU с известным фактом отгрузки, приёмки или реализации в выбранной истории. При равной дате выбирается первая строка по `order_id ASC`. Поле `date` берётся из `delivery_date`, `ordered_units` — из `fulfillment.ordered.units`, `written_units` и `sold_out` — из `delivery_result`, при отсутствии результата оба равны `null`. Если подходящей строки нет, `delivery: null`. Все подтверждённые поставки за период, включая ожидающие факта, доступны в истории поставок.

Действующий источник поставок содержит подтверждённые отгрузки и приёмки. История SKU показывает эти факты и закрытие сверки. Источник продаж пока содержит связь с филиалом и SKU, поэтому `delivery_result` остаётся `null` до появления связи продажи и списания с партией. Если суточный источник содержит только чистый итог, ряд продаж до возвратов остаётся неизвестным. Денежные показатели, для которых отсутствуют исходные реквизиты, также остаются `null`.

## Работа с рекомендациями

```ts
type RecommendationScope = 'manual' | 'model' | 'all'
type RecommendationRow = ProductRef & {
  order_id: string
  order_version: Count
  calculation_id: string | null
  delivery_date: LocalDate
  selected_option_units: Count | null
  model_recommended_units: Count | null
  recommended_units: Count | null
  ordered_units: Count
  fulfillment: Fulfillment
  delivery_result: DeliveryResult | null
  result: {
    sold_units: Count | null
    written_units: Count | null
    sold_out: boolean | null
    stockout_days: Count | null
    covered_days: Count
    expected_days: Count
  } | null
}
type AnalyticsRecommendations = AnalyticsContext & {
  scope: RecommendationScope
  confirmed_orders: Count
  confirmed_positions: Count
  manual_comparable_positions: Count
  changed_orders: Count
  changed_positions: Count
  model_comparable_positions: Count
  model_changed_orders: Count
  model_changed_positions: Count
  items: RecommendationRow[]
  next_cursor: string | null
}
```

Подтверждённые заказы отбираются по местной дате поставки. Единица счётчика заказов — заказ филиала на дату, независимо от числа заявок по цехам. Единица строки — пара `order_id`, `sku` подтверждённого снимка. `ordered_units` — подтверждённое количество порций. `selected_option_units` и `model_recommended_units` соответствуют `option_quantity` и `recommended_quantity` из снимка заявки. Снимок связывает исходные количества с подтверждёнными версией и расчётом. В старых заказах идентификатор расчёта и любая исходная база могут быть неизвестны. `recommended_units` повторяет `selected_option_units` во всех выборках.

| `scope` | Строки |
| --- | --- |
| `manual` по умолчанию | Итог отличается от известного количества выбранного варианта. При возврате порций к исходному количеству строка исключается. |
| `model` | Итог отличается от известного количества рекомендованного системой варианта. Смена варианта может дать такое отличие при нуле ручных правок. |
| `all` | Все SKU подтверждённых снимков, включая нулевые порции, неизменённые позиции и позиции с неизвестными базами. |

- `confirmed_orders` и `confirmed_positions` считают все заказы и позиции периода. `manual_comparable_positions` и `model_comparable_positions` считают позиции с известной соответствующей базой. `changed_*` считает отличия от выбранного варианта, `model_changed_*` — от рекомендации, заказы считаются по уникальному `order_id`. Счётчики относятся ко всему периоду при любом `scope`. Итоговый размер выборки соответствует `changed_positions`, `model_changed_positions` или `confirmed_positions` для `manual`, `model` или `all` соответственно. Это же поле определяет пустое состояние выбранной выборки. Клиент проверяет возвращённый `scope` и ограничения строк по этому `scope`. Порядок строк — `delivery_date DESC, order_id ASC, sku ASC`.
- Клиент показывает обе разницы `ordered_units − база` при известной базе, включая ноль. Подписи различают «Выбранный вариант» и «Рекомендация модели». Для неизвестной базы разница неизвестна. Отчёт отражает итоговые расхождения в подтверждённом снимке. После правок `9 → 8 → 9` при выбранной базе 9 итоговое ручное расхождение равно нулю.
- `fulfillment` и `delivery_result` используют те же данные, что история поставок SKU. При известном `expected_days` и представимых в базовой схеме значениях `result` копирует `sold.units`, `written.units`, `availability.stockout_days`, `sold_out` и числа дней из `delivery_result`. При отсутствии результата, неизвестном `expected_days`, отрицательных чистых продажах или `stockout_days > covered_days` возвращается `result: null`. Полный клиент берёт данные и отметку из `delivery_result`, результат недопоставки — из `fulfillment`.

## Сверка продаж, наличия и поставок

### Продажи и списания

- `sold_units` в обзоре филиала и его рейтинге — продажи в порциях за вычетом возвратов. Для товарной детализации `sold_units` означает продажи до возвратов. Обычная продажа, промо и вечерняя уценка образуют взаимоисключающие группы. Уценка имеет приоритет при пересечении с промо. Продажа с неизвестным типом входит в общий факт, а полнота разбивки снижается. `returned_units` — положительный объём возвратов по дате возврата. В обзоре `net_sold_units` совпадает с итогом ряда `actual` и использует покрытие источника чистых продаж. В товарной детализации чистые продажи вычисляются вычитанием возвратов при полном покрытии обоих показателей за одинаковый период.
- `causes` возвращает все статьи с доступными данными, упорядоченные по количеству по убыванию, с неизвестными количествами в конце и `cause_code ASC` при равенстве. Каждая запись входит ровно в одну категорию. `surplus` включает только утверждённые бизнесом статьи излишков, остальные известные статьи распределяются по `damage`, `marketing`, `staff_meals` и `other` по справочнику статей на дату списания. Отсутствие сопоставления даёт `unclassified`. Стоимость берётся по фактической статье списания и относится к тому же набору записей, что количество, в пределах своего покрытия. При полном источнике и отсутствии операций показатели категории равны нулю, при недоступном источнике — `null`. Недопоставка учитывается в `fulfillment.shortfall_units`.
- `is_spoilage` отдельно определяет, относится ли причина к порче, включая порчу внутри прочих категорий. Он используется для товарного `spoiled_units` и сигнала. В сигнал попадает ведущая по стоимости причина, если её доля строго выше 50% положительной общей стоимости порчи и по причине испорчено не менее 20 порций. Сигнал требует полного покрытия классификации статей, количества и стоимости порчи за выбранный период. В остальных случаях `spoilage_signal: null`. Поля `units` и `cost_rub` относятся к причине, `total_units` и `total_cost_rub` — ко всей порче филиала. Кнопка «Товары с порчей» показывает все SKU с положительной известной порчей за этот период.

### Доступность

- Для SKU `expected_minutes` — минуты работы точки в периоде, когда SKU входит в действующий ассортимент. Для филиала суммируются такие минуты по ходовым SKU, определённым на дату наблюдения. При неизвестном графике или составе ожидаемого наблюдения `expected_minutes: null`. `observed_minutes` суммирует интервалы с известным наличием или отсутствием. `unavailable_minutes` суммирует интервалы подтверждённого отсутствия. Для одного SKU пересекающиеся интервалы объединяются, закрытие точки исключается. При передаче дробных границ времени суммарная длительность округляется до ближайшей минуты. Для отображения часов клиент делит минуты на 60.
- `stockout_days` — число местных дат с подтверждённым отсутствием. Для филиала дата учитывается один раз, даже если отсутствовали несколько SKU. Если известен факт отсутствия без границ, дата учитывается, длительность такой части остаётся неизвестной. Известная положительная длительность других интервалов сохраняется с неполным покрытием.
- `coverage: "complete"` означает, что наличие или отсутствие установлено на всём известном ожидаемом интервале, включая известный пустой интервал. В этом случае все четыре показателя числовые, и отсутствие дефицита даёт ноль. При неполном наборе наблюдений или неизвестном ожидаемом интервале возвращается `"partial"`, если известен хотя бы один факт наличия или отсутствия. В этом случае `stockout_days` равен `null` при отсутствии подтверждённых дней дефицита, а `unavailable_minutes` равен `null` при отсутствии известных интервалов дефицита. `observed_minutes` равен `null`, когда известны только факты без измеримой длительности. При отсутствии наблюдений возвращается `"none"`, факт и наблюдённая длительность неизвестны, известная ожидаемая длительность сохраняется.

### Поставки и результат партии

```ts
type DeliveryResult = {
  window_from: DateTime | null
  window_to: DateTime | null
  expected_days: Count | null
  covered_days: Count
  sold: ObservedUnits
  written: ObservedUnits
  sold_out: boolean | null
  availability: Availability
  outcome: 'sold_through' | 'stockout_or_writeoff' | null
}
type OrderSkuDelivery = {
  order_id: string
  order_version: Count
  delivery_date: LocalDate
  workshop_id: string | null
  fulfillment: Fulfillment
  receipts: { receipt_id: string; received_at: DateTime; units: Count | null }[] | null
  delivery_result: DeliveryResult | null
}
type AnalyticsProductDeliveries = AnalyticsContext & {
  sku: string
  items: OrderSkuDelivery[]
  next_cursor: string | null
}
```

- История содержит подтверждённые строки заказа с данным SKU, включая поставки без известного результата. Отбор идёт по местной плановой дате, порядок — `delivery_date DESC, order_id ASC`. Каждая строка охватывает все связанные отгрузки и приёмки этой позиции. Для обзора и товара `fulfillment` агрегирует все такие строки за период. Для рекомендаций берётся одна строка.
- `ordered`, `shipped` и `received` означают подтверждённые, отгруженные и принятые порции. Сверка связывает перемещение и подтверждённую заявку по основанию, организации, складу, SKU и единице измерения. `receipts` показывает подтверждённые записи по времени приёмки и идентификатору. `null` означает, что источник деталей недоступен, `[]` — приёмок пока нет по известному источнику. Повторный импорт той же записи не меняет итог. Факт приёмки и регистрация документа в 1С учитываются раздельно.
- Сверка строки имеет статус `open` до завершения, `closed` после завершения и `unknown`, когда статус неизвестен. В агрегате известная незакрытая строка даёт `open`, полностью известная выборка закрытых строк — `closed`, подтверждённо пустая выборка — `not_applicable`, остальные случаи — `unknown`. `shortfall_units` — сумма `max(ordered − received, 0)` по каждой строке при закрытой сверке и полных количествах. При неизвестной части выборки или незакрытой строке недопоставка неизвестна. При подтверждённо пустой выборке итог равен нулю.
- Для выбранных поставок количества исполнения относятся ко всей поставке. Продажи, списания и наличие в `delivery_result` ограничены пересечением периода с окном реализации. Границы `[window_from, window_to)` вычисляются по первой приёмке, последней границе срока реализации принятых партий и графику филиала. Если окно неизвестно, обе границы и `expected_days` равны `null`. `expected_days` считает рабочие местные даты полного окна, `covered_days` — даты пересечения, по которым полностью известны продажи, списания и наличие в окне. При неизвестном окне `covered_days: 0`. Частичные факты сохраняются в соответствующих полях. При отсутствии наблюдений реализации возвращается `delivery_result: null`.
- Продажи и списания партии требуют привязки к приёмке или партии. Сводка филиал–SKU–день без такой привязки используется в товарной статистике. `sold.units` — чистые продажи партии за вычетом возвратов, `written.units` — списанные порции. Доступность считается в пересечении периода с окном по правилам SKU. `sold_out: true` означает подтверждённое отсутствие SKU в рабочие часы этого пересечения, `false` — известное наличие во всех его ожидаемых рабочих интервалах при положительной ожидаемой длительности, `null` — остальные случаи.
- Красная отметка `stockout_or_writeoff` возвращается при подтверждённом дефиците или положительных списаниях партии, в том числе при неполном покрытии. Зелёная `sold_through` требует закрытой сверки, полного и положительного факта приёмки, включения полного окна в выбранный период, положительного `expected_days`, равенства `covered_days` и `expected_days`, полного покрытия `sold` и `written`, равенства чистых продаж принятому количеству, нулевых списаний и подтверждённого отсутствия дефицита. Иначе отметка равна `null`. Полная продажа принятой партии и недопоставка могут отображаться одновременно.

## Примеры полных ответов

Во всех примерах период охватывает две даты. За 1 декабря продано семь порций, за 2 декабря известен ноль продаж. Прогноз опубликован для первой даты. По единственному заказу филиал принял семь из восьми заказанных порций.

### Обзор

```json
{
  "branch_id": "pilot", "branch_name": "Пилотная точка", "timezone": "Asia/Vladivostok",
  "data_mode": "live", "period": {"from": "2026-12-01", "to": "2026-12-02"},
  "financials": {
    "covered_days": 2,
    "coverage": {
      "revenue_rub": {"covered_days": 2, "complete_days": 2},
      "discount_rub": {"covered_days": 2, "complete_days": 2},
      "receipts": {"covered_days": 2, "complete_days": 2},
      "profit_rub": {"covered_days": 2, "complete_days": 2},
      "sold_units": {"covered_days": 2, "complete_days": 2},
      "sold_above_99_units": {"covered_days": 2, "complete_days": 2}
    },
    "revenue_rub": "700.0000", "discount_rub": "70.0000", "discount_percent": 9.090909,
    "receipts": 5, "average_check_rub": "140.0000",
    "profit_rub": "350.0000", "profit_estimated": false,
    "profit_covered_products": 1, "profit_total_products": 1,
    "sold_units": 7, "sold_above_99_units": 7,
    "written_units": 0, "writeoff_cost_rub": "0.0000", "causes": [], "spoilage_signal": null,
    "writeoffs_by_category": {
      "surplus": {"units": 0, "cost_rub": "0.0000", "coverage": {"units": {"covered_days": 2, "complete_days": 2}, "cost_rub": {"covered_days": 2, "complete_days": 2}}},
      "damage": {"units": 0, "cost_rub": "0.0000", "coverage": {"units": {"covered_days": 2, "complete_days": 2}, "cost_rub": {"covered_days": 2, "complete_days": 2}}},
      "marketing": {"units": 0, "cost_rub": "0.0000", "coverage": {"units": {"covered_days": 2, "complete_days": 2}, "cost_rub": {"covered_days": 2, "complete_days": 2}}},
      "staff_meals": {"units": 0, "cost_rub": "0.0000", "coverage": {"units": {"covered_days": 2, "complete_days": 2}, "cost_rub": {"covered_days": 2, "complete_days": 2}}},
      "other": {"units": 0, "cost_rub": "0.0000", "coverage": {"units": {"covered_days": 2, "complete_days": 2}, "cost_rub": {"covered_days": 2, "complete_days": 2}}},
      "unclassified": {"units": 0, "cost_rub": "0.0000", "coverage": {"units": {"covered_days": 2, "complete_days": 2}, "cost_rub": {"covered_days": 2, "complete_days": 2}}}
    }
  },
  "writeoffs": {
    "written_units": 0, "writeoff_cost_rub": "0.0000",
    "coverage": {"written_units": {"covered_days": 2, "complete_days": 2}, "writeoff_cost_rub": {"covered_days": 2, "complete_days": 2}},
    "causes": [], "spoilage_signal": null,
    "writeoffs_by_category": {
      "surplus": {"units": 0, "cost_rub": "0.0000", "coverage": {"units": {"covered_days": 2, "complete_days": 2}, "cost_rub": {"covered_days": 2, "complete_days": 2}}},
      "damage": {"units": 0, "cost_rub": "0.0000", "coverage": {"units": {"covered_days": 2, "complete_days": 2}, "cost_rub": {"covered_days": 2, "complete_days": 2}}},
      "marketing": {"units": 0, "cost_rub": "0.0000", "coverage": {"units": {"covered_days": 2, "complete_days": 2}, "cost_rub": {"covered_days": 2, "complete_days": 2}}},
      "staff_meals": {"units": 0, "cost_rub": "0.0000", "coverage": {"units": {"covered_days": 2, "complete_days": 2}, "cost_rub": {"covered_days": 2, "complete_days": 2}}},
      "other": {"units": 0, "cost_rub": "0.0000", "coverage": {"units": {"covered_days": 2, "complete_days": 2}, "cost_rub": {"covered_days": 2, "complete_days": 2}}},
      "unclassified": {"units": 0, "cost_rub": "0.0000", "coverage": {"units": {"covered_days": 2, "complete_days": 2}, "cost_rub": {"covered_days": 2, "complete_days": 2}}}
    }
  },
  "sales_mix": {
    "full_price_units": 0, "promo_units": 7, "markdown_units": 0,
    "returned_units": 0, "net_sold_units": 7,
    "coverage": {
      "full_price_units": {"covered_days": 2, "complete_days": 2},
      "promo_units": {"covered_days": 2, "complete_days": 2},
      "markdown_units": {"covered_days": 2, "complete_days": 2},
      "returned_units": {"covered_days": 2, "complete_days": 2},
      "net_sold_units": {"covered_days": 2, "complete_days": 2}
    }
  },
  "popular_availability": {
    "coverage": "partial", "stockout_days": null, "unavailable_minutes": null,
    "observed_minutes": 720, "expected_minutes": 1440
  },
  "fulfillment": {
    "ordered": {"units": 8, "coverage": "complete"},
    "shipped": {"units": 8, "coverage": "complete"},
    "received": {"units": 7, "coverage": "complete"},
    "reconciliation_status": "closed", "shortfall_units": 1
  },
  "actual": {"covered_days": 2, "complete_days": 2, "total_units": 7, "buckets": [
    {"from": "2026-12-01", "to": "2026-12-01", "sold_units": 7, "covered_days": 1, "complete_days": 1},
    {"from": "2026-12-02", "to": "2026-12-02", "sold_units": 0, "covered_days": 1, "complete_days": 1}
  ]},
  "forecast": {"covered_days": 1, "complete_days": 1, "total_units": 8, "buckets": [
    {"from": "2026-12-01", "to": "2026-12-01", "sold_units": 8, "covered_days": 1, "complete_days": 1},
    {"from": "2026-12-02", "to": "2026-12-02", "sold_units": null, "covered_days": 0, "complete_days": 0}
  ]},
  "daily_actual": [
    {"date": "2026-12-01", "sold_units": 7, "coverage": "complete"},
    {"date": "2026-12-02", "sold_units": 0, "coverage": "complete"}
  ],
  "forecast_sources": [
    {"date": "2026-12-01", "calculation_id": "calc-1", "issued_at": "2026-11-30T09:00:00+10:00",
      "as_of": "2026-11-30T08:55:00+10:00", "sold_units": 8}
  ],
  "forecast_comparison": {"comparable_days": 1, "actual_units": 7, "forecast_units": 8},
  "leaders": {
    "sold": [{"sku": "roll", "name": "Ролл", "sold_units": 7}],
    "revenue": [{"sku": "roll", "name": "Ролл", "revenue_rub": "700.0000"}],
    "profit": [{"sku": "roll", "name": "Ролл", "profit_rub": "350.0000", "profit_estimated": false}]
  }
}
```

### Список и карточка товара

```json
{
  "branch_id": "pilot", "branch_name": "Пилотная точка", "timezone": "Asia/Vladivostok",
  "data_mode": "live", "period": {"from": "2026-12-01", "to": "2026-12-02"},
  "mode": "financial",
  "items": [{
    "sku": "roll", "name": "Ролл", "sold_units": 7, "revenue_rub": "700.0000",
    "change_percent": null, "profit_rub": "350.0000", "profit_estimated": false,
    "written_units": 0, "spoiled_units": 0,
    "coverage": {
      "sold_units": {"covered_days": 2, "complete_days": 2},
      "revenue_rub": {"covered_days": 2, "complete_days": 2},
      "profit_rub": {"covered_days": 2, "complete_days": 2},
      "written_units": {"covered_days": 2, "complete_days": 2},
      "spoiled_units": {"covered_days": 2, "complete_days": 2}
    },
    "fulfillment": {
      "ordered": {"units": 8, "coverage": "complete"},
      "shipped": {"units": 8, "coverage": "complete"},
      "received": {"units": 7, "coverage": "complete"},
      "reconciliation_status": "closed", "shortfall_units": 1
    },
    "availability": {
      "coverage": "partial", "stockout_days": null, "unavailable_minutes": null,
      "observed_minutes": 720, "expected_minutes": 1440
    }
  }]
}
```

```json
{
  "branch_id": "pilot", "branch_name": "Пилотная точка", "timezone": "Asia/Vladivostok",
  "data_mode": "live", "period": {"from": "2026-12-01", "to": "2026-12-02"},
  "sku": "roll", "name": "Ролл",
  "financials": {
    "covered_days": 2,
    "coverage": {
      "revenue_rub": {"covered_days": 2, "complete_days": 2},
      "discount_rub": {"covered_days": 2, "complete_days": 2},
      "profit_rub": {"covered_days": 2, "complete_days": 2}
    },
    "revenue_rub": "700.0000", "discount_rub": "70.0000", "profit_rub": "350.0000",
    "profit_estimated": false, "written_units": 0, "spoiled_units": 0
  },
  "history": {"covered_days": 2, "complete_days": 2, "total_units": 7, "buckets": [
    {"from": "2026-12-01", "to": "2026-12-01", "sold_units": 7, "covered_days": 1, "complete_days": 1},
    {"from": "2026-12-02", "to": "2026-12-02", "sold_units": 0, "covered_days": 1, "complete_days": 1}
  ]},
  "daily_sales": [
    {"date": "2026-12-01", "sold_units": 7, "coverage": "complete"},
    {"date": "2026-12-02", "sold_units": 0, "coverage": "complete"}
  ],
  "sales_mix": {
    "full_price_units": 0, "promo_units": 7, "markdown_units": 0,
    "returned_units": 0, "net_sold_units": 7,
    "coverage": {
      "full_price_units": {"covered_days": 2, "complete_days": 2},
      "promo_units": {"covered_days": 2, "complete_days": 2},
      "markdown_units": {"covered_days": 2, "complete_days": 2},
      "returned_units": {"covered_days": 2, "complete_days": 2},
      "net_sold_units": {"covered_days": 2, "complete_days": 2}
    }
  },
  "written_units": 0, "spoiled_units": 0, "writeoff_cost_rub": "0.0000",
  "writeoff_coverage": {
    "written_units": {"covered_days": 2, "complete_days": 2},
    "spoiled_units": {"covered_days": 2, "complete_days": 2},
    "writeoff_cost_rub": {"covered_days": 2, "complete_days": 2}
  },
  "fulfillment": {
    "ordered": {"units": 8, "coverage": "complete"},
    "shipped": {"units": 8, "coverage": "complete"},
    "received": {"units": 7, "coverage": "complete"},
    "reconciliation_status": "closed", "shortfall_units": 1
  },
  "availability": {
    "coverage": "partial", "stockout_days": null, "unavailable_minutes": null,
    "observed_minutes": 720, "expected_minutes": 1440
  },
  "delivery": {"date": "2026-12-01", "ordered_units": 8, "written_units": 0, "sold_out": false}
}
```

### История поставок

```json
{
  "branch_id": "pilot", "branch_name": "Пилотная точка", "timezone": "Asia/Vladivostok",
  "data_mode": "live", "period": {"from": "2026-12-01", "to": "2026-12-02"},
  "sku": "roll",
  "items": [{
    "order_id": "order-1", "order_version": 3, "delivery_date": "2026-12-01",
    "workshop_id": "rolls",
    "fulfillment": {
      "ordered": {"units": 8, "coverage": "complete"},
      "shipped": {"units": 8, "coverage": "complete"},
      "received": {"units": 7, "coverage": "complete"},
      "reconciliation_status": "closed", "shortfall_units": 1
    },
    "receipts": [
      {"receipt_id": "receipt-1", "received_at": "2026-12-01T10:00:00+10:00", "units": 3},
      {"receipt_id": "receipt-2", "received_at": "2026-12-01T10:20:00+10:00", "units": 4}
    ],
    "delivery_result": {
      "window_from": "2026-12-01T10:00:00+10:00", "window_to": "2026-12-01T22:00:00+10:00",
      "expected_days": 1, "covered_days": 1,
      "sold": {"units": 7, "coverage": "complete"},
      "written": {"units": 0, "coverage": "complete"},
      "sold_out": false,
      "availability": {"coverage": "complete", "stockout_days": 0, "unavailable_minutes": 0,
        "observed_minutes": 720, "expected_minutes": 720},
      "outcome": "sold_through"
    }
  }],
  "next_cursor": null
}
```

### Рекомендации

Менеджер подтвердил исходные восемь порций выбранного варианта, модель рекомендовала девять. Строка входит в `model` и `all`. При `scope=manual` тот же ответ содержит `scope: "manual"` и `items: []`.

```json
{
  "branch_id": "pilot", "branch_name": "Пилотная точка", "timezone": "Asia/Vladivostok",
  "data_mode": "live", "period": {"from": "2026-12-01", "to": "2026-12-02"},
  "scope": "model",
  "confirmed_orders": 1, "confirmed_positions": 1,
  "manual_comparable_positions": 1, "changed_orders": 0, "changed_positions": 0,
  "model_comparable_positions": 1, "model_changed_orders": 1, "model_changed_positions": 1,
  "items": [{
    "order_id": "order-1", "order_version": 3, "calculation_id": "calc-1",
    "delivery_date": "2026-12-01", "sku": "roll", "name": "Ролл",
    "recommended_units": 8, "selected_option_units": 8, "model_recommended_units": 9,
    "ordered_units": 8,
    "fulfillment": {
      "ordered": {"units": 8, "coverage": "complete"},
      "shipped": {"units": 8, "coverage": "complete"},
      "received": {"units": 7, "coverage": "complete"},
      "reconciliation_status": "closed", "shortfall_units": 1
    },
    "delivery_result": {
      "window_from": "2026-12-01T10:00:00+10:00", "window_to": "2026-12-01T22:00:00+10:00",
      "expected_days": 1, "covered_days": 1,
      "sold": {"units": 7, "coverage": "complete"},
      "written": {"units": 0, "coverage": "complete"},
      "sold_out": false,
      "availability": {"coverage": "complete", "stockout_days": 0, "unavailable_minutes": 0,
        "observed_minutes": 720, "expected_minutes": 720},
      "outcome": "sold_through"
    },
    "result": {"sold_units": 7, "written_units": 0, "sold_out": false, "stockout_days": 0,
      "covered_days": 1, "expected_days": 1}
  }],
  "next_cursor": null
}
```

## Ошибки

| Ответ | Ситуация и действие клиента |
| --- | --- |
| `401`, `403 branch_access_denied` | Для чтения требуются действующая сессия и доступ к филиалу. Показать ошибку доступа. |
| `404 branch_not_found`, `404 product_not_found` | Идентификатор недоступен. Пустой отчёт по известному филиалу или SKU возвращается со статусом `200`. |
| `422 invalid_period`, `422 invalid_cursor`, `422 invalid_scope` | Некорректный диапазон, курсор другой выборки или неизвестный вид сравнения. |
| `409 cursor_expired` | Снимок для продолжения устарел. Повторить загрузку списка с начала. |
| `429`, `5xx`, сеть | Показать ошибку с возможностью повторить запрос. При `429` сервер может указать `Retry-After`. |

Для предметных ошибок достаточно тела `{"code":"branch_not_found"}`. Клиент также обрабатывает ошибки формата Django Ninja. При недоступной ручке или некорректном ответе режим API показывает ошибку. Демо выбирается явно при входе.

## Данные для полного экрана

| Источник | Обязательные сведения |
| --- | --- |
| Продажи и возвраты | Уникальная операция и чек, дата и время, филиал, SKU, количество, тип цены, сумма до и после скидки, себестоимость или признак оценки, связь возврата с продажей. Дневной источник достаточен для объёма при известном покрытии. Для денег и чеков нужны транзакции или сопоставимые сводки этих показателей. |
| Списания | Идентификатор операции, дата и время, филиал, SKU, количество, стоимость, статья и действующее сопоставление категории и признака порчи. |
| Доступность | Часы работы и действующий на дату ассортимент, ходовые SKU, интервалы наблюдения наличия или подтверждённые признаки дефицита на известные даты. |
| Подтверждение и прогноз | Подтверждённые заказы со снимками количества и расчёта. Первая публикация T+1 по филиалу и дате с временем публикации, срезом данных, рекомендацией и ожидаемыми продажами. |
| Сверка поставок | Основание, организация, склад, SKU, единицы, отгрузки и отдельные приёмки, закрытие сверки, срок реализации и привязка фактов реализации к партии. |

Стенд хранит [дневной факт по SKU](../../backend/planning/models.py) и [данные заказа и расчёта](../../backend/storage/models.py). Состав и подтверждённые ограничения материалов описаны в [источниках пилота](../product/PILOT_DATA.md). При недоступном источнике сервер возвращает частичные данные или `null` по правилам конкретной метрики.

В `feat/post-sales-reconciliation` источником служат детальные загруженные факты или сводка, выбранная на день отдельно для каждого потока. Копейки из сверки переводятся в рубли, интервалы — в минуты. Для продаж до возвратов используются строки продаж с положительным количеством, для чистых продаж учитываются строки возвратов. Статья списания `staff` относится к `staff_meals`, складская недостача `shortage` — к `other` с отдельным кодом причины. Закрытие приёмки служит основанием для расчёта недопоставки по заказу. Денежные поля и привязка продажи к партии заполняются при наличии необходимых исходных реквизитов из таблицы выше.

## Проверки полного контракта

| Сценарий | Ожидаемый результат |
| --- | --- |
| Выбрать 12 дней, в одном есть известный ноль. Даты полного факта и прогноза совпадают только частично. | Карточка возвращает дневную историю независимо от интервального графика. Известный ноль виден, пропуск даёт `null`. Сопоставимые итоги относятся к общим датам, пересчёт после поставки не меняет опубликованный прогноз. |
| Доступны списания и дневные продажи, транзакционных финансовых данных нет. | `financials: null` сохраняет причины, категории и стоимость известных списаний, историю и лидеров по штукам. В `history` виден SKU с порчей и неизвестными продажами, карточка открывается с известными списаниями. |
| Загрузить чек и сводку того же периода, затем возврат. Отдельно проверить цены 99 ₽ и выше 99 ₽. | Выручка и количество учитываются один раз. Возврат меняет деньги и чистые продажи, порции до возвратов остаются прежними. Продажи по цене ровно 99 ₽ исключаются из показателя «Продано дороже 99 ₽». |
| Порча по ведущей причине — 20 порций и 51% стоимости. Проверить также долю 50%, 19 порций и неизвестную стоимость другой причины. | Сигнал появляется только в первом случае при полном покрытии. Категории излишков, брака, маркетинга, питания сотрудников и несопоставленные статьи остаются видимыми. |
| Наличие наблюдается неполный день. На другом дне факт дефицита известен без границ. | При отсутствии подтверждённого дефицита его показатели неизвестны. Известный день дефицита учитывается, неизвестная длительность остаётся `null`. |
| Подтвердить восемь порций, отгрузить восемь и принять 3 + 4, один документ импортировать повторно. | До закрытия сверки недопоставка неизвестна. После закрытия принято семь, недопоставка равна единице. При полной продаже семи принятых порций без дефицита и списаний показана зелёная отметка. При обрезанном окне зелёной отметки нет. |
| Модель предложила девять порций, менеджер выбрал вариант на 12 и подтвердил его без изменений. У другой позиции нет исторических баз. | Первая позиция входит в `model` и `all`, ручных правок ноль. Вторая позиция видна в `all` с обеими базами `null`. Счётчики на всех страницах относятся ко всему периоду. |
| Догрузить страницу истории или рекомендаций, повторить с курсором другого SKU или выборки, затем с истёкшим курсором. | Страницы сохраняют сортировку и снимок. Чужой курсор даёт `422`, истёкший — `409` и перезапуск списка с первой страницы. |
