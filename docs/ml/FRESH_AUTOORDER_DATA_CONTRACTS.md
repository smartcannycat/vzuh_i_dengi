# Техническая документация датаконтрактов (`fresh-autoorder-service`)

Документ фиксирует точные схемы входных данных из `vzuh-synth`, каноническую модель данных микросервиса, правила маппинга и 6 Data Quality Gates, структуру операционной БД (PostgreSQL) и спецификацию REST API (`/api/v1/*`).

---

## 1. Входные датаконтракты генератора `vzuh-synth` (фактическая схема)

Файлы располагаются в `data/synthetic/<scenario>/`, где `<scenario> ∈ {"base", "weak", "strong"}`, в форматах `.parquet` и `.csv`. Имена и типы сверены по [pipeline.py](../../synthetic_generator/src/vzuh_synth/pipeline.py), [catalog.py](../../synthetic_generator/src/vzuh_synth/catalog.py) и [calendar_vl.py](../../synthetic_generator/src/vzuh_synth/calendar_vl.py).

### 1.1. `dim_sku.{parquet,csv}` (77 строк, 11 колонок)

| Колонка | Тип (Polars/Arrow) | Допустимые значения / Описание | Использование в микросервисе |
| --- | --- | --- | --- |
| `sku_id` | `String` | `SKU_001` .. `SKU_077` | Первичный ключ SKU |
| `dept` | `String` (enum) | `TO_GO` (31 SKU) / `FACTORY` (46 SKU) | Роль `supplier_id` / цеха в MVP |
| `subcat` | `String` | 11 подкатегорий (`Роллы`, `Сеты и наборы`, `Боулы`, `Супы` и др.) | Иерархия для $W(h)$, лагов и холодного старта |
| `name` | `String` | Наименование из `sku_catalog_v1.csv` | Отображение в заказах и SHAP |
| `price_tier` | `String` (enum) | `premium_900+`, `mid_450_900`, `base_under_450` | Признак и опциональная стратификация CQR |
| `sku_thermal_profile` | `String` (enum) | `hot_soup`, `hot_main_baked`, `cold_fresh`, `walk_on_the_go` | Взаимодействия с погодой |
| `evening_discount_50` | `Boolean` | `True` (69 SKU) / `False` (6 тубусов, Кимчи, Кактуги) | Выбор $C_{o,\text{eff}}$ (`0.35 * c` vs `c`) |
| `unit_price_rub` | `Float64` | Полная розничная цена в рублях | Расчёт $C_u$ и конвертация в копейки |
| `unit_cost_rub` | `Float64` | Себестоимость в рублях (пропуски и выбросы заполнены) | Расчёт $C_u, C_{o,\text{eff}}$ |
| `cost_is_estimated` | `Boolean` | `True`, если себестоимость восстановлена/сглажена | Прозрачность/флаг в предупреждениях API |
| `launch_date` | `Date` | `2024-01-01` (49 базовых) или дата запуска (28 новинок) | Расчёт `sku_age_days` и ветки холодного старта |

### 1.2. `dim_calendar_features.{parquet,csv}` (1 096 строк, 20 колонок)

