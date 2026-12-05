# Подход к обучению и валидации ML-модели (`Quantile Grid GBDT + CQR + HiGHS MILP`)

Практическое руководство о том, как **лучше всего** обучить, откалибровать и проверить модель прогнозирования спроса на данных `vzuh-synth` (и подготовить её к переходу на боевую 1С) без утечек будущего и без переобучения на синтетический шум.

---

## 1. Анатомия данных `vzuh-synth` глазами ML-инженера

Чтобы выбрать правильный пайплайн обучения, нужно учитывать 6 свойств данных генератора (см. [10-synthetic-data-generator-spec.md](../../research/10-synthetic-data-generator-spec.md)):

1. **Масштаб панели:** 77 SKU (в **13 подкатегориях**, 2 цеха) $\times$ 1 096 дней (`2024-01-01` — `2026-12-31`), **58 570 активных строк** по филиалу `tukhachevskogo-31`. Полный цикл feature engineering + 10 моделей GBDT + CQR + бэктест выполняется на CPU за 1–3 минуты.
2. **Негативно-биномиальная сверхдисперсия (`VMR` 1.5–6.0) и нули:** у медленных позиций средний спрос $< 1{,}5$ шт./день, много нулей и резкие правые хвосты. Обычный MSE/RMSE систематически недооценивает правый хвост и заваливает популярные блюда в дефицит.
3. **Общий скрытый фактор дня $Z_t$ (~15–20% неустранимой дисперсии):** модель должна учиться **ширине распределения** (через квантили и CQR), а не пытаться «угадать» случайный шум дня.
4. **Правое цензурирование (~12–30% stockout):** наблюдаемые продажи обрезаны привозом ($\min(D_t, Q_{\text{recv}})$). Обучение напрямую на сырых продажах без `Uncensoring` создаёт нисходящую спираль дефицита.
5. **Скрытые операционные сдвиги в факте:**
   - при ценовом промо (`promo_discount_pct > 0`) `qty_full_price == 0`, весь дневной объём уходит в `qty_promo`; а при **`basket_threshold_gift`** (`3 769` строк) `promo_discount_pct == 0.0` и продажи лежат в `qty_full_price`;
   - 28 из 77 SKU запускаются в 2025–2026 гг. (холодный старт, первые 14 дней — `availability_known = False`);
   - 45% постов `organic_mention` в SMM намеренно не дают эффекта (ловушка для переобучения);
   - в прогнозе погоды присутствует шум $T+1$ ($\sigma_T \approx 1{,}7^\circ\text{C}$, ложные тревоги/пропуски дождя), а `forecast_temp_delta_7d` из файла генератора задевает `actual_temp` за неполный день `t-1` (поэтому пересчитывается в `features.py` по закрытым дням $\le t - 2$).
6. **Три параллельных мира (`weak`, `base`, `strong`):** созданы для проверки, что модель не переобучается на слабые внешние сигналы.

---

## 2. Почему `Quantile Grid GBDT + CQR + HiGHS MILP` — лучший выбор

| Подход | Плюсы | Почему проигрывает на нашей задаче |
| --- | --- | --- |
| Точечный прогноз + нормальное $\sigma$ | Простота реализации | Для медленных SKU ($< 2$ шт./день) и правоасимметричного спроса нормальное распределение неверно оценивает $q^* \approx 0{,}85\text{–}0{,}94$. |
| Параметрический GLM / DeepAR (NegBin) | Гладкий параметрический хвост | На 58 тыс. строк с 28 новинками и богатыми табличными взаимодействиями табличный GBDT быстрее, точнее и не требует GPU. |
| Прямая оптимизация `End-to-End Newsvendor Loss` | Сразу минимизирует рубли | При смене цены, скидки или стратегии (`lean`/`balance`/`stock`) модель нужно переобучать с нуля. |
| **`Quantile Grid GBDT` + `CQR` + `MILP` (Наш выбор)** | Непараметрические квантили, лог-шкала сглаживает масштаб, CQR калибрует ширину, MILP мгновенно пересчитывает любые $p, c, g$ и даёт `lean`/`balance`/`stock`, 20 сценариев и SHAP | Требует строгой защиты от утечек (`LT_safe`) и корректного расчёта `Co_eff` (что уже решено в `domain/economics.py`). |

---

## 3. Оптимальный рецепт обучения: шаг за шагом

### Шаг 1. Правильный таргет и честный Uncensoring

