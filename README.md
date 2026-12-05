# Syloria

Сервис архива доступных Telegram Business сообщений. Бот (@SyloriaBot) подключается
к Business-аккаунту через официальный Telegram Bot API и сохраняет приходящие
сообщения, их версии и метаданные вложений в PostgreSQL и файловое хранилище.

> **Текущий статус:** реализованы идемпотентный inbox (`processing_events`),
> обработчики Business Updates (`business_connection`, `business_message`,
> `edited_business_message`, `deleted_business_messages`), архивирование
> сообщений с историей версий, метаданными пересылок/альбомов и вложениями
> (файлы > 20 МБ сохраняются с метаданными и статусом `unavailable_too_large`).
> Не реализованы пока: пробный период, квоты, подписки, админ-панель,
> уведомления и очистка по сроку хранения — по `docs/development_plan.md`.

## Стек

- Python 3.12+
- aiogram 3 — Telegram Bot API / Business Updates
- FastAPI + uvicorn — HTTP webhook и API
- SQLAlchemy 2 (async, asyncpg) + Alembic + PostgreSQL
- pydantic / pydantic-settings — конфигурация и валидация
- pytest + pytest-asyncio, Ruff — тесты и линтер
- Docker / Docker Compose — локальный запуск

## Структура проекта

```text
src/syloria/
  app.py                 # фабрика FastAPI-приложения
  config.py              # настройки из переменных окружения (.env)
  bot/                   # aiogram: dispatcher, роутеры business-обновлений
  api/                   # health-эндпоинты и Telegram webhook
  core/                  # жизненный цикл, логирование, middleware, исключения
  database/              # модели SQLAlchemy и async-сессии
  domain/                # предметные правила (расчёт срока хранения)
  repositories/          # tenant-scoped репозитории + inbox (processing_events)
  services/              # бизнес-сервисы: inbox, connections, archive, deletions
  security/              # проверка секрета webhook
  storage/               # интерфейс хранилища и локальная реализация
migrations/              # Alembic-миграции схемы БД
docs/                    # архитектура, модель данных, план, риски
tests/                   # unit- и integration-тесты
docker/                  # entrypoint контейнера
Dockerfile, docker-compose.yml, alembic.ini, pyproject.toml
```

## Требования к окружению

- Python 3.12 или новее;
- PostgreSQL 15+ (используются составные внешние ключи и `SET NULL (column)`);
- Docker и Docker Compose — для контейнерного запуска;
- токен бота от @BotFather.

## Настройка `.env`

Скопируйте `.env.example` в `.env` и заполните значения:

```dotenv
APP_ENV=development
LOG_LEVEL=INFO

BOT_TOKEN=<токен от @BotFather>
BOT_MODE=disabled          # disabled | polling | webhook

# Обязателен при BOT_MODE=webhook (A-Z, a-z, 0-9, _ и -):
TELEGRAM_WEBHOOK_SECRET=<случайная строка>

# Публичный HTTPS-URL эндпоинта (только BOT_MODE=webhook):
# TELEGRAM_WEBHOOK_URL=https://<ваш-домен>/telegram/webhook

DATABASE_URL=postgresql+asyncpg://<user>:<password>@<host>:5432/<db>
STORAGE_PATH=./var/storage
TIMEZONE=UTC
```

Реальный `.env` не коммитится (`.gitignore`).

## PostgreSQL

Схема создаётся миграциями Alembic (14 таблиц, см. `docs/database.md`):

```bash
# из корня проекта, при активированном окружении с зависимостями
$env:DATABASE_URL = "postgresql+asyncpg://syloria:syloria@localhost:5432/syloria"
py -3.12 -m alembic upgrade head
```
```

`DATABASE_URL` берётся из окружения или `.env` (`migrations/env.py`).

Локальный PostgreSQL для разработки проще всего поднять через Docker Compose
(см. ниже) — там же поднимается приложение.

## Локальный запуск

### Вариант 1: Docker Compose (рекомендуется)

```bash
docker compose up --build
```

Compose поднимает PostgreSQL 17 и приложение. Entrypoint ждёт готовности БД,
применяет `alembic upgrade head` и запускает uvicorn. Приложение доступно на
`http://localhost:8000`:

- `GET /health/live` — процесс жив;
- `GET /health/ready` — PostgreSQL доступен;
- `POST /telegram/webhook` — приём Updates (только `BOT_MODE=webhook`).

Переменные для Compose задаются в `.env` или через окружение shell
(см. `docker-compose.yml`).

### Вариант 2: без Docker

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate; Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"

# PostgreSQL должен быть доступен по DATABASE_URL из .env
alembic upgrade head
uvicorn syloria.app:create_app --factory --host 127.0.0.1 --port 8000
```

## Режимы бота

Режим задаётся `BOT_MODE`; одновременно работает только один способ доставки
Updates — они взаимоисключающие.

### `BOT_MODE=disabled` (по умолчанию)

Приложение не обращается к Telegram API. Полезно для проверки health-эндпоинтов
и разработки без бота. Webhook-эндпоинт в этом режиме отвечает 404.

### `BOT_MODE=polling`

Локальная разработка: приложение само запрашивает Updates через long polling.
Требуется только `BOT_TOKEN`. Не требует публичного HTTPS-адреса.
В тестовом окружении (`APP_ENV=test`) polling автоматически не запускается.

### `BOT_MODE=webhook`

Production-режим: Telegram присылает Updates на публичный HTTPS-эндпоинт
`POST /telegram/webhook`. Требуются:

- `TELEGRAM_WEBHOOK_SECRET` — проверяется в заголовке
  `X-Telegram-Bot-Api-Secret-Token`;
- `TELEGRAM_WEBHOOK_URL` — публичный HTTPS-адрес вида
  `https://<домен>/telegram/webhook`. При старте приложение регистрирует его
  через `setWebhook` с `secret_token` и списком `allowed_updates`
  (`business_connection`, `business_message`, `edited_business_message`,
  `deleted_business_messages`).

Если `TELEGRAM_WEBHOOK_URL` не задан, приложение не пытается регистрировать
webhook в Telegram — эндпоинт работает, но обновления не доставляются
(в журнал пишется предупреждение). HTTPS обязателен: http- и невалидные
URL отклоняются при загрузке конфигурации.

При завершении приложения polling останавливается, HTTP-сессия бота
закрывается, соединение с БД освобождается.

## Тесты

Unit-тесты не требуют базы данных:

```bash
pytest tests/unit -q --noconftest
```

Integration-тесты (`tests/integration`) требуют локальный PostgreSQL
с пользователем `postgres`/`postgres` (переопределяется `TEST_PG*` /
`TEST_DATABASE_URL`). Внимание: тестовая сессия **пересоздаёт базу
`syloria_test`** (`DROP DATABASE ... WITH (FORCE)` + `CREATE DATABASE`) и
применяет миграции — запускайте только на выделенной тестовой БД:

```bash
pytest -q
```

## Линтер и форматирование

```bash
ruff check .
ruff format --check .
```

## Документация

- `AGENTS.md` — правила работы над проектом;
- `docs/architecture.md` — архитектура и границы Telegram Business API;
- `docs/database.md` — модель данных PostgreSQL;
- `docs/development_plan.md` — этапы разработки и критерии готовности MVP;
- `docs/technical_risks.md` — риски и открытые вопросы.
