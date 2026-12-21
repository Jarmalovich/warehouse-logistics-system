# Backend WareTrack

Серверная часть учебного проекта команды LogiStack: Python, Django, Django REST
Framework и PostgreSQL. Реализован рабочий MVP складского учёта: справочники,
номенклатура, адресное хранение, документы прихода, расхода, перемещения и
инвентаризации, остатки и журнал движений товаров.

## Структура

```text
backend/
├── manage.py
├── requirements.txt
├── .env.example
├── README.md
├── weartrack/                  # настройки проекта
│   ├── settings.py
│   ├── urls.py                 # frontend, admin, /health/, /api/v1/
│   ├── views.py                # /health/ и отдача frontend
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
├── warehouse/                  # склад, зоны и адресные ячейки
│   ├── models.py
│   ├── api.py
│   ├── admin.py
│   ├── tests.py
│   ├── test_api.py
│   └── migrations/
└── stock/                      # документы, остатки, движения
    ├── models.py
    ├── services.py             # проведение и отмена проведения
    ├── api.py
    ├── admin.py
    ├── tests.py
    ├── test_api.py
    └── migrations/
```

## Модели

### Справочники и склад

| Модель | Приложение | Поля | Ограничения и связи |
| --- | --- | --- | --- |
| `Unit` | `catalog` | `code`, `name` | `code` уникален |
| `Product` | `catalog` | `name`, `sku`, `unit`, `description` | `sku` уникален; `unit` защищена от удаления (`PROTECT`) |
| `Barcode` | `catalog` | `product`, `code` | `code` уникален; у товара может быть несколько штрихкодов; удаляются вместе с товаром |
| `Counterparty` | `catalog` | `code`, `name`, `kind` | `code` уникален; тип: поставщик, получатель или оба |
| `Warehouse` | `warehouse` | `code`, `name` | `code` уникален |
| `StorageZone` | `warehouse` | `warehouse`, `code`, `name` | код зоны уникален внутри склада; зоны удаляются вместе со складом |
| `StorageCell` | `warehouse` | `zone`, `code` | код ячейки уникален внутри зоны; ячейки удаляются вместе с зоной |

Иерархия хранения: **склад → зона хранения → адресная ячейка**.

### Документы и остатки

| Модель | Назначение | Основные поля |
| --- | --- | --- |
| `StockDocument` | шапка складского документа | `number`, `doc_type`, `status`, `document_date`, `warehouse`, `destination_warehouse`, `counterparty`, `note`, `posted_at`, `created_at`, `updated_at` |
| `StockDocumentLine` | строка документа | `document`, `product`, `quantity`, `from_cell`, `to_cell`, `cell`, `expected_quantity` |
| `StockBalance` | текущий остаток товара в ячейке | `product`, `cell`, `quantity`, `updated_at`; пара «товар–ячейка» уникальна, количество не может быть отрицательным |
| `StockMovement` | запись журнала движений | `document`, `line`, `product`, `cell`, `quantity_delta`, `created_at`; нулевые движения не сохраняются |

Типы документов: `receipt` (приход), `issue` (расход), `transfer` (перемещение),
`inventory` (инвентаризация). Статусы: `draft` (черновик) и `posted` (проведён).
Номер документа формируется автоматически: `ПРИХ-000001`, `ОТГР-000002`,
`ПЕРМ-000003`, `ИНВ-000004` (число — идентификатор записи).

Какие ячейки используются в строках:

- приход — только `to_cell` (куда разместить товар);
- расход — только `from_cell` (откуда списать товар);
- перемещение — `from_cell` и `to_cell`, ячейки должны различаться;
- инвентаризация — только `cell` (где пересчитывали), `quantity` — фактическое
  количество; при проведении сохраняется `expected_quantity` (учётный остаток), а
  `discrepancy` вычисляется в API как `quantity - expected_quantity`.

### Проведение документа

Логика находится в `stock/services.py`, выполняется в транзакции с блокировкой
строк документа, ячеек и остатков (`select_for_update`).

- **Приход** увеличивает остаток в `to_cell` и пишет движение с положительной
  дельтой.
- **Расход** проверяет наличие товара в `from_cell` и уменьшает остаток; при
  нехватке возвращается ошибка, документ остаётся черновиком.
- **Перемещение** списывает товар из `from_cell` и приходует в `to_cell`, создавая
  два движения.
