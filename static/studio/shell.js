/** XP shell wiring: menus, tabs, dialogs and event handlers. */

import { SLIDER_IDS, MOBILE_TABS, state, dom, view, hooks } from './context.js';

export const menuEntries = document.querySelectorAll('.menu-entry');

export const menuTriggers = document.querySelectorAll('.menu-item[data-menu]');

export const mobileTabButtons = document.querySelectorAll('.mobile-tab');

export const tabPanels = document.querySelectorAll('[data-tab-panel]');

// ---------------------------------------------------------------------------
// XP shell wiring
// ---------------------------------------------------------------------------

if (dom.auditAll) {
  dom.auditAll.addEventListener('change', () => {
    state.auditAll = dom.auditAll.checked;
    state.faultCode = null;
    state.faultFrame = null;
    if (view.rig) view.rig.setFault(null);
    state.collisionLog.worker = [];
    if (view.wax && view.wax.setAuditAll) view.wax.setAuditAll(state.auditAll);
    state.index = 0;
    hooks.updateRigAt(0);
    hooks.updateStatusCells(hooks.frameAt(0), true);
    if (state.frames) hooks.setStatusState(state.auditAll ? 'AUDITING' : 'READY', '');
  });
}

export function closeMenus() {
  for (const entry of menuEntries) {
    entry.querySelector('.menu-item')?.setAttribute('aria-expanded', 'false');
    const dropdown = entry.querySelector('.menu-dropdown');
    if (dropdown) dropdown.hidden = true;
  }
}

export function openMenu(name) {
  for (const entry of menuEntries) {
    const trigger = entry.querySelector('.menu-item');
    const dropdown = entry.querySelector('.menu-dropdown');
    const shouldOpen = Boolean(trigger && trigger.dataset.menu === name && dropdown);
    trigger?.setAttribute('aria-expanded', shouldOpen ? 'true' : 'false');
    if (dropdown) dropdown.hidden = !shouldOpen;
  }
}

export function anyMenuOpen() {
  return Boolean(document.querySelector('.menu-dropdown:not([hidden])'));
}

export function switchMobileTab(tabName) {
  const target = MOBILE_TABS.includes(tabName) ? tabName : 'model';
  for (const button of mobileTabButtons) {
    const active = button.dataset.tab === target;
    button.classList.toggle('active', active);
    button.setAttribute('aria-selected', active ? 'true' : 'false');
  }
  for (const panel of tabPanels) {
    panel.classList.toggle('mobile-panel-active', panel.dataset.tabPanel === target);
  }
  requestAnimationFrame(hooks.resize);
}

export function openHelpDialog() {
  closeMenus();
  if (!dom['help-dialog']) return;
  dom['help-dialog'].hidden = false;
  dom['help-dialog-close']?.focus();
}

export function closeHelpDialog() {
  if (dom['help-dialog']) dom['help-dialog'].hidden = true;
}

export function syncSliderOutputs() {
  for (const id of SLIDER_IDS) {
    const input = document.getElementById(id);
    const output = document.getElementById(`${id}-value`);
    if (!input || !output) continue;
    const sync = () => {
      output.textContent = Number(input.value).toFixed(2);
    };
    input.addEventListener('input', sync);
    sync();
  }
}

