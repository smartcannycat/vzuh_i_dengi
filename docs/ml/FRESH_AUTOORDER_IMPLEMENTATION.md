# Детальное описание реализации микросервиса `fresh-autoorder-service`

Документ описывает внутреннюю архитектуру, алгоритмы каждого слоя, интеграцию с `vzuh-synth` и `backend/orders`, а также пошаговый план разработки микросервиса `fresh-autoorder-service`.

---

## 1. Место микросервиса в архитектуре и поток данных

Микросервис работает в изолированном Docker-стеке (`fresh_autoorder/compose.yaml`, порт `8001`, своя БД `ml-db`) как ML-поставщик сценариев, прогнозов и квантильных оценок для основного Django-приложения (`vzuh_i_dengi`). **Единственным владельцем заказов, версий, правок, подтверждения и отправки в 1С остаётся Django** ([BACKEND_LAYERS.md](../architecture/BACKEND_LAYERS.md)).

```mermaid
flowchart LR
    Synth["vzuh-synth (Parquet/CSV)"] -->|Очищающий адаптер| Ingest["Ingestion & DQ Engine (DQ-01..06)"]
    ERP["1С:УНФ / ККТ (через Django)"] -->|Канонический батч| Ingest
    Ingest --> FeatureStore["LT-Safe Feature Store (Python)"]
    Ingest --> TargetBuilder["Target Builder + W(h) + Uncensoring"]
    TargetBuilder --> Trainer["Quantile Grid GBDT (20 моделей)"]
    FeatureStore --> Trainer
    FeatureStore --> Inference["Online Inference + CQR Calibrator"]
    Trainer -->|Артефакты + Сдвиги| Inference
    Inference --> MILP["HiGHS MILP + 3 варианта + Fallback"]
    Inference --> Scenarios["20 Hourly Scenarios Builder"]
    MILP -->|Варианты и SHAP| CoreAPI["Django API (adapters.forecast)"]
    Scenarios -->|Request + копейки| OrdersCalc["backend/orders/evaluate_orders"]
    CoreAPI -->|События правок для FVA| Feedback["POST /api/v1/feedback/overrides"]
    GT["ground_truth_latent (только бэктест)"] -.->|Изолированный расчёт FVA| Eval["Offline Backtest & FVA"]
    MILP -.-> Eval
```

---

## 2. Принципы кода и структура модулей (DDD + Clean Architecture)

- **Тонкие контроллеры (`api/`):** FastAPI-роутеры принимают HTTP-запрос, извлекают контейнер зависимостей из `app.state.container`, проверяют безопасность `source_dir` (защита от Path Traversal) и делегируют вычисления в `Application Service`. CPU-тяжёлые операции инференса, SHAP и HiGHS MILP вынесены в `asyncio.to_thread` без блокировки event loop.
- **Dependency Injection (`__init__`):** сервисы уровня `application/` получают загрузчики, оценщики $W(h)$, модели и солвер через конструктор по `Protocol`-интерфейсам.
- **Чистый домен (`domain/`):** `@dataclass(frozen=True)` сущности (`BranchProfile`, `WorkshopConstraint`, `SkuEconomics`, `CalendarRecord`, `DailyFactRecord`, `EconomicsSnapshot`) без зависимостей от FastAPI, SQLAlchemy и LightGBM. Все денежные поля на границах — целые `*_kopecks: int` и Decimal-строки.
- **Плоский, линейный код и единая терминология проекта:** `branch_id` (`tukhachevskogo-31`), `delivery_date`, `order_date`, `workshop_id`, `qty_sold_daytime`.

### Структура каталога микросервиса