1. **Формула дневного факта до 21:00:** `qty_sold_daytime = qty_full_price + qty_promo` (при сохранении `qty_full_price`, `qty_promo` и `promo_type` как раздельных источников признаков).
2. **Фильтр валидных дней (`is_valid_target`):** исключить `op_override == "store_closed"` (`01.01`), дни с `qty_received == 0`, дни с `delivery_delay_min > 120` и сбои баланса `DQ-01`.
3. **Оценка $W(h)$ строго на `Train`:** `OrderStatProfileEstimator` по `(last_sale_hour, qty_sold_daytime)` в чистые дни (`is_stockout == False`, `delivery_delay_min == 0`) — без подглядывания в параметры `simulation.py`.
4. **Восстановление и веса:**
   - чистые дни $\to \hat{D} = S$, `weight = 1.0`;
   - поздний стоп-лист ($W(h_{\text{last}}) \ge 0{,}70$) $\to \hat{D} = \min(S / W(h_{\text{last}}),\ 2{,}0 \cdot S)$, `weight = 0.8`;
   - ранний стоп-лист ($W(h_{\text{last}}) < 0{,}50$) $\to$ ограничение $M_{\text{cap}} = 2{,}0$, `weight = 0.45`.
   - При доле дней со стоп-листом по SKU $> 35\%$ поддерживается переключение на `Censored Pinball Loss`.
5. **Таргет:** $z = \ln(1 + \hat{D})$. Никакого клиппинга или округления до инференса.

### Шаг 2. Признаки без утечек и обработка новинок

- **Ядро V1 (база):**
  - Категориальные: `sku_id`, `workshop_id` (`dept`), `subcat` (13 групп), `price_tier`, `sku_thermal_profile`, `evening_discount_50`.
  - Лаги по $z = \ln(1 + \hat{D})$ со сдвигом **строго $\ge \text{LT}_{\text{safe}}$** (`LT_safe = 2` при `LT = 1, cut_off = 14:00`): `lag_2`, `lag_3`, `lag_7`, `lag_14`, `lag_21`, `lag_28`, `same_dow_{mean,std,max,iqr}_4w`, `roll_{mean,std}_14d`, `trend_7_28`, `roll_stockout_rate_28d`.
  - Иерархические агрегаты ($\ge \text{LT}_{\text{safe}}$): скользящее среднее `subcat` и `workshop_id`.
  - Промо и цена: `promo_type` (явно разделяет `price_cut_sku`, `dish_of_day_30`, `basket_threshold_gift`), `promo_discount_pct`, `promo_cooldown`, `cannibalization_group_promo`, `ln(1 + unit_price_rub)`.
- **Контекст V2 (проверяется через FVA):**
  - Календарь: `dow`, `is_weekend`, `is_working_day_transfer`, `doy_sin/cos`, `holiday_tier`, `holiday_phase`, `op_override`, вычисленный `is_maslenitsa`.
  - Выплаты: `income_window`, `payout_intensity_index`, `is_shifted_payday_friday`, `days_since_major_payout`.
  - Погода (только `forecast_*`!): `forecast_apparent_temp_max`, пересчитанный по датам $\le t - 2$ `temp_delta_7d`, `forecast_precip_bucket`, `forecast_wind_gust_alert`, `forecast_ice_snow_flag`.
  - SMM и новизна: `smm_event_type`, `sku_age_days`, `novelty_phase`, `new_competitors_in_subcat`.

**Холодный старт 28 новинок (`sku_age_days < 14`):**  
Недостающие лаги заполняются **иерархическим прокси** (среднее $\bar{z}$ по `(workshop_id, subcat, price_tier)` на том же дне недели $\le t - \text{LT}_{\text{safe}}$) при сохранении `sku_age_days` и `is_cold_start = True`. Одновременно при генерации сценариев для `backend/orders` новинки помечаются `availability_known: false`, чтобы сервер не формировал ложную авторекомендацию при неизвестном риске.

### Шаг 3. Архитектура GBDT и регуляризация квантилей

Рекомендуется **LightGBM** (`objective="quantile"`, `alpha=tau`) как основной движок и **CatBoost** (`Quantile:alpha=tau`) как претендент в `Champion vs Challenger`. Гиперпараметры разделены на два пресета:

| Группа квантилей | Пресет LightGBM (ориентир для ~58 тыс. строк) | Зачем так |
| --- | --- | --- |
| **Середина ($\tau \in [0{,}25;\ 0{,}75]$)** | `num_leaves=31`, `max_depth=6`, `min_child_samples=40`, `colsample_bytree=0.8`, `subsample=0.8`, `reg_lambda=2.0`, `learning_rate=0.03` | Хорошо ловит нелинейности праздников, промо и термопрофилей |
| **Хвосты ($\tau \in \{0{,}05,\ 0{,}15,\ 0{,}85,\ 0{,}95\}$)** | `num_leaves=15`, `max_depth=5`, `min_child_samples=80`, `colsample_bytree=0.75`, `reg_lambda=5.0`, `learning_rate=0.03` | Запрещает деревьям запоминать единичные выбросы $Z_t$ или шумовые `organic_mention` в хвостах |

