/**
 * Model Manager CRUD panel for `/viewer.html`.
 *
 * Separates Bundled Presets (read-only) from Face Scans and Imported Models
 * (mutable), and drives POST /api/models, PATCH /api/models/{id}, and
 * DELETE /api/models/{id}.  No Three.js imports and no background polling.
 */

const CATEGORY_ORDER = [
  ['preset', 'Bundled Presets'],
  ['scan', 'Face Scans'],
  ['imported', 'Imported Models'],
];

export function categoryOf(preset) {
  if (
    preset &&
    (preset.category === 'scan' || preset.category === 'imported' || preset.category === 'preset')
  ) {
    return preset.category;
  }
  const id = String(preset?.id || '');
  if (id.startsWith('scan_')) return 'scan';
  if (id.startsWith('import_')) return 'imported';
  return 'preset';
}

export function labelOf(preset) {
  return (preset && (preset.label || preset.name || preset.id)) || '';
}

async function requestJson(label, url, options = {}) {
  let response;
  try {
    response = await fetch(url, options);
  } catch (error) {
    throw new Error(`${label}: no response from server (${error.message})`);
  }
  const text = await response.text();
  let body = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      throw new Error(`${label}: non-JSON response (HTTP ${response.status})`);
    }
  }
  if (!response.ok) {
    const detail =
      body && body.detail !== undefined
        ? typeof body.detail === 'string'
          ? body.detail
          : JSON.stringify(body.detail)
        : `HTTP ${response.status}`;
    throw new Error(`${label}: ${detail}`);
  }
  return body;
}

