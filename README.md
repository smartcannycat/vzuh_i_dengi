# Вжух и Суши

Сервис помогает филиалам рассчитывать заказы и распределять их между цехами. Цель — сохранить популярные блюда в продаже до вечера и сократить списания.

- [Архитектура сервиса заказов](docs/README.md)
- [Модуль расчёта, пример и тесты](backend/README.md)

## Первый запуск

Нужны Git и работающий Docker с плагином Compose v2 (проверено на 2.40). Команды выполняются из корня репозитория в терминале macOS или Linux. На Windows используйте терминал WSL2 с доступом к Docker. Для первой сборки нужен интернет. Python и Bun устанавливаются в образы.

```sh
cp .env.example .env
git config --local core.hooksPath .githooks
docker compose up --build -d
docker compose ps
```

Откройте [страницу Vue](http://localhost:5173). Она отправляет запрос в [Django Ninja через прокси Vite](http://localhost:5173/api/health). Надпись «API и PostgreSQL доступны» означает, что Django выполнил запрос к базе. При первом запуске API дожидается PostgreSQL и применяет миграции. Схема и интерактивная [документация API](http://localhost:8000/api/docs) доступны напрямую.

Веб-приложение и API по умолчанию слушают только на `127.0.0.1`. Если порты заняты, задайте `WEB_PORT` и `API_PORT` в `.env`. PostgreSQL доступен контейнерам по имени `db`. Файл `.env.example` содержит только значения для локальной разработки. Храните свои значения в `.env`, этот файл исключён из Git.

## Ежедневная работа

Изменения Python в `backend/` и Vue в `frontend/src/` видны запущенным серверам. После изменения зависимостей пересоберите соответствующий сервис. Зависимости Python зафиксированы с хешами в `backend/requirements.lock`. Для Vue и инструментов проверок используются отдельные `bun.lock`.

```sh
docker compose logs -f api web
docker compose exec api python -m unittest discover -s backend/tests -v
docker compose exec web bun --bun run typecheck
docker compose exec web bun --bun run build
docker compose down
```

Обычный `docker compose down` сохраняет именованный том с данными. Флаг `-v` **удаляет локальную БД**. Для диагностики остановленной базы выполните `docker compose up -d --wait db` и нажмите «Проверить соединение» на странице Vue.

## Проверки Git

Хуки включаются один раз для каждого клона командой из инструкции выше. Если у клона уже есть пользовательские хуки, сначала проверьте `git config --get core.hooksPath`. При коммите скрипт собирает снимок индекса Git и запускает в Docker только проверки подготовленных файлов Python и Vue/TypeScript/JavaScript. Ruff, oxlint и oxfmt работают в режиме проверки. Код на диске и индекс Git остаются без изменений. Для проверки кода нужны Docker и доступ к образам при первой сборке. Поднимать веб-приложение и базу не требуется.

```sh
./scripts/check-code staged
./scripts/check-code all
```

`all` проверяет весь код из индекса. После исправления файла добавьте нужные строки через `git add`. Заголовок коммита должен иметь вид `тип(область): описание`, например `feat(api): add health endpoint`. Эта проверка работает и при выключенном Docker.

## Проверки pull request

GitHub Actions запускает проверки при открытии и обновлении PR. В чистой среде workflow проверяет код, выполняет тесты Python, проверяет типы и сборку Vue. Затем проверяет ответы API через Vite при работающей базе, после её остановки и после восстановления. Если шаг упал, откройте его лог в Checks. Перед локальным `push` тесты автоматически не запускаются.

## ML-микросервис автозаказа (`fresh-autoorder-service`)

Документация по проектированию, обучению и интеграции отдельного ML-микросервиса автозаказа (Quantile Grid GBDT + CQR + HiGHS MILP) поверх синтетических данных `vzuh-synth` (без изменения генератора) и с поддержкой 3 вариантов заказа и 20 сценариев для `backend/orders`:

- [Техническое задание (`FRESH_AUTOORDER_TZ.md`)](docs/ml/FRESH_AUTOORDER_TZ.md) — границы Фазы 1 (MVP) и Фазы 2 (Scale), функциональные и нефункциональные требования, экономика (`Cu`/`Co_eff`), три режима уценки, тесты и критерии приёмки Go/No-Go.
- [Детальное описание реализации (`FRESH_AUTOORDER_IMPLEMENTATION.md`)](docs/ml/FRESH_AUTOORDER_IMPLEMENTATION.md) — чистая архитектура (DDD, DI, async FastAPI), алгоритмы честного `OrderStatProfileEstimator` для $W(h)$, `LT_safe`, `HiGHS MILP`, генерации 3 стратегий и 20 сценариев, `Fallback` и итеративный план кода.
- [Техническая документация датаконтрактов (`FRESH_AUTOORDER_DATA_CONTRACTS.md`)](docs/ml/FRESH_AUTOORDER_DATA_CONTRACTS.md) — точные схемы 4 таблиц `vzuh-synth`, маппинг на 7 канонических сущностей, 6 Data Quality Gates, 8 таблиц PostgreSQL и контракты REST API `/api/v1/*`.
- [Подход к обучению модели (`MODEL_TRAINING_APPROACH.md`)](docs/ml/MODEL_TRAINING_APPROACH.md) — разбор особенностей данных `vzuh-synth`, пресеты GBDT, калибровка CQR, ступенчатая лестница FVA на `weak`/`base`/`strong` и защита от утечек.
