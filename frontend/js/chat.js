/**
 * KubeOwl — chat UI.
 * Streaming SSE support, session management, and the multi-agent mode badge.
 */

let isAgentThinking = false;
let _streamCleanup = null;

// ─── Message rendering ──────────────────────────────────────────────────────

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

    // Multi-agent mode badge.
    const modeBadge = data.agent_mode === 'multi-agent'
        ? `<span class="kubeops-mode-badge multi"><i class="ti ti-users"></i> Multi-agent</span>`
        : `<span class="kubeops-mode-badge single"><i class="ti ti-robot"></i> Single agent</span>`;

    // Steps
    let stepsHtml = '';
    if (data.steps && data.steps.length > 0) {
        const stepsListHtml = data.steps.map(step => renderStep(step)).join('');
        stepsHtml = `
            <div class="kubeops-steps-container">
                <button class="kubeops-steps-toggle" onclick="toggleSteps(this)">
                    <i class="ti ti-brain"></i>
                    Reasoning steps (${data.steps.length})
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
                <div class="kubeops-sources-label">Sources</div>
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

/** Create the message bubble that renders live steps in streaming mode. */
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

/** Append one step while streaming. */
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

    // Create the container on first use.
    let container = stepsEl.querySelector('.kubeops-steps-container');
    if (!container) {
        container = document.createElement('div');
        container.className = 'kubeops-steps-container';
        container.innerHTML = `
            <button class="kubeops-steps-toggle open" onclick="toggleSteps(this)">
                <i class="ti ti-brain"></i> The agent is thinking...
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

/** Render the final answer once streaming completes. */
function finalizeStreamingMessage(answer, data) {
    const answerEl = document.getElementById('streaming-answer');
    if (answerEl) {
        answerEl.innerHTML = formatAnswerText(answer);
    }

    // Update the step-container header.
    const toggle = document.querySelector('#streaming-steps .kubeops-steps-toggle');
    if (toggle) {
        const count = document.querySelectorAll('#streaming-steps .kubeops-step').length;
        toggle.innerHTML = `
            <i class="ti ti-brain"></i> Reasoning steps (${count})
            <i class="ti ti-chevron-down chevron"></i>
        `;
    }

    // Append the session badge.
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
    // Clean up any in-flight streaming bubble.
    document.getElementById('streaming-message')?.remove();

    const msgEl = document.createElement('div');
    msgEl.className = 'kubeops-message agent';
    msgEl.innerHTML = `
        <div class="kubeops-message-avatar" style="border-color:var(--accent-red);color:var(--accent-red)">
            <i class="ti ti-alert-circle"></i>
        </div>
        <div class="kubeops-message-content" style="border-color:var(--accent-red)">
            <strong>Error:</strong> ${escapeHtml(errorText)}
        </div>
    `;
    container.appendChild(msgEl);
    scrollToBottom();
}

// ─── Step rendering ─────────────────────────────────────────────────────────

function renderStep(step) {
    const type = step.type || 'action';
    let icon, label, content;

    switch (type) {
        case 'thought':
            icon = 'ti-bulb';
            label = 'Thought';
            content = escapeHtml(step.content || '');
            break;
        case 'action':
            icon = 'ti-tool';
            label = `Tool: ${escapeHtml(step.tool || 'unknown')}`;
            content = (step.input ? `<div><strong>Input:</strong> ${escapeHtml(step.input)}</div>` : '')
                    + (step.output ? `<pre>${escapeHtml(step.output)}</pre>` : '');
            break;
        case 'observation':
            icon = 'ti-eye';
            label = 'Observation';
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

// ─── UI helpers ─────────────────────────────────────────────────────────────

function showThinking() {
    const container = document.getElementById('chat-messages');
    const thinkingEl = document.createElement('div');
    thinkingEl.className = 'kubeops-message agent';
    thinkingEl.id = 'thinking-indicator';
    thinkingEl.innerHTML = `
        <div class="kubeops-message-avatar"><i class="ti ti-brand-kubernetes"></i></div>
        <div class="kubeops-thinking">
            <div class="kubeops-thinking-dots"><span></span><span></span><span></span></div>
            <span class="kubeops-thinking-text">Thinking...</span>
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

/**
 * Render agent output as sanitized HTML.
 * Markdown is parsed with marked and sanitized with DOMPurify to block
 * XSS payloads that might be injected into an LLM answer.
 */
function formatAnswerText(text) {
    if (!text) return '';
    try {
        if (typeof marked !== 'undefined' && typeof DOMPurify !== 'undefined') {
            return DOMPurify.sanitize(marked.parse(text));
        }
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

// ─── Sending messages ───────────────────────────────────────────────────────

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

    try {
        if (useStreaming) {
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
                    reject(new Error(eventData.message || 'Streaming error'));
                    break;
            }
        });
        _streamCleanup = cleanup;
    });
}

function sendSuggestion(message) {
    const input = document.getElementById('chat-input');
    input.value = message;
    handleSend();
}