- **Инвентаризация** сравнивает фактическое количество с текущим остатком:
  недостача списывается, излишек приходуется, учётный остаток сохраняется в
  `expected_quantity`, а расхождение вычисляется как `quantity - expected_quantity`.
  Если расхождения нет, движение не создаётся.
- **Отмена проведения** возвращает остатки к состоянию до документа и удаляет его
  движения. Если после отмены остаток стал бы отрицательным, операция
  отклоняется. Отменить документ нельзя, если по тем же товарам и ячейкам уже
  существуют более поздние движения — сначала нужно отменить последующие операции.
- Повторное проведение уже проведённого документа запрещено; отменить можно
  только проведённый документ.

## API

Базовый адрес: `http://127.0.0.1:8000/api/v1/`. Аутентификация в текущем
демо-режиме не требуется. Для API-клиентов ответы в JSON (UTF-8), без пагинации;
при открытии адреса в браузере DRF показывает browsable API (HTML).

### Чтение справочников и номенклатуры

| Метод | URL | Данные |
| --- | --- | --- |
| `GET` | `/api/v1/units/` | единицы: `id`, `code`, `name` |
| `GET` | `/api/v1/products/` | номенклатура: `id`, `name`, `sku`, `unit`, `description`, `barcodes` |
| `GET` | `/api/v1/counterparties/` | контрагенты: `id`, `code`, `name`, `kind`, `kind_display` |
| `GET` | `/api/v1/warehouses/` | склады с вложенными `zones[].cells[]` |
| `GET` | `/api/v1/` | ссылки на коллекции API |

`unit` — объект `{id, code, name}`, `barcodes` — список `{id, code}`.
`zones` — список `{id, code, name, cells}`, `cells` — список `{id, code}`.
Для каждой коллекции доступен просмотр одного объекта: `/api/v1/products/{id}/`,
`/api/v1/warehouses/{id}/` и т. д. Эти справочники через API только читаются
(изменение — во встроенной админке Django).

### Документы

| Метод | URL | Назначение |
| --- | --- | --- |
| `GET` | `/api/v1/documents/` | список документов с вложенными строками; фильтры `?doc_type=receipt&status=posted` |
| `POST` | `/api/v1/documents/` | создать черновик с строками; ответ `201` |
| `GET` | `/api/v1/documents/{id}/` | документ со строками |
| `POST` | `/api/v1/documents/{id}/post/` | провести черновик; ответ `200` или `400` |
| `POST` | `/api/v1/documents/{id}/unpost/` | отменить проведение; ответ `200` или `400` |
| `DELETE` | `/api/v1/documents/{id}/` | удалить черновик; ответ `204` (проведённый удалить нельзя — `400`) |

Пример создания прихода:

```json
{
  "doc_type": "receipt",
  "warehouse": 1,
  "counterparty": 1,
  "note": "Поступление от поставщика",
  "lines": [
    {"product": 1, "quantity": "10.000", "to_cell": 1}
  ]
}
```

Для строки расхода укажите `from_cell`, для перемещения — `from_cell` и `to_cell`
(в шапке также обязателен `destination_warehouse`), для инвентаризации — `cell` и
фактическое количество. `document_date` можно не передавать — по умолчанию
используется текущее время. В ответе строка содержит вложенные `product`,
`from_cell`, `to_cell`, `cell`, а также `expected_quantity` и `discrepancy` для
инвентаризации. `quantity`, `quantity_delta`, `expected_quantity`, `discrepancy`
сериализуются как десятичные строки. Ошибки валидации приходят с ключами полей,
ошибки проведения — в `detail`, например при нехватке товара.

Черновик нельзя изменять через `PUT`/`PATCH` API (метод вернёт `405`); его можно
удалить и создать заново. В админке Django документы и строки доступны только для
просмотра — создание, проведение и удаление выполняются через API или интерфейс.
Проведённый документ сначала нужно отменить.

### Остатки и движения

| Метод | URL | Данные и фильтры |
| --- | --- | --- |
| `GET` | `/api/v1/balances/` | остатки: `id`, `product`, `cell` (с `zone` и `warehouse`), `quantity`, `updated_at`. Фильтры: `warehouse`, `zone`, `cell`, `product`, `in_stock=true` |
| `GET` | `/api/v1/movements/` | журнал движений: `id`, `document`, `line`, `product`, `cell`, `quantity_delta`, `created_at`. Фильтры: `warehouse`, `zone`, `cell`, `product`, `document` |

Эти два ресурса только для чтения. Журнал движений позволяет проследить путь
товара: каждая запись содержит документ, товар, ячейку и знаковое изменение
количества. Для просмотра истории товара достаточно запроса
`/api/v1/movements/?product={id}`.

