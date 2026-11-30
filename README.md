# Backend API (FastAPI)

Бэкенд-сервис на **FastAPI**, **SQLAlchemy (async)** и **Alembic** с управлением зависимостями через `uv`.

## Стек

- **Framework:** FastAPI + Uvicorn
- **ORM & Migrations:** SQLAlchemy 2.x (`async_engine`, `asyncpg` / `aiosqlite`) + Alembic
- **Validation & Config:** Pydantic v2 (`pydantic-settings`)
- **Auth:** PyJWT

## Быстрый старт

### 1. Установка зависимостей

```bash
uv sync
```

### 2. Настройка окружения

Создай файл `.env` на основе `.env.example` в корне проекта и укажи переменные окружения:

Для постгреса

```env
DATABASE_URL= я скину
```

Для локального старта на SQLite можно указать:

```env
DATABASE_URL=sqlite+aiosqlite:///./app.db
```

### 3. Миграции базы данных (С ЭТИМ ОСТОРОЖНО, КОГДА БУДЕМ ДЕЛАТЬ РАЗНЫЕ ЗАДАЧИ С РАНЫМИ МОДЕЛЯМИ НАДО БУДЕТ ОСТОРОЖНО РАБОТАТЬ)

Создание и накатывание миграций когда меняете модели:

Создать новую миграцию после изменения моделей:

```bash
uv run alembic revision --autogenerate -m "описание, как коммиты в гите"
```

Применить миграции к текущей БД:

```bash
uv run alembic upgrade head
```

### 4. Запуск приложения

```bash
uv run uvicorn app.main:app --reload
```

Документация API будет доступна по адресу `http://127.0.0.1:8000/docs`.

## Переключение с SQLite на PostgreSQL (с чистой базой)

1. Обнови `DATABASE_URL` в `.env` на строку подключения к PostgreSQL (`postgresql+asyncpg://...`).
2. При необходимости удали старые ревизии из `alembic/versions/` (если начинаешь историю миграций с нуля под PostgreSQL).
3. Сгенерируй и примени миграцию:

```bash
uv run alembic revision --autogenerate -m "init_postgres"
uv run alembic upgrade head
```