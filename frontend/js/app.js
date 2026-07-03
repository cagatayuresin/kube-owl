/**
 * KubeOwl — main application.
 * Bootstrapping, global state, event listeners, and the notification system.
 */

// ═══════════ THEME MANAGEMENT ═══════════

function initTheme() {
    const saved = localStorage.getItem('kubeowl-theme') || 'dark';
    applyTheme(saved);
}

function applyTheme(mode) {
    const body = document.body;
    const icon = document.getElementById('theme-icon');
    if (mode === 'light') {
        body.classList.add('light');
        if (icon) { icon.className = 'ti ti-sun'; }
    } else {
        body.classList.remove('light');
        if (icon) { icon.className = 'ti ti-moon'; }
    }
    localStorage.setItem('kubeowl-theme', mode);
}

function toggleTheme() {
    const isLight = document.body.classList.contains('light');
    applyTheme(isLight ? 'dark' : 'light');
}

// ═══════════ BOOTSTRAP ═══════════

document.addEventListener('DOMContentLoaded', async () => {
    console.log('Starting KubeOwl...');

    // Apply the saved theme preference.
    initTheme();

    // Wire up event listeners.
    initEventListeners();

    // Initialize the file-upload area.
    initFileUpload();

    // Fetch the initial data in parallel.
    await Promise.allSettled([
        loadDocuments(),
        loadK8sStatus(),
        loadConfig(),
    ]);

    console.log('KubeOwl is ready!');
});

// ═══════════ EVENT LISTENERS ═══════════

function initEventListeners() {
    const chatInput = document.getElementById('chat-input');

    // Enter sends the message (Shift+Enter inserts a newline).
    chatInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            handleSend();
        }
    });

    // Auto-resize the textarea.
    chatInput.addEventListener('input', () => {
        chatInput.style.height = 'auto';
        chatInput.style.height = Math.min(chatInput.scrollHeight, 120) + 'px';
    });

    // Provider change.
    document.getElementById('provider-select').addEventListener('change', (e) => {
        const provider = e.target.value;
        showNotification(`Provider changed: ${provider}`, 'info');
    });

    // Open the SSH modal.
    document.getElementById('k8s-settings-btn').addEventListener('click', () => {
        document.getElementById('ssh-modal').classList.add('is-active');
        refreshSshSessionsList();
    });

    // Config modal tabs.
    const tabs = document.querySelectorAll('#config-tabs li');
    tabs.forEach(tab => {
        tab.addEventListener('click', () => {
            tabs.forEach(t => t.classList.remove('is-active'));
            tab.classList.add('is-active');
            const target = tab.dataset.target;
            document.querySelectorAll('.config-tab-content').forEach(content => {
                content.classList.add('is-hidden');
            });
            document.getElementById(target).classList.remove('is-hidden');
        });
    });

    // Terminal input.
    const termInput = document.getElementById('terminal-input');
    if (termInput) {
        termInput.addEventListener('keydown', handleTerminalKeydown);
    }
}

// ═══════════ CONFIGURATION ═══════════

async function loadConfig() {
    try {
        const config = await getConfig();

        // Sync the provider dropdown.
        const select = document.getElementById('provider-select');
        if (config.default_provider) {
            select.value = config.default_provider;
        }

        // The terminal button is only shown when the backend enables it.
        const terminalNavItem = document.getElementById('terminal-nav-item');
        if (terminalNavItem) {
            terminalNavItem.style.display = config.enable_terminal ? '' : 'none';
        }
    } catch (error) {
        console.warn('Could not load the config:', error);
    }
}

// ═══════════ NOTIFICATION SYSTEM ═══════════

/**
 * Show a notification toast.
 * @param {string} message — The notification message
 * @param {string} type — 'success', 'error', 'info', 'warning'
 * @param {number} duration — Auto-dismiss delay (ms)
 */
function showNotification(message, type = 'info', duration = 4000) {
    const container = document.getElementById('notification-container');

    // Pick an icon.
    let icon;
    switch (type) {
        case 'success': icon = 'ti-check'; break;
        case 'error': icon = 'ti-alert-circle'; break;
        case 'warning': icon = 'ti-alert-triangle'; break;
        default: icon = 'ti-info-circle';
    }

    const notifEl = document.createElement('div');
    notifEl.className = `kubeops-notification ${type}`;
    notifEl.innerHTML = `
        <i class="ti ${icon}"></i>
        <span>${escapeHtml(message)}</span>
    `;

    container.appendChild(notifEl);

    // Auto-dismiss.
    setTimeout(() => {
        notifEl.style.opacity = '0';
        notifEl.style.transform = 'translateX(20px)';
        notifEl.style.transition = 'all 0.3s ease';
        setTimeout(() => notifEl.remove(), 300);
    }, duration);
}

