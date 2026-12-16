# ПромВентиляция — сайт с BIM-генератором

Сайт компании «ПромВентиляция»: статические страницы + Node.js/Express-бэкенд
(заявки, ИИ-чат GigaChat, калькулятор заказа, прокси BIM-генератора) + Python/FastAPI-микросервис,
который строит 3D-детали воздуховодов в IFC4 (для ArchiCAD/Revit) и GLB (превью в браузере).

## Состав проекта

| Путь | Назначение |
|------|------------|
| `index.html`, `consent.html`, `privacy.html` | Страницы сайта |
| `order.html`, `order.js` | Калькулятор и спецификация заказа (палитра, чертежи, площадь) |
| `img/parts/*.svg`, `img/parts/icons.js` | Чертежи деталей и иконки палитры (перенесены из `vent-calc`) |
| `bim.html`, `bim.js` | BIM-моделлер (промпт → параметры → IFC/GLB) |
| `script.js`, `style.css` | Общие скрипты (тема, уведомления, чат, лайтбокс) и стили |
| `bim-library.zip` | BIM-библиотека: 26 объектов `.gsm` для ArchiCAD |
| `models/*.glb` | Старые GLB-превью (калькулятором больше не используются — превью теперь SVG) |
| `server.js` | Node.js/Express-бэкенд |
| `bim-generator/` | Python-микросервис генерации геометрии (FastAPI + ifcopenshell) |
| `schema.sql` | Таблица `bim_generations` (журнал генераций, задел под PostgreSQL) |
| `docker-compose.yml`, `nginx.conf` | Оркестрация и реверс-прокси для продакшена |
| `Dockerfile`, `.dockerignore` | Образ Node.js-приложения (статика + API) |
| `.env.example` | Шаблон переменных окружения |

## Требования

* Node.js 18+ (проверено на 20.x)
* Python 3.13 и готовое окружение `bim-generator/venv` (`fastapi`, `uvicorn`, `ifcopenshell`, `trimesh`, `numpy`)
* Опционально: Docker + Docker Compose

## Быстрый старт (локально)

### 1. Переменные окружения

Скопируйте `.env.example` в `.env` и заполните значения:

| Переменная | Описание |
|------------|----------|
| `GIGACHAT_AUTH_KEY` | Ключ авторизации GigaChat API (OAuth, base64 из личного кабинета Sber) |
| `BIM_GENERATOR_URL` | Адрес Python-микросервиса, по умолчанию `http://localhost:5000` |
| `PORT` | Порт Node.js-сервера, по умолчанию `3000` |

Файл `.env` в git не попадает (см. `.gitignore`). Реальные ключи в репозиторий не коммитим.

### 2. Python-микросервис BIM-генерации

```bash
cd bim-generator
source venv/Scripts/activate     # Windows (Git Bash); PowerShell: venv\Scripts\Activate.ps1
pip install -r requirements.txt  # при первой установке
uvicorn main:app --port 5000
```

Проверка: `curl http://localhost:5000/health` → `{"status":"ok"}`.

### 3. Сайт (Node.js)

```bash
npm install
node server.js
```

Открыть: <http://localhost:3000> (калькулятор — `/order.html`, BIM-моделлер — `/bim.html`).

## API

### Node.js (`server.js`)

| Метод | Путь | Описание |
|-------|------|----------|
| `POST` | `/api/chat` | Чат-консультант GigaChat |
| `GET` | `/api/elements` | Каталог элементов для калькулятора (у листьев — поле `inputs`) |
| `POST` | `/api/calculate` | Площадь (м²) и строка «Параметры» позиции |
| `POST` | `/api/export-order` | Выгрузка коммерческого предложения в `.xlsx` (4 колонки: Наименование, Параметры, Кол-во, Площадь) |
| `POST` | `/api/lead` | Приём заявки с формы (проверяет согласие на обработку ПД) |
| `POST` | `/api/bim/parse-prompt` | Разбор промпта в параметры детали (GigaChat, лимит 10 запросов/мин) |
| `POST` | `/api/bim/generate` | Прокси → `POST /generate` генератора (IFC) |
| `POST` | `/api/bim/preview` | Прокси → `POST /generate-glb` генератора (GLB) |

### Калькулятор заказа (`order.html` + `order.js`)

Калькулятор площадей перенесён из проекта `vent-calc`: те же формулы развёртки,
справочник деталей, наборы полей и строка «Параметры». Цен, себестоимости и
трудозатрат в КП сайта нет — только площадь (м²). Превью детали — статические
SVG-чертежи `img/parts/<formula_type>.svg` (без `<model-viewer>` и `.glb`).

