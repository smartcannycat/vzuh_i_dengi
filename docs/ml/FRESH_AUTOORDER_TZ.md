# Техническое задание (ТЗ) на разработку ML-микросервиса автозаказа 1-дневных товаров (`fresh-autoorder-service`)

**Статус документа:** Целевая спецификация (согласована с аудитом датаконтрактов `vzuh_i_dengi`).  
**Код микросервиса:** `fresh-autoorder-service`  
**Математическое ядро:** *Estimate-then-Optimize* — `Quantile Grid GBDT` + `Conformalized Quantile Regression (CQR)` + `HiGHS MILP`.  
**Главная целевая метрика:** `Total Expected Newsvendor Loss` (в рублях).  
**Целевая переменная ML-слоя:** восстановленный суточный спрос до начала вечерней уценки (`10:00–21:00`) в логарифмической шкале $z = \ln(1 + \hat{D})$.  
**Опорный контур данных:** без изменения существующего генератора [vzuh-synth](../../synthetic_generator/README.md), поверх 4 таблиц `data/synthetic/{weak,base,strong}/`, с готовыми точками расширения для боевой 1С:УНФ.

---

## 1. Общие сведения, назначение и границы микросервиса

### 1.1. Назначение и разграничение владения в «Вжух и Суши»

Микросервис `fresh-autoorder-service` предназначен для прогнозирования спроса и расчёта экономически оптимальных вариантов заказа готовой ultra-fresh продукции со сроком годности 1 торговый день (без переноса остатков на следующий день, $I_0 = 0$).

В архитектуре `vzuh_i_dengi` ([Обзор системы](../architecture/SYSTEM_OVERVIEW.md), [Слои сервера](../architecture/BACKEND_LAYERS.md), [Контракты](../architecture/CONTRACTS.md)) действует строгое разделение ответственности (без split-brain):
- **Единственным владельцем заказов, версий, ручных правок, подтверждения и отправки в 1С является Django-бэкенд** (`GET /api/v1/branches/{id}/plan`, `PATCH /api/v1/orders/{id}`, `POST /api/v1/orders/{id}/confirm`).
- **`fresh-autoorder-service` работает как ML-провайдер** (`adapters.forecast` / расчётный движок):
  - принимает исторические данные, проводит DQ-валидацию, обучение, калибровку CQR, расчёт SHAP и мониторинг дрейфа;
  - генерирует **3 продуктовых варианта** (`lean` / «Меньше списаний», `balance` / «Баланс», `stock` / «Запас ходовых блюд») и **20 равновероятных часовых сценариев спроса (`10:00–22:00`)** в формате [backend/orders/models.py](../../backend/orders/models.py);
  - **не принимает итоговое продуктовое решение за менеджера:** выбор `recommended_id` (сначала фильтр риска $\le 2/20$ по каждому популярному блюду, затем максимум средней маржи) принадлежит серверному [evaluate_orders](../../backend/orders/evaluate.py);
  - пассивно принимает события ручных правок от Django через `/api/v1/feedback/overrides` для расчёта `FVA`.

### 1.2. Поэтапность архитектуры: Фаза 1 (MVP) и Фаза 2 (Scale / Standalone)

| Измерение | Фаза 1: MVP (пилот `tukhachevskogo-31`) | Фаза 2: Scale / Post-MVP (сеть 100–500 точек) |
| --- | --- | --- |
| **Охват** | 1 филиал (`branch_id = "tukhachevskogo-31"`, `Asia/Vladivostok`), 77 SKU (`31 TO_GO + 46 FACTORY`, 13 подкатегорий) | Мультифилиальность, разные `store_format` и города, > 25 000 рядов |
| **Поставка и маршруты** | `delivery_date = order_date + 1` (`LT=1`, `cut_off=14:00`), поштучно (`pack_size=1`), без `MOV` и `ShelfCapacity`; в проде `workshop_id` из `DishRoute` | `LT >= 2`, `pack_size > 1`, `MOV`, `ShelfCapacity`, `committed_shelf_reservations` (`/commit` только в Standalone ERP-режиме) |
| **Стек исполнения** | FastAPI + Uvicorn, Polars (чтение Parquet), LightGBM/CatBoost, SciPy HiGHS, SHAP, PostgreSQL 17, Docker Compose (`:8001`) | Prefect/Celery + Redis, MLflow + S3/MinIO, Evidently AI, Prometheus + Grafana, Kubernetes/Helm, Chronos-2 |
| **Профиль $W(h)$** | `OrderStatProfileEstimator` (оценка по `last_sale_hour` и $S$ чистых дней без почасовых чеков) | `HourlyReceiptsProfileEstimator` по `fact_sales_hourly` |

