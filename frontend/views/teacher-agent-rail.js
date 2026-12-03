/* Левая панель чатов/проектов, контекстная панель и drag-and-drop/resizer для teacher-agent. */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : window;
  const EGE = (root.EGE = root.EGE || {});
  const TA = (EGE._ta = EGE._ta || {});

  const {
    esc,
    ruPlur,
    PROJECT_COLORS,
    AI_MODELS,
    getAvailableModels,
    saveStoredModel,
    saveLimitsNoticeDismissed,
    saveModelEfforts,
    THINKING_LEVELS,
    PERM_MODES,
    MENTION_COMMANDS,
    state,
    uiIcon,
    displayGroupName,
    getGroupsCatalog,
    configure,
    getCtx,
    setStandalone,
    renderApp,
    notify,
    syncActiveDraftEdits,
    currentCtxUser,
    activeScope,
    scopeQuery,
    resetClientState,
    syncUserSession,
    applyServerState,
    activeSessionMode,
    getActiveMessages,
    mapServerMsgToUi,
    switchMainMode,
    apiCall,
    ensureLoaded,
    refreshState,
    currentDraft,
    lessonStatusLabel,
    formatSubExpiresDate,
    isSubExpiringSoon,
    checkSubscriptionExpiryNotice
  } = TA;

  function isAiWorkspaceMode() {
    const c = typeof getCtx === "function" ? getCtx() : (TA.getCtx ? TA.getCtx() : null);
    return Boolean(c && c.ui && c.ui.workspaceMode === "ai");
  }

  function defaultProjectFormState(sourceMode) {
    const aiMode = isAiWorkspaceMode();
    const fallbackMode = aiMode ? "remote" : "courses";
    const mode = (sourceMode === "remote" || sourceMode === "computer")
      ? sourceMode
      : ((sourceMode === "courses" && !aiMode) ? "courses" : fallbackMode);
    return {
      title: "",
      description: "",
      instructions: "",
      courseId: "",
      color: "blue",
      sourceMode: mode,
      files: [],
      remoteProvider: "",
      gdriveUrl: "",
      githubRepo: "",
      githubBranch: "",
      githubSubpath: "",
      remoteConfig: {},
      remoteItems: [],
      remoteBusy: false,
      remoteError: ""
    };
  }

  function ensureProjectFormState(sourceMode) {
    if (!state.projectForm || typeof state.projectForm !== "object") {
      state.projectForm = defaultProjectFormState(sourceMode);
    }
    if (!Array.isArray(state.projectForm.files)) state.projectForm.files = [];
    if (!Array.isArray(state.projectForm.remoteItems)) state.projectForm.remoteItems = [];
    if (!state.projectForm.remoteConfig || typeof state.projectForm.remoteConfig !== "object") {
      state.projectForm.remoteConfig = {};
    }
    return state.projectForm;
  }

  function mergeRemoteFilesIntoForm(pf, incomingFiles) {
    const base = Array.isArray(pf.files) ? pf.files.slice() : [];
    const byName = new Map();
    base.forEach((f) => {
      if (f && f.name) byName.set(String(f.name), f);
    });
    (Array.isArray(incomingFiles) ? incomingFiles : []).forEach((f) => {
      if (!f || !f.name) return;
      byName.set(String(f.name), {
        name: String(f.name),
        size: Number(f.size || String(f.content || "").length || 0),
        content: String(f.content || ""),
        existing: false
      });
    });
    pf.files = Array.from(byName.values()).slice(0, 15);
  }

  function renderProjCourseMenuItemsHTML(courses, selectedCourseId, query) {
    const q = String(query || "").trim().toLowerCase();
    const list = Array.isArray(courses) ? courses.filter((c) => c && c.id) : [];
    const selId = String(selectedCourseId || "");
    const checkSvg = `<svg class="ta-proj-sel-check" viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>`;
    const bookSvg = `<svg class="ta-proj-sel-opt-ico" viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>`;
    const noneSvg = `<svg class="ta-proj-sel-opt-ico" viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="8" stroke-dasharray="3 3"/></svg>`;
    const formatCourseGroups = (c) => {
      if (!Array.isArray(c.groups) || !c.groups.length) return "";
      const names = c.groups.map((g) => (typeof displayGroupName === "function" ? displayGroupName(g) : String(g || ""))).filter(Boolean);
      if (!names.length) return "";
      return names.length > 2 ? `${names.slice(0, 2).join(", ")} +${names.length - 2}` : names.join(", ");
    };
    const filtered = q
      ? list.filter((c) => {
          const gStr = Array.isArray(c.groups) ? c.groups.map((g) => displayGroupName(g)).join(" ") : "";
          return `${c.title || ""} ${c.id || ""} ${gStr}`.toLowerCase().indexOf(q) !== -1;
        })
      : list;
    const rows = [];
    if (!q) {
      const noneSel = !selId;
      rows.push(`<button type="button" role="option" aria-selected="${noneSel}" class="ta-proj-sel-opt is-none${noneSel ? " is-selected" : ""}" data-a="ta-proj-course-pick" data-course-id="">
        ${noneSvg}
        <span class="ta-proj-sel-opt-body"><span class="ta-proj-sel-opt-title">Без привязки к курсу</span></span>
        ${noneSel ? checkSvg : ""}
      </button>`);
      if (filtered.length) rows.push(`<div class="ta-proj-sel-sep" role="separator"></div>`);
    }
    filtered.forEach((c) => {
      const isSel = selId === c.id;
      const gMeta = formatCourseGroups(c);
      rows.push(`<button type="button" role="option" aria-selected="${isSel}" class="ta-proj-sel-opt${isSel ? " is-selected" : ""}" data-a="ta-proj-course-pick" data-course-id="${esc(c.id)}">
        ${bookSvg}
        <span class="ta-proj-sel-opt-body">
          <span class="ta-proj-sel-opt-title">${esc(c.title || c.id)}</span>
          ${gMeta ? `<span class="ta-proj-sel-opt-meta">${esc(gMeta)}</span>` : ""}
        </span>
        ${isSel ? checkSvg : ""}
      </button>`);
    });
    if (!rows.length) {
      return `<div class="ta-proj-sel-empty">Курсы не найдены</div>`;
    }
    return rows.join("");
  }


  const railSvgs = {
    pin: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/></svg>`,
    pencil: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>`,
    plus: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>`,
    close: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>`,
    search: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>`,
    panel: `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3.2" stroke="currentColor" stroke-width="2"/><path d="M6.2 4H9.5V20H6.2C4.43 20 3 18.57 3 16.8V7.2C3 5.43 4.43 4 6.2 4Z" fill="currentColor"/></svg>`,
    chat: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>`,
    folder: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/></svg>`,
    folderPlus: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v3.5"/><path d="M19 15v6M16 18h6"/></svg>`,
    folderOff: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8.5 5H9l2 2h8a2 2 0 0 1 2 2v7.5"/><path d="M20 19H5a2 2 0 0 1-2-2V7c0-.7.36-1.32.9-1.67"/><path d="m2 2 20 20"/></svg>`,
    filter: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M7 12h10M10 17h4"/></svg>`,
    dots: `<svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor" aria-hidden="true"><circle cx="12" cy="5.5" r="1.6"/><circle cx="12" cy="12" r="1.6"/><circle cx="12" cy="18.5" r="1.6"/></svg>`,
    gear: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>`,
    file: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>`,
    book: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>`,
    cloud: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9z"/></svg>`,
    pc: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/></svg>`,
    win: `<svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor" aria-hidden="true"><path d="M3 5.5 10.8 4.4v7.1H3V5.5zm8.7-1.2L21 3v8.5h-9.3V4.3zM3 12.5h7.8v7.1L3 18.5v-6zm8.7 0H21V21l-9.3-1.3v-7.2z"/></svg>`,
    mac: `<svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor" aria-hidden="true"><path d="M16.365 1.43c0 1.14-.493 2.27-1.177 3.08-.744.9-1.99 1.57-2.987 1.57-.12 0-.23-.02-.3-.03-.01-.06-.04-.22-.04-.39 0-1.15.572-2.27 1.206-2.98.804-.94 2.142-1.64 3.248-1.68.03.13.05.28.05.43zm4.565 15.71c-.03.07-.463 1.58-1.518 3.12-.945 1.34-1.94 2.71-3.43 2.71-1.517 0-1.9-.88-3.63-.88-1.698 0-2.302.91-3.67.91-1.377 0-2.332-1.26-3.428-2.8-1.287-1.82-2.323-4.63-2.323-7.28 0-4.28 2.797-6.55 5.552-6.55 1.448 0 2.675.95 3.6.95.865 0 2.222-1.01 3.902-1.01.613 0 2.886.06 4.374 2.19-.13.09-2.383 1.37-2.383 4.19 0 3.26 2.854 4.42 2.955 4.45z"/></svg>`
  };

  function formatRelativeAge(isoStr) {
    if (!isoStr) return "";
    const ts = Date.parse(isoStr);
    if (!Number.isFinite(ts)) return "";
    const diff = Math.max(0, Math.floor((Date.now() - ts) / 1000));
    if (diff < 60) return "сейчас";
    if (diff < 3600) return `${Math.floor(diff / 60)}м`;
    if (diff < 86400) return `${Math.floor(diff / 3600)}ч`;
    return `${Math.floor(diff / 86400)}д`;
  }

  function envIconAndLabel(mode) {
    if (mode === "remote") return { icon: railSvgs.cloud, label: "Remote", desc: "Облачная песочница и файлы" };
    if (mode === "computer") return { icon: railSvgs.pc, label: "Компьютер", desc: "Локальные папки · в приложении" };
    return { icon: railSvgs.book, label: "Курсы", desc: "Материалы курсов Вектор" };
  }

  function renderCtxProjectRowsHTML() {
    const projects = sortPinnedFirst(state.data.workProjects || []);
    const q = String(state.ctxProjSearch || "").trim().toLowerCase();
    const filtered = q
      ? projects.filter((p) => `${p.title || ""} ${p.courseTitle || ""}`.toLowerCase().indexOf(q) !== -1)
      : projects;
    if (!filtered.length) {
      return `<div class="small muted" style="padding:10px 12px">${q ? "Проекты не найдены" : "Проектов пока нет"}</div>`;
    }
    const ckSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5 9.5 17 19 7"/></svg>`;
    return filtered.map((p) => {
      const isAct = p.id === state.activeProjectId;
      return `<div class="ta-ctx-proj-row${isAct ? " is-active" : ""}">
        <button type="button" class="ta-ctx-proj-pick" data-a="ta-ctx-pick-project" data-id="${esc(p.id)}">
          <span class="ta-ctx-proj-left">
            <span class="ta-proj-folder-ico is-${esc(p.color || "blue")}">${railSvgs.folder}</span>
            <span class="ta-ctx-proj-name">${esc(p.title)}</span>
          </span>
          <span class="ta-ctx-proj-check">${isAct ? ckSvg : ""}</span>
        </button>
        <button type="button" class="ta-ctx-proj-gear" data-a="ta-edit-project" data-id="${esc(p.id)}" title="Настроить проект" aria-label="Настроить проект">${railSvgs.gear}</button>
      </div>`;
    }).join("");
  }

  function sortPinnedFirst(items) {
    return (items || []).slice().sort((a, b) => {
      const pa = a && a.isPinned ? 1 : 0;
      const pb = b && b.isPinned ? 1 : 0;
      if (pb !== pa) return pb - pa;
      const sa = Number(a && a.sortOrder) || 0;
      const sb = Number(b && b.sortOrder) || 0;
      if (sa !== sb) return sa - sb;
      return 0;
    });
  }

  function resolveMovedPinned(reordered, insertIdx, curPinned) {
    const prev = insertIdx > 0 ? reordered[insertIdx - 1] : null;
    const next = insertIdx < reordered.length - 1 ? reordered[insertIdx + 1] : null;
    if (next && next.isPinned) return true;
    if (prev && !prev.isPinned) return false;
    return Boolean(curPinned);
  }

  function applyFlatListReorder(rawItems, movedId, targetId, position) {
    if (!movedId || !targetId || movedId === targetId) return null;
    const sorted = sortPinnedFirst(rawItems || []);
    const movedIdx = sorted.findIndex((x) => x && x.id === movedId);
    if (movedIdx < 0) return null;
    const [moved] = sorted.splice(movedIdx, 1);
    const tIdx = sorted.findIndex((x) => x && x.id === targetId);
    if (tIdx < 0) return null;
    const insertIdx = position === "after" ? tIdx + 1 : tIdx;
    const origPinned = Boolean(moved.isPinned);
    sorted.splice(insertIdx, 0, moved);
    const desiredPinned = resolveMovedPinned(sorted, insertIdx, origPinned);
    moved.isPinned = desiredPinned;
    sorted.forEach((item, idx) => {
      if (item) item.sortOrder = (idx + 1) * 10;
    });
    return {
      reordered: sorted,
      orderedIds: sorted.map((x) => x.id),
      moved,
      pinChanged: desiredPinned !== origPinned,
      desiredPinned
    };
  }

  async function commitRailDrop(drag, plan) {
    if (!drag || !drag.id || !plan) return false;
    const kind = drag.kind;
    if (kind === "project") {
      const res = applyFlatListReorder(state.data.workProjects, drag.id, plan.targetId, plan.position);
      if (!res) return false;
      state.data.workProjects = res.reordered;
      renderApp();
      try {
        if (res.pinChanged) {
          await apiCall(`/api/teacher-agent/work-projects/${encodeURIComponent(drag.id)}`, {
            method: "PATCH",
            body: JSON.stringify({ isPinned: res.desiredPinned })
          });
        }
        await apiCall("/api/teacher-agent/work-projects/reorder", {
          method: "POST",
          body: JSON.stringify({ orderedIds: res.orderedIds })
        });
        await refreshState();
      } catch (e) { notify((e && e.message) || "Не удалось сохранить порядок проектов"); }
      return true;
    }
    if (kind === "chat") {
      const res = applyFlatListReorder(state.data.chatSessions, drag.id, plan.targetId, plan.position);
      if (!res) return false;
      state.data.chatSessions = res.reordered;
      renderApp();
      try {
        if (res.pinChanged) {
          await apiCall(`/api/teacher-agent/chat-sessions/${encodeURIComponent(drag.id)}`, {
            method: "PATCH",
            body: JSON.stringify({ isPinned: res.desiredPinned })
          });
        }
        await apiCall("/api/teacher-agent/chat-sessions/reorder", {
          method: "POST",
          body: JSON.stringify({ orderedIds: res.orderedIds })
        });
        await refreshState();
      } catch (e) { notify((e && e.message) || "Не удалось сохранить порядок чатов"); }
      return true;
    }
    if (kind === "work-chat") {
      const allWork = Array.isArray(state.data.workSessions) ? state.data.workSessions.slice() : [];
      const moved = allWork.find((s) => s && s.id === drag.id);
      if (!moved) return false;
      const origProjectId = String(moved.projectId || "");
      const targetProjectId = String(plan.targetProjectId || "");
      const projectChanged = origProjectId !== targetProjectId;
      const origPinned = Boolean(moved.isPinned);

      const bucket = sortPinnedFirst(
        allWork.filter((s) => s && s.id !== drag.id && String(s.projectId || "") === targetProjectId)
      );
      let insertIdx = -1;
      if (plan.targetId && (plan.position === "before" || plan.position === "after")) {
        const tIdx = bucket.findIndex((s) => s && s.id === plan.targetId);
        if (tIdx >= 0) insertIdx = plan.position === "after" ? tIdx + 1 : tIdx;
      }
      if (insertIdx < 0) {
        const firstUnpinned = bucket.findIndex((s) => !s.isPinned);
        insertIdx = firstUnpinned === -1 ? bucket.length : firstUnpinned;
      }
      if (insertIdx === bucket.findIndex((s) => s.id === drag.id)) return false;

      moved.projectId = targetProjectId || null;
      bucket.splice(insertIdx, 0, moved);
      const desiredPinned = resolveMovedPinned(bucket, insertIdx, origPinned);
      moved.isPinned = desiredPinned;
      const pinChanged = desiredPinned !== origPinned;

      const projectsOrdered = sortPinnedFirst(state.data.workProjects || []);
      const validProjIds = new Set(projectsOrdered.map((p) => p && p.id).filter(Boolean));
      const rebuilt = [];
      projectsOrdered.forEach((p) => {
        if (!p || !p.id) return;
        const listForProj = p.id === targetProjectId
          ? bucket
          : sortPinnedFirst(allWork.filter((s) => s && s.id !== drag.id && s.projectId === p.id));
        listForProj.forEach((s) => rebuilt.push(s));
      });
      const ungroupedList = targetProjectId === ""
        ? bucket
        : sortPinnedFirst(allWork.filter((s) => s && s.id !== drag.id && (!s.projectId || !validProjIds.has(s.projectId))));
      ungroupedList.forEach((s) => rebuilt.push(s));
      rebuilt.forEach((s, idx) => {
        if (s) s.sortOrder = (idx + 1) * 10;
      });
      state.data.workSessions = rebuilt;
      if (targetProjectId) {
        if (!state.collapsedProjects || typeof state.collapsedProjects !== "object") state.collapsedProjects = {};
        state.collapsedProjects[targetProjectId] = false;
      }
      if (drag.id === state.activeWorkSessionId) {
        state.activeProjectId = targetProjectId;
      }
      renderApp();
      try {
        if (pinChanged) {
          await apiCall(`/api/teacher-agent/work-sessions/${encodeURIComponent(drag.id)}`, {
            method: "PATCH",
            body: JSON.stringify({ isPinned: desiredPinned })
          });
        }
        const reorderPayload = { orderedIds: rebuilt.map((s) => s.id) };
        if (projectChanged) {
          reorderPayload.movedId = drag.id;
          reorderPayload.projectId = targetProjectId || null;
          reorderPayload.clearProject = !targetProjectId;
        }
        await apiCall("/api/teacher-agent/work-sessions/reorder", {
          method: "POST",
          body: JSON.stringify(reorderPayload)
        });
        await refreshState();
      } catch (e) { notify((e && e.message) || "Не удалось переместить чат"); }
      return true;
    }
    return false;
  }

  function getBusySessionsInfo(mode) {
    const ids = new Set();
    const ephemeral = [];
    const turns = state.activeTurns && typeof state.activeTurns === "object"
      ? Object.values(state.activeTurns).filter(Boolean)
      : [];
    if (turns.length > 0) {
      turns.forEach((t) => {
        if (!t || t.mode !== mode) return;
        const tSid = String(t.sessionId || "new");
        if (tSid && tSid !== "new" && !tSid.startsWith("pending-")) {
          ids.add(tSid);
        } else {
          ephemeral.push({
            sessionId: tSid || "new",
            pendingTitle: String(t.pendingTitle || (t.streamMsg && t.streamMsg.pendingTitle) || "Новый чат")
          });
        }
      });
      return { ids, ephemeral };
    }
    if (!state.busy) return { ids, ephemeral };
    if (state.streamMsg && !state.streamMsg._turnOwned) {
      if (state.streamMsg.mode !== mode) return { ids, ephemeral };
      const sSid = String(state.streamMsg.sessionId || "new");
      if (sSid && sSid !== "new") ids.add(sSid);
      else ephemeral.push({ sessionId: "new", pendingTitle: String(state.streamMsg.pendingTitle || "Новый чат") });
      return { ids, ephemeral };
    }
    if (activeSessionMode() !== mode) return { ids, ephemeral };
    const sid = (mode === "work" ? state.activeWorkSessionId : state.activeChatSessionId) || "new";
    if (sid && sid !== "new") ids.add(String(sid));
    else ephemeral.push({ sessionId: "new", pendingTitle: "Новый чат" });
    return { ids, ephemeral };
  }

  function getBusySessionInfo(mode) {
    const info = getBusySessionsInfo(mode);
    const firstId = info.ids.values().next().value;
    if (firstId) return { sessionId: firstId, pendingTitle: "Новый чат" };
    if (info.ephemeral.length) return info.ephemeral[0];
    return null;
  }

  function renderRailStatusHTML(isThinking, isUnread) {
    if (isThinking) {
      return '<span class="ta-rail-dots-loader" role="status" aria-label="Генерирует ответ"><span></span><span></span><span></span><span></span></span>';
    }
    if (isUnread) {
      return '<span class="ta-rail-unread-dot" title="Есть непросмотренный ответ" aria-label="Есть непросмотренный ответ"></span>';
    }
    return "";
  }

  function renderChatsRailHTML(sessionsList, activeSessId, modeSegHTML, opts) {
    const query = String(state.chatSearch || "").trim().toLowerCase();
    const sorted = sortPinnedFirst(sessionsList);
    const filtered = query
      ? sorted.filter((s) => `${s.title || ""} ${s.lastMessagePreview || ""}`.toLowerCase().indexOf(query) !== -1)
      : sorted;
    const pinnedItems = filtered.filter((s) => s.isPinned);
    const regularItems = filtered.filter((s) => !s.isPinned);
    const busyInfo = getBusySessionsInfo("chat");
    const unreadMap = (state.unreadSessions && typeof state.unreadSessions === "object") ? state.unreadSessions : {};

    const renderChatRow = (s) => {
      const isAct = s.id === activeSessId;
      if (state.renamingChatId === s.id) {
        return `<form class="ta-rail-rename-form" data-f="ta-chat-rename-form" data-id="${esc(s.id)}">
          <input type="text" class="ta-rail-rename-inp" id="ta-chat-rename-inp" data-ta-input="renamingChatTitle" value="${esc(state.renamingChatTitle || "")}" placeholder="Название чата" aria-label="Название чата" maxlength="80">
          <button type="submit" class="ta-rail-act-btn is-save" title="Сохранить" aria-label="Сохранить">✓</button>
          <button type="button" class="ta-rail-act-btn" data-a="ta-rename-chat-cancel" title="Отмена" aria-label="Отмена">×</button>
        </form>`;
      }
      const isThinking = busyInfo.ids.has(s.id);
      const isUnread = !isThinking && !isAct && Boolean(unreadMap[s.id]);
      return `<div class="ta-rail-row${isAct ? " is-active" : ""}${s.isPinned ? " is-pinned" : ""}${isThinking ? " is-thinking" : ""}${isUnread ? " is-unread" : ""}" data-drag-kind="chat" data-drag-id="${esc(s.id)}" data-pinned="${s.isPinned ? "1" : "0"}" data-thinking="${isThinking ? "1" : "0"}" data-unread="${isUnread ? "1" : "0"}">
        ${s.isPinned ? `<button type="button" class="ta-pin-dot ta-pin-dot-btn is-rail-pin" data-a="ta-pin-chat" data-id="${esc(s.id)}" data-pinned="1" title="Открепить" aria-label="Открепить">${railSvgs.pin}</button>` : ""}
        <button type="button" class="ta-rail-item" data-a="ta-select-session" data-id="${esc(s.id)}">
          <span class="ta-rail-item-title">${esc(s.title)}</span>
          ${renderRailStatusHTML(isThinking, isUnread)}
        </button>
        <div class="ta-rail-acts">
          <button type="button" class="ta-rail-act-btn${s.isPinned ? " is-on" : ""}" data-a="ta-pin-chat" data-id="${esc(s.id)}" data-pinned="${s.isPinned ? "1" : "0"}" title="${s.isPinned ? "Открепить" : "Закрепить"}" aria-label="${s.isPinned ? "Открепить" : "Закрепить"}">${railSvgs.pin}</button>
          <button type="button" class="ta-rail-act-btn" data-a="ta-rename-chat-open" data-id="${esc(s.id)}" data-title="${esc(s.title)}" title="Переименовать" aria-label="Переименовать">${railSvgs.pencil}</button>
          <button type="button" class="ta-rail-act-btn is-del" data-a="ta-delete-session" data-id="${esc(s.id)}" title="Удалить" aria-label="Удалить">×</button>
        </div>
      </div>`;
    };

    const ephemeralThinkingHTML = (!query && busyInfo.ephemeral.length)
      ? busyInfo.ephemeral.map((ep) => {
          const isActNew = !activeSessId && !state.chatNewBlank && ep.sessionId === "new";
          return `<div class="ta-rail-row${isActNew ? " is-active" : ""} is-thinking is-ephemeral" data-thinking="1">
            <div class="ta-rail-item">
              <span class="ta-rail-item-title">${esc(ep.pendingTitle || "Новый чат")}</span>
              ${renderRailStatusHTML(true, false)}
            </div>
          </div>`;
        }).join("")
      : "";

    const listHTML = (filtered.length || ephemeralThinkingHTML)
      ? `${pinnedItems.length ? `<div class="ta-rail-section-label">Закреплённые</div><div class="ta-rail-list">${pinnedItems.map(renderChatRow).join("")}</div>` : ""}
         ${(regularItems.length || ephemeralThinkingHTML) ? `${pinnedItems.length ? `<div class="ta-rail-section-label">Диалоги</div>` : ""}<div class="ta-rail-list">${ephemeralThinkingHTML}${regularItems.map(renderChatRow).join("")}</div>` : ""}`
      : `<div class="small muted" style="padding:8px 6px">${query ? "Чаты по запросу не найдены" : "Сохранённых чатов пока нет — напишите первое сообщение"}</div>`;

    const unifiedSide = Boolean(opts && opts.unifiedSide);
    const sectionHeadHTML = `<div class="ta-rail-section-head">
        <div class="ta-rail-head-title">${railSvgs.chat}<span>Чаты</span><span class="ta-session-count">${sessionsList.length}</span></div>
        ${unifiedSide ? "" : `<div class="ta-rail-head-acts">
          <button type="button" class="ta-rail-icon-btn ta-rail-close-mobile" data-a="ta-rail-close" title="Скрыть панель" aria-label="Скрыть панель">${railSvgs.close}</button>
        </div>`}
      </div>`;
    const newBtnHTML = `<button type="button" class="ta-rail-new-btn" id="ta-new-chat-btn" data-a="ta-new-session">
        ${railSvgs.plus}
        <span>Новый чат</span>
      </button>`;
    const bodyHTML = `<div class="ta-rail-body">
        ${unifiedSide ? `${newBtnHTML}${sectionHeadHTML}` : `${sectionHeadHTML}${newBtnHTML}`}
        <div class="ta-rail-scroll">${listHTML}</div>
      </div>`;
    return unifiedSide
      ? bodyHTML
      : `<div class="ta-rail-head ta-rail-mode-head">${modeSegHTML || ""}</div>
      ${bodyHTML}`;
  }

  function renderProjectsRailHTML(workSessionsList, activeSessId, modeSegHTML, opts) {
    const projects = sortPinnedFirst(state.data.workProjects || []);
    const courses = state.data.courses || [];
    const courseMap = {};
    courses.forEach((c) => { if (c && c.id) courseMap[c.id] = c.title || c.id; });
    const projMap = {};
    const sessionsByProj = {};
    projects.forEach((p) => { if (p && p.id) { projMap[p.id] = p; sessionsByProj[p.id] = []; } });
    const ungroupedRaw = [];
    sortPinnedFirst(workSessionsList || []).forEach((s) => {
      if (!s) return;
      if (s.projectId && sessionsByProj[s.projectId]) sessionsByProj[s.projectId].push(s);
      else ungroupedRaw.push(s);
    });

    const pQuery = String(state.projectSearch || "").trim().toLowerCase();
    const visibleProjects = [];
    projects.forEach((p) => {
      const pChats = sessionsByProj[p.id] || [];
      if (!pQuery) {
        visibleProjects.push({ proj: p, chats: pChats });
        return;
      }
      const pMatch = `${p.title || ""} ${courseMap[p.courseId] || ""}`.toLowerCase().indexOf(pQuery) !== -1;
      const matchedChats = pChats.filter((s) => `${s.title || ""} ${s.lastMessagePreview || ""}`.toLowerCase().indexOf(pQuery) !== -1);
      if (pMatch) visibleProjects.push({ proj: p, chats: pChats });
      else if (matchedChats.length) visibleProjects.push({ proj: p, chats: matchedChats });
    });
    const visibleUngrouped = pQuery
      ? ungroupedRaw.filter((s) => `${s.title || ""} ${s.lastMessagePreview || ""}`.toLowerCase().indexOf(pQuery) !== -1)
      : ungroupedRaw;

    function nextDefaultProjectTitle() {
      const existing = new Set((state.data.workProjects || []).map((p) => String((p && p.title) || "").trim().toLowerCase()));
      let n = 1;
      while (existing.has(`проект ${n}`)) n++;
      return `Проект ${n}`;
    }

    const isAiMode = isAiWorkspaceMode();
    const pf = state.projectForm || defaultProjectFormState(isAiMode ? "remote" : "courses");
    const srcMode = (pf.sourceMode === "remote" || pf.sourceMode === "computer")
      ? pf.sourceMode
      : (isAiMode ? "remote" : "courses");
    const srcUploadSvg = `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="12" y1="18" x2="12" y2="12"/><polyline points="9 15 12 12 15 15"/></svg>`;
    const srcDriveSvg = `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="12 3 21 19 3 19"/><line x1="7.5" y1="11" x2="16.5" y2="11"/></svg>`;
    const srcGitSvg = `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M9 19c-4 1.2-4-2-5-2m10 4v-3.5c0-1 .1-1.4-.5-2 2.8-.3 5.5-1.4 5.5-6a4.6 4.6 0 0 0-1.3-3.2 4.2 4.2 0 0 0-.1-3.2s-1.1-.3-3.5 1.3a12.3 12.3 0 0 0-6.2 0C6.5 6.8 5.4 7.1 5.4 7.1a4.2 4.2 0 0 0-.1 3.2A4.6 4.6 0 0 0 4 13.5c0 4.6 2.7 5.7 5.5 6-.6.5-.6 1.2-.5 2V21"/></svg>`;
    const pfFiles = Array.isArray(pf.files) ? pf.files : [];
    const pfFilesHTML = pfFiles.length
      ? `<div class="ta-proj-files-list">${pfFiles.map((f, idx) => `<span class="ta-proj-file-chip">${railSvgs.file}<span class="ta-proj-file-name">${esc(f.name)}${f.extracting ? " · читаю…" : ""}</span><button type="button" class="ta-proj-file-x" data-a="ta-proj-file-remove" data-idx="${idx}" aria-label="Убрать файл" title="Убрать файл">×</button></span>`).join("")}</div>`
      : "";
    let sourceBodyHTML = "";
    if (srcMode === "remote") {
      const rConns = (state.data && state.data.remoteConnections) || {};
      const rOauth = (state.data && state.data.remoteOauth) || {};
      const gConn = rConns.gdrive && rConns.gdrive.connected ? rConns.gdrive : null;
      const ghConn = rConns.github && rConns.github.connected ? rConns.github : null;
      const rc = pf.remoteConfig && typeof pf.remoteConfig === "object" ? pf.remoteConfig : {};
      const gSrc = rc.gdrive && (rc.gdrive.id || rc.gdrive.url) ? rc.gdrive : null;
      const ghSrc = rc.github && (rc.github.repo || rc.github.url) ? rc.github : null;
      const gStatusText = gSrc
        ? `Подключено · ${Number(gSrc.syncedCount || 1)} ф.`
        : (gConn ? (gConn.accountLabel || gConn.accountEmail || "Подключён") : "Не подключён");
      const ghStatusText = ghSrc
        ? `Подключено · ${Number(ghSrc.syncedCount || 1)} ф.`
        : (ghConn ? (ghConn.accountLabel || ghConn.accountEmail || "Подключён") : "Не подключён");
      const gConnected = Boolean(gConn || gSrc);
      const ghConnected = Boolean(ghConn || ghSrc);
      const curLocPath = ((typeof location !== "undefined" && location.pathname) ? location.pathname : "/teacher")
        + ((typeof location !== "undefined" && location.hash) ? location.hash : "");
      const gdrivePanelHTML = pf.remoteProvider === "gdrive"
        ? `<div class="ta-proj-remote-panel" id="ta-remote-panel-gdrive">
            <div class="ta-remote-panel-head">
              ${gConn
                ? `<span>Google Drive: <b>${esc(gConn.accountLabel || gConn.accountEmail || "подключён")}</b></span>
                   <button type="button" class="ta-remote-link-btn is-danger" data-a="ta-remote-disconnect" data-kind="gdrive">Отключить</button>`
                : ((rOauth.google || rOauth.gdrive)
                    ? `<a class="ta-remote-oauth-btn" href="/api/auth/google/start?mode=link&scope=drive&next=${encodeURIComponent(curLocPath)}">Подключить Google Drive (OAuth)</a>`
                    : `<span>Вставьте ссылку на открытый файл или папку Drive / Docs</span>`)}
            </div>
            <div class="ta-remote-inp-row">
              <input type="url" class="ta-proj-form-inp" id="ta-proj-gdrive-url" data-ta-input="projGdriveUrl" value="${esc(pf.gdriveUrl || "")}" placeholder="https://drive.google.com/file/d/..." aria-label="Ссылка на Google Drive">
              <button type="button" class="btn sm ta-remote-go-btn" data-a="ta-remote-gdrive-import"${pf.remoteBusy ? " disabled" : ""}>${pf.remoteBusy ? "..." : "Загрузить"}</button>
            </div>
            ${gConn && Array.isArray(pf.remoteItems) && pf.remoteItems.length
              ? `<div class="ta-remote-picker-list">${pf.remoteItems.slice(0, 12).map((it) => `<button type="button" class="ta-remote-pick-row" data-a="ta-remote-gdrive-pick" data-file-id="${esc(it.id)}" data-file-name="${esc(it.name || "")}" data-is-folder="${it.isFolder ? "1" : "0"}" title="${esc(it.name || "")}"><span class="ta-remote-pick-name">${esc(it.name || it.id)}</span><span class="ta-remote-pick-tag">${it.isFolder ? "папка" : "файл"}</span></button>`).join("")}</div>`
              : ""}
            ${pf.remoteError ? `<div class="ta-remote-err">${esc(pf.remoteError)}</div>` : ""}
            ${gSrc
              ? `<div class="ta-remote-synced"><span>✓ ${esc(gSrc.name || gSrc.url || "Google Drive")} · ${Number(gSrc.syncedCount || 1)} ф.</span><button type="button" class="ta-remote-link-btn" data-a="ta-remote-gdrive-import" data-refresh="1">Обновить</button></div>`
              : ""}
          </div>`
        : "";
      const githubPanelHTML = pf.remoteProvider === "github"
        ? `<div class="ta-proj-remote-panel" id="ta-remote-panel-github">
            <div class="ta-remote-panel-head">
              ${ghConn
                ? `<span>GitHub: <b>${esc(ghConn.accountLabel || ghConn.accountEmail || "подключён")}</b></span>
                   <button type="button" class="ta-remote-link-btn is-danger" data-a="ta-remote-disconnect" data-kind="github">Отключить</button>`
                : (rOauth.github
                    ? `<a class="ta-remote-oauth-btn" href="/api/auth/github/start?mode=link&scope=repo&next=${encodeURIComponent(curLocPath)}">Подключить GitHub (OAuth)</a>`
                    : `<span>Укажите public repo или ссылку github.com/owner/repo</span>`)}
            </div>
            <input type="text" class="ta-proj-form-inp" id="ta-proj-github-url" data-ta-input="projGithubRepo" value="${esc(pf.githubRepo || "")}" placeholder="owner/repo или https://github.com/owner/repo" aria-label="Репозиторий GitHub">
            <div class="ta-remote-split-row">
              <input type="text" class="ta-proj-form-inp" id="ta-proj-github-branch" data-ta-input="projGithubBranch" value="${esc(pf.githubBranch || "")}" placeholder="Ветка (main)" aria-label="Ветка GitHub">
              <input type="text" class="ta-proj-form-inp" id="ta-proj-github-path" data-ta-input="projGithubSubpath" value="${esc(pf.githubSubpath || "")}" placeholder="Путь (опц.)" aria-label="Путь в репозитории">
            </div>
            <button type="button" class="btn sm ta-remote-full-btn" data-a="ta-remote-github-import"${pf.remoteBusy ? " disabled" : ""}>${pf.remoteBusy ? "Импортирую..." : "Импортировать из GitHub"}</button>
            ${ghConn && Array.isArray(pf.remoteItems) && pf.remoteItems.length
              ? `<div class="ta-remote-picker-list">${pf.remoteItems.slice(0, 12).map((r) => `<button type="button" class="ta-remote-pick-row" data-a="ta-remote-github-pick" data-repo="${esc(r.fullName || "")}" data-branch="${esc(r.defaultBranch || "")}" title="${esc(r.fullName || "")}"><span class="ta-remote-pick-name">${esc(r.fullName || "")}</span><span class="ta-remote-pick-tag">${r.private ? "private" : "public"}</span></button>`).join("")}</div>`
              : ""}
            ${pf.remoteError ? `<div class="ta-remote-err">${esc(pf.remoteError)}</div>` : ""}
            ${ghSrc
              ? `<div class="ta-remote-synced"><span>✓ ${esc(ghSrc.repo || ghSrc.url || "GitHub")} · ${Number(ghSrc.syncedCount || 1)} ф.</span><button type="button" class="ta-remote-link-btn" data-a="ta-remote-github-import" data-refresh="1">Обновить</button></div>`
              : ""}
          </div>`
        : "";
      sourceBodyHTML = `<div class="ta-proj-src-box" id="ta-proj-src-remote">
        <label class="ta-proj-remote-btn" data-proj-upload-lbl="1">
          <span class="ta-proj-remote-left">${srcUploadSvg}<span>Загрузить файлы</span></span>
          <span class="ta-proj-remote-status">${pfFiles.length ? `${pfFiles.length} выбр.` : ".pdf .docx .xlsx .txt"}</span>
          <input type="file" id="ta-proj-files-inp" accept=".pdf,.docx,.doc,.xlsx,.xls,.xlsm,.pptx,.ppt,.odt,.ods,.odp,.rtf,.epub,.txt,.md,.sql,.csv,.py,.json,.js,.ts,.html,.css" multiple hidden>
        </label>
        ${pfFilesHTML}
        <button type="button" class="ta-proj-remote-btn${pf.remoteProvider === "gdrive" ? " is-open" : ""}${gConnected ? " is-connected" : ""}" data-a="ta-proj-remote-action" data-kind="gdrive" aria-expanded="${pf.remoteProvider === "gdrive"}">
          <span class="ta-proj-remote-left">${srcDriveSvg}<span>Google Drive</span></span>
          <span class="ta-proj-remote-status${gConnected ? " is-connected" : ""}">${esc(gStatusText)}</span>
        </button>
        ${gdrivePanelHTML}
        <button type="button" class="ta-proj-remote-btn${pf.remoteProvider === "github" ? " is-open" : ""}${ghConnected ? " is-connected" : ""}" data-a="ta-proj-remote-action" data-kind="github" aria-expanded="${pf.remoteProvider === "github"}">
          <span class="ta-proj-remote-left">${srcGitSvg}<span>GitHub</span></span>
          <span class="ta-proj-remote-status${ghConnected ? " is-connected" : ""}">${esc(ghStatusText)}</span>
        </button>
        ${githubPanelHTML}
      </div>`;
    } else if (srcMode === "computer") {
      sourceBodyHTML = `<div class="ta-proj-src-box" id="ta-proj-src-computer">
        <div class="ta-proj-pc-note">Работа с папками ПК доступна только в приложении</div>
        <div class="ta-proj-dl-btns">
          <button type="button" class="ta-proj-dl-btn" data-a="ta-proj-download-app" data-platform="exe">${railSvgs.win}<span>Скачать на компьютер</span></button>
          <button type="button" class="ta-proj-dl-btn" data-a="ta-proj-download-app" data-platform="dmg">${railSvgs.mac}<span>Скачать на Mac</span></button>
        </div>
      </div>`;
    } else {
      const selectedCourseObj = pf.courseId ? courses.find((c) => c && c.id === pf.courseId) : null;
      const selectedCourseLabel = selectedCourseObj ? selectedCourseObj.title : "Без привязки к курсу";
      const isCourseOpen = Boolean(state.projCourseMenuOpen);
      const showCourseSearch = courses.length >= 5;
      sourceBodyHTML = `<div class="ta-proj-field" id="ta-proj-src-courses">
        <label class="ta-proj-lbl" for="ta-proj-course-sel">На какой курс опираться</label>
        <div class="ta-proj-sel-wrap${isCourseOpen ? " is-open" : ""}" id="ta-proj-course-wrap">
          <button type="button" class="ta-proj-sel-face ta-proj-sel-btn${pf.courseId ? " has-val" : ""}${isCourseOpen ? " is-open" : ""}" id="ta-proj-course-sel" value="${esc(pf.courseId || "")}" data-a="ta-proj-course-toggle" role="combobox" aria-haspopup="listbox" aria-expanded="${isCourseOpen}" aria-controls="ta-proj-course-menu" aria-label="На какой курс опираться">
            <span class="ta-proj-sel-ico" aria-hidden="true">${railSvgs.book}</span>
            <span class="ta-proj-sel-val" id="ta-proj-course-val">${esc(selectedCourseLabel)}</span>
            <span class="ta-proj-sel-chev" aria-hidden="true"><svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg></span>
          </button>
          ${isCourseOpen ? `<div class="ta-proj-sel-menu" id="ta-proj-course-menu" role="listbox" aria-label="Выбор курса">
            ${showCourseSearch ? `<div class="ta-proj-sel-search-wrap"><input type="search" class="ta-proj-sel-search" id="ta-proj-course-search" data-ta-input="projCourseSearch" value="${esc(state.projCourseSearch || "")}" placeholder="Поиск курса..." aria-label="Поиск курса"></div>` : ""}
            <div class="ta-proj-sel-list" id="ta-proj-course-list">${renderProjCourseMenuItemsHTML(courses, pf.courseId || "", state.projCourseSearch || "")}</div>
          </div>` : ""}
        </div>
      </div>`;
    }
    const defaultProjTitle = nextDefaultProjectTitle();
    const formHTML = state.projectFormOpen
      ? `<form class="ta-proj-form" id="ta-project-form" data-f="ta-project-form">
          <div class="ta-proj-form-head">
            <div class="ta-proj-form-head-l">
              <span class="ta-proj-form-badge is-${esc(pf.color || "blue")}" aria-hidden="true">${railSvgs.folder}</span>
              <span class="ta-proj-form-title">${state.editingProjectId ? "Редактировать" : "Новый проект"}</span>
            </div>
            <button type="button" class="ta-proj-form-close" data-a="ta-project-form-cancel" title="Закрыть" aria-label="Закрыть">${railSvgs.close}</button>
          </div>
          <div class="ta-proj-field">
            <label class="ta-proj-lbl" for="ta-proj-title-inp">Название (необязательно)</label>
            <input type="text" class="ta-proj-form-inp" id="ta-proj-title-inp" data-ta-input="projTitle" value="${esc(pf.title || "")}" placeholder="${esc(defaultProjTitle)}" aria-label="Название проекта (необязательно)" maxlength="80">
          </div>
          <div class="ta-proj-src-seg" role="tablist" aria-label="Источник проекта">
            ${isAiMode ? "" : `<button type="button" role="tab" aria-selected="${srcMode === "courses"}" class="ta-proj-src-tab${srcMode === "courses" ? " is-active" : ""}" data-a="ta-proj-source-mode" data-mode="courses">${railSvgs.book}<span>Курсы</span></button>`}
            <button type="button" role="tab" aria-selected="${srcMode === "remote"}" class="ta-proj-src-tab${srcMode === "remote" ? " is-active" : ""}" data-a="ta-proj-source-mode" data-mode="remote">${railSvgs.cloud}<span>Remote</span></button>
            <button type="button" role="tab" aria-selected="${srcMode === "computer"}" class="ta-proj-src-tab${srcMode === "computer" ? " is-active" : ""}" data-a="ta-proj-source-mode" data-mode="computer">${railSvgs.pc}<span>Компьютер</span></button>
          </div>
          ${sourceBodyHTML}
          <div class="ta-proj-colors-row">
            <span class="ta-proj-lbl">Цвет</span>
            <div class="ta-proj-colors" role="radiogroup" aria-label="Цвет проекта">
              ${(PROJECT_COLORS || []).map((col) => `<button type="button" class="ta-proj-swatch${(pf.color || "blue") === col.id ? " is-active" : ""}" data-a="ta-project-color-pick" data-color="${esc(col.id)}" title="${esc(col.label)}" aria-label="${esc(col.label)}"><span class="ta-proj-dot is-${esc(col.id)}"></span></button>`).join("")}
            </div>
          </div>
          <div class="ta-proj-form-btns">
            <button type="submit" class="btn sm ta-proj-submit-btn">${state.editingProjectId ? "Сохранить" : "Создать проект"}</button>
            <button type="button" class="btn ghost sm ta-proj-cancel-btn" data-a="ta-project-form-cancel">Отмена</button>
          </div>
        </form>`
      : "";

    const workBusyInfo = getBusySessionsInfo("work");
    const workUnreadMap = (state.unreadSessions && typeof state.unreadSessions === "object") ? state.unreadSessions : {};
    const renderWorkChatRow = (s) => {
      const isAct = s.id === activeSessId;
      if (state.renamingWorkId === s.id) {
        return `<form class="ta-rail-rename-form" data-f="ta-work-rename-form" data-id="${esc(s.id)}">
          <input type="text" class="ta-rail-rename-inp" id="ta-work-rename-inp" data-ta-input="renamingWorkTitle" value="${esc(state.renamingWorkTitle || "")}" placeholder="Название чата" aria-label="Название чата" maxlength="80">
          <button type="submit" class="ta-rail-act-btn is-save" title="Сохранить" aria-label="Сохранить">✓</button>
          <button type="button" class="ta-rail-act-btn" data-a="ta-rename-work-cancel" title="Отмена" aria-label="Отмена">×</button>
        </form>`;
      }
      const isMenuOpen = state.openWorkMenuId === s.id;
      const isThinking = workBusyInfo.ids.has(s.id);
      const isUnread = !isThinking && !isAct && Boolean(workUnreadMap[s.id]);
      const ageTxt = formatRelativeAge(s.updatedAt || s.createdAt);
      const rightMetaHTML = (isThinking || isUnread)
        ? renderRailStatusHTML(isThinking, isUnread)
        : (ageTxt ? `<span class="ta-proj-chat-age">${esc(ageTxt)}</span>` : "");
      return `<div class="ta-proj-chat-row${isAct ? " is-active" : ""}${s.isPinned ? " is-pinned" : ""}${isMenuOpen ? " is-menu-open" : ""}${isThinking ? " is-thinking" : ""}${isUnread ? " is-unread" : ""}" data-drag-kind="work-chat" data-drag-id="${esc(s.id)}" data-project-id="${esc(s.projectId || "")}" data-thinking="${isThinking ? "1" : "0"}" data-unread="${isUnread ? "1" : "0"}">
        ${s.isPinned ? `<button type="button" class="ta-pin-dot ta-pin-dot-btn is-work-pin" data-a="ta-pin-work" data-id="${esc(s.id)}" data-pinned="1" title="Открепить" aria-label="Открепить">${railSvgs.pin}</button>` : ""}
        <button type="button" class="ta-proj-chat-btn" data-a="ta-select-session" data-id="${esc(s.id)}">
          <span class="ta-proj-chat-title">${esc(s.title)}</span>
          ${rightMetaHTML}
        </button>
        <div class="ta-proj-chat-acts">
          <button type="button" class="ta-rail-act-btn${s.isPinned ? " is-on" : ""}" data-a="ta-pin-work" data-id="${esc(s.id)}" data-pinned="${s.isPinned ? "1" : "0"}" title="${s.isPinned ? "Открепить" : "Закрепить"}" aria-label="${s.isPinned ? "Открепить" : "Закрепить"}">${railSvgs.pin}</button>
          <button type="button" class="ta-rail-act-btn" data-a="ta-work-menu-toggle" data-id="${esc(s.id)}" title="Действия с чатом" aria-label="Действия с чатом" aria-expanded="${isMenuOpen}">${railSvgs.dots}</button>
        </div>
        ${isMenuOpen ? `<div class="ta-rail-row-menu" id="ta-work-row-menu" role="menu">
          <button type="button" class="ta-rail-row-menu-item" role="menuitem" data-a="ta-pin-work" data-id="${esc(s.id)}" data-pinned="${s.isPinned ? "1" : "0"}">${railSvgs.pin}<span>${s.isPinned ? "Открепить чат" : "Закрепить чат"}</span></button>
          <button type="button" class="ta-rail-row-menu-item" role="menuitem" data-a="ta-rename-work-open" data-id="${esc(s.id)}" data-title="${esc(s.title)}">${railSvgs.pencil}<span>Переименовать</span></button>
          <button type="button" class="ta-rail-row-menu-item is-danger" role="menuitem" data-a="ta-delete-session" data-id="${esc(s.id)}">${railSvgs.close}<span>Удалить чат</span></button>
        </div>` : ""}
      </div>`;
    };

    const collapsedMap = (state.collapsedProjects && typeof state.collapsedProjects === "object") ? state.collapsedProjects : {};
    const projGroupsHTML = visibleProjects.length
      ? visibleProjects.map(({ proj: p, chats: pChats }) => {
          const isActProj = p.id === state.activeProjectId;
          const isCollapsed = Boolean(collapsedMap[p.id]) && !pQuery;
          const isProjMenuOpen = state.openProjMenuId === p.id;
          return `<div class="ta-proj-group${p.isPinned ? " is-pinned" : ""}" data-project-id="${esc(p.id)}" data-drag-kind="project" data-drag-id="${esc(p.id)}">
            <div class="ta-proj-folder-row${isActProj ? " is-active" : ""}${p.isPinned ? " is-pinned" : ""}${isProjMenuOpen ? " is-menu-open" : ""}">
              <button type="button" class="ta-proj-folder-ico-btn" data-a="ta-toggle-project-folder" data-id="${esc(p.id)}" aria-expanded="${!isCollapsed}" title="${isCollapsed ? "Раскрыть проект" : "Свернуть проект"}">
                <span class="ta-proj-folder-ico is-${esc(p.color || "blue")}">${railSvgs.folder}</span>
              </button>
              ${p.isPinned ? `<button type="button" class="ta-pin-dot ta-pin-dot-btn is-proj-pin" data-a="ta-pin-project" data-id="${esc(p.id)}" data-pinned="1" title="Открепить проект" aria-label="Открепить проект">${railSvgs.pin}</button>` : ""}
              <button type="button" class="ta-proj-folder-btn" data-a="ta-toggle-project-folder" data-id="${esc(p.id)}" aria-expanded="${!isCollapsed}">
                <span class="ta-proj-folder-title">${esc(p.title)}</span>
              </button>
              <div class="ta-proj-folder-acts">
                <button type="button" class="ta-rail-act-btn${p.isPinned ? " is-on" : ""}" data-a="ta-pin-project" data-id="${esc(p.id)}" data-pinned="${p.isPinned ? "1" : "0"}" title="${p.isPinned ? "Открепить проект" : "Закрепить проект"}" aria-label="${p.isPinned ? "Открепить проект" : "Закрепить проект"}">${railSvgs.pin}</button>
                <button type="button" class="ta-rail-act-btn" data-a="ta-proj-menu-toggle" data-id="${esc(p.id)}" title="Настройки проекта" aria-label="Настройки проекта" aria-expanded="${isProjMenuOpen}">${railSvgs.dots}</button>
                <button type="button" class="ta-rail-act-btn" data-a="ta-new-project-chat" data-id="${esc(p.id)}" title="Новый чат в проекте" aria-label="Новый чат в проекте">${railSvgs.plus}</button>
              </div>
              ${isProjMenuOpen ? `<div class="ta-rail-row-menu" id="ta-proj-row-menu" role="menu">
                <button type="button" class="ta-rail-row-menu-item" role="menuitem" data-a="ta-edit-project" data-id="${esc(p.id)}">${railSvgs.gear}<span>Настроить проект</span></button>
                ${p.remoteConfig && (p.remoteConfig.gdrive || p.remoteConfig.github) ? `<button type="button" class="ta-rail-row-menu-item" role="menuitem" data-a="ta-sync-project-remote" data-id="${esc(p.id)}">${railSvgs.cloud}<span>Синхронизировать</span></button>` : ""}
                <button type="button" class="ta-rail-row-menu-item" role="menuitem" data-a="ta-pin-project" data-id="${esc(p.id)}" data-pinned="${p.isPinned ? "1" : "0"}">${railSvgs.pin}<span>${p.isPinned ? "Открепить проект" : "Закрепить проект"}</span></button>
                <button type="button" class="ta-rail-row-menu-item is-danger" role="menuitem" data-a="ta-delete-project" data-id="${esc(p.id)}">${railSvgs.close}<span>Удалить проект</span></button>
              </div>` : ""}
            </div>
            ${!isCollapsed ? `<div class="ta-proj-chats" data-drop-project="${esc(p.id)}">
              ${pChats.length ? pChats.map(renderWorkChatRow).join("") : `<button type="button" class="ta-proj-empty-add" data-a="ta-new-project-chat" data-id="${esc(p.id)}">${railSvgs.plus}<span>Новый чат</span></button>`}
            </div>` : ""}
          </div>`;
        }).join("")
      : ((state.projectFormOpen && !pQuery) ? "" : `<div class="ta-proj-empty-note">${pQuery ? "Ничего не найдено" : "Проектов пока нет — создайте первый"}</div>`);

    const ungroupedHTML = visibleUngrouped.length
      ? `<div class="ta-proj-ungrouped" data-drop-project="">
          <div class="ta-proj-ungrouped-head">Без проекта</div>
          <div class="ta-proj-chats is-ungrouped" data-drop-project="">${visibleUngrouped.map(renderWorkChatRow).join("")}</div>
        </div>`
      : `<div class="ta-proj-ungrouped is-empty-drop" data-drop-project="">
          <div class="ta-proj-ungrouped-head">Перетащите сюда — Без проекта</div>
        </div>`;

    const unifiedSide = Boolean(opts && opts.unifiedSide);
    const searchOpen = Boolean(state.projectSearchOpen || state.projectSearch);
    const bodyHTML = `<div class="ta-rail-body">
        <button type="button" class="ta-rail-new-btn" id="ta-new-work-btn" data-a="ta-new-session">
          ${railSvgs.plus}
          <span>Новый чат</span>
        </button>
        <div class="ta-rail-section-head ta-proj-rail-head">
          <div class="ta-rail-head-title"><span>Проекты</span></div>
          <div class="ta-rail-head-acts">
            <button type="button" class="ta-rail-icon-btn${searchOpen ? " is-open" : ""}" id="ta-proj-search-toggle" data-a="ta-project-search-toggle" title="Поиск проектов и чатов" aria-label="Поиск проектов и чатов" aria-expanded="${searchOpen}">${railSvgs.filter}</button>
            <button type="button" class="ta-rail-icon-btn${state.projectFormOpen ? " is-open" : ""}" id="ta-proj-add-btn" data-a="ta-project-form-toggle" title="${state.projectFormOpen ? "Скрыть форму проекта" : "Новый проект"}" aria-label="${state.projectFormOpen ? "Скрыть форму проекта" : "Новый проект"}" aria-expanded="${Boolean(state.projectFormOpen)}">${railSvgs.folderPlus}</button>
            ${unifiedSide ? "" : `<button type="button" class="ta-rail-icon-btn ta-rail-close-mobile" data-a="ta-rail-close" title="Скрыть панель" aria-label="Скрыть панель">${railSvgs.close}</button>`}
          </div>
        </div>
        ${searchOpen ? `<div class="ta-rail-search">
          ${railSvgs.search}
          <input type="search" class="ta-rail-search-inp" id="ta-project-search" data-ta-input="projectSearch" value="${esc(state.projectSearch || "")}" placeholder="Поиск проектов и чатов…" aria-label="Поиск проектов и чатов">
          ${state.projectSearch ? `<button type="button" class="ta-rail-clear" data-a="ta-project-search-clear" title="Очистить" aria-label="Очистить">×</button>` : ""}
        </div>` : ""}
        ${formHTML}
        <div class="ta-rail-scroll ta-proj-tree-scroll">
          ${projGroupsHTML}
          ${ungroupedHTML}
        </div>
      </div>`;
    return unifiedSide
      ? bodyHTML
      : `<div class="ta-rail-head ta-rail-mode-head">${modeSegHTML || ""}</div>
      ${bodyHTML}`;
  }


  const RAIL_COLLAPSE_THRESHOLD = 115;
  let _railDrag = null;
  let _railResizerBound = false;

  function clampRailWidth(raw, bodyWidth) {
    const defW = TA.RAIL_WIDTH_DEFAULT || 272;
    const minW = TA.RAIL_WIDTH_MIN || 216;
    const maxCfg = TA.RAIL_WIDTH_MAX || 460;
    const maxW = bodyWidth > 0 ? Math.min(maxCfg, Math.max(minW, Math.floor(bodyWidth * 0.48))) : maxCfg;
    const n = Math.round(Number(raw) || defW);
    return Math.max(minW, Math.min(maxW, n));
  }

  function applyRailWidth(px, persist) {
    const defW = TA.RAIL_WIDTH_DEFAULT || 272;
    const bodyEl = typeof document !== "undefined" && typeof document.getElementById === "function"
      ? document.getElementById("ta-workspace-body")
      : null;
    const bodyWidth = bodyEl && typeof bodyEl.getBoundingClientRect === "function"
      ? bodyEl.getBoundingClientRect().width
      : 0;
    const w = clampRailWidth(px, bodyWidth);
    state.railWidth = w;
    try {
      if (bodyEl && bodyEl.style && typeof bodyEl.style.setProperty === "function") {
        bodyEl.style.setProperty("--ta-rail-w", `${w}px`);
      }
      if (typeof document !== "undefined" && typeof document.getElementById === "function") {
        const resizer = document.getElementById("ta-rail-resizer");
        if (resizer && typeof resizer.setAttribute === "function") {
          resizer.setAttribute("aria-valuenow", String(w));
        }
      }
      if (persist && typeof localStorage !== "undefined") {
        const key = TA.RAIL_WIDTH_LS || "vektor-ta:rail-width";
        if (w === defW) localStorage.removeItem(key);
        else localStorage.setItem(key, String(w));
      }
    } catch (e) { /* игнор */ }
    return w;
  }

  function ensureRailResizerListeners() {
    if (_railResizerBound || typeof document === "undefined" || typeof document.addEventListener !== "function") return;
    _railResizerBound = true;
    function endRailDrag(commit) {
      if (!_railDrag) return;
      const drag = _railDrag;
      _railDrag = null;
      try {
        if (document.body && document.body.classList) document.body.classList.remove("is-ta-rail-resizing");
        if (drag.bodyEl && drag.bodyEl.classList) drag.bodyEl.classList.remove("is-resizing", "is-will-collapse");
        if (drag.el && drag.el.classList) drag.el.classList.remove("is-dragging");
      } catch (e) { /* игнор */ }
      if (!commit) return;
      if (drag.willCollapse) {
        state.railCollapsed = true;
        renderApp();
      } else {
        applyRailWidth(drag.lastW, true);
      }
    }
    document.addEventListener("pointerdown", (e) => {
      if (!e || (e.pointerType === "mouse" && e.button !== 0)) return;
      if (typeof window !== "undefined" && window.innerWidth && window.innerWidth < 960) return;
      if (state.railCollapsed) return;
      const target = e.target && typeof e.target.closest === "function" ? e.target : null;
      const resizer = target && target.closest("#ta-rail-resizer");
      if (!resizer) return;
      const bodyEl = document.getElementById("ta-workspace-body");
      if (!bodyEl || typeof bodyEl.getBoundingClientRect !== "function") return;
      e.preventDefault();
      const bodyRect = bodyEl.getBoundingClientRect();
      _railDrag = {
        pointerId: e.pointerId,
        el: resizer,
        bodyEl,
        bodyRect,
        lastW: state.railWidth || TA.RAIL_WIDTH_DEFAULT || 272,
        willCollapse: false
      };
      try {
        if (document.body && document.body.classList) document.body.classList.add("is-ta-rail-resizing");
        if (bodyEl.classList) bodyEl.classList.add("is-resizing");
        if (resizer.classList) resizer.classList.add("is-dragging");
      } catch (err) { /* игнор */ }
    }, { passive: false });
    document.addEventListener("pointermove", (e) => {
      if (!_railDrag) return;
      if (_railDrag.pointerId != null && e.pointerId != null && e.pointerId !== _railDrag.pointerId) return;
      e.preventDefault();
      const raw = (Number(e.clientX) || 0) - _railDrag.bodyRect.left;
      if (raw < RAIL_COLLAPSE_THRESHOLD) {
        _railDrag.willCollapse = true;
        if (_railDrag.bodyEl && _railDrag.bodyEl.classList) _railDrag.bodyEl.classList.add("is-will-collapse");
        return;
      }
      _railDrag.willCollapse = false;
      if (_railDrag.bodyEl && _railDrag.bodyEl.classList) _railDrag.bodyEl.classList.remove("is-will-collapse");
      _railDrag.lastW = applyRailWidth(raw, false);
    }, { passive: false });
    document.addEventListener("pointerup", (e) => {
      if (_railDrag && (_railDrag.pointerId == null || e.pointerId == null || e.pointerId === _railDrag.pointerId)) {
        endRailDrag(true);
      }
    });
    document.addEventListener("pointercancel", () => {
      endRailDrag(false);
    });
    document.addEventListener("dblclick", (e) => {
      const target = e && e.target && typeof e.target.closest === "function" ? e.target : null;
      if (target && target.closest("#ta-rail-resizer")) {
        applyRailWidth(TA.RAIL_WIDTH_DEFAULT || 272, true);
      }
    });
    document.addEventListener("keydown", (e) => {
      const target = e && e.target;
      if (!target || target.id !== "ta-rail-resizer" || state.railCollapsed) return;
      const defW = TA.RAIL_WIDTH_DEFAULT || 272;
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        applyRailWidth((state.railWidth || defW) - 16, true);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        applyRailWidth((state.railWidth || defW) + 16, true);
      } else if (e.key === "Home" || e.key === "Enter") {
        e.preventDefault();
        applyRailWidth(defW, true);
      }
    });
  }

  let _taDropBound = false;
  function ensureTaDropListeners() {
    if (_taDropBound || typeof document === "undefined" || typeof document.addEventListener !== "function") return;
    _taDropBound = true;
    const normalizeTarget = (t) => (t && t.nodeType === 3 ? t.parentElement : t);
    const dtHasFiles = (dt) => {
      if (!dt) return false;
      if (dt.files && dt.files.length > 0) return true;
      if (dt.items && Array.from(dt.items).some((it) => it && it.kind === "file")) return true;
      if (dt.types) {
        const types = Array.from(dt.types);
        if (types.includes("Files") || types.includes("application/x-moz-file")) return true;
      }
      return false;
    };
    const extractDroppedFiles = (dt) => {
      if (!dt) return [];
      const fromFiles = dt.files ? Array.from(dt.files).filter(Boolean) : [];
      if (fromFiles.length) return fromFiles;
      if (dt.items) {
        return Array.from(dt.items)
          .filter((it) => it && it.kind === "file" && typeof it.getAsFile === "function")
          .map((it) => it.getAsFile())
          .filter(Boolean);
      }
      return [];
    };
    const clearDropOver = () => {
      if (typeof document.querySelectorAll !== "function") return;
      document.querySelectorAll(".ta-open-chat.is-drop-over, #ta-project-form.is-drop-over").forEach((n) => {
        if (n && n.classList) n.classList.remove("is-drop-over");
      });
    };
    const onDragOver = (e) => {
      if (!e || !dtHasFiles(e.dataTransfer)) return;
      const el = normalizeTarget(e.target);
      const projForm = el && typeof el.closest === "function" ? el.closest("#ta-project-form") : null;
      const ws = el && typeof el.closest === "function" ? el.closest("#ta-workspace") : null;
      if (!projForm && !ws) {
        clearDropOver();
        return;
      }
      if (typeof e.preventDefault === "function") e.preventDefault();
      try {
        if (e.dataTransfer) e.dataTransfer.dropEffect = "copy";
      } catch (_err) { /* игнор */ }
      if (projForm) {
        if (projForm.classList) projForm.classList.add("is-drop-over");
        if (ws && typeof ws.querySelectorAll === "function") {
          ws.querySelectorAll(".ta-open-chat.is-drop-over").forEach((n) => n.classList.remove("is-drop-over"));
        }
      } else if (ws) {
        const chatCol = typeof ws.querySelector === "function" ? ws.querySelector(".ta-open-chat") : null;
        if (chatCol && chatCol.classList) chatCol.classList.add("is-drop-over");
        if (typeof document.querySelectorAll === "function") {
          document.querySelectorAll("#ta-project-form.is-drop-over").forEach((n) => n.classList.remove("is-drop-over"));
        }
      }
    };
    document.addEventListener("dragenter", onDragOver);
    document.addEventListener("dragover", onDragOver);
    document.addEventListener("dragleave", (e) => {
      if (!e || !e.relatedTarget) {
        clearDropOver();
        return;
      }
      const el = normalizeTarget(e.target);
      const projForm = el && typeof el.closest === "function" ? el.closest("#ta-project-form") : null;
      if (projForm && typeof projForm.contains === "function" && !projForm.contains(e.relatedTarget)) {
        if (projForm.classList) projForm.classList.remove("is-drop-over");
      }
      const ws = el && typeof el.closest === "function" ? el.closest("#ta-workspace") : null;
      if (ws && typeof ws.contains === "function" && !ws.contains(e.relatedTarget)) {
        clearDropOver();
      }
    });
    document.addEventListener("drop", (e) => {
      const el = normalizeTarget(e && e.target);
      const projForm = el && typeof el.closest === "function" ? el.closest("#ta-project-form") : null;
      const ws = el && typeof el.closest === "function" ? el.closest("#ta-workspace") : null;
      clearDropOver();
      if (!projForm && !ws) return;
      if (!dtHasFiles(e && e.dataTransfer)) return;
      if (typeof e.preventDefault === "function") e.preventDefault();
      if (typeof e.stopPropagation === "function") e.stopPropagation();
      const files = extractDroppedFiles(e.dataTransfer);
      if (!files.length) return;
      if (projForm) {
        TA.onProjectFilesChange(files);
        return;
      }
      TA.onFilesChange(files);
      if (typeof setTimeout === "function") {
        setTimeout(() => {
          try {
            const ta = typeof document.getElementById === "function" ? document.getElementById("ta-chat-input") : null;
            if (ta && typeof ta.focus === "function") ta.focus();
          } catch (_err) { /* игнор */ }
        }, 0);
      }
    });
    document.addEventListener("dragend", clearDropOver);
  }

  let _railDragBound = false;
  let _railDragSuppressClickUntil = 0;
  function ensureRailDragReorderListeners() {
    if (_railDragBound || typeof document === "undefined" || typeof document.addEventListener !== "function") return;
    _railDragBound = true;
    let drag = null;
    let currentPlan = null;

    const clearHoldTimer = () => {
      if (drag && drag.holdTimer && typeof clearTimeout === "function") {
        clearTimeout(drag.holdTimer);
        drag.holdTimer = 0;
      }
    };

    const clearDropMarkers = () => {
      if (typeof document.querySelectorAll !== "function") return;
      document.querySelectorAll(
        ".ta-proj-group.is-drop-before, .ta-proj-group.is-drop-after, " +
        ".ta-proj-chat-row.is-drop-before, .ta-proj-chat-row.is-drop-after, " +
        ".ta-rail-row.is-drop-before, .ta-rail-row.is-drop-after, " +
        ".ta-proj-folder-row.is-drop-target, .ta-proj-ungrouped.is-drop-target"
      ).forEach((el) => {
        if (el && el.classList) {
          el.classList.remove("is-drop-before", "is-drop-after", "is-drop-target");
        }
      });
    };

    const cleanupDragUi = () => {
      clearHoldTimer();
      clearDropMarkers();
      if (drag && drag.srcEl && drag.srcEl.classList) drag.srcEl.classList.remove("is-dragging");
      if (drag && drag.ghost && typeof drag.ghost.remove === "function") drag.ghost.remove();
      if (typeof document.querySelectorAll === "function") {
        document.querySelectorAll(".ta-rail-scroll.is-dragging-rail, .ta-rail-scroll.is-dragging-work-chat").forEach((el) => {
          if (el && el.classList) el.classList.remove("is-dragging-rail", "is-dragging-work-chat");
        });
      }
      currentPlan = null;
      drag = null;
    };

    const pickNearestVertical = (els, clientY) => {
      let best = null;
      let bestDist = Infinity;
      for (const el of els) {
        if (!el || typeof el.getBoundingClientRect !== "function") continue;
        const r = el.getBoundingClientRect();
        if (r.height <= 0) continue;
        if (clientY >= r.top && clientY <= r.bottom) {
          return { el, pos: clientY < (r.top + r.height * 0.5) ? "before" : "after" };
        }
        const mid = r.top + r.height * 0.5;
        const d = Math.abs(clientY - mid);
        if (d < bestDist) {
          bestDist = d;
          best = { el, pos: clientY < mid ? "before" : "after" };
        }
      }
      return best;
    };

    const computeRailDropPlan = (dObj, clientX, clientY) => {
      const rail = typeof document.getElementById === "function" ? (document.getElementById("ta-entity-rail") || document.getElementById("side-ta-slot")) : null;
      if (!rail || typeof rail.querySelectorAll !== "function") return null;
      const rRect = typeof rail.getBoundingClientRect === "function" ? rail.getBoundingClientRect() : null;
      if (rRect && (clientX < rRect.left - 36 || clientX > rRect.right + 48)) return null;

      if (dObj.kind === "project") {
        const groups = Array.from(rail.querySelectorAll(".ta-proj-group[data-drag-id]"))
          .filter((g) => g && g.dataset && g.dataset.dragId && g.dataset.dragId !== dObj.id);
        const hit = pickNearestVertical(groups, clientY);
        if (!hit) return null;
        hit.el.classList.add(hit.pos === "before" ? "is-drop-before" : "is-drop-after");
        return { kind: "project", targetId: hit.el.dataset.dragId, position: hit.pos };
      }

      if (dObj.kind === "chat") {
        const rows = Array.from(rail.querySelectorAll(".ta-rail-row[data-drag-id]"))
          .filter((r) => r && r.dataset && r.dataset.dragId && r.dataset.dragId !== dObj.id);
        const hit = pickNearestVertical(rows, clientY);
        if (!hit) return null;
        hit.el.classList.add(hit.pos === "before" ? "is-drop-before" : "is-drop-after");
        return { kind: "chat", targetId: hit.el.dataset.dragId, position: hit.pos };
      }

      if (dObj.kind === "work-chat") {
        const chatRows = Array.from(rail.querySelectorAll(".ta-proj-chat-row[data-drag-id]"))
          .filter((r) => r && r.dataset && r.dataset.dragId && r.dataset.dragId !== dObj.id);
        for (const cr of chatRows) {
          if (!cr || typeof cr.getBoundingClientRect !== "function") continue;
          const r = cr.getBoundingClientRect();
          if (r.height > 0 && clientY >= r.top - 3 && clientY <= r.bottom + 3) {
            const pos = clientY < (r.top + r.height * 0.5) ? "before" : "after";
            cr.classList.add(pos === "before" ? "is-drop-before" : "is-drop-after");
            return {
              kind: "work-chat",
              targetId: cr.dataset.dragId,
              position: pos,
              targetProjectId: String((cr.dataset && cr.dataset.projectId) || "")
            };
          }
        }
        const groups = Array.from(rail.querySelectorAll(".ta-proj-group[data-project-id]"));
        for (const grp of groups) {
          const folderRow = typeof grp.querySelector === "function" ? grp.querySelector(".ta-proj-folder-row") : null;
          if (!folderRow || typeof folderRow.getBoundingClientRect !== "function") continue;
          const fr = folderRow.getBoundingClientRect();
          const gr = typeof grp.getBoundingClientRect === "function" ? grp.getBoundingClientRect() : fr;
          const otherChats = Array.from(grp.querySelectorAll ? grp.querySelectorAll(".ta-proj-chat-row[data-drag-id]") : [])
            .filter((x) => x && x.dataset && x.dataset.dragId !== dObj.id);
          const inHeader = fr.height > 0 && clientY >= fr.top && clientY <= fr.bottom;
          const inGroupArea = gr.height > 0 && clientY >= gr.top && clientY <= gr.bottom;
          if (inHeader || (inGroupArea && !otherChats.length)) {
            folderRow.classList.add("is-drop-target");
            return {
              kind: "work-chat",
              position: "into-project",
              targetProjectId: String((grp.dataset && grp.dataset.projectId) || "")
            };
          }
          if (inGroupArea && otherChats.length) {
            const hit = pickNearestVertical(otherChats, clientY);
            if (hit) {
              hit.el.classList.add(hit.pos === "before" ? "is-drop-before" : "is-drop-after");
              return {
                kind: "work-chat",
                targetId: hit.el.dataset.dragId,
                position: hit.pos,
                targetProjectId: String((grp.dataset && grp.dataset.projectId) || "")
              };
            }
          }
        }
        const ungroupedEl = typeof rail.querySelector === "function" ? rail.querySelector(".ta-proj-ungrouped[data-drop-project='']") : null;
        if (ungroupedEl && typeof ungroupedEl.getBoundingClientRect === "function") {
          const ur = ungroupedEl.getBoundingClientRect();
          if (ur.height > 0 && clientY >= ur.top - 8) {
            ungroupedEl.classList.add("is-drop-target");
            return { kind: "work-chat", position: "into-ungrouped", targetProjectId: "" };
          }
        }
      }
      return null;
    };

    const activateDrag = (dObj, clientX, clientY) => {
      if (!dObj || dObj.active) return;
      dObj.active = true;
      clearHoldTimer();
      state.openProjMenuId = "";
      state.openWorkMenuId = "";
      if (dObj.srcEl && dObj.srcEl.classList) dObj.srcEl.classList.add("is-dragging");
      const scrollEl = dObj.srcEl && typeof dObj.srcEl.closest === "function" ? dObj.srcEl.closest(".ta-rail-scroll") : null;
      if (scrollEl && scrollEl.classList) {
        scrollEl.classList.add("is-dragging-rail");
        if (dObj.kind === "work-chat") scrollEl.classList.add("is-dragging-work-chat");
      }
      if (typeof document.createElement === "function" && document.body && typeof document.body.appendChild === "function") {
        const ghost = document.createElement("div");
        ghost.className = "ta-drag-ghost";
        ghost.textContent = dObj.label || "";
        ghost.style.left = `${Math.round(clientX + 12)}px`;
        ghost.style.top = `${Math.round(clientY - 14)}px`;
        document.body.appendChild(ghost);
        dObj.ghost = ghost;
      }
      currentPlan = computeRailDropPlan(dObj, clientX, clientY);
    };

    document.addEventListener("pointerdown", (e) => {
      if (!e || (e.pointerType !== "touch" && e.button !== 0)) return;
      const t = e.target && e.target.nodeType === 3 ? e.target.parentElement : e.target;
      if (!t || typeof t.closest !== "function") return;
      if (!t.closest("#side-ta-slot, #ta-entity-rail")) return;
      if (t.closest(".ta-rail-act-btn, .ta-pin-dot-btn, .ta-rail-row-menu, input, textarea, select, form, #ta-rail-resizer")) return;
      if (state.renamingChatId || state.renamingWorkId) return;

      let kind = "";
      let id = "";
      let srcEl = null;
      let label = "";
      const workRow = t.closest('.ta-proj-chat-row[data-drag-kind="work-chat"]');
      if (workRow && workRow.dataset && workRow.dataset.dragId) {
        kind = "work-chat";
        id = workRow.dataset.dragId;
        srcEl = workRow;
        const ttl = typeof workRow.querySelector === "function" ? workRow.querySelector(".ta-proj-chat-title") : null;
        label = (ttl && ttl.textContent) || "Чат";
      } else {
        const folderRow = t.closest(".ta-proj-folder-row");
        const projGrp = folderRow && typeof folderRow.closest === "function" ? folderRow.closest('.ta-proj-group[data-drag-kind="project"]') : null;
        if (projGrp && projGrp.dataset && projGrp.dataset.dragId) {
          kind = "project";
          id = projGrp.dataset.dragId;
          srcEl = projGrp;
          const ttl = typeof folderRow.querySelector === "function" ? folderRow.querySelector(".ta-proj-folder-title") : null;
          label = (ttl && ttl.textContent) || "Проект";
        } else {
          const chatRow = t.closest('.ta-rail-row[data-drag-kind="chat"]');
          if (chatRow && chatRow.dataset && chatRow.dataset.dragId) {
            kind = "chat";
            id = chatRow.dataset.dragId;
            srcEl = chatRow;
            const ttl = typeof chatRow.querySelector === "function" ? chatRow.querySelector(".ta-rail-item-title") : null;
            label = (ttl && ttl.textContent) || "Чат";
          }
        }
      }
      if (!kind || !id || !srcEl) return;

      cleanupDragUi();
      const dObj = {
        pointerId: e.pointerId,
        pointerType: e.pointerType || "mouse",
        kind,
        id,
        srcEl,
        label: String(label || "").trim().slice(0, 48),
        startX: Number(e.clientX) || 0,
        startY: Number(e.clientY) || 0,
        active: false,
        ghost: null,
        holdTimer: 0
      };
      if (typeof setTimeout === "function") {
        const holdMs = dObj.pointerType === "touch" ? 220 : 180;
        dObj.holdTimer = setTimeout(() => {
          if (drag === dObj) activateDrag(dObj, dObj.lastX ?? dObj.startX, dObj.lastY ?? dObj.startY);
        }, holdMs);
      }
      drag = dObj;
    });

    document.addEventListener("pointermove", (e) => {
      if (!drag) return;
      if (drag.pointerId !== undefined && e.pointerId !== undefined && e.pointerId !== drag.pointerId) return;
      const cx = Number(e.clientX) || 0;
      const cy = Number(e.clientY) || 0;
      drag.lastX = cx;
      drag.lastY = cy;
      if (!drag.active) {
        const dist = Math.hypot(cx - drag.startX, cy - drag.startY);
        if (drag.pointerType === "touch") {
          if (dist > 10) cleanupDragUi();
          return;
        }
        if (dist > 6) activateDrag(drag, cx, cy);
        else return;
      }
      if (typeof e.preventDefault === "function") e.preventDefault();
      if (drag.ghost) {
        drag.ghost.style.left = `${Math.round(cx + 12)}px`;
        drag.ghost.style.top = `${Math.round(cy - 14)}px`;
      }
      const scrollEl = drag.srcEl && typeof drag.srcEl.closest === "function" ? drag.srcEl.closest(".ta-rail-scroll") : null;
      if (scrollEl && typeof scrollEl.getBoundingClientRect === "function") {
        const sr = scrollEl.getBoundingClientRect();
        if (cy < sr.top + 36) scrollEl.scrollTop -= 12;
        else if (cy > sr.bottom - 36) scrollEl.scrollTop += 12;
      }
      clearDropMarkers();
      currentPlan = computeRailDropPlan(drag, cx, cy);
    });

    const finishDrag = (e, commit) => {
      if (!drag) return;
      if (drag.pointerId !== undefined && e && e.pointerId !== undefined && e.pointerId !== drag.pointerId) return;
      const wasActive = Boolean(drag.active);
      const dSnapshot = drag;
      const planSnapshot = currentPlan;
      cleanupDragUi();
      if (wasActive) {
        _railDragSuppressClickUntil = Date.now() + 320;
        if (commit && planSnapshot) {
          commitRailDrop(dSnapshot, planSnapshot);
        }
      }
    };

    document.addEventListener("pointerup", (e) => finishDrag(e, true));
    document.addEventListener("pointercancel", (e) => finishDrag(e, false));
    document.addEventListener("keydown", (e) => {
      if (drag && e && e.key === "Escape") cleanupDragUi();
    });
    document.addEventListener("click", (e) => {
      if (Date.now() < _railDragSuppressClickUntil) {
        _railDragSuppressClickUntil = 0;
        if (e && typeof e.preventDefault === "function") e.preventDefault();
        if (e && typeof e.stopPropagation === "function") e.stopPropagation();
      }
    }, true);
  }



  TA.isAiWorkspaceMode = isAiWorkspaceMode;
  TA.defaultProjectFormState = defaultProjectFormState;
  TA.ensureProjectFormState = ensureProjectFormState;
  TA.mergeRemoteFilesIntoForm = mergeRemoteFilesIntoForm;
  TA.renderProjCourseMenuItemsHTML = renderProjCourseMenuItemsHTML;
  TA.railSvgs = railSvgs;
  TA.formatRelativeAge = formatRelativeAge;
  TA.envIconAndLabel = envIconAndLabel;
  TA.renderCtxProjectRowsHTML = renderCtxProjectRowsHTML;
  TA.sortPinnedFirst = sortPinnedFirst;
  TA.resolveMovedPinned = resolveMovedPinned;
  TA.applyFlatListReorder = applyFlatListReorder;
  TA.commitRailDrop = commitRailDrop;
  TA.getBusySessionsInfo = getBusySessionsInfo;
  TA.getBusySessionInfo = getBusySessionInfo;
  TA.renderChatsRailHTML = renderChatsRailHTML;
  TA.renderProjectsRailHTML = renderProjectsRailHTML;
  TA.clampRailWidth = clampRailWidth;
  TA.applyRailWidth = applyRailWidth;
  TA.ensureRailResizerListeners = ensureRailResizerListeners;
  TA.ensureTaDropListeners = ensureTaDropListeners;
  TA.ensureRailDragReorderListeners = ensureRailDragReorderListeners;
})();