```text
fresh_autoorder/
├── pyproject.toml                   # Зависимости, ruff (line-length=88), mypy, pytest
├── Dockerfile
├── compose.yaml                     # Автономный стек: ml-autoorder (:8001) + ml-db (postgres:17)
├── configs/
│   ├── branch_tukhachevskogo.yaml   # branch_id: tukhachevskogo-31, цехи TO_GO/FACTORY, alpha_md=0.35
│   ├── training_default.yaml        # Сетка квантилей, пресеты LGBM/CB, пороги CQR и MILP
│   └── scenarios_variants.yaml      # Параметры стратегий lean / balance / stock
├── app/
│   ├── main.py                      # FastAPI ASGI entrypoint, обработчики FreshAutoorderError
│   ├── core/
│   │   ├── settings.py              # ServiceSettings (ENV)
│   │   └── errors.py                # FreshAutoorderError -> HTTP 400/409/422
│   ├── domain/
│   │   ├── entities.py              # @dataclass: BranchProfile, SkuEconomics, DailyFactRecord и др.
│   │   ├── economics.py             # Чистые функции в копейках/Decimal: Cu, Co_eff, (p+1)//2, LT_safe
│   │   └── ports.py                 # Protocol-интерфейсы (DatasetLoaderPort, DQValidatorPort и др.)
│   ├── dq/
│   │   └── gates.py                 # 6 Data Quality Gates (DQ-01..DQ-06) + FORBIDDEN_COLUMNS
│   ├── ml/
│   │   ├── target.py                # qty_sold_daytime, маска валидности, Uncensoring, sample_weight
│   │   ├── profile_wh.py            # OrderStatProfileEstimator (по last_sale_hour) + HourlyReceiptsProfileEstimator
│   │   ├── features.py              # LT_safe, календарь (+Масленица), пересчёт temp_delta_7d (<= t-2), лаги
│   │   ├── quantile_gbdt.py         # Anchor-Residual (20 квантилей LightGBM/CatBoost) + Rearrangement
│   │   ├── cqr.py                   # Rolling 30-дневный CQR + страты (dept/COLD_START)
│   │   ├── scenarios.py             # Мост в 20 сценариев (v1_legacy / v2_target, 31.12, 21:00 уценка)
│   │   ├── explain.py               # SHAP TreeExplainer на целевом q* (топ-3 фактора) + русские метки
│   │   ├── evaluation.py            # Rolling-Origin CV, FVA-лестница (L0..L8), изолированный отчёт
│   │   └── backtest_fva.py          # Полный оффлайн-прогон CV 2025 + Holdout 2026
│   ├── optimizer/
│   │   ├── highs_milp.py            # Разреженный HiGHS MILP (scipy.optimize.milp) + soft-slack
│   │   ├── variants.py              # Расчёт 3 вариантов (lean / balance / stock) без выбора recommended_id
│   │   ├── fallback.py              # 3-уровневый каскад: OPTIMAL_MILP -> RELAXED/QUANTILE_ROUND -> BASELINE
│   │   └── shelf_reserve.py         # Post-MVP / Standalone: резерв полки при LT >= 2
│   ├── infrastructure/
│   │   ├── config_loader.py         # Загрузчик YAML (PyYAML + stdlib fallback)
│   │   ├── adapters/
│   │   │   ├── vzuh_synth.py        # Адаптер Parquet/CSV с очисткой actual_* и поддержкой DishRoute
│   │   │   └── onec_ingest.py       # Адаптер канонических таблиц 1С (Фаза 2)
│   │   ├── db/                      # SQLAlchemy 2.0 async + PostgreSQL 17 + Alembic
│   │   └── storage.py               # Локальные артефакты (artifacts/models) / S3 + MLflow (Фаза 2)
│   ├── application/                 # Use-cases: asyncio.to_thread (calculate/scenarios/predict), sync (ingest/train/calibrate)
│   └── api/
│       ├── health.py                # Внутренние пробы /health/live, /health/ready (ping БД)
│       ├── demo.py                  # Playground UI (/) и /api/v1/demo/summary
│       └── v1/                      # Тонкие async-роутеры /api/v1/* и Pydantic v2 схемы
└── tests/
    ├── unit/                        # Экономика (копейки), DQ Gates, settings, W(h), Rearrangement
    ├── leakage/                     # Защита от actual_*/gt, LT_safe, temp_delta_7d (<= t-2)
    ├── property/                    # 500+ конфигураций HiGHS MILP + Fallback
    ├── contract/                    # REST API, Idempotency-Key, T+1 за горизонтом, evaluate_orders()
    └── backtest/                    # Интеграционные smoke-тесты rolling 30d CQR и дискретного NV
```

---

## 3. Ключевые алгоритмы и детали реализации

### 3.1. Адаптер `VzuhSynthAdapter` и изоляция утечек