export function wireEvents() {
  if (dom['simulate-button']) dom['simulate-button'].addEventListener('click', hooks.sculptAndSimulate);

  if (dom['upload-zone'] && dom['file-input']) {
    dom['upload-zone'].addEventListener('click', () => dom['file-input'].click());
    dom['upload-zone'].addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        dom['file-input'].click();
      }
    });
    dom['file-input'].addEventListener('change', () => {
      hooks.markManualIntervention?.();
      hooks.handleCustomFile(dom['file-input'].files[0]);
    });
    for (const eventName of ['dragenter', 'dragover']) {
      dom['upload-zone'].addEventListener(eventName, (event) => {
        event.preventDefault();
        dom['upload-zone'].classList.add('dragover');
      });
    }
    for (const eventName of ['dragleave', 'drop']) {
      dom['upload-zone'].addEventListener(eventName, (event) => {
        event.preventDefault();
        dom['upload-zone'].classList.remove('dragover');
      });
    }
    dom['upload-zone'].addEventListener('drop', (event) => {
      const file = event.dataTransfer?.files?.[0];
      if (file) {
        hooks.markManualIntervention?.();
        hooks.handleCustomFile(file);
      }
    });
  }

  dom['preset-select']?.addEventListener('change', () => {
    hooks.markManualIntervention?.();
    hooks.selectPreset(dom['preset-select'].value);
  });

  let pendingRenameId = null;
  const closeRenameRow = () => {
    pendingRenameId = null;
    if (dom['model-rename-row']) dom['model-rename-row'].hidden = true;
    if (dom['model-rename-input']) dom['model-rename-input'].value = '';
  };
  const commitRename = async () => {
    const id = pendingRenameId;
    const label = dom['model-rename-input']?.value.trim() || '';
    if (!id || !label) return;
    closeRenameRow();
    try {
      await hooks.renameModel?.(id, label);
    } catch (error) {
      if (dom['model-note']) dom['model-note'].textContent = error.message;
    }
  };

  dom['model-refresh-btn']?.addEventListener('click', () => {
    closeRenameRow();
    void hooks.loadPresets?.();
  });

  dom['model-library']?.addEventListener('click', async (event) => {
    const selectBtn = event.target.closest?.('[data-model-select]');
    if (selectBtn) {
      closeRenameRow();
      hooks.markManualIntervention?.();
      hooks.selectPreset(selectBtn.dataset.modelSelect);
      return;
    }
    const renameBtn = event.target.closest?.('[data-model-rename]');
    if (renameBtn && !renameBtn.disabled) {
      const id = renameBtn.dataset.modelRename;
      const item = state.presets.find((entry) => entry.id === id);
      pendingRenameId = id;
      if (dom['model-rename-row']) dom['model-rename-row'].hidden = false;
      if (dom['model-rename-input']) {
        dom['model-rename-input'].value = item?.label || id;
        dom['model-rename-input'].focus();
        dom['model-rename-input'].select();
      }
      return;
    }
    const deleteBtn = event.target.closest?.('[data-model-delete]');
    if (deleteBtn && !deleteBtn.disabled) {
      const id = deleteBtn.dataset.modelDelete;
      const item = state.presets.find((entry) => entry.id === id);
      const name = item?.label || id;
      if (!window.confirm(`Delete "${name}"? This cannot be undone.`)) return;
      closeRenameRow();
      try {
        await hooks.deleteModel?.(id);
      } catch (error) {
        if (dom['model-note']) dom['model-note'].textContent = error.message;
      }
    }
  });

  dom['model-rename-save']?.addEventListener('click', () => {
    void commitRename();
  });
  dom['model-rename-cancel']?.addEventListener('click', closeRenameRow);
  dom['model-rename-input']?.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      void commitRename();
    } else if (event.key === 'Escape') {
      event.preventDefault();
      closeRenameRow();
    }
  });

  dom.autoCarve?.addEventListener('change', () => {
    hooks.setAutoCarveEnabled?.(dom.autoCarve.checked);
  });

  dom.playBtn?.addEventListener('click', hooks.togglePlay);
  dom.prevBtn?.addEventListener('click', () => hooks.stepBy(-1));
  dom.nextBtn?.addEventListener('click', () => hooks.stepBy(1));
  dom.endBtn?.addEventListener('click', hooks.carveToEnd);

  dom['sim-scrubber']?.addEventListener('input', () => {
    if (!state.frames) return;
    if (state.playing) hooks.pause();
    const ratio = Number(dom['sim-scrubber'].value) / 1000;
    hooks.scrubTo(Math.round(ratio * (state.frameCount - 1)));
  });
  dom['sim-speed']?.addEventListener('change', () => {
    state.speed = Number(dom['sim-speed'].value) || 1;
  });

  dom.showGhost?.addEventListener('change', () => {
    if (view.rig) view.rig.setTargetVisible(dom.showGhost.checked);
  });
  dom.showStock?.addEventListener('change', () => {
    if (view.wax) view.wax.setVisible(dom.showStock.checked);
  });
  dom.machineDetailBtn?.addEventListener('click', () => {
    if (dom.machineDetailBtn.disabled) return;
    state.machineDetail = state.machineDetail === 'full' ? 'tool' : 'full';
    hooks.applyMachineDetail();
  });
  dom['unassigned-note']?.addEventListener('click', () => {
    if (!view.rig) return;
    view.rig.setGhostVisible(!view.rig.ghostsVisible);
    hooks.updateUnassignedNote();
  });

  for (const trigger of menuTriggers) {
    trigger.addEventListener('click', (event) => {
      event.stopPropagation();
      const name = trigger.dataset.menu;
      const dropdown = document.getElementById(`menu-${name}`);
      const wasOpen = dropdown ? !dropdown.hidden : false;
      closeMenus();
      if (!wasOpen) openMenu(name);
    });
    trigger.addEventListener('pointerenter', () => {
      if (window.matchMedia?.('(hover: hover)').matches && anyMenuOpen()) {
        openMenu(trigger.dataset.menu);
      }
    });
  }

  document.addEventListener('pointerdown', (event) => {
    if (!event.target.closest('.menu-entry')) closeMenus();
  });

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      closeMenus();
      closeHelpDialog();
    }
  });

  // A background tab throttles timers and the server abandons silent jobs, so
  // the first thing a returning tab does is poll.
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') {
      hooks.wakeActiveJob();
      hooks.onAutoCarveVisibility?.();
    }
  });

  dom['menu-upload']?.addEventListener('click', () => {
    closeMenus();
    dom['file-input']?.click();
  });
  dom['menu-sculpt']?.addEventListener('click', () => {
    closeMenus();
    hooks.sculptAndSimulate();
  });
  document.getElementById('menu-viewer')?.addEventListener('click', closeMenus);
  dom['menu-play']?.addEventListener('click', () => {
    closeMenus();
    hooks.togglePlay();
  });
  dom['menu-prev']?.addEventListener('click', () => {
    closeMenus();
    hooks.stepBy(-1);
  });
  dom['menu-next']?.addEventListener('click', () => {
    closeMenus();
    hooks.stepBy(1);
  });
  dom['menu-end']?.addEventListener('click', () => {
    closeMenus();
    hooks.carveToEnd();
  });
  dom['menu-auto-carve']?.addEventListener('click', () => {
    closeMenus();
    hooks.setAutoCarveEnabled?.(!state.autoCarve);
  });
  dom['menu-about']?.addEventListener('click', openHelpDialog);
  dom['menu-presets']?.addEventListener('click', (event) => {
    const option = event.target.closest('[data-preset]');
    if (!option) return;
    hooks.markManualIntervention?.();
    hooks.selectPreset(option.dataset.preset);
    closeMenus();
  });

  for (const button of mobileTabButtons) {
    button.addEventListener('click', () => switchMobileTab(button.dataset.tab));
  }

  dom['help-dialog']?.addEventListener('click', (event) => {
    if (event.target === dom['help-dialog']) closeHelpDialog();
  });
  dom['help-dialog-close']?.addEventListener('click', closeHelpDialog);
  dom['help-dialog-ok']?.addEventListener('click', closeHelpDialog);

  dom['btn-minimize']?.addEventListener('click', () => {
    dom['studio-window']?.classList.toggle('minimized');
    setTimeout(hooks.resize, 30);
  });
  dom['btn-maximize']?.addEventListener('click', () => {
    dom['studio-window']?.classList.toggle('maximized');
    setTimeout(hooks.resize, 30);
  });
  dom['btn-close']?.addEventListener('click', () => {
    if (window.confirm('Close 4-DOF Wax Carver Studio 2001?')) {
      if (dom['studio-window']) dom['studio-window'].style.display = 'none';
    }
  });
}