### 1.3. Словарь терминов и экономическая математика

| Термин | Определение / Формула | Специфика контура «Вжух и Суши» |
| --- | --- | --- |
| $C_u$ (Underage Cost) | Цена дефицита 1 шт.: $C_u = p - c + g$ | В копейках на границах API/БД (`cu_kopecks`). $g \ge 0$ управляет стратегиями `lean`/`balance`/`stock`. |
| $C_o$ (Overage Cost) | Цена избытка 1 шт. | При марже 55–86% $0{,}5p \ge c$. Поэтому используется $C_{o,\text{eff}} = \alpha_{\text{md}} \cdot c$ ($\alpha_{\text{md}} = 0{,}35$) для уценяемых блюд и $C_o = c$ для 8 исключений и `31.12`. |
| $\text{NV\_Loss}$ | $\sum_{i,t} [ C_{u,i} \max(D_{i,t} - Q_{i,t}, 0) + C_{o,i} \max(Q_{i,t} - D_{i,t}, 0) ]$ | Главная метрика ML-слоя (сравнивается с `total_newsvendor_loss_rub` в `vzuh-synth`). |
| $q^*$ | Критический квантиль: $q^* = \frac{C_u}{C_u + C_o}$ | Используется как ориентир MILP/Fallback (итоговый выбор между 3 вариантами в продукте делает `evaluate_orders`). |
| $\text{LT}, \text{LT}_{\text{safe}}$ | Плечо поставки и безопасный сдвиг лагов. | В пилоте `LT = 1` (`delivery_date = order_date + 1`, `cut_off_time = 14:00 < 22:00`) $\implies \text{LT}_{\text{safe}} = 2$. |
| `FVA` | $\text{NV\_Loss}(\text{Baseline или AS-IS}) - \text{NV\_Loss}(\text{Model})$ | Оценивается на **всех трёх** сценариях `weak`, `base`, `strong`. |

### 1.4. Три режима учёта вечерней уценки (`markdown_policy_mode`)

1. **`EFFECTIVE_MARKDOWN_PENALTY` (режим по умолчанию для «Вжух и Суши»):**  
   $C_{o,i,t} = c_i$ если `not evening_discount_50` или `31.12` (`no_evening_discount`), иначе $\alpha_{\text{md}} \cdot c_i$ ($\alpha_{\text{md}} = 0{,}35$). Исключает искусственное условие $v < c$, из-за которого отбраковывались бы все 69 уценяемых SKU.
2. **`SINGLE_STAGE_SALVAGE`:**  
   Классический Newsvendor $C_o = c - v$, где $v = p(1 - d_{\text{md}})P_{\text{md}}$; **не применим** к 50%-й уценке «Вжух и Суши» (используется только для чистой ликвидационной стоимости строго ниже себестоимости $v < c$).
3. **`TWO_STAGE_CLEARANCE` (расширенный режим):**  
   Два лог-таргета $z^{(1)}$ и $z^{(\text{tot})}$ с ограничением $p_{2,\text{eff}} = \min(p_2, \text{cap\_ratio} \cdot c)$.

---

## 2. Функциональные требования

### FR-01. Приём данных, адаптер `vzuh-synth` и 6 Data Quality Gates

Микросервис принимает данные либо в каноническом формате, либо из `data/synthetic/<scenario>/` (`weak`, `base`, `strong`) через очищающий адаптер `VzuhSynthAdapter`. Подробные схемы — в [FRESH_AUTOORDER_DATA_CONTRACTS.md](FRESH_AUTOORDER_DATA_CONTRACTS.md).