Загрузчик [vzuh_synth.py](../../fresh_autoorder/app/infrastructure/adapters/vzuh_synth.py) при чтении `data/synthetic/<scenario>/`:
1. Проверяет `dim_sku` и `fact_daily_1c` на отсутствие любых запрещённых колонок (`actual_*`, `true_*`, `latent_traffic_shock`, `*_newsvendor_loss_rub`, `lost_*`, `md_penalty_loss_rub`) — при наличии выбрасывает `LeakageAttemptError`.
2. В `dim_calendar_features` **явно отбрасывает** `actual_*` и сырой `forecast_temp_delta_7d` при конвертации в `CalendarRecord`, так что к моменту проверки `DQ-03` канонический слой гарантированно чист.
3. Вычисляет `qty_sold_daytime = qty_full_price + qty_promo`, сохраняя раздельно `qty_full_price`, `qty_promo` и `promo_type` (для корректной обработки `basket_threshold_gift`).
4. Поддерживает передачу `dish_routes: Mapping[str, str] | None` (резолв `workshop_id` на `delivery_date` из `DishRoute` с fallback на `dept` для `vzuh-synth`), конвертирует цены/себестоимости в целые копейки (`rub_to_kopecks`), проставляет `popular` по `popular_sku_names` и `availability_known` (`False` при `< 14` дн. истории).

### 3.2. Честная оценка профиля $W(h)$ без почасовых чеков (`OrderStatProfileEstimator`)

В чистые дни (`is_stockout == False`, `delivery_delay_min == 0`, $S_{i,t} = \text{qty\_sold\_daytime}_{i,t} \ge 1$) час последней покупки $h_{\text{last}}$ — это максимум $S$ независимых продаж с внутридневной CDF $W(h)$ на $[10{,}0;\ 21{,}0]$:
$$P(h_{\text{last}} \le h \mid S) = W(h)^S.$$

Строго внутри `Train`-окна для каждого часа $h \in \{11, \dots, 20\}$ решается бисекцией уравнение:
$$\frac{1}{M}\sum_{m=1}^{M} w^{S_m} = \frac{1}{M}\sum_{m=1}^{M} \mathbb{I}(h_{\text{last}, m} \le h),$$
после чего применяется изотоническая проекция (Pool Adjacent Violators) по $h$. Иерархия групп: `(workshop_id, subcat, is_weekend)` $\to$ `(workshop_id, subcat)` (при $\ge 150$ чистых наблюдений в `Train`) $\to$ `(workshop_id)` $\to$ весь филиал; границы торгового дня (`opens_at`, `markdown_at`) читаются динамически из `BranchProfile`. При наличии `fact_sales_hourly` включается `HourlyReceiptsProfileEstimator`.

### 3.3. Безопасный сдвиг $\text{LT}_{\text{safe}}$ и очистка метео-признаков

1. При `cut_off_time = "14:00" < closes_at = "22:00"` и `lead_time_days = 1`: $\text{LT}_{\text{safe}} = 2$. Все лаги и скользящие окна опираются строго на даты $\le \text{delivery\_date} - 2$.
2. В `features.py` `temp_delta_7d` вычисляется заново как разница `forecast_apparent_temp_max[t]` и среднего за закрытые дни $\le t - 2$ (устраняя утечку дня $t - 1$ в исходном `forecast_temp_delta_7d` генератора).
3. Признак Масленицы (`is_maslenitsa`, 7 дней перед Великим постом) вычисляется алгоритмически по православному календарю.

### 3.4. Реализация `HiGHS MILP`, 3 стратегий и 20 сценариев

- **MILP (`scipy.optimize.milp`):** решает целочисленную задачу с `N + 2NK` переменными (`77 × 20` решается за `10–40 мс`). Ограничения `MOV`, `PackSize`, `DisplayMin`, `ShelfCapacity` поддерживаются в матрице как опциональные (*Post-MVP / Optional* для пилота с `pack_size=1`). В режиме `RELAXED_MILP` используются отдельные slack-переменные MOV на каждый цех и мягкий slack для `display_min_qty` в единой рублёвой шкале.
- **3 стратегии (`lean` / `balance` / `stock`):** вычисляются изменением `cu_multiplier` / `goodwill_penalty` без переобучения GBDT. Итоговый выбор `recommended_id` **не делается** на стороне ML-сервиса — он остаётся за `backend/orders/evaluate_orders()`.
- **Мост в 20 сценариев (`/api/v1/scenarios/generate`):**
  1. Берёт 20 откалиброванных квантилей ($\tau_s = (s - 0{,}5)/20$) с линейной экстраполяцией крайних хвостов и раскладывает суточный спрос по часам `[opens_at..markdown_at)` согласно $\Delta W(h)$ с сохранением точной целочисленной суммы; последний слот `21:00–22:00` оценивается по историческому спросу вечерней уценки (`0` в дни без уценки).
  2. Поддерживает `backend_contract = "v1_legacy" | "v2_target"`: формирует `dishes` с целыми `price_kopecks`, `cost_kopecks`, `workshop` (из `DishRoute` или `dept`), в `v1_legacy` округляет нечётные уценяемые цены до `p + (p % 2)` и не добавляет `availability_known`; в `v2_target` сохраняет точные нечётные копейки и выставляет `availability_known = False` для новинок (`< 14` дн.). Для `31.12` (`op_override == "no_evening_discount"`) в обоих режимах ставится **`discountable = False`** для всех блюд.
  3. Проверяет готовую структуру валидатором [backend/orders/validation.py](../../backend/orders/validation.py) в интеграционных тестах.

