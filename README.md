# Промвентиляция — сайт с BIM-генератором

Сайт компании «Промвентиляция»: статические страницы + Node.js/Express-бэкенд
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

`/api/bim/parse-prompt` строит системный промпт из `BIM_TYPE_PARAMS` (13 типов
палитры) и нормализует ответ (`normalizeBimParsed`): `type` — только из палитры,
`params` — только числовые ключи этого типа, `h1` у зонта приводится к `l1`.
`/api/bim/generate` и `/api/bim/preview` проверяют `type` по тому же списку и
пробрасывают текст ошибки валидации генератора как `400 { error }`.
Страница `bim.html` строит поля панели параметров из `BIM_TYPE_CONFIG` в `bim.js`
(ключи, подписи, диапазоны и обязательность совпадают с палитрой; у отводов
длина осевой линии `L = π·R_oc·alpha/180°` показывается только для чтения).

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
{ "type": "elbow_rect", "params": { "A": 400, "B": 200, "R_oc": 400, "alpha": 90 } }
```

## Типы деталей и параметры

Типы деталей и ключи параметров — это ровно палитра калькулятора заказа:
`formula_type` листьев `elementsData` (`server.js`) и поля карточки свойств
`order.js` (`CARD_UI` / `EXTRA_DIM_DEFS`). Все размеры — в **миллиметрах**,
угол `alpha` — в градусах; в IFC-модель размеры пишутся в метрах.
Толщина стенки не передаётся: она фиксирована (0.7 мм, `DEFAULT_WALL_MM`).

Диапазоны (`bim-generator/schemas.py`, `PARAM_RANGES`): `diameter`, `A`, `B`,
`a`, `b`, `c`, `d`, `d2`, `D2` — 50–2000; `d1` — 50–4000; `length` — 100–6000;
`R_oc`, `L`, `L1`, `L2` — 50–6000; `l1` — 0–6000; `h1` — 0–3000; `P` — 0–500; `alpha` — 1–180.
`P` и `l1` могут быть `0` (нет припуска / нет смещения).

| Тип (`type`) | Деталь | Обязательные | Дополнительные | Геометрия |
|---|---|---|---|---|
| `cylinder` | Воздуховод круглый | `diameter`, `length` | — | Цилиндр вдоль X |
| `rect` | Воздуховод прямоугольный | `length`, `A`, `B` | — | Короб: A — по Y, B — по Z |
| `elbow_exact` | Отвод круглый | `diameter` | `length`*, `R_oc` (= D), `alpha` (90°) | Секторный отвод, `L = π·R_oc·alpha/180°` |
| `elbow_rect` | Отвод прямоугольный | `A`, `B` | `length`*, `R_oc` (= A), `alpha` (90°) | Прямоугольный отвод, гиб по стороне A |
| `adapter_rect` | Переход с круглого на прямоугольный | `diameter`, `length` | `A`, `B` | Круг (x=0) → прямоугольник (x=L) |
| `adapter_round` | Переход круглый | `diameter`, `length` | `D2` | Усечённый конус D → D2 (без D2 — труба) |
| `tee` | Тройник круглый | `diameter`, `length` | `d`, `L1` (= L/2) | Ствол по X, ответвление вверх |
| `tee_rect` | Тройник прямоугольный | `A`, `B`, `L1`, `L2` | `a` (= A), `b` (= B) | Ствол L1, ответвление L2 вверх |
| `cross` | Крестовина круглая | `diameter`, `length` | `d`, `d2`, `L1`, `L2` | Ствол по X, два патрубка |
| `cross_rect` | Крестовина прямоугольная | `A`, `B`, `L`, `L1`, `L2` | `a`, `b`, `c`, `d` | Ствол L, патрубки L1 и L2 |
| `duck` | Утка круглая | `diameter`, `length` | `l1` (смещение), `P` (0) | Смещённая вставка, `L_оси = √(L² + l1²)` |
| `cap` | Заглушка круглая | `diameter` | `P` (глубина, 50) | Стакан с дном |
| `hood` | Зонт вытяжной | `diameter`, `length` | `d1` (= 2·D), `l1`/`h1` (конус) | Труба + конический зонт |

`*` У отводов `length` — расчётная осевая длина из карточки калькулятора
(`L = π·R_oc·alpha/180°`); ключ принимается в запросе, но геометрия строится по
`R_oc` и `alpha` (в панели `bim.html` поле L только для чтения).

Ключ `h1` (высота конуса зонта в старых записях калькулятора) принимается как
алиас `l1`: `schemas.py` допускает оба ключа у `hood`, а `server.js`
(`normalizeBimParsed`) переводит `h1` → `l1`. Значения по умолчанию совпадают с
панелью на `bim.html`: Ø315, 400×200, L 1500 мм, отвод 90°, ствол 1000,
патрубок 500, глубина заглушки 50 мм.

Неизвестный тип, ключи старого API (`width`, `height`, `thickness`, `material`,
`diameter2`), ключ «чужого» типа (например `diameter` у `rect`) или значение
вне диапазона → `422` от генератора; прокси `server.js` отдаёт это как
`400 { error }` с текстом причины.

## Структура генератора

```
bim-generator/
├── main.py              # FastAPI: /generate, /generate-glb, /health
├── schemas.py           # Pydantic-валидация: типы, ключи, диапазоны, обязательные
├── ifc_core.py          # IFC4: проект/здание/этаж, IfcFacetedBrep, наборы свойств
├── requirements.txt
├── Dockerfile
└── elements/
    ├── __init__.py
    ├── geometry.py      # Каркас сетки: сечения, протяжка по пути, булевы операции
    ├── ducts.py         # Воздуховоды: cylinder, rect
    └── fittings.py      # Отводы, переходы, тройники, крестовины, утка, заглушка, зонт
