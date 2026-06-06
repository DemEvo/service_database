# TSpec: module_db — Unified Data Hub

> **Тип модуля:** Service Module (RPC-модель — сервер «на прослушке», отвечает на HTTP).
> **Статус:** Draft v1.2.
> **Изменение vs v1.1:** трейсы **исключены из БД**. Это отладочная телеметрия, а не доменное состояние; они остаются локальными файлами (как сейчас в `core/tracing.py`), а в проде под них — отдельный сервис. В БД живёт доменное состояние и состояние пайплайна, операционная телеметрия — за его границей.

---

## 1. Цель и роль в мета-проекте

`module_db` — центральный сервис хранения и состояния мета-проекта. Это **Service Module**: долгоживущий сервер, слушает HTTP, обслуживает оркестратор и стандартные модули по RPC.

Он решает:

* **Рабочий субстрат пайплайна.** Промежуточные артефакты (формализованная идея, нейтральный слой фактов, профили конкурентов) и состояние прогонов живут в БД, а не в файлах.
* **Единую правду (single source of truth)** для всех модулей в едином контракте.
* **Провенанс и трассируемость** — каждая запись привязана к прогону и идее, несёт источник.
* **Ручное управление (CRUD) + human-in-the-loop** через браузерную админку.
* **Самодокументируемый API** (OpenAPI/Swagger из FastAPI).

> **Вне зоны ответственности БД:** отладочные трейсы LLM-вызовов. Они остаются файлами; при необходимости в проде — отдельный сервис телеметрии.

### 1.1 Положение в архитектуре

```text
                    ┌─────────────────┐
                    │   Orchestrator  │  создаёт run, раздаёт run_id, читает состояние
                    └───────┬─────────┘
        раздаёт run_id      │
        ┌───────────────────┼────────────────────────┐
        ▼                   ▼                         ▼
┌──────────────┐   ┌──────────────────┐      ┌─────────────────┐
│ Standard Mod. │   │ Standard Mod.    │      │ Service Modules │
│ market-analys.│   │ marketing        │      │ math / convert. │
└──────┬───────┘   └────────┬─────────┘      └────────┬────────┘
       │ read inputs / write outputs / update status by run_id
       └──────────┬──────────┴─────────────────────────┘
                  ▼
          ┌───────────────────────┐
          │   module_db (RPC)     │  ← ЭТОТ МОДУЛЬ
          │   FastAPI + SQLite    │
          │   state-стор всего    │
          │   пайплайна + sqladmin│
          └───────────────────────┘
            (трейсы — мимо БД, в файлы)
```

### 1.2 Базовый принцип: БД = процесс И продукт

* **Процесс.** Состояние прогона и промежуточные данные каждой стадии хранятся в БД. Модуль получает не пути к файлам, а **`run_id`** — ручку в БД. По ней он читает свои входы (выходы предыдущих стадий) и пишет выходы.
* **Продукт.** Финальные отчёты тоже хранятся в БД как канонические записи. Файл `.md` становится **экспортом по запросу**, а не источником правды.
* **Граница принципа.** «БД = процесс» относится к доменному и пайплайновому состоянию, **не** к операционной телеметрии. Отладочные трейсы — вне БД.
* **Файлы — переходный экспорт.** На время миграции `market-analysis` с файлового I/O возможен file-export шим (§11.5), но направление — от файлов к БД.

---

## 2. Технологический стек

| Слой | Выбор | Обоснование |
|------|-------|-------------|
| Язык | Python 3.12+ | Согласовано (`market-analysis` — 3.10+; пин в `requirements`). |
| Фреймворк | FastAPI | Async, OpenAPI, RPC-контракт. |
| ORM | SQLAlchemy 2.0 | Миграция SQLite→PostgreSQL без переписывания логики. |
| БД | SQLite (`data/metaproject.db`) | Один файл; WAL-режим (§7.1). |
| Миграции | Alembic | Схема — публичный контракт, будет эволюционировать. |
| Валидация | Pydantic v2 + pydantic-settings | Согласовано (`pydantic>=2`). |
| Админка | sqladmin | CRUD + human-in-the-loop в браузере, без фронтенда. |
| Сервер | uvicorn | ASGI. |
| Тесты | pytest + TestClient | Согласовано с `market-analysis`. |

---

## 3. Архитектура данных (контракт)

