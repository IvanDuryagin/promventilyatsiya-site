/*
 * bim.js — логика страницы BIM-генератора (bim.html).
 * Работает в паре с script.js (тема, уведомления showNotification).
 *
 * Содержание:
 *   1. Ссылки на DOM-элементы формы и чата
 *   2. Панель параметров (шестерёнка) и переключение полей по типу детали
 *   3. Чат распознавания промпта (POST /api/bim/parse-prompt)
 *   4. Генерация IFC (POST /api/bim/generate) и 3D-превью (POST /api/bim/preview)
 */

// ==========================================
// 1. Ссылки на DOM-элементы формы и чата
// ==========================================
document.addEventListener('DOMContentLoaded', () => {
    const promptInput = document.getElementById('bim-prompt');
    const btnParse = document.getElementById('btn-parse');
    const btnGenerate = document.getElementById('btn-generate');
    const typeSelect = document.getElementById('param-type');
    const dInput = document.getElementById('param-d');
    const hInput = document.getElementById('param-h');
    const lInput = document.getElementById('param-l');
    const thicknessInput = document.getElementById('param-thickness'); // Поле толщины
    const progressContainer = document.getElementById('gen-progress');
    const progressBar = document.getElementById('progress-bar');
    const chatMessages = document.getElementById('bim-chat-messages');
    const btnToggleParams = document.getElementById('btn-toggle-params');
    const paramsPanel = document.getElementById('bim-params-panel');
    const paramHeightGroup = document.getElementById('param-height-group');

    let currentParams = {};

    // ==========================================
    // 2. Панель параметров (шестерёнка) и переключение полей по типу детали
    // ==========================================

    // Прямоугольные детали: у них есть ширина и высота (остальные — круглые, только диаметр)
    function isRectType(type) {
        return type === 'rect-duct' || type === 'rect-elbow' || type === 'rect-tee' || type === 'adapter';
    }

    // Переключение видимости панели параметров (Шестерёнка)
    btnToggleParams.addEventListener('click', () => {
        paramsPanel.classList.toggle('active');
    });

    // Обновление полей при смене типа
    function updateParamFields() {
        paramHeightGroup.style.display = isRectType(typeSelect.value) ? 'flex' : 'none';
    }
    typeSelect.addEventListener('change', updateParamFields);
    updateParamFields();

    // ==========================================
    // 3. Чат распознавания промпта (POST /api/bim/parse-prompt)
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

            // Обрабатываем параметры (даже если они частичные)
            let hasParams = false;
            let parsedType = data.type;
            const p = data.params || {};

            if (parsedType) {
                if (parsedType === 'elbow') {
                    parsedType = p.width ? 'rect-elbow' : 'round-elbow';
                } else if (parsedType === 'tee') {
                    parsedType = p.width ? 'rect-tee' : 'round-tee';
                }

                // Заполняем тип
                typeSelect.value = parsedType;
                updateParamFields();
                hasParams = true; // Тип распознан
            }

            // Заполняем поля, если ИИ их вернул
            if (p.diameter !== undefined && p.diameter !== null) {
                dInput.value = p.diameter;
                hasParams = true;
            }
            if (p.width !== undefined && p.width !== null) {
                dInput.value = p.width;
                hasParams = true;
            }
            if (p.height !== undefined && p.height !== null) {
                hInput.value = p.height;
                hasParams = true;
            }
            if (p.length !== undefined && p.length !== null) {
                lInput.value = p.length;
                hasParams = true;
            }
            if (p.thickness !== undefined && p.thickness !== null) {
                thicknessInput.value = p.thickness;
                hasParams = true;
            }

            currentParams = p;

            // Автоматически открываем настройки, если распознан хотя бы тип или параметры
            if (hasParams) {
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
    // 4. Генерация IFC (POST /api/bim/generate) и 3D-превью (POST /api/bim/preview)
    // ==========================================
    let progressInterval;

    btnGenerate.addEventListener('click', () => {
        const type = typeSelect.value;
        
        // Проверяем и корректируем толщину
        let thicknessVal = parseFloat(thicknessInput.value);
        if (isNaN(thicknessVal) || thicknessVal < 0.4 || thicknessVal > 2.0) {
            thicknessVal = 0.7;
            thicknessInput.value = 0.7;
            if (typeof showNotification === 'function') {
                showNotification("Толщина металла должна быть от 0.4 до 2.0 мм. Установлено 0.7 мм.", "info");
            }
        }

        const params = {
            thickness: thicknessVal,
            material: "galvanized"
        };

        if (isRectType(type)) {
            params.width = parseFloat(dInput.value) || 400;
            params.height = parseFloat(hInput.value) || 200;
        } else {
            params.diameter = parseFloat(dInput.value) || 315;
        }
        
        params.length = parseFloat(lInput.value) || 1500;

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
                    document.getElementById('preview').src = '';
                    const glbRes = await fetch('/api/bim/preview', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ type, params })
                    });
                    if (glbRes.ok) {
                        const glbBlob = await glbRes.blob();
                        const glbUrl = URL.createObjectURL(glbBlob);
                        document.getElementById('preview').src = glbUrl;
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