/* Модальное окно долговременной памяти пользователя («Память ИИ» · mem0ai + Персональные инструкции). */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : window;
  const EGE = (root.EGE = root.EGE || {});
  const TA = (EGE._ta = EGE._ta || {});

  const { esc, ruPlur, apiCall, notify, renderApp } = TA;
  const state = TA.state;

  function ensureMemoryState() {
    const sum = (state.data && state.data.memorySummary && typeof state.data.memorySummary === "object")
      ? state.data.memorySummary
      : null;
    if (typeof state.memoryModalOpen !== "boolean") state.memoryModalOpen = false;
    if (typeof state.memoryLoading !== "boolean") state.memoryLoading = false;
    if (typeof state.memoryLoaded !== "boolean") state.memoryLoaded = false;
    if (typeof state.memorySaving !== "boolean") state.memorySaving = false;
    if (typeof state.memoryError !== "string") state.memoryError = "";
    if (typeof state.memoryEnabled !== "boolean") {
      state.memoryEnabled = sum ? Boolean(sum.enabled) : true;
    }
    if (typeof state.memoryCustomInstructions !== "string") state.memoryCustomInstructions = "";
    if (typeof state.memoryInstructionsDraft !== "string") {
      state.memoryInstructionsDraft = state.memoryCustomInstructions;
    }
    if (!Array.isArray(state.memoryItems)) state.memoryItems = [];
    if (typeof state.memoryCount !== "number") {
      state.memoryCount = sum ? (Number(sum.count) || 0) : 0;
    }
    if (typeof state.memorySearch !== "string") state.memorySearch = "";
    if (typeof state.memoryNewText !== "string") state.memoryNewText = "";
    if (typeof state.memoryEditingId !== "string") state.memoryEditingId = "";
    if (typeof state.memoryEditingText !== "string") state.memoryEditingText = "";
    if (typeof state.memoryBusyId !== "string") state.memoryBusyId = "";
    if (typeof state.memoryClearConfirm !== "boolean") state.memoryClearConfirm = false;
    if (typeof state.memoryLlmReady !== "boolean") state.memoryLlmReady = true;
  }

  ensureMemoryState();

  function syncSummaryToData() {
    if (state.data && typeof state.data === "object") {
      state.data.memorySummary = {
        enabled: Boolean(state.memoryEnabled),
        count: Number(state.memoryCount) || 0,
        hasInstructions: Boolean(String(state.memoryCustomInstructions || "").trim())
      };
    }
  }

  function svgBrain() {
    return '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 5a3 3 0 1 0-5.997.125 4 4 0 0 0-2.526 5.77 4 4 0 0 0 .556 6.588A4 4 0 1 0 12 18Z"/><path d="M12 5a3 3 0 1 1 5.997.125 4 4 0 0 1 2.526 5.77 4 4 0 0 1-.556 6.588A4 4 0 1 1 12 18Z"/><path d="M12 5v13"/></svg>';
  }

  function svgSearch() {
    return '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';
  }

  function svgPencil() {
    return '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 1 1 3 3L7 19l-4 1 1-4Z"/></svg>';
  }

  function svgTrash() {
    return '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/></svg>';
  }

  function formatShortDate(isoStr) {
    if (!isoStr) return "";
    const ms = Date.parse(String(isoStr));
    if (!Number.isFinite(ms)) return "";
    const d = new Date(ms);
    const dd = String(d.getDate()).padStart(2, "0");
    const mm = String(d.getMonth() + 1).padStart(2, "0");
    return `${dd}.${mm}.${d.getFullYear()}`;
  }

  function getFilteredMemories() {
    ensureMemoryState();
    const q = String(state.memorySearch || "").trim().toLowerCase();
    return state.memoryItems.filter((item) => {
      if (!item || !item.memory) return false;
      if (!q) return true;
      return String(item.memory).toLowerCase().includes(q);
    });
  }

  async function refreshMemory(silent) {
    ensureMemoryState();
    if (!silent) {
      state.memoryLoading = true;
      state.memoryError = "";
      renderApp();
    }
    try {
      const res = await apiCall("/api/teacher-agent/memory?limit=200");
      if (res && res.ok) {
        state.memoryEnabled = Boolean(res.enabled);
        state.memoryCustomInstructions = String(res.customInstructions || "");
        state.memoryInstructionsDraft = state.memoryCustomInstructions;
        state.memoryItems = Array.isArray(res.memories) ? res.memories : [];
        state.memoryCount = Number(res.count || state.memoryItems.length) || 0;
        state.memoryLlmReady = res.llmReady !== false;
        state.memoryLoaded = true;
        state.memoryError = "";
        syncSummaryToData();
      }
    } catch (err) {
      state.memoryError = (err && err.message) || "Не удалось загрузить память ИИ.";
    } finally {
      state.memoryLoading = false;
      renderApp();
    }
  }

  function renderMemoryTriggerBtnHTML() {
    ensureMemoryState();
    const sum = (state.data && state.data.memorySummary && typeof state.data.memorySummary === "object")
      ? state.data.memorySummary
      : null;
    const enabled = state.memoryLoaded ? state.memoryEnabled : (sum ? Boolean(sum.enabled) : state.memoryEnabled);
    const count = state.memoryLoaded
      ? state.memoryItems.length
      : (sum ? (Number(sum.count) || 0) : state.memoryCount);
    const cls = `ta-mem-toggle-btn${state.memoryModalOpen ? " is-open" : ""}${!enabled ? " is-off" : ""}`;
    return `<button type="button" class="${cls}" id="ta-memory-toggle" data-a="ta-mem-open" aria-expanded="${Boolean(state.memoryModalOpen)}" title="Память ИИ (mem0) и персональные инструкции">
      ${svgBrain()}
      <span class="ta-mem-toggle-lbl">Память</span>
      ${count > 0 ? `<span class="ta-mem-nav-badge">${count}</span>` : ""}
    </button>`;
  }

  function renderMemoryListHTML() {
    ensureMemoryState();
    if (state.memoryLoading && !state.memoryLoaded) {
      return '<div class="ta-mem-empty">Загрузка сохранённой памяти…</div>';
    }
    const items = getFilteredMemories();
    if (!items.length) {
      const hasSearch = Boolean(String(state.memorySearch || "").trim());
      return `<div class="ta-mem-empty">
        <div class="ta-mem-empty-title">${hasSearch ? "По вашему запросу ничего не найдено" : "Пока нет сохранённых фактов"}</div>
        <div class="ta-mem-empty-sub">${hasSearch ? "Попробуйте изменить запрос фильтра." : "ИИ автоматически запоминает важные предпочтения и факты из диалогов, либо вы можете добавить их вручную выше."}</div>
      </div>`;
    }
    return `<div class="ta-mem-list">${items.map((item) => {
      const id = String(item.id || "");
      const isEditing = state.memoryEditingId === id;
      const isBusy = state.memoryBusyId === id;
      const dateStr = formatShortDate(item.updatedAt || item.createdAt);
      if (isEditing) {
        return `<article class="ta-mem-row is-editing" data-mem-id="${esc(id)}">
          <div class="ta-mem-edit-wrap">
            <input type="text" class="ta-mem-edit-inp" id="ta-mem-edit-inp" data-ta-input="memoryEditingText" value="${esc(state.memoryEditingText)}" maxlength="1000" aria-label="Редактировать факт">
            <div class="ta-mem-edit-acts">
              <button type="button" class="ta-mem-btn is-primary" data-a="ta-mem-edit-save" data-id="${esc(id)}"${isBusy ? " disabled" : ""}>${isBusy ? "…" : "Сохранить"}</button>
              <button type="button" class="ta-mem-btn" data-a="ta-mem-edit-cancel"${isBusy ? " disabled" : ""}>Отмена</button>
            </div>
          </div>
        </article>`;
      }
      return `<article class="ta-mem-row" data-mem-id="${esc(id)}">
        <div class="ta-mem-row-copy">
          <div class="ta-mem-row-text">${esc(item.memory)}</div>
          ${dateStr ? `<div class="ta-mem-row-meta">${esc(dateStr)}</div>` : ""}
        </div>
        <div class="ta-mem-row-acts">
          <button type="button" class="ta-mem-icon-btn" data-a="ta-mem-edit-open" data-id="${esc(id)}" title="Редактировать" aria-label="Редактировать факт"${isBusy ? " disabled" : ""}>${svgPencil()}</button>
          <button type="button" class="ta-mem-icon-btn is-danger" data-a="ta-mem-delete" data-id="${esc(id)}" title="Удалить" aria-label="Удалить факт"${isBusy ? " disabled" : ""}>${svgTrash()}</button>
        </div>
      </article>`;
    }).join("")}</div>`;
  }

  function renderMemoryModalHTML() {
    ensureMemoryState();
    if (!state.memoryModalOpen) return "";
    const refreshSvg = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>';
    const closeSvg = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>';
    const instrDraft = String(state.memoryInstructionsDraft || "");
    const instrDirty = instrDraft.trim() !== String(state.memoryCustomInstructions || "").trim();
    const totalCount = state.memoryItems.length;
    const factLabel = typeof ruPlur === "function" ? ruPlur(totalCount, "факт", "факта", "фактов") : "фактов";

    return `<div class="ta-mem-backdrop" id="ta-memory-backdrop">
      <div class="ta-mem-backdrop-scrim" id="ta-memory-backdrop-scrim" data-a="ta-mem-close" aria-hidden="true"></div>
      <div class="ta-mem-modal" id="ta-memory-modal" role="dialog" aria-modal="true" aria-labelledby="ta-memory-modal-title">
        <div class="ta-mem-head">
          <div class="ta-mem-head-left">
            <span class="ta-mem-head-ico" aria-hidden="true">${svgBrain()}</span>
            <div class="ta-mem-head-copy">
              <h2 id="ta-memory-modal-title">Память ИИ</h2>
              <p>mem0 · запоминает факты и предпочтения между чатами</p>
            </div>
          </div>
          <div class="ta-mem-head-acts">
            <button type="button" class="ta-auto-icon-btn" data-a="ta-mem-refresh" title="Обновить память" aria-label="Обновить память"${state.memoryLoading ? " disabled" : ""}>${refreshSvg}</button>
            <button type="button" class="ta-auto-icon-btn" id="ta-memory-close-btn" data-a="ta-mem-close" title="Закрыть" aria-label="Закрыть Память ИИ">${closeSvg}</button>
          </div>
        </div>
        ${state.memoryError ? `<div class="ta-mem-err">${esc(state.memoryError)}</div>` : ""}
        <div class="ta-mem-scroll">
          <div class="ta-mem-switch-card">
            <div class="ta-mem-switch-copy">
              <b>Долговременная память</b>
              <span>ИИ автоматически извлекает и вспоминает важные факты о вас в новых диалогах</span>
            </div>
            <button type="button" class="ta-mem-switch${state.memoryEnabled ? " is-on" : ""}" id="ta-mem-enabled-switch" role="switch" aria-checked="${Boolean(state.memoryEnabled)}" data-a="ta-mem-toggle-enabled"${state.memorySaving ? " disabled" : ""}>
              <span class="ta-mem-switch-knob"></span>
            </button>
          </div>

          <section class="ta-mem-section">
            <div class="ta-mem-sec-head">
              <label for="ta-mem-instr-ta"><b>Персональные инструкции</b></label>
              <span class="ta-mem-char-cnt">${instrDraft.length} / 3000</span>
            </div>
            <textarea class="ta-mem-textarea" id="ta-mem-instr-ta" data-ta-input="memoryInstructionsDraft" rows="3" maxlength="3000" placeholder="Например: Отвечай кратко и структурно. Я преподаю математику в 11 классе. Формулы пиши в LaTeX…">${esc(instrDraft)}</textarea>
            <div class="ta-mem-sec-foot">
              <span class="ta-mem-hint">Действуют во всех чатах (режимы «Чат» и «Работа»)</span>
              <button type="button" class="ta-mem-btn is-primary" id="ta-mem-save-instr-btn" data-a="ta-mem-save-instr"${(!instrDirty || state.memorySaving) ? " disabled" : ""}>${state.memorySaving ? "Сохраняю…" : "Сохранить"}</button>
            </div>
          </section>

          <section class="ta-mem-section">
            <div class="ta-mem-sec-head">
              <b>Сохранённые факты <span class="ta-mem-cnt-pill">${totalCount}</span></b>
              ${totalCount > 0
                ? (state.memoryClearConfirm
                  ? `<div class="ta-mem-clear-confirm">
                      <span>Очистить все?</span>
                      <button type="button" class="ta-mem-btn is-danger" data-a="ta-mem-clear-confirm"${state.memorySaving ? " disabled" : ""}>Да, удалить</button>
                      <button type="button" class="ta-mem-btn" data-a="ta-mem-clear-cancel">Отмена</button>
                    </div>`
                  : `<button type="button" class="ta-mem-link-danger" data-a="ta-mem-clear-ask">Очистить всё</button>`)
                : ""}
            </div>
            <div class="ta-mem-add-row">
              <input type="text" class="ta-mem-add-inp" id="ta-mem-add-inp" data-ta-input="memoryNewText" value="${esc(state.memoryNewText)}" maxlength="1000" placeholder="Добавить факт вручную, например: «Люблю примеры на Python»…">
              <button type="button" class="ta-mem-btn is-primary" id="ta-mem-add-btn" data-a="ta-mem-add"${(!String(state.memoryNewText || "").trim() || state.memorySaving) ? " disabled" : ""}>Добавить</button>
            </div>
            ${totalCount >= 4 ? `<div class="ta-mem-search-wrap">
              <span class="ta-mem-search-ico">${svgSearch()}</span>
              <input type="search" class="ta-mem-search-inp" id="ta-mem-search-inp" data-ta-input="memorySearch" value="${esc(state.memorySearch)}" placeholder="Фильтр по сохранённым фактам…">
            </div>` : ""}
            <div id="ta-mem-list-inner">
              ${renderMemoryListHTML()}
            </div>
          </section>
        </div>
        <div class="ta-mem-foot">
          <span>${totalCount} ${esc(factLabel)} в PostgreSQL · mem0ai</span>
          <span>Напишите «Запомни, что…» прямо в чате</span>
        </div>
      </div>
    </div>`;
  }

  function handleMemoryInput(key, val) {
    ensureMemoryState();
    if (key === "memoryInstructionsDraft") {
      state.memoryInstructionsDraft = String(val || "").slice(0, 3000);
      const cntEl = typeof document !== "undefined" && document.querySelector(".ta-mem-char-cnt");
      if (cntEl) cntEl.textContent = `${state.memoryInstructionsDraft.length} / 3000`;
      const btn = typeof document !== "undefined" && document.getElementById("ta-mem-save-instr-btn");
      if (btn) btn.disabled = (state.memoryInstructionsDraft.trim() === String(state.memoryCustomInstructions || "").trim()) || state.memorySaving;
      return true;
    }
    if (key === "memoryNewText") {
      state.memoryNewText = String(val || "").slice(0, 1000);
      const btn = typeof document !== "undefined" && document.getElementById("ta-mem-add-btn");
      if (btn) btn.disabled = !state.memoryNewText.trim() || state.memorySaving;
      return true;
    }
    if (key === "memoryEditingText") {
      state.memoryEditingText = String(val || "").slice(0, 1000);
      return true;
    }
    if (key === "memorySearch") {
      state.memorySearch = String(val || "");
      const box = typeof document !== "undefined" && document.getElementById("ta-mem-list-inner");
      if (box) {
        box.innerHTML = renderMemoryListHTML();
      } else {
        renderApp();
      }
      return true;
    }
    return false;
  }

  function closeMemoryModal() {
    ensureMemoryState();
    if (!state.memoryModalOpen) return false;
    state.memoryModalOpen = false;
    state.memoryEditingId = "";
    state.memoryEditingText = "";
    state.memoryClearConfirm = false;
    renderApp();
    return true;
  }

  function registerMemoryActions(ACTIONS) {
    if (!ACTIONS) return;

    ACTIONS["ta-mem-open"] = () => {
      ensureMemoryState();
      state.memoryModalOpen = true;
      state.memoryClearConfirm = false;
      renderApp();
      refreshMemory(false);
    };
    ACTIONS["ta-mem-close"] = () => {
      closeMemoryModal();
    };
    ACTIONS["ta-mem-refresh"] = () => {
      refreshMemory(false);
    };
    ACTIONS["ta-mem-toggle-enabled"] = async () => {
      ensureMemoryState();
      const nextVal = !state.memoryEnabled;
      state.memoryEnabled = nextVal;
      state.memorySaving = true;
      state.memoryError = "";
      renderApp();
      try {
        const res = await apiCall("/api/teacher-agent/memory/settings", {
          method: "PATCH",
          body: JSON.stringify({ enabled: nextVal })
        });
        if (res && res.ok) {
          state.memoryEnabled = Boolean(res.enabled);
          syncSummaryToData();
          if (typeof notify === "function") {
            notify(state.memoryEnabled ? "Долговременная память включена" : "Долговременная память выключена");
          }
        }
      } catch (err) {
        state.memoryEnabled = !nextVal;
        state.memoryError = (err && err.message) || "Не удалось обновить настройку памяти.";
      } finally {
        state.memorySaving = false;
        renderApp();
      }
    };
    ACTIONS["ta-mem-save-instr"] = async () => {
      ensureMemoryState();
      const nextInstr = String(state.memoryInstructionsDraft || "").trim().slice(0, 3000);
      state.memorySaving = true;
      state.memoryError = "";
      renderApp();
      try {
        const res = await apiCall("/api/teacher-agent/memory/settings", {
          method: "PATCH",
          body: JSON.stringify({ customInstructions: nextInstr })
        });
        if (res && res.ok) {
          state.memoryCustomInstructions = String(res.customInstructions || "");
          state.memoryInstructionsDraft = state.memoryCustomInstructions;
          syncSummaryToData();
          if (typeof notify === "function") notify("Персональные инструкции сохранены");
        }
      } catch (err) {
        state.memoryError = (err && err.message) || "Не удалось сохранить инструкции.";
      } finally {
        state.memorySaving = false;
        renderApp();
      }
    };
    ACTIONS["ta-mem-add"] = async () => {
      ensureMemoryState();
      const txt = String(state.memoryNewText || "").trim();
      if (!txt) return;
      state.memorySaving = true;
      state.memoryError = "";
      renderApp();
      try {
        const res = await apiCall("/api/teacher-agent/memory", {
          method: "POST",
          body: JSON.stringify({ text: txt, infer: false })
        });
        if (res && res.ok) {
          state.memoryItems = Array.isArray(res.memories) ? res.memories : state.memoryItems;
          state.memoryCount = Number(res.count || state.memoryItems.length) || 0;
          state.memoryNewText = "";
          state.memoryLoaded = true;
          syncSummaryToData();
          if (typeof notify === "function") notify("Факт добавлен в память");
        }
      } catch (err) {
        state.memoryError = (err && err.message) || "Не удалось добавить факт.";
      } finally {
        state.memorySaving = false;
        renderApp();
      }
    };
    ACTIONS["ta-mem-edit-open"] = (el) => {
      ensureMemoryState();
      const id = String((el && el.dataset && el.dataset.id) || "");
      const it = state.memoryItems.find((x) => x && x.id === id);
      if (!it) return;
      state.memoryEditingId = id;
      state.memoryEditingText = String(it.memory || "");
      renderApp();
    };
    ACTIONS["ta-mem-edit-cancel"] = () => {
      ensureMemoryState();
      state.memoryEditingId = "";
      state.memoryEditingText = "";
      renderApp();
    };
    ACTIONS["ta-mem-edit-save"] = async (el) => {
      ensureMemoryState();
      const id = String((el && el.dataset && el.dataset.id) || state.memoryEditingId || "");
      const txt = String(state.memoryEditingText || "").trim();
      if (!id || !txt) return;
      state.memoryBusyId = id;
      state.memoryError = "";
      renderApp();
      try {
        const res = await apiCall(`/api/teacher-agent/memory/${encodeURIComponent(id)}`, {
          method: "PUT",
          body: JSON.stringify({ text: txt })
        });
        if (res && res.ok && res.item) {
          state.memoryItems = state.memoryItems.map((it) => (it && it.id === id ? Object.assign({}, it, res.item) : it));
          state.memoryEditingId = "";
          state.memoryEditingText = "";
          if (typeof notify === "function") notify("Факт обновлён");
        }
      } catch (err) {
        state.memoryError = (err && err.message) || "Не удалось обновить факт.";
      } finally {
        state.memoryBusyId = "";
        renderApp();
      }
    };
    ACTIONS["ta-mem-delete"] = async (el) => {
      ensureMemoryState();
      const id = String((el && el.dataset && el.dataset.id) || "");
      if (!id) return;
      state.memoryBusyId = id;
      state.memoryError = "";
      renderApp();
      try {
        const res = await apiCall(`/api/teacher-agent/memory/${encodeURIComponent(id)}`, {
          method: "DELETE"
        });
        state.memoryItems = state.memoryItems.filter((it) => !(it && it.id === id));
        state.memoryCount = (res && typeof res.count === "number") ? res.count : state.memoryItems.length;
        if (state.memoryEditingId === id) {
          state.memoryEditingId = "";
          state.memoryEditingText = "";
        }
        syncSummaryToData();
        if (typeof notify === "function") notify("Факт удалён из памяти");
      } catch (err) {
        state.memoryError = (err && err.message) || "Не удалось удалить факт.";
      } finally {
        state.memoryBusyId = "";
        renderApp();
      }
    };
    ACTIONS["ta-mem-clear-ask"] = () => {
      ensureMemoryState();
      state.memoryClearConfirm = true;
      renderApp();
    };
    ACTIONS["ta-mem-clear-cancel"] = () => {
      ensureMemoryState();
      state.memoryClearConfirm = false;
      renderApp();
    };
    ACTIONS["ta-mem-clear-confirm"] = async () => {
      ensureMemoryState();
      state.memorySaving = true;
      state.memoryError = "";
      renderApp();
      try {
        await apiCall("/api/teacher-agent/memory", { method: "DELETE" });
        state.memoryItems = [];
        state.memoryCount = 0;
        state.memoryClearConfirm = false;
        state.memoryEditingId = "";
        state.memoryEditingText = "";
        syncSummaryToData();
        if (typeof notify === "function") notify("Память очищена");
      } catch (err) {
        state.memoryError = (err && err.message) || "Не удалось очистить память.";
      } finally {
        state.memorySaving = false;
        renderApp();
      }
    };
  }

  TA.ensureMemoryState = ensureMemoryState;
  TA.refreshMemory = refreshMemory;
  TA.renderMemoryTriggerBtnHTML = renderMemoryTriggerBtnHTML;
  TA.renderMemoryModalHTML = renderMemoryModalHTML;
  TA.handleMemoryInput = handleMemoryInput;
  TA.closeMemoryModal = closeMemoryModal;
  TA.registerMemoryActions = registerMemoryActions;
})();
