# Backend WareTrack

Серверная часть учебного проекта команды LogiStack. Реализована на Python и Django,
данные хранятся в PostgreSQL.

Сейчас готов первый срез: каркас проекта, справочник единиц измерения, складская
структура, номенклатура со штрихкодами и read-only API `/api/v1/`. Запись через
API, пользовательские роли, документы и остатки пока не реализованы.

## Структура

```text
backend/
├── manage.py
├── requirements.txt
├── .env.example
├── README.md
├── weartrack/                  # настройки проекта
│   ├── settings.py
│   ├── urls.py                 # admin, /health/, /api/v1/
│   ├── views.py                # GET /health/
│   ├── tests.py
│   ├── asgi.py
│   └── wsgi.py
├── catalog/                    # справочники и номенклатура
│   ├── models.py
│   ├── api.py                  # сериализаторы и read-only viewsets
│   ├── admin.py
│   ├── tests.py
│   ├── test_api.py
│   ├── migrations/
│   └── management/commands/seed_demo.py
└── warehouse/                  # склад, зоны и адресные ячейки
    ├── models.py
    ├── api.py
    ├── admin.py
    ├── tests.py
    ├── test_api.py
    └── migrations/
```

## Модели

| Модель | Приложение | Поля | Ограничения и связи |
| --- | --- | --- | --- |
| `Unit` | `catalog` | `code`, `name` | `code` уникален |
| `Product` | `catalog` | `name`, `sku`, `unit`, `description` | `sku` уникален; `unit` — внешний ключ на `Unit` с защитой от удаления (`PROTECT`) |
| `Barcode` | `catalog` | `product`, `code` | `code` уникален; у товара может быть несколько штрихкодов; удаляются вместе с товаром |
| `Warehouse` | `warehouse` | `code`, `name` | `code` уникален |
| `StorageZone` | `warehouse` | `warehouse`, `code`, `name` | код зоны уникален внутри склада; зоны удаляются вместе со складом |
| `StorageCell` | `warehouse` | `zone`, `code` | код ячейки уникален внутри зоны; ячейки удаляются вместе с зоной |

Иерархия хранения: **склад → зона хранения → адресная ячейка**.

## API

Базовый адрес: `http://127.0.0.1:8000/api/v1/`. API версии v1 пока только для
чтения: доступны `GET`, `HEAD` и `OPTIONS`, а `POST`, `PUT`, `PATCH` и `DELETE`
возвращают `405 Method Not Allowed`. Аутентификация для чтения не требуется.
Для API-клиентов ответы в JSON (UTF-8), без пагинации. При открытии адреса в
браузере DRF показывает browsable API (HTML), а при `Accept: application/json`
возвращает JSON.

| Метод | URL | Что возвращает |
| --- | --- | --- |
| `GET` | `/api/v1/` | ссылки на коллекции API |
| `GET` | `/api/v1/units/` | единицы измерения: `id`, `code`, `name` |
| `GET` | `/api/v1/products/` | номенклатуру: `id`, `name`, `sku`, `unit`, `description`, `barcodes` |
| `GET` | `/api/v1/warehouses/` | склады: `id`, `code`, `name`, `zones` |

Вложенные объекты:

- `product.unit` — `{ "id", "code", "name" }`;
- `product.barcodes` — список `{ "id", "code" }`;
- `warehouse.zones` — список `{ "id", "code", "name", "cells" }`;
- `zone.cells` — список `{ "id", "code" }`.

Например, один товар из `GET /api/v1/products/`:

```json
{
  "id": 1,
  "name": "Кофе в зёрнах Arabica (весовой)",
  "sku": "COF-ARABICA",
  "unit": {"id": 1, "code": "кг", "name": "Килограмм"},
  "description": "Обжаренные кофейные зёрна, продажа на развес.",
  "barcodes": [
    {"id": 1, "code": "4600000000015"},
    {"id": 2, "code": "4600000000046"}
  ]
}
```

Для каждой коллекции доступен и один объект по `id`:
`/api/v1/products/{id}/`, `/api/v1/warehouses/{id}/`, `/api/v1/units/{id}/`.

## Требования

- Python 3.10 или новее (проверено на 3.10.6).
- PostgreSQL 17 (проверено на 17.12).
- Node.js для backend не нужен.
- Python-зависимости закреплены в `requirements.txt`: Django 5.2.15,
  Django REST Framework 3.18.3, psycopg 3.3.10, python-dotenv 1.2.4.

## Настройка окружения