`GET /api/elements` — массив узлов каталога; у листьев есть поле `inputs`:

```json
{ "diameter": true, "length": true, "autoLength": false,
  "required": [], "uses": ["D", "L"], "known": true }
```

* `diameter` / `length` — показывать ли поля D и L;
* `autoLength` — длина осевой линии считается по геометрии гиба
  (`L = π·R_ос·α/180°`, у `elbow_exact` R = D, у `elbow_rect` R = A, α = 90°);
* `required` — обязательные доп. размеры (помечаются `*` в форме);
* `uses` — переменные, реально участвующие в формуле (фильтр колонки «Параметры»).

`POST /api/calculate` — `{ element_id, diameter, length, extra_params }` → `{ area, params_text }`.
Ошибка ввода (нет D или L, не заполнен обязательный размер) → `400 { error }`,
неизвестный элемент → `404 { error }`.

`POST /api/export-order` — `{ name, items: [{ element_id, diameter, length, extra_params, quantity }] }`
→ `.xlsx`. Площадь сервер пересчитывает сам по тем же формулам; при ошибке в любой
позиции отвечает `400 { error }` и файл не отдаёт. В файле ровно 4 колонки
(Наименование | Параметры | Кол-во | Площадь (м²)), шапка с реквизитами ООО и
строка «Итого, м²:».

### Python-микросервис (`bim-generator/main.py`)

| Метод | Путь | Описание |
|-------|------|----------|
| `POST` | `/generate` | IFC4-файл детали |
| `POST` | `/generate-glb` | GLB-превью детали |
| `GET` | `/health` | Проверка живости |

Тело запроса одинаковое для `/generate` и `/generate-glb`:

```json
{ "type": "round-duct", "params": { "diameter": 315, "length": 1500, "thickness": 0.7 } }
```

## Типы деталей и параметры

Все размеры передаются в **миллиметрах**, в IFC-модель записываются в метрах.
Диапазоны проверяются в `bim-generator/schemas.py`:

`thickness` 0.4–2.0 (по умолчанию 0.7), `diameter` 50–2000, `width`/`height` 50–2000, `length` 100–6000.

| Тип | Обязательные параметры | Дополнительные (необяз.) | Что означает |
|-----|------------------------|--------------------------|--------------|
| `round-duct` | `diameter`, `length` | `thickness`, `material` | Круглый воздуховод вдоль оси X |
| `rect-duct` | `width`, `height`, `length` | `thickness`, `material` | Прямоугольный воздуховод (ширина — Y, высота — Z) |
| `round-elbow` | `diameter`, `length` | `angle` (град., 90) | Отвод: `length` = радиус изгиба по оси |
| `rect-elbow` | `width`, `height`, `length` | `angle` (град., 90) | Прямоугольный отвод, радиус не меньше 1.1·h/2 |
| `round-tee` | `diameter`, `length` | `branch_length` (= length/2) | Тройник: магистраль по X, ответвление вверх |
| `rect-tee` | `width`, `height`, `length` | `branch_length` (= length/2) | Прямоугольный тройник |
| `reducer` | `diameter`, `length` (или `width`/`height`) | `diameter2` (или `width2`/`height2`) | Переход; второй размер по умолчанию 70 % первого |
| `adapter` | `width`, `height`, `length` | `diameter`, `branch_length` | Короб с круглым патрубком сверху |
| `plug` | `diameter`, `length` | `collar_length` (15 мм) | Круглая заглушка с обжимным пояском |

Устаревшие алиасы `elbow` → `round-elbow` и `tee` → `round-tee` поддерживаются
(`schemas.py`, `main.py`). Значения по умолчанию совпадают с формой на `bim.html`: Ø315, 400×200, L 1500 мм.

## Структура генератора

```
bim-generator/
├── main.py              # FastAPI: /generate, /generate-glb, /health
├── schemas.py           # Pydantic-валидация диапазонов
├── ifc_core.py          # IFC4: проект/здание/этаж, IfcFacetedBrep, наборы свойств
├── requirements.txt
├── Dockerfile
└── elements/
    ├── __init__.py
    ├── geometry.py      # Каркас сетки: сечения, протяжка по пути, булевы операции
    ├── ducts.py         # Круглые и прямоугольные воздуховоды
    └── fittings.py      # Отводы, тройники, переходы, адаптеры, заглушки
```

