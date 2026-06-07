/**
 * KubeOwl v2 — Sohbet UI
 * Streaming SSE desteği, session yönetimi, çok ajanlı mod göstergesi.
 */

let isAgentThinking = false;
let _streamCleanup = null;

// ─── 3 Model Karşılaştırma Modu ─────────────────────────────────────────────

const COMPARE_MODELS = [
    { label: 'GPT-OSS 120B', model: 'gpt-oss:120b-cloud', color: '#3b82f6' },
    { label: 'Gemma3 4B',    model: 'gemma3:4b-cloud',    color: '#f59e0b' },
    { label: 'Nemotron-3',   model: 'nemotron-3-super:cloud', color: '#10b981' },
];

function handleCompareToggle(event) {
    const checkbox = document.getElementById('compare-toggle');
    const streamToggle = document.getElementById('streaming-toggle');
    if (checkbox.checked) {
        // Karşılaştırma açıkken streaming'i kapat
        if (streamToggle) streamToggle.checked = false;
    }
}

async function handleComparisonSend(message, sessionId) {
    const container = document.getElementById('chat-messages');
    removeThinking();

    // Her karşılaştırmaya benzersiz prefix — duplicate ID sorununu önler
    const cmpId = 'cmp-' + Date.now();

    const msgEl = document.createElement('div');
    msgEl.className = 'kubeops-message agent compare';

    const colsHtml = COMPARE_MODELS.map((m, i) => `
        <div class="column">
            <div class="kubeops-compare-card" style="border-top:3px solid ${m.color}">
                <div class="kubeops-compare-header" style="color:${m.color}">
                    <i class="ti ti-robot"></i> ${m.label}
                    <span class="kubeops-compare-model">${m.model}</span>
                </div>
                <div class="kubeops-compare-body" id="${cmpId}-body-${i}">
                    <div class="kubeops-thinking" style="justify-content:center;padding:1rem 0">
                        <div class="kubeops-thinking-dots"><span></span><span></span><span></span></div>
                        <span style="font-size:0.8rem;color:#888;margin-left:8px">Yanıt bekleniyor...</span>
                    </div>
                </div>
                <div class="kubeops-compare-meta" id="${cmpId}-meta-${i}"></div>
            </div>
        </div>
    `).join('');

    msgEl.innerHTML = `
        <div class="kubeops-message-avatar"><i class="ti ti-brand-kubernetes"></i></div>
        <div class="kubeops-message-content" style="width:100%;max-width:100%">
            <div style="margin-bottom:10px;display:flex;align-items:center;gap:10px;flex-wrap:wrap">
                <span class="kubeops-mode-badge multi">
                    <i class="ti ti-layout-columns"></i> 3 Model Karşılaştırması
                </span>
                <button class="kubeops-promptfoo-btn" onclick="openDynamicEval(this)" data-query="${escapeAttr(message)}" title="Bu soruyu promptfoo ile analiz et — 3 modeli karşılaştırır ve resmi rapor üretir">
                    <i class="ti ti-chart-bar"></i> Promptfoo Analizi Yap
                </button>
            </div>
            <div class="columns is-variable is-2 kubeops-compare-columns">
                ${colsHtml}
            </div>
        </div>
    `;
    container.appendChild(msgEl);
    scrollToBottom();

    // Toplanan cevaplar ve latency'ler — buton tıklandığında promptfoo'ya gönderilecek
    const capturedAnswers = {};
    const capturedLatencies = {};

    const promises = COMPARE_MODELS.map(async (m, i) => {
        try {
            const result = await queryAgentWithModel(message, 'ollama-cloud', m.model, sessionId);
            capturedAnswers[m.model] = result.answer || null;
            capturedLatencies[m.model] = result.duration_ms || 0;

            const bodyEl = document.getElementById(`${cmpId}-body-${i}`);
            const metaEl = document.getElementById(`${cmpId}-meta-${i}`);
            if (bodyEl) {
                bodyEl.innerHTML = `<div class="content kubeops-compare-answer">${formatAnswerText(result.answer)}</div>`;
            }
            if (metaEl && result.duration_ms) {
                metaEl.innerHTML = `<i class="ti ti-clock"></i> ${(result.duration_ms / 1000).toFixed(1)}s`;
            }
        } catch (err) {
            capturedAnswers[m.model] = null;
            capturedLatencies[m.model] = 0;
            const bodyEl = document.getElementById(`${cmpId}-body-${i}`);
            if (bodyEl) {
                bodyEl.innerHTML = `<span class="kubeops-compare-error"><i class="ti ti-alert-circle"></i> ${escapeHtml(err.message)}</span>`;
            }
        }
        scrollToBottom();
    });

    await Promise.all(promises);

    // Cevaplar hazır — butona yaz
    const promptfooBtn = msgEl.querySelector('.kubeops-promptfoo-btn');
    if (promptfooBtn) {
        promptfooBtn.setAttribute('data-answers', JSON.stringify(capturedAnswers));
        promptfooBtn.setAttribute('data-latencies', JSON.stringify(capturedLatencies));
    }
}