- **`DQ-01` (Материальный баланс дня):** `abs(qty_sold_daytime + qty_markdown_50 + qty_writeoff - qty_received) <= 0.02 * max(1, qty_received)`. Нарушившие строки исключаются из обучения (`is_valid_target = false`); при $> 10\%$ за день — блокировка обучения.
- **`DQ-02` (Экономическая валидность в копейках):** `price_kopecks > cost_kopecks > 0`, `cu_kopecks > 0`, `co_kopecks > 0`, $0{,}05 \le q^* \le 0{,}98$ (без проверки $v < c$ для 50%-й уценки в режиме `EFFECTIVE_MARKDOWN_PENALTY`).
- **`DQ-03` (Защита от утечки на каноническом слое):** выполняется **после** того, как `VzuhSynthAdapter` отбрасывает `actual_*` и сырой `forecast_temp_delta_7d` из `dim_calendar_features`. Любые `actual_*`/`true_*`/`latent_traffic_shock` в фактах, справочнике SKU или прямых 1С-батчах, а также `forecast_issued_date > delivery_date - lead_time_days` отклоняются с `HTTP 422 (LEAKAGE_ATTEMPT)`.
- **`DQ-04` (Изоляция причин списаний):** допускаются только акты просрочки 24 ч (`EXPIRED`, `05 Списание TO GO`, `21 ТСП фабрика`).
- **`DQ-05` (Геометрия полки — *Post-MVP / Optional*):** `pack_size >= 1` и проверка вместимости витрины `shelf_capacity_vol` (когда задана).
- **`DQ-06` (Непрерывность панели и закрытые дни):** рабочие дни с `qty_received > 0` не содержат `NULL`; дни `store_closed` (`01.01`) имеют строго нулевые продажи и приёмку.

### FR-02. Подготовка целевой переменной, профиль $W(h)$ и Uncensoring

1. **Дневные продажи до уценки:** `qty_sold_daytime = qty_full_price + qty_promo`, с сохранением раздельных `qty_full_price`, `qty_promo` и `promo_type` (включая кейс `basket_threshold_gift`, где `promo_discount_pct == 0.0` и продажи лежат в `qty_full_price`).
2. **Маска валидности (`is_valid_target`):** `store_open == True`, `qty_received > 0`, `delivery_delay_min <= 120`, пройден `DQ-01`, `date >= launch_date`.
3. **Два сменных оценщика $W(h)$ строго внутри `Train`:**
   - `OrderStatProfileEstimator` (для `vzuh-synth`): по `(last_sale_hour, qty_sold_daytime)` в чистые дни через статистику максимума $P(h_{\text{last}} \le h \mid S) = W(h)^S$ по иерархии `(workshop_id, subcat, is_weekend)` $\to$ `(workshop_id, subcat)` $\to$ `(workshop_id)` $\to$ весь филиал.
   - `HourlyReceiptsProfileEstimator` (для боевой 1С с `fact_sales_hourly`): иерархия `(store_format, category, is_weekend, hour)`.
4. **Demand Uncensoring и веса:** $\hat{D}_{i,t} = \min(S / \max(W(h_{\text{last}}), 1/M_{\text{cap}}),\ M_{\text{cap}} \cdot S)$ с $M_{\text{cap}} \in [1{,}8;\ 2{,}2]$, `sample_weight` = `1.0` (чистый день) / `0.8` (поздний стоп-лист $W \ge 0{,}70$) / `0.45` (ранний стоп-лист), лог-таргет $z = \ln(1 + \hat{D})$.

### FR-03. LT-Safe Feature Store и холодный старт

- Строгий сдвиг лагов и скользящих окон $\ge \text{LT}_{\text{safe}}$ (`= 2` при `LT=1, cut_off=14:00`).
- Пересчёт `temp_delta_7d` строго по закрытым датам $\le t - 2$ (из-за утечки дня `t-1` в исходном `forecast_temp_delta_7d` генератора) и алгоритмическое вычисление `is_maslenitsa`.
- Включение всех доменных признаков Владивостока (праздники/фазы, выплаты $\times$ `price_tier`, погода `forecast_*` $\times$ `sku_thermal_profile`, промо, `promo_cooldown`, `cannibalization_group_promo`, SMM, `sku_age_days`, `novelty_phase`).
- Холодный старт (`sku_age_days < 14`): иерархический прокси по `(workshop_id, subcat, price_tier)` и передача флага **`availability_known: false`** для новинок в `/api/v1/scenarios/generate`.

### FR-04..FR-05. Quantile Grid GBDT, Rolling-Origin CV и CQR

- 20 глобальных моделей LightGBM/CatBoost (сетка $\tau_s = (s - 0{,}5)/20$, режим `Anchor-Residual`) с `Pinball Loss` в лог-шкале $z$ + изотоническая сортировка (`Rearrangement`).
- `Rolling-Origin CV` внутри `2024–2025` (`2026` — строгий holdout), отбор `Champion vs Challenger`.
- Скользящая логарифмическая калибровка `CQR` на 30-дневном окне (ежедневно в проде через `/calibration/refresh`, помесячно в оффлайн-бэктесте; стратификация по `workshop_id` и отдельной страте `COLD_START` при `< 28` дн. истории).

