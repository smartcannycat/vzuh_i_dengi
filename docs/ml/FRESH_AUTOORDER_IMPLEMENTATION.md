# Детальное описание реализации микросервиса `fresh-autoorder-service`

Документ описывает внутреннюю архитектуру, алгоритмы каждого слоя, интеграцию с `vzuh-synth` и `backend/orders`, а также пошаговый план разработки микросервиса `fresh-autoorder-service`.

---

## 1. Место микросервиса в архитектуре и поток данных

Микросервис разворачивается рядом с существующими сервисами `api` (Django Ninja) и `web` (Vue) из [compose.yaml](../../compose.yaml) и взаимодействует с ними по HTTP/JSON. Доступ к `ground_truth_latent` имеет **только** изолированный оффлайн-оценщик (для бэктестов и расчёта FVA).

```mermaid
flowchart LR
    Synth["vzuh-synth (Parquet/CSV)"] -->|Aдаптер + DQ Gates| Ingest["Ingestion & DQ Engine"]
    ERP["1С:УНФ / ККТ (Фаза 2)"] -->|REST / Batch| Ingest
    Ingest --> FeatureStore["LT-Safe Feature Store (Polars + DuckDB)"]
    Ingest --> TargetBuilder["Target Builder + W(h) + Uncensoring"]
    TargetBuilder --> Trainer["Quantile Grid GBDT (10/20 моделей)"]
    FeatureStore --> Trainer
    FeatureStore --> Inference["Online Inference + CQR Calibrator"]
    Trainer -->|Артефакты + Сдвиги| Inference
    Inference --> MILP["HiGHS MILP + Variants + Fallback"]
    Inference --> Scenarios["20 Hourly Scenarios Builder"]
    MILP -->|JSON / XLSX / API| CoreAPI["vzuh_i_dengi Django API (adapters.forecast)"]
    Scenarios -->|Request Contract| OrdersCalc["backend/orders/evaluate_orders"]
    GT["ground_truth_latent (только бэктест)"] -.->|Изолированный расчёт FVA| Eval["Offline Backtest & FVA"]
    MILP -.-> Eval
```

---

## 2. Принципы кода и структура модулей (DDD + Clean Architecture)

Реализация строится по правилам чистоты архитектуры и простоты кода:
- **Thin Controllers (`api/`):** FastAPI-роутеры принимают HTTP-запрос, извлекают зависимости через `Depends` / контейнер и вызывают единственный метод `Application Service`. Никакой бизнес-логики, SQL или ML-вычислений в роутерах.
- **Dependency Injection (`__init__`):** сервисы уровня `application/` получают репозитории, оценщики $W(h)$, модели и оптимизаторы через конструктор по `Protocol`-интерфейсам.
- **Чистый домен (`domain/`):** `@dataclass(frozen=True)` сущности (`SkuEconomics`, `BranchProfile`, `OrderRun`, `OrderItem`, `VariantPlan`) без зависимостей от FastAPI, SQLAlchemy и LightGBM.
- **Плоский, линейный код:** минимум глубоких иерархий наследования и магических метаклассов; явные имена переменных и единицы в названиях (`price_kopecks`, `unit_price_rub`, `shelf_capacity_vol`).
- **Асинхронность:** `async/await` в API-слое и I/O-репозиториях БД; тяжёлое CPU-обучение и MILP выполняются через `asyncio.to_thread` (Фаза 1) или выносятся в `worker` (Фаза 2).

### Структура каталога микросервиса