// ─── Mesaj Ekleme ───────────────────────────────────────────────────────────

function addUserMessage(message) {
    const container = document.getElementById('chat-messages');
    hideWelcome();

    const msgEl = document.createElement('div');
    msgEl.className = 'kubeops-message user';
    msgEl.innerHTML = `
        <div class="kubeops-message-avatar"><i class="ti ti-user"></i></div>
        <div class="kubeops-message-content">${escapeHtml(message)}</div>
    `;
    container.appendChild(msgEl);
    scrollToBottom();
}

function addAgentMessage(data) {
    const container = document.getElementById('chat-messages');
    removeThinking();

    const msgEl = document.createElement('div');
    msgEl.className = 'kubeops-message agent';

    // Çok ajanlı mod rozeti
    const modeBadge = data.agent_mode === 'multi-agent'
        ? `<span class="kubeops-mode-badge multi"><i class="ti ti-users"></i> Çok Ajanlı</span>`
        : `<span class="kubeops-mode-badge single"><i class="ti ti-robot"></i> Tekil Ajan</span>`;

    // Steps
    let stepsHtml = '';
    if (data.steps && data.steps.length > 0) {
        const stepsListHtml = data.steps.map(step => renderStep(step)).join('');
        stepsHtml = `
            <div class="kubeops-steps-container">
                <button class="kubeops-steps-toggle" onclick="toggleSteps(this)">
                    <i class="ti ti-brain"></i>
                    Düşünce Adımları (${data.steps.length} adım)
                    <i class="ti ti-chevron-down chevron"></i>
                </button>
                <div class="kubeops-steps-list">${stepsListHtml}</div>
            </div>
        `;
    }

    // Sources
    let sourcesHtml = '';
    if (data.sources && data.sources.length > 0) {
        const tags = data.sources.map(s =>
            `<span class="kubeops-source-tag"><i class="ti ti-file-text"></i> ${escapeHtml(s)}</span>`
        ).join('');
        sourcesHtml = `
            <div class="kubeops-sources">
                <div class="kubeops-sources-label">Kaynaklar</div>
                ${tags}
            </div>
        `;
    }

    // Duration + session
    let metaHtml = '';
    const parts = [];
    if (data.duration_ms) parts.push(`<i class="ti ti-clock"></i> ${(data.duration_ms/1000).toFixed(1)}s`);
    if (data.model || data.provider) parts.push(data.model || data.provider);
    if (data.session_id) parts.push(`<i class="ti ti-messages"></i> ${escapeHtml(data.session_id)}`);
    if (parts.length) {
        metaHtml = `<div class="kubeops-duration">${parts.join(' &bull; ')}</div>`;
    }

    msgEl.innerHTML = `
        <div class="kubeops-message-avatar"><i class="ti ti-brand-kubernetes"></i></div>
        <div class="kubeops-message-content">
            <div style="margin-bottom:6px">${modeBadge}</div>
            ${stepsHtml}
            <div class="kubeops-answer-text content" style="color:#e0e0e0;font-size:0.95rem">
                ${formatAnswerText(data.answer)}
            </div>
            ${sourcesHtml}
            ${metaHtml}
        </div>
    `;
    container.appendChild(msgEl);
    scrollToBottom();
}