Все команды ниже выполняются в PowerShell из корня репозитория, если не указано иное.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Copy-Item backend\.env.example backend\.env
```

Затем заполните `backend/.env`. Файл добавлен в `.gitignore` и не должен попадать
в репозиторий. В `.env.example` перечислены переменные:

| Переменная | Назначение |
| --- | --- |
| `DJANGO_SECRET_KEY` | секретный ключ Django, обязателен |
| `DJANGO_DEBUG` | `true` или `false`; по умолчанию `false` |
| `DJANGO_ALLOWED_HOSTS` | разрешённые хосты через запятую |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | параметры подключения к PostgreSQL |
| `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_EMAIL`, `DJANGO_SUPERUSER_PASSWORD` | данные для первоначального создания локального администратора |
| `POSTGRES_SUPERUSER`, `POSTGRES_SUPERUSER_PASSWORD` | локальный суперпользователь PostgreSQL для обслуживания БД; приложением не используется |

### PostgreSQL

На текущей машине PostgreSQL 17.12 уже установлен как служба Windows
`postgresql-x64-17` (запускается автоматически) и слушает только `localhost:5432`.
Созданы база `weartrack` и роль `weartrack` с правом `CREATEDB` (оно нужно для
запуска тестов). Локальные пароли находятся только в `backend/.env`; в Git они не
попадают.

Для другого окружения создайте роль и базу от имени суперпользователя PostgreSQL:

```sql
CREATE ROLE weartrack LOGIN CREATEDB PASSWORD 'ваш-пароль';
CREATE DATABASE weartrack OWNER weartrack ENCODING 'UTF8';
```

## Запуск

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py migrate
..\.venv\Scripts\python.exe manage.py seed_demo
..\.venv\Scripts\python.exe manage.py createsuperuser
..\.venv\Scripts\python.exe manage.py runserver
```

После запуска:

- <http://127.0.0.1:8000/> перенаправляет во встроенную админку;
- <http://127.0.0.1:8000/admin/> — админка Django со справочниками и номенклатурой;
- <http://127.0.0.1:8000/health/> — проверка приложения и соединения с БД:
  `{"status": "ok", "service": "weartrack", "database": "ok"}`.
- <http://127.0.0.1:8000/api/v1/> — корень read-only API;
- <http://127.0.0.1:8000/api/v1/units/>,
  <http://127.0.0.1:8000/api/v1/products/>,
  <http://127.0.0.1:8000/api/v1/warehouses/> — данные для frontend.

В текущей рабочей копии база уже настроена, миграции применены, демо-данные
загружены, а локальный суперпользователь `admin` создан. Его пароль хранится
в `backend/.env` в переменной `DJANGO_SUPERUSER_PASSWORD`.

## Тесты

Запускать из каталога `backend`, иначе Django не найдёт тесты:

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py test
```

Сейчас 34 теста: уникальность и допустимые комбинации кодов, каскадное удаление,
защита единицы измерения от удаления, несколько штрихкодов у товара,
идемпотентность демо-данных, `/health/`, перенаправление с корня, открытие страниц
моделей в админке, а также форматы и вложенность ответов `/api/v1/`, выбор
JSON/HTML по `Accept`, `HEAD`/`OPTIONS` и запрет изменений через API. Для тестов
Django создаёт отдельную базу `test_weartrack`.

## Демо-данные

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py seed_demo
```

Команда идемпотентна: повторный запуск обновляет те же записи, а не создаёт дубли.
Она добавляет:

- единицы измерения: `кг`, `л`, `шт`;
- склады `WH-01` «Основной склад» и `WH-02` «Резервный склад»;
- 3 зоны хранения и 8 адресных ячеек;
- 5 позиций номенклатуры и 6 штрихкодов, в том числе товар с двумя штрихкодами.

Существующие данные, не входящие в демонстрационный набор, команда не удаляет.

## Ограничения текущего этапа

- API пока только для чтения справочников и номенклатуры; создание, изменение и
  удаление данных через API не реализованы.
- Frontend пока использует демонстрационные данные в браузере и не подключён к
  API.
- Пользовательские роли не реализованы. Читать справочники и номенклатуру можно
  без аутентификации через API, а изменять данные пока можно только через
  стандартную админку Django и суперпользователя.
- Документы прихода, расхода, перемещения и инвентаризации, остатки, отчётность
  и прослеживаемость товара ещё не реализованы.
- Используется PostgreSQL; SQLite-конфигурация не предусмотрена.
