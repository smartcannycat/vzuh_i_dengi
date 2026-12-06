# Техническая документация датаконтрактов (`fresh-autoorder-service`)

Документ фиксирует точные схемы входных данных из `vzuh-synth`, каноническую модель данных микросервиса, правила маппинга и 6 Data Quality Gates, структуру операционной БД (PostgreSQL) и спецификацию REST API (`/api/v1/*`), согласованные с основным бэкендом `vzuh_i_dengi` ([CONTRACTS.md](../architecture/CONTRACTS.md), [BACKEND_LAYERS.md](../architecture/BACKEND_LAYERS.md)).

---

## 1. Входные датаконтракты генератора `vzuh-synth` (фактическая схема)

Файлы располагаются в `data/synthetic/<scenario>/`, где `<scenario> ∈ {"base", "weak", "strong"}`, в форматах `.parquet` и `.csv`. Имена и типы сверены по [pipeline.py](../../synthetic_generator/src/vzuh_synth/pipeline.py), [catalog.py](../../synthetic_generator/src/vzuh_synth/catalog.py) и [calendar_vl.py](../../synthetic_generator/src/vzuh_synth/calendar_vl.py).

### 1.1. `dim_sku.{parquet,csv}` (77 строк, 11 колонок)

| Колонка | Тип (Polars/Arrow) | Допустимые значения / Описание | Использование в микросервисе |
| --- | --- | --- | --- |
| `sku_id` | `String` | `SKU_001` .. `SKU_077` | Первичный ключ SKU |
| `dept` | `String` (enum) | `TO_GO` (31 SKU) / `FACTORY` (46 SKU) | Fallback для `workshop_id` при отсутствии `DishRoute` |
| `subcat` | `String` | **13 подкатегорий** (`Бенто`, `Боулы`, `Вжух-роллы`, `Горячее и вок`, `Завтраки`, `Корейские закуски`, `Поке`, `Роллы`, `Роллы в тубусе`, `Салаты`, `Сеты и наборы`, `Супы`, `Сэндвичи`) | Иерархия для $W(h)$, лагов и холодного старта |
| `name` | `String` | Наименование из `sku_catalog_v1.csv` | Отображение в заказах и SHAP |
| `price_tier` | `String` (enum) | `premium_900+`, `mid_450_900`, `base_under_450` | Признак и опциональная стратификация CQR |
| `sku_thermal_profile` | `String` (enum) | `hot_soup`, `hot_main_baked`, `cold_fresh`, `walk_on_the_go` | Взаимодействия с погодой |
| `evening_discount_50` | `Boolean` | `True` (69 SKU) / `False` (6 тубусов, Кимчи, Кактуги) | Выбор $C_{o,\text{eff}}$ (`0.35 * c` vs `c`) |
| `unit_price_rub` | `Float64` | Полная розничная цена в рублях | Конвертируется в `price_kopecks: int` через `Decimal` |
| `unit_cost_rub` | `Float64` | Себестоимость в рублях (пропуски и выбросы заполнены) | Конвертируется в `cost_kopecks: int` через `Decimal` |
| `cost_is_estimated` | `Boolean` | `True`, если себестоимость восстановлена/сглажена | Прозрачность/флаг в предупреждениях API |
| `launch_date` | `Date` | `2024-01-01` (49 базовых) или дата запуска (28 новинок) | Расчёт `sku_age_days` и ветки холодного старта (`availability_known = False` при `< 14` дн.) |

### 1.2. `dim_calendar_features.{parquet,csv}` (1 096 строк, 20 колонок)

