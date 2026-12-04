/* Обработчики действий (ACTIONS) и форм (FORMS) для workspace teacher-agent. */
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
    formatModelLabel,
    getAvailableModels,
    reconcileSelectedModel,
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

  let _copiedResetTimer = null;
  let _selectSessionSeq = 0;

  function currentActiveStreamMsg() {
    return typeof TA.getActiveStreamMsg === "function" ? TA.getActiveStreamMsg() : state.streamMsg;
  }

  function currentSessionBusy() {
    return typeof TA.isSessionBusy === "function" ? TA.isSessionBusy() : Boolean(state.busy);
  }

  function syncTurnsMirrorIfNeeded() {
    if (state.activeTurns && Object.keys(state.activeTurns).length > 0 && typeof TA.syncLegacyBusyMirror === "function") {
      TA.syncLegacyBusyMirror();
    }
  }

  function registerAgentActions(ACTIONS) {
    TA.ensureRailResizerListeners();
    TA.ensureTaDropListeners();
    TA.ensureRailDragReorderListeners();
    if (typeof TA.ensureModelFlyoutListeners === "function") TA.ensureModelFlyoutListeners();
    const _ctx = getCtx();
    const ensureTeacherAgentView = () => {
      const ctx = typeof getCtx === "function" ? getCtx() : _ctx;
      if (ctx && ctx.ui && ctx.ui.view !== "teacher-agent" && typeof ctx.go === "function") {
        ctx.go("teacher-agent");
        return ctx.ui.view === "teacher-agent";
      }
      return true;
    };
    const isAiMode = () => Boolean(TA.isAiWorkspaceMode && TA.isAiWorkspaceMode());
    ACTIONS["ta-main-mode"] = (el) => {
      _selectSessionSeq += 1;
      switchMainMode(el.dataset.mode === "work" ? "work" : "chat");
      syncTurnsMirrorIfNeeded();
      renderApp();
    };
    ACTIONS["ta-session-menu-toggle"] = () => {
      if (typeof TA.clearEffortFlyoutTimers === "function") TA.clearEffortFlyoutTimers();
      state.sessionMenuOpen = !state.sessionMenuOpen;
      state.modelMenuOpen = false;
      state.modelSubmenu = "";
      state.modelSlideDir = "";
      state.effortFlyoutModelId = "";
      state.effortFlyoutPinned = false;
      state.mentionMenuOpen = false;
      state.permMenuOpen = false;
      renderApp();
    };
    ACTIONS["ta-rail-toggle"] = () => {
      const isMobile = typeof window !== "undefined" && window.innerWidth < 960;
      if (isMobile) state.mobileRailOpen = !state.mobileRailOpen;
      else state.railCollapsed = !state.railCollapsed;
      renderApp();
    };
    ACTIONS["ta-rail-close"] = () => {
      state.mobileRailOpen = false;
      renderApp();
    };
    ACTIONS["ta-chat-search-clear"] = () => {
      state.chatSearch = "";
      renderApp();
    };
    ACTIONS["ta-project-search-clear"] = () => {
      state.projectSearch = "";
      renderApp();
    };
    ACTIONS["ta-project-search-toggle"] = () => {
      state.projectSearchOpen = !state.projectSearchOpen;
      if (!state.projectSearchOpen) state.projectSearch = "";
      renderApp();
    };
    ACTIONS["ta-toggle-project-folder"] = (el) => {
      const pid = el && el.dataset ? (el.dataset.id || "") : "";
      if (!pid) return;
      if (!state.collapsedProjects || typeof state.collapsedProjects !== "object") state.collapsedProjects = {};
      state.collapsedProjects[pid] = !state.collapsedProjects[pid];
      state.activeProjectId = pid;
      const proj = (state.data.workProjects || []).find((p) => p && p.id === pid);
      if (proj && proj.sourceMode) state.workEnvMode = proj.sourceMode;
      state.openProjMenuId = "";
      state.openWorkMenuId = "";
      renderApp();
    };
    ACTIONS["ta-proj-menu-toggle"] = (el) => {
      const pid = el && el.dataset ? (el.dataset.id || "") : "";
      state.openWorkMenuId = "";
      state.openProjMenuId = state.openProjMenuId === pid ? "" : pid;
      renderApp();
    };
    ACTIONS["ta-work-menu-toggle"] = (el) => {
      const sid = el && el.dataset ? (el.dataset.id || "") : "";
      state.openProjMenuId = "";
      state.openWorkMenuId = state.openWorkMenuId === sid ? "" : sid;
      renderApp();
    };
    ACTIONS["ta-new-project-chat"] = (el) => {
      if (!ensureTeacherAgentView()) return;
      const pid = el && el.dataset ? (el.dataset.id || "") : "";
      state.activeProjectId = pid;
      if (pid) {
        if (!state.collapsedProjects || typeof state.collapsedProjects !== "object") state.collapsedProjects = {};
        state.collapsedProjects[pid] = false;
        const proj = (state.data.workProjects || []).find((p) => p && p.id === pid);
        if (proj && proj.sourceMode) state.workEnvMode = proj.sourceMode;
      }
      state.activeWorkSessionId = "";
      state.workMessages = [];
      state.workNewBlank = true;
      state.messages = state.workMessages;
      state.activeWorkWorkspaceFiles = [];
      state.renamingWorkId = "";
      state.openProjMenuId = "";
      state.openWorkMenuId = "";
      state.mobileRailOpen = false;
      renderApp();
      if (typeof setTimeout === "function") {
        setTimeout(() => {
          try {
            const ta = typeof document !== "undefined" && document.getElementById ? document.getElementById("ta-chat-input") : null;
            if (ta && !ta.disabled && typeof ta.focus === "function") ta.focus({ preventScroll: true });
          } catch (err) {}
        }, 0);
      }
    };
    ACTIONS["ta-ctx-env-toggle"] = () => {
      state.ctxEnvMenuOpen = !state.ctxEnvMenuOpen;
      state.ctxProjMenuOpen = false;
      state.ctxFilesMenuOpen = false;
      state.modelMenuOpen = false;
      state.permMenuOpen = false;
      renderApp();
    };
    ACTIONS["ta-ctx-env-pick"] = async (el) => {
      const defMode = isAiMode() ? "remote" : "courses";
      const mode = (el && el.dataset && el.dataset.mode) || defMode;
      const cleanMode = (mode === "remote" || mode === "computer") ? mode : defMode;
      state.workEnvMode = cleanMode;
      state.ctxEnvMenuOpen = cleanMode === "computer";
      const activeProj = state.activeProjectId
        ? (state.data.workProjects || []).find((p) => p && p.id === state.activeProjectId) || null
        : null;
      if (activeProj && cleanMode !== "computer" && typeof fetch === "function") {
        activeProj.sourceMode = cleanMode;
        apiCall(`/api/teacher-agent/work-projects/${encodeURIComponent(activeProj.id)}`, {
          method: "PATCH",
          body: JSON.stringify({ sourceMode: cleanMode })
        }).catch(() => null);
      }
      renderApp();
    };
    ACTIONS["ta-ctx-proj-toggle"] = () => {
      state.ctxProjMenuOpen = !state.ctxProjMenuOpen;
      state.ctxEnvMenuOpen = false;
      state.ctxFilesMenuOpen = false;
      state.modelMenuOpen = false;
      state.permMenuOpen = false;
      if (state.ctxProjMenuOpen) state.ctxProjSearch = "";
      renderApp();
    };
    ACTIONS["ta-ctx-pick-project"] = async (el) => {
      const pid = el && el.dataset ? (el.dataset.id || "") : "";
      state.activeProjectId = pid;
      state.ctxProjMenuOpen = false;
      state.ctxProjSearch = "";
      if (pid) {
        if (!state.collapsedProjects || typeof state.collapsedProjects !== "object") state.collapsedProjects = {};
        state.collapsedProjects[pid] = false;
        const proj = (state.data.workProjects || []).find((p) => p && p.id === pid);
        if (proj && proj.sourceMode) state.workEnvMode = proj.sourceMode;
      }
      if (state.activeWorkSessionId && typeof fetch === "function") {
        try {
          const res = await apiCall(`/api/teacher-agent/work-sessions/${encodeURIComponent(state.activeWorkSessionId)}`, {
            method: "PATCH",
            body: JSON.stringify({ projectId: pid || null, clearProject: !pid })
          });
          if (res && res.session) {
            state.data.workSessions = (state.data.workSessions || []).map((s) => (s.id === res.session.id ? Object.assign({}, s, res.session) : s));
          }
        } catch (e) { /* игнор при офлайн-смоке */ }
      }
      renderApp();
    };
    ACTIONS["ta-ctx-new-project"] = () => {
      state.ctxProjMenuOpen = false;
      state.ctxProjSearch = "";
      state.projCourseMenuOpen = false;
      state.projCourseSearch = "";
      state.projectFormOpen = true;
      state.editingProjectId = "";
      state.projectForm = TA.defaultProjectFormState(
        (state.workEnvMode === "remote" || state.workEnvMode === "computer") ? state.workEnvMode : (isAiMode() ? "remote" : "courses")
      );
      if (typeof window !== "undefined" && window.innerWidth < 960) state.mobileRailOpen = true;
      else state.railCollapsed = false;
      renderApp();
    };
    ACTIONS["ta-ctx-files-toggle"] = () => {
      state.ctxFilesMenuOpen = !state.ctxFilesMenuOpen;
      state.ctxEnvMenuOpen = false;
      state.ctxProjMenuOpen = false;
      renderApp();
    };
    ACTIONS["ta-proj-file-remove"] = (el) => {
      const idx = Number(el && el.dataset && el.dataset.idx);
      if (state.projectForm && Array.isArray(state.projectForm.files) && Number.isInteger(idx) && idx >= 0 && idx < state.projectForm.files.length) {
        state.projectForm.files.splice(idx, 1);
      }
      renderApp();
    };
    const toggleRailItemPin = async (el, listKey, endpointBase, closeMenuFn) => {
      const itemId = el && el.dataset ? el.dataset.id : "";
      if (!itemId) return;
      if (typeof closeMenuFn === "function") closeMenuFn();
      const list = Array.isArray(state.data[listKey]) ? state.data[listKey] : [];
      const item = list.find((x) => x && x.id === itemId) || null;
      const curPinned = item ? Boolean(item.isPinned) : (el.dataset.pinned === "1");
      const nextPinned = !curPinned;
      if (item) {
        item.isPinned = nextPinned;
        renderApp();
      }
      try {
        await apiCall(`${endpointBase}/${encodeURIComponent(itemId)}`, {
          method: "PATCH",
          body: JSON.stringify({ isPinned: nextPinned })
        });
        await refreshState();
      } catch (e) {
        if (item) {
          item.isPinned = curPinned;
          renderApp();
        }
        notify((e && e.message) || "Не удалось изменить закрепление");
      }
    };
    ACTIONS["ta-pin-chat"] = (el) => toggleRailItemPin(el, "chatSessions", "/api/teacher-agent/chat-sessions");
    ACTIONS["ta-rename-chat-open"] = (el) => {
      const sid = el && el.dataset ? el.dataset.id : "";
      if (!sid) return;
      state.renamingChatId = sid;
      state.renamingChatTitle = (el.dataset && el.dataset.title) || "";
      renderApp();
    };
    ACTIONS["ta-rename-chat-cancel"] = () => {
      state.renamingChatId = "";
      state.renamingChatTitle = "";
      renderApp();
    };
    ACTIONS["ta-pin-work"] = (el) => toggleRailItemPin(el, "workSessions", "/api/teacher-agent/work-sessions", () => { state.openWorkMenuId = ""; });
    ACTIONS["ta-rename-work-open"] = (el) => {
      const sid = el && el.dataset ? el.dataset.id : "";
      if (!sid) return;
      state.renamingWorkId = sid;
      state.renamingWorkTitle = (el.dataset && el.dataset.title) || "";
      renderApp();
    };
    ACTIONS["ta-rename-work-cancel"] = () => {
      state.renamingWorkId = "";
      state.renamingWorkTitle = "";
      renderApp();
    };
    const loadRemotePickerList = async (kind) => {
      const pf = TA.ensureProjectFormState("remote");
      const rConns = (state.data && state.data.remoteConnections) || {};
      if (!rConns[kind] || !rConns[kind].connected || typeof fetch !== "function") return;
      const endpoint = kind === "gdrive"
        ? "/api/teacher-agent/remote/gdrive/files"
        : "/api/teacher-agent/remote/github/repos";
      pf.remoteBusy = true;
      pf.remoteError = "";
      renderApp();
      try {
        const res = await apiCall(endpoint);
        const curPf = TA.ensureProjectFormState("remote");
        if (curPf.remoteProvider === kind) {
          curPf.remoteItems = kind === "gdrive"
            ? (Array.isArray(res && res.files) ? res.files : [])
            : (Array.isArray(res && res.repos) ? res.repos : []);
        }
      } catch (e) {
        const curPf = TA.ensureProjectFormState("remote");
        if (curPf.remoteProvider === kind) curPf.remoteError = (e && e.message) || "Не удалось загрузить список";
      } finally {
        const curPf = TA.ensureProjectFormState("remote");
        curPf.remoteBusy = false;
        renderApp();
      }
    };
    const runProjectRemoteImport = async (kind, payload) => {
      const pf = TA.ensureProjectFormState("remote");
      if (pf.remoteBusy) return;
      pf.remoteBusy = true;
      pf.remoteError = "";
      renderApp();
      try {
        const res = await apiCall(`/api/teacher-agent/remote/${kind}/import`, {
          method: "POST",
          body: JSON.stringify(payload || {})
        });
        const curPf = TA.ensureProjectFormState("remote");
        const impFiles = Array.isArray(res && res.files) ? res.files : [];
        TA.mergeRemoteFilesIntoForm(curPf, impFiles);
        if (res && res.source && typeof res.source === "object") {
          curPf.remoteConfig = Object.assign({}, curPf.remoteConfig || {}, { [kind]: res.source });
          if (kind === "gdrive") {
            if (res.source.url) curPf.gdriveUrl = String(res.source.url);
            if (!String(curPf.title || "").trim() && res.source.name) {
              curPf.title = String(res.source.name).replace(/\.[^.]{1,6}$/, "").slice(0, 80);
            }
          } else if (kind === "github") {
            if (res.source.repo) curPf.githubRepo = String(res.source.repo);
            curPf.githubBranch = String(res.source.branch || "");
            curPf.githubSubpath = String(res.source.subpath || "");
            if (!String(curPf.title || "").trim() && res.source.repo) {
              const tail = String(res.source.repo).split("/").pop();
              if (tail) curPf.title = tail.slice(0, 80);
            }
          }
        }
        notify(`Загружено файлов: ${impFiles.length}`);
      } catch (e) {
        const curPf = TA.ensureProjectFormState("remote");
        curPf.remoteError = (e && e.message) || "Не удалось импортировать источник";
      } finally {
        const curPf = TA.ensureProjectFormState("remote");
        curPf.remoteBusy = false;
        renderApp();
      }
    };
    ACTIONS["ta-project-form-toggle"] = () => {
      state.projCourseMenuOpen = false;
      state.projCourseSearch = "";
      if (state.projectFormOpen && !state.editingProjectId) {
        state.projectFormOpen = false;
      } else {
        state.projectFormOpen = true;
        state.editingProjectId = "";
        state.projectForm = TA.defaultProjectFormState(isAiMode() ? "remote" : "courses");
      }
      renderApp();
    };
    ACTIONS["ta-project-form-cancel"] = () => {
      state.projCourseMenuOpen = false;
      state.projCourseSearch = "";
      state.projectFormOpen = false;
      state.editingProjectId = "";
      state.projectForm = TA.defaultProjectFormState(isAiMode() ? "remote" : "courses");
      renderApp();
    };
    ACTIONS["ta-proj-course-toggle"] = () => {
      state.projCourseMenuOpen = !state.projCourseMenuOpen;
      state.projCourseSearch = "";
      renderApp();
      if (state.projCourseMenuOpen && typeof document !== "undefined" && typeof document.getElementById === "function") {
        const sInp = document.getElementById("ta-proj-course-search");
        if (sInp && typeof sInp.focus === "function") sInp.focus();
      }
    };
    ACTIONS["ta-proj-course-pick"] = (el) => {
      const cid = (el && el.dataset && el.dataset.courseId) || "";
      TA.ensureProjectFormState("courses").courseId = cid;
      state.projCourseMenuOpen = false;
      state.projCourseSearch = "";
      renderApp();
    };
    ACTIONS["ta-project-color-pick"] = (el) => {
      const col = (el && el.dataset && el.dataset.color) || "blue";
      TA.ensureProjectFormState().color = col;
      renderApp();
    };
    ACTIONS["ta-proj-source-mode"] = (el) => {
      const defMode = isAiMode() ? "remote" : "courses";
      const mode = (el && el.dataset && el.dataset.mode) || defMode;
      const pf = TA.ensureProjectFormState(defMode);
      pf.sourceMode = (mode === "remote" || mode === "computer") ? mode : defMode;
      state.projCourseMenuOpen = false;
      state.projCourseSearch = "";
      renderApp();
    };
    ACTIONS["ta-proj-remote-action"] = (el) => {
      const kind = (el && el.dataset && el.dataset.kind) || "";
      if (kind === "upload") {
        notify("Выберите текстовые файлы через кнопку загрузки.");
        return;
      }
      if (kind !== "gdrive" && kind !== "github") return;
      const pf = TA.ensureProjectFormState("remote");
      const opening = pf.remoteProvider !== kind;
      pf.remoteProvider = opening ? kind : "";
      pf.remoteError = "";
      if (opening) {
        const rc = pf.remoteConfig || {};
        if (kind === "gdrive" && rc.gdrive && !pf.gdriveUrl) {
          pf.gdriveUrl = String(rc.gdrive.url || rc.gdrive.id || "");
        } else if (kind === "github" && rc.github && !pf.githubRepo) {
          pf.githubRepo = String(rc.github.repo || rc.github.url || "");
          pf.githubBranch = String(rc.github.branch || "");
          pf.githubSubpath = String(rc.github.subpath || "");
        }
        pf.remoteItems = [];
      }
      renderApp();
      if (opening) loadRemotePickerList(kind);
    };
    ACTIONS["ta-remote-disconnect"] = async (el) => {
      const kind = (el && el.dataset && el.dataset.kind) || "";
      if (kind !== "gdrive" && kind !== "github") return;
      try {
        await apiCall("/api/teacher-agent/remote/disconnect", {
          method: "POST",
          body: JSON.stringify({ provider: kind })
        });
        if (state.data && state.data.remoteConnections) delete state.data.remoteConnections[kind];
        const pf = TA.ensureProjectFormState("remote");
        pf.remoteItems = [];
        pf.remoteError = "";
        if (pf.remoteConfig && typeof pf.remoteConfig === "object") {
          delete pf.remoteConfig[kind];
        }
        notify(kind === "gdrive" ? "Google Drive отключён" : "GitHub отключён");
        await refreshState();
      } catch (e) {
        notify((e && e.message) || "Не удалось отключить источник");
      }
    };
    ACTIONS["ta-remote-gdrive-import"] = (el) => {
      const pf = TA.ensureProjectFormState("remote");
      const urlInp = (typeof document !== "undefined" && typeof document.getElementById === "function")
        ? document.getElementById("ta-proj-gdrive-url")
        : null;
      const isRefresh = Boolean(el && el.dataset && el.dataset.refresh === "1");
      const gSrc = pf.remoteConfig && pf.remoteConfig.gdrive;
      const rawUrl = String(
        (urlInp && typeof urlInp.value === "string" ? urlInp.value : pf.gdriveUrl)
        || (isRefresh && gSrc ? (gSrc.url || gSrc.id) : "")
        || ""
      ).trim();
      if (!rawUrl) {
        pf.remoteError = "Вставьте ссылку на Google Drive / Google Docs";
        renderApp();
        return;
      }
      pf.gdriveUrl = rawUrl;
      runProjectRemoteImport("gdrive", { urlOrId: rawUrl });
    };
    ACTIONS["ta-remote-gdrive-pick"] = (el) => {
      const fileId = (el && el.dataset && el.dataset.fileId) || "";
      const isFolder = Boolean(el && el.dataset && el.dataset.isFolder === "1");
      if (!fileId) return;
      const pf = TA.ensureProjectFormState("remote");
      const pickUrl = isFolder
        ? `https://drive.google.com/drive/folders/${fileId}`
        : `https://drive.google.com/file/d/${fileId}/view`;
      pf.gdriveUrl = pickUrl;
      runProjectRemoteImport("gdrive", { urlOrId: pickUrl });
    };
    ACTIONS["ta-remote-github-import"] = (el) => {
      const pf = TA.ensureProjectFormState("remote");
      const qVal = (id) => {
        const inp = (typeof document !== "undefined" && typeof document.getElementById === "function")
          ? document.getElementById(id)
          : null;
        return inp && typeof inp.value === "string" ? inp.value : null;
      };
      const isRefresh = Boolean(el && el.dataset && el.dataset.refresh === "1");
      const ghSrc = pf.remoteConfig && pf.remoteConfig.github;
      const uVal = qVal("ta-proj-github-url");
      const bVal = qVal("ta-proj-github-branch");
      const pVal = qVal("ta-proj-github-path");
      const rawRepo = String(
        (uVal !== null ? uVal : pf.githubRepo)
        || (isRefresh && ghSrc ? (ghSrc.repo || ghSrc.url) : "")
        || ""
      ).trim();
      const branch = String((bVal !== null ? bVal : pf.githubBranch) || "").trim();
      const subpath = String((pVal !== null ? pVal : pf.githubSubpath) || "").trim();
      if (!rawRepo) {
        pf.remoteError = "Укажите репозиторий (owner/repo или URL GitHub)";
        renderApp();
        return;
      }
      pf.githubRepo = rawRepo;
      pf.githubBranch = branch;
      pf.githubSubpath = subpath;
      runProjectRemoteImport("github", { repo: rawRepo, branch, subpath });
    };
    ACTIONS["ta-remote-github-pick"] = (el) => {
      const repo = (el && el.dataset && el.dataset.repo) || "";
      const branch = (el && el.dataset && el.dataset.branch) || "";
      if (!repo) return;
      const pf = TA.ensureProjectFormState("remote");
      pf.githubRepo = repo;
      pf.githubBranch = branch;
      pf.githubSubpath = "";
      runProjectRemoteImport("github", { repo, branch, subpath: "" });
    };
    ACTIONS["ta-sync-project-remote"] = async (el) => {
      const pid = (el && el.dataset && el.dataset.id) || "";
      if (!pid) return;
      state.openProjMenuId = "";
      try {
        const res = await apiCall(`/api/teacher-agent/work-projects/${encodeURIComponent(pid)}/sync-remote`, { method: "POST" });
        const cnt = (res && res.project && Array.isArray(res.project.files)) ? res.project.files.length : 0;
        notify(`Источник синхронизирован (${cnt} ф.)`);
        await refreshState();
      } catch (e) {
        notify((e && e.message) || "Не удалось синхронизировать проект");
      }
    };
    ACTIONS["ta-proj-download-app"] = (el) => {
      const plat = (el && el.dataset && el.dataset.platform) || "";
      if (plat === "exe") notify("Десктоп-приложение Вектор (.exe для Windows) скоро будет доступно.");
      else notify("Десктоп-приложение Вектор (.dmg для macOS) скоро будет доступно.");
    };
    ACTIONS["ta-edit-project"] = (el) => {
      const pid = el && el.dataset ? el.dataset.id : "";
      const proj = (state.data.workProjects || []).find((p) => p.id === pid);
      if (!proj) return;
      state.editingProjectId = proj.id;
      state.projectFormOpen = true;
      state.openProjMenuId = "";
      state.ctxProjMenuOpen = false;
      state.projCourseMenuOpen = false;
      state.projCourseSearch = "";
      const rc = proj.remoteConfig && typeof proj.remoteConfig === "object" ? Object.assign({}, proj.remoteConfig) : {};
      state.projectForm = Object.assign(TA.defaultProjectFormState(proj.sourceMode), {
        title: proj.title || "",
        description: proj.description || "",
        instructions: proj.instructions || "",
        courseId: proj.courseId || "",
        color: proj.color || "blue",
        files: Array.isArray(proj.files) ? proj.files.map((f) => ({ name: f.name, size: f.size, existing: true })) : [],
        remoteConfig: rc,
        remoteProvider: rc.gdrive ? "gdrive" : (rc.github ? "github" : ""),
        gdriveUrl: (rc.gdrive && (rc.gdrive.url || rc.gdrive.id)) || "",
        githubRepo: (rc.github && (rc.github.repo || rc.github.url)) || "",
        githubBranch: (rc.github && rc.github.branch) || "",
        githubSubpath: (rc.github && rc.github.subpath) || ""
      });
      if (typeof window !== "undefined" && window.innerWidth < 960) state.mobileRailOpen = true;
      else state.railCollapsed = false;
      renderApp();
    };
    ACTIONS["ta-select-project"] = async (el) => {
      if (!ensureTeacherAgentView()) return;
      const pid = el && el.dataset ? (el.dataset.id || "") : "";
      state.activeProjectId = pid;
      state.projectFormOpen = false;
      state.editingProjectId = "";
      state.openProjMenuId = "";
      if (pid) {
        const proj = (state.data.workProjects || []).find((p) => p && p.id === pid);
        if (proj && proj.sourceMode) state.workEnvMode = proj.sourceMode;
        const matching = (state.data.workSessions || []).filter((s) => s.projectId === pid);
        const curMatch = state.activeWorkSessionId && matching.some((s) => s.id === state.activeWorkSessionId);
        if (!curMatch) {
          if (matching.length && typeof fetch === "function") {
            try {
              const res = await apiCall(`/api/teacher-agent/work-sessions/${encodeURIComponent(matching[0].id)}`);
              if (res && res.session) {
                state.activeWorkSessionId = res.session.id;
                state.workNewBlank = false;
                state.workMessages = Array.isArray(res.messages) ? res.messages.map(mapServerMsgToUi) : [];
                state.messages = state.workMessages;
                state.activeWorkWorkspaceFiles = Array.isArray(res.session.workspaceFiles) ? res.session.workspaceFiles : [];
                if (state.workMessages.length) state.pendingChatScroll = "bottom";
                if (res.session.permMode) state.permMode = res.session.permMode;
              }
            } catch (e) { /* игнор при офлайн-смоке */ }
          } else {
            state.activeWorkSessionId = "";
            state.workMessages = [];
            state.workNewBlank = true;
            state.messages = state.workMessages;
            state.activeWorkWorkspaceFiles = [];
          }
        }
      }
      renderApp();
    };
    ACTIONS["ta-pin-project"] = (el) => toggleRailItemPin(el, "workProjects", "/api/teacher-agent/work-projects", () => { state.openProjMenuId = ""; });
    ACTIONS["ta-delete-project"] = async (el) => {
      const pid = el && el.dataset ? el.dataset.id : "";
      if (!pid) return;
      state.openProjMenuId = "";
      try {
        await apiCall(`/api/teacher-agent/work-projects/${encodeURIComponent(pid)}`, { method: "DELETE" });
        if (state.activeProjectId === pid) state.activeProjectId = "";
        if (state.editingProjectId === pid) {
          state.editingProjectId = "";
          state.projectFormOpen = false;
        }
        await refreshState();
      } catch (e) { notify(e.message); }
    };
    ACTIONS["ta-new-session"] = () => {
      if (!ensureTeacherAgentView()) return;
      _selectSessionSeq += 1;
      const isWork = activeSessionMode() === "work";
      if (isWork) {
        state.activeWorkSessionId = "";
        state.workMessages = [];
        state.workNewBlank = true;
        state.messages = state.workMessages;
        state.activeWorkWorkspaceFiles = [];
        state.renamingWorkId = "";
        state.openWorkMenuId = "";
        state.openProjMenuId = "";
      } else {
        state.activeChatSessionId = "";
        state.chatMessages = [];
        state.chatNewBlank = true;
        state.messages = state.chatMessages;
        state.renamingChatId = "";
      }
      state.sessionMenuOpen = false;
      state.mobileRailOpen = false;
      syncTurnsMirrorIfNeeded();
      renderApp();
    };
    ACTIONS["ta-select-session"] = async (el) => {
      const sid = el && el.dataset ? el.dataset.id : "";
      if (!sid) return;
      if (!ensureTeacherAgentView()) return;
      const reqSeq = ++_selectSessionSeq;
      if (typeof TA.clearSessionUnread === "function") TA.clearSessionUnread(sid);
      const isWork = activeSessionMode() === "work";
      const targetMode = isWork ? "work" : "chat";
      const prevSid = isWork ? state.activeWorkSessionId : state.activeChatSessionId;
      const prevMsgs = isWork ? state.workMessages : state.chatMessages;
      if (prevSid && prevSid !== sid && Array.isArray(prevMsgs) && prevMsgs.length && typeof TA.cacheSessionMessages === "function") {
        TA.cacheSessionMessages(targetMode, prevSid, prevMsgs);
      }
      if (typeof TA.cancelPendingStreamPaint === "function") TA.cancelPendingStreamPaint();
      state.sessionMenuOpen = false;
      state.mobileRailOpen = false;
      if (isWork) {
        TA.closeWorkPopovers();
        state.renamingWorkId = "";
        state.openWorkMenuId = "";
        state.openProjMenuId = "";
      } else {
        state.renamingChatId = "";
      }
      const cachedMsgs = typeof TA.getCachedSessionMessages === "function"
        ? TA.getCachedSessionMessages(targetMode, sid)
        : null;
      const optimisticMsgs = Array.isArray(cachedMsgs) ? cachedMsgs.slice() : [];
      const liveTurnEarly = typeof TA.getTurnForSession === "function"
        ? TA.getTurnForSession(targetMode, sid)
        : null;
      if (liveTurnEarly && liveTurnEarly.userMsg) {
        const lastOpt = optimisticMsgs.length ? optimisticMsgs[optimisticMsgs.length - 1] : null;
        if (!lastOpt || lastOpt.role !== "user" || String(lastOpt.content || "") !== String(liveTurnEarly.userMsg.content || "")) {
          optimisticMsgs.push(liveTurnEarly.userMsg);
        }
      }
      if (isWork) {
        state.activeWorkSessionId = sid;
        state.workNewBlank = false;
        state.workMessages = optimisticMsgs;
        state.messages = state.workMessages;
      } else {
        state.activeChatSessionId = sid;
        state.chatNewBlank = false;
        state.chatMessages = optimisticMsgs;
        state.messages = state.chatMessages;
      }
      state.sessionLoadingId = (!cachedMsgs && !optimisticMsgs.length && !liveTurnEarly) ? sid : "";
      syncTurnsMirrorIfNeeded();
      if (optimisticMsgs.length) state.pendingChatScroll = "bottom";
      renderApp();
      try {
        const res = await apiCall(`/api/teacher-agent/${isWork ? "work-sessions" : "chat-sessions"}/${encodeURIComponent(sid)}`);
        if (reqSeq !== _selectSessionSeq) return;
        if (state.sessionLoadingId === sid) state.sessionLoadingId = "";
        if (res && res.session) {
          if (typeof TA.clearSessionUnread === "function") TA.clearSessionUnread(res.session.id);
          const mapped = Array.isArray(res.messages) ? res.messages.map(mapServerMsgToUi) : [];
          if (typeof TA.cacheSessionMessages === "function") {
            TA.cacheSessionMessages(targetMode, res.session.id, mapped);
          }
          const liveTurn = typeof TA.getTurnForSession === "function"
            ? TA.getTurnForSession(targetMode, res.session.id)
            : null;
          if (liveTurn && liveTurn.userMsg) {
            const lastM = mapped.length ? mapped[mapped.length - 1] : null;
            if (!lastM || lastM.role !== "user" || String(lastM.content || "") !== String(liveTurn.userMsg.content || "")) {
              mapped.push(liveTurn.userMsg);
            }
          }
          if (isWork) {
            state.activeWorkSessionId = res.session.id;
            state.workNewBlank = false;
            state.workMessages = mapped;
            state.messages = state.workMessages;
            state.activeProjectId = res.session.projectId || "";
            state.activeWorkWorkspaceFiles = Array.isArray(res.session.workspaceFiles) ? res.session.workspaceFiles : [];
            const sProj = state.activeProjectId ? (state.data.workProjects || []).find((p) => p && p.id === state.activeProjectId) : null;
            if (sProj && sProj.sourceMode) state.workEnvMode = sProj.sourceMode;
            if (res.session.permMode) state.permMode = res.session.permMode;
          } else {
            state.activeChatSessionId = res.session.id;
            state.chatNewBlank = false;
            state.chatMessages = mapped;
            state.messages = state.chatMessages;
          }
          syncTurnsMirrorIfNeeded();
          if (mapped.length) state.pendingChatScroll = "bottom";
          renderApp();
        }
      } catch (e) {
        if (reqSeq === _selectSessionSeq && state.sessionLoadingId === sid) {
          state.sessionLoadingId = "";
          renderApp();
        }
        notify(e.message);
      }
    };
    ACTIONS["ta-delete-session"] = async (el) => {
      const sid = el && el.dataset ? el.dataset.id : "";
      if (!sid) return;
      if (typeof TA.clearSessionUnread === "function") TA.clearSessionUnread(sid);
      const isWork = activeSessionMode() === "work";
      try {
        await apiCall(`/api/teacher-agent/${isWork ? "work-sessions" : "chat-sessions"}/${encodeURIComponent(sid)}`, { method: "DELETE" });
        if (isWork) {
          if (state.renamingWorkId === sid) state.renamingWorkId = "";
          state.data.workSessions = (state.data.workSessions || []).filter((s) => s.id !== sid);
          if (state.activeWorkSessionId === sid) {
            state.activeWorkSessionId = "";
            state.workMessages = [];
            state.workNewBlank = true;
            state.messages = state.workMessages;
          }
        } else {
          if (state.renamingChatId === sid) state.renamingChatId = "";
          state.data.chatSessions = (state.data.chatSessions || []).filter((s) => s.id !== sid);
          if (state.activeChatSessionId === sid) {
            state.activeChatSessionId = "";
            state.chatMessages = [];
            state.chatNewBlank = true;
            state.messages = state.chatMessages;
          }
        }
        await refreshState();
      } catch (e) { notify(e.message); }
    };
    ACTIONS["ta-handoff-to-work"] = (el) => {
      const q = (el && el.dataset && el.dataset.q) || "";
      switchMainMode("work");
      state.activeWorkSessionId = "";
      state.workMessages = [];
      state.workNewBlank = true;
      state.messages = state.workMessages;
      state.chatInput = q;
      state.workDraftInput = q;
      renderApp();
    };
    ACTIONS["ta-open-work-draft"] = () => {
      switchMainMode("work");
      state.rightTab = "draft";
      state.workToolOpen = "draft";
      renderApp();
    };
    ACTIONS["ta-work-drawer-close"] = () => {
      state.workToolOpen = "";
      state.standOpen = false;
      renderApp();
    };
    ACTIONS["ta-scroll-bottom"] = () => {
      if (typeof document === "undefined" || typeof document.getElementById !== "function") return;
      const logEl = document.getElementById("ta-chat-log");
      if (!logEl) return;
      const targetTop = Number(logEl.scrollHeight) || 0;
      if (typeof logEl.scrollTo === "function") {
        try {
          logEl.scrollTo({ top: targetTop, behavior: "smooth" });
        } catch (e) {
          logEl.scrollTop = targetTop;
        }
      } else {
        logEl.scrollTop = targetTop;
      }
      if (typeof TA.syncChatScrollUi === "function") {
        TA.syncChatScrollUi(logEl);
        if (typeof requestAnimationFrame === "function") {
          requestAnimationFrame(() => TA.syncChatScrollUi(logEl));
        }
      }
    };
    ACTIONS["ta-tab"] = (el) => {
      const nextTab = el.dataset.tab || "draft";
      state.mainMode = "work";
      if (el.dataset.toggle === "1" && state.workToolOpen === nextTab) {
        state.workToolOpen = "";
      } else {
        state.rightTab = nextTab;
        state.workToolOpen = nextTab;
      }
      renderApp();
    };
    ACTIONS["ta-model-menu-toggle"] = () => {
      const opening = !state.modelMenuOpen;
      TA.closeWorkPopovers();
      if (typeof TA.clearEffortFlyoutTimers === "function") TA.clearEffortFlyoutTimers();
      state.modelMenuOpen = opening;
      state.modelJustOpened = opening;
      state.modelSubmenu = "";
      state.modelSlideDir = "";
      state.effortFlyoutModelId = "";
      state.effortFlyoutPinned = false;
      state.mentionMenuOpen = false;
      state.permMenuOpen = false;
      state.permJustOpened = false;
      if (opening && typeof TA.refreshAvailableModels === "function") {
        TA.refreshAvailableModels(false).catch(() => null);
      }
      renderApp();
    };
    ACTIONS["ta-perm-menu-toggle"] = () => {
      const opening = !state.permMenuOpen;
      TA.closeWorkPopovers();
      if (typeof TA.clearEffortFlyoutTimers === "function") TA.clearEffortFlyoutTimers();
      state.permMenuOpen = opening;
      state.permJustOpened = opening;
      state.modelMenuOpen = false;
      state.modelJustOpened = false;
      state.modelSubmenu = "";
      state.modelSlideDir = "";
      state.effortFlyoutModelId = "";
      state.effortFlyoutPinned = false;
      state.mentionMenuOpen = false;
      renderApp();
    };
    ACTIONS["ta-mention-pick"] = (el) => {
      TA.applyMentionToken((el && el.dataset && el.dataset.token) || "@расписание");
    };
    ACTIONS["ta-cmd-hint-close"] = () => {
      state.dismissedMentionHint = TA.detectActiveMentionHint(state.chatInput) || state.activeMentionHint || "closed";
      const slot = (typeof document !== "undefined" && typeof document.getElementById === "function")
        ? document.getElementById("ta-cmd-hint-slot")
        : null;
      if (slot) {
        slot.innerHTML = "";
        return;
      }
      renderApp();
    };
    ACTIONS["ta-cmd-hint-example"] = (el) => {
      const full = String((el && el.dataset && el.dataset.full) || "").trim();
      if (!full) return;
      state.chatInput = full;
      if (state.mainMode === "work") state.workDraftInput = full;
      else state.chatDraftInput = full;
      state.mentionMenuOpen = false;
      state.mentionQuery = "";
      state.mentionIdx = 0;
      state.dismissedMentionHint = "";
      state.activeMentionHint = TA.detectActiveMentionHint(full);
      renderApp();
      if (typeof setTimeout === "function") {
        setTimeout(() => {
          try {
            const inp = typeof document !== "undefined" && document.getElementById ? document.getElementById("ta-chat-input") : null;
            if (inp && typeof inp.focus === "function") {
              inp.focus({ preventScroll: true });
              if (typeof inp.setSelectionRange === "function") {
                inp.setSelectionRange(full.length, full.length);
              }
            }
          } catch (err) { /* ignore */ }
        }, 0);
      }
    };
    ACTIONS["ta-task-create"] = (el) => {
      const ds = (el && el.dataset) || {};
      const md = TA.activeModelDisplay();
      const modelLabel = `${md.name}${md.sub ? " · " + md.sub : ""}`;
      const list = getActiveMessages();
      list.push({
        role: "assistant",
        content: TA.buildTaskCreatedReply(ds.kind || "practice", ds.group || "", ds.topic || ""),
        modelLabel,
        canGoCourses: true,
        createdAt: new Date().toISOString()
      });
      renderApp();
    };
    function proposalFromDataset(el) {
      const ds = (el && el.dataset) || {};
      const mIdx = Number(ds.msgIdx);
      const list = getActiveMessages();
      const msg = Number.isInteger(mIdx) ? (list[mIdx] || null) : null;
      const prop = msg && msg.courseProposal;
      const ui = TA.ensureProposalUiState(prop);
      return { ds, msg, prop, ui };
    }
    ACTIONS["ta-prop-action"] = (el) => {
      const { ds, prop, ui } = proposalFromDataset(el);
      if (!ui || ui.applying) return;
      const nextAct = ds.action === "create_new_course" ? "create_new_course" : "supplement_existing";
      if (nextAct === "supplement_existing" && !(prop.courses && prop.courses.length)) return;
      ui.expanded = true;
      ui.action = nextAct;
      ui.error = "";
      renderApp();
    };
    ACTIONS["ta-prop-course"] = (el) => {
      const { ds, prop, ui } = proposalFromDataset(el);
      if (!ui || ui.applying) return;
      ui.expanded = true;
      const cid = String(ds.courseId || "");
      const cObj = (prop.courses || []).find((c) => c.courseId === cid);
      if (!cObj) return;
      ui.courseId = cObj.courseId;
      ui.moduleId = cObj.recommendedModuleId || ((cObj.modules && cObj.modules[0] && cObj.modules[0].id) || "");
      let nextMode = cObj.recommendedMode || "new_topic";
      if (!prop.allowMaterialsOnly && nextMode === "materials_only") nextMode = "new_topic";
      ui.placementMode = nextMode;
      const selMod = (cObj.modules || []).find((m) => m.id === ui.moduleId) || (cObj.modules && cObj.modules[0]) || null;
      ui.topicId = cObj.recommendedTopicId || ((selMod && selMod.topics && selMod.topics[0] && selMod.topics[0].id) || "");
      ui.error = "";
      renderApp();
    };
    ACTIONS["ta-prop-module"] = (el) => {
      const { ds, prop, ui } = proposalFromDataset(el);
      if (!ui || ui.applying) return;
      ui.expanded = true;
      const mid = String(ds.moduleId || "");
      const cObj = (prop.courses || []).find((c) => c.courseId === ui.courseId);
      const mObj = cObj && (cObj.modules || []).find((m) => m.id === mid);
      ui.moduleId = mid;
      const topics = (mObj && Array.isArray(mObj.topics)) ? mObj.topics : [];
      if (!topics.length && ui.placementMode === "extend_topic") {
        ui.placementMode = "new_topic";
        ui.topicId = "";
      } else if (topics.length) {
        if (!topics.some((t) => t.id === ui.topicId)) ui.topicId = topics[0].id;
      }
      ui.error = "";
      renderApp();
    };
    ACTIONS["ta-prop-mode"] = (el) => {
      const { ds, prop, ui } = proposalFromDataset(el);
      if (!ui || ui.applying) return;
      ui.expanded = true;
      const mode = String(ds.mode || "new_topic");
      if (mode === "materials_only" && !prop.allowMaterialsOnly) return;
      const cObj = (prop.courses || []).find((c) => c.courseId === ui.courseId);
      const mObj = cObj && ((cObj.modules || []).find((m) => m.id === ui.moduleId) || (cObj.modules && cObj.modules[0]));
      const topics = (mObj && Array.isArray(mObj.topics)) ? mObj.topics : [];
      if (mode === "extend_topic" && !topics.length) return;
      ui.placementMode = mode;
      if (mode === "extend_topic" && topics.length && !topics.some((t) => t.id === ui.topicId)) {
        ui.topicId = topics[0].id;
      }
      ui.error = "";
      renderApp();
    };
    ACTIONS["ta-prop-topic"] = (el) => {
      const { ds, ui } = proposalFromDataset(el);
      if (!ui || ui.applying) return;
      ui.expanded = true;
      ui.topicId = String(ds.topicId || "");
      ui.error = "";
      renderApp();
    };
    ACTIONS["ta-prop-toggle"] = (el) => {
      const { ui } = proposalFromDataset(el);
      if (!ui) return;
      ui.expanded = !ui.expanded;
      renderApp();
    };
    ACTIONS["ta-prop-dismiss"] = (el) => {
      const { msg, ui } = proposalFromDataset(el);
      if (!ui) return;
      ui.dismissed = true;
      if (msg && msg.id && TA.markProposalDismissed) TA.markProposalDismissed(msg.id, "course");
      renderApp();
    };
    ACTIONS["ta-prop-apply"] = async (el) => {
      const { msg, prop, ui } = proposalFromDataset(el);
      if (!prop || !ui || ui.applying) return;
      ui.expanded = true;
      const dc = prop.draftContent || {};
      const effMode = activeSessionMode();
      const activeSid = (effMode === "work" ? state.activeWorkSessionId : state.activeChatSessionId) || "";
      const payload = {
        proposalKind: prop.kind || "assignment",
        action: ui.action || "supplement_existing",
        courseId: ui.courseId || "",
        moduleId: ui.moduleId || "",
        placementMode: ui.placementMode || "new_topic",
        topicId: ui.topicId || "",
        newCourseTitle: ui.newCourseTitle || "",
        subject: ui.subject || "",
        categoryPath: ui.categoryPath || "",
        groupName: ui.groupName || "",
        moduleTitle: ui.moduleTitle || "",
        topicTitle: ui.topicTitle || dc.topicTitle || prop.topic || "Практическое занятие",
        stepTitle: ui.stepTitle || dc.stepTitle || `Практика: ${prop.topic || "Занятие"}`,
        materialTitle: ui.materialTitle || dc.materialTitle || "",
        contentMd: dc.contentMd || "",
        rubricText: dc.rubricText || "",
        rubric: Array.isArray(dc.rubric) ? dc.rubric : [],
        topicsPlan: Array.isArray(dc.topicsPlan) ? dc.topicsPlan : [],
        deliverableFormat: dc.deliverableFormat || "Любой файл",
        checkMode: dc.checkMode || "manual",
        docTitle: dc.docTitle || "Материалы курса",
        section: dc.section || prop.topic || "",
        sessionId: activeSid,
        sessionMode: effMode,
        messageId: (msg && msg.id) || ""
      };
      if (typeof fetch !== "function") {
        ui.appliedResult = {
          ok: true,
          courseId: payload.courseId || "new-course",
          topicId: payload.topicId || "",
          tab: payload.placementMode === "materials_only" ? "materials" : "program",
          summary: payload.action === "create_new_course"
            ? `Создан новый курс «${payload.newCourseTitle}».`
            : `Изменения применены к курсу (${payload.placementMode}).`
        };
        renderApp();
        return;
      }
      ui.applying = true;
      ui.error = "";
      renderApp();
      try {
        const res = await apiCall("/api/teacher-agent/course-proposals/apply", {
          method: "POST",
          body: JSON.stringify(payload)
        });
        ui.appliedResult = res;
        ui.applying = false;
        await refreshState();
        notify(res.summary || "Изменения сохранены в курсе ✓");
      } catch (err) {
        ui.applying = false;
        ui.error = (err && err.message) || "Не удалось применить изменения к курсу";
        renderApp();
      }
    };
    function pubProposalFromDataset(el) {
      const ds = (el && el.dataset) || {};
      const mIdx = Number(ds.msgIdx);
      const list = getActiveMessages();
      const msg = Number.isInteger(mIdx) ? (list[mIdx] || null) : null;
      const pp = msg && msg.publishProposal;
      const ui = TA.ensurePublishProposalUiState(pp);
      return { ds, msg, pp, ui };
    }
    ACTIONS["ta-pub-course"] = (el) => {
      const { ds, pp, ui } = pubProposalFromDataset(el);
      if (!pp || !ui || ui.applying) return;
      const cid = String(ds.courseId || "");
      const cObj = (pp.courses || []).find((c) => c.courseId === cid);
      if (!cObj) return;
      ui.courseId = cObj.courseId;
      const mods = Array.isArray(cObj.modules) ? cObj.modules : [];
      const recMod = mods.find((m) => m.id === cObj.recommendedModuleId)
        || mods.find((m) => Number(m.hiddenCount || 0) > 0 || m.hidden)
        || mods[0]
        || null;
      ui.moduleId = recMod ? recMod.id : "";
      const hidTops = (recMod && Array.isArray(recMod.hiddenTopics)) ? recMod.hiddenTopics : [];
      ui.topicId = (hidTops[0] && hidTops[0].id) || "";
      ui.scope = "topic";
      ui.forceNotFound = false;
      ui.error = "";
      renderApp();
    };
    ACTIONS["ta-pub-module"] = (el) => {
      const { ds, pp, ui } = pubProposalFromDataset(el);
      if (!pp || !ui || ui.applying) return;
      const mid = String(ds.moduleId || "");
      const cObj = (pp.courses || []).find((c) => c.courseId === ui.courseId);
      const mObj = cObj && (cObj.modules || []).find((m) => m.id === mid);
      if (!mObj) return;
      ui.moduleId = mid;
      const hidTops = Array.isArray(mObj.hiddenTopics) ? mObj.hiddenTopics : [];
      ui.topicId = (hidTops[0] && hidTops[0].id) || "";
      ui.scope = "topic";
      ui.forceNotFound = false;
      ui.error = "";
      renderApp();
    };
    ACTIONS["ta-pub-topic"] = (el) => {
      const { ds, ui } = pubProposalFromDataset(el);
      if (!ui || ui.applying) return;
      ui.topicId = String(ds.topicId || "");
      ui.scope = "topic";
      ui.error = "";
      renderApp();
    };
    ACTIONS["ta-pub-scope-mod"] = (el) => {
      const { ui } = pubProposalFromDataset(el);
      if (!ui || ui.applying) return;
      ui.scope = "module";
      ui.error = "";
      renderApp();
    };
    ACTIONS["ta-pub-switch-select"] = (el) => {
      const { ui } = pubProposalFromDataset(el);
      if (!ui || ui.applying) return;
      ui.viewMode = "select";
      ui.forceNotFound = false;
      ui.error = "";
      renderApp();
    };
    ACTIONS["ta-pub-switch-memory"] = (el) => {
      const { pp, ui } = pubProposalFromDataset(el);
      if (!pp || !pp.memoryTarget || !ui || ui.applying) return;
      ui.viewMode = "memory";
      ui.error = "";
      renderApp();
    };
    ACTIONS["ta-pub-not-found"] = (el) => {
      const { ui } = pubProposalFromDataset(el);
      if (!ui || ui.applying) return;
      ui.forceNotFound = true;
      ui.error = "";
      renderApp();
    };
    ACTIONS["ta-pub-back-hidden"] = (el) => {
      const { ui } = pubProposalFromDataset(el);
      if (!ui || ui.applying) return;
      ui.forceNotFound = false;
      ui.error = "";
      renderApp();
    };
    ACTIONS["ta-pub-dismiss"] = (el) => {
      const { msg, ui } = pubProposalFromDataset(el);
      if (!ui || ui.applying) return;
      ui.dismissed = true;
      if (msg && msg.id && TA.markProposalDismissed) TA.markProposalDismissed(msg.id, "publish");
      renderApp();
    };
    ACTIONS["ta-pub-edit-toggle"] = (el) => {
      const { ui } = pubProposalFromDataset(el);
      if (!ui || ui.applying) return;
      ui.editing = !ui.editing;
      ui.error = "";
      renderApp();
    };
    ACTIONS["ta-pub-cancel"] = async (el) => {
      const { pp, ui } = pubProposalFromDataset(el);
      if (!pp || !ui || ui.applying) return;
      if (ui.previewKey && ui.previewToken && !ui.stalePreview) {
        ui.stalePreview = { version: Number(ui.version || 1), previewToken: String(ui.previewToken || "") };
      }
      ui.cancelled = true;
      ui.error = "";
      if (ui.previewKey && typeof fetch === "function") {
        try {
          await apiCall("/api/teacher-agent/publish-assignment/cancel", {
            method: "POST",
            body: JSON.stringify({ previewKey: ui.previewKey })
          });
        } catch (err) {
          ui.error = (err && err.detail && err.detail.error) || (err && err.message) || "Не удалось отменить предпросмотр";
        }
      }
      notify("Предпросмотр отменён, публикаций 0");
      renderApp();
    };
    ACTIONS["ta-pub-revise"] = async (el) => {
      const { pp, ui } = pubProposalFromDataset(el);
      if (!pp || !ui || ui.applying) return;
      if (ui.previewKey && ui.previewToken) {
        ui.stalePreview = { version: Number(ui.version || 1), previewToken: String(ui.previewToken || "") };
      }
      ui.error = "";
      if (ui.previewKey && typeof fetch === "function") {
        ui.applying = true;
        renderApp();
        try {
          const rev = await apiCall("/api/teacher-agent/publish-assignment/revise", {
            method: "POST",
            body: JSON.stringify({
              previewKey: ui.previewKey,
              contentMd: String(ui.contentMd || "").trim(),
              deadline: String(ui.deadline || "").trim()
            })
          });
          ui.version = Number((rev && rev.version) || (ui.version || 1) + 1);
          ui.previewToken = String((rev && rev.previewToken) || "");
          ui.cancelled = false;
          ui.editing = false;
          ui.applying = false;
          notify(`Предпросмотр обновлён (v${ui.version}) ✓`);
        } catch (err) {
          ui.applying = false;
          ui.error = (err && err.detail && err.detail.error) || (err && err.message) || "Не удалось обновить предпросмотр";
        }
      } else {
        ui.version = Number(ui.version || 1) + 1;
        ui.cancelled = false;
        ui.editing = false;
      }
      renderApp();
    };
    async function submitPublishProposal(el, opts) {
      const { msg, pp, ui } = pubProposalFromDataset(el);
      if (!pp || !ui || ui.applying) return;
      const effMode = activeSessionMode();
      const activeSid = (effMode === "work" ? state.activeWorkSessionId : state.activeChatSessionId) || "";
      const isMem = ui.viewMode === "memory" && Boolean(pp.memoryTarget);
      const mt = pp.memoryTarget || {};
      const useStale = Boolean(opts && opts.useStale && ui.stalePreview);
      const payload = {
        courseId: isMem ? (mt.courseId || "") : (ui.courseId || ""),
        moduleId: isMem ? (mt.moduleId || "") : (ui.moduleId || ""),
        topicId: isMem ? (mt.topicId || "") : (ui.scope === "module" ? "" : (ui.topicId || "")),
        scope: isMem ? "topic" : (ui.scope || "topic"),
        groupName: pp.groupName || "",
        deadline: String(ui.deadline || "").trim(),
        contentMd: String(ui.contentMd || "").trim(),
        previewKey: isMem ? String(ui.previewKey || "") : "",
        previewToken: isMem ? String(useStale ? ui.stalePreview.previewToken : (ui.previewToken || "")) : "",
        expectedVersion: (isMem && ui.previewKey) ? Number(useStale ? ui.stalePreview.version : (ui.version || 1)) : null,
        proposalMessageId: isMem ? (mt.proposalMessageId || "") : "",
        sessionId: activeSid,
        sessionMode: effMode,
        messageId: (msg && msg.id) || ""
      };
      if (typeof fetch !== "function") {
        ui.publishedResult = {
          ok: true,
          courseId: payload.courseId || "db",
          topicId: payload.topicId || "",
          summary: `Задание открыто и опубликовано${payload.groupName ? ` для ${payload.groupName}` : ""}.`
        };
        renderApp();
        return;
      }
      ui.applying = true;
      ui.error = "";
      renderApp();
      try {
        const res = await apiCall("/api/teacher-agent/publish-assignment/apply", {
          method: "POST",
          body: JSON.stringify(payload)
        });
        ui.publishedResult = res;
        ui.applying = false;
        await refreshState();
        notify(res && res.wasDuplicate ? "Дубликат не создан (уже опубликовано) ✓" : ((res && res.summary) || "Задание опубликовано для участников ✓"));
      } catch (err) {
        ui.applying = false;
        ui.error = (err && err.detail && err.detail.error) || (err && err.message) || "Не удалось опубликовать задание";
        renderApp();
      }
    }
    ACTIONS["ta-pub-apply"] = async (el) => { await submitPublishProposal(el, { useStale: false }); };
    ACTIONS["ta-pub-apply-stale"] = async (el) => { await submitPublishProposal(el, { useStale: true }); };
    ACTIONS["ta-pub-apply-repeat"] = async (el) => { await submitPublishProposal(el, { useStale: false }); };
    ACTIONS["ta-pub-create-new"] = async (el) => {
      const { pp, ui } = pubProposalFromDataset(el);
      if (!pp || !ui) return;
      const courses = Array.isArray(pp.courses) ? pp.courses : [];
      const selCourse = courses.find((c) => c.courseId === ui.courseId) || courses[0] || null;
      const grp = String(pp.groupName || "").trim();
      const cTitle = selCourse ? String(selCourse.title || "").trim() : "";
      const prompt = `Подготовь практическое задание${grp ? ` для ${grp}` : ""}${cTitle ? ` по курсу «${cTitle}»` : ""}`;
      await TA.sendChat(prompt);
    };
    function annProposalFromDataset(el) {
      const ds = (el && el.dataset) || {};
      const mIdx = Number(ds.msgIdx);
      const list = getActiveMessages();
      const msg = Number.isInteger(mIdx) ? (list[mIdx] || null) : null;
      const ap = msg && msg.announcementProposal;
      const ui = TA.ensureAnnouncementUiState(ap);
      return { ds, msg, ap, ui };
    }
    ACTIONS["ta-ann-group"] = (el) => {
      const { ds, ap, ui } = annProposalFromDataset(el);
      if (!ap || !ui || ui.sending) return;
      const gKey = String(ds.groupKey || "");
      const gObj = (ap.existingGroups || []).find((g) => g.key === gKey);
      if (!gObj) return;
      ui.selectedGroupKey = gObj.key;
      ui.error = "";
      if (!ui.bodyEditedManually) ui.body = TA.composeAnnouncementText(ap, ui);
      renderApp();
    };
    ACTIONS["ta-ann-use-date"] = (el) => {
      const { ap, ui } = annProposalFromDataset(el);
      if (!ap || !ui || ui.sending) return;
      const selGrp = (ap.existingGroups || []).find((g) => g.key === ui.selectedGroupKey);
      if (!selGrp || !selGrp.nextLessonDate) return;
      ui.eventDate = String(selGrp.nextLessonDate);
      if (!ui.bodyEditedManually) ui.body = TA.composeAnnouncementText(ap, ui);
      renderApp();
    };
    ACTIONS["ta-ann-use-deadline"] = (el) => {
      const { ap, ui } = annProposalFromDataset(el);
      if (!ap || !ui || ui.sending) return;
      const selGrp = (ap.existingGroups || []).find((g) => g.key === ui.selectedGroupKey);
      if (!selGrp || !selGrp.confirmedDeadline) return;
      ui.deadline = String(selGrp.confirmedDeadline);
      if (!ui.bodyEditedManually) ui.body = TA.composeAnnouncementText(ap, ui);
      renderApp();
    };
    ACTIONS["ta-ann-resync"] = (el) => {
      const { ap, ui } = annProposalFromDataset(el);
      if (!ap || !ui) return;
      ui.bodyEditedManually = false;
      ui.body = TA.composeAnnouncementText(ap, ui);
      renderApp();
    };
    ACTIONS["ta-ann-send-chat"] = async (el) => {
      const { msg, ap, ui } = annProposalFromDataset(el);
      if (!ap || !ui || ui.sending) return;
      const groups = Array.isArray(ap.existingGroups) ? ap.existingGroups : [];
      const selGrp = groups.find((g) => g.key === ui.selectedGroupKey) || null;
      if (!selGrp) {
        ui.error = "Сначала выберите существующую учебную группу.";
        renderApp();
        return;
      }
      const txt = String(ui.body || TA.composeAnnouncementText(ap, ui) || "").trim();
      if (!txt) {
        ui.error = "Введите текст объявления.";
        renderApp();
        return;
      }
      const effMode = activeSessionMode();
      const activeSid = (effMode === "work" ? state.activeWorkSessionId : state.activeChatSessionId) || "";
      const payload = {
        courseId: selGrp.courseId,
        groupName: selGrp.groupName,
        topic: ui.topic || "",
        eventDate: ui.eventDate || "",
        deadline: ui.deadline || "",
        body: txt,
        sessionId: activeSid,
        sessionMode: effMode,
        messageId: (msg && msg.id) || ""
      };
      if (typeof fetch !== "function") {
        ui.sentResult = {
          ok: true,
          courseId: selGrp.courseId,
          courseTitle: selGrp.courseTitle,
          groupName: selGrp.groupName,
          displayName: selGrp.displayName,
          summary: `Объявление отправлено в чат группы ${selGrp.displayName}.`
        };
        if (Array.isArray(state.data.groupMessages)) {
          state.data.groupMessages.push({
            id: `msg-${Date.now()}`,
            courseId: selGrp.courseId,
            groupName: selGrp.groupName,
            senderRole: "teacher",
            senderName: "Преподаватель",
            body: txt,
            createdAt: new Date().toISOString()
          });
        }
        renderApp();
        return;
      }
      ui.sending = true;
      ui.error = "";
      renderApp();
      try {
        const res = await apiCall("/api/teacher-agent/announcements/send-chat", {
          method: "POST",
          body: JSON.stringify(payload)
        });
        ui.sentResult = res;
        ui.sending = false;
        await refreshState();
        notify(res.summary || `Объявление отправлено в чат группы ${selGrp.displayName} ✓`);
      } catch (err) {
        ui.sending = false;
        ui.error = (err && err.message) || "Не удалось отправить объявление в чат группы";
        renderApp();
      }
    };
    async function triggerExternalAnnouncementShare(el, channel) {
      const { ap, ui } = annProposalFromDataset(el);
      if (!ap || !ui) return;
      const groups = Array.isArray(ap.existingGroups) ? ap.existingGroups : [];
      const selGrp = groups.find((g) => g.key === ui.selectedGroupKey) || null;
      if (groups.length && !selGrp) {
        ui.error = "Сначала выберите существующую учебную группу.";
        renderApp();
        return;
      }
      const txt = String(ui.body || TA.composeAnnouncementText(ap, ui) || "").trim();
      if (!txt) {
        ui.error = "Введите текст объявления.";
        renderApp();
        return;
      }
      ui.error = "";
      await TA.copyTextToClipboard(txt);
      const url = channel === "whatsapp"
        ? `https://wa.me/?text=${encodeURIComponent(txt)}`
        : "https://web.telegram.org/";
      ui.lastExternal = { channel, url, at: Date.now() };
      state.lastExternalShare = { channel, url, text: txt };
      if (typeof window !== "undefined" && typeof window.open === "function") {
        try {
          window.open(url, "_blank", "noopener,noreferrer");
        } catch (e) { /* игнор */ }
      }
      notify(
        channel === "whatsapp"
          ? "Объявление скопировано и открыт WhatsApp ✓"
          : "Объявление скопировано — открыт Telegram (вставьте в чат) ✓"
      );
      renderApp();
    }
    ACTIONS["ta-ann-send-wa"] = async (el) => triggerExternalAnnouncementShare(el, "whatsapp");
    ACTIONS["ta-ann-send-tg"] = async (el) => triggerExternalAnnouncementShare(el, "telegram");
    ACTIONS["ta-source-open"] = (el) => {
      const ds = (el && el.dataset) || {};
      const docId = String(ds.docId || "").trim();
      const docTitle = String(ds.docTitle || "").trim();
      const section = String(ds.section || "").trim();
      const courseIdHint = String(ds.courseId || "").trim();
      const norm = (v) => String(v || "").toLowerCase().replace(/[«»"'`]/g, "").replace(/\s+/g, " ").trim();
      const nTitle = norm(docTitle);
      const nSec = norm(section);
      const mats = Array.isArray(state.data.materials) ? state.data.materials : [];
      let mat = null;
      if (docId && nSec) {
        mat = mats.find((m) => m && String(m.docId || "").trim() === docId && norm(m.section) === nSec) || null;
      }
      if (!mat && docId) {
        mat = mats.find((m) => m && String(m.docId || "").trim() === docId) || null;
      }
      if (!mat && nTitle && nSec) {
        mat = mats.find((m) => m && norm(m.docTitle) === nTitle && norm(m.section) === nSec) || null;
      }
      if (!mat && nTitle) {
        mat = mats.find((m) => m && norm(m.docTitle) === nTitle) || null;
      }
      if (!mat && (nTitle || nSec)) {
        mat = mats.find((m) => {
          if (!m) return false;
          const mTitle = norm(m.docTitle);
          const mSec = norm(m.section);
          const titleOk = !nTitle || mTitle.includes(nTitle) || nTitle.includes(mTitle);
          const secOk = !nSec || mSec === nSec || mSec.includes(nSec) || nSec.includes(mSec);
          return titleOk && secOk;
        }) || null;
      }
      const courses = Array.isArray(state.data.courses) ? state.data.courses : [];
      const effCourseId = String((mat && mat.courseId) || courseIdHint || "").trim();
      let course = effCourseId ? (courses.find((c) => c && c.id === effCourseId) || null) : null;
      if (!course && nTitle) {
        course = courses.find((c) => c && c.title && nTitle.includes(norm(c.title))) || null;
      }
      state.sourcePreview = {
        docId,
        docTitle: (mat && mat.docTitle) || docTitle || "Материал курса",
        section: (mat && mat.section) || section || "",
        title: (mat && mat.title) || "",
        courseId: (course && course.id) || effCourseId || "",
        courseTitle: (course && course.title) || "",
        deliverableFormat: (mat && mat.deliverableFormat) || "",
        deadline: (mat && mat.deadline) || "",
        rubric: (mat && Array.isArray(mat.rubric)) ? mat.rubric : [],
        contentMd: (mat && mat.contentMd) || ""
      };
      renderApp();
    };
    ACTIONS["ta-source-close"] = () => {
      state.sourcePreview = null;
      renderApp();
    };
    ACTIONS["ta-rag-open-course"] = (el) => {
      const ds = (el && el.dataset) || {};
      const cid = String(ds.courseId || "").trim();
      if (!cid) return;
      state.sourcePreview = null;
      const tid = String(ds.topicId || "").trim();
      const rawTab = String(ds.tab || "program").trim();
      const tab = rawTab === "materials" ? "materials" : "program";
      state.courseFormOpen = false;
      state.courseOpenId = cid;
      state.activeCourseId = cid;
      state.courseDetailTab = tab;
      state.courseTopicId = tid;
      state.courseTopicMode = "edit";
      if (tid && typeof TA.normalizeCourseHierarchy === "function" && typeof TA.findTopicInHierarchy === "function") {
        const course = (state.data.courses || []).find((c) => c.id === cid);
        if (course) {
          const hier = TA.normalizeCourseHierarchy(course.templateSteps || []);
          const topic = TA.findTopicInHierarchy(hier, tid);
          if (topic && Array.isArray(topic.steps) && topic.steps.length && typeof TA.loadStepIntoEditor === "function") {
            TA.loadStepIntoEditor(topic.steps[0].step, topic.steps[0].flatIdx, { openLegacyForm: false });
            state.courseStepIdx = 0;
          }
        }
      }
      const ctx = typeof getCtx === "function" ? getCtx() : null;
      if (ctx && typeof ctx.go === "function") ctx.go("tutor-courses");
      else renderApp();
    };
    ACTIONS["ta-perm-pick"] = (el) => {
      const pid = el.dataset.perm || "turbo";
      if (PERM_MODES.some((p) => p.id === pid)) {
        state.permMode = pid;
        if (state.activeWorkSessionId && typeof fetch === "function") {
          apiCall(`/api/teacher-agent/work-sessions/${encodeURIComponent(state.activeWorkSessionId)}`, {
            method: "PATCH",
            body: JSON.stringify({ permMode: pid })
          }).catch(() => {});
        }
      }
      state.permMenuOpen = false;
      renderApp();
    };
    ACTIONS["ta-stand-toggle"] = () => {
      state.mainMode = "work";
      state.workToolOpen = state.workToolOpen === "stand" ? "" : "stand";
      state.standOpen = state.workToolOpen === "stand";
      renderApp();
    };
    ACTIONS["ta-model-pick"] = (el) => {
      const list = typeof getAvailableModels === "function" ? getAvailableModels() : AI_MODELS;
      if (!list.length) return;
      const mid = (el && el.dataset && el.dataset.model) || (list[0] && list[0].id) || "";
      const prev = state.selectedModel;
      const picked = list.find((m) => m && m.id === mid) || list[0];
      if (!picked) return;
      if (typeof TA.clearEffortFlyoutTimers === "function") TA.clearEffortFlyoutTimers();
      if (picked && picked.locked) {
        state.modelMenuOpen = false;
        state.modelJustOpened = false;
        state.modelSubmenu = "";
        state.modelSlideDir = "";
        state.effortFlyoutModelId = "";
        state.effortFlyoutPinned = false;
        state.subHighlightPlan = picked.requiredPlan || (el && el.dataset && el.dataset.reqPlan) || "pro";
        state.subModalOpen = true;
        renderApp();
        return;
      }
      state.selectedModel = picked.id;
      if (typeof saveStoredModel === "function") saveStoredModel(picked.id);
      if (picked.id === "orchestrator" && prev !== "orchestrator" && (state.thinkingEffort === "Low" || state.thinkingEffort === "Medium")) {
        state.thinkingEffort = "High";
      }
      if (picked.hasThinking) {
        state.thinkingEffort = TA.getModelEffort(picked) || state.thinkingEffort;
      }
      state.modelMenuOpen = false;
      state.modelJustOpened = false;
      state.modelSubmenu = "";
      state.modelSlideDir = "";
      state.effortFlyoutModelId = "";
      state.effortFlyoutPinned = false;
      renderApp();
    };
    ACTIONS["ta-model-effort-open"] = (el) => {
      const list = typeof getAvailableModels === "function" ? getAvailableModels() : AI_MODELS;
      const mid = String((el && el.dataset && el.dataset.model) || "").trim();
      const picked = list.find((m) => m && m.id === mid && !m.locked && m.hasThinking);
      if (!picked) return;
      if (state.effortFlyoutModelId === picked.id && state.effortFlyoutPinned) {
        if (typeof TA.closeEffortFlyout === "function") TA.closeEffortFlyout(false);
        return;
      }
      state.modelMenuOpen = true;
      state.modelJustOpened = false;
      state.modelSubmenu = "";
      state.modelSlideDir = "";
      if (typeof TA.openEffortFlyout === "function") TA.openEffortFlyout(picked.id, { pinned: true });
    };
    ACTIONS["ta-model-effort-close"] = () => {
      if (typeof TA.closeEffortFlyout === "function") TA.closeEffortFlyout(false);
    };
    ACTIONS["ta-dismiss-limits-notice"] = () => {
      state.limitsNoticeDismissed = true;
      if (typeof saveLimitsNoticeDismissed === "function") saveLimitsNoticeDismissed(true);
      renderApp();
    };
    let _subQrPollTimer = null;
    let _subQrPollTicks = 0;
    function stopSubQrPoll() {
      if (_subQrPollTimer && typeof clearInterval === "function") {
        clearInterval(_subQrPollTimer);
      }
      _subQrPollTimer = null;
      _subQrPollTicks = 0;
    }
    async function checkSubQrOrder(orderId) {
      if (!orderId || typeof fetch !== "function") return;
      if (state.subQr && state.subQr.orderId === orderId) {
        state.subQr.checking = true;
        state.subQr.error = "";
        renderApp();
      }
      try {
        const res = await apiCall(`/api/teacher-agent/subscription/orders/${encodeURIComponent(orderId)}`, { method: "GET" });
        const ord = res && res.order;
        if (ord && ord.status === "succeeded") {
          stopSubQrPoll();
          if (res.subscription) {
            state.subscription = res.subscription;
            checkSubscriptionExpiryNotice(state.subscription);
          }
          if (Array.isArray(res.plans)) state.subscriptionPlans = res.plans;
          if (Array.isArray(res.availableModels)) {
            state.data = state.data || {};
            state.data.config = Object.assign({}, state.data.config || {}, { availableModels: res.availableModels });
          }
          state.subQr = null;
          state.subModalOpen = false;
          const pName = (res.subscription && res.subscription.planName) || ord.planId || "подписка";
          const expStr = typeof formatSubExpiresDate === "function" ? formatSubExpiresDate(res.subscription && res.subscription.expiresAt) : "";
          notify(`Подписка «${pName}» активна${expStr ? ` до ${expStr}` : ""} ✓ Модели разблокированы.`);
          renderApp();
          await refreshState();
          return;
        }
        if (ord && ord.status === "canceled") {
          stopSubQrPoll();
          if (state.subQr && state.subQr.orderId === orderId) {
            state.subQr.checking = false;
            state.subQr.status = "canceled";
            state.subQr.error = "Оплата подписки отменена или истёк срок QR-кода.";
            renderApp();
          } else {
            notify("Оплата подписки отменена.");
          }
          return;
        }
        if (state.subQr && state.subQr.orderId === orderId) {
          state.subQr.checking = false;
          renderApp();
        }
      } catch (err) {
        if (state.subQr && state.subQr.orderId === orderId) {
          state.subQr.checking = false;
          state.subQr.error = (err && err.message) || "Не удалось проверить статус оплаты.";
          renderApp();
        }
      }
    }
    function startSubQrPoll(orderId) {
      stopSubQrPoll();
      if (!orderId || typeof setInterval !== "function") return;
      _subQrPollTimer = setInterval(() => {
        if (!state.subModalOpen || !state.subQr || state.subQr.orderId !== orderId) {
          stopSubQrPoll();
          return;
        }
        _subQrPollTicks += 1;
        if (_subQrPollTicks > 240) {
          stopSubQrPoll();
          return;
        }
        if (!state.subQr.checking) {
          checkSubQrOrder(orderId);
        }
      }, 2500);
    }
    TA.stopSubQrPoll = stopSubQrPoll;
    TA.checkSubQrOrder = checkSubQrOrder;

    ACTIONS["ta-sub-open"] = (el) => {
      const hl = (el && el.dataset && el.dataset.plan) || "";
      if (typeof TA.clearEffortFlyoutTimers === "function") TA.clearEffortFlyoutTimers();
      state.modelMenuOpen = false;
      state.modelJustOpened = false;
      state.modelSubmenu = "";
      state.modelSlideDir = "";
      state.effortFlyoutModelId = "";
      state.effortFlyoutPinned = false;
      if (hl) state.subHighlightPlan = hl;
      else if (!state.subHighlightPlan) state.subHighlightPlan = "pro";
      state.subError = "";
      state.subModalOpen = true;
      renderApp();
      if (typeof fetch === "function") {
        apiCall("/api/teacher-agent/subscription", { method: "GET" })
          .then((res) => {
            if (!res || typeof res !== "object") return;
            if (Array.isArray(res.plans) && res.plans.length) state.subscriptionPlans = res.plans;
            if (res.subscription) state.subscription = res.subscription;
            if (typeof res.paymentsConfigured === "boolean") {
              state.data = state.data || {};
              state.data.config = Object.assign({}, state.data.config || {}, {
                paymentsConfigured: res.paymentsConfigured,
                paymentProvider: res.paymentProvider || "none",
                supportTelegram: res.supportTelegram || "willagex"
              });
              state.subPaymentsUnavailable = !res.paymentsConfigured;
            }
            if (state.subModalOpen) renderApp();
          })
          .catch(() => {});
      }
    };
    ACTIONS["ta-sub-method"] = (el) => {
      const m = String((el && el.dataset && el.dataset.v) || "").trim().toLowerCase();
      state.subPayMethod = m === "card" ? "card" : "sbp";
      state.subError = "";
      renderApp();
    };
    ACTIONS["ta-sub-close"] = () => {
      stopSubQrPoll();
      state.subQr = null;
      state.subError = "";
      state.subModalOpen = false;
      state.subBusyPlanId = "";
      renderApp();
    };
    ACTIONS["ta-sub-stay"] = () => {};
    ACTIONS["ta-sub-qr-back"] = () => {
      stopSubQrPoll();
      state.subQr = null;
      renderApp();
    };
    ACTIONS["ta-sub-qr-check"] = () => {
      if (state.subQr && state.subQr.orderId) checkSubQrOrder(state.subQr.orderId);
    };
    ACTIONS["ta-sub-qr-sim"] = async () => {
      if (!state.subQr || !state.subQr.orderId || typeof fetch !== "function") return;
      state.subQr.checking = true;
      state.subQr.error = "";
      renderApp();
      try {
        await apiCall("/api/payments/tbank/sandbox/simulate", {
          method: "POST",
          body: JSON.stringify({ orderId: state.subQr.orderId, status: "CONFIRMED" })
        });
        await checkSubQrOrder(state.subQr.orderId);
      } catch (err) {
        if (state.subQr) {
          state.subQr.checking = false;
          state.subQr.error = (err && err.message) || "Не удалось симулировать оплату.";
          renderApp();
        }
      }
    };
    ACTIONS["ta-sub-buy"] = async (el) => {
      const planId = String((el && el.dataset && el.dataset.plan) || "").trim().toLowerCase();
      if (!planId || state.subBusyPlanId) return;
      state.subBusyPlanId = planId;
      state.subError = "";
      renderApp();
      try {
        const res = await apiCall("/api/teacher-agent/subscription/checkout", {
          method: "POST",
          body: JSON.stringify({
            planId,
            method: state.subPayMethod === "card" ? "card" : "sbp",
            returnPath: "/teacher"
          })
        });
        if (res && res.provider === "tbank" && (res.sbpPayload || res.sbpQrDataUri) && res.orderId) {
          const plObj = res.plan || {};
          state.subQr = {
            orderId: res.orderId,
            planId,
            planName: plObj.name || planId,
            priceFormatted: plObj.priceFormatted || `${plObj.priceRub || ""} ₽`,
            sbpPayload: res.sbpPayload || "",
            sbpQrDataUri: res.sbpQrDataUri || "",
            paymentUrl: res.paymentUrl || "",
            confirmationUrl: res.confirmationUrl || "",
            sandbox: Boolean(res.sandbox),
            localMock: Boolean(res.localMock),
            status: "pending",
            checking: false,
            error: ""
          };
          renderApp();
          startSubQrPoll(res.orderId);
          return;
        }
        if (res && res.confirmationUrl) {
          if (root.location && typeof root.location.assign === "function") {
            root.location.assign(res.confirmationUrl);
          } else {
            notify("Откройте ссылку оплаты в новом окне.");
          }
          return;
        }
        if (!res || !res.activated) {
          state.subError = "Оплата через платёжный шлюз не была подтверждена. Тариф не активирован.";
          notify(state.subError);
          return;
        }
        if (res && res.subscription) {
          state.subscription = res.subscription;
          checkSubscriptionExpiryNotice(state.subscription);
        }
        if (res && Array.isArray(res.plans)) state.subscriptionPlans = res.plans;
        if (res && Array.isArray(res.availableModels)) {
          state.data = state.data || {};
          const nextCfg = Object.assign({}, state.data.config || {}, { availableModels: res.availableModels });
          if (res.defaultModelId !== undefined) nextCfg.defaultModelId = res.defaultModelId;
          if (res.modelsCatalogManaged === true) nextCfg.modelsCatalogManaged = true;
          state.data.config = nextCfg;
        }
        state.subModalOpen = false;
        if (planId === "free") {
          const fb = typeof reconcileSelectedModel === "function"
            ? reconcileSelectedModel({ notifyOnFallback: false })
            : null;
          const freeLbl = fb && fb.next && typeof formatModelLabel === "function" ? formatModelLabel(fb.next) : "";
          notify(freeLbl ? `Включён бесплатный тариф (${freeLbl}).` : "Включён бесплатный тариф.");
        } else {
          const pName = (res && res.subscription && res.subscription.planName) || planId;
          const expStr = typeof formatSubExpiresDate === "function" ? formatSubExpiresDate(res && res.subscription && res.subscription.expiresAt) : "";
          notify(`Подписка «${pName}» активна${expStr ? ` до ${expStr}` : ""} ✓ Модели разблокированы.`);
        }
        await refreshState();
      } catch (err) {
        const rawMsg = (err && err.message) || "Не удалось оформить подписку.";
        const payDown = Boolean(
          (err && (err.status === 503 || err.status === 502)) ||
          /payments_not_configured|недоступн|не подключ/i.test(rawMsg)
        );
        if (payDown) {
          state.subPaymentsUnavailable = true;
        }
        const msg = (payDown && !rawMsg.includes("@willagex"))
          ? `${rawMsg} Напишите в Telegram @willagex — подключим подписку вручную.`
          : rawMsg;
        state.subError = msg;
        notify(msg);
      } finally {
        state.subBusyPlanId = "";
        renderApp();
      }
    };
    ACTIONS["ta-thinking-pick"] = (el) => {
      const list = typeof getAvailableModels === "function" ? getAvailableModels() : AI_MODELS;
      const targetId = String((el && el.dataset && el.dataset.model) || state.effortFlyoutModelId || state.selectedModel || "").trim();
      const curModel = list.find((m) => m && m.id === targetId && !m.locked)
        || list.find((m) => m && m.id === state.selectedModel && !m.locked)
        || list[0]
        || AI_MODELS[0];
      if (curModel && curModel.id) {
        state.selectedModel = curModel.id;
        if (typeof saveStoredModel === "function") saveStoredModel(curModel.id);
      }
      const allowed = TA.getModelThinkingLevels(curModel);
      const lvl = el.dataset.level || "Medium";
      if ((allowed.length ? allowed : THINKING_LEVELS).includes(lvl)) {
        state.thinkingEffort = lvl;
        if (curModel && curModel.id) {
          state.modelEfforts = Object.assign({}, state.modelEfforts || {}, { [curModel.id]: lvl });
          if (typeof saveModelEfforts === "function") saveModelEfforts(state.modelEfforts);
        }
      }
      if (typeof TA.clearEffortFlyoutTimers === "function") TA.clearEffortFlyoutTimers();
      state.modelMenuOpen = false;
      state.modelJustOpened = false;
      state.modelSubmenu = "";
      state.modelSlideDir = "";
      state.effortFlyoutModelId = "";
      state.effortFlyoutPinned = false;
      renderApp();
    };
    ACTIONS["ta-model-back"] = () => {
      if (typeof TA.clearEffortFlyoutTimers === "function") TA.clearEffortFlyoutTimers();
      state.modelMenuOpen = true;
      state.modelJustOpened = false;
      state.modelSubmenu = "";
      state.modelSlideDir = "back";
      state.effortFlyoutModelId = "";
      state.effortFlyoutPinned = false;
      renderApp();
    };
    ACTIONS["ta-usage-toggle"] = () => {
      if (typeof TA.clearEffortFlyoutTimers === "function") TA.clearEffortFlyoutTimers();
      state.modelMenuOpen = true;
      state.modelJustOpened = false;
      state.modelSubmenu = "usage";
      state.modelSlideDir = "forward";
      state.effortFlyoutModelId = "";
      state.effortFlyoutPinned = false;
      renderApp();
      TA.fetchUsageSnapshot();
    };
    ACTIONS["ta-dsh-compact"] = async () => {
      const isWork = state.mainMode === "work";
      const mode = isWork ? "work" : "chat";
      const sid = isWork ? state.activeWorkSessionId : state.activeChatSessionId;
      const busyNow = typeof TA.isSessionBusy === "function" ? TA.isSessionBusy(mode, sid) : Boolean(state.busy);
      if (!sid || busyNow) return;
      if (typeof fetch !== "function") {
        notify("Контекст диалога сжат.");
        return;
      }
      const turns = typeof TA.ensureActiveTurns === "function" ? TA.ensureActiveTurns() : (state.activeTurns = state.activeTurns || {});
      const cKey = `${mode}:${sid}`;
      const cTurn = { key: cKey, mode, sessionId: sid, streamMsg: null, compacting: true };
      turns[cKey] = cTurn;
      if (typeof TA.syncLegacyBusyMirror === "function") TA.syncLegacyBusyMirror();
      renderApp();
      try {
        const endpoint = isWork
          ? `/api/teacher-agent/work-sessions/${encodeURIComponent(sid)}/compact`
          : `/api/teacher-agent/chat-sessions/${encodeURIComponent(sid)}/compact`;
        const res = await apiCall(endpoint, { method: "POST" });
        notify((res && (res.message || res.error)) || "Сжатие контекста выполнено.");
        await TA.fetchUsageSnapshot();
      } catch (err) {
        notify((err && err.message) || "Не удалось сжать контекст диалога");
      } finally {
        if (turns[cKey] === cTurn) delete turns[cKey];
        if (typeof TA.syncLegacyBusyMirror === "function") TA.syncLegacyBusyMirror();
        renderApp();
      }
    };
    ACTIONS["ta-voice-toggle"] = () => TA.startVoiceCapture();
    ACTIONS["ta-voice-cancel"] = () => {
      TA.stopVoiceRecording(true);
    };
    ACTIONS["ta-voice-autospeak-toggle"] = () => {
      state.voiceAutoSpeak = !state.voiceAutoSpeak;
      if (!state.voiceAutoSpeak) TA.stopSaluteSpeech();
      renderApp();
    };
    ACTIONS["ta-user-copy"] = async (el) => {
      const idx = Number(el && el.dataset && el.dataset.msgIdx);
      const list = getActiveMessages();
      const m = Number.isInteger(idx) ? list[idx] : null;
      if (!m || !m.content) return;
      await TA.copyTextToClipboard(m.content);
      const msgKey = String(m.id || `u-${idx}`);
      state.copiedMsgKey = msgKey;
      renderApp();
      notify("Скопировано");
      if (_copiedResetTimer) clearTimeout(_copiedResetTimer);
      if (typeof setTimeout === "function") {
        _copiedResetTimer = setTimeout(() => {
          if (state.copiedMsgKey === msgKey) {
            state.copiedMsgKey = "";
            renderApp();
          }
        }, 1400);
      }
    };
    ACTIONS["ta-ai-copy"] = async (el) => {
      const idx = Number(el && el.dataset && el.dataset.msgIdx);
      const list = getActiveMessages();
      const m = Number.isInteger(idx) ? list[idx] : null;
      const txt = m ? TA.formatAssistantMsgExportText(m) : "";
      if (!txt) return;
      await TA.copyTextToClipboard(txt);
      const msgKey = `a:${String(m.id || m.traceId || `idx-${idx}`)}`;
      state.copiedMsgKey = msgKey;
      renderApp();
      notify("Скопировано");
      if (_copiedResetTimer) clearTimeout(_copiedResetTimer);
      if (typeof setTimeout === "function") {
        _copiedResetTimer = setTimeout(() => {
          if (state.copiedMsgKey === msgKey) {
            state.copiedMsgKey = "";
            renderApp();
          }
        }, 1400);
      }
    };
    ACTIONS["ta-user-undo"] = async (el) => {
      if (currentSessionBusy()) return;
      const idx = Number(el && el.dataset && el.dataset.msgIdx);
      const list = getActiveMessages();
      const m = Number.isInteger(idx) ? list[idx] : null;
      if (!m || m.role !== "user") return;
      const isWork = activeSessionMode() === "work";
      const sid = isWork ? state.activeWorkSessionId : state.activeChatSessionId;
      let restored = String(m.content || "");
      if (sid && typeof fetch === "function") {
        try {
          const base = isWork ? "/api/teacher-agent/work-sessions" : "/api/teacher-agent/chat-sessions";
          const res = await apiCall(`${base}/${encodeURIComponent(sid)}/rewind`, {
            method: "POST",
            body: JSON.stringify({
              messageId: m.id || null,
              messageIndex: idx
            })
          });
          if (res && res.ok) {
            const mapped = Array.isArray(res.messages) ? res.messages.map(mapServerMsgToUi) : list.slice(0, idx);
            if (isWork) {
              state.workMessages = mapped;
              state.messages = state.workMessages;
              state.workNewBlank = mapped.length === 0;
            } else {
              state.chatMessages = mapped;
              state.messages = state.chatMessages;
              state.chatNewBlank = mapped.length === 0;
            }
            if (typeof res.restoredContent === "string" && res.restoredContent) {
              restored = res.restoredContent;
            }
            await refreshState();
          }
        } catch (e) {
          notify(e.message);
          return;
        }
      } else {
        const sliced = list.slice(0, idx);
        if (isWork) {
          state.workMessages = sliced;
          state.messages = state.workMessages;
          state.workNewBlank = sliced.length === 0;
        } else {
          state.chatMessages = sliced;
          state.messages = state.chatMessages;
          state.chatNewBlank = sliced.length === 0;
        }
      }
      state.chatInput = restored;
      if (isWork) state.workDraftInput = restored;
      else state.chatDraftInput = restored;
      state.pendingChatScroll = "bottom";
      renderApp();
      if (typeof setTimeout === "function") {
        setTimeout(() => {
          try {
            const ta = typeof document !== "undefined" && document.getElementById ? document.getElementById("ta-chat-input") : null;
            if (ta && !ta.disabled && typeof ta.focus === "function") {
              ta.focus({ preventScroll: true });
              if (typeof ta.setSelectionRange === "function") {
                const len = String(ta.value || "").length;
                ta.setSelectionRange(len, len);
              }
            }
          } catch (err) {}
        }, 0);
      }
    };
    ACTIONS["ta-retry-local"] = (el) => { TA.sendChat(el.dataset.q || "", { forceLocal: true, skipUserBubble: true, useLastAttachment: true }); };
    ACTIONS["ta-clear-file"] = (el) => {
      if (el && el.dataset && el.dataset.idx != null && state.pendingFiles.length) {
        const rmIdx = Number(el.dataset.idx);
        if (Number.isInteger(rmIdx) && rmIdx >= 0 && rmIdx < state.pendingFiles.length) {
          state.pendingFiles.splice(rmIdx, 1);
          state.pendingFile = state.pendingFiles.find((a) => a.kind !== "image") || null;
          renderApp();
          return;
        }
      }
      state.pendingFiles = [];
      state.pendingFile = null;
      renderApp();
    };
    ACTIONS["ta-quick-prompt"] = (el) => TA.sendChat(el.dataset.text || "");
    ACTIONS["ta-pick-course"] = (el) => {
      state.selectedCourse = el.dataset.course || "";
      const qTxt = el.dataset.q || "Что сдавать по JOIN?";
      TA.sendChat(qTxt, {
        selectedCourse: state.selectedCourse,
        useLastAttachment: Boolean(state.lastSentAttachment && /провер|домашн|работ|отзыв|практик/i.test(qTxt))
      });
    };
    ACTIONS["ta-select-draft"] = (el) => {
      const found = (state.data.drafts || []).find((d) => d.id === el.dataset.id);
      if (found) syncActiveDraftEdits(found);
      renderApp();
    };
    ACTIONS["ta-lesson-form-toggle"] = () => { state.lessonFormOpen = !state.lessonFormOpen; renderApp(); };
    ACTIONS["ta-lesson-reschedule-open"] = (el) => {
      const id = el.dataset.id || "";
      state.rescheduleLessonId = state.rescheduleLessonId === id ? "" : id;
      state.cancelLessonId = "";
      renderApp();
    };
    ACTIONS["ta-lesson-cancel-open"] = (el) => {
      const id = el.dataset.id || "";
      state.cancelLessonId = state.cancelLessonId === id ? "" : id;
      state.rescheduleLessonId = "";
      renderApp();
    };
    ACTIONS["ta-chat-group-select"] = (el) => { state.chatGroupKey = el.dataset.key || "db::ИС-21"; renderApp(); };
    ACTIONS["ta-check-usage"] = async () => {
      await TA.fetchUsageSnapshot();
    };
    ACTIONS["ta-draft-save"] = async (el) => {
      const id = el.dataset.id;
      const prevSnapshot = (state.activePreview && state.activePreview.draftId === id)
        ? { draftId: id, version: state.activePreview.version, previewToken: state.activePreview.previewToken }
        : state.stalePreview;
      const res = await apiCall(`/api/teacher-agent/drafts/${encodeURIComponent(id)}`, {
        method: "PATCH",
        body: JSON.stringify({
          title: state.draftEdits.title,
          groupName: state.draftEdits.groupName,
          deadline: state.draftEdits.deadline || null,
          clearDeadline: !state.draftEdits.deadline,
          contentMd: state.draftEdits.contentMd
        })
      }).catch((e) => { notify((e && e.detail && e.detail.error) || (e && e.message) || "Ошибка"); return null; });
      if (res && res.draft) {
        if (prevSnapshot && prevSnapshot.draftId === id) state.stalePreview = prevSnapshot;
        state.activePreview = null;
        await refreshState();
        notify(`Черновик обновлён (v${res.draft.version}), подтверждение сброшено`);
      }
    };
    ACTIONS["ta-draft-preview"] = async (el) => {
      const id = el.dataset.id;
      try {
        const res = await apiCall(`/api/teacher-agent/drafts/${encodeURIComponent(id)}/preview`, { method: "POST" });
        state.activePreview = res.preview;
        await refreshState();
      } catch (e) { notify((e && e.detail && e.detail.error) || (e && e.message) || "Ошибка"); }
    };
    ACTIONS["ta-draft-cancel"] = async (el) => {
      const id = el.dataset.id;
      if (state.activePreview && state.activePreview.draftId === id) {
        state.stalePreview = { draftId: id, version: state.activePreview.version, previewToken: state.activePreview.previewToken };
      }
      await apiCall(`/api/teacher-agent/drafts/${encodeURIComponent(id)}/cancel`, { method: "POST" }).catch(() => null);
      state.activePreview = null;
      await refreshState();
      notify("Предпросмотр отменён");
    };
    ACTIONS["ta-draft-publish"] = async (el) => {
      if (!state.activePreview) { notify("Сначала откройте предпросмотр"); return; }
      try {
        const res = await apiCall(`/api/teacher-agent/drafts/${encodeURIComponent(el.dataset.id)}/publish`, {
          method: "POST",
          body: JSON.stringify({
            previewToken: state.activePreview.previewToken,
            expectedVersion: state.activePreview.version
          })
        });
        state.stalePreview = null;
        await refreshState();
        notify(res.wasDuplicate ? "Дубликат не создан (уже опубликовано) ✓" : "Опубликовано в курс и чат группы ✓");
      } catch (e) { notify((e && e.detail && e.detail.error) || (e && e.message) || "Ошибка"); }
    };
    ACTIONS["ta-draft-publish-stale"] = async (el) => {
      const id = el.dataset.id;
      if (!state.stalePreview || state.stalePreview.draftId !== id) return;
      try {
        await apiCall(`/api/teacher-agent/drafts/${encodeURIComponent(id)}/publish`, {
          method: "POST",
          body: JSON.stringify({
            previewToken: state.stalePreview.previewToken,
            expectedVersion: state.stalePreview.version
          })
        });
        await refreshState();
      } catch (e) {
        notify((e && e.detail && e.detail.error) || (e && e.message) || "Прежнее подтверждение отклонено");
      }
    };
    ACTIONS["ta-open-lesson"] = (el) => {
      const ctx = getCtx();
      const l = (state.data.schedule || []).find((x) => x.id === el.dataset.id);
      if (typeof ctx.go === "function") ctx.go("teacher-agent");
      switchMainMode("work");
      if (l) {
        state.selectedCourse = l.courseTitle;
        const promptTxt = `Подготовь план и задание по ${l.topic} для ${l.groupName}`;
        state.chatInput = promptTxt;
        state.workDraftInput = promptTxt;
      }
      renderApp();
    };
    ACTIONS["ta-open-schedule"] = (el) => {
      const ctx = getCtx();
      state.mainMode = "work";
      state.rightTab = "schedule";
      state.workToolOpen = "schedule";
      if (el && el.dataset && el.dataset.rescheduleId) {
        state.rescheduleLessonId = el.dataset.rescheduleId;
        state.cancelLessonId = "";
      }
      if (typeof ctx.go === "function") ctx.go("teacher-agent");
      renderApp();
    };
    ACTIONS["ta-trace-toggle"] = (el) => {
      const key = String((el && el.dataset && el.dataset.traceKey) || "");
      if (!key) return;
      state.traceOpenMap = state.traceOpenMap || {};
      const cur = (key in state.traceOpenMap) ? Boolean(state.traceOpenMap[key]) : (key === "stream");
      state.traceOpenMap[key] = !cur;
      if (key === "stream" && currentActiveStreamMsg()) TA.patchStreamBubbleDom(false, true);
      else renderApp();
    };
    ACTIONS["ta-trace-diff-toggle"] = (el) => {
      const dk = String((el && el.dataset && el.dataset.diffKey) || "");
      if (!dk) return;
      state.traceDiffOpenMap = state.traceDiffOpenMap || {};
      const isStreamDiff = dk.startsWith("stream:");
      const cur = (dk in state.traceDiffOpenMap) ? Boolean(state.traceDiffOpenMap[dk]) : isStreamDiff;
      state.traceDiffOpenMap[dk] = !cur;
      if (isStreamDiff && currentActiveStreamMsg()) TA.patchStreamBubbleDom(false, true);
      else renderApp();
    };
    ACTIONS["ta-stop-gen"] = () => TA.abortGenerationForStop();
    ACTIONS["ta-approval-decide"] = async (el) => {
      const aid = String((el && el.dataset && el.dataset.id) || "").trim();
      const decision = String((el && el.dataset && el.dataset.decision) || "").trim();
      if (!aid || !decision || typeof fetch !== "function") return;
      const targetStream = currentActiveStreamMsg();
      state.approvalBusyIds = state.approvalBusyIds || {};
      state.approvalBusyIds[aid] = decision;
      if (currentActiveStreamMsg()) TA.patchStreamBubbleDom(false, true);
      try {
        const res = await apiCall(`/api/teacher-agent/dsh-worker/approvals/${encodeURIComponent(aid)}/resolve`, {
          method: "POST",
          body: JSON.stringify({ decision })
        });
        delete state.approvalBusyIds[aid];
        const ap = res && res.approval ? res.approval : null;
        if (ap && targetStream && Array.isArray(targetStream.approvals)) {
          const idx = targetStream.approvals.findIndex((x) => x && x.approvalId === aid);
          if (idx >= 0) targetStream.approvals[idx] = ap;
          targetStream.statusLabel = ap.status === "allowed-once" ? "Выполняю команду…" : "Команда отклонена…";
        }
        if (currentActiveStreamMsg()) TA.patchStreamBubbleDom(false, true);
        else renderApp();
      } catch (err) {
        delete state.approvalBusyIds[aid];
        notify((err && err.message) || "Не удалось отправить подтверждение.");
        if (currentActiveStreamMsg()) TA.patchStreamBubbleDom(false, true);
        else renderApp();
      }
    };
    ACTIONS["ta-work-tool-toggle"] = (el) => {
      const tid = String((el && el.dataset && el.dataset.tool) || "").trim();
      if (!tid || !["codeMode", "subagent", "subagentFork", "agentTeam", "workflow", "skills", "web", "askUser", "mcpResources"].includes(tid)) return;
      state.workTools = (state.workTools && typeof state.workTools === "object")
        ? state.workTools
        : { codeMode: true, subagent: true, subagentFork: true, agentTeam: true, workflow: true, skills: true, web: true, askUser: true, mcpResources: true };
      state.workTools[tid] = state.workTools[tid] === false;
      renderApp();
    };
    ACTIONS["ta-question-pick"] = (el) => {
      const qid = String((el && el.dataset && el.dataset.qid) || "").trim();
      const itemId = String((el && el.dataset && el.dataset.itemId) || "").trim();
      const label = String((el && el.dataset && el.dataset.label) || "").trim();
      const multi = String((el && el.dataset && el.dataset.multi) || "") === "1";
      if (!qid || !itemId || !label) return;
      state.questionDrafts = state.questionDrafts || {};
      state.questionDrafts[qid] = state.questionDrafts[qid] || {};
      const entry = state.questionDrafts[qid][itemId] || { selected: [], custom: "" };
      const sel = Array.isArray(entry.selected) ? entry.selected.slice() : [];
      const pos = sel.indexOf(label);
      if (multi) {
        if (pos >= 0) sel.splice(pos, 1);
        else sel.push(label);
      } else {
        sel.length = 0;
        if (pos < 0) sel.push(label);
      }
      entry.selected = sel;
      state.questionDrafts[qid][itemId] = entry;
      if (currentActiveStreamMsg()) TA.patchStreamBubbleDom(false, true);
      else renderApp();
    };
    ACTIONS["ta-question-submit"] = async (el) => {
      const qid = String((el && el.dataset && el.dataset.qid) || "").trim();
      if (!qid || typeof fetch !== "function") return;
      const targetStream = currentActiveStreamMsg();
      const qb = targetStream && Array.isArray(targetStream.questions)
        ? targetStream.questions.find((x) => x && x.questionId === qid)
        : null;
      const items = (qb && Array.isArray(qb.questions)) ? qb.questions : [];
      const draftBatch = (state.questionDrafts && state.questionDrafts[qid]) || {};
      const answers = items.map((it, idx) => {
        const oid = String(it.id || `q-${idx + 1}`);
        const d = draftBatch[oid] || { selected: [], custom: "" };
        const obj = { id: oid, selected: Array.isArray(d.selected) ? d.selected : [] };
        const cTxt = String(d.custom || "").trim();
        if (cTxt) obj.custom = cTxt;
        return obj;
      });
      state.questionBusyIds = state.questionBusyIds || {};
      state.questionBusyIds[qid] = true;
      if (currentActiveStreamMsg()) TA.patchStreamBubbleDom(false, true);
      try {
        const res = await apiCall(`/api/teacher-agent/dsh-worker/questions/${encodeURIComponent(qid)}/answer`, {
          method: "POST",
          body: JSON.stringify({ answers, cancelled: false })
        });
        delete state.questionBusyIds[qid];
        if (state.questionDrafts) delete state.questionDrafts[qid];
        const upd = res && res.question ? res.question : null;
        if (upd && targetStream && Array.isArray(targetStream.questions)) {
          const i = targetStream.questions.findIndex((x) => x && x.questionId === qid);
          if (i >= 0) targetStream.questions[i] = upd;
          targetStream.statusLabel = "Продолжаю с учётом ответа…";
        }
        if (currentActiveStreamMsg()) TA.patchStreamBubbleDom(false, true);
        else renderApp();
      } catch (err) {
        delete state.questionBusyIds[qid];
        notify((err && err.message) || "Не удалось отправить ответ.");
        if (currentActiveStreamMsg()) TA.patchStreamBubbleDom(false, true);
        else renderApp();
      }
    };
    ACTIONS["ta-question-cancel"] = async (el) => {
      const qid = String((el && el.dataset && el.dataset.qid) || "").trim();
      if (!qid || typeof fetch !== "function") return;
      const targetStream = currentActiveStreamMsg();
      state.questionBusyIds = state.questionBusyIds || {};
      state.questionBusyIds[qid] = true;
      if (currentActiveStreamMsg()) TA.patchStreamBubbleDom(false, true);
      try {
        const res = await apiCall(`/api/teacher-agent/dsh-worker/questions/${encodeURIComponent(qid)}/answer`, {
          method: "POST",
          body: JSON.stringify({ answers: [], cancelled: true })
        });
        delete state.questionBusyIds[qid];
        if (state.questionDrafts) delete state.questionDrafts[qid];
        const upd = res && res.question ? res.question : null;
        if (upd && targetStream && Array.isArray(targetStream.questions)) {
          const i = targetStream.questions.findIndex((x) => x && x.questionId === qid);
          if (i >= 0) targetStream.questions[i] = upd;
          targetStream.statusLabel = "Уточнение пропущено…";
        }
        if (currentActiveStreamMsg()) TA.patchStreamBubbleDom(false, true);
        else renderApp();
      } catch (err) {
        delete state.questionBusyIds[qid];
        notify((err && err.message) || "Не удалось пропустить вопрос.");
        if (currentActiveStreamMsg()) TA.patchStreamBubbleDom(false, true);
        else renderApp();
      }
    };
    ACTIONS["ta-queue-toggle"] = () => {
      state.queueCollapsed = !state.queueCollapsed;
      renderApp();
    };
    ACTIONS["ta-queue-remove"] = (el) => {
      const qid = String((el && el.dataset && el.dataset.qid) || "");
      if (!qid) return;
      const qArr = TA.getSessionQueue(TA.activeQueueKey(), false);
      const idx = qArr.findIndex((it) => it && it.id === qid);
      if (idx >= 0) qArr.splice(idx, 1);
      renderApp();
    };
    ACTIONS["ta-queue-edit"] = (el) => {
      const qid = String((el && el.dataset && el.dataset.qid) || "");
      if (!qid) return;
      const qArr = TA.getSessionQueue(TA.activeQueueKey(), false);
      const idx = qArr.findIndex((it) => it && it.id === qid);
      if (idx < 0) return;
      const item = qArr.splice(idx, 1)[0];
      if (item && item.text) {
        const cur = String(state.chatInput || "");
        state.chatInput = cur.trim() ? `${item.text}\n${cur}` : item.text;
        if (state.mainMode === "work") state.workDraftInput = state.chatInput;
        else state.chatDraftInput = state.chatInput;
      }
      if (item && Array.isArray(item.attachments) && item.attachments.length) {
        const merged = (state.pendingFiles || []).concat(item.attachments).slice(0, 6);
        state.pendingFiles = merged;
        state.pendingFile = merged[0] || null;
      }
      renderApp();
      if (typeof requestAnimationFrame === "function" && typeof document !== "undefined" && typeof document.getElementById === "function") {
        requestAnimationFrame(() => {
          const ta = document.getElementById("ta-chat-input");
          if (ta && typeof ta.focus === "function") {
            ta.focus();
            if (typeof ta.setSelectionRange === "function") {
              const len = String(state.chatInput || "").length;
              ta.setSelectionRange(len, len);
            }
          }
          TA.syncChatInputHeight();
        });
      }
    };
    ACTIONS["ta-queue-send-now"] = (el) => TA.sendQueuedItemNow(el && el.dataset ? el.dataset.qid : "");
    ACTIONS["ta-doc-preview-toggle"] = (el) => {
      const key = String((el && el.dataset && el.dataset.key) || "");
      if (!key) return;
      if (!state.docPreviews || typeof state.docPreviews !== "object") state.docPreviews = {};
      const entry = state.docPreviews[key] || { status: "idle", page: 1, collapsed: false, pages: [] };
      entry.collapsed = !entry.collapsed;
      state.docPreviews[key] = entry;
      renderApp();
    };
    ACTIONS["ta-doc-preview-retry"] = (el) => {
      const key = String((el && el.dataset && el.dataset.key) || "");
      const url = String((el && el.dataset && el.dataset.url) || "");
      if (!key || !url) return;
      TA.ensureDocPreviewLoaded(key, url, true);
      renderApp();
    };
    ACTIONS["ta-doc-page-prev"] = (el) => {
      const key = String((el && el.dataset && el.dataset.key) || "");
      if (TA.stepDocPreviewPage(key, -1)) renderApp();
    };
    ACTIONS["ta-doc-page-next"] = (el) => {
      const key = String((el && el.dataset && el.dataset.key) || "");
      if (TA.stepDocPreviewPage(key, 1)) renderApp();
    };
    ACTIONS["ta-doc-page-pick"] = (el) => {
      const key = String((el && el.dataset && el.dataset.key) || "");
      const page = Number((el && el.dataset && el.dataset.page) || 0);
      const entry = key && state.docPreviews && state.docPreviews[key];
      const pages = (entry && Array.isArray(entry.pages)) ? entry.pages : [];
      if (!entry || !pages.length || page < 1 || page > pages.length) return;
      entry.page = page;
      renderApp();
    };
    ACTIONS["ta-doc-lightbox-open"] = (el) => {
      const key = String((el && el.dataset && el.dataset.key) || "");
      const entry = key && state.docPreviews && state.docPreviews[key];
      if (!entry || !Array.isArray(entry.pages) || !entry.pages.length) return;
      const unitLabel = String((el && el.dataset && el.dataset.unit) || "page");
      const activePage = Math.max(1, Math.min(entry.pages.length, Number(entry.page) || 1));
      const activeMeta = entry.pages[activePage - 1] || null;
      const isPortrait = typeof TA.isDocPagePortrait === "function"
        ? TA.isDocPagePortrait(activeMeta, unitLabel)
        : unitLabel !== "slide";
      state.docLightbox = {
        key,
        title: String((el && el.dataset && el.dataset.title) || "Документ"),
        unitLabel,
        downloadUrl: String((el && el.dataset && el.dataset.dl) || ""),
        filename: String((el && el.dataset && el.dataset.fname) || "document"),
        zoomMode: isPortrait ? "zoom" : "fit",
        zoom: 1
      };
      renderApp();
    };
    ACTIONS["ta-doc-lightbox-close"] = () => {
      if (!state.docLightbox) return;
      state.docLightbox = null;
      renderApp();
    };
    ACTIONS["ta-doc-lightbox-stay"] = () => {};
    ACTIONS["ta-doc-zoom-in"] = () => {
      if (TA.stepDocLightboxZoom && TA.stepDocLightboxZoom(0.25)) renderApp();
    };
    ACTIONS["ta-doc-zoom-out"] = () => {
      if (TA.stepDocLightboxZoom && TA.stepDocLightboxZoom(-0.25)) renderApp();
    };
    ACTIONS["ta-doc-zoom-reset"] = () => {
      if (TA.setDocLightboxZoomMode && TA.setDocLightboxZoomMode("reset")) renderApp();
    };
    ACTIONS["ta-doc-zoom-fit"] = () => {
      if (TA.setDocLightboxZoomMode && TA.setDocLightboxZoomMode("toggle-fit")) renderApp();
    };
    ACTIONS["ta-doc-zoom-toggle"] = () => {
      if (TA.setDocLightboxZoomMode && TA.setDocLightboxZoomMode("toggle-click")) renderApp();
    };
    TA.registerCourseBuilderActions(ACTIONS);
    void _ctx;
  }


  function registerAgentForms(FORMS) {
    FORMS["ta-chat-form"] = () => {
      if (state.listening) {
        TA.stopVoiceRecording(false, { sendAfter: true });
        return;
      }
      TA.sendChat(state.chatInput);
    };
    FORMS["ta-lesson-form"] = async () => {
      if (!state.newLesson.topic.trim()) return;
      await apiCall("/api/teacher-agent/schedule", { method: "POST", body: JSON.stringify(state.newLesson) }).catch((e) => notify(e.message));
      state.lessonFormOpen = false;
      await refreshState();
    };
    FORMS["ta-reschedule-form"] = async (form) => {
      const lid = form && form.dataset ? form.dataset.id : state.rescheduleLessonId;
      const res = await apiCall(`/api/teacher-agent/schedule/${encodeURIComponent(lid)}/reschedule`, {
        method: "POST",
        body: JSON.stringify(state.reschedForm)
      }).catch((e) => { notify(e.message); return null; });
      state.rescheduleLessonId = "";
      await refreshState();
      if (res && res.announcementDraft) {
        syncActiveDraftEdits(res.announcementDraft);
        state.rightTab = "draft";
        notify("Пара перенесена, создан черновик объявления для группы ✓");
        renderApp();
      }
    };
    FORMS["ta-cancel-form"] = async (form) => {
      const lid = form && form.dataset ? form.dataset.id : state.cancelLessonId;
      const res = await apiCall(`/api/teacher-agent/schedule/${encodeURIComponent(lid)}/cancel`, {
        method: "POST",
        body: JSON.stringify(state.cancelForm)
      }).catch((e) => { notify(e.message); return null; });
      state.cancelLessonId = "";
      await refreshState();
      if (res && res.announcementDraft) {
        syncActiveDraftEdits(res.announcementDraft);
        state.rightTab = "draft";
        notify("Пара отменена, создан черновик объявления ✓");
        renderApp();
      }
    };
    FORMS["ta-group-msg-form"] = async (form) => {
      const cid = form && form.dataset ? form.dataset.course : "db";
      const grp = form && form.dataset ? form.dataset.group : "ИС-21";
      if (!state.groupMsgText.trim()) return;
      await apiCall(`/api/teacher-agent/groups/${encodeURIComponent(cid)}/${encodeURIComponent(grp)}/messages`, {
        method: "POST",
        body: JSON.stringify({ body: state.groupMsgText.trim() })
      }).catch((e) => notify(e.message));
      state.groupMsgText = "";
      await refreshState();
    };
    FORMS["ta-chat-rename-form"] = async (form) => {
      const sid = (form && form.dataset && form.dataset.id) || state.renamingChatId;
      const title = String(state.renamingChatTitle || "").trim();
      if (!sid || !title) {
        state.renamingChatId = "";
        state.renamingChatTitle = "";
        renderApp();
        return;
      }
      await apiCall(`/api/teacher-agent/chat-sessions/${encodeURIComponent(sid)}`, {
        method: "PATCH",
        body: JSON.stringify({ title })
      }).catch((e) => notify(e.message));
      state.renamingChatId = "";
      state.renamingChatTitle = "";
      await refreshState();
    };
    FORMS["ta-work-rename-form"] = async (form) => {
      const sid = (form && form.dataset && form.dataset.id) || state.renamingWorkId;
      const title = String(state.renamingWorkTitle || "").trim();
      if (!sid || !title) {
        state.renamingWorkId = "";
        state.renamingWorkTitle = "";
        renderApp();
        return;
      }
      await apiCall(`/api/teacher-agent/work-sessions/${encodeURIComponent(sid)}`, {
        method: "PATCH",
        body: JSON.stringify({ title })
      }).catch((e) => notify(e.message));
      state.renamingWorkId = "";
      state.renamingWorkTitle = "";
      await refreshState();
    };
    FORMS["ta-project-form"] = async (form) => {
      const pf = state.projectForm || {};
      const q = (sel) => (form && typeof form.querySelector === "function" ? form.querySelector(sel) : null);
      const tEl = q("#ta-proj-title-inp");
      const cEl = q("#ta-proj-course-sel");
      const defMode = (TA.isAiWorkspaceMode && TA.isAiWorkspaceMode()) ? "remote" : "courses";
      const rawTitle = (tEl && typeof tEl.value === "string") ? tEl.value : (pf.title || "");
      const srcMode = (pf.sourceMode === "remote" || pf.sourceMode === "computer") ? pf.sourceMode : defMode;
      const rawCourse = srcMode === "courses"
        ? ((cEl && typeof cEl.value === "string") ? cEl.value : (pf.courseId || ""))
        : "";
      const isEdit = Boolean(state.editingProjectId);
      const existingTitles = new Set((state.data.workProjects || []).map((p) => String((p && p.title) || "").trim().toLowerCase()));
      let autoNum = 1;
      while (existingTitles.has(`проект ${autoNum}`)) autoNum++;
      const title = String(rawTitle || "").trim() || `Проект ${autoNum}`;
      const body = {
        title,
        description: isEdit ? String(pf.description || "").trim() : "",
        instructions: isEdit ? String(pf.instructions || "").trim() : "",
        courseId: rawCourse || null,
        clearCourse: isEdit && !rawCourse,
        color: pf.color || "blue",
        sourceMode: srcMode,
        remoteConfig: (srcMode === "remote" && pf.remoteConfig && (pf.remoteConfig.gdrive || pf.remoteConfig.github))
          ? pf.remoteConfig
          : null,
        files: Array.isArray(pf.files)
          ? pf.files.map((f) => ({ name: f.name, content: f.content || "", existing: Boolean(f.existing) }))
          : []
      };
      const url = isEdit
        ? `/api/teacher-agent/work-projects/${encodeURIComponent(state.editingProjectId)}`
        : "/api/teacher-agent/work-projects";
      const res = await apiCall(url, {
        method: isEdit ? "PATCH" : "POST",
        body: JSON.stringify(body)
      }).catch((e) => { notify(e.message); return null; });
      if (res && res.project && res.project.id) {
        state.activeProjectId = res.project.id;
        state.workEnvMode = res.project.sourceMode || srcMode;
        state.projectFormOpen = false;
        state.editingProjectId = "";
        state.projCourseMenuOpen = false;
        state.projCourseSearch = "";
        state.projectForm = TA.defaultProjectFormState(defMode);
        if (!isEdit) {
          state.activeWorkSessionId = "";
          state.workMessages = [];
          state.workNewBlank = true;
          state.messages = state.workMessages;
          state.activeWorkWorkspaceFiles = [];
        }
        await refreshState();
      }
    };
  }


  async function refreshAvailableModels(force) {
    if (typeof fetch !== "function") return null;
    const now = Date.now();
    if (!force && state.modelsLastFetchedAt && (now - state.modelsLastFetchedAt) < 60000) {
      return null;
    }
    try {
      const res = await apiCall("/api/teacher-agent/models");
      if (!res || !res.ok || !Array.isArray(res.availableModels)) {
        return null;
      }
      state.modelsLastFetchedAt = Date.now();
      state.data = state.data || {};
      const nextCfg = Object.assign({}, state.data.config || {}, {
        availableModels: res.availableModels
      });
      if (res.defaultModelId !== undefined) nextCfg.defaultModelId = res.defaultModelId;
      if (res.modelsCatalogManaged === true) nextCfg.modelsCatalogManaged = true;
      state.data.config = nextCfg;
      if (Array.isArray(res.plans) && res.plans.length) {
        state.subscriptionPlans = res.plans;
      }
      if (typeof reconcileSelectedModel === "function") {
        reconcileSelectedModel({ notifyOnFallback: true });
      }
      renderApp();
      return res;
    } catch (e) {
      return null;
    }
  }

  TA.refreshAvailableModels = refreshAvailableModels;
  TA.registerAgentActions = registerAgentActions;
  TA.registerAgentForms = registerAgentForms;
})();
