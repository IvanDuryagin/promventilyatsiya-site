/*
 * bim.js — логика страницы BIM-генератора (bim.html).
 * Работает в паре с script.js (тема, уведомления showNotification).
 *
 * Содержание:
 *   1. Конфигурация типов деталей (ключи палитры калькулятора)
 *   2. Ссылки на DOM-элементы формы и чата
 *   3. Панель параметров (шестерёнка): поля по типу детали
 *   4. Чат распознавания промпта (POST /api/bim/parse-prompt)
 *   5. Генерация IFC (POST /api/bim/generate) и 3D-превью (POST /api/bim/preview)
 */

// ==========================================
// 1. Конфигурация типов деталей (ключи палитры калькулятора)
// ==========================================
// Типы и ключи совпадают с палитрой заказа: formula_type листьев elementsData
// в server.js, поля карточки свойств order.js (CARD_UI / extraDimDef).
// Диапазоны и обязательность синхронизированы с server.js (BIM_TYPE_PARAMS)
// и bim-generator/schemas.py (PARAM_RANGES / TYPE_KEYS / REQUIRED_KEYS).
// Размеры — в мм, угол alpha — в градусах.
const BIM_AUTO_AXIS_TYPES = ['elbow_exact', 'elbow_rect'];
const BIM_BEND_ANGLE_DEG = 90;