```text
fresh_autoorder/
├── pyproject.toml                  # Зависимости (uv/pip), ruff, mypy, pytest
├── Dockerfile
├── configs/
│   ├── branch_tukhachevskogo.yaml  # Профиль точки Тухачевского 31 (цехи, часы, alpha_md=0.35, popular SKUs)
│   ├── training_default.yaml       # Сетка квантилей, пресеты LGBM/CB, пороги CQR и MILP
│   └── scenarios_variants.yaml     # Параметры стратегий lean / balance / stock
├── app/
│   ├── main.py                     # Инициализация FastAPI, DI-контейнер, lifespan
│   ├── core/
│   │   ├── settings.py             # Pydantic Settings (ENV + YAML)
│   │   └── errors.py               # Доменные исключения -> HTTP статусы (400/403/409/422/503)
│   ├── domain/
│   │   ├── entities.py             # @dataclass: SkuEconomics, BranchProfile, OrderDecision, ScenarioGrid
│   │   ├── economics.py            # Чистые функции: Cu, Co_eff, q*, NV_Loss, (p_kop + 1)//2
│   │   └── ports.py                # Protocol-интерфейсы (DataSource, ProfileEstimator, ModelRepo, Solver)
│   ├── dq/
│   │   └── gates.py                # 6 Data Quality Gates (DQ-01..DQ-06) + DQReport
│   ├── ml/
│   │   ├── target.py               # qty_daytime, маска валидности, Uncensoring, sample_weight, ln(1+D)
│   │   ├── profile_wh.py           # OrderStatProfileEstimator (по last_sale_hour) + HourlyReceiptsProfileEstimator
│   │   ├── features.py             # LT_safe, календарь (+Масленица), пересчёт temp_delta_7d, лаги, холодный старт
│   │   ├── quantile_gbdt.py        # Обучение 10/20 моделей (LightGBM/CatBoost) + Rearrangement
│   │   ├── cqr.py                  # 30-дневный CQR в лог-пространстве + стратификация (dept/price_tier/format)
│   │   ├── scenarios.py            # Мост в 20 часовых сценариев для backend/orders/evaluate.py
│   │   ├── explain.py              # SHAP TreeExplainer (топ-3 фактора) + русские человекочитаемые метки
│   │   └── evaluation.py           # Rolling-Origin CV, FVA-лестница (L0..L8), изолированный отчёт по ground_truth
│   ├── optimizer/
│   │   ├── highs_milp.py           # Построение разреженной задачи HiGHS MILP (scipy.optimize.milp)
│   │   ├── variants.py             # Расчёт 3 вариантов (lean / balance / stock) с гарантией соблюдения ограничений
│   │   ├── fallback.py             # 3-уровневый каскад: OPTIMAL_MILP -> RELAXED/QUANTILE_ROUND -> BASELINE
│   │   └── shelf_reserve.py        # Учёт committed_shelf_reservations при LT=1 и LT=2
│   ├── infrastructure/
│   │   ├── adapters/
│   │   │   ├── vzuh_synth.py       # Адаптер Parquet/CSV из data/synthetic/<scenario>/ с баном actual_*/gt
│   │   │   └── onec_ingest.py      # Адаптер под канонические 7 таблиц 1С (Фаза 2)
│   │   ├── db/                     # SQLAlchemy 2.0 async + Alembic (8 таблиц)
│   │   └── storage.py              # Локальное хранилище артефактов (Фаза 1) / S3 + MLflow (Фаза 2)
│   ├── application/
│   │   ├── ingest_service.py       # Сценарий приёма данных и прогона DQ Gates
│   │   ├── train_service.py        # Сценарий обучения W(h) + Quantile Grid + Champion vs Challenger
│   │   ├── calibrate_service.py    # Ежедневный пересчёт сдвигов CQR
│   │   └── order_service.py        # Расчёт заказов (single/3 variants/20 scenarios), commit, overrides, what-if
│   └── api/
│       ├── v1/
│       │   ├── router.py           # Тонкие async-эндпоинты /api/v1/*
│       │   └── schemas.py          # Pydantic v2 схемы запросов/ответов
│       └── health.py               # /health/live, /health/ready, /metrics
└── tests/
    ├── unit/                       # Экономика, W(h), DQ Gates, Rearrangement, (p+1)//2
    ├── leakage/                    # Критические тесты анти-утечки (LT_safe, actual_*, train/cal split)
    ├── property/                   # >= 500 случайных конфигураций MILP + Fallback
    ├── contract/                   # REST API, Idempotency-Key, совместимость с backend/orders/validation.py
    └── backtest/                   # Интеграционный прогон на weak / base / strong
```

---

## 3. Ключевые алгоритмы и детали реализации

### 3.1. Адаптер `vzuh-synth` и изоляция утечек

Загрузчик [vzuh_synth.py](../../synthetic_generator/src/vzuh_synth/pipeline.py) при чтении `data/synthetic/<scenario>/`:
1. Загружает `dim_sku.parquet`, `dim_calendar_features.parquet`, `fact_daily_1c.parquet` (и **никогда** не передаёт `ground_truth_latent.parquet` в `ml/` или `optimizer/`).
2. Жёстко удаляет и проверяет отсутствие колонок из запрещённого списка:
   `FORBIDDEN_COLS = {"actual_apparent_temp_max", "actual_precip_sum", "actual_wind_max", "actual_ice_snow_flag", "true_full_price_demand", "true_markdown_demand", "lost_sales_qty", "lost_margin_rub", "latent_traffic_shock", "md_penalty_loss_rub", "total_newsvendor_loss_rub", "oracle_newsvendor_loss_rub"}`.
