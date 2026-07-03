/**
 * KubeOwl — document management UI.
 * Document listing, upload, editing, and deletion.
 */

/**
 * Fetch the document list from the backend and render it in the sidebar.
 */
async function loadDocuments() {
    const listEl = document.getElementById('document-list');
    const emptyEl = document.getElementById('doc-empty');

    try {
        const data = await listDocuments();
        const docs = data.documents || [];

        // Remove the existing document rows (keep the empty-state element).
        listEl.querySelectorAll('.kubeops-doc-item').forEach(el => el.remove());

        if (docs.length === 0) {
            emptyEl.style.display = 'block';
            return;
        }

        emptyEl.style.display = 'none';

        docs.forEach(doc => {
            const item = createDocumentItem(doc);
            listEl.appendChild(item);
        });

    } catch (error) {
        console.error('Could not load the document list:', error);
    }
}

/**
 * Build a single document row.
 */
function createDocumentItem(doc) {
    const item = document.createElement('div');
    item.className = 'kubeops-doc-item';
    item.dataset.docId = doc.id;

    // Icon by file type.
    const iconClass = getFileIcon(doc.file_type || doc.filename);
    const fileSize = formatFileSize(doc.file_size || 0);
    const isEditable = ['.md', '.txt'].some(ext => (doc.filename || '').toLowerCase().endsWith(ext));

    item.innerHTML = `
        <i class="ti ${iconClass} kubeops-doc-icon"></i>
        <div class="kubeops-doc-info">
            <div class="kubeops-doc-name" title="${doc.filename}">${doc.filename}</div>
            <div class="kubeops-doc-meta">${doc.chunks || 0} chunks &bull; ${fileSize}</div>
        </div>
        <div class="kubeops-doc-actions">
            ${isEditable ? `<button class="kubeops-doc-edit" title="Edit" onclick="openDocEditModal('${doc.id}', '${doc.filename}')"><i class="ti ti-edit"></i></button>` : ''}
            <button class="kubeops-doc-delete" title="Delete" onclick="handleDeleteDocument('${doc.id}', '${doc.filename}')">
                <i class="ti ti-trash"></i>
            </button>
        </div>
    `;

    return item;
}

/**
 * Return the Tabler icon class for a file type.
 */
function getFileIcon(fileType) {
    if (!fileType) return 'ti-file-text';
    const type = fileType.toLowerCase().replace('.', '');
    switch (type) {
        case 'md': return 'ti-markdown';
        case 'pdf': return 'ti-file-type-pdf';
        case 'txt': return 'ti-file-text';
        default: return 'ti-file';
    }
}

/**
 * Format a byte count as a human-readable size.
 */
function formatFileSize(bytes) {
    if (bytes === 0) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
}

/**
 * Delete a document after confirmation.
 */
async function handleDeleteDocument(docId, filename) {
    if (!confirm(`Are you sure you want to delete "${filename}"?`)) {
        return;
    }

    try {
        await deleteDocument(docId);
        showNotification(`"${filename}" deleted`, 'success');
        await loadDocuments();
    } catch (error) {
        showNotification(`Delete failed: ${error.message}`, 'error');
    }
}

/**
 * Document editor modal.
 */
let currentEditDocId = null;

async function openDocEditModal(docId, filename) {
    try {
        const response = await getDocumentContent(docId);
        document.getElementById('doc-edit-filename').textContent = filename;
        document.getElementById('doc-edit-textarea').value = response.content;
        currentEditDocId = docId;
        document.getElementById('document-edit-modal').classList.add('is-active');
    } catch (error) {
        showNotification(`Could not read the document: ${error.message}`, 'error');
    }
}

function closeDocEditModal() {
    document.getElementById('document-edit-modal').classList.remove('is-active');
    currentEditDocId = null;
    document.getElementById('doc-edit-textarea').value = '';
}

async function saveDocEdit() {
    if (!currentEditDocId) return;

    const btn = document.getElementById('doc-save-btn');
    const content = document.getElementById('doc-edit-textarea').value;

    btn.classList.add('is-loading');
    try {
        await updateDocumentContent(currentEditDocId, content);
        showNotification('Document updated and the RAG index refreshed.', 'success');
        closeDocEditModal();
        await loadDocuments(); // Refresh chunk counts etc.
    } catch (error) {
        showNotification(`Save failed: ${error.message}`, 'error');
    } finally {
        btn.classList.remove('is-loading');
    }
}

/**
 * Initialize the file-upload area (click + drag-and-drop).
 */
function initFileUpload() {
    const dropzone = document.getElementById('upload-dropzone');
    const fileInput = document.getElementById('file-input');

    // Click to upload.
    dropzone.addEventListener('click', () => {
        fileInput.click();
    });

    // File selected.
    fileInput.addEventListener('change', (e) => {
        if (e.target.files.length > 0) {
            handleFileUpload(e.target.files[0]);
            fileInput.value = ''; // Reset
        }
    });

    // Drag & drop.
    dropzone.addEventListener('dragover', (e) => {
        e.preventDefault();
        dropzone.classList.add('dragover');
    });

    dropzone.addEventListener('dragleave', (e) => {
        e.preventDefault();
        dropzone.classList.remove('dragover');
    });

    dropzone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropzone.classList.remove('dragover');
        if (e.dataTransfer.files.length > 0) {
            handleFileUpload(e.dataTransfer.files[0]);
        }
    });
}

/**
 * Upload a file and index it.
 */
async function handleFileUpload(file) {
    const progressEl = document.getElementById('upload-progress');
    const statusEl = document.getElementById('upload-status');
    const dropzone = document.getElementById('upload-dropzone');

    // Client-side file type check.
    const ext = file.name.split('.').pop().toLowerCase();
    if (!['pdf', 'md', 'txt'].includes(ext)) {
        showNotification('Unsupported file format. Only .pdf, .md and .txt are accepted.', 'error');
        return;
    }

    // Size check.
    if (file.size > 10 * 1024 * 1024) {
        showNotification('The file exceeds the 10MB limit.', 'error');
        return;
    }

    // Update the UI.
    dropzone.style.display = 'none';
    progressEl.style.display = 'block';
    statusEl.textContent = `Uploading and indexing "${file.name}"...`;

    try {
        const provider = document.getElementById('provider-select').value;
        const result = await uploadDocument(file, provider);

        showNotification(
            `"${result.filename}" uploaded (${result.chunks} chunks)`,
            'success'
        );

        await loadDocuments();

    } catch (error) {
        showNotification(`Upload failed: ${error.message}`, 'error');
    } finally {
        dropzone.style.display = '';
        progressEl.style.display = 'none';
    }
}
