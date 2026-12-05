# `synthetic_generator` (`vzuh-synth`)

Модульный генератор 3-летнего посуточного датасета (`2024-2026`, 77 SKU, Тухачевского, 31) и автоматический 6-гейтовый валидатор реалистичности по спецификации [10-synthetic-data-generator-spec.md](../research/10-synthetic-data-generator-spec.md).

## Архитектура модулей (`src/vzuh_synth/`)

- **Слой 1 (Конфиг и внешние данные):**
  - `config.py` - пути проекта и рекурсивный загрузчик YAML-сценариев (`base`, `weak`, `strong`);
  - `weather.py` - клиент Open-Meteo (Владивосток `43.155851, 131.932107`) и модель шума 24ч прогноза `T+1`;
  - `catalog.py` - сборка `dim_sku` из [sku_catalog_v1.csv](../data/sku_catalog_v1.csv) (импутация 5 пропусков себестоимости, тиры, термопрофили, даты запуска).
- **Слой 2 (Доменные признаки):**
  - `calendar_vl.py` - производственный календарь РФ `2024-2026`, локальные даты Владивостока и потоки выплат с переносами ч. 8 ст. 136 ТК РФ;
  - `promos_smm.py` - промо-акции, постпромо-спад (`cooldown`), каннибализация и ритм Telegram SMM.
- **Слой 3 (Стохастический мир и физика витрины):**
  - `demand_dgp.py` - мультипликаторы скрытого спроса, гетерогенность SKU (`RetailSynth`) и общий скрытый трафик дня `Z_t`;
  - `simulation.py` - векторизованный (NumPy) цикл витрины: «живой менеджер» `AS-IS`, 3 фазы дня, `H2` и аналитическая CDF для `last_sale_hour`;
  - `calibration.py` - итеративная калибровка ноября 2026 под факт `sku_catalog_v1.csv`.
- **Слой 4 (Оркестрация, валидация, CLI):**
  - `pipeline.py` - сборка и экспорт 4 таблиц (`Parquet` + `CSV`) в `data/synthetic/<scenario>/`;
  - `validator.py` - 6 автоматических гейтов приёмки (`Polars` + `NumPy`) и отчёт `reconciliation_and_fidelity_report.md`;
  - `cli.py` - точка входа CLI (`fetch-weather`, `generate`, `validate`, `all`).

## Запуск и качество кода

```bash
cd synthetic_generator
uv sync --python 3.12

# Полный цикл: погода + 3 сценария (base/weak/strong) + 6 гейтов валидации
uv run python -m vzuh_synth.cli all

# Линтер и форматирование (также подключены в lefthook.yml)
uv run ruff check src
uv run ruff format --check src
```
