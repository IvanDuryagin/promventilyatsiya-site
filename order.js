/*
 * order.js — логика страницы заказа (order.html).
 * Работает в паре с script.js (тема, showNotification) и img/parts/icons.js
 * (PARTS_SVG_ICONS — иконки палитры из vent-calc).
 *
 * Калькулятор перенесён из vent-calc: справочник деталей и наборы полей карточки
 * приходят с /api/elements (inputs: diameter / length / autoLength / required /
 * uses), площадь и строка «Параметры» считаются на сервере (/api/calculate).
 * Цен и себестоимости в КП сайта нет — только площадь (м²).
 *
 * Содержание:
 *   1. Состояние, реестр доп. размеров и подписи полей карточки
 *   2. Кастомный prompt (customPrompt)
 *   3. Чертежи деталей (img/parts/<formula_type>.svg)
 *   4. Информационное модальное окно (showInfoModal)
 *   5. Каталог: загрузка с /api/elements и палитра
 *   6. Панель свойств: чертёж и поля ввода по formula_type
 *   7. Добавление позиции в заказ (POST /api/calculate)
 *   8. Таблица спецификации
 *   9. Выгрузка Excel (POST /api/export-order)
 *   10. Инициализация
 */

// ==========================================
// 1. Состояние, реестр доп. размеров и подписи полей карточки
// ==========================================
let elementsData = [];
let selectedLeafElement = null;
let currentItems = [];

// EXTRA_DIM_DEFS — реестр доп. размеров: порядок и тексты как в
// vent-calc/web/js/app.js (по нему же сервер собирает колонку «Параметры»).
const EXTRA_DIM_DEFS = [
    { key: 'A', label: 'Сторона A, мм' },
    { key: 'B', label: 'Сторона B, мм' },
    { key: 'D1', label: 'D1 начальный, мм' },
    { key: 'D2', label: 'D2 конечный, мм' },
    { key: 'd', label: 'd ответвления, мм' },
    { key: 'd2', label: 'd2 второго патрубка, мм' },
    { key: 'a', label: 'a ответвления, мм' },
    { key: 'b', label: 'b ответвления, мм' },
    { key: 'c', label: 'c второго патрубка, мм' },
    { key: 'L', label: 'L ствола, мм' },
    { key: 'L1', label: 'L1 участка, мм' },
    { key: 'L2', label: 'L2 участка, мм' },
    { key: 'L3', label: 'L3 участка, мм' },
    { key: 'H', label: 'Высота патрубка H, мм' },
    { key: 'd1', label: 'd1 диаметр зонта, мм' },
    { key: 'l1', label: 'l1 конус зонта / смещение утки, мм' },
    { key: 'h1', label: 'h1 высота конуса зонта, мм' },
    { key: 'l2', label: 'l2 высота юбки (не используется), мм' },
    { key: 'P', label: 'Припуск P, мм' },
    { key: 'C', label: 'Смещение C, мм' },
    { key: 'alpha', label: 'Угол alpha, °' },
    { key: 'R_oc', label: 'Радиус гиба R, мм' },
    { key: 'K_ut', label: 'Коэф. утки' }
];