/** Streaming modunda gerçek zamanlı adımları gösteren mesaj baloncuğu oluşturur. */
function createStreamingMessage() {
    const container = document.getElementById('chat-messages');
    removeThinking();

    const msgEl = document.createElement('div');
    msgEl.className = 'kubeops-message agent';
    msgEl.id = 'streaming-message';
    msgEl.innerHTML = `
        <div class="kubeops-message-avatar"><i class="ti ti-brand-kubernetes"></i></div>
        <div class="kubeops-message-content">
            <div id="streaming-steps" style="margin-bottom:8px"></div>
            <div id="streaming-answer" class="kubeops-answer-text content"
                 style="color:#e0e0e0;font-size:0.95rem;min-height:1.2em"></div>
        </div>
    `;
    container.appendChild(msgEl);
    scrollToBottom();
    return msgEl;
}

/** Streaming sırasında bir adım ekler. */
function appendStreamingStep(eventData) {
    const stepsEl = document.getElementById('streaming-steps');
    if (!stepsEl) return;

    const step = {};
    if (eventData.type === 'thought') {
        step.type = 'thought';
        step.content = eventData.content;
    } else if (eventData.type === 'action') {
        step.type = 'action';
        step.tool = eventData.tool;
        step.input = eventData.input || '';
        step.output = '';
    } else if (eventData.type === 'observation') {
        step.type = 'observation';
        step.content = eventData.content;
    } else {
        return;
    }

    // Eğer henüz container yoksa oluştur
    let container = stepsEl.querySelector('.kubeops-steps-container');
    if (!container) {
        container = document.createElement('div');
        container.className = 'kubeops-steps-container';
        container.innerHTML = `
            <button class="kubeops-steps-toggle open" onclick="toggleSteps(this)">
                <i class="ti ti-brain"></i> Ajan Düşünüyor...
                <i class="ti ti-chevron-down chevron"></i>
            </button>
            <div class="kubeops-steps-list visible"></div>
        `;
        stepsEl.appendChild(container);
    }

    const list = container.querySelector('.kubeops-steps-list');
    const div = document.createElement('div');
    div.innerHTML = renderStep(step);
    list.appendChild(div.firstElementChild);
    scrollToBottom();
}

/** Streaming tamamlandığında yanıtı gösterir. */
function finalizeStreamingMessage(answer, data) {
    const answerEl = document.getElementById('streaming-answer');
    if (answerEl) {
        answerEl.innerHTML = formatAnswerText(answer);
    }

    // Adım container başlığını güncelle
    const toggle = document.querySelector('#streaming-steps .kubeops-steps-toggle');
    if (toggle) {
        const count = document.querySelectorAll('#streaming-steps .kubeops-step').length;
        toggle.innerHTML = `
            <i class="ti ti-brain"></i> Düşünce Adımları (${count} adım)
            <i class="ti ti-chevron-down chevron"></i>
        `;
    }

    // Mod rozeti ekle
    if (data && data.session_id) {
        const msgContent = document.querySelector('#streaming-message .kubeops-message-content');
        if (msgContent) {
            const meta = document.createElement('div');
            meta.className = 'kubeops-duration';
            meta.innerHTML = `<i class="ti ti-messages"></i> ${escapeHtml(data.session_id)}`;
            msgContent.appendChild(meta);
        }
    }

    document.getElementById('streaming-message')?.removeAttribute('id');
    scrollToBottom();
}