## Требования

- Python 3.10 или новее (проверено на 3.10.6).
- PostgreSQL 17 (проверено на 17.12).
- Node.js для backend не нужен.
- Python-зависимости закреплены в `requirements.txt`: Django 5.2.15,
  Django REST Framework 3.18.3, psycopg 3.3.10, python-dotenv 1.2.4,
  gunicorn 27.0.1, whitenoise 6.12.0, dj-database-url 3.1.2, waitress 3.0.2.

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
| `CSRF_TRUSTED_ORIGINS` | доверенные HTTPS-origin'ы для POST-запросов (на Render — `https://*.onrender.com`) |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | параметры подключения к PostgreSQL |
| `DATABASE_URL` | необязательная строка подключения к PostgreSQL; если задана, заменяет `DB_*` (используется на Render) |
| `DB_CONN_MAX_AGE` | время жизни постоянного соединения с БД в секундах, по умолчанию `0` |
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
..\.venv\Scripts\python.exe manage.py createsuperuser --noinput --username admin --email admin@example.com
..\.venv\Scripts\python.exe manage.py runserver
```

Команда `createsuperuser` нужна один раз, если администратора ещё нет; пароль
берётся из `DJANGO_SUPERUSER_PASSWORD` в `backend/.env`.

После запуска:

- <http://127.0.0.1:8000/> — веб-интерфейс WareTrack (отдаётся Django из `frontend/`);
- <http://127.0.0.1:8000/admin/> — админка Django;
- <http://127.0.0.1:8000/health/> — проверка приложения и соединения с БД:
  `{"status": "ok", "service": "weartrack", "database": "ok"}`;
- <http://127.0.0.1:8000/api/v1/> — корень API.

В текущей рабочей копии база уже настроена, миграции применены, демо-данные
загружены, а локальный суперпользователь `admin` создан. Его пароль хранится
в `backend/.env` в переменной `DJANGO_SUPERUSER_PASSWORD`. Frontend и API
обслуживаются с одного адреса, поэтому CORS не нужен; при изменении данных
интерфейс передаёт CSRF-токен.

## Тесты

Запускать из каталога `backend`, иначе Django не найдёт тесты:

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py test
```

Сейчас 70 тестов: модели и ограничения целостности, админка, `/health/`, отдача
frontend, контракты API и запрет записи в справочники, проведение и отмена
проведения всех четырёх типов документов, нехватка товара и откат транзакции,
инвентаризационные расхождения, запрет отмены при более поздних движениях,
переполнение остатка, невалидные фильтры, идемпотентность демо-данных. Для тестов
Django создаёт отдельную базу `test_weartrack`.

## Деплой

На хостинге Render проект разворачивается из `render.yaml` в корне репозитория:

Команда сборки — `bash backend/build.sh` (установка зависимостей и
`collectstatic`), запуск — `bash backend/start.sh` (миграции, `seed_demo`,
`ensure_admin` и gunicorn). Настройки читают `DATABASE_URL` и
`CSRF_TRUSTED_ORIGINS` из окружения; локальный `.env` на Render не нужен.
Пошаговая инструкция — в корневом [`README.md`](../README.md).

## Демо-данные

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py seed_demo
```

Команда идемпотентна: повторный запуск находит созданные документы по номерам и не
создаёт дубли. Она добавляет:

- единицы измерения: `кг`, `л`, `шт`;
- склады `WH-01` «Основной склад» и `WH-02` «Резервный склад»;
- 3 зоны хранения, 8 адресных ячеек;
- 5 позиций номенклатуры и 6 штрихкодов;
- 5 контрагентов;
- 6 документов: 5 проведённых (приходы, перемещение, расход, инвентаризация) и
  1 черновик расхода; всего 13 движений товаров;
- 8 остатков товаров в ячейках.

## Ограничения MVP

- Ролевая модель и аутентификация API не включены: API работает в открытом
  демо-режиме, поэтому любой посетитель может читать и изменять учебные данные.
  Это допустимо для демонстрации, но не для реальных складских данных.
- Справочники и номенклатура через API только читаются; для изменения используйте
  админку Django. Документы в админке доступны только для просмотра. Черновики
  документов через API нельзя редактировать (только создать, провести, отменить
  проведение или удалить).
- Пагинация не настроена: список документов, остатков и движений возвращается
  целиком.
- Используется PostgreSQL; SQLite-конфигурация не предусмотрена.