Схема описывает **полный цикл пайплайна**, а не только финальные таблицы. Принцип «Python владеет ID/записями» сохраняется: позиционные метки `[F#]/[C#]` присваивает Python и хранит в `*_ref`; PK таблиц — суррогатные.

### 3.1 `projects` — идея (поглощает `validated_idea`)

| Поле | Тип | Описание |
|------|-----|----------|
| `id` | PK | |
| `slug` | String, unique | Машинный ID идеи. |
| `title` | String | |
| `raw_idea` | Text | Исходный текст (`raw_idea.txt`). |
| `domain` | String, nullable | Вычисляется на Этапе 0 (доменная нейтральность). |
| `offering_type` | String, nullable | Тип предложения. |
| `search_keywords` | JSON, nullable | Локализованные ключи поиска. |
| `lang_config` | JSON, nullable | `search_language` / `output_language` / `business_culture` / `founder_language` (план i18n Babel Fish). |
| `created_at` | DateTime | |

БД остаётся **языко- и домен-нейтральной**: хранит строки как есть, тон/язык задают модули.

### 3.2 `runs` — исполнение пайплайна (ядро «процесса»)

| Поле | Тип | Описание |
|------|-----|----------|
| `id` | PK | Это и есть `run_id`, который раздаёт оркестратор. |
| `project_id` | FK → projects | |
| `status` | Enum | `pending / running / awaiting_approval / approved / rejected / done / failed`. |
| `current_stage` | String/Int | `0` формализация · `1` параллельный анализ · `2` синтез. |
| `gatekeeper_retries` | Integer, default 0 | Счётчик retry; при исчерпании → `failed` (`RetriesExhausted`). |
| `started_at` / `approved_at` / `finished_at` | DateTime, nullable | `awaiting_approval` = пауза `Y/n`. |
| `created_at` | DateTime | |

### 3.3 `market_facts`

| Поле | Тип | Описание |
|------|-----|----------|
| `id` | PK | |
| `run_id` | FK → runs | Привязка к прогону. |
| `fact_ref` | String, nullable | Позиционная метка `[F#]`. |
| `indicator` | String | |
| `value` | String | **Намеренно строка**: сохраняет локальные форматы (`99,2`), не провоцирует вычислений (whitelist). |
| `unit` | String, nullable | |
| `source` | String | |
| `source_url` | String, nullable | |
| `created_at` | DateTime | |

### 3.4 `competitors`

| Поле | Тип | Описание |
|------|-----|----------|
| `id` | PK | |
| `run_id` | FK → runs | |
| `competitor_ref` | String, nullable | Позиционная метка `[C#]`. |
| `name` | String | |
| `utp` | Text | |
| `pricing_model` | Text | |
| `audience` | String | |
| `source_url` | String, nullable | **Закрывает баг `competitor_source_map.json`**. |
| `is_aggregator` | Boolean, default False | Перенос флага агрегатора. |
| `created_at` | DateTime | |

### 3.5 `reports` — синтез (продукт)

| Поле | Тип | Описание |
|------|-----|----------|
| `id` | PK | |
| `run_id` | FK → runs | |
| `kind` | Enum | `opportunity` (отчёт A) / `decision` (отчёт B). |
| `content` | Text | Markdown — каноническое хранение; файл = экспорт. |
| `language` | String | |
| `status` | Enum | `draft / validated`. |
| `created_at` | DateTime | |

### 3.6 Синхронизация контракта со схемами модулей

Pydantic-схемы `module_db` должны соответствовать `schemas.py` из `market-analysis` (`CompetitorProfile` и т.п.). Дрейф контракта реален → долгосрочно выделить общий пакет схем мета-проекта (§11.7).

---

## 4. API-контракт

Префикс версионируется: **`/v1`**. Тело — JSON. Ошибки — единый формат `{"detail": ..., "code": ...}`.

### 4.1 Служебные
* `GET /health` — readiness-проба: `{"status":"ok","db":"ok"}`.

### 4.2 Идеи
* `GET /v1/projects` · `POST /v1/projects` (идемпотентно по `slug`) · `GET /v1/projects/{id}`.