// ═══════════ SSH MODAL LOGIC ═══════════

function closeSshModal() {
    document.getElementById('ssh-modal').classList.remove('is-active');
}

function toggleAuthType() {
    const isPassword = document.querySelector('input[name="ssh_auth"]:checked').value === 'password';
    document.getElementById('ssh-pass-field').style.display = isPassword ? 'block' : 'none';
    document.getElementById('ssh-key-field').style.display = !isPassword ? 'block' : 'none';
}

async function refreshSshSessionsList() {
    try {
        const res = await listSshSessions();
        const select = document.getElementById('ssh-session-select');

        // Keep the local option.
        select.innerHTML = '<option value="">💻 Local environment (kubeconfig)</option>';

        for (const s of res.sessions) {
            const opt = document.createElement('option');
            opt.value = s.id;
            opt.textContent = `🌐 ${s.name} (${s.username}@${s.host})`;
            select.appendChild(opt);
        }

        if (res.active_session_id) {
            select.value = res.active_session_id;
        }

        updateK8sBadge(res.active_session_id, res.sessions);

    } catch (error) {
        showNotification('Could not fetch the session list: ' + error.message, 'error');
    }
}

async function handleSessionChange() {
    const select = document.getElementById('ssh-session-select');
    const sessionId = select.value;
    try {
        await setActiveSshSession(sessionId);
        showNotification(sessionId ? 'Remote SSH connection selected.' : 'Switched back to the local connection.', 'success');
        refreshSshSessionsList();
    } catch (e) {
        showNotification('Could not select the connection: ' + e.message, 'error');
    }
}

async function saveSshSession() {
    const name = document.getElementById('ssh-name').value;
    const host = document.getElementById('ssh-host').value;
    const port = document.getElementById('ssh-port').value;
    const user = document.getElementById('ssh-user').value;
    const authType = document.querySelector('input[name="ssh_auth"]:checked').value;
    const pass = document.getElementById('ssh-pass').value;
    const keyPath = document.getElementById('ssh-key').value;

    if (!name || !host || !user) {
        showNotification('Please fill in the required fields.', 'warning');
        return;
    }

    const sessionData = {
        id: crypto.randomUUID(),
        name, host, port: parseInt(port), username: user, auth_type: authType
    };

    if (authType === 'password') sessionData.password = pass;
    else sessionData.key_path = keyPath;

    try {
        await addSshSession(sessionData);
        showNotification('SSH session saved!', 'success');
        document.getElementById('ssh-form').reset();
        refreshSshSessionsList();
    } catch (e) {
        showNotification('Could not save the session: ' + e.message, 'error');
    }
}

function updateK8sBadge(activeSessionId, sessions = []) {
    const icon = document.getElementById('k8s-status-icon');
    const text = document.getElementById('k8s-status-text');
    const btn = document.getElementById('k8s-settings-btn');

    if (activeSessionId) {
        const s = sessions.find(x => x.id === activeSessionId);
        btn.className = 'button is-small is-info kubeops-k8s-badge';
        icon.innerHTML = '<i class="ti ti-server-cog"></i>';
        text.innerHTML = `&nbsp; SSH: ${s ? s.name : 'Unknown'}`;
    } else {
        btn.className = 'button is-small is-light kubeops-k8s-badge';
        icon.innerHTML = '<i class="ti ti-device-laptop"></i>';
        text.innerHTML = '&nbsp; Local environment';
    }
}

// The k8s status badge is driven by the SSH session list.
async function loadK8sStatus() {
    refreshSshSessionsList();
}

// ═══════════ CONFIG MODAL LOGIC ═══════════

