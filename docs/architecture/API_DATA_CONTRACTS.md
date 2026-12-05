# API заказа филиала и заявок по цехам

Префикс `/api/v1`. Статус **Стенд** соответствует [действующему OpenAPI](../../backend/api/manager-v1.json) и [типам TypeScript](../../frontend/src/api/manager-v1.d.ts). Статус **Проект** обозначает планируемые маршруты и поля для чтения и редактирования плана поставки. [Запуск стенда](MANAGER_API.md) · [Правила расчёта и хранения](CONTRACTS.md) · [Обмен с 1С](ONEC_SIMULATOR.md) · [Сверка с фактом и статистика рекомендаций](API_CONTRACTS.md).

## Правила передачи данных

- Один origin для Vue и API. Django-сессия передаётся в cookie `sessionid`. Перед каждым POST, PATCH и PUT передавайте актуальный `csrftoken` в заголовке `X-CSRFToken`. Для запросов с JSON используйте `Content-Type: application/json`.
- `Id` и `SKU` — строки. Кодируйте идентификаторы как отдельные сегменты URL. `LocalDate` — `YYYY-MM-DD` в часовом поясе филиала. `DateTime` — ISO 8601 со смещением или `Z`. Дата поставки в пилоте — следующий календарный день после местной даты подачи.
- `Portions` — целые числа от нуля. Строки, дроби, булевы значения и `null` в количествах запроса недопустимы. Сумма порций заказа не превышает `Number.MAX_SAFE_INTEGER`.
- `Rubles` — десятичная строка в рублях с четырьмя знаками после точки, например `"3372.5000"`. Для вычислений используйте десятичную арифметику. `null` означает неизвестное значение, числовой или строковый ноль — известный ноль.
- Поля в схемах ниже обязательны, кроме помеченных `?`. `| null` разрешает явный `null`.

## Маршруты

| Метод | Тело запроса | Ответ стенда |
| --- | --- | --- |
| `GET /session` | — | `200 SessionInfo` |
| `POST /session/login` | `Credentials` | `200 SessionInfo` |
| `POST /session/logout` | — | `200 SessionInfo` |
| `GET /branches/{branch_id}/plan` | — | `200 OrderScreenResponse` |
| `GET /orders/{order_id}` | — | `200 OrderResponse` |
| `GET /orders/{order_id}/plan` | — | `200 OrderScreenResponse` |
| `PATCH /orders/{order_id}` | `PatchRequest` | `200 OrderScreenPatchResponse` |
| `POST /orders/{order_id}/confirm` | `ConfirmRequest` | `202 OrderResponse`, повтор `200 OrderResponse` |

Приёмка, фактические продажи и сравнение периодов описаны в [контракте сверки после продаж](POST_SALES_RECONCILIATION.md).