function addErrorMessage(errorText) {
    const container = document.getElementById('chat-messages');
    removeThinking();
    // streaming varsa temizle
    document.getElementById('streaming-message')?.remove();

    const msgEl = document.createElement('div');
    msgEl.className = 'kubeops-message agent';
    msgEl.innerHTML = `
        <div class="kubeops-message-avatar" style="border-color:var(--accent-red);color:var(--accent-red)">
            <i class="ti ti-alert-circle"></i>
        </div>
        <div class="kubeops-message-content" style="border-color:var(--accent-red)">
            <strong>Hata:</strong> ${escapeHtml(errorText)}
        </div>
    `;
    container.appendChild(msgEl);
    scrollToBottom();
}

// ─── Step Render ─────────────────────────────────────────────────────────────

function renderStep(step) {
    const type = step.type || 'action';
    let icon, label, content;

    switch (type) {
        case 'thought':
            icon = 'ti-bulb';
            label = 'Düşünce';
            content = escapeHtml(step.content || '');
            break;
        case 'action':
            icon = 'ti-tool';
            label = `Araç: ${escapeHtml(step.tool || 'unknown')}`;
            content = (step.input ? `<div><strong>Girdi:</strong> ${escapeHtml(step.input)}</div>` : '')
                    + (step.output ? `<pre>${escapeHtml(step.output)}</pre>` : '');
            break;
        case 'observation':
            icon = 'ti-eye';
            label = 'Gözlem';
            content = step.content ? `<pre>${escapeHtml(step.content)}</pre>` : '';
            break;
        default:
            icon = 'ti-info-circle';
            label = type;
            content = escapeHtml(step.content || JSON.stringify(step));
    }

    return `
        <div class="kubeops-step ${type}">
            <div class="kubeops-step-icon"><i class="ti ${icon}"></i></div>
            <div class="kubeops-step-content">
                <div class="kubeops-step-label">${label}</div>
                <div class="kubeops-step-text">${content}</div>
            </div>
        </div>
    `;
}

function toggleSteps(button) {
    button.classList.toggle('open');
    button.nextElementSibling.classList.toggle('visible');
}

// ─── UI Yardımcıları ──────────────────────────────────────────────────────────

function showThinking() {
    const container = document.getElementById('chat-messages');
    const thinkingEl = document.createElement('div');
    thinkingEl.className = 'kubeops-message agent';
    thinkingEl.id = 'thinking-indicator';
    thinkingEl.innerHTML = `
        <div class="kubeops-message-avatar"><i class="ti ti-brand-kubernetes"></i></div>
        <div class="kubeops-thinking">
            <div class="kubeops-thinking-dots"><span></span><span></span><span></span></div>
            <span class="kubeops-thinking-text">Düşünüyorum...</span>
        </div>
    `;
    container.appendChild(thinkingEl);
    scrollToBottom();
}

function removeThinking() {
    document.getElementById('thinking-indicator')?.remove();
}

function hideWelcome() {
    const el = document.getElementById('welcome-message');
    if (el) el.style.display = 'none';
}

function scrollToBottom() {
    const container = document.getElementById('chat-messages');
    requestAnimationFrame(() => { container.scrollTop = container.scrollHeight; });
}