async function openConfigModal() {
    try {
        const raw = await getRawConfig();

        document.getElementById('conf-default-provider').value = raw.default_provider || 'ollama';

        // Ollama
        document.getElementById('conf-ollama-url').value = raw.ollama_base_url || '';
        document.getElementById('conf-ollama-model').value = raw.ollama_model || '';
        document.getElementById('conf-ollama-embed').value = raw.ollama_embed_model || '';

        // Gemini
        document.getElementById('conf-gemini-key').value = raw.gemini_api_key || '';
        document.getElementById('conf-gemini-model').value = raw.gemini_model || '';
        document.getElementById('conf-gemini-embed').value = raw.gemini_embed_model || '';

        // Anthropic Claude
        document.getElementById('conf-claude-key').value = raw.anthropic_api_key || '';
        document.getElementById('conf-claude-model').value = raw.anthropic_model || '';

        // OpenAI
        document.getElementById('conf-openai-key').value = raw.openai_api_key || '';
        document.getElementById('conf-openai-model').value = raw.openai_model || '';

        // Ollama Cloud
        document.getElementById('conf-ollama-cloud-url').value = raw.ollama_cloud_url || '';
        document.getElementById('conf-ollama-cloud-model').value = raw.ollama_cloud_model || '';

        document.getElementById('config-modal').classList.add('is-active');
    } catch (e) {
        showNotification('Could not fetch the settings: ' + e.message, 'error');
    }
}

function closeConfigModal() {
    document.getElementById('config-modal').classList.remove('is-active');
}

async function saveConfigToBackend() {
    const data = {
        default_provider: document.getElementById('conf-default-provider').value,
        ollama_base_url: document.getElementById('conf-ollama-url').value,
        ollama_model: document.getElementById('conf-ollama-model').value,
        ollama_embed_model: document.getElementById('conf-ollama-embed').value,
        gemini_api_key: document.getElementById('conf-gemini-key').value,
        gemini_model: document.getElementById('conf-gemini-model').value,
        gemini_embed_model: document.getElementById('conf-gemini-embed').value,
        anthropic_api_key: document.getElementById('conf-claude-key').value,
        anthropic_model: document.getElementById('conf-claude-model').value,
        openai_api_key: document.getElementById('conf-openai-key').value,
        openai_model: document.getElementById('conf-openai-model').value,
        ollama_cloud_url: document.getElementById('conf-ollama-cloud-url').value,
        ollama_cloud_model: document.getElementById('conf-ollama-cloud-model').value
    };

    try {
        await updateConfig(data);
        showNotification('System settings saved!', 'success');
        closeConfigModal();

        // Reload the config so the UI reflects the new settings.
        await loadConfig();
    } catch (e) {
        showNotification('Could not save the settings: ' + e.message, 'error');
    }
}

// ═══════════ TERMINAL LOGIC ═══════════

let terminalHistory = [];
let terminalHistoryIndex = -1;
let isTerminalRunning = false;

function openTerminal() {
    document.getElementById('terminal-modal').classList.add('is-active');
    setTimeout(() => {
        document.getElementById('terminal-input').focus();
    }, 100);
}

function closeTerminal() {
    document.getElementById('terminal-modal').classList.remove('is-active');
}

function appendToTerminal(text, isCommand = false) {
    const outDiv = document.getElementById('terminal-output');
    const newEl = document.createElement('div');
    if (isCommand) {
        newEl.innerHTML = `<span style="color: #66ccff;">$ ${escapeHtml(text)}</span>`;
    } else {
        newEl.textContent = text;
    }
    outDiv.appendChild(newEl);
    outDiv.scrollTop = outDiv.scrollHeight;
}

async function handleTerminalKeydown(e) {
    if (isTerminalRunning) {
        if (e.key === 'Enter') e.preventDefault();
        return;
    }

    if (e.key === 'Enter') {
        const cmd = e.target.value.trim();
        if (cmd) {
            if (terminalHistory[terminalHistory.length - 1] !== cmd) {
                terminalHistory.push(cmd);
            }
            terminalHistoryIndex = terminalHistory.length;

            e.target.value = '';
            appendToTerminal(cmd, true);

            if (cmd === 'clear') {
                document.getElementById('terminal-output').innerHTML = '';
                return;
            }

            isTerminalRunning = true;
            document.getElementById('terminal-input').placeholder = 'running...';

            try {
                const res = await executeTerminalCommand(cmd);
                if (res.output) {
                    appendToTerminal(res.output);
                }
            } catch (err) {
                appendToTerminal(`Error: ${err.message}`);
                console.error(err);
            } finally {
                isTerminalRunning = false;
                document.getElementById('terminal-input').placeholder = 'kubectl get pods -n default';
                document.getElementById('terminal-input').focus();
            }
        }
    } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        if (terminalHistoryIndex > 0) {
            terminalHistoryIndex--;
            e.target.value = terminalHistory[terminalHistoryIndex];
        }
    } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        if (terminalHistoryIndex < terminalHistory.length - 1) {
            terminalHistoryIndex++;
            e.target.value = terminalHistory[terminalHistoryIndex];
        } else {
            terminalHistoryIndex = terminalHistory.length;
            e.target.value = '';
        }
    }
}