// CARD_UI — подписи основных полей (d / l), какие доп. размеры показывать сразу
// (inline) и переопределения подписей (dimLabels): перенос ELEMENT_INPUTS из
// vent-calc. Механика типа (diameter / length / autoLength / required / uses)
// приходит с сервера в node.inputs — здесь только тексты и порядок полей.
const CARD_UI = {
    cylinder: { d: 'Наружный диаметр D, мм', l: 'Длина L, мм', inline: [] },
    rect: { l: 'Длина L, мм', inline: ['A', 'B'] },
    elbow: { d: 'Диаметр D, мм', l: 'Длина L, мм', inline: [] },
    elbow_exact: { d: 'Диаметр D, мм', l: 'Длина осевой линии L, мм', inline: ['R_oc', 'alpha'] },
    elbow_rect: { l: 'Длина осевой линии L, мм', inline: ['A', 'B', 'R_oc', 'alpha'] },
    adapter: { d: 'D1 — круглый торец, мм', l: 'Длина перехода L, мм', inline: ['D2'] },
    adapter_round: { d: 'D1 — большой торец, мм', l: 'Длина (высота) перехода L, мм', inline: ['D2'] },
    adapter_rect: { d: 'D — круглый торец, мм', l: 'Длина перехода L, мм', inline: ['A', 'B'] },
    tee: { d: 'D ствола, мм', l: 'Длина ствола L, мм', inline: ['d', 'L1'] },
    tee_rect: { inline: ['A', 'B', 'a', 'b', 'L1', 'L2'] },
    cross: { d: 'D ствола, мм', l: 'Длина ствола L, мм', inline: ['d', 'd2', 'L1', 'L2'] },
    cross_rect: { inline: ['A', 'B', 'a', 'b', 'c', 'd', 'L', 'L1', 'L2'] },
    duck: { d: 'Диаметр D, мм', l: 'Длина L, мм (до смещения)', inline: ['l1', 'P'] },
    cap: { d: 'Диаметр D, мм', inline: ['P'] },
    hood: {
        d: 'Диаметр трубы, мм',
        l: 'Длина трубы, мм',
        inline: ['d1', 'l1'],
        dimLabels: { l1: 'h1 (l1) — высота конуса, мм' }
    }
};
const CARD_UI_FALLBACK = { d: 'Диаметр / Ширина D, мм', l: 'Длина L, мм', inline: [] };

// INPUTS_FALLBACK — на случай ответа старого сервера без поля inputs.
const INPUTS_FALLBACK = {
    diameter: true, length: true, autoLength: false,
    required: [], uses: ['D', 'L'], known: false
};

function leafInputs(node) {
    return (node && node.inputs && typeof node.inputs === 'object') ? node.inputs : INPUTS_FALLBACK;
}

function cardUi(formulaType) {
    const known = typeof formulaType === 'string' &&
        Object.prototype.hasOwnProperty.call(CARD_UI, formulaType);
    const base = known ? CARD_UI[formulaType] : {};
    return {
        d: base.d || CARD_UI_FALLBACK.d,
        l: base.l || CARD_UI_FALLBACK.l,
        inline: Array.isArray(base.inline) ? base.inline : CARD_UI_FALLBACK.inline,
        dimLabels: base.dimLabels || {}
    };
}