### 4.3 Прогоны (жизненный цикл — сердце «процесса»)
* `POST /v1/runs` — создать прогон для идеи (→ `run_id`).
* `GET /v1/runs/{id}` — полное состояние (статус, стадия, счётчики, ссылки на данные).
* `PATCH /v1/runs/{id}` — перевести стадию/статус (`running`, `done`, `failed`), инкремент `gatekeeper_retries`.
* `POST /v1/runs/{id}/approve` — **human-in-the-loop**: `awaiting_approval` → `approved`.
* `POST /v1/runs/{id}/reject` — `→ rejected`.

### 4.4 Данные стадий (scoped к прогону)
* Факты: `GET /v1/runs/{id}/facts` · `POST /v1/runs/{id}/facts/bulk` (один round-trip на пачку ветки).
* Конкуренты: `GET /v1/runs/{id}/competitors?is_aggregator=` · `POST /v1/runs/{id}/competitors/bulk`.
* Отчёты: `GET /v1/runs/{id}/reports` · `POST /v1/runs/{id}/reports` · `GET /v1/reports/{id}/export?format=md`.

### 4.5 Идемпотентность (защита от gatekeeper-retry)
Повторный bulk-POST при retry не должен плодить дубли. Стратегия (§11.6): заголовок `Idempotency-Key` (например, `run_id` + стадия) на bulk-эндпоинтах, либо `dedup_hash` + upsert.

---

## 5. Интеграционный контракт (run_id вместо файлов)

Контракт «файл→файл» заменяется на «**`run_id`→`run_id`**»:

1. Оркестратор: `POST /v1/projects` (если новой идеи), затем `POST /v1/runs` → получает `run_id`.
2. Оркестратор по RPC передаёт модулю **`run_id`** (не пути к файлам).
3. Модуль по `run_id`: читает конфиг идеи (`domain`, `lang_config`) и выходы прошлых стадий из БД; пишет свои выходы (`/facts/bulk`, `/competitors/bulk`, `/reports`); двигает статус через `PATCH`. Отладочные трейсы пишет в локальные файлы, мимо БД.
4. Human-gate: после Этапа 0 прогон → `awaiting_approval`; одобрение через API или админку → модуль/оркестратор возобновляет.

Интерфейс обмена — JSON; `module_db` валидирует вход своими Pydantic-схемами (defense-in-depth).

---

## 6. Структура проекта

```text
module_db/
├── data/                      # файлы .db (в .gitignore)
├── app/
│   ├── __init__.py
│   ├── main.py                # фабрика FastAPI, lifespan, WAL-прагма
│   ├── config.py              # Settings через os.getenv / pydantic-settings
│   ├── database.py            # engine, session, Base
│   ├── models.py              # SQLAlchemy ORM (projects, runs, facts, competitors, reports)
│   ├── schemas.py             # Pydantic request/response (контракт)
│   ├── admin.py               # sqladmin + auth (CRUD + approve)
│   ├── deps.py                # сессия БД, авторизация
│   └── routers/
│       ├── projects.py
│       ├── runs.py
│       ├── facts.py
│       ├── competitors.py
│       └── reports.py
├── migrations/                # Alembic
├── tests/
├── requirements.txt
├── .env.example
├── Makefile                   # run / test / migrate
└── run.py                     # запуск uvicorn
```

---

## 7. Нефункциональные требования

### 7.1 Конкурентность и SQLite

Параллельные ветки Этапа 1 (`asyncio.gather`: рынок ‖ конкуренты) пишут в **один SQLite-файл одновременно** → конкуренция за единственного писателя (`database is locked`). Обязательно:

* **WAL-режим** (`PRAGMA journal_mode=WAL`) + **`busy_timeout`** (~5000 мс).
* **Батч-запись на конце ветки** (bulk одной транзакцией) вместо построчного стриминга — главный приём против контеншена.
* Async-стек (`aiosqlite`) **не снимает** лимит одного писателя SQLite; реальное решение при росте записи — батчинг и/или PostgreSQL (§9). Стартовая рекомендация — синхронный SQLAlchemy + `def`-эндпоинты в threadpool.

### 7.2 Конфигурация
`os.getenv` / pydantic-settings: `DB_URL`, `APP_HOST`, `APP_PORT`, `API_TOKEN`. `DB_URL` позволяет сменить SQLite→PostgreSQL одной переменной.

### 7.3 Миграции
Alembic с первого дня — защищает данные при эволюции схемы.

### 7.4 Безопасность
Бинд по умолчанию `127.0.0.1`; shared-secret `X-API-Token` на write-эндпоинтах (опц., §11.6); auth-бэкенд на `sqladmin`.