> Внутренние служебные поля `_holiday_tag` и `_is_maslenitsa` удаляются при экспорте в [pipeline.py](../../synthetic_generator/src/vzuh_synth/pipeline.py#L43). Колонки группы `actual_*` **категорически запрещены** для ML-контура.

| Колонка | Тип | Допустимые значения / Описание | Обработка адаптером / Статус в ML |
| --- | --- | --- | --- |
| `date` | `Date` | `2024-01-01` .. `2026-12-31` | Разрешено (ключ) |
| `dow` | `Int64` / `Int8` | `0` (Пн) .. `6` (Вс) | Разрешено |
| `is_weekend` | `Boolean` | Выходной/праздничный по производственному календарю РФ | Разрешено |
| `is_working_day_transfer` | `Boolean` | Рабочая суббота / перенос | Разрешено |
| `holiday_tier` | `String` | `none`, `super_peak`, `local_city_outdoor`, `commercial_gastro` | Разрешено |
| `holiday_phase` | `String` | `none`, `T-2`, `T-1`, `T0`, `T+1_dip`, `T+1_recovery` | Разрешено |
| `op_override` | `String` | `none`, `store_closed` (`01.01`), `no_evening_discount` (`31.12`) | Разрешено (`31.12` отключает уценку для всех SKU) |
| `income_window` | `String` | `payday_main`, `mid_lull`, `advance`, `month_end_lean`, `neutral` | Разрешено |
| `payout_intensity_index` | `Float64` | `0.0 .. 1.0` | Разрешено |
| `is_shifted_payday_friday` | `Boolean` | Пятничный перенос выплат по ч. 8 ст. 136 ТК РФ | Разрешено |
| `days_since_major_payout` | `Int64` | Целое $\ge 0$ | Разрешено |
| `forecast_apparent_temp_max` | `Float64` | Зашумлённый 24ч прогноз $T_{\max}$ (°C) | Разрешено |
| `forecast_temp_delta_7d` | `Float64` | В [weather.py](../../synthetic_generator/src/vzuh_synth/weather.py#L170-L172) вычисляется как `fc_temp[t] - actual_temp[t-7:t].mean()`: **утечка возникает именно из-за дня `t-1`**, который до 14:00 ещё не закрыт | Отбрасывается адаптером и пересчитывается в `features.py` строго по закрытым дням $\le t - 2$ |
| `forecast_precip_bucket` | `String` | `dry`, `drizzle_light`, `heavy_storm` | Разрешено |
| `forecast_wind_gust_alert` | `Boolean` | Прогноз порывов ветра $> 15$ м/с | Разрешено |
| `forecast_ice_snow_flag` | `Boolean` | Прогноз снега/гололёда | Разрешено |
| `actual_apparent_temp_max`, `actual_precip_sum`, `actual_wind_max`, `actual_ice_snow_flag` | `Float64` / `Boolean` | Фактическая погода Open-Meteo | **Отбрасывается адаптером `VzuhSynthAdapter`** до попадания в канонический слой; в прямых батчах 1С вызывает `DQ-03 (HTTP 422)` |

### 1.3. `fact_daily_1c.{parquet,csv}` (58 570 строк, 24 колонки)

| Колонка | Тип | Описание и инварианты |
| --- | --- | --- |
| `date`, `sku_id` | `Date`, `String` | Составной ключ активного дня SKU (`date >= launch_date`) |
| `sku_age_days` | `Int32` | Число дней с запуска (`>= 1`) |
| `novelty_phase` | `String` | `launch_1_7d`, `decay_check_8_21d`, `mature_22d+` |
| `new_competitors_in_subcat` | `Int16` | Число других новинок подкатегории возрастом $\le 21$ дн. |
| `promo_type` | `String` | `none`, `price_cut_sku`, `dish_of_day_30`, `basket_threshold_gift` |
| `promo_discount_pct` | `Float64` | Доля скидки (`0.0 .. 1.0`). **Важно:** при `basket_threshold_gift` равна `0.0`, а продажи записаны в `qty_full_price` |
| `promo_cooldown` | `Boolean` | `True` в дни `T+1..T+5` после акции длительностью $\ge 10$ дн. |
| `cannibalization_group_promo` | `Boolean` | Активна ли скидка на другой SKU этой подкатегории |
| `smm_event_type` | `String` | `none`, `organic_mention`, `new_sku_spotlight`, `promo_or_giveaway` |
| `qty_ordered` | `Int32` | Заказ исторического `AS-IS` менеджера (шт.) |
| `qty_received` | `Int32` | Фактическая приёмка ($\text{qty\_ordered} + \text{discrepancy}$) |
| `discrepancy` | `Int32` | Недовоз (`0`, `-1`, `-2`) |
| `delivery_delay_min` | `Int32` | Опоздание машины после `10:00` (мин; `> 120` исключается из обучения) |
| `qty_full_price` | `Int32` | Дневные продажи по базовой цене (`0` при `promo_discount_pct > 0`, но содержит продажи в дни `basket_threshold_gift`) |
| `qty_promo` | `Int32` | Дневные продажи по ценовому промо (`10:00–21:00`) |
| `qty_markdown_50` | `Int32` | Вечерняя распродажа $-50\%$ (`21:00–22:00`; строго `0` для 8 исключений и `31.12`) |
| `revenue_rub` | `Float64` | Выручка за день с учётом всех скидок |
| `loyalty_discount_rub`, `discount_rub` | `Float64` | Скидка лояльности (~9% днём) и суммарная скидка |
| `qty_writeoff`, `cost_writeoff_rub` | `Int32`, `Float64` | Списания в `23:00` и их себестоимость |
| `is_stockout` | `Boolean` | Наблюдаемое обнуление полки до `21:00` |
| `last_sale_hour` | `Float64` (nullable) | Час последней дневной продажи (`[10.5, 20.95]`); `null` при `qty_full_price + qty_promo == 0` |

### 1.4. `ground_truth_latent.{parquet,csv}` (58 570 строк, 10 колонок — `EVALUATION_ONLY`)

Содержит: `date`, `sku_id`, `true_full_price_demand`, `true_markdown_demand`, `lost_sales_qty`, `lost_margin_rub`, `latent_traffic_shock`, `md_penalty_loss_rub`, `total_newsvendor_loss_rub`, `oracle_newsvendor_loss_rub`.  
**Контракт изоляции:** любой доступ к этим колонкам в контуре `ingestion/`, `ml/` или `optimizer/` запрещён и блокируется `DQ-03`. Таблица читается исключительно оффлайн-оценщиком (`evaluation.py`) при прогоне бэктеста.

---

## 2. Каноническая модель (7 сущностей) и маппинг адаптера

Единая терминология соответствует основному бэкенду `vzuh_i_dengi`: `branch_id` (`tukhachevskogo-31`), `delivery_date` (`T+1`), `workshop_id`. Адаптер `VzuhSynthAdapter` преобразует таблицы раздела 1 + профиль [branch_tukhachevskogo.yaml](../../fresh_autoorder/configs/branch_tukhachevskogo.yaml) в канонические сущности:

| Каноническая сущность | Источник в `vzuh-synth` + `branch_tukhachevskogo.yaml` | Ключевые правила преобразования |
| --- | --- | --- |
| `dim_branches` (`BranchProfile`) | `branch_tukhachevskogo.yaml` | `branch_id="tukhachevskogo-31"`, `city_id="vladivostok"`, `timezone="Asia/Vladivostok"`, `store_format="market_hub"`, `opens_at="10:00"`, `markdown_at="21:00"`, `closes_at="22:00"`. *Post-MVP / Optional:* `shelf_capacity_vol=null`. |
| `dim_sku_economics` (`SkuEconomics`) | `dim_sku` + `DishRoute` + конфиг `popular_sku_names` | `workshop_id`: в боевом контуре резолвится на `delivery_date` из `DishRoute` (для `vzuh-synth` — fallback на `dept`). Цены хранятся и передаются в копейках (`price_kopecks: int`, `cost_kopecks: int`), вычисление $C_u, C_{o,\text{eff}}$ выполняется в `Decimal`/копейках. `availability_known = (sku_age_days >= 14)` (новинки `< 14` дн. получают `false`). *Post-MVP / Optional:* `unit_volume=1.0`, `display_min_qty=0`. |
| `dim_workshop_constraints` (`WorkshopConstraint`) | `branch_tukhachevskogo.yaml` | Для `TO_GO` и `FACTORY`: `lead_time_days=1` (поставка `T+1`), `cut_off_time="14:00"`. *Post-MVP / Optional:* `pack_size=1`, `min_order_value_mov=0.0`, `delivery_days_mask=127`. |
| `dim_calendar_promo` (`CalendarRecord`) | `dim_calendar_features` + промо-поля `fact_daily_1c` | **На этапе адаптации** отбрасываются `actual_*` и сырой `forecast_temp_delta_7d`, добавляется вычисляемый `is_maslenitsa`, прокидываются `holiday_tier/phase`, `op_override`, `payout_*`, `promo_*`, `smm_event_type`. |
| `ext_weather_forecast` | `forecast_*` из `dim_calendar_features` | `forecast_issued_date := date - lead_time_days`. |
| `fact_deliveries_writeoffs` (`DailyFactRecord`) | `fact_daily_1c` | `store_open := (op_override != "store_closed")`, `qty_delivered := qty_received`. Поле дневных продаж до 21:00 называется **`qty_sold_daytime := qty_full_price + qty_promo`**, при этом **`qty_full_price`, `qty_promo` и `promo_type` сохраняются раздельно** (чтобы базовый расчёт и ML-контур корректно различали ценовое промо и `basket_threshold_gift`). |
| `fact_sales_hourly` | Отсутствует в `vzuh-synth` (опциональна для 1С) | При отсутствии автоматически включается `OrderStatProfileEstimator` по `(last_sale_hour, qty_sold_daytime)`. |

---

## 3. Спецификация Data Quality Gates (`DQ-01 .. DQ-06`)

```json
{
  "gate_code": "DQ-01",
  "passed": false,
  "severity": "WARN_ISOLATE",
  "failed_rows_cnt": 12,
  "failed_ratio": 0.0002,
  "action_taken": "MARKED_INVALID_TARGET",
  "details": {
    "sample_keys": ["2025-04-12:SKU_051"]
  }
}
```

- **`DQ-01` (Материальный баланс дня):** `abs(qty_sold_daytime + qty_markdown_50 + qty_writeoff - qty_received) <= 0.02 * max(1, qty_received)`. При нарушении `is_valid_target = False`; при доле нарушений за день $> 10\%$ обучение блокируется (`block_training = True`).
- **`DQ-02` (Экономика в целых копейках):** `price_kopecks > cost_kopecks > 0`, `cu_kopecks > 0`, `co_kopecks > 0`, $0{,}05 \le q^* \le 0{,}98$. Режим `SINGLE_STAGE_SALVAGE` ($v < c$) **не применяется** к 50%-й вечерней уценке «Вжух и Суши» (где у всех 69 уценяемых SKU $0{,}5p \ge c$); для них используется `EFFECTIVE_MARKDOWN_PENALTY` (`alpha_md = 0.35`) либо `TWO_STAGE_CLEARANCE`. При нарушении SKU помечается `FALLBACK_ONLY`.
- **`DQ-03` (Защита от утечки на каноническом слое):** проверяется **после** очистки `dim_calendar_features` адаптером `VzuhSynthAdapter`. Любое появление `actual_*`, `true_*`, `latent_traffic_shock`, `*_newsvendor_loss_rub` в `fact_daily_1c`, `dim_sku` или прямом 1С-батче, а также `forecast_issued_date > delivery_date - lead_time_days` немедленно отклоняется с `HTTP 422 (LEAKAGE_ATTEMPT)`.
- **`DQ-04` (Причины списаний):** допускаются только коды просрочки 24 ч (`EXPIRED`, `05 Списание TO GO`, `21 ТСП фабрика`). Неизвестные/нецелевые статьи отклоняются.
- **`DQ-05` (Геометрия полки — *Post-MVP / Optional* для лимита витрины):** `pack_size >= 1` и (когда задан `shelf_capacity_vol`) $\sum \lceil \text{display\_min}_i / \text{pack\_size}_i \rceil \cdot \text{pack\_size}_i \cdot \text{unit\_volume}_i \le \text{shelf\_capacity\_vol}$. При нарушении — `RELAXED_MILP`.
- **`DQ-06` (Непрерывность панели):** проверка отрицательных значений и `NULL`-sentinel `-1` в числовых полях, пропусков открытых рабочих дней в панели (`missing_dates`) и строго нулевых продаж/приёмки в закрытые дни (`store_closed`, `01.01`). Нарушившие строки изолируются в `invalid_target_keys`; при доле сбоев $> 10\%$ за день обучение блокируется (`block_training = True`).

---

## 4. Граница владения и схема БД микросервиса (PostgreSQL)

> [!IMPORTANT]
> **Разграничение ответственности (нет split-brain):** единственным владельцем заказов, версий, ручных правок, подтверждения и отправки заявок в 1С в системе «Вжух и Суши» является **Django-приложение** (`GET /api/v1/branches/{id}/plan`, `PATCH /api/v1/orders/{id}`, `POST /api/v1/orders/{id}/confirm`). Микросервис `fresh-autoorder-service` не хранит жизненный цикл заказа и не выставляет эндпоинты `/commit`. Таблица `committed_shelf_reservations` для `LT >= 2` выделена как опциональная для **Post-MVP / Standalone-режима**.

| Таблица | Статус | Назначение | Ключевые колонки и типы денег |
| --- | --- | --- | --- |
| `dq_audit_log` | MVP | Журнал проверок качества батчей | `id (PK)`, `run_id`, `gate_code`, `severity`, `failed_rows_cnt`, `failed_ratio`, `action_taken`, `created_at` |
| `hourly_profile_wh` | MVP | Версии внутридневного профиля $W(h)$ | `(profile_version, estimator_type, hierarchy_level, group_key, hour)` PK, `cum_share_w`, `sample_size`, `window_start`, `window_end` |
| `model_registry_meta` | MVP | Метаданные ансамбля из 10/20 моделей | `model_version (PK)`, `backend`, `status` (`CHAMPION`/`CHALLENGER`/`ARCHIVED`), `train_start`, `train_end`, `backtest_nv_loss_rub NUMERIC(12,2)`, `fva_vs_baseline_rub NUMERIC(12,2)`, `artifact_uri`, `promoted_at` |
| `cqr_calibration_state` | MVP | Ежедневные лог-сдвиги CQR | `(cal_date, model_version, stratum_key, quantile_tau)` PK, `delta_cqr_log`, `n_cal_samples`, `empirical_coverage` |
| `forecast_runs` | MVP | Лог вызовов ML-инференса / генерации сценариев (не заказы) | `run_id (PK)`, `idempotency_key (UNIQUE, NULLABLE)`, `branch_id`, `order_date`, `delivery_date`, `mode`, `dry_run`, `model_version`, `cal_date`, `snapshot_hash`, `solver_status`, `fallback_level`, `latency_ms`, `created_at` |
| `forecast_items` | MVP | Рассчитанные квантили, порции стратегий и SHAP | `id (PK)`, `run_id (FK)`, `variant_id`, `workshop_id`, `sku_id`, `order_qty_units`, `price_kopecks BIGINT`, `cost_kopecks BIGINT`, `cu_kopecks BIGINT`, `co_kopecks BIGINT`, `target_quantile_q`, `quantiles_json`, `guardrail_flag`, `availability_known`, `shap_top3_json` |
| `feedback_override_log` | MVP | Пассивный журнал правок, передаваемых из Django для расчёта FVA | `override_id (PK)`, `branch_id`, `delivery_date`, `sku_id`, `order_version`, `system_qty`, `manual_qty`, `reason`, `created_at` |
| `committed_shelf_reservations` | Post-MVP / Standalone | Резерв витрины под `LT >= 2` (не используется при `LT = 1` в «Вжух и Суши») | `id (PK)`, `(branch_id, delivery_date, workshop_id, run_id)` UNIQUE, `lead_time_days`, `reserved_volume`, `status` |

---

## 5. Спецификация REST API (`/api/v1`)

### 5.1. Общие заголовки, идемпотентность и коды ошибок

- **Заголовки:** опциональный `Authorization: Bearer <token>` (при заданном `ML_API_TOKEN`), `X-Request-ID` (UUID, автоматически генерируется и возвращается в ответе).
- **`Idempotency-Key` и `dry_run` / `force_recalculate`:**
  - `Idempotency-Key` обязателен для мутирующих `POST` с `dry_run = false`.
  - При `dry_run = true` (What-If / превью) запись в `forecast_runs` / `forecast_items` не выполняется и `Idempotency-Key` **не требуется**.
  - Повторный запрос с тем же `Idempotency-Key` и совпадающим телом возвращает сохранённый результат (`200 OK`); с отличающимся телом — `409 Conflict`. При `force_recalculate = true` должен передаваться новый `Idempotency-Key` (повторный ключ отклоняется с `409 Conflict`).
  - Передача `source_dir` с попыткой выхода за пределы `data_dir` (Path Traversal) отклоняется с `400 Bad Request` (`INVALID_CONFIGURATION`).
- **Внутренние пробы сервиса:** `/health/live`, `/health/ready` (проверяет подключение к `ml-db` через `ping()` и возвращает `503` при сбое БД), `/metrics` (Prometheus-формат) и Playground `/` + `/api/v1/demo/summary` работают на порту ML-контейнера (`:8001`) и не пересекаются с `/api/health` Django.
- **Коды ответов:** `200 OK`, `400 Bad Request`, `401 Unauthorized`, `404 Not Found`, `409 Conflict`, `422 Unprocessable Entity` (с полем `details`), `503 Service Unavailable`.

### 5.2. Каталог эндпоинтов

| Метод | Путь | Назначение |
| --- | --- | --- |
| `POST` | `/api/v1/ingest/batch` | Загрузка данных сценария `vzuh-synth` (через очищающий адаптер) или прямого 1С-батча + запуск `DQ-01..DQ-06` |
| `POST` | `/api/v1/scenarios/generate` | Генерация **20 часовых сценариев спроса (`10:00–22:00`)** и 3 наборов порций (`lean`/`balance`/`stock`) в точном формате `backend/orders/models.py` (`Request`) |
| `POST` | `/api/v1/orders/calculate` | Расчёт вариантов/оптимума MILP, квантилей и SHAP по `(branch_id, delivery_date)` с поддержкой `dry_run` и `economics_override` (`dict[sku_id, {price_kopecks, cost_kopecks, goodwill_penalty_kopecks}]`). **Не выбирает `recommended_id`** — рекомендацию определяет серверный `evaluate_orders()` |
| `POST` | `/api/v1/forecast/predict` | Облегчённый ML-прогноз по `adapters.forecast` (дневной спрос, квантили, `availability_known`, `warnings`) |
| `POST` | `/api/v1/orders/batch-run` | Последовательный пакетный расчёт по списку филиалов (`branch_ids`, с изоляцией сбоев в `failures`) |
| `GET` | `/api/v1/runs/{run_id}` | Получение сохранённого расчёта, статусов MILP/Fallback, квантилей и SHAP |
| `POST` | `/api/v1/feedback/overrides` | Пассивный приём факта ручной правки из Django (`branch_id`, `delivery_date`, `sku_id`, `system_qty`, `manual_qty`, `reason`) для расчёта FVA |
| `POST` | `/api/v1/calibration/refresh` | Пересчёт сдвигов `CQR` на 30-дневном окне |
| `POST` | `/api/v1/training/trigger` | Пересчёт $W(h)$, переобучение ансамбля и проверка `Champion vs Challenger` |
| `GET` | `/api/v1/monitoring/metrics` | Агрегированные метрики чемпиона (`champion_nv_loss_rub`, `champion_fva_vs_baseline_rub`), `mean_cqr_coverage`, `total_runs`, `total_forecast_items`, `override_events`, `override_rate` (онлайн-расчёт флагов `detect_drift` запланирован следующим шагом) |
| `GET` | `/`, `/api/v1/demo/summary` | Веб-Playground UI и JSON-сводка артефактов бэктеста (`fva_{base,weak,strong}.json`) |
| `GET` | `/health/live`, `/health/ready`, `/metrics` | Внутренние пробы готовности контейнера ML-сервиса и метрики Prometheus (`:8001`) |

### 5.3. Пример: `POST /api/v1/orders/calculate` (копейки/строки, без `recommended_variant`)

**Запрос:**
```json
{
  "branch_id": "tukhachevskogo-31",
  "order_date": "2026-11-30",
  "delivery_date": "2026-12-01",
  "workshop_ids": ["TO_GO", "FACTORY"],
  "dish_routes": {"SKU_051": "TO_GO"},
  "mode": "three_variants",
  "dry_run": false,
  "force_recalculate": false,
  "include_shap": true,
  "economics_override": null
}
```

**Ответ (`200 OK`, фрагмент — выбор рекомендации остаётся за `backend/orders/evaluate_orders`):**
```json
{
  "run_id": "9f8c2a10-4b3e-4c11-9d22-7a8e01f2b3c4",
  "status": "COMPLETED",
  "branch_id": "tukhachevskogo-31",
  "order_date": "2026-11-30",
  "delivery_date": "2026-12-01",
  "data_version": "synth-base-2026-11-29",
  "model_version": "qgrid-lgbm-v1",
  "calibration_date": "2026-11-29",
  "solver_status": "OPTIMAL_MILP",
  "fallback_level": 1,
  "variants": {
    "lean": {"expected_nv_loss_rub": "4120.50", "total_units": 248},
    "balance": {"expected_nv_loss_rub": "3685.20", "total_units": 274},
    "stock": {"expected_nv_loss_rub": "3890.00", "total_units": 296}
  },
  "workshops": [
    {
      "workshop_id": "TO_GO",
      "lead_time_days": 1,
      "cut_off_local": "14:00",
      "total_order_cost_rub": "12480.00",
      "items": [
        {
          "sku_id": "SKU_051",
          "sku_name": "Калифорния Классик",
          "workshop_id": "TO_GO",
          "order_qty_units": 12,
          "price_kopecks": 49836,
          "cost_kopecks": 9916,
          "cu_kopecks": 39920,
          "co_kopecks": 3471,
          "target_quantile_q": 0.92,
          "forecast_quantiles": {"p05": 6.0, "p50": 10.0, "p85": 13.0, "p95": 15.0},
          "guardrail_flag": "NORMAL",
          "availability_known": true,
          "cold_start_mode": false,
          "top_shap_drivers": [
            {"feature": "trend_vs_anchor", "impact_pct": 14.2, "label": "Тренд за 14 дн. к базе дня недели"},
            {"feature": "payout_intensity_index", "impact_pct": 6.1, "label": "Период выплат (ЗП / аванс)"},
            {"feature": "forecast_drizzle", "impact_pct": -2.4, "label": "Прогноз небольших осадков"}
          ]
        }
      ]
    }
  ],
  "warnings": []
}
```

### 5.4. Пример: `POST /api/v1/scenarios/generate` (мост к `backend/orders/evaluate.py`)

Поддерживает параметр **`backend_contract: "v1_legacy" | "v2_target"`** (по умолчанию управляется `ML_BACKEND_CONTRACT=v1_legacy` для совместимости с текущей веткой основного бэкенда):
- **`v1_legacy`:** формирует словарь `dishes` со строгими ключами `backend/orders/validation.py` (без поля `availability_known`) и округляет нечётные в копейках цены уценяемых блюд вверх до ближайшего чётного (`p + (p % 2)` — то есть `+1` копейка к полной цене), чтобы пройти текущую валидацию `price_kopecks % 2 == 0` без правок `backend/orders/`. Оценка вечерней уценки на `21:00` опирается на исторический спрос после `21:00`.
- **`v2_target`:** сохраняет точные нечётные `price_kopecks` (под правило `(p + 1) // 2`) и выставляет `availability_known: false` для новинок (`cold_start_mode == true` / `< 14` дн. истории).
- В день отмены вечерней скидки (`op_override == "no_evening_discount"`, т.е. `31.12`) адаптер в обоих контрактах принудительно выставляет **`discountable: false`** для всех блюд (и `co_kopecks = cost_kopecks`), так как `markdown_at` в `evaluate.py` фиксирован на `"21:00"`.

```json
{
  "branch_id": "tukhachevskogo-31",
  "delivery_date": "2026-12-01",
  "timezone": "Asia/Vladivostok",
  "data_version": "synth-base-2026-11-29",
  "opens_at": "10:00",
  "markdown_at": "21:00",
  "closes_at": "22:00",
  "interval_starts": ["10:00", "11:00", "12:00", "13:00", "14:00", "15:00", "16:00", "17:00", "18:00", "19:00", "20:00", "21:00"],
  "dishes": [
    {
      "sku": "SKU_051",
      "workshop": "TO_GO",
      "price_kopecks": 49836,
      "cost_kopecks": 9916,
      "popular": true,
      "discountable": true,
      "availability_known": true,
      "expires_at": "22:00"
    }
  ],
  "options": [
    {"id": "lean", "quantities": {"SKU_051": 10}},
    {"id": "balance", "quantities": {"SKU_051": 12}},
    {"id": "stock", "quantities": {"SKU_051": 14}}
  ],
  "scenarios": [
    {"id": "s01", "demand": {"SKU_051": [0, 0, 1, 0, 0, 1, 0, 1, 1, 1, 1, 2]}}
  ]
}
```