const BIM_TYPE_CONFIG = {
    cylinder: {
        label: 'Воздуховод круглый',
        fields: [
            { key: 'diameter', label: 'Наружный диаметр D, мм', min: 50, max: 2000, def: 315, required: true },
            { key: 'length', label: 'Длина L, мм', min: 100, max: 6000, def: 1500, required: true }
        ]
    },
    rect: {
        label: 'Воздуховод прямоугольный',
        fields: [
            { key: 'length', label: 'Длина L, мм', min: 100, max: 6000, def: 1500, required: true },
            { key: 'A', label: 'Сторона A, мм', min: 50, max: 2000, def: 400, required: true },
            { key: 'B', label: 'Сторона B, мм', min: 50, max: 2000, def: 200, required: true }
        ]
    },
    elbow_exact: {
        label: 'Отвод круглый',
        fields: [
            { key: 'diameter', label: 'Диаметр D, мм', min: 50, max: 2000, def: 315, required: true },
            { key: 'R_oc', label: 'Радиус гиба R_oc, мм', min: 50, max: 6000, def: 315 },
            { key: 'alpha', label: 'Угол alpha, °', min: 1, max: 180, def: 90 }
        ]
    },
    elbow_rect: {
        label: 'Отвод прямоугольный',
        fields: [
            { key: 'A', label: 'Сторона A, мм', min: 50, max: 2000, def: 400, required: true },
            { key: 'B', label: 'Сторона B, мм', min: 50, max: 2000, def: 200, required: true },
            { key: 'R_oc', label: 'Радиус гиба R_oc, мм', min: 50, max: 6000, def: 400 },
            { key: 'alpha', label: 'Угол alpha, °', min: 1, max: 180, def: 90 }
        ]
    },
    adapter_rect: {
        label: 'Переход с круглого на прямоугольный',
        fields: [
            { key: 'diameter', label: 'D — круглый торец, мм', min: 50, max: 2000, def: 315, required: true },
            { key: 'length', label: 'Длина перехода L, мм', min: 100, max: 6000, def: 500, required: true },
            { key: 'A', label: 'Сторона A, мм', min: 50, max: 2000, def: 400 },
            { key: 'B', label: 'Сторона B, мм', min: 50, max: 2000, def: 200 }
        ]
    },
    adapter_round: {
        label: 'Переход круглый',
        fields: [
            { key: 'diameter', label: 'D1 — большой торец, мм', min: 50, max: 2000, def: 315, required: true },
            { key: 'length', label: 'Длина (высота) перехода L, мм', min: 100, max: 6000, def: 500, required: true },
            { key: 'D2', label: 'D2 конечный, мм', min: 50, max: 2000, def: 250 }
        ]
    },
    tee: {
        label: 'Тройник круглый',
        fields: [
            { key: 'diameter', label: 'D ствола, мм', min: 50, max: 2000, def: 315, required: true },
            { key: 'length', label: 'Длина ствола L, мм', min: 100, max: 6000, def: 1000, required: true },
            { key: 'd', label: 'd ответвления, мм', min: 50, max: 2000, def: 200 },
            { key: 'L1', label: 'L1 участка, мм', min: 50, max: 6000, def: 500 }
        ]
    },
    tee_rect: {
        label: 'Тройник прямоугольный',
        fields: [
            { key: 'A', label: 'Сторона A ствола, мм', min: 50, max: 2000, def: 400, required: true },
            { key: 'B', label: 'Сторона B ствола, мм', min: 50, max: 2000, def: 200, required: true },
            { key: 'a', label: 'a ответвления, мм', min: 50, max: 2000, def: 400 },
            { key: 'b', label: 'b ответвления, мм', min: 50, max: 2000, def: 200 },
            { key: 'L1', label: 'L1 ствола, мм', min: 50, max: 6000, def: 1000, required: true },
            { key: 'L2', label: 'L2 ответвления, мм', min: 50, max: 6000, def: 500, required: true }
        ]
    },
    cross: {
        label: 'Крестовина круглая',
        fields: [
            { key: 'diameter', label: 'D ствола, мм', min: 50, max: 2000, def: 315, required: true },
            { key: 'length', label: 'Длина ствола L, мм', min: 100, max: 6000, def: 1000, required: true },
            { key: 'd', label: 'd первого патрубка, мм', min: 50, max: 2000, def: 200 },
            { key: 'd2', label: 'd2 второго патрубка, мм', min: 50, max: 2000, def: 200 },
            { key: 'L1', label: 'L1 участка, мм', min: 50, max: 6000, def: 500 },
            { key: 'L2', label: 'L2 участка, мм', min: 50, max: 6000, def: 500 }
        ]
    },
    cross_rect: {
        label: 'Крестовина прямоугольная',
        fields: [
            { key: 'A', label: 'Сторона A ствола, мм', min: 50, max: 2000, def: 400, required: true },
            { key: 'B', label: 'Сторона B ствола, мм', min: 50, max: 2000, def: 200, required: true },
            { key: 'L', label: 'L ствола, мм', min: 50, max: 6000, def: 1000, required: true },
            { key: 'a', label: 'a патрубка, мм', min: 50, max: 2000, def: 400 },
            { key: 'b', label: 'b патрубка, мм', min: 50, max: 2000, def: 200 },
            { key: 'c', label: 'c второго патрубка, мм', min: 50, max: 2000, def: 400 },
            { key: 'd', label: 'd второго патрубка, мм', min: 50, max: 2000, def: 200 },
            { key: 'L1', label: 'L1 участка, мм', min: 50, max: 6000, def: 500, required: true },
            { key: 'L2', label: 'L2 участка, мм', min: 50, max: 6000, def: 500, required: true }
        ]
    },
    duck: {
        label: 'Утка круглая',
        fields: [
            { key: 'diameter', label: 'Диаметр D, мм', min: 50, max: 2000, def: 315, required: true },
            { key: 'length', label: 'Длина L, мм (до смещения)', min: 100, max: 6000, def: 1000, required: true },
            { key: 'l1', label: 'l1 смещение утки, мм', min: 0, max: 6000, def: 300, allowZero: true },
            { key: 'P', label: 'Припуск P, мм', min: 0, max: 500, def: 20, allowZero: true }
        ]
    },
    cap: {
        label: 'Заглушка круглая',
        fields: [
            { key: 'diameter', label: 'Диаметр D, мм', min: 50, max: 2000, def: 315, required: true },
            { key: 'P', label: 'Припуск P, мм', min: 0, max: 500, def: 50, allowZero: true }
        ]
    },
    hood: {
        label: 'Зонт вытяжной',
        fields: [
            { key: 'diameter', label: 'Диаметр трубы, мм', min: 50, max: 2000, def: 315, required: true },
            { key: 'length', label: 'Длина трубы, мм', min: 100, max: 6000, def: 1000, required: true },
            { key: 'd1', label: 'd1 диаметр зонта, мм', min: 50, max: 4000, def: 630 },
            { key: 'l1', label: 'h1 (l1) — высота конуса, мм', min: 0, max: 6000, def: 300, allowZero: true }
        ]
    }
};