```

Каждая деталь строится как замкнутая (watertight) оболочка с согласованным
обходом граней и пишется в IFC как `IfcFacetedBrep`. Круглые воздуховоды —
`IfcDuctSegment`, остальные типы — `IfcDuctFitting`. Наборы свойств:

* `Pset_DuctSegmentCommon` — `NominalDiameter` (или сторона A), `Length` (мм);
* `Pset_PromVent_Product` — изготовитель, артикул, `ElementType` (тип палитры),
  материал, толщина 0.7 мм, ГОСТ, сайт;
* `Pset_PromVent_Params` — все переданные ключи палитры в мм/градусах (для
  сверки с калькулятором).

Отводы, переходы и утка строятся протяжкой кольцевого сечения (без булевых
операций), тройники, крестовины, заглушка и зонт — объединением/вычитанием
замкнутых тел (движок `manifold`). Детали лежат вдоль оси X.

## BIM-библиотека для ArchiCAD

На странице `bim.html` есть блок «BIM-библиотека» со ссылкой на `bim-library.zip`
(статический файл в корне проекта, раздаётся Express). В архиве 26 объектов `.gsm`:
трубы, отводы, тройники, крестовины, переходы, заглушки и узлы из ПВХ/НПВХ, ПНД, ППРС и стали.

## Быстрая проверка (smoke test)

```bash
# 1. Проверка Python-генератора
curl http://localhost:5000/health
curl -X POST http://localhost:5000/generate -H "Content-Type: application/json" \
  -d "{\"type\":\"cylinder\",\"params\":{\"diameter\":315,\"length\":1500}}" -o test.ifc

# 2. Проверка прокси через Node.js
curl -X POST http://localhost:3000/api/bim/generate -H "Content-Type: application/json" \
  -d "{\"type\":\"rect\",\"params\":{\"length\":1500,\"A\":400,\"B\":200}}" -o test2.ifc
curl -X POST http://localhost:3000/api/bim/preview -H "Content-Type: application/json" \
  -d "{\"type\":\"tee\",\"params\":{\"diameter\":315,\"length\":1000,\"d\":200,\"L1\":500}}" -o test.glb

# 3. Разбор промпта (ответ нормализован под ключи палитры)
curl -X POST http://localhost:3000/api/bim/parse-prompt -H "Content-Type: application/json" \
  -d "{\"prompt\":\"Отвод прямоугольный 400 на 200, радиус 400, угол 90\"}"
# → {"type":"elbow_rect","params":{"A":400,"B":200,"R_oc":400,"alpha":90},"message":"...","clarifications":[]}

# 4. Калькулятор площадей: площадь и строка «Параметры»
curl -X POST http://localhost:3000/api/calculate -H "Content-Type: application/json" \
  -d "{\"element_id\":2,\"diameter\":200,\"length\":1000}"
# → {"area":0.6283185307179586,"params_text":"D=200, L=1000"}

# 5. Библиотека отдаётся как статика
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
* Отдельного модуля `elements/adapters.py` нет: переходы, заглушка и зонт
  реализованы в `elements/fittings.py` (`generate_adapter_rect`,
  `generate_adapter_round`, `generate_cap`, `generate_hood`).
* У `hood` высота конуса в палитре может приходить как `l1` (карточка свойств) или
  `h1` (старые записи); генератор принимает оба ключа, `Pset_PromVent_Params`
  сохраняет тот, что пришёл в запросе.
* Запросы к GigaChat идут с `rejectUnauthorized: false` (сертификат Sber) — осознанное решение.
* Страница `/bim.html` обращается к `/api/bim/*`, поэтому открывать её нужно через Node.js-сервер,
  а не как локальный файл.