3. Объединяет дневные продажи до 21:00: `qty_daytime = qty_full_price + qty_promo`.
4. Применяет профиль точки (`branch_tukhachevskogo.yaml`): `store_id = "tukhachevskogo_31"`, `opens_at = "10:00"`, `markdown_at = "21:00"`, `closes_at = "22:00"`, `timezone = "Asia/Vladivostok"`, `pack_size = 1`, `lead_time_days = 1`, `cut_off_time = "14:00"`, `alpha_md = 0.35`, список `popular_skus` (для совместимости с `backend/orders`).

### 3.2. Честная оценка профиля $W(h)$ без почасовых чеков (`OrderStatProfileEstimator`)

В генераторе `vzuh-synth` нет почасовых чеков, но в чистые дни (`is_stockout == False`, `delivery_delay_min == 0`, $S_{i,t} \ge 1$) известно время последней покупки $h_{\text{last}} = \text{last\_sale\_hour}_{i,t}$. Если $S$ дневных покупок независимы и распределены по внутридневной CDF $W(h)$ на $[10{,}0;\ 21{,}0]$, то час последней покупки является максимумом выборки объёма $S$, поэтому:
$$P(h_{\text{last}} \le h \mid S) = W(h)^S \quad \Longrightarrow \quad W(h) \approx \Bigl(\hat{F}_{\max}(h \mid S)\Bigr)^{1/S}.$$

Практический алгоритм оценки строго внутри `Train`-окна:
1. Отобрать чистые наблюдения (`is_valid_target == True`, `is_stockout == False`, `delivery_delay_min == 0`, `S >= 1`, `last_sale_hour is not None`) строго до `train_end_date`.
2. Для каждой почасовой сетки $h \in \{10{,}0,\ 11{,}0,\ \dots,\ 21{,}0\}$ оценить $W(h)$ методом максимального правдоподобия (или взвешенной оценки корня $S$-й степени по бинам $S$):
   - Лог-правдоподобие (или простая устойчивая оценка по квантилю $u_{i,t} = \hat{F}_S(h_{\text{last}})$):
     для каждой чистой строки в группе (например, `subcat` или `dept`) упорядочить пары и/или оптимизировать кусочно-линейную монотонную кривую $0 = W(10) \le W(11) \le \dots \le W(21) = 1$, максимизируя наблюдаемое согласие с эмпирическими долями $W(h)^S$.
   - Простой и быстрый непараметрический вариант (без численной оптимизации, работает за миллисекунды на Polars/NumPy): для фиксированного $h \in [11, 20]$ решить скалярное уравнение на монотонный корень $w \in [0, 1]$ методом бисекции за 25 итераций:
     $$\frac{1}{M}\sum_{m=1}^{M} w^{S_m} = \frac{1}{M}\sum_{m=1}^{M} \mathbb{I}(h_{\text{last}, m} \le h)$$
     с последующей изотонической проекцией (Pool Adjacent Violators) по $h$, чтобы $W(h)$ гарантированно не убывала.
3. Иерархия групп:
   - Уровень 1: `(dept, subcat)` при наличии $\ge 150$ чистых наблюдений в `Train`;
   - Уровень 2 (fallback): `(dept)` (`TO_GO` или `FACTORY`);
   - Уровень 3 (глобальный): все чистые строки филиала.
4. При наличии `fact_sales_hourly` автоматически активируется `HourlyReceiptsProfileEstimator` (прямой расчёт доли накопленных продаж к часу $h$).

### 3.3. Безопасный сдвиг $\text{LT}_{\text{safe}}$ и очистка метео-признаков

1. Для пары `(store_id, supplier_id)` определяется $\text{LT}_{\text{safe}}$:
   - если `cut_off_time < close_hour` (например, заявка в `14:00` дня `T` на поставку `T+1`, когда день `T` ещё идёт): к моменту расчёта закрыт только день `T-1`, значит минимальный лаг к `target_date = T+1` равен `2` дням ($\text{LT}_{\text{safe}} = \text{LT} + 1$).
   - если заявка формируется утром после закрытия предыдущего дня (`cut_off_time` до открытия или используется сдвиг по закрытым суткам): $\text{LT}_{\text{safe}} = \text{LT}$.
2. Все лаги и скользящие окна ($k \ge \text{LT}_{\text{safe}}$) строятся **только** по датам $\le \text{target\_date} - \text{LT}_{\text{safe}}$.
3. В модуле `features.py` колонка `forecast_temp_delta_7d` из `vzuh-synth` **отбрасывается** и пересчитывается заново как разница `forecast_apparent_temp_max[t]` и среднего закрытого прогноза за 7 предыдущих дней с отступом $\text{LT}_{\text{safe}}$, чтобы исключить даже косвенный след `actual_temp[t-1]`.
4. Признак Масленицы (`is_maslenitsa`, 7 дней перед Великим постом, влияет на блины) вычисляется алгоритмом расчёта православной Пасхи (алгоритм Гаусса для юлианской Пасхи + 13 дней = григорианская дата, минус 49..55 дней).

