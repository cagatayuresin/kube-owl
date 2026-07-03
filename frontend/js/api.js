/**
 * KubeOwl — backend API client.
 * All backend API calls go through this module.
 */

const API_BASE = '/api';

/**
 * Generic fetch wrapper with error handling and JSON parsing.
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
                // Fall back to the status text when the body is not JSON.
                errorDetail = response.statusText || errorDetail;
            }
            throw new Error(errorDetail);
        }

        return await response.json();
    } catch (error) {
        if (error.name === 'TypeError' && error.message.includes('fetch')) {
            throw new Error('Could not reach the server. Is the backend running?');
        }
        throw error;
    }
}

// ═══════════ DOCUMENT API ═══════════

/**
 * Upload a document file and index it.
 * @param {File} file — The file to upload
 * @param {string} provider — Embedding provider
 * @returns {Promise<Object>} — The document catalog entry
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
 * List the uploaded documents.
 * @returns {Promise<Object>} — {documents: [...], total: N}
 */
async function listDocuments() {
    return apiFetch('/documents');
}

/**
 * Fetch a single document's details.
 * @param {string} docId — The document ID
 * @returns {Promise<Object>}
 */
async function getDocument(docId) {
    return apiFetch(`/documents/${docId}`);
}

/**
 * Delete a document.
 * @param {string} docId — The ID of the document to delete
 * @returns {Promise<Object>}
 */
async function deleteDocument(docId) {
    return apiFetch(`/documents/${docId}`, { method: 'DELETE' });
}

/**
 * Fetch a document's text content.
 */
async function getDocumentContent(docId) {
    return apiFetch(`/documents/content/${docId}`);
}

/**
 * Update a document's text content.
 */
async function updateDocumentContent(docId, content) {
    return apiFetch(`/documents/content/${docId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content: content })
    });
}

// ═══════════ AGENT API ═══════════

/**
 * Ask the agent a question (synchronous; waits for the full answer).
 * @param {string} query — The user's question
 * @param {string} provider — LLM provider
 * @param {string|null} sessionId — Session ID for multi-turn conversations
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
 * Ask the agent a question over SSE — each step arrives in real time.
 * @param {string} query — The user's question
 * @param {string} provider — LLM provider
 * @param {string|null} sessionId — Session ID
 * @param {function} onEvent — Callback invoked per SSE event: (eventData) => void
 * @returns {function} — Cleanup function that closes the connection
 */
function streamQuery(query, provider, sessionId, onEvent) {
    const body = JSON.stringify({
        query: query,
        provider: provider || null,
        session_id: sessionId || null,
    });

    // EventSource cannot POST, so we use fetch + ReadableStream.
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
            buffer = lines.pop(); // Keep the trailing partial line in the buffer.

            for (const line of lines) {
                if (line.startsWith('data: ')) {
                    try {
                        const data = JSON.parse(line.slice(6));
                        onEvent(data);
                    } catch (e) {
                        console.warn('SSE parse error:', e, line);
                    }
                }
            }
        }
    }).catch((err) => {
        if (err.name !== 'AbortError') {
            onEvent({ type: 'error', message: err.message });
        }
    });

    // Cleanup function.
    return () => controller.abort();
}

/**
 * List the active conversation sessions.
 */
async function listSessions() {
    return apiFetch('/agent/sessions');
}

/**
 * Clear a session's conversation history.
 * @param {string} sessionId
 */
async function clearSession(sessionId) {
    return apiFetch(`/agent/sessions/${sessionId}`, { method: 'DELETE' });
}

// ═══════════ SYSTEM API ═══════════

/**
 * Check service health.
 * @returns {Promise<Object>}
 */
async function checkHealth() {
    return apiFetch('/health');
}

/**
 * Fetch the current configuration summary.
 * @returns {Promise<Object>}
 */
async function getConfig() {
    return apiFetch('/config');
}

/**
 * Fetch the raw settings (for the settings form).
 * @returns {Promise<Object>}
 */
async function getRawConfig() {
    return apiFetch('/config/raw');
}

/**
 * Save new settings.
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
 * List the available LLM providers.
 * @returns {Promise<Object>}
 */
async function getProviders() {
    return apiFetch('/config/providers');
}

/**
 * Check the Kubernetes connection status.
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

// ═══════════ TERMINAL API ═══════════

async function executeTerminalCommand(command) {
    return apiFetch('/terminal/execute', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ command: command })
    });
}
