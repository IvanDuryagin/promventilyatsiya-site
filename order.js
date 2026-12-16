/*
 * order.js — логика страницы заказа (order.html).
 * Работает в паре с script.js (тема, уведомления showNotification).
 *
 * Содержание:
 *   1. Состояние и SVG-иконки категорий
 *   2. Кастомный prompt (customPrompt)
 *   3. Путь к 3D-модели элемента (getModelPath)
 *   4. Информационное модальное окно (showInfoModal)
 *   5. Каталог: загрузка с /api/elements и палитра
 *   6. Панель свойств и предпросмотр model-viewer
 *   7. Добавление позиции в заказ (POST /api/calculate)
 *   8. Таблица спецификации
 *   9. Выгрузка Excel (POST /api/export-order)
 *   10. Инициализация
 */

// ==========================================
// 1. Состояние и SVG-иконки категорий
// ==========================================
let elementsData = [];
let selectedLeafElement = null;
let currentItems = [];

const SVG_ICONS = {
    'Адаптеры': `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M8 8h8v8H8z M6 10h2v4H6z M16 10h2v4h-2z"/></svg>`,
    'Воздуховоды': `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8h16v8H4z M4 12h16 M8 8v8 M16 8v8"/></svg>`,
    'Врезки': `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12h16 M12 12V4 M10 4h4"/></svg>`,
    'Отводы': `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20V10a6 6 0 016-6h10 M8 16l4-4"/></svg>`,
    'Тройники': `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12h16 M12 12v8 M10 20h4"/></svg>`,
    'Переходы': `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8l16-2v12L4 16z M4 12h16"/></svg>`,
    'default': `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>`
};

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
// 3. Путь к 3D-модели элемента (models/*.glb)
// ==========================================
function getModelPath(element) {
    if (!element) return '';
    
    const name = element.name.toLowerCase();
    const type = element.formula_type;

    // Воздуховоды
    if (type === 'cylinder' || name.includes('круглые')) {
        return 'models/воздуховод круглый.glb';
    }
    if (type === 'rect' || name.includes('прямоугольные')) {
        return 'models/воздуховод прямоугольный.glb';
    }
    
    // Отводы
    if (type === 'elbow') {
        if (name.includes('прямоугольный')) {
            return 'models/отвод прямоугольный.glb';
        }
        return 'models/отвод круглый.glb';
    }
    
    // Тройники (на случай, если добавите их в каталог)
    if (type === 'tee') {
        if (name.includes('прямоугольный')) {
            return 'models/тройник прямоугольный.glb';
        }
        return 'models/тройник круглый.glb';
    }

    // Для адаптеров и переходов (если нет специфичных моделей, используем дефолтную)
    if (type === 'adapter' || type === 'reducer') {
        return 'models/воздуховод круглый.glb'; // Замените на нужную, если появится
    }

    // Фолбэк
    return 'models/воздуховод круглый.glb'; 
}

// ==========================================
// 4. Информационное модальное окно
// ==========================================
function showInfoModal(node) {
    const modal = document.getElementById('info-modal-overlay');
    const viewer = document.getElementById('info-modal-viewer');
    viewer.src = getModelPath(node);
    document.getElementById('info-modal-title').innerText = node.name;
    document.getElementById('info-modal-text').innerHTML = `<strong>ID:</strong> ${node.id}<br><strong>Тип:</strong> ${node.formula_type}`;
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
        // ВАЖНО: Этот эндпоинт должен быть реализован в вашем server.js (Node.js)
        // Он должен либо брать данные из БД, либо делать запрос к Go-калькулятору
        const response = await fetch('/api/elements'); 
        if (!response.ok) throw new Error('Network response was not ok');
        elementsData = await response.json();
        renderPalette();
    } catch (error) {
        console.error("Ошибка:", error);
        document.getElementById('palette-container').innerHTML = '<p style="color:#ef4444; padding: 15px;">Ошибка загрузки каталога.</p>';
    }
}