export function createModelManager({
  getPresets,
  getCurrentId,
  isWritable,
  onSelect,
  onReload,
  onEvictCache,
}) {
  const listEl = document.getElementById('manager-list');
  const messageEl = document.getElementById('manager-message');
  const importBtn = document.getElementById('manager-import-btn');
  const fileInput = document.getElementById('manager-file-input');
  const refreshBtn = document.getElementById('manager-refresh-btn');
  const renameRow = document.getElementById('manager-rename-row');
  const renameInput = document.getElementById('manager-rename-input');
  const renameSaveBtn = document.getElementById('manager-rename-save');
  const renameCancelBtn = document.getElementById('manager-rename-cancel');

  let pendingRenameId = null;
  let busy = false;
  let flashMessage = '';
  let flashIsError = false;

  function setMessage(text, isError = false) {
    flashMessage = text || '';
    flashIsError = Boolean(isError);
    renderMessage();
  }

  function renderMessage() {
    if (!messageEl) return;
    if (flashMessage) {
      messageEl.textContent = flashMessage;
      messageEl.classList.toggle('is-error', flashIsError);
      messageEl.hidden = false;
      return;
    }
    if (!isWritable()) {
      messageEl.textContent = 'Library is read-only; import, rename and delete are disabled.';
      messageEl.classList.remove('is-error');
      messageEl.hidden = false;
      return;
    }
    messageEl.textContent = '';
    messageEl.classList.remove('is-error');
    messageEl.hidden = true;
  }

  function closeRename() {
    pendingRenameId = null;
    if (renameRow) renameRow.hidden = true;
    if (renameInput) renameInput.value = '';
  }

  function openRename(item) {
    if (!item || !renameRow || !renameInput) return;
    pendingRenameId = item.id;
    renameRow.hidden = false;
    renameInput.value = labelOf(item);
    renameInput.focus();
    renameInput.select();
  }

  function setBusy(nextBusy) {
    busy = nextBusy;
    syncControls();
    renderList();
  }

  function syncControls() {
    const writable = isWritable();
    if (importBtn) importBtn.disabled = busy || !writable;
    if (refreshBtn) refreshBtn.disabled = busy;
    if (renameSaveBtn) renameSaveBtn.disabled = busy || !writable;
    if (renameCancelBtn) renameCancelBtn.disabled = busy;
  }

  function createRow(item, activeId, writable) {
    const row = document.createElement('div');
    row.className = 'manager-row';
    if (item.id === activeId) row.classList.add('active');
    row.dataset.modelId = item.id;

    const selectBtn = document.createElement('button');
    selectBtn.type = 'button';
    selectBtn.className = 'manager-row-select';
    selectBtn.dataset.managerSelect = item.id;
    selectBtn.textContent = labelOf(item);
    selectBtn.title = labelOf(item);

    const actions = document.createElement('span');
    actions.className = 'manager-row-actions';

    const carveLink = document.createElement('a');
    carveLink.className = 'manager-mini-btn';
    carveLink.href = `/?preset=${encodeURIComponent(item.id)}`;
    carveLink.textContent = 'Carve';
    carveLink.title = `Open ${labelOf(item)} in Studio`;
    actions.appendChild(carveLink);

    const isMutable = categoryOf(item) !== 'preset' && item.mutable !== false;
    if (isMutable) {
      const renameBtn = document.createElement('button');
      renameBtn.type = 'button';
      renameBtn.className = 'manager-mini-btn';
      renameBtn.dataset.managerRename = item.id;
      renameBtn.textContent = 'Rename';
      renameBtn.disabled = busy || !writable;

      const deleteBtn = document.createElement('button');
      deleteBtn.type = 'button';
      deleteBtn.className = 'manager-mini-btn danger';
      deleteBtn.dataset.managerDelete = item.id;
      deleteBtn.textContent = 'Delete';
      deleteBtn.disabled = busy || !writable;

      actions.append(renameBtn, deleteBtn);
    } else {
      const tag = document.createElement('span');
      tag.className = 'manager-badge';
      tag.textContent = 'Built-in';
      actions.appendChild(tag);
    }

    row.append(selectBtn, actions);
    return row;
  }

  function renderList() {
    if (!listEl) return;
    listEl.innerHTML = '';
    const presets = getPresets();
    const activeId = getCurrentId();
    const writable = isWritable();

    if (!presets.length) {
      const empty = document.createElement('div');
      empty.className = 'manager-empty';
      empty.textContent = 'No models found.';
      listEl.appendChild(empty);
      return;
    }

    let userModelCount = 0;
    for (const [category, title] of CATEGORY_ORDER) {
      const items = presets.filter((item) => categoryOf(item) === category);
      if (!items.length) continue;
      if (category !== 'preset') userModelCount += items.length;

      const heading = document.createElement('div');
      heading.className = 'manager-group-label';
      heading.textContent = title;
      listEl.appendChild(heading);

      for (const item of items) {
        listEl.appendChild(createRow(item, activeId, writable));
      }
    }

    if (userModelCount === 0) {
      const hint = document.createElement('div');
      hint.className = 'manager-empty';
      hint.textContent =
        'No face scans or imported models yet. Use Import... or send a scan from Carver Scanner.';
      listEl.appendChild(hint);
    }
  }

  async function handleImport(file) {
    if (!file || busy || !isWritable()) return;
    closeRename();
    setBusy(true);
    setMessage(`Importing ${file.name}...`);
    try {
      const buffer = await file.arrayBuffer();
      const created = await requestJson('Import model', '/api/models', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/octet-stream',
          'X-Filename': file.name,
        },
        body: buffer,
      });
      await onReload({ selectId: created.id });
      setMessage(`Imported ${labelOf(created)}.`);
    } catch (error) {
      setMessage(error.message, true);
    } finally {
      if (fileInput) fileInput.value = '';
      setBusy(false);
    }
  }

  async function commitRename() {
    const id = pendingRenameId;
    const label = renameInput?.value.trim() || '';
    if (!id || !label || busy || !isWritable()) return;
    closeRename();
    setBusy(true);
    setMessage('Renaming model...');
    try {
      const updated = await requestJson('Rename model', `/api/models/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ label }),
      });
      await onReload({ selectId: updated.id || id });
      setMessage(`Renamed to ${labelOf(updated)}.`);
    } catch (error) {
      setMessage(error.message, true);
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(item) {
    if (!item || busy || !isWritable()) return;
    const name = labelOf(item);
    if (!window.confirm(`Delete "${name}"? This cannot be undone.`)) return;
    closeRename();
    setBusy(true);
    setMessage(`Deleting ${name}...`);
    try {
      await requestJson('Delete model', `/api/models/${encodeURIComponent(item.id)}`, {
        method: 'DELETE',
      });
      onEvictCache?.(item.id);
      const keepId = getCurrentId() === item.id ? null : getCurrentId();
      await onReload({ selectId: keepId });
      setMessage(`Deleted ${name}.`);
    } catch (error) {
      setMessage(error.message, true);
    } finally {
      setBusy(false);
    }
  }

  importBtn?.addEventListener('click', () => {
    if (!busy && isWritable()) fileInput?.click();
  });

  fileInput?.addEventListener('change', () => {
    const file = fileInput.files?.[0];
    if (file) void handleImport(file);
  });

  refreshBtn?.addEventListener('click', async () => {
    if (busy) return;
    closeRename();
    setMessage('');
    setBusy(true);
    try {
      await onReload({ keepCurrent: true });
    } finally {
      setBusy(false);
    }
  });

  renameSaveBtn?.addEventListener('click', () => {
    void commitRename();
  });
  renameCancelBtn?.addEventListener('click', closeRename);
  renameInput?.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      event.stopPropagation();
      void commitRename();
    } else if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      closeRename();
    }
  });

  listEl?.addEventListener('click', (event) => {
    const selectBtn = event.target.closest?.('[data-manager-select]');
    if (selectBtn) {
      closeRename();
      onSelect(selectBtn.dataset.managerSelect);
      return;
    }
    const renameBtn = event.target.closest?.('[data-manager-rename]');
    if (renameBtn && !renameBtn.disabled) {
      const item = getPresets().find((entry) => entry.id === renameBtn.dataset.managerRename);
      if (item) openRename(item);
      return;
    }
    const deleteBtn = event.target.closest?.('[data-manager-delete]');
    if (deleteBtn && !deleteBtn.disabled) {
      const item = getPresets().find((entry) => entry.id === deleteBtn.dataset.managerDelete);
      if (item) void handleDelete(item);
    }
  });

  function sync() {
    if (pendingRenameId && !getPresets().some((entry) => entry.id === pendingRenameId)) {
      closeRename();
    }
    syncControls();
    renderMessage();
    renderList();
  }

  return { sync, setMessage };
}