> Внутренние служебные поля `_holiday_tag` и `_is_maslenitsa` удаляются при экспорте в [pipeline.py](../../synthetic_generator/src/vzuh_synth/pipeline.py#L43). Колонки группы `actual_*` **категорически запрещены** для ML-контура.

| Колонка | Тип | Допустимые значения / Описание | Статус допуска в ML |
| --- | --- | --- | --- |
| `date` | `Date` | `2024-01-01` .. `2026-12-31` | Разрешено (ключ) |
| `dow` | `Int64` / `Int8` | `0` (Пн) .. `6` (Вс) | Разрешено |
| `is_weekend` | `Boolean` | Выходной/праздничный по производственному календарю РФ | Разрешено |
| `is_working_day_transfer` | `Boolean` | Рабочая суббота / перенос | Разрешено |
| `holiday_tier` | `String` | `none`, `super_peak`, `local_city_outdoor`, `commercial_gastro` | Разрешено |
| `holiday_phase` | `String` | `none`, `T-2`, `T-1`, `T0`, `T+1_dip`, `T+1_recovery` | Разрешено |
| `op_override` | `String` | `none`, `store_closed` (`01.01`), `no_evening_discount` (`31.12`) | Разрешено |
| `income_window` | `String` | `payday_main`, `mid_lull`, `advance`, `month_end_lean`, `neutral` | Разрешено |
| `payout_intensity_index` | `Float64` | `0.0 .. 1.0` | Разрешено |
| `is_shifted_payday_friday` | `Boolean` | Пятничный перенос выплат по ч. 8 ст. 136 ТК РФ | Разрешено |
| `days_since_major_payout` | `Int64` | Целое $\ge 0$ | Разрешено |
| `forecast_apparent_temp_max` | `Float64` | Зашумлённый 24ч прогноз $T_{\max}$ (°C) | Разрешено |
| `forecast_temp_delta_7d` | `Float64` | **Внимание:** в `weather.py` использует `actual_temp[t-1]` — в Feature Store отбрасывается и пересчитывается по закрытым датам | Пересчитывать в `features.py` |
| `forecast_precip_bucket` | `String` | `dry`, `drizzle_light`, `heavy_storm` | Разрешено |
| `forecast_wind_gust_alert` | `Boolean` | Прогноз порывов ветра $> 15$ м/с | Разрешено |
| `forecast_ice_snow_flag` | `Boolean` | Прогноз снега/гололёда | Разрешено |
| `actual_apparent_temp_max`, `actual_precip_sum`, `actual_wind_max`, `actual_ice_snow_flag` | `Float64` / `Boolean` | Фактическая погода Open-Meteo | **ЗАПРЕЩЕНО (Drop на входе / DQ-03)** |

### 1.3. `fact_daily_1c.{parquet,csv}` (58 570 строк, 24 колонки)

| Колонка | Тип | Описание и инварианты |
| --- | --- | --- |
| `date`, `sku_id` | `Date`, `String` | Составной ключ активного дня SKU (`date >= launch_date`) |
| `sku_age_days` | `Int32` | Число дней с запуска (`>= 1`) |
| `novelty_phase` | `String` | `launch_1_7d`, `decay_check_8_21d`, `mature_22d+` |
| `new_competitors_in_subcat` | `Int16` | Число других новинок подкатегории возрастом $\le 21$ дн. |
| `promo_type` | `String` | `none`, `price_cut_sku`, `dish_of_day_30`, `basket_threshold_gift` |
| `promo_discount_pct` | `Float64` | Доля скидки (`0.0 .. 1.0`, например `0.20`, `0.25`, `0.30`) |
| `promo_cooldown` | `Boolean` | `True` в дни `T+1..T+5` после акции длительностью $\ge 10$ дн. |
| `cannibalization_group_promo` | `Boolean` | Активна ли скидка на другой SKU этой подкатегории |
| `smm_event_type` | `String` | `none`, `organic_mention`, `new_sku_spotlight`, `promo_or_giveaway` |
| `qty_ordered` | `Int32` | Заказ исторического `AS-IS` менеджера (шт.) |
| `qty_received` | `Int32` | Фактическая приёмка ($\text{qty\_ordered} + \text{discrepancy}$) |
| `discrepancy` | `Int32` | Недовоз (`0`, `-1`, `-2`) |
| `delivery_delay_min` | `Int32` | Опоздание машины после `10:00` (мин; `> 120` исключается из обучения) |
| `qty_full_price` | `Int32` | Дневные продажи по базовой цене (`0` в дни с `promo_discount_pct > 0`) |
| `qty_promo` | `Int32` | Дневные продажи по промо (`10:00–21:00`) |
| `qty_markdown_50` | `Int32` | Вечерняя распродажа $-50\%$ (`21:00–22:00`; строго `0` для 8 исключений и `31.12`) |
| `revenue_rub` | `Float64` | Выручка за день с учётом всех скидок |
| `loyalty_discount_rub`, `discount_rub` | `Float64` | Скидка лояльности (~9% днём) и суммарная скидка |
| `qty_writeoff`, `cost_writeoff_rub` | `Int32`, `Float64` | Списания в `23:00` и их себестоимость |
| `is_stockout` | `Boolean` | Наблюдаемое обнуление полки до `21:00` |
| `last_sale_hour` | `Float64` (nullable) | Час последней дневной продажи (`[10.5, 20.95]`); `null` при `qty_full_price + qty_promo == 0` |

### 1.4. `ground_truth_latent.{parquet,csv}` (58 570 строк, 10 колонок — `EVALUATION_ONLY`)

Содержит: `date`, `sku_id`, `true_full_price_demand`, `true_markdown_demand`, `lost_sales_qty`, `lost_margin_rub`, `latent_traffic_shock`, `md_penalty_loss_rub`, `total_newsvendor_loss_rub`, `oracle_newsvendor_loss_rub`.  
**Контракт изоляции:** любой доступ к этим колонкам в контуре `ingestion/`, `ml/` или `optimizer/` запрещён. Таблица читается исключительно оффлайн-оценщиком (`evaluation.py`) при прогоне бэктеста.

---

## 2. Каноническая модель (7 сущностей) и маппинг адаптера

Адаптер `vzuh-synth` преобразует таблицы раздела 1 + конфигурацию филиала `branch_tukhachevskogo.yaml` в единые канонические сущности микросервиса (идентичные будущей интеграции с 1С):

| Каноническая сущность | Источник в `vzuh-synth` + `branch_profile.yaml` | Ключевые правила преобразования |
| --- | --- | --- |
| `dim_stores` | `branch_tukhachevskogo.yaml` | `store_id="tukhachevskogo_31"`, `city_id="vladivostok"`, `timezone="Asia/Vladivostok"`, `store_format="market_hub"`, `open_hour=10`, `close_hour=22`, `shelf_capacity_vol` (по умолчанию `null` / из конфига для стресс-тестов). |
| `dim_sku_economics` | `dim_sku` + конфиг `popular_skus` | `supplier_id = dept`, `retail_price = unit_price_rub`, `purchase_price = unit_cost_rub`, `alpha_md = 0.35`, `goodwill_penalty = 0.0`, `unit_volume = 1.0`, `display_min_qty = 0`, `shelf_life_hours = 24`. |
| `dim_supplier_constraints` | `branch_tukhachevskogo.yaml` | Для `TO_GO` и `FACTORY`: `lead_time_days = 1`, `cut_off_time = "14:00"`, `pack_size = 1`, `min_order_value_mov = 0.0` (переопределяется в What-If), `delivery_days_mask = 127` (ежедневно). |
| `dim_calendar_promo` | `dim_calendar_features` + промо-поля `fact_daily_1c` | Убираются `actual_*`, добавляется вычисляемый `is_maslenitsa`, прокидываются `holiday_tier/phase`, `payout_*`, `promo_*`, `smm_event_type`. |
| `ext_weather_forecast` | `forecast_*` из `dim_calendar_features` | `forecast_issued_date := date - lead_time_days`; строгий фильтр от `actual_*`. |
| `fact_deliveries_writeoffs` | `fact_daily_1c` | `store_open := (op_override != "store_closed")`, `qty_delivered := qty_received`, **`qty_sold_full_price := qty_full_price + qty_promo`**, `qty_markdown_sold := qty_markdown_50`, `qty_written_off_expired := qty_writeoff`. |
| `fact_sales_hourly` | Отсутствует в `vzuh-synth` (опциональна для 1С) | При `None` автоматически включается `OrderStatProfileEstimator` по `(last_sale_hour, qty_daytime)`. |

---

## 3. Спецификация Data Quality Gates (`DQ-01 .. DQ-06`)

```json
{
  "gate_code": "DQ-01",
  "severity": "WARN_ISOLATE",
  "failed_rows_cnt": 12,
  "failed_ratio": 0.0002,
  "action_taken": "MARKED_INVALID_TARGET",
  "sample_keys": [{"date": "2025-04-12", "sku_id": "SKU_014"}]
}
```

- **`DQ-01` (Материальный баланс дня):** `abs((qty_full_price + qty_promo) + qty_markdown_50 + qty_writeoff - qty_received) <= 0.02 * max(1, qty_received)`. При нарушении `is_valid_target = False`; если доля нарушений за дату $> 10\%$ — статус батча `BLOCKED_TRAIN`.
- **`DQ-02` (Экономика):** $p > c > 0$, $C_u > 0$, $C_{o,\text{eff}} > 0$, $0{,}05 \le q^* \le 0{,}98$ (в `SINGLE_STAGE_SALVAGE` также $v < c$). При нарушении SKU помечается `FALLBACK_ONLY`.
- **`DQ-03` (Защита от утечки):** наличие любой колонки из `FORBIDDEN_COLS` или `forecast_issued_date > target_date - lead_time_days` немедленно прерывает приём (`HTTP 422`, код ошибки `LEAKAGE_ATTEMPT`).
- **`DQ-04` (Причины списаний):** в режиме 1С принимаются только коды `EXPIRED` (`05 Списание TO GO`, `21 ТСП фабрика`). Неизвестные коды отклоняются.
- **`DQ-05` (Геометрия полки):** `pack_size >= 1` и $\sum \lceil \text{display\_min}_i / \text{pack\_size}_i \rceil \cdot \text{pack\_size}_i \cdot \text{unit\_volume}_i \le \text{shelf\_capacity\_vol}$. При нарушении — `RELAXED_MILP` (`Fallback Level 2`).
- **`DQ-06` (Непрерывность панели):** отсутствие `NULL` в продажах открытых дней с `qty_received > 0` (автозаполнение `0` с аудитом).

---

## 4. Схема операционной БД микросервиса (PostgreSQL)

Микросервис владеет 8 таблицами (политика хранения — **не менее 12 месяцев** для полного аудита расчётов):

| Таблица | Назначение | Ключевые колонки и ограничения |
| --- | --- | --- |
| `dq_audit_log` | Журнал проверок качества батчей | `id (PK)`, `run_id`, `gate_code`, `severity`, `failed_rows_cnt`, `failed_ratio`, `action_taken`, `created_at` |
| `hourly_profile_wh` | Версии внутридневного профиля $W(h)$ | `(profile_version, estimator_type, hierarchy_level, group_key, hour)` PK, `cum_share_w` $\in [0,1]$, `sample_size`, `window_start`, `window_end` |
| `model_registry_meta` | Метаданные ансамбля из 10/20 моделей | `model_version (PK)`, `backend` (`lightgbm`/`catboost`), `status` (`CHAMPION`/`CHALLENGER`/`ARCHIVED`), `train_start`, `train_end`, `backtest_nv_loss`, `fva_vs_baseline`, `artifact_uri`, `promoted_at` |
| `cqr_calibration_state` | Ежедневные лог-сдвиги CQR | `(cal_date, model_version, stratum_key, quantile_tau)` PK, `delta_cqr_log`, `n_cal_samples`, `empirical_coverage` |
| `order_runs` | Заголовок каждого расчёта | `run_id (PK)`, `idempotency_key (UNIQUE)`, `store_id`, `order_date`, `target_date`, `mode`, `dry_run`, `model_version`, `cal_date`, `snapshot_hash`, `solver_status`, `fallback_level`, `allocated_shelf_vol`, `latency_ms`, `created_at` |
| `order_items` | Строки заказа (для выбранного варианта) | `order_item_id (PK)`, `run_id (FK)`, `variant_id`, `supplier_id`, `sku_id`, `order_packs`, `pack_size`, `order_qty_units`, `order_cost_rub`, `cu_rub`, `co_rub`, `target_quantile_q`, `quantiles_json`, `guardrail_flag`, `shap_top3_json` |
| `committed_shelf_reservations` | Резерв витрины под подтверждённые заказы `LT >= 2` | `id (PK)`, `(store_id, target_date, supplier_id, run_id)` UNIQUE, `lead_time_days`, `reserved_volume`, `status` (`COMMITTED`/`RELEASED`) |
| `override_log` | Ручные правки закупщика (HITL) | `override_id (PK)`, `order_item_id (FK)`, `user_id`, `system_qty`, `manual_qty`, `reason_code`, `comment`, `created_at` |

---

## 5. Спецификация REST API (`/api/v1`)

### 5.1. Общие заголовки и коды ошибок

- **Заголовки:** `Authorization: Bearer <token>`, `X-Request-ID` (UUID), `Idempotency-Key` (обязателен для мутирующих `POST`).
- **Коды ответов:** `200 OK`, `202 Accepted` (асинхронное обучение/батч), `400 Bad Request` (невалидные даты/параметры), `401/403` (доступ), `409 Conflict` (конфликт `Idempotency-Key` с другим телом или попытка изменить подтверждённый заказ после Cut-off), `422 Unprocessable Entity` (нарушение DQ Gate с полем `dq_violations`), `503 Service Unavailable`.

### 5.2. Каталог эндпоинтов

| Метод | Путь | Назначение |
| --- | --- | --- |
| `POST` | `/api/v1/ingest/batch` | Загрузка данных из директории сценария `vzuh-synth` или Parquet/JSON батча + запуск `DQ-01..DQ-06` |
| `POST` | `/api/v1/orders/calculate` | Расчёт заказа для `(store_id, target_date)` в режиме `single_milp` или `three_variants` (`lean`/`balance`/`stock`), с поддержкой `dry_run` и `economics_override` |
| `POST` | `/api/v1/scenarios/generate` | Генерация 20 часовых сценариев спроса (`10:00–22:00`) и 3 вариантов в точном формате `backend/orders/models.py` (`Request`) |
| `POST` | `/api/v1/orders/batch-run` | Асинхронный расчёт по всем точкам/цехам |
| `GET` | `/api/v1/orders/{run_id}` | Получение результата расчёта, статусов MILP/Fallback, квантилей и SHAP |
| `GET` | `/api/v1/orders/export` | Выгрузка черновика в `.xlsx` или `.csv` |
| `POST` | `/api/v1/orders/{run_id}/commit` | Фиксация заказа и резервирование полки (`committed_shelf_reservations`) |
| `POST` | `/api/v1/orders/{order_item_id}/overrides` | Запись ручной правки (`reason_code ∈ {LOCAL_EVENT, EQUIPMENT_ISSUE, SUPPLIER_SHORTAGE, VISUAL_STOCK_CHECK, OTHER}`) |
| `POST` | `/api/v1/calibration/refresh` | Пересчёт сдвигов `CQR` на 30-дневном окне |
| `POST` | `/api/v1/training/trigger` | Пересчёт $W(h)$, переобучение ансамбля и проверка `Champion vs Challenger` |
| `GET` | `/api/v1/monitoring/metrics` | Агрегированные `NV_Loss`, `FVA`, `OSA vs q*`, `Override Rate`, статусы дрейфа |
| `GET` | `/health/live`, `/health/ready`, `/metrics` | Пробы готовности и метрики Prometheus |

### 5.3. Пример: `POST /api/v1/orders/calculate` (режим 3 вариантов)

**Запрос:**
```json
{
  "store_id": "tukhachevskogo_31",
  "order_date": "2026-11-30",
  "target_date": "2026-12-01",
  "supplier_ids": ["TO_GO", "FACTORY"],
  "mode": "three_variants",
  "dry_run": false,
  "force_recalculate": false,
  "include_shap": true,
  "economics_override": null
}
```

**Ответ (`200 OK`, фрагмент):**
```json
{
  "run_id": "9f8c2a10-4b3e-4c11-9d22-7a8e01f2b3c4",
  "status": "COMPLETED",
  "store_id": "tukhachevskogo_31",
  "order_date": "2026-11-30",
  "target_date": "2026-12-01",
  "data_version": "synth-base-2026-11-29",
  "model_version": "qgrid-lgbm-v1",
  "calibration_date": "2026-11-29",
  "solver_status": "OPTIMAL_MILP",
  "fallback_level": 1,
  "variants": {
    "lean": {"expected_nv_loss_rub": 4120.5, "total_units": 248},
    "balance": {"expected_nv_loss_rub": 3685.2, "total_units": 274},
    "stock": {"expected_nv_loss_rub": 3890.0, "total_units": 296}
  },
  "recommended_variant": "balance",
  "suppliers": [
    {
      "supplier_id": "TO_GO",
      "lead_time_days": 1,
      "cut_off_local": "14:00",
      "mov_rub": 0.0,
      "total_order_cost_rub": 12480.0,
      "mov_satisfied": true,
      "items": [
        {
          "order_item_id": "item-019",
          "sku_id": "SKU_019",
          "sku_name": "Калифорния Классик",
          "order_packs": 12,
          "pack_size": 1,
          "order_qty_units": 12,
          "purchase_price_rub": 99.16,
          "cu_rub": 399.2,
          "co_rub": 34.71,
          "target_quantile_q": 0.92,
          "forecast_quantiles": {"p05": 6.0, "p50": 10.0, "p85": 13.0, "p95": 15.0},
          "guardrail_flag": "NORMAL",
          "cold_start_mode": false,
          "top_shap_drivers": [
            {"feature": "same_dow_mean_4w", "impact_pct": 14.2, "label": "Стабильный спрос по вторникам"},
            {"feature": "payout_intensity_index", "impact_pct": 6.1, "label": "Начало зарплатного окна"},
            {"feature": "forecast_precip_bucket", "impact_pct": -2.4, "label": "Небольшие осадки"}
          ]
        }
      ]
    }
  ],
  "warnings": []
}
```

### 5.4. Пример: `POST /api/v1/scenarios/generate` (мост к `backend/orders/evaluate.py`)

Возвращает структуру, напрямую валидную для `evaluate_orders(request)` (целые копейки, `interval_starts` с `10:00` до `21:00`, ровно 3 `options` и 20 `scenarios`):

```json
{
  "branch_id": "tukhachevskogo_31",
  "delivery_date": "2026-12-01",
  "timezone": "Asia/Vladivostok",
  "data_version": "synth-base-2026-11-29",
  "opens_at": "10:00",
  "markdown_at": "21:00",
  "closes_at": "22:00",
  "interval_starts": ["10:00", "11:00", "12:00", "13:00", "14:00", "15:00", "16:00", "17:00", "18:00", "19:00", "20:00", "21:00"],
  "dishes": [
    {
      "sku": "SKU_019",
      "workshop": "TO_GO",
      "price_kopecks": 49836,
      "cost_kopecks": 9916,
      "popular": true,
      "discountable": true,
      "expires_at": "22:00"
    }
  ],
  "options": [
    {"id": "lean", "quantities": {"SKU_019": 10}},
    {"id": "balance", "quantities": {"SKU_019": 12}},
    {"id": "stock", "quantities": {"SKU_019": 14}}
  ],
  "scenarios": [
    {"id": "s01", "demand": {"SKU_019": [0, 0, 1, 0, 0, 1, 0, 1, 1, 1, 1, 0]}}
  ]
}
```
*(Примечание: при наличии нечётных цен в копейках для уценяемых блюд в `backend/orders` на этапе 2 активируется правило `(p + 1) // 2` согласно [AGENTS.md](../../AGENTS.md#L66).)*