После инференса применяется построчная **изотоническая сортировка (`np.sort`)**.

### Шаг 4. Калибровка CQR на одном филиале

1. `Calibration` = последние **30 валидных дней** строго после `Train`.
2. Логарифмические остатки $r_{i,t}^{(\tau)} = z_{i,t} - \hat{z}_{i,t}^{(\tau)}$ и сдвиг $\Delta_{\text{CQR},\tau}$ с весами `sample_weight` и конечной поправкой.
3. **Стратификация на 1 точке (`tukhachevskogo-31`):** сравниваются глобальный сдвиг, стратификация по `workshop_id` (`TO_GO` vs `FACTORY`) и по `price_tier` ($\ge 200$ наблюдений в страте).
4. Обратный перевод: $\hat{D}_{i,\tau} = \max(\exp(\hat{z}_{i,\tau} + \Delta_{\text{CQR},\tau}) - 1,\ 0)$.

### Шаг 5. Схема валидации и ступенчатая лестница FVA

- `2024-01-01 .. 2025-12-31` — пространство для `Warmup` + `Train` + `Calibration` + `Rolling-Origin CV` (все эксперименты с фичами и пресетами делаются здесь).
- `2026-01-01 .. 2026-12-31` — **строгий holdout**.
- **Лестница FVA (`L0..L8`) на всех 3 мирах (`weak`, `base`, `strong`):** `AS-IS` $\to$ `Baseline (4w DOW)` $\to$ `GBDT Core` $\to$ `+Календарь/Масленица` $\to$ `+Выплаты` $\to$ `+Погода` $\to$ `+SMM/Новизна` $\to$ `+CQR` $\to$ `+HiGHS MILP`.
- **Критерий включения фичи:** блок V2 остаётся в финальной модели **только если** улучшает `Total NV_Loss` на `base` и `strong` и **не ухудшает** на `weak`.

---

## 4. Главные «грабли» (Top-8) и как их избежать

| № | Риск / Ошибка | Почему происходит | Как защититься |
| --- | --- | --- | --- |
| **1** | Модель заказывает «нуль» в ценовые промо-дни | `qty_full_price == 0` при `promo_discount_pct > 0` | Суммировать `qty_sold_daytime = qty_full_price + qty_promo`, сохраняя `promo_type` (для учёта `basket_threshold_gift`). |
| **2** | Закупка «под завязку» на вечернюю уценку | $0{,}5p \ge c \implies C_o \le 0$ у 69/69 уценяемых SKU | Использовать `EFFECTIVE_MARKDOWN_PENALTY` ($C_{o,\text{eff}} = 0{,}35 c$ и $C_o = c$ для 8 исключений и `31.12`) + тест `DQ-02`. |
| **3** | Подглядывание в `t-1` при `LT=1` | Заказ уходит в `14:00`, смена `t` не закрыта; `forecast_temp_delta_7d` использует `actual_temp[t-1]` | Использовать $\text{LT}_{\text{safe}} = 2$, пересчитывать `temp_delta_7d` строго по датам $\le t - 2$, поставить `Data Leakage Test`. |
| **4** | Утечка `actual_*` или `ground_truth_latent` | Поля `actual_*` лежат в `dim_calendar_features` | Очистка `actual_*` в `VzuhSynthAdapter` + `DQ-03` на каноническом слое. |
| **5** | Копирование узлов CDF из `simulation.py` | Искушение захардкодить `_inv_cdf_hour_vec` | Честный `OrderStatProfileEstimator` по `last_sale_hour` в `Train` (и `Hourly` для 1С). |
| **6** | Неверная трактовка `oracle_newsvendor_loss_rub` | В генераторе Оракул использует гауссово приближение, завышая потери на медленных NegBin SKU | Главные критерии `FVA` — относительно `AS-IS` и `Baseline`, а не `oracle_newsvendor_loss_rub`. |
| **7** | Ошибочная вечерняя уценка `31.12` или авторекомендация новинок | В `backend/orders` `markdown_at` фиксирован на `21:00`, а новинки не имеют истории наличия | При `no_evening_discount` (`31.12`) ставить `discountable: false`; при `< 14` дн. истории ставить `availability_known: false`. |
| **8** | Модель запоминает шумные посты `organic_mention` | 45% органических упоминаний в SMM имеют нулевой эффект | Усиленная регуляризация хвостов (`min_child_samples=80`) + проверка на сценарии `weak`. |