### FR-06. HiGHS MILP, 3 стратегии, 20 сценариев и Fallback

- Совместная оптимизация `scipy.optimize.milp` по активным позициям филиала.
- Генерация **3 вариантов (`lean`, `balance`, `stock`)** через параметризацию $C_u$, **без** принятия финальной продуктовой рекомендации на стороне ML-сервиса.
- Генерация **20 часовых сценариев** для `backend/orders/evaluate_orders()` через `/api/v1/scenarios/generate` с поддержкой `backend_contract = "v1_legacy" | "v2_target"`:
  - цены и себестоимости в целых копейках (`price_kopecks`, `cost_kopecks`; в `v1_legacy` нечётная цена уценяемого SKU округляется до `p + (p % 2)` для прохождения `price_kopecks % 2 == 0`);
  - `workshop` на `delivery_date` берётся из `DishRoute` (fallback `dept` для `vzuh-synth`);
  - при `op_override == "no_evening_discount"` (`31.12`) принудительно выставляется `discountable: false` для всех блюд;
  - в `v2_target` при `cold_start_mode == true` (`< 14` дн. истории) выставляется `availability_known: false` (в `v1_legacy` поле не передаётся);
  - вечерний слот `21:00–22:00` оценивается по историческому спросу со скидкой 50% (`0` в дни без уценки).
- 3-уровневый каскадный Fallback (`OPTIMAL_MILP` $\to$ `RELAXED_MILP / QUANTILE_ROUND` $\to$ `BASELINE_FALLBACK`).

### FR-07..FR-10. SHAP, обратная связь правок, мониторинг и What-If

- **FR-07:** `SHAP TreeExplainer` на индивидуальном целевом квантиле $q^*_i$ каждого SKU (топ-3 фактора на русском) + пассивный приём правок от Django через `POST /api/v1/feedback/overrides` для расчёта `FVA`.
- **FR-08:** Ежедневный мониторинг `NV_Loss`, `FVA`, `Mean Pinball Loss`, `OSA vs q*`, `Fill Rate`, `% списаний`, `DATA_DRIFT`, `CALIBRATION_DRIFT`, `CONCEPT_DRIFT`.
- **FR-09:** `dry_run = true` (What-If и кривая Парето без записи в БД и без `Idempotency-Key`).
- **FR-10:** Интеграция с `adapters.forecast` основного бэкенда (`branch_id`, `delivery_date`, `data_version`, `warnings`, откат на базовый расчёт при недоступности ML-сервиса).

---

## 3. Нефункциональные требования (NFR) и приёмка (Go / No-Go)

| Категория | Фаза 1 (MVP: 1 филиал, 77 SKU) | Фаза 2 (Scale: 100–500 точек) |
| --- | --- | --- |
| Время MILP / полный цикл | MILP `p95 <= 0.3 s`; обучение + CQR + бэктест `<= 3 мин` | MILP `p95 <= 1.5 s`; сеть 100 точек `<= 10 мин` |
| SLA и отказоустойчивость | Готовность до `14:00` ($\ge 99{,}5\%$ дней), Fallback $100\%$ открытых дней | То же + мульти-таймзона |
| Деньги и аудит | Копейки `int` / `NUMERIC(12,2)` / строки; хранение снапшотов $\ge 12$ мес., 0 ПДн | То же + MLflow/S3, mTLS, RBAC |

### Критерии приёмки на синтетике (`vzuh-synth`, holdout `2026`)

1. **Stage / CI:** 100% прохождение всех 6 категорий тестов (включая `Data Leakage Tests`, 500+ property-тестов MILP, валидацию выхода `/scenarios/generate` через `backend/orders/validation.py` и `evaluate_orders()`).
2. **Офлайн-бэктест (`base`):** снижение `Total NV_Loss (₽)` минимум на **$-15{,}0\%$** к `AS-IS` (`total_newsvendor_loss_rub`) и на **$-5{,}0\%$** к статистическому `Baseline`.
3. **Кросс-сценарная устойчивость (`weak`, `base`, `strong`):** строгий `FVA > 0` на `base` и `strong`, и отсутствие деградации ($\text{FVA} \ge 0$) на `weak`. *(Сравнение с `oracle_newsvendor_loss_rub` носит ориентировочный характер из-за гауссова приближения в генераторе.)*
4. **Калибровка и ограничения:** отклонение `OSA - q*` в пределах **$\pm 4{,}0$ п.п.**; нарушения ограничений $= \mathbf{0\%}$.