### 3.4. Реализация `HiGHS MILP`, 3 стратегий и 20 сценариев

#### А. Разреженная матрица MILP (`scipy.optimize.milp`)

Для $N$ активных SKU и $K = 10$ квантильных сценариев $\hat{D}_{i,k}$ число переменных $N_{\text{var}} = N + 2NK$ (для $N = 77,\ K = 10$ это всего $1\,617$ переменных; HiGHS решает такую задачу за **10–40 мс**).

Вектор переменных $x = [m_0, \dots, m_{N-1},\ u_{0,0}, \dots, u_{N-1,K-1},\ o_{0,0}, \dots, o_{N-1,K-1}]^\top$:
- $m_i \in \mathbb{Z}_{\ge 0}$, границы $[m_i^{\min},\ m_i^{\max}]$, где $m_i^{\min} = \lceil \text{DisplayMin}_i / \text{PackSize}_i \rceil$, $m_i^{\max} = \lfloor \text{Guardrail}_i / \text{PackSize}_i \rfloor$;
- $u_{i,k} \ge 0$, $o_{i,k} \ge 0$ (непрерывные);
- целевой вектор $c_{\text{obj}}$: `0` для $m_i$, $\frac{1}{K} C_{u,i}$ для $u_{i,k}$, $\frac{1}{K} C_{o,i}$ для $o_{i,k}$;
- линейные ограничения в `scipy.sparse.csc_matrix`:
  1. $u_{i,k} + \text{PackSize}_i \cdot m_i \ge \hat{D}_{i,k}$;
  2. $o_{i,k} - \text{PackSize}_i \cdot m_i \ge -\hat{D}_{i,k}$;
  3. $\sum_i (\text{PackSize}_i \cdot \text{unit\_volume}_i \cdot m_i) \le \text{ShelfCapacity}_{\text{free}}$ (если задано);
  4. $\sum_{i \in s} (c_i \cdot \text{PackSize}_i \cdot m_i) \ge \text{MOV}_s$ (для каждого поставщика/цеха $s$, у которого $\text{MOV}_s > 0$ и верхняя граница $\sum_{i \in s} c_i \text{PackSize}_i m_i^{\max} \ge \text{MOV}_s$).

#### Б. Генерация 3 вариантов заказа (`lean`, `balance`, `stock`)

Используется единый оптимизатор с параметризацией коэффициента дефицита $(g_i, \beta_{\text{cu}})$ без переобучения ML:

| Вариант (`option_id`) | Смысл | Параметризация экономики в MILP |
| --- | --- | --- |
| `lean` («Меньше списаний») | Минимум просрочки, допустим умеренный риск нехватки | $C_u^{\text{lean}} = \beta_{\text{lean}} \cdot (p_i - c_i)$ (например, $\beta_{\text{lean}} = 0{,}60$), штраф $g = 0$ |
| `balance` («Баланс») | Оптимум ожидаемой маржи по базовой экономике | $C_u^{\text{balance}} = p_i - c_i + g_{\text{base}}$ ($g_{\text{base}} = 0$) |
| `stock` («Запас ходовых блюд») | Повышенный запас для удержания популярных блюд до 21:00 | $C_u^{\text{stock}} = p_i - c_i + g_{\text{stock}, i}$, где для `popular=True` задаётся повышенный $g_{\text{pop}}$ (напр., $0{,}5 p_i$ или калибровка до риска $\le 2/20$) |

В `variants.py` также гарантируется монотонный порядок суммарных объёмов по несвязным ограничениям (или проверяется через `evaluate_orders`), если пользователь запрашивает 3 стратегии для интерфейса.

#### В. Мост в 20 часовых сценариев для `backend/orders/evaluate.py`

Для интеграции с [backend/orders](../../backend/orders/evaluate.py) модуль `scenarios.py`:
1. Берёт 20 откалиброванных квантилей суточного спроса $\hat{D}_{i, \tau_s}$ на равномерной сетке $\tau_s = (s - 0{,}5)/20$ для $s = 1 \dots 20$ (либо линейной интерполяцией между 10 квантилями CQR).
2. Округляет суточный спрос в сценарии $s$ до целого неотрицательного числа $D^{\text{day}}_{i,s} = \max(0,\ \text{round}(\hat{D}_{i,\tau_s}))$.
3. Распределяет $D^{\text{day}}_{i,s}$ по часовым интервалам `[10:00, ..., 21:00]` (до уценки — по приращениям $\Delta W_i(h) = W_i(h+1) - W_i(h)$, вечерний час `21:00` — по оценке вечернего спроса) методом контролируемого мультиномиального / детерминированного распределения с сохранением точной целочисленной суммы.
4. Переводит цены в целые копейки `int(round(price_rub * 100))` (с фиксацией правила `(p + 1) // 2` в документации демо-интеграции) и формирует JSON-объект `Request` с `options = [lean, balance, stock]` и `scenarios = [s01..s20]`.