- `GET /session` устанавливает CSRF-cookie и возвращает `{"username":null,"role":null,"branches":[]}` до входа. Успешный login создаёт сессию, меняет CSRF-токен и возвращает роль и доступные филиалы. Logout завершает сессию и возвращает пустую сессию.
- Операции плана и заказа требуют роль `manager` и проверяют доступ к филиалу, включая повтор подтверждения. Успешные GET плана и заказа устанавливают CSRF-cookie. Роль `administrator` позволяет [управлять аккаунтами и назначениями](MANAGER_API.md#роли-и-выдача-аккаунтов).
- GET по филиалу читает готовый план текущего местного дня подачи. Экран по филиалу получает `order.order_id` из этого ответа и сохраняет его в постоянном URL заявки. При открытии сохранённого URL, в том числе после полуночи, экран загружает `GET /orders/{order_id}/plan`. Краткий GET по ID используется для сверки подтверждения и опроса статусов.
- PATCH того же варианта меняет переданные SKU. При смене варианта сервер начинает с его исходных порций. `quantities: {}` выбирает другой вариант без новой ручной правки. Исходные варианты сохраняются. Состав и пересчитанная оценка сохраняются атомарно.
- PATCH отклоняет неизвестные SKU. Если все порции итогового состава равны нулю, PATCH сохраняет черновик, увеличивает версию и возвращает оценку. Экран показывает «0 шт.» и блокирует подтверждение. Прямой вызов подтверждения актуальной версии такого черновика возвращает `422 empty_order` без создания заявок. Версию, вариант и порции задаёт клиент. Оценку, цеха, реквизиты и дату поставки определяет сервер.
- Первое подтверждение закрывает правки и атомарно создаёт одну заявку на каждый непустой цех. Версия сохраняется. Повтор для той же версии возвращает прежние заявки с актуальными статусами и сохраняет исходные обоснования, в том числе после закрытия окна подачи.

## Схемы запросов и ответов стенда

`components` берётся из [сгенерированных типов](../../frontend/src/api/manager-v1.d.ts). Поля строк состава и сравнения правок описаны в [руководстве стенда](MANAGER_API.md#состав-заказа-по-блюдам).

```ts
type Id = string
type SKU = string
type LocalDate = string
type DateTime = string
type Rubles = string
type Portions = number
type Quantities = Record<SKU, Portions>

type OptionId = 'lean' | 'balance' | 'stock'
type OrderStatus = 'draft' | 'confirmed'
type SubmissionStatus = 'queued' | 'sending' | 'registered' | 'unknown' | 'failed'
type ReasonCode =
  | 'highest_margin' | 'lower_waste_cost' | 'equivalent_options'
  | 'no_popular_dishes' | 'no_eligible_option'
  | 'unknown_popular_risk' | 'missing_financial_data'

type Credentials = { username: string; password: string }
type BranchInfo = { branch_id: Id; name: string; timezone: string }
type SessionInfo = {
  username: string | null
  role: 'administrator' | 'manager' | null
  branches: BranchInfo[]
}

type PatchRequest = { version: number; option_id: OptionId; quantities: Quantities }
type ConfirmRequest = { version: number; reason?: string; unknown_risk_reason?: string }

type SubmissionResponse = {
  submission_id: Id
  workshop_id: Id
  status: SubmissionStatus
  document_ref: string | null
  document_number: string | null
  error_code: string | null
}

type OrderItem = components['schemas']['OrderItem']
type PreviousItem = components['schemas']['PreviousItem']

type OrderResponse = {
  order_id: Id
  branch_id: Id
  version: number
  calculation_id: Id
  order_date: LocalDate
  delivery_date: LocalDate
  timezone: string
  quantities: Quantities
  items: OrderItem[]
  status: OrderStatus
  confirmed_at: DateTime | null
  submissions: SubmissionResponse[]
}

type DishInfo = {
  sku: SKU
  name: string
  workshop_id: Id
  popular: boolean
  cost_is_estimated: boolean
}

type SubmissionWindow = { opens_at: DateTime; closes_at: DateTime }
type Assessment = {
  mean_revenue_rub: Rubles | null
  mean_margin_rub: Rubles | null
  mean_waste_cost_rub: Rubles | null
  shortages: Record<SKU, number | null>
  requires_reason: boolean
  requires_unknown_risk_reason: boolean
}

type OrderOption = { quantities: Quantities; assessment: Assessment }
type PlanResponse = {
  order: OrderResponse
  branch_name: string
  as_of: DateTime
  data_version: string
  rules_version: string
  scenario_count: 20
  max_shortages: 2
  dishes: DishInfo[]
  workshops: Record<Id, string>
  submission_windows: Record<Id, SubmissionWindow | null>
  options: Record<OptionId, OrderOption>
  recommended_id: OptionId | null
  equivalent_ids: OptionId[]
  reason_code: ReasonCode
  option_id: OptionId
  assessment: Assessment
  warnings: string[]
  explanation: string
}

type PatchResponse = PlanResponse & {
  before: Assessment
  before_items: Record<SKU, PreviousItem>
}
```

- `order_id` остаётся постоянным. `version` — положительная целая редакция для записи. Правка увеличивает версию. Обновление расчёта меняет также `calculation_id`. `as_of` фиксирует срез данных.
- `lean` — «Меньше списаний», `balance` — «Баланс», `stock` — «Запас ходовых блюд». `recommended_id`, `equivalent_ids` и `reason_code` относятся к исходным вариантам. `option_id` — выбранный базовый вариант текущей редакции. При `recommended_id: null` отображайте причину.
- `submission_windows` задаёт окна подачи по цехам. `opens_at` включается, `closes_at` исключается. `null` означает, что окно не настроено.
- `assessment` оценивает текущий состав, `before` в PATCH — предыдущую редакцию. `mean_margin_rub` учитывает себестоимость всей партии. В ответе стенда `warnings` берётся из исходного расчёта. Для актуального риска используйте `assessment`.

### Обязательные обоснования при подтверждении

`shortages` содержит все ходовые SKU, включая обнулённые. Значение — число сценариев из 20, в которых была хотя бы одна нехватка до уценки, или `null` при неизвестном риске. Варианты и правки сравниваются на одних сценариях.

| Условие | Поле запроса подтверждения |
| --- | --- |
| Все риски известны и в пределах 2 из 20 | Достаточно `version` |
| `requires_reason: true`, хотя бы один ходовой SKU выше порога | `reason` |
| `requires_unknown_risk_reason: true`, риск хотя бы одного ходового SKU неизвестен | `unknown_risk_reason` |
| Оба флага истинны | Оба обоснования |

Каждое обоснование принимает до 2 000 символов. Обязательное обоснование остаётся непустым после удаления пробелов по краям. Само по себе `null` в денежных полях не добавляет причину или отказ в текущем контракте подтверждения. Допуск заказов с неполной себестоимостью в пилоте остаётся открытым.

### Статусы отправки заявок по цехам

| Статус | Смысл |
| --- | --- |
| `queued` | Заявка сохранена в очереди. |
| `sending` | Выполняется попытка отправки. |
| `registered` | Документ найден. `document_ref` может быть идентификатором 1С. Ссылку в интерфейсе показывайте при наличии URL. |
| `unknown` | Результат записи неизвестен. Сервер сверяет документ по прежнему ключу. |
| `failed` | Отказ или конфликт. Значение `error_code` относится к указанному цеху. |

Статусы цехов независимы и могут меняться при той же `order.version`. Регистрация документа, проведение и фактическая приёмка учитываются отдельно.

## Расширенный контракт плана поставки

Поля расширенного плана доступны на стенде. Порядок переноса правок на новый расчёт и полная история редакций описывают целевое поведение. Прогноз, факторы, каталог, время поставки и состав возвращаются одним снимком `order_id/version/calculation_id`. Чтение расширенного плана и PATCH используют сохранённые входы на `as_of`. При повторном открытии итога состав, названия блюд и цехов и плановое время берутся из снимка подтверждённой редакции. При отсутствии вспомогательных данных ответ остаётся `200`, а значения соответствующих полей — `null`. Статусы отправки обновляются через краткий GET по ID.

```ts
type ScreenDish = DishInfo & {
  category: string | null
  demand_units_per_day: number | null
  available_stock_units: Portions | null
  shelf_life_hours: number | null
}

type DishEstimate = {
  mean_shortage_units: number | null
  mean_waste_units: number | null
  explanation: string | null
}

type ScreenAssessment = Assessment & {
  mean_potential_revenue_rub: Rubles | null
  mean_lost_revenue_rub: Rubles | null
  dish_estimates: Record<SKU, DishEstimate>
}

type ScreenOption = { quantities: Quantities; assessment: ScreenAssessment }
type ComparisonPeriod = {
  days: 1 | 7 | 30
  start_date: LocalDate
  end_date: LocalDate
  demand_units_per_day: Record<SKU, number | null>
  ordered_units_per_day: Record<SKU, number | null>
}

type DemandFactor = {
  factor_id: Id
  kind: 'calendar' | 'weather' | 'payday' | 'event' | 'campaign' | 'offer' | 'social'
  name: string
  sku: SKU | null
  start_date: LocalDate
  end_date: LocalDate
  impact_units: number | null
}

type LastEdit = {
  before_version: number
  before_assessment: ScreenAssessment
  before_warnings: string[]
}

type OrderScreenResponse = Omit<PlanResponse, 'dishes' | 'options' | 'assessment'> & {
  data_mode: 'demo' | 'live'
  delivery_time: string | null
  delivery_times_by_workshop: Record<Id, string | null>
  dishes: ScreenDish[]
  options: Record<OptionId, ScreenOption>
  assessment: ScreenAssessment
  comparison_periods: ComparisonPeriod[]
  demand_factors: DemandFactor[] | null
  last_edit: LastEdit | null
}

type OrderScreenPatchResponse = OrderScreenResponse & {
  before: ScreenAssessment
  last_edit: LastEdit
}
```

Числа спроса, дефицита, списаний и исторических баз неотрицательны. Известный срок годности строго больше нуля. Потенциальная и недополученная выручка неотрицательны. Только оценка влияния фактора может менять спрос в обе стороны.

| Данные и сценарии | Поля и правила |
| --- | --- |
| Реквизиты поставки и выгрузка CSV | `branch_name`, `order.delivery_date`, `order.timezone`, `delivery_time`, `delivery_times_by_workshop`, `data_mode`. Время плановое, в формате `HH:mm` в часовом поясе филиала. Карта содержит ключ для каждого `workshop_id` из `dishes`, с `null` при неизвестном времени. В шапке `delivery_time` задано, если все цеха с ненулевыми порциями в текущем составе имеют одно известное время. В остальных случаях возвращается `null`. CSV формируется на клиенте из подтверждённых ненулевых порций с названиями блюд и цехов. Время каждой строки берётся из карты по цеху позиции, при `null` ячейка пустая. `data_mode: demo` маркирует синтетические данные. |
| Оценка вариантов заказа | `options`, `recommended_id`, `reason_code`, `option_id`. Потенциальная выручка при полном покрытии спроса равна ожидаемой плюс недополученная, когда все оценки известны. Цены соответствуют интервалам с учётом уценки. |
| Состав заказа и показатели по блюдам | `dishes` и `assessment.dish_estimates`. Спрос общий для вариантов, в шт./день. Остаток — годный к поставке, срок — часы для новой партии. Средние дефицит и списания относятся ко всему дню поставки. Количества, оценки позиций и карты базы покрывают все SKU, включая нулевые. Категория `null` отображается как «Без категории». Правила дневного дефицита приведены ниже. |
| Сравнение с историей спроса и заказов | Одно окно на каждый срок 1/7/30 дней. Общий конец — последний закрытый местный день до `order_date`, доступный на `as_of`. Даты включительные, длина равна `days`. Спрос сравнивается с историческим спросом по SKU, объём к заказу по категории — с суммой базовых объёмов её SKU. При `null` в базе заказов хотя бы одного SKU сравнение его категории недоступно. Правила усреднения приведены ниже. |
| Факторы спроса | Факторы известны на `as_of` и действуют на дату поставки. Даты действия включительные. `impact_units` — изменение прогнозного спроса в штуках со знаком за день `order.delivery_date`. Для заданного SKU это эффект на его спрос, при `sku: null` — суммарный эффект по ассортименту филиала. `0` означает нулевой эффект, `null` — отсутствие оценки. `demand_factors: null` — сведений нет, `[]` — применимых факторов нет. Выбор даты и добавление фактора доступны в локальном демо. В рабочем режиме экран показывает дату и факторы из снимка. |
| Ручные правки количества порций | Сравнивайте `order.quantities[sku]` с `options[option_id].quantities[sku]`. `9 → 0` — правка, `9 → 9` — исходная порция. При пересчёте сервер переносит расхождения с прежним выбранным вариантом для оставшихся SKU. |
| Проверка заказа и статусы заявок | `warnings` и `explanation` относятся к текущей редакции. `last_edit` хранит оценку и предупреждения до последнего PATCH текущего расчёта. В PATCH `before` равен `last_edit.before_assessment`; при новом расчёте `last_edit` сбрасывается до следующей правки. Итог использует `order.submissions` с текущими статусами. |

- **Дневной дефицит.** В каждом из `scenario_count` сценариев суммируются порции неудовлетворённого спроса за все интервалы дня поставки, включая интервалы после начала уценки. В каждом интервале учитываются порции выбранного состава, годные и доступные к этому времени, а также годные остатки и подтверждённые поступления. Каждая порция учитывается один раз. `mean_shortage_units` — среднее этих сумм по всем сценариям, включая сценарии с нулевым дефицитом. Если сценариев спроса нет или неизвестные остатки либо поступления мешают определить доступность порций, значение равно `null`. Для ходовых SKU `shortages` отдельно считает число сценариев с дефицитом до уценки.
- **Исторические базы.** Для каждого SKU и каждого окна оба средних рассчитываются по всем календарным дням от `start_date` до `end_date` включительно. Для спроса берётся оценка исторического спроса за каждый день. День с известным нулевым спросом даёт `0`, день без оценки делает `demand_units_per_day[sku]` равным `null` для всего окна. Для заказов берётся сумма подтверждённых порций SKU на каждую дату поставки. День с полными данными и без подтверждённых порций этого SKU даёт `0`. При неполных или отсутствующих данных по заказам хотя бы за один день `ordered_units_per_day[sku]` равно `null` для всего окна.

Для [аналитики правок](CONTRACTS.md#данные-для-аналитики-правок) в подтверждённом снимке сохраняются версия и расчёт, исходные порции выбранного варианта (`option_quantity`), порции рекомендованного системой варианта (`recommended_quantity`) и итог (`quantity`). Если автоматической рекомендации не было, `recommended_quantity` равен `null`. [Статистика](API_CONTRACTS.md#работа-с-рекомендациями) использует этот снимок. Хранение полной истории редакций входит в проект.

## Ошибки и восстановление

```ts
type RejectionResponse = { code: string; skus: SKU[]; workshop_id: Id | null }
type HttpError = { detail: string }
type ValidationError = { detail: { loc: (string | number)[]; msg: string; type: string }[] }
```

| HTTP | Коды и применение |
| --- | --- |
| `400`, `422` | Некорректный JSON или схема запроса. Для привязки ошибки к полю используйте `detail[].loc`, если ответ содержит список. |
| `401`, `403` | Нет сессии, неверные данные входа, ошибка CSRF либо `branch_access_denied`. |
| `404` | `order_not_found` или `branch_not_found`. |
| `409` | `plan_not_ready` для текущего плана. `plan_snapshot_unavailable` при чтении расширенного плана по известному ID заказа, для которого нет снимка. Экран показывает данные краткого GET по тому же ID, включая статус заказа и статусы отправки. Полный состав с названиями и CSV недоступны до получения снимка заказа. |
| `409` | `stale_version`, `order_confirmed`, `stale_plan`, `stale_assessment`. Перечитать тот же заказ и показать конфликт. |
| `409` | `window_closed`, `window_unconfigured`, `route_changed`, `routing_unavailable`. Показать указанный цех или SKU и причину отказа. |
| `422` | `risk_reason_required`, `unknown_risk_reason_required`. Подсветить нужное поле и указанные блюда. |
| `422` | `empty_order`, `unknown_sku`, `invalid_sku`, `invalid_quantity` и [ошибки маршрута или реквизитов](ONEC_SIMULATOR.md#подготовка-заявок). |
| `429`, `5xx` | Временный сбой. Расширенный контракт плана поставки допускает `503` при временной недоступности обязательного снимка. `Retry-After` при наличии задаётся в секундах или как HTTP-дата. |

- **GET.** При временном сбое оставьте последний снимок на экране. Повторяйте с увеличивающейся задержкой и учитывайте `Retry-After`, если он есть. При `401`, `403` и `404` автоматический повтор прекращается.
- **PATCH.** При таймауте, потере или неразбираемом ответе сохраните локальный ввод и исходный запрос. Сверьте вариант и порции по тому же ID. Если итог совпал, покажите полученную редакцию. Для черновика той же версии допустим повтор исходного запроса. Иной итог на новой версии требует разбора менеджером.
- **Подтверждение.** Сверьте кратким GET тот же ID и отправленную версию. `confirmed` означает, что заявки уже созданы. Для `draft` той же версии допустим повтор исходного запроса с прежними обоснованиями. Новую версию подтверждает менеджер.
- **Опрос.** При `queued`, `sending` или `unknown` выполняйте по одному краткому GET за раз. Фоновый опрос завершается, когда все заявки `registered` или `failed`. Сверку `unknown` выполняет сервер.

## Сквозной пример и проверки

Синтетический пример из [OpenAPI стенда](../../backend/api/manager-v1.json) проходит путь `plan → edit → edited → confirm → queued → partial`. «Баланс» предлагает 9 роллов. После правки на 8 версия увеличивается с 1 до 2, риск растёт с 2 до 3 случаев из 20, выручка снижается с `"3372.5000"` до `"3200.0000"`. Для версии 2 обязательно обоснование. При частичной отправке один цех может быть `registered`, другой — `unknown`.

```json
{"version":1,"option_id":"balance","quantities":{"roll":8}}
```

```json
{"version":2,"reason":"Ожидается снижение спроса"}
```

При проверке расширенного контракта плана поставки выполните следующие сценарии.

- Обнулить одну позицию и вернуть её к исходной порции. Обнулить весь состав, открыть проверку и получить `422 empty_order` при прямом подтверждении.
- Сравнить два цеха с разным временем. В шапке время отсутствует, в строках CSV указано время каждого цеха.
- Открыть сохранённый URL подтверждённого заказа после полуночи. Состав и CSV относятся к прежнему заказу. При `plan_snapshot_unavailable` доступны краткие статусы, CSV недоступен.
- Для окон 1/7/30 дней проверить полные данные с нулевым заказом, пропущенную оценку спроса и неполные данные по заказам. Для частичного снимка проверить `null` в справочных полях.
- В сценарии с дефицитом только после уценки проверить положительный дневной дефицит и нулевой счётчик случаев до уценки. При неизвестной доступности проверить `null` дневного дефицита. Для многодневного фактора проверить, что эффект относится только к дате поставки.
- Потерять ответ PATCH и подтверждения и восстановить состояние по тому же `order_id`.

```sh
docker compose exec -T api python -m django test backend.integration_tests.test_manager_contract backend.integration_tests.test_manager_flow
```

После реализации расширения обновите OpenAPI стенда, примеры, сгенерированные типы и HTTP-тесты.

```sh
bunx openapi-typescript@7.13.0 backend/api/manager-v1.json --default-non-nullable false -o frontend/src/api/manager-v1.d.ts
bunx oxfmt@0.81.0 frontend/src/api/manager-v1.d.ts
```
