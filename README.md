# Ceramika · модули А и Б

Ceramika связывает рецептуры плитки, производственные партии и лабораторные решения. По партии можно восстановить, какое сырьё и какие версии нормативов использовали, кто выполнял операции и по какой причине лаборатория приняла решение.

| Модуль | Содержание |
| --- | --- |
| А · база данных | PostgreSQL, 29 таблиц SQLModel, связи, история, тестовое наполнение. |
| Б · API | FastAPI, авторизация по Bearer-токену, ролевой доступ, JSON, пагинация и Swagger. |

SQLModel описывает модели поверх SQLAlchemy. Alembic управляет схемой, psycopg подключает PostgreSQL, Uvicorn запускает FastAPI.

## Запуск в Windows

Если PostgreSQL и `.venv` уже настроены, откройте `start.bat` двойным щелчком. Он запускает API и открывает Swagger. Чтобы остановить сервер, запущенный этим батником, нажмите `Ctrl+C` в его окне.

Установите Python 3.11+ и PostgreSQL. В pgAdmin создайте базу `ceramika` и роль `ceramika` с собственным паролем. Назначьте эту роль владельцем базы. Выполните в PowerShell из папки проекта.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Откройте `.env` в корне проекта. Заполните `DATABASE_URL` с адресом базы и паролем роли. Если пароль содержит спецсимволы URL, закодируйте их, например `@` → `%40`. Примените миграции.

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Для демонстрации на пустой базе задайте в `.env` общий учебный пароль `DEMO_PASSWORD` длиной от 8 символов и выполните загрузчик.

```powershell
.\.venv\Scripts\python.exe -m app.main seed
```

Переменные, заданные в текущем окружении, имеют приоритет над `.env`. В Git хранится шаблон `.env.example`. Локальный `.env` с паролями и папка `.venv` исключены через `.gitignore`.

Запустите сервер.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- [Swagger UI](http://127.0.0.1:8000/docs)
- [OpenAPI JSON](http://127.0.0.1:8000/openapi.json)
- [Проверка соединения с базой](http://127.0.0.1:8000/api/health)

В Swagger вызовите `POST /api/login`, возьмите `data.token` из ответа и вставьте его в поле **Authorize**.

| Логин | Роль |
| --- | --- |
| `tech` | Технолог, готовит нормативы и запускает партии. |
| `operator` | Оператор, выполняет шаги и записывает параметры. |
| `lab` | Лаборант, регистрирует испытания и принимает решения. |
| `master` | Мастер смены, просматривает партии, нормативы, контроль и отчёты. |
| `admin` | Администратор, управляет справочниками и аккаунтами. |

## Структура

```text
app/
  main.py              Бэкенд FastAPI, модели, бизнес-логика и команды запуска
migrations/
  env.py               Конфигурация Alembic
  versions/            Создание схемы и установка правил
  sql/                 SQL установки и отката триггеров
docs/
  diagrams/            Редактируемые диаграммы draw.io
```

## API

| Задача | Методы |
| --- | --- |
| Сеанс | `POST /api/login`, `GET /api/me`, `POST /api/password`, `POST /api/logout` |
| Справочники | `/api/products`, `/api/materials`, `/api/raw_lots`, `/api/equipment`, `/api/equipment_programs`, `/api/departments`, `/api/users`, `/api/roles`, `/api/lookups` |
| Нормативы | `/api/recipes`, `/api/tech_cards`, действия `/{id}/approve` и `/{id}/archive` |
| Заказы и партии | `/api/orders`, `/api/batches`, запуск, комплектация, выполнение шагов |
| Лаборатория | `/api/lab/queue/{kind}`, `/api/lab/tests`, `/api/lab/protocols` |
| Прослеживаемость | `GET /api/raw_lots/{id}/batches`, `GET /api/batches/{id}` |
| Мониторинг | `/api/telemetry`, `/api/incidents`, `/api/events`, `/api/notifications`, `/api/reports/{name}` |

Методы списков принимают `page` и `page_size`. Ответ содержит `success`, `data`, `error` и `meta`. Ошибка возвращается с соответствующим HTTP-статусом и сообщением в `error.message`. Поле `meta` содержит номер страницы, её размер и общее количество записей.

## Демонстрационные сценарии

1. **ПР-26041** прошла операции и итоговый контроль. В карточке доступны сырьё, версии нормативов, параметры и решение о допуске.
2. **ПР-26042** ожидает итогового контроля. В карточке и отчёте `/api/reports/deviations` видны два отклонения.
3. **ПР-26044** находится на обжиге. В базе есть телеметрия по зонам печи и открытый инцидент. В архиве также есть промежуточные испытания массы и глазури.
4. **ПР-26046** заблокирована лабораторией. Причина доступна в протоколе и в отчёте блокировок.

## Миграции

Ревизия `0001` создаёт таблицы, ключи и индексы. Ревизия `0002` устанавливает триггеры PostgreSQL. Для проверки согласованности моделей со схемой используйте `python -m alembic check`. Откат `python -m alembic downgrade base` удаляет таблицы и их содержимое, поэтому цикл отката проверяется на отдельной учебной базе.

[ERD в нотации Crow’s Foot](docs/diagrams/ceramika-erd.drawio) · [Диаграмма прецедентов](docs/diagrams/ceramika-use-cases.drawio)