### 3.5. Реализация 3-уровневого Fallback

1. **Level 1 (`OPTIMAL_MILP`):** штатный `scipy.optimize.milp` (`time_limit = 3.0s`).
2. **Level 2 (`RELAXED_MILP` $\to$ `QUANTILE_ROUND`):**
   - Сначала повторный запуск MILP со slack-переменными $s_{\text{mov}} \ge 0,\ s_{\text{shelf}} \ge 0,\ s_{\text{disp}} \ge 0$ с большим штрафом $M = 10^6$ в целевой функции (обеспечивает решение при локальном конфликте MOV/DisplayMin/ShelfCapacity).
   - Если MILP по-прежнему не сошёлся — прямое округление квантиля $q^*_i$ из сетки CQR до $\text{PackSize}_i$ в границах $[\text{DisplayMin}, \text{Guardrail}]$ с жадным подрезанием по `unit_margin / unit_volume` до укладки в `ShelfCapacity_free`.
3. **Level 3 (`BASELINE_FALLBACK`):** при недоступности GBDT-артефактов — расчёт по 4-недельным среднему $\mu_{\text{dow}}$ и $\sigma_{\text{dow}}$ аналогичного дня недели: $\hat{Q}_i = \mu_{\text{dow}} + \Phi^{-1}(q^*_i)\sigma_{\text{dow}}$ с округлением до `PackSize_i`.

---

## 4. Интеграция в Docker Compose и пошаговый план разработки

### 4.1. Сервис в `compose.yaml` (целевая схема для Фазы 1)

После реализации кода в корневой [compose.yaml](../../compose.yaml) добавляется сервис `ml-autoorder` (на внутреннем порту `8001` с собственной БД или отдельной схемой `ml_autoorder` в PostgreSQL 17 и примонтированным read-only томом `./data:/app/data:ro`). Сервис `api` (Django) обращается к нему по `http://ml-autoorder:8001/api/v1/...`.

### 4.2. Итеративный план написания кода (маленькие проверяемые шаги)

| Итерация | Что реализуем | Проверка готовности |
| --- | --- | --- |
| **1. Каркас, адаптер `vzuh-synth`, DQ и экономика** | `domain/`, `infrastructure/adapters/vzuh_synth.py`, `dq/gates.py`, `branch_tukhachevskogo.yaml` | Unit-тесты $C_u, C_{o,\text{eff}}, q^*$, прогон 6 DQ Gates на `base`/`weak`/`strong`, тест бана `actual_*` |
| **2. Таргет, `OrderStat` профиль $W(h)$ и Feature Store** | `ml/target.py`, `ml/profile_wh.py`, `ml/features.py` | Unit-тесты `OrderStatProfileEstimator` и `Data Leakage Tests` ($\text{LT}_{\text{safe}}$, `temp_delta_7d`, Масленица) |
| **3. Baseline + Quantile Grid GBDT + CQR** | `ml/quantile_gbdt.py`, `ml/cqr.py`, `ml/evaluation.py` | Rolling-Origin CV внутри `2024–2025`, проверка непересечения квантилей, `Pinball Loss`, покрытие CQR |
| **4. HiGHS MILP + 3 варианта + Fallback + 20 сценариев** | `optimizer/{highs_milp,variants,fallback,shelf_reserve}.py`, `ml/scenarios.py` | 500+ property-based тестов MILP; тест совместимости 20 сценариев с `backend/orders/evaluate_orders` |
| **5. Честный бэктест FVA и SHAP** | `ml/explain.py`, полный прогон `L0..L8` на `weak`/`base`/`strong` (`2026` holdout) | Выполнение Go/No-Go критериев: $\le -15\%$ vs `AS-IS`, $\le -5\%$ vs `Baseline`, $0\%$ нарушений |
| **6. PostgreSQL, FastAPI `/api/v1/*` и интеграция с Docker** | `db/`, `application/`, `api/v1/`, `Dockerfile`, добавление в `compose.yaml` | Контрактные тесты на PostgreSQL, `Idempotency-Key`, сквозной вызов из Django `api` |