// ==========================================
// 2. Ссылки на DOM-элементы формы и чата
// ==========================================
document.addEventListener('DOMContentLoaded', () => {
    const promptInput = document.getElementById('bim-prompt');
    const btnParse = document.getElementById('btn-parse');
    const btnGenerate = document.getElementById('btn-generate');
    const typeSelect = document.getElementById('param-type');
    const fieldsHost = document.getElementById('bim-param-fields');
    const paramsHint = document.getElementById('bim-params-hint');
    const autoLengthGroup = document.getElementById('param-auto-length-group');
    const autoLengthInput = document.getElementById('param-auto-length');
    const progressContainer = document.getElementById('gen-progress');
    const progressBar = document.getElementById('progress-bar');
    const chatMessages = document.getElementById('bim-chat-messages');
    const btnToggleParams = document.getElementById('btn-toggle-params');
    const paramsPanel = document.getElementById('bim-params-panel');

    // Введённые пользователем значения по ключам палитры (общие для всех типов:
    // D/A/B/L и т.д. переносятся при переключении типа детали).
    const paramValues = {};

    // ==========================================
    // 3. Панель параметров (шестерёнка): поля по типу детали
    // ==========================================
    function typeConfig() {
        return BIM_TYPE_CONFIG[typeSelect.value] || BIM_TYPE_CONFIG.cylinder;
    }

    function isAutoAxisType(type) {
        return BIM_AUTO_AXIS_TYPES.indexOf(type) !== -1;
    }

    function toFinite(raw) {
        if (raw === undefined || raw === null || raw === '') return NaN;
        const value = Number(String(raw).trim().replace(',', '.'));
        return isFinite(value) ? value : NaN;
    }

    // autoAxisLengthMm — длина осевой линии гиба L = π·R_oc·alpha/180°.
    // Пустые R_oc/alpha берут значения по умолчанию: R = D (у прямоугольного
    // отвода R = A), alpha = 90° — так же считают order.js и генератор.
    function autoAxisLengthMm(values) {
        const d = toFinite(values.diameter);
        const a = toFinite(values.A);
        const rawR = toFinite(values.R_oc);
        const rawAlpha = toFinite(values.alpha);
        let fallbackR = 0;
        if (d > 0) fallbackR = d;
        else if (a > 0) fallbackR = a;
        const rOC = rawR > 0 ? rawR : fallbackR;
        const alpha = (rawAlpha > 0 && rawAlpha <= 180) ? rawAlpha : BIM_BEND_ANGLE_DEG;
        if (!(rOC > 0)) return 0;
        return Math.PI * rOC * alpha / 180;
    }

    function syncAutoAxisLength() {
        const type = typeSelect.value;
        const auto = isAutoAxisType(type);
        autoLengthGroup.style.display = auto ? 'flex' : 'none';
        if (!auto) {
            autoLengthInput.value = '';
            return;
        }
        const length = autoAxisLengthMm(paramValues);
        autoLengthInput.value = length > 0 ? String(Math.round(length * 10) / 10) : '';
    }

    function fieldValue(field) {
        const saved = paramValues[field.key];
        if (saved !== undefined && saved !== '') return saved;
        return field.def;
    }

    // renderParamFields — поля выбранного типа: подписи и диапазоны из палитры,
    // обязательные помечаются «*» (как в карточке свойств order.js).
    function renderParamFields() {
        const cfg = typeConfig();
        fieldsHost.innerHTML = '';
        cfg.fields.forEach(field => {
            const group = document.createElement('div');
            group.className = 'bim-form-group';

            const label = document.createElement('label');
            label.className = 'bim-label';
            label.setAttribute('for', `param-${field.key}`);
            label.textContent = field.required ? `${field.label} *` : field.label;

            const input = document.createElement('input');
            input.type = 'number';
            input.className = 'bim-input';
            input.id = `param-${field.key}`;
            input.min = String(field.min);
            input.max = String(field.max);
            input.step = 'any';
            input.placeholder = `${field.min}–${field.max}`;
            input.value = fieldValue(field);
            input.title = `Допустимый диапазон: ${field.min}–${field.max}`;
            input.addEventListener('input', () => {
                paramValues[field.key] = input.value;
                syncAutoAxisLength();
            });

            group.appendChild(label);
            group.appendChild(input);
            fieldsHost.appendChild(group);
        });

        const fieldTitles = cfg.fields.map(field => field.key);
        paramsHint.textContent = `Параметры типа «${cfg.label}»: ${fieldTitles.join(', ')}. ` +
            'Поля со * обязательны. Размеры в мм, угол в градусах.';
        syncAutoAxisLength();
    }

    btnToggleParams.addEventListener('click', () => {
        paramsPanel.classList.toggle('active');
    });

    typeSelect.addEventListener('change', renderParamFields);
    renderParamFields();

    // ==========================================
    // 4. Чат распознавания промпта (POST /api/bim/parse-prompt)
    // ==========================================

    // Функция добавления сообщения в чат
    function addChatMessage(text, sender) {
        const msgDiv = document.createElement('div');
        msgDiv.className = `ai-msg ${sender}`;
        msgDiv.textContent = text;
        chatMessages.appendChild(msgDiv);
        chatMessages.scrollTop = chatMessages.scrollHeight;
        return msgDiv;
    }

    // Обработка отправки сообщения
    async function sendMessage() {
        const text = promptInput.value.trim();
        if (!text) return;

        addChatMessage(text, 'user');
        promptInput.value = '';
        promptInput.style.height = 'auto';
        btnParse.disabled = true;

        const loadingMsg = addChatMessage('Анализирую...', 'bot');

        try {
            const res = await fetch('/api/bim/parse-prompt', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ prompt: text })
            });

            if (!res.ok) throw new Error("Ошибка сервера");
            const data = await res.json();

            loadingMsg.remove();

            // Выводим живое сообщение от ИИ
            if (data.message) {
                addChatMessage(data.message, 'bot');
            }

            // Выводим уточнения, если они есть
            if (data.clarifications && data.clarifications.length > 0) {
                const clarText = Array.isArray(data.clarifications)
                    ? data.clarifications.join("\n")
                    : data.clarifications;

                if (!data.message || !clarText.includes(data.message)) {
                    addChatMessage(clarText, 'bot');
                }
            }

            // Тип из палитры + параметры этого типа (сервер уже отфильтровал ключи)
            let hasParams = false;
            if (data.type && BIM_TYPE_CONFIG[data.type]) {
                typeSelect.value = data.type;
                hasParams = true;
            }

            const p = data.params || {};
            Object.keys(p).forEach(key => {
                if (p[key] === undefined || p[key] === null) return;
                paramValues[key] = p[key];
                hasParams = true;
            });

            if (hasParams) {
                renderParamFields();
                // Автоматически открываем настройки, если распознан тип или параметры
                paramsPanel.classList.add('active');
            }

        } catch (err) {
            loadingMsg.remove();
            addChatMessage(`Ошибка: ${err.message}`, 'bot');
            if (typeof showNotification === 'function') showNotification(err.message, "error");
        } finally {
            btnParse.disabled = false;
            promptInput.focus();
        }
    }

    btnParse.addEventListener('click', sendMessage);
    promptInput.addEventListener('keypress', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendMessage();
        }
    });

    promptInput.addEventListener('input', function() {
        this.style.height = 'auto';
        this.style.height = (this.scrollHeight) + 'px';
    });

    // ==========================================
    // 5. Генерация IFC (POST /api/bim/generate) и 3D-превью (POST /api/bim/preview)
    // ==========================================
    let progressInterval;

    // collectParams — параметры формы: числа по ключам палитры + проверка
    // обязательности и диапазонов (те же, что в schemas.py генератора).
    // Возвращает { params } либо { error }.
    function collectParams() {
        const type = typeSelect.value;
        const cfg = BIM_TYPE_CONFIG[type];
        const params = {};
        const missing = [];
        const invalid = [];

        cfg.fields.forEach(field => {
            const raw = String(fieldValue(field)).trim().replace(',', '.');
            if (raw === '') {
                if (field.required) missing.push(field.key);
                return;
            }
            const value = Number(raw);
            if (!isFinite(value)) {
                invalid.push(`${field.key} — не число`);
                return;
            }
            if (value < field.min || value > field.max) {
                invalid.push(`${field.key} — ${field.min}–${field.max} мм`);
                return;
            }
            if (value === 0 && !field.allowZero) {
                if (field.required) missing.push(field.key);
                return;
            }
            params[field.key] = value;
        });

        if (missing.length) {
            return { error: `Заполните обязательные параметры: ${missing.join(', ')}` };
        }
        if (invalid.length) {
            return { error: `Проверьте диапазоны: ${invalid.join('; ')}` };
        }
        return { params };
    }

    btnGenerate.addEventListener('click', () => {
        const type = typeSelect.value;
        const collected = collectParams();
        if (collected.error) {
            if (typeof showNotification === 'function') showNotification(collected.error, "error");
            paramsPanel.classList.add('active');
            return;
        }
        const params = collected.params;

        progressContainer.classList.add('active');
        progressBar.value = 0;

        let fakeProgress = 0;
        clearInterval(progressInterval);
        progressInterval = setInterval(() => {
            if (fakeProgress < 90) {
                fakeProgress += (90 - fakeProgress) * 0.1 + 1;
                progressBar.value = fakeProgress;
            }
        }, 200);

        const xhr = new XMLHttpRequest();
        xhr.open('POST', '/api/bim/generate', true);
        xhr.setRequestHeader('Content-Type', 'application/json');
        xhr.responseType = 'blob';

        xhr.onload = async () => {
            clearInterval(progressInterval);
            progressBar.value = 100;

            if (xhr.status === 200) {
                const blob = xhr.response;
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `PV-${type}-${Date.now()}.ifc`;
                document.body.appendChild(a);
                a.click();
                a.remove();
                window.URL.revokeObjectURL(url);

                try {
                    const preview = document.getElementById('preview');
                    if (preview && preview.src && preview.src.startsWith('blob:')) {
                        window.URL.revokeObjectURL(preview.src);
                    }
                    if (preview) preview.src = '';
                    const glbRes = await fetch('/api/bim/preview', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ type, params })
                    });
                    if (glbRes.ok) {
                        const glbBlob = await glbRes.blob();
                        const glbUrl = URL.createObjectURL(glbBlob);
                        if (preview) preview.src = glbUrl;
                    }
                } catch (e) {
                    console.error("Не удалось загрузить 3D-превью", e);
                }

                if (typeof showNotification === 'function') showNotification("IFC успешно сгенерирован!", "success");

            } else {
                let errorMsg = "Ошибка генерации IFC. Проверьте параметры.";

                if (xhr.response) {
                    try {
                        const text = await xhr.response.text();
                        const json = JSON.parse(text);
                        if (json.error) errorMsg = json.error;
                        else if (json.detail) {
                            if (Array.isArray(json.detail)) errorMsg = json.detail[0].msg || "Недопустимые параметры";
                            else errorMsg = json.detail;
                        }
                    } catch (e) {}
                }

                if (typeof showNotification === 'function') showNotification(errorMsg, "error");
            }

            setTimeout(() => {
                progressContainer.classList.remove('active');
                progressBar.value = 0;
            }, 1000);
        };

        xhr.onerror = () => {
            clearInterval(progressInterval);
            if (typeof showNotification === 'function') showNotification("Сетевая ошибка. Сервер недоступен.", "error");
            progressContainer.classList.remove('active');
            progressBar.value = 0;
        };

        xhr.send(JSON.stringify({ type, params }));
    });
});