### 7.5 Наблюдаемость
Наблюдаемость пайплайна обеспечивается **состоянием прогона** в БД (`runs.status` / `current_stage` / `gatekeeper_retries`) плюс структурированным логированием HTTP-запросов сервиса. **Отладочные трейсы LLM-вызовов в БД не пишутся** — они остаются локальными файлами (как в `core/tracing.py`); под продовую телеметрию выделяется отдельный сервис.

### 7.6 Тесты
pytest + TestClient на временном/`:memory:` SQLite. Покрыть: жизненный цикл прогона (включая approve/reject), bulk + идемпотентность, фильтры, контракт ошибок.

---

## 8. Админка (sqladmin)
Вьюхи для `Project`, `Run`, `MarketFact`, `Competitor`, `Report`. Через неё же — ручное одобрение прогонов (human-in-the-loop). Доступ `/admin` под auth.

---

## 9. Совместимость и переносимость
* **SQLite→PostgreSQL:** меняется только `DB_URL`; PG дополнительно **снимает лимит одного писателя**. Учесть отличия типов (`Boolean`, timezone-aware `DateTime`).
* **Бэкап:** копирование `data/metaproject.db` (при WAL — после checkpoint или вместе с `-wal`/`-shm`).

---

## 10. Связь с открытыми задачами `market-analysis`

| Задача | Как поддерживается здесь |
|--------|--------------------------|
| 6.2 баг `competitor_source_map.json` | `competitors.source_url` — URL не теряется; карта строится запросом. |
| 6.1 ID-трассируемость `[F#]/[C#]` | `*_ref` — хаб хранит позиционные ID как авторитетный источник. |
| Фильтр агрегаторов | `competitors.is_aggregator` + фильтр в API. |
| i18n / доменная нейтральность | `projects.domain` / `search_keywords` / `lang_config`; БД нейтральна. |
| Gatekeeper / RetriesExhausted | `runs.gatekeeper_retries` + статус `failed`. |
| Human-in-the-loop пауза | статус `awaiting_approval` + `POST /approve`. |
| Слой трейсов | **вне БД** — остаётся файловым (отладка), при необходимости отдельный сервис. |

---

## 11. Открытые решения

1. **БД как субстрат (процесс + продукт)** — принято; файлы = экспорт.
2. **Глубина state-машины прогона.** Моделировать `runs` со статусами/стадиями/паузой сразу (рекомендация — да)?
3. **Трейсы — вне БД, в локальных файлах** — **решено**. Остаётся подтвердить: хранить ли Markdown-отчёты в БД как строки (рекомендация — да, это «продукт»)?
4. **Sync + батчинг vs async + aiosqlite** для параллельных веток (рекомендация — sync + батч-запись).
5. **Миграция `market-analysis` с файлового I/O.** Поэтапно (сначала факты/конкуренты), с file-export шимом на переход?
6. **Авторизация / идемпотентность.** `X-API-Token` + `Idempotency-Key` с первого дня?
7. **Общий пакет схем мета-проекта** (против дрейфа контракта) — сейчас или позже?

---

## 12. Рекомендуемый приоритет бэклога

1. **P0 — каркас + state-стор:** FastAPI + SQLAlchemy + SQLite (WAL); модели `projects`/`runs`/`market_facts`/`competitors`; жизненный цикл прогона (`/runs`, `/approve`, `PATCH`); CRUD + bulk; `GET /health`; sqladmin.
2. **P0 — интеграция по `run_id`:** перевод стадий `market-analysis` с файлов на БД (старт — факты/конкуренты), bulk + идемпотентность.
3. **P1 — `reports` (каноничный Markdown) + export-шим.**
4. **P1 — Alembic, конфиг `os.getenv`, токен на write; `source_url`/`is_aggregator`/`*_ref`** (закрывает 6.1/6.2).
5. **P2 — PostgreSQL-путь** (снимает лимит записи), общий пакет схем.

---

## 13. Стартовые команды

```bash
python -m pip install -r requirements.txt   # fastapi, uvicorn, sqlalchemy>=2, sqladmin, alembic, pydantic>=2, pydantic-settings, pytest, httpx
make run            # uvicorn app.main:app --reload (или python run.py)
make migrate        # alembic upgrade head
make test           # pytest
# Swagger:  http://localhost:8000/docs
# Админка:  http://localhost:8000/admin
```