function escapeHtml(value) {
    return String(value === undefined || value === null ? '' : value)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function toNumber(raw) {
    if (raw === undefined || raw === null || raw === '') return NaN;
    const num = parseFloat(String(raw).trim().replace(',', '.'));
    return isFinite(num) ? num : NaN;
}

// ==========================================
// 2. Кастомный prompt (модальное окно вместо window.prompt)
// ==========================================
let promptResolve = null;
function customPrompt(title, defaultValue = '') {
    return new Promise((resolve) => {
        const modal = document.getElementById('prompt-modal-overlay');
        const input = document.getElementById('prompt-input');
        modal.querySelector('h3').innerText = title;
        input.value = defaultValue;
        modal.classList.add('active');
        setTimeout(() => input.focus(), 100);

        promptResolve = (result) => {
            modal.classList.remove('active');
            resolve(result);
        };
    });
}
function closePromptModal() { if (promptResolve) promptResolve(null); }
function confirmPromptModal() {
    const val = document.getElementById('prompt-input').value.trim();
    if (promptResolve) promptResolve(val || null);
}

// ==========================================
// 3. Чертежи деталей (img/parts/<formula_type>.svg)
// ==========================================
// Статические SVG заказчика из DRAWINGS в vent-calc/web/js/app.js: контур,
// размерные линии и подписи уже нарисованы в файле, id имеют префикс типа.
// Файл читаем через fetch и вставляем как есть — размерные линии и подписи
// красятся currentColor, поэтому цвет задаёт тема (.drawing-stage).
const PART_DRAWINGS = [
    'cylinder', 'rect', 'elbow_exact', 'elbow_rect', 'adapter_rect', 'adapter_round',
    'tee', 'tee_rect', 'cross', 'cross_rect', 'duck', 'cap', 'hood'
];
const drawingCache = {};
const DRAWING_EMPTY_TEXT = 'Чертёж для этого типа не задан. Размеры и результат расчёта — в полях ниже.';

function drawingUrl(formulaType) {
    return PART_DRAWINGS.indexOf(formulaType) !== -1 ? `img/parts/${formulaType}.svg` : '';
}

function loadDrawingSvg(formulaType) {
    const url = drawingUrl(formulaType);
    if (!url) return Promise.resolve('');
    if (!drawingCache[formulaType]) {
        drawingCache[formulaType] = fetch(url)
            .then(response => (response.ok ? response.text() : ''))
            .catch(() => '');
    }
    return drawingCache[formulaType];
}

// renderDrawingInto — чертёж в контейнер .part-preview. Пока SVG грузится,
// пользователь может выбрать другую деталь, поэтому результат сверяем с
// data-drawing-type контейнера.
function renderDrawingInto(host, formulaType) {
    if (!host) return;
    const url = drawingUrl(formulaType);
    host.dataset.drawingType = formulaType || '';
    if (!url) {
        host.innerHTML = `<p class="part-preview__empty">${DRAWING_EMPTY_TEXT}</p>`;
        return;
    }
    host.innerHTML = '<p class="part-preview__empty">Загрузка чертежа…</p>';
    loadDrawingSvg(formulaType).then(svg => {
        if (host.dataset.drawingType !== (formulaType || '')) return;
        host.innerHTML = svg
            ? `<div class="drawing-stage">${svg}</div>`
            : `<p class="part-preview__empty">${DRAWING_EMPTY_TEXT}</p>`;
    });
}

// ==========================================
// 4. Информационное модальное окно (чертёж детали)
// ==========================================
function showInfoModal(node) {
    if (!node) return;
    const modal = document.getElementById('info-modal-overlay');
    const inputs = leafInputs(node);
    renderDrawingInto(document.getElementById('info-modal-viewer'), node.formula_type);
    document.getElementById('info-modal-title').innerText = node.name;
    document.getElementById('info-modal-text').innerHTML =
        `<strong>ID:</strong> ${escapeHtml(node.id)}<br>` +
        `<strong>Тип:</strong> ${escapeHtml(node.formula_type)}<br>` +
        `<strong>Формула использует:</strong> ${escapeHtml((inputs.uses || []).join(', '))}`;
    modal.classList.add('active');
}

function closeInfoModal() {
    document.getElementById('info-modal-overlay').classList.remove('active');
}

// ==========================================
// 5. Каталог: загрузка с /api/elements и палитра
// ==========================================
async function loadTree() {
    try {
        const response = await fetch('/api/elements');
        if (!response.ok) throw new Error('Network response was not ok');
        elementsData = await response.json();
        renderPalette();
    } catch (error) {
        console.error('Ошибка:', error);
        document.getElementById('palette-container').innerHTML =
            '<p style="color:#ef4444; padding: 15px;">Ошибка загрузки каталога.</p>';
    }
}

// paletteCardIcon — иконка карточки палитры (перенос paletteCardIcon из vent-calc):
// у листа — по formula_type, у раздела — по имени; неизвестное — 'default'.
// Единственная круглая карточка раздела «Отводы» рисуется упрощённым контуром
// отвода (elbow): у elbow_exact осевая линия и точка центра гиба в размере 30 px
// превращаются в шум. Иконки — PARTS_SVG_ICONS из img/parts/icons.js.
function paletteCardIcon(node, sectionName) {
    const icons = (typeof PARTS_SVG_ICONS === 'object' && PARTS_SVG_ICONS) ? PARTS_SVG_ICONS : {};
    if (node && node.is_leaf && node.formula_type === 'elbow_exact' &&
        sectionName === 'Отводы' && icons.elbow) {
        return icons.elbow;
    }
    if (node && node.is_leaf && icons[node.formula_type]) return icons[node.formula_type];
    return icons[sectionName] || icons.default || '';
}

function renderPalette() {
    const container = document.getElementById('palette-container');
    container.innerHTML = '';
    const roots = elementsData.filter(el => el.parent_id === null);

    roots.forEach(root => {
        const section = document.createElement('div');
        section.className = 'palette-section';

        const title = document.createElement('div');
        title.className = 'palette-title';
        title.innerText = root.name;
        section.appendChild(title);

        const grid = document.createElement('div');
        grid.className = 'palette-grid';

        const children = elementsData.filter(el => el.parent_id === root.id);
        const itemsToRender = children.length > 0 ? children : [root];

        itemsToRender.forEach(node => {
            const card = document.createElement('div');
            card.className = 'palette-card';
            card.dataset.id = node.id;

            const iconWrap = document.createElement('div');
            iconWrap.className = 'palette-icon';
            iconWrap.innerHTML = paletteCardIcon(node, root.name);

            const nameEl = document.createElement('div');
            nameEl.className = 'palette-name';
            nameEl.innerText = node.name;

            card.appendChild(iconWrap);
            card.appendChild(nameEl);
            card.onclick = () => selectTool(node, card);
            grid.appendChild(card);
        });

        section.appendChild(grid);
        container.appendChild(section);
    });
}

function selectTool(node, cardElement) {
    document.querySelectorAll('.palette-card').forEach(c => c.classList.remove('active'));
    cardElement.classList.add('active');
    renderProperties(node, []);
}

// ==========================================
// 6. Панель свойств: чертёж и поля ввода по formula_type
// ==========================================
function extraDimDef(key) {
    return EXTRA_DIM_DEFS.find(def => def.key === key) || { key: key, label: key };
}

// extraDimInputHtml — один доп. размер. id = param-extra-<key>, как в vent-calc,
// поэтому collectExtraParams() читает все поля одним проходом.
// required — размер обязателен (inputs.required с сервера): помечаем «*».
function extraDimInputHtml(key, ui, required) {
    const def = extraDimDef(key);
    const label = ui.dimLabels[key] || def.label;
    const mark = required ? ' <span style="color: #ef4444;" title="Обязательный размер">*</span>' : '';
    return `<div class="element-inline-dim">
                <label>${escapeHtml(label)}${mark}</label>
                <input type="number" step="any" class="input" id="param-extra-${escapeHtml(def.key)}" value="" placeholder="—" autocomplete="off">
            </div>`;
}

// collectExtraParams — { key: число } по заполненным полям доп. размеров.
// Пустое поле в extra_params не попадает (0 = «размер не задан»).
function collectExtraParams() {
    const extra = {};
    document.querySelectorAll('[id^="param-extra-"]').forEach(el => {
        const key = String(el.id || '').replace(/^param-extra-/, '');
        if (!key) return;
        const raw = String(el.value == null ? '' : el.value).trim();
        if (raw === '') return;
        const val = parseFloat(raw.replace(',', '.'));
        if (isNaN(val)) return;
        extra[key] = val;
    });
    return extra;
}

// autoAxisLengthMm — длина осевой линии гиба: L_ос = π·R_ос·α/180° (мм), как в
// vent-calc. Пустые R_ос/alpha берут значения по умолчанию: R = D (у
// прямоугольного отвода R = A), α = 90° — ровно так считает и сервер.
function autoAxisLengthMm(diameter, extra) {
    const d = toNumber(diameter);
    const rawR = toNumber(extra.R_oc);
    const rawA = toNumber(extra.A);
    const rawAlpha = toNumber(extra.alpha);
    let fallbackR = 0;
    if (d > 0) fallbackR = d;
    else if (rawA > 0) fallbackR = rawA;
    const rOC = rawR > 0 ? rawR : fallbackR;
    const alpha = (rawAlpha > 0 && rawAlpha <= 180) ? rawAlpha : 90;
    if (!(rOC > 0)) return 0;
    return Math.PI * rOC * alpha / 180;
}

function autoAxisLengthText(value) {
    const num = Number(value);
    if (!isFinite(num) || num <= 0) return '';
    return String(Math.round(num * 10) / 10);
}

// syncAutoAxisLength — пересчёт поля L у типов с autoLength (точные отводы):
// длина осевой линии не вводится руками, она следует из R_ос и alpha.
function syncAutoAxisLength() {
    const lEl = document.getElementById('param-l');
    if (!lEl || lEl.dataset.autoAxis !== '1') return;
    const dEl = document.getElementById('param-d');
    lEl.value = autoAxisLengthText(autoAxisLengthMm(dEl ? dEl.value : '', collectExtraParams()));
}

function renderProperties(node, path) {
    const panel = document.getElementById('properties-panel');
    const breadcrumb = [...path.map(p => p.name), node.name]
        .map((p, i, arr) => (i === arr.length - 1 ? `<strong>${escapeHtml(p)}</strong>` : escapeHtml(p)))
        .join(' → ');

    let backBtnHtml = path.length > 0 ? `
        <button class="btn btn-outline" style="width: 100%; margin-bottom: 15px; justify-content: flex-start; padding: 6px 12px;" id="btn-back">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="width:16px;height:16px;"><line x1="19" y1="12" x2="5" y2="12"></line><polyline points="12 19 5 12 12 5"></polyline></svg>
            Назад
        </button>
    ` : '';

    if (node.is_leaf) {
        selectedLeafElement = node;
        const inputs = leafInputs(node);
        const ui = cardUi(node.formula_type);
        const autoLength = inputs.autoLength === true;

        // Поля одной сеткой в две колонки: сначала D и L (если они есть у типа),
        // затем доп. размеры, которые участвуют в формуле (inline из CARD_UI).
        const cells = [];
        if (inputs.diameter) {
            cells.push(`<div class="element-inline-dim">
                <label>${escapeHtml(ui.d)}</label>
                <input type="number" step="any" class="input" id="param-d" placeholder="D" autocomplete="off">
            </div>`);
        }
        if (inputs.length) {
            cells.push(autoLength
                ? `<div class="element-inline-dim">
                    <label>${escapeHtml(ui.l)}</label>
                    <input type="number" step="any" class="input" id="param-l" placeholder="—" readonly data-auto-axis="1" title="Считается по геометрии гиба: L = π · R · α / 180°." autocomplete="off">
                </div>`
                : `<div class="element-inline-dim">
                    <label>${escapeHtml(ui.l)}</label>
                    <input type="number" step="any" class="input" id="param-l" placeholder="L" autocomplete="off">
                </div>`);
        }
        ui.inline.forEach(key => cells.push(
            extraDimInputHtml(key, ui, inputs.required.indexOf(key) !== -1)
        ));

        let hintHtml = '';
        if (Array.isArray(inputs.uses) && inputs.uses.length) {
            hintHtml += `<p class="element-inputs-hint">Формула этого типа использует: ${escapeHtml(inputs.uses.join(', '))}.</p>`;
        }
        if (autoLength) {
            hintHtml += `<p class="element-inputs-hint">Длина осевой линии не вводится: L = π · R · α / 180° (по умолчанию R = D, у прямоугольного отвода R = A, α = 90°). Меняете радиус гиба или угол — длина и площадь пересчитываются сами.</p>`;
        }

        panel.innerHTML = `
            <div class="properties-content">
                ${backBtnHtml}
                <div class="path-breadcrumb">${breadcrumb}</div>
                <div class="part-preview" id="properties-part-preview"></div>
                <h4 style="margin-bottom: 15px; font-size: 1rem; color: var(--accent);">${escapeHtml(node.name)}</h4>
                <div class="element-inline-dims">${cells.join('')}</div>
                ${hintHtml}
                <button class="btn btn-primary" style="width: 100%;" onclick="addToSpec()">Добавить в заказ</button>
            </div>
        `;

        const backBtn = panel.querySelector('#btn-back');
        if (backBtn) backBtn.onclick = () => renderProperties(path[path.length - 1], path.slice(0, -1));

        renderDrawingInto(panel.querySelector('#properties-part-preview'), node.formula_type);

        if (autoLength) syncAutoAxisLength();
        panel.querySelectorAll('#param-d, #param-l, [id^="param-extra-"]').forEach(el => {
            el.addEventListener('input', syncAutoAxisLength);
        });
        return;
    }

    // Раздел без детей: карточкой рисуется сам раздел, показываем его чертёж/поля
    const children = elementsData.filter(el => el.parent_id === node.id);
    panel.innerHTML = `
        <div class="properties-content">
            ${backBtnHtml}
            <div class="path-breadcrumb">${breadcrumb}</div>
            <p style="font-size: 0.9rem; margin-bottom: 15px;">Выберите вариант:</p>
            <div id="variants-container"></div>
        </div>
    `;

    const backBtn = panel.querySelector('#btn-back');
    if (backBtn) backBtn.onclick = () => renderProperties(path[path.length - 1], path.slice(0, -1));

    const container = panel.querySelector('#variants-container');
    children.forEach(child => {
        const btn = document.createElement('button');
        btn.className = 'variant-btn';
        btn.textContent = child.name;
        btn.onclick = () => renderProperties(child, [...path, node]);
        container.appendChild(btn);
    });
}

// ==========================================
// 7. Добавление позиции в заказ (POST /api/calculate)
// ==========================================
async function addToSpec() {
    if (!selectedLeafElement) return;
    const dEl = document.getElementById('param-d');
    const lEl = document.getElementById('param-l');
    const dVal = dEl ? toNumber(dEl.value) : NaN;
    const lVal = lEl ? toNumber(lEl.value) : NaN;

    const payload = {
        element_id: selectedLeafElement.id,
        diameter: isNaN(dVal) ? '' : dVal,
        length: isNaN(lVal) ? '' : lVal,
        extra_params: collectExtraParams()
    };

    try {
        const response = await fetch('/api/calculate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const result = await response.json();

        // Сервер проверяет ввод сам (D, L, обязательные доп. размеры) и отвечает
        // 400 с готовым текстом ошибки — показываем его как есть.
        if (!response.ok) {
            return showNotification(result && result.error ? result.error : 'Ошибка расчета на сервере', 'error');
        }

        currentItems.push({
            elementId: selectedLeafElement.id,
            name: selectedLeafElement.name,
            diameter: payload.diameter,
            length: payload.length,
            extraParams: payload.extra_params,
            paramsText: result.params_text,
            quantity: 1,
            areaPerUnit: result.area
        });

        renderTable();
        showNotification(`«${selectedLeafElement.name}» добавлен в заказ`, 'success');
    } catch (error) {
        console.error('Ошибка расчета:', error);
        showNotification('Ошибка расчета на сервере', 'error');
    }
}

// ==========================================
// 8. Таблица спецификации (4 колонки + удаление)
// ==========================================
function renderTable() {
    const tbody = document.getElementById('spec-body');
    tbody.innerHTML = '';

    currentItems.forEach((item, index) => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td>${escapeHtml(item.name)}</td>
            <td>${escapeHtml(item.paramsText)}</td>
            <td><input type="number" class="table-input" value="${item.quantity}" min="1" onchange="updateQty(${index}, this)"></td>
            <td>${(item.areaPerUnit * item.quantity).toFixed(3)}</td>
            <td style="text-align: center;">
                <button class="btn-del" onclick="deleteRow(${index})" title="Удалить">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="width:14px;height:14px;"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>
                </button>
            </td>
        `;
        tbody.appendChild(tr);
    });
}

function updateQty(index, input) {
    let qty = parseInt(input.value);
    if (isNaN(qty) || qty < 1) { qty = 1; input.value = 1; }
    currentItems[index].quantity = qty;
    renderTable();
}

function deleteRow(index) {
    currentItems.splice(index, 1);
    renderTable();
}

// ==========================================
// 9. Выгрузка Excel (POST /api/export-order)
// ==========================================
async function downloadExcel() {
    if (currentItems.length === 0) return showNotification('Добавьте позиции в заказ!', 'error');

    const projectName = await customPrompt('Название проекта', 'Мой заказ');
    if (!projectName) return;

    // Площадь в файле сервер пересчитывает сам по формулам vent-calc;
    // с клиента уходят только размеры и количество.
    const items = currentItems.map(item => ({
        element_id: item.elementId,
        diameter: item.diameter,
        length: item.length,
        extra_params: item.extraParams,
        quantity: item.quantity
    }));

    try {
        const response = await fetch('/api/export-order', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: projectName, items: items })
        });

        if (!response.ok) {
            let message = 'Ошибка сервера';
            try {
                const data = await response.json();
                if (data && data.error) message = data.error;
            } catch (parseError) { /* тело не JSON */ }
            return showNotification(message, 'error');
        }

        const blob = await response.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${projectName}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);

        showNotification('Файл успешно сформирован и скачивается!', 'success');
    } catch (error) {
        console.error('Ошибка:', error);
        showNotification('Не удалось сформировать Excel файл. Проверьте подключение к серверу.', 'error');
    }
}

// ==========================================
// 10. Инициализация
// ==========================================
document.addEventListener('DOMContentLoaded', () => {
    loadTree();
});
