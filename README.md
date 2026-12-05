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

Откройте [демо заявки](http://localhost:5173/?mode=demo) или [заявку через API](http://localhost:5173/?branch=demo), подставив идентификатор филиала в `branch`. Для проверки Django и PostgreSQL откройте [диагностику Vue](http://localhost:5173/health). При первом запуске API дожидается PostgreSQL и применяет миграции. Схема и интерактивная [документация API](http://localhost:8000/api/docs) доступны напрямую. Настройка, контракт заявки и проверка обоих режимов описаны в [руководстве по фронтенду](frontend.md).

Веб-приложение и API по умолчанию слушают только на `127.0.0.1`. Если порты заняты, задайте `WEB_PORT` и `API_PORT` в `.env`. PostgreSQL доступен контейнерам по имени `db`. Файл `.env.example` содержит только значения для локальной разработки. Храните свои значения в `.env`, этот файл исключён из Git.

## Ежедневная работа

Изменения Python в `backend/` и Vue в `frontend/src/` видны запущенным серверам. После изменения зависимостей пересоберите соответствующий сервис. Зависимости Python управляются через `uv` и зафиксированы в `backend/pyproject.toml` и `backend/uv.lock`. Для Vue и инструментов проверок используются отдельные `bun.lock`.

```sh
docker compose logs -f api worker beat web
docker compose exec api python -m unittest discover -s backend/tests -v
docker compose exec api python -m django test backend.planning -v 2
docker compose exec web bun --bun run typecheck
docker compose exec web bun --bun run build
docker compose exec web bun test
docker compose down
```

Обычный `docker compose down` сохраняет именованный том с данными. Флаг `-v` **удаляет локальную БД**. Для диагностики остановленной базы выполните `docker compose up -d --wait db` и нажмите «Проверить соединение» на странице `/health`.

## Проверки Git

Хуки включаются один раз для каждого клона командой из инструкции выше. Если у клона уже есть пользовательские хуки, сначала проверьте `git config --get core.hooksPath`. При коммите скрипт собирает снимок индекса Git и запускает в Docker только проверки подготовленных файлов Python и Vue/TypeScript/JavaScript. Ruff, oxlint и oxfmt работают в режиме проверки. Код на диске и индекс Git остаются без изменений. Для проверки кода нужны Docker и доступ к образам при первой сборке. Поднимать веб-приложение и базу не требуется.

```sh
./scripts/check-code staged
./scripts/check-code all
```

`all` проверяет весь код из индекса. После исправления файла добавьте нужные строки через `git add`. Заголовок коммита должен иметь вид `тип(область): описание`, например `feat(api): add health endpoint`. Эта проверка работает и при выключенном Docker.

## Проверки pull request

GitHub Actions запускает проверки при открытии и обновлении PR. В чистой среде workflow проверяет код, выполняет тесты Python, проверяет типы и сборку Vue. Затем проверяет ответы API через Vite при работающей базе, после её остановки и после восстановления. Если шаг упал, откройте его лог в Checks. Перед локальным `push` тесты автоматически не запускаются.