### 3.5. Реализация 3-уровневого Fallback

1. **Level 1 (`OPTIMAL_MILP`):** штатный `scipy.optimize.milp` (`time_limit = 3.0s`).
2. **Level 2 (`RELAXED_MILP` $\to$ `QUANTILE_ROUND`):** повторный запуск со slack-переменными или округление квантиля $q^*_i$ до `PackSize_i`.
3. **Level 3 (`BASELINE_FALLBACK`):** 4-недельные среднее и СКО аналогичного дня недели + нормальный квантиль $q^*_i$.

---

## 4. Изолированный Docker-стек и пошаговый план разработки

### 4.1. Изолированный Docker-стек (`fresh_autoorder/compose.yaml`)

Микросервис имеет собственное изолированное Docker-окружение (Database-per-Service), не затрагивающее корневой [compose.yaml](../../compose.yaml) и CI основного репозитория:
- [fresh_autoorder/compose.yaml](../../fresh_autoorder/compose.yaml) поднимает контейнер `ml-autoorder` (порт `8001`, read-only монтирование `../data:/app/data:ro`, `./configs:/app/configs:ro`, `./alembic.ini:/app/alembic.ini:ro`, bind-mount артефактов `./artifacts:/app/artifacts`) и изолированную БД `ml-db` (`postgres:17-alpine`, том `ml_pgdata`).
- При совместном запуске с основным стеком Django `api` обращается к микросервису по HTTP (`http://ml-autoorder:8001/api/v1/...`).

### 4.2. Итеративный план написания кода

| Итерация | Что реализуем | Проверка готовности |
| --- | --- | --- |
| **1. Каркас, адаптер `vzuh-synth`, DQ и экономика (Выполнено)** | `domain/`, `infrastructure/adapters/vzuh_synth.py`, `dq/gates.py`, `branch_tukhachevskogo.yaml`, `compose.yaml`, `app/main.py` | Unit-тесты $C_u, C_{o,\text{eff}}, q^*$, прогон 6 DQ Gates на 77 SKU, тест бана `actual_*` |
| **2. Таргет, `OrderStat` профиль $W(h)$ и Feature Store (Выполнено)** | `ml/target.py`, `ml/profile_wh.py`, `ml/features.py` | Unit-тесты `OrderStatProfileEstimator` и `Data Leakage Tests` ($\text{LT}_{\text{safe}}$, `temp_delta_7d` $\le t-2$, Масленица, `basket_threshold_gift`) |
| **3. Baseline + Quantile Grid GBDT + CQR (Выполнено)** | `ml/quantile_gbdt.py`, `ml/cqr.py`, `ml/evaluation.py` | Rolling-Origin CV внутри `2024–2025`, непересечение квантилей, `Pinball Loss`, покрытие CQR |
| **4. HiGHS MILP + 3 варианта + Fallback + 20 сценариев (Выполнено)** | `optimizer/{highs_milp,variants,fallback}.py`, `ml/scenarios.py` | 500+ property-тестов реального HiGHS; сквозной тест 77 SKU и 20 сценариев (`v1_legacy`/`v2_target`) в `backend/orders/evaluate_orders` |
| **5. Офлайн-бэктест FVA и SHAP (Выполнено с замечаниями)** | `ml/explain.py`, `ml/backtest_fva.py`, прогон `L0..L8` на `weak`/`base`/`strong` (`2026` holdout) | Критерии Go/No-Go пройдены, но требуются исправления утечек `AUDIT-V2-01` / `AUDIT-V2-02` ([FRESH_AUTOORDER_AUDIT_V2.md](FRESH_AUTOORDER_AUDIT_V2.md)) |
| **6. PostgreSQL, FastAPI `/api/v1/*` и Docker (Выполнено в MVP)** | `db/`, `application/`, `api/v1/`, `api/demo.py` | Реализованы `PostgresStateRepository`, Alembic, Playground, `/metrics`; требуются интеграционные тесты на реальной `ml-db` ([FRESH_AUTOORDER_AUDIT_V2.md](FRESH_AUTOORDER_AUDIT_V2.md)) |