function renderPalette() {
    const container = document.getElementById('palette-container');
    container.innerHTML = '';
    const roots = elementsData.filter(el => el.parent_id === null);

    roots.forEach(root => {
        const section = document.createElement('div');
        section.className = 'palette-section';
        section.innerHTML = `<div class="palette-title">${root.name}</div>`;
        
        const grid = document.createElement('div');
        grid.className = 'palette-grid';

        const children = elementsData.filter(el => el.parent_id === root.id);
        const itemsToRender = children.length > 0 ? children : [root];

        itemsToRender.forEach(node => {
            const card = document.createElement('div');
            card.className = 'palette-card';
            const iconSvg = SVG_ICONS[root.name] || SVG_ICONS['default'];

            card.innerHTML = `
                <div class="palette-icon">${iconSvg}</div>
                <div class="palette-name">${node.name}</div>
            `;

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
    selectedLeafElement = null;
    renderProperties(node, []);
}

// ==========================================
// 6. Панель свойств и предпросмотр model-viewer
// ==========================================
function renderProperties(node, path) {
    const panel = document.getElementById('properties-panel');
    const breadcrumb = [...path.map(p => p.name), node.name].map((p, i, arr) => i === arr.length - 1 ? `<strong>${p}</strong>` : p).join(' → ');

    let backBtnHtml = path.length > 0 ? `
        <button class="btn btn-outline" style="width: 100%; margin-bottom: 15px; justify-content: flex-start; padding: 6px 12px;" id="btn-back">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="width:16px;height:16px;"><line x1="19" y1="12" x2="5" y2="12"></line><polyline points="12 19 5 12 12 5"></polyline></svg>
            Назад
        </button>
    ` : '';

    if (node.is_leaf) {
        selectedLeafElement = node;
        const modelSrc = getModelPath(node);
        
        panel.innerHTML = `
            <div class="properties-content">
                ${backBtnHtml}
                <div class="path-breadcrumb">${breadcrumb}</div>
                
                <!-- 3D Viewer -->
                <model-viewer id="properties-model-viewer" src="${modelSrc}" alt="3D модель" auto-rotate camera-controls shadow-intensity="1" environment-image="neutral" style="background-color: var(--bg-panel); border-radius: var(--radius-input); border: 1px solid var(--border);"></model-viewer>
                
                <h4 style="margin-bottom: 15px; font-size: 1rem; color: var(--accent);">${node.name}</h4>
                <label style="margin-bottom: 8px; display: block; text-align: left;">Диаметр / Ширина (мм)</label>
                <input type="number" id="param-d" class="input" value="200" style="margin-bottom: 15px;">
                <label style="margin-bottom: 8px; display: block; text-align: left;">Длина (мм)</label>
                <input type="number" id="param-l" class="input" value="1000" style="margin-bottom: 15px;">
                <button class="btn btn-primary" style="width: 100%;" onclick="addToSpec()">Добавить в заказ</button>
            </div>
        `;

        const backBtn = panel.querySelector('#btn-back');
        if (backBtn) backBtn.onclick = () => renderProperties(path[path.length - 1], path.slice(0, -1));

        // === ОФИЦИАЛЬНОЕ API MODEL-VIEWER ДЛЯ ПОКРАСКИ ===
        const viewer = panel.querySelector('#properties-model-viewer');
        if (viewer) {
            const paintModel = () => {
                if (!viewer.model) return;
                
                // 1. Используем официальный API model-viewer
                if (viewer.model.materials && viewer.model.materials.length > 0) {
                    viewer.model.materials.forEach(material => {
                        // Задаем базовый цвет #2563eb (RGB: 37, 99, 235)
                        if (material.pbrMetallicRoughness) {
                            material.pbrMetallicRoughness.baseColorFactor = [37/255, 99/255, 235/255, 1];
                            
                            // Удаляем текстуры, если они перекрывают цвет
                            if (material.pbrMetallicRoughness.baseColorTexture) {
                                material.pbrMetallicRoughness.baseColorTexture.setTexture(null);
                            }
                        }
                        
                        // Резервный вариант для стандартных материалов Three.js
                        if (material.color) {
                            material.color.set('#2563eb');
                        }
                        material.map = null; // Убираем текстуру
                        material.needsUpdate = true;
                    });
                }

                // 2. Глубокая очистка через Three.js (на всякий случай)
                viewer.model.traverse((child) => {
                    if (child.isMesh) {
                        if (child.geometry && child.geometry.attributes.color) {
                            child.geometry.deleteAttribute('color'); // Удаляем вершинные цвета
                        }
                        
                        const mats = Array.isArray(child.material) ? child.material : [child.material];
                        mats.forEach(mat => {
                            if (mat) {
                                mat.color.set('#2563eb');
                                mat.map = null;
                                mat.vertexColors = false;
                                mat.needsUpdate = true;
                            }
                        });
                    }
                });
            };

            // Вызываем покраску после загрузки модели и с небольшой задержкой (для перебивания внутренних настроек)
            viewer.addEventListener('load', () => {
                paintModel();
                setTimeout(paintModel, 100);
                setTimeout(paintModel, 500);
            });
            
            // Если модель загрузилась моментально (из кэша)
            if (viewer.loaded) {
                paintModel();
                setTimeout(paintModel, 100);
                setTimeout(paintModel, 500);
            }
        }
        return; 
    } 

    // Логика для родительских категорий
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
    const d = parseFloat(document.getElementById('param-d').value);
    const l = parseFloat(document.getElementById('param-l').value);

    // ИСПРАВЛЕНО: используем showNotification
    if (isNaN(d) || isNaN(l) || d <= 0 || l <= 0) {
        return showNotification("Введите корректные значения!", "error");
    }

    try {
        const response = await fetch('/api/calculate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ element_id: selectedLeafElement.id, diameter: d, length: l })
        });

        const result = await response.json();
        
        currentItems.push({
            elementId: selectedLeafElement.id,
            name: selectedLeafElement.name,
            diameter: d,
            length: l,
            quantity: 1,
            pricePerUnit: result.client_price,
            areaPerUnit: result.area
        });

        renderTable();
    } catch (error) {
        console.error("Ошибка расчета:", error);
        // ИСПРАВЛЕНО: используем showNotification
        showNotification("Ошибка расчета на сервере", "error");
    }
}

// ==========================================
// 8. Таблица спецификации
// ==========================================
function renderTable() {
    const tbody = document.getElementById('spec-body');
    tbody.innerHTML = '';

    currentItems.forEach((item, index) => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td>${item.name}</td>
            <td>D=${item.diameter}, L=${item.length}</td>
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
    // ИСПРАВЛЕНО: используем showNotification
    if (currentItems.length === 0) return showNotification("Добавьте позиции в заказ!", "error");

    // ИСПРАВЛЕНО: используем customPrompt вместо стандартного prompt
    const projectName = await customPrompt("Название проекта", "Мой заказ");
    if (!projectName) return;

    const items = currentItems.map(item => ({
        element_id: item.elementId,
        diameter: item.diameter,
        length: item.length,
        quantity: item.quantity
    }));

    try {
        const response = await fetch('/api/export-order', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: projectName, items: items })
        });

        if (!response.ok) throw new Error("Ошибка сервера");

        const blob = await response.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${projectName}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);

        // Добавляем красивое уведомление об успехе
        showNotification("Файл успешно сформирован и скачивается!", "success");

    } catch (error) {
        console.error("Ошибка:", error);
        // ИСПРАВЛЕНО: используем showNotification
        showNotification("Не удалось сформировать Excel файл. Проверьте подключение к серверу.", "error");
    }
}

// ==========================================
// 10. Инициализация
// ==========================================
document.addEventListener('DOMContentLoaded', () => {
    loadTree();
});