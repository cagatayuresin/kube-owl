/**
 * KubeOps Agent — Backend API İstemcisi
 * Tüm backend API çağrıları bu modül üzerinden yapılır.
 */

const API_BASE = '/api';

/**
 * Genel fetch wrapper — hata yönetimi ve JSON parse dahil.
 */
async function apiFetch(url, options = {}) {
    try {
        const response = await fetch(`${API_BASE}${url}`, {
            headers: {
                'Accept': 'application/json',
                ...(options.headers || {}),
            },
            ...options,
        });

        if (!response.ok) {
            let errorDetail = `HTTP ${response.status}`;
            try {
                const errorData = await response.json();
                errorDetail = errorData.detail || errorDetail;
            } catch {
                // JSON parse edilemediyse status text kullan
                errorDetail = response.statusText || errorDetail;
            }
            throw new Error(errorDetail);
        }

        return await response.json();
    } catch (error) {
        if (error.name === 'TypeError' && error.message.includes('fetch')) {
            throw new Error('Sunucuya bağlanılamadı. Backend çalışıyor mu?');
        }
        throw error;
    }
}

// ═══════════ DOKÜMAN API ═══════════

/**
 * Doküman dosyası yükler ve indexler.
 * @param {File} file — Yüklenecek dosya
 * @param {string} provider — Embedding provider ('ollama' veya 'gemini')
 * @returns {Promise<Object>} — Doküman bilgileri
 */
async function uploadDocument(file, provider) {
    const formData = new FormData();
    formData.append('file', file);

    const providerParam = provider ? `?provider=${provider}` : '';

    const response = await fetch(`${API_BASE}/documents/upload${providerParam}`, {
        method: 'POST',
        body: formData,
    });

    if (!response.ok) {
        let errorDetail = `HTTP ${response.status}`;
        try {
            const errorData = await response.json();
            errorDetail = errorData.detail || errorDetail;
        } catch {}
        throw new Error(errorDetail);
    }

    return await response.json();
}

/**
 * Yüklü dokümanların listesini getirir.
 * @returns {Promise<Object>} — {documents: [...], total: N}
 */
async function listDocuments() {
    return apiFetch('/documents');
}

/**
 * Tek bir dokümanın detayını getirir.
 * @param {string} docId — Doküman ID'si
 * @returns {Promise<Object>}
 */
async function getDocument(docId) {
    return apiFetch(`/documents/${docId}`);
}

/**
 * Bir dokümanı siler.
 * @param {string} docId — Silinecek doküman ID'si
 * @returns {Promise<Object>}
 */
async function deleteDocument(docId) {
    return apiFetch(`/documents/${docId}`, { method: 'DELETE' });
}

/**
 * Doküman içeriğini getirir.
 */
async function getDocumentContent(docId) {
    return apiFetch(`/documents/content/${docId}`);
}

/**
 * Doküman içeriğini günceller.
 */
async function updateDocumentContent(docId, content) {
    return apiFetch(`/documents/content/${docId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content: content })
    });
}

// ═══════════ AJAN API ═══════════

/**
 * Ajana soru sorar (senkron, tüm yanıtı bekler).
 * @param {string} query — Kullanıcı sorusu
 * @param {string} provider — LLM provider ('ollama' veya 'gemini')
 * @param {string|null} sessionId — Çok turlu konuşma session ID
 * @returns {Promise<Object>} — {answer, steps, sources, provider, model, duration_ms, session_id, agent_mode}
 */
async function queryAgent(query, provider, sessionId = null) {
    return apiFetch('/agent/query', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            query: query,
            provider: provider || null,
            session_id: sessionId || null,
        }),
    });
}

/**
 * Belirli bir Ollama modeliyle ajana soru sorar (karşılaştırma modu için).
 * @param {string} query — Kullanıcı sorusu
 * @param {string} provider — LLM provider
 * @param {string} ollamaModel — Ollama model adı (gpt-oss:120b-cloud vb.)
 * @param {string|null} sessionId — Session ID
 * @returns {Promise<Object>}
 */
async function queryAgentWithModel(query, provider, ollamaModel, sessionId = null) {
    return apiFetch('/agent/query', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            query: query,
            provider: provider || null,
            session_id: sessionId || null,
            ollama_model: ollamaModel || null,
        }),
    });
}

/**
 * SSE üzerinden ajana soru sorar — her adım gerçek zamanlı gelir.
 * @param {string} query — Kullanıcı sorusu
 * @param {string} provider — LLM provider
 * @param {string|null} sessionId — Session ID
 * @param {function} onEvent — Her SSE event için callback: (eventData) => void
 * @returns {function} — Bağlantıyı kapatmak için çağrılacak cleanup fonksiyonu
 */
function streamQuery(query, provider, sessionId, onEvent) {
    const body = JSON.stringify({
        query: query,
        provider: provider || null,
        session_id: sessionId || null,
    });

    // EventSource POST için fetch+ReadableStream kullanıyoruz
    const controller = new AbortController();

    fetch(`${API_BASE}/agent/query/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: body,
        signal: controller.signal,
    }).then(async (response) => {
        if (!response.ok) {
            onEvent({ type: 'error', message: `HTTP ${response.status}` });
            return;
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
            const { value, done } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop(); // Son yarım satırı buffer'da tut

            for (const line of lines) {
                if (line.startsWith('data: ')) {
                    try {
                        const data = JSON.parse(line.slice(6));
                        onEvent(data);
                    } catch (e) {
                        console.warn('SSE parse hatası:', e, line);
                    }
                }
            }
        }
    }).catch((err) => {
        if (err.name !== 'AbortError') {
            onEvent({ type: 'error', message: err.message });
        }
    });

    // Cleanup fonksiyonu
    return () => controller.abort();
}

/**
 * Aktif konuşma session'larını listeler.
 */
async function listSessions() {
    return apiFetch('/agent/sessions');
}

/**
 * Bir session'ın konuşma geçmişini temizler.
 * @param {string} sessionId
 */
async function clearSession(sessionId) {
    return apiFetch(`/agent/sessions/${sessionId}`, { method: 'DELETE' });
}

// ═══════════ SİSTEM API ═══════════

/**
 * Sistem sağlık durumunu kontrol eder.
 * @returns {Promise<Object>}
 */
async function checkHealth() {
    return apiFetch('/health');
}

/**
 * Mevcut konfigürasyonu getirir.
 * @returns {Promise<Object>}
 */
async function getConfig() {
    return apiFetch('/config');
}

/**
 * Ham ayarları (form için) getirir.
 * @returns {Promise<Object>}
 */
async function getRawConfig() {
    return apiFetch('/config/raw');
}

/**
 * Yeni ayarları kaydeder.
 * @param {Object} data 
 * @returns {Promise<Object>}
 */
async function updateConfig(data) {
    return apiFetch('/config/update', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    });
}

/**
 * Kullanılabilir LLM provider'larını listeler.
 * @returns {Promise<Object>}
 */
async function getProviders() {
    return apiFetch('/config/providers');
}

/**
 * Kubernetes bağlantı durumunu kontrol eder.
 * @returns {Promise<Object>}
 */
async function getK8sStatus() {
    return apiFetch('/config/k8s-status');
}

// ═══════════ SSH API ═══════════

async function listSshSessions() {
    return apiFetch('/k8s/sessions');
}

async function addSshSession(sessionData) {
    return apiFetch('/k8s/sessions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(sessionData)
    });
}

async function deleteSshSession(sessionId) {
    return apiFetch(`/k8s/sessions/${sessionId}`, { method: 'DELETE' });
}

async function setActiveSshSession(sessionId) {
    return apiFetch('/k8s/sessions/active', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sessionId || null })
    });
}

// ═══════════ EVAL API ═══════════

/**
 * UI'dan gelen cevapları promptfoo'ya geçirir — yeniden API çağrısı YAPMAZ.
 * @param {string} query — Kullanıcının sorusu
 * @param {Object} answers — { "gpt-oss:120b-cloud": "cevap metni", ... }
 * @returns {Promise<{ok: boolean, url: string|null, error: string|null}>}
 */
async function runDynamicEval(query, answers, latencies) {
    return apiFetch('/eval/dynamic', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query, answers: answers || null, latencies: latencies || null }),
    });
}

/**
 * promptfoo view server'ını başlatır ve URL döndürür (önceki sonuçlar için).
 * @returns {Promise<{ok: boolean, url: string|null, error: string|null}>}
 */
async function startPromptfooView() {
    return apiFetch('/eval/view', { method: 'POST' });
}

// ═══════════ TERMINAL API ═══════════

async function executeTerminalCommand(command) {
    return apiFetch('/terminal/execute', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ command: command })
    });
}