function formatAnswerText(text) {
    if (!text) return '';
    try {
        if (typeof marked !== 'undefined') return marked.parse(text);
        return escapeHtml(text).replace(/\n/g, '<br>');
    } catch {
        return escapeHtml(text).replace(/\n/g, '<br>');
    }
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// ─── Mesaj Gönderme ───────────────────────────────────────────────────────────

async function handleSend() {
    const input = document.getElementById('chat-input');
    const sendBtn = document.getElementById('send-button');
    const message = input.value.trim();
    if (!message || isAgentThinking) return;

    isAgentThinking = true;
    input.value = '';
    input.style.height = 'auto';
    sendBtn.disabled = true;

    addUserMessage(message);

    const provider = document.getElementById('provider-select')?.value || null;
    const sessionId = document.getElementById('session-id-input')?.value?.trim() || null;
    const useStreaming = document.getElementById('streaming-toggle')?.checked ?? false;
    const useComparison = document.getElementById('compare-toggle')?.checked ?? false;

    try {
        if (useComparison) {
            showThinking();
            await handleComparisonSend(message, sessionId);
        } else if (useStreaming) {
            await handleStreamingSend(message, provider, sessionId);
        } else {
            showThinking();
            const result = await queryAgent(message, provider, sessionId);
            addAgentMessage(result);
        }
    } catch (error) {
        addErrorMessage(error.message);
    } finally {
        isAgentThinking = false;
        sendBtn.disabled = false;
        input.focus();
    }
}

async function handleStreamingSend(message, provider, sessionId) {
    createStreamingMessage();

    let finalAnswer = '';
    let finalData = { session_id: sessionId };

    await new Promise((resolve, reject) => {
        const cleanup = streamQuery(message, provider, sessionId, (eventData) => {
            switch (eventData.type) {
                case 'start':
                    break;
                case 'thought':
                case 'action':
                case 'observation':
                    appendStreamingStep(eventData);
                    break;
                case 'answer':
                    finalAnswer = eventData.content || '';
                    break;
                case 'done':
                    finalData = { ...finalData, ...eventData };
                    finalizeStreamingMessage(finalAnswer, finalData);
                    resolve();
                    break;
                case 'error':
                    reject(new Error(eventData.message || 'Streaming hatası'));
                    break;
            }
        });
        _streamCleanup = cleanup;
    });
}

function escapeAttr(str) {
    return (str || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;');
}

async function openDynamicEval(btn) {
    const query = btn.getAttribute('data-query');
    if (!query) return;

    // UI'dan yakalanan cevap ve latency'leri al
    let answers = null;
    let latencies = null;
    try {
        const rawA = btn.getAttribute('data-answers');
        if (rawA) answers = JSON.parse(rawA);
        const rawL = btn.getAttribute('data-latencies');
        if (rawL) latencies = JSON.parse(rawL);
    } catch (_) {}

    const hasAnswers = answers && Object.keys(answers).length > 0;
    const original = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = hasAnswers
        ? '<i class="ti ti-loader-2 ti-spin"></i> Assertion çalıştırılıyor...'
        : '<i class="ti ti-loader-2 ti-spin"></i> Analiz yapılıyor (~30-90 sn)...';

    try {
        const result = await runDynamicEval(query, answers, latencies);
        if (result.ok && result.url) {
            // Timestamp ile her seferinde yeni sekme aç (eski tab cache'ini atla)
            window.open(result.url + '?t=' + Date.now(), '_blank');
            btn.innerHTML = '<i class="ti ti-external-link"></i> Rapor Açıldı';
            setTimeout(() => {
                btn.innerHTML = original;
                btn.disabled = false;
            }, 4000);
        } else {
            btn.innerHTML = '<i class="ti ti-alert-circle"></i> ' + escapeHtml(result.error || 'Hata');
            btn.style.borderColor = 'var(--accent-red)';
            btn.style.color = 'var(--accent-red)';
            setTimeout(() => {
                btn.innerHTML = original;
                btn.style.borderColor = '';
                btn.style.color = '';
                btn.disabled = false;
            }, 5000);
        }
    } catch (err) {
        btn.innerHTML = '<i class="ti ti-alert-circle"></i> Bağlanamadı';
        setTimeout(() => {
            btn.innerHTML = original;
            btn.disabled = false;
        }, 3000);
    }
}

function sendSuggestion(message) {
    const input = document.getElementById('chat-input');
    input.value = message;
    handleSend();
}
