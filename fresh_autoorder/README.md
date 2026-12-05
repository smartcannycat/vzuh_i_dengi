# `fresh-autoorder-service`

Автономный ML-микросервис автозаказа 1-дневных ultra-fresh товаров (`Anchor-Residual Quantile Grid GBDT` с 20 квантилями + `Rolling 30d CQR` + `HiGHS MILP`) со своим изолированным Docker-окружением и базой данных PostgreSQL 17 (Database-per-Service).

## Документация

- [ТЗ микросервиса](../docs/ml/FRESH_AUTOORDER_TZ.md)
- [Описание реализации](../docs/ml/FRESH_AUTOORDER_IMPLEMENTATION.md)
- [Датаконтракты и REST API](../docs/ml/FRESH_AUTOORDER_DATA_CONTRACTS.md)
- [Подход к обучению модели](../docs/ml/MODEL_TRAINING_APPROACH.md)
- [Отчёт о бэктесте FVA (`weak` / `base` / `strong`)](artifacts/fva_backtest_report.md)
- [Аудит реализации (первичный)](../docs/ml/FRESH_AUTOORDER_AUDIT_ISSUES.md)
- [Повторный аудит реализации V2](../docs/ml/FRESH_AUTOORDER_AUDIT_V2.md)

## Основные возможности

- **Строгая изоляция от утечек:** очистка `actual_*` в `VzuhSynthAdapter`, `DQ-01 .. DQ-06`, сдвиг признаков `LT_safe >= 2`, пересчёт `temp_delta_7d` по закрытым дням `<= t - 2`.
- **Квантильный прогноз и CQR:** 20-точечная квантильная сетка `QuantileGridModel` (LightGBM / CatBoost / numpy fallback) поверх якоря `same_dow_log_mean_4w` + изотоническая перестановка + стратифицированный Rolling-30d `CQRCalibrator` (включая страту `COLD_START` для новинок `< 28` дн.).
- **Оптимизация и сценарии:** `HighsMilpSolver` (`lean` / `balance` / `stock` с 3-уровневым каскадным fallback), генерация 20 почасовых сценариев для `backend/orders/evaluate_orders()` с поддержкой `backend_contract = "v1_legacy" | "v2_target"`.
- **PostgreSQL 17 + Alembic:** хранение запусков `forecast_runs`, позиций `forecast_items`, состояний `cqr_calibration_state`, профилей `hourly_profile_wh`, метаданных `model_registry_meta`, журнала `dq_audit_log` и правок `feedback_override_log`.
- **Playground и наблюдаемость:** интерактивный web Playground на `/`, Swagger `/docs`, `/health/live`, `/health/ready`, Prometheus `/metrics`, `X-Request-ID`, опциональный `Authorization: Bearer`.

## Автономный запуск (Docker Compose + PostgreSQL 17)

Из корня репозитория `vzuh_i_dengi`:

```sh
cp fresh_autoorder/.env.example fresh_autoorder/.env
docker compose -f fresh_autoorder/compose.yaml up --build -d
docker compose -f fresh_autoorder/compose.yaml ps
```

При старте контейнера `ml-autoorder` (порт `:8001`) автоматически применяются миграции `alembic upgrade head` в `ml-db`, загружается Champion-модель из `artifacts/models/` и запускается Uvicorn.

### Ключевые переменные окружения

| Переменная | По умолчанию (локально / Docker) | Назначение |
| --- | --- | --- |
| `ML_USE_POSTGRES` | `false` / `"true"` | Включает `PostgresStateRepository` вместо `InMemoryStateRepository` |
| `ML_BACKEND_CONTRACT` | `"v1_legacy"` | Формат ответа `/api/v1/scenarios/generate` (`"v1_legacy"` или `"v2_target"`) |
| `ML_API_TOKEN` | пусто (`None`) | При задании требует `Authorization: Bearer <token>` на `/api/v1/*` |
| `ML_ARTIFACTS_DIR` | `fresh_autoorder/artifacts/models` / `/app/artifacts/models` | Каталог сохранённых `.pkl` и `.meta.json` моделей |
| `ML_FVA_DIR` | `fresh_autoorder/artifacts` / `/app/artifacts` | Каталог с `fva_{base,weak,strong}.json` для Playground |

## Локальный запуск тестов и бэктеста

Из корня репозитория `vzuh_i_dengi`:

```sh
PYTHONPATH=fresh_autoorder python -m unittest discover -s fresh_autoorder/tests -v
PYTHONPATH=fresh_autoorder python -m app.ml.backtest_fva --scenarios base weak strong --backend lightgbm
```
