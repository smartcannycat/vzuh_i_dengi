# `fresh-autoorder-service`

Автономный ML-микросервис автозаказа 1-дневных ultra-fresh товаров (`Quantile Grid GBDT` + `CQR` + `HiGHS MILP`) со своим Docker-окружением и собственной базой данных PostgreSQL (Database-per-Service).

## Документация

- [ТЗ микросервиса](../docs/ml/FRESH_AUTOORDER_TZ.md)
- [Описание реализации](../docs/ml/FRESH_AUTOORDER_IMPLEMENTATION.md)
- [Датаконтракты и REST API](../docs/ml/FRESH_AUTOORDER_DATA_CONTRACTS.md)
- [Подход к обучению модели](../docs/ml/MODEL_TRAINING_APPROACH.md)

## Автономный запуск (Docker Compose)

```sh
cd fresh_autoorder
cp .env.example .env
docker compose up --build -d
docker compose ps
```

## Запуск тестов без Docker (Итерация 1: чистый Python 3.12+)

Из корня репозитория `vzuh_i_dengi`:

```sh
PYTHONPATH=fresh_autoorder python3 -m unittest discover -s fresh_autoorder/tests -v
```