Каждая деталь строится как замкнутая (watertight) оболочка с согласованным обходом граней
и записывается в IFC как `IfcFacetedBrep` с двумя наборами свойств:
`Pset_DuctSegmentCommon` (габариты/диаметр) и `Pset_PromVent_Product` (тип, материал, толщина).
Детали лежат вдоль оси X; толщина стенки в модели — фактическая (мм → м).

## BIM-библиотека для ArchiCAD

На странице `bim.html` есть блок «BIM-библиотека» со ссылкой на `bim-library.zip`
(статический файл в корне проекта, раздаётся Express). В архиве 26 объектов `.gsm`:
трубы, отводы, тройники, крестовины, переходы, заглушки и узлы из ПВХ/НПВХ, ПНД, ППРС и стали.

## Быстрая проверка (smoke test)

```bash
# 1. Проверка Python-генератора
curl http://localhost:5000/health
curl -X POST http://localhost:5000/generate -H "Content-Type: application/json" \
  -d "{\"type\":\"round-duct\",\"params\":{\"diameter\":315,\"length\":1500,\"thickness\":0.7}}" -o test.ifc

# 2. Проверка прокси через Node.js
curl -X POST http://localhost:3000/api/bim/generate -H "Content-Type: application/json" \
  -d "{\"type\":\"rect-duct\",\"params\":{\"width\":400,\"height\":200,\"length\":1500,\"thickness\":0.7}}" -o test2.ifc
curl -X POST http://localhost:3000/api/bim/preview -H "Content-Type: application/json" \
  -d "{\"type\":\"round-tee\",\"params\":{\"diameter\":315,\"length\":600,\"thickness\":0.7}}" -o test.glb

# 3. Калькулятор площадей: площадь и строка «Параметры»
curl -X POST http://localhost:3000/api/calculate -H "Content-Type: application/json" \
  -d "{\"element_id\":2,\"diameter\":200,\"length\":1000}"
# → {"area":0.6283185307179586,"params_text":"D=200, L=1000"}

# 4. Библиотека отдаётся как статика
curl -I http://localhost:3000/bim-library.zip
```

## Docker

```bash
cp .env.example .env          # заполнить GIGACHAT_AUTH_KEY (DB_PASSWORD опционален)
docker compose up -d --build  # сайт будет доступен на http://localhost
```

`docker-compose.yml` поднимает nginx (80/443), Node-приложение, `bim-generator`,
PostgreSQL (с применением `schema.sql`) и Redis. Внутри сети `BIM_GENERATOR_URL=http://bim-generator:5000`.

| Сервис | Образ / сборка | Примечание |
|--------|----------------|------------|
| `nginx` | `nginx:alpine` | Единственная точка входа: `80`/`443` → `app:3000` (`nginx.conf`) |
| `app` | `./Dockerfile` (Node 20 Alpine) | `npm ci --omit=dev`, статика и API на порту 3000; healthcheck по `/api/elements` |
| `bim-generator` | `./bim-generator/Dockerfile` (Python 3.11 slim-bookworm) | `ifcopenshell` ставится готовым manylinux-колесом; healthcheck по `/health`, `app` ждёт `service_healthy` |
| `postgres` | `postgres:15-alpine` | Пароль: `${DB_PASSWORD:-promvent}`, схема применяется из `schema.sql` |
| `redis` | `redis:7-alpine` | Задел под кэш/очереди |

В образы не попадают `node_modules`, `venv`, `.env`, `token.txt` (`.dockerignore` в корне и в `bim-generator/`).

Полезные команды:

```bash
docker compose ps                 # статусы и healthcheck'и
docker compose logs -f app        # логи Node.js (ошибки GigaChat-чата видны здесь)
docker compose logs -f bim-generator
docker compose up -d --build app bim-generator   # пересобрать только изменённые сервисы
docker compose down               # остановить (тома pg_data/redis_data сохраняются)
```

## Известные ограничения

* PostgreSQL пока не подключён в `server.js`: заявки `/api/lead` и факты генераций пишутся
  только в лог консоли. Таблица `bim_generations` в `schema.sql` и переменные `DB_*`
  в `docker-compose.yml` — задел под подключение пакета `pg`.
* Отдельного модуля `elements/adapters.py` нет: адаптеры и заглушки реализованы
  в `elements/fittings.py` (`generate_adapter`, `generate_plug`).
* Запросы к GigaChat идут с `rejectUnauthorized: false` (сертификат Sber) — осознанное решение.
* Страница `/bim.html` обращается к `/api/bim/*`, поэтому открывать её нужно через Node.js-сервер,
  а не как локальный файл.
