/* Проводник read-only MCP Resources (vektor://) для ИИ-помощника преподавателя. */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : window;
  const EGE = (root.EGE = root.EGE || {});
  const TA = (EGE._ta = EGE._ta || {});

  const { esc, uiIcon, apiCall, notify, renderApp, syncChatInputHeight } = TA;
  const state = TA.state;

  const DEFAULT_CATEGORIES = [
    { id: "courses", label: "Курсы и материалы" },
    { id: "schedule", label: "Расписание" },
    { id: "work", label: "Черновики и ДЗ" },
    { id: "workspace", label: "Проекты и автоматизация" }
  ];

  function ensureResState() {
    if (typeof state.resModalOpen !== "boolean") state.resModalOpen = false;
    if (typeof state.resLoading !== "boolean") state.resLoading = false;
    if (typeof state.resError !== "string") state.resError = "";
    if (typeof state.resSearch !== "string") state.resSearch = "";
    if (typeof state.resCategory !== "string" || !state.resCategory) state.resCategory = "all";
    if (typeof state.resShowTemplates !== "boolean") state.resShowTemplates = false;
    if (typeof state.resMobileDetail !== "boolean") state.resMobileDetail = false;
    if (typeof state.resRawMode !== "boolean") state.resRawMode = false;
    if (typeof state.resSelectedUri !== "string") state.resSelectedUri = "";
    if (typeof state.resCopiedUri !== "string") state.resCopiedUri = "";
    if (typeof state.resReading !== "boolean") state.resReading = false;
    if (typeof state.resReadError !== "string") state.resReadError = "";
    if (!state.resContentCache || typeof state.resContentCache !== "object") state.resContentCache = {};
    if (!state.mcpResources || typeof state.mcpResources !== "object") {
      state.mcpResources = { resources: [], templates: [], categories: DEFAULT_CATEGORIES };
    }
  }

  ensureResState();

  function svgLayers() {
    return '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14c0 1.66 4.03 3 9 3s9-1.34 9-3V5"/><path d="M3 12c0 1.66 4.03 3 9 3s9-1.34 9-3"/></svg>';
  }

  function svgSearch() {
    return '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';
  }

  function getFilteredResources() {
    ensureResState();
    const list = Array.isArray(state.mcpResources.resources) ? state.mcpResources.resources : [];
    const cat = state.resCategory || "all";
    const q = String(state.resSearch || "").trim().toLowerCase();
    return list.filter((item) => {
      if (!item) return false;
      if (cat !== "all" && item.category !== cat) return false;
      if (!q) return true;
      return (
        String(item.name || "").toLowerCase().includes(q)
        || String(item.uri || "").toLowerCase().includes(q)
        || String(item.description || "").toLowerCase().includes(q)
      );
    });
  }

  async function selectMcpResource(uri, opts) {
    ensureResState();
    const clean = String(uri || "").trim();
    if (!clean) return;
    state.resSelectedUri = clean;
    state.resShowTemplates = false;
    state.resReadError = "";
    if (opts && opts.mobileDetail) state.resMobileDetail = true;

    const cached = state.resContentCache[clean];
    if (cached && !(opts && opts.force)) {
      renderApp();
      return;
    }

    state.resReading = true;
    renderApp();
    try {
      const res = await apiCall(`/api/teacher-agent/mcp/resources/read?uri=${encodeURIComponent(clean)}`);
      if (res && res.ok) {
        state.resContentCache[clean] = {
          uri: res.uri || clean,
          mimeType: res.mimeType || "text/markdown",
          text: String(res.text || ""),
          meta: res.meta || {}
        };
      }
    } catch (err) {
      state.resReadError = (err && err.message) || "Не удалось прочитать ресурс.";
    } finally {
      state.resReading = false;
      renderApp();
    }
  }

  async function refreshMcpResources(silent) {
    ensureResState();
    if (!silent) {
      state.resLoading = true;
      state.resError = "";
      renderApp();
    }
    try {
      const res = await apiCall("/api/teacher-agent/mcp/resources");
      if (res && res.ok) {
        state.mcpResources = {
          resources: Array.isArray(res.resources) ? res.resources : [],
          templates: Array.isArray(res.templates) ? res.templates : [],
          categories: Array.isArray(res.categories) && res.categories.length ? res.categories : DEFAULT_CATEGORIES
        };
        state.resError = "";
        if (state.resSelectedUri && state.resContentCache[state.resSelectedUri]) {
          delete state.resContentCache[state.resSelectedUri];
        }
        const firstUri = state.mcpResources.resources[0] && state.mcpResources.resources[0].uri;
        if (!state.resSelectedUri && firstUri) {
          state.resLoading = false;
          await selectMcpResource(firstUri, { force: true });
          return;
        }
        if (state.resSelectedUri && !state.resShowTemplates) {
          state.resLoading = false;
          await selectMcpResource(state.resSelectedUri, { force: true });
          return;
        }
      }
    } catch (err) {
      state.resError = (err && err.message) || "Не удалось загрузить каталог MCP-ресурсов.";
    } finally {
      state.resLoading = false;
      renderApp();
    }
  }

  function renderResourcesListHTML() {
    const filtered = getFilteredResources();
    if (state.resLoading && !filtered.length) {
      return '<div class="ta-res-empty">Загрузка ресурсов `vektor://`…</div>';
    }
    if (!filtered.length) {
      return '<div class="ta-res-empty">По вашему фильтру ресурсы не найдены.</div>';
    }
    return filtered.map((item) => {
      const isSel = state.resSelectedUri === item.uri && !state.resShowTemplates;
      const mimeTag = String(item.mimeType || "").includes("json") ? "JSON" : "MD";
      return `<button type="button" class="ta-res-item${isSel ? " is-selected" : ""}" data-a="ta-res-pick" data-uri="${esc(item.uri)}">
        <div class="ta-res-item-top">
          <span class="ta-res-item-title">${esc(item.name)}</span>
          <span class="ta-res-mime-pill">${esc(item.badge || mimeTag)}</span>
        </div>
        <span class="ta-res-item-uri">${esc(item.uri)}</span>
        <span class="ta-res-item-desc">${esc(item.description || "")}</span>
      </button>`;
    }).join("");
  }

  function renderReaderPaneHTML() {
    if (state.resShowTemplates) {
      const tpls = Array.isArray(state.mcpResources.templates) ? state.mcpResources.templates : [];
      return `<div class="ta-res-reader-head">
        <div class="ta-res-reader-title-wrap">
          <button type="button" class="ta-res-mobile-back" data-a="ta-res-mobile-back">← К списку ресурсов</button>
          <h3 class="ta-res-reader-title">Параметризованные URI-шаблоны MCP</h3>
          <span class="small muted">Используются агентом через <code>list_mcp_resource_templates</code> и <code>read_mcp_resource</code>.</span>
        </div>
      </div>
      <div class="ta-res-reader-body">
        <div class="ta-res-tpl-grid">
          ${tpls.map((tpl) => {
            const isCopied = state.resCopiedUri === tpl.uriTemplate;
            return `<article class="ta-res-tpl-card">
              <b>${esc(tpl.name)}</b>
              <code class="ta-res-uri-code">${esc(tpl.uriTemplate)}</code>
              <p>${esc(tpl.description || "")}</p>
              <div>
                <button type="button" class="ta-auto-btn" data-a="ta-res-copy-uri" data-uri="${esc(tpl.uriTemplate)}">${isCopied ? "Скопировано" : "Копировать шаблон"}</button>
              </div>
            </article>`;
          }).join("")}
        </div>
      </div>`;
    }

    const selUri = state.resSelectedUri;
    if (!selUri) {
      return '<div class="ta-res-empty">Выберите ресурс слева, чтобы прочитать его актуальное содержимое `vektor://`.</div>';
    }

    const item = (state.mcpResources.resources || []).find((r) => r && r.uri === selUri) || {};
    const doc = state.resContentCache[selUri] || null;
    const isJson = String((doc && doc.mimeType) || item.mimeType || "").includes("json");
    const showRaw = Boolean(state.resRawMode || isJson);
    const isCopied = state.resCopiedUri === selUri;
    const meta = (doc && doc.meta) || {};
    const statLabel = doc
      ? `${meta.lines || 1} стр. · ${(meta.chars || doc.text.length).toLocaleString("ru-RU")} симв.`
      : "";

    let bodyHTML = "";
    if (state.resReading && !doc) {
      bodyHTML = '<div class="ta-res-empty">Читаю ресурс с сервера…</div>';
    } else if (state.resReadError) {
      bodyHTML = `<div class="ta-auto-banner-err">${esc(state.resReadError)}</div>`;
    } else if (doc) {
      if (showRaw || typeof TA.renderAssistantMarkdownHTML !== "function") {
        bodyHTML = `<pre class="ta-res-code">${esc(doc.text)}</pre>`;
      } else {
        bodyHTML = `<div class="ta-res-prose">${TA.renderAssistantMarkdownHTML(doc.text)}</div>`;
      }
    }

    return `<div class="ta-res-reader-head">
      <div class="ta-res-reader-title-wrap">
        <button type="button" class="ta-res-mobile-back" data-a="ta-res-mobile-back">← К списку ресурсов</button>
        <h3 class="ta-res-reader-title">${esc(meta.title || item.name || selUri)}</h3>
        <div class="ta-res-uri-row">
          <code class="ta-res-uri-code">${esc(selUri)}</code>
          ${statLabel ? `<span class="ta-res-stat-pill">${esc(statLabel)}</span>` : ""}
        </div>
      </div>
      <div class="ta-res-reader-acts">
        ${!isJson && doc ? `<button type="button" class="ta-auto-btn" data-a="ta-res-raw-toggle">${state.resRawMode ? "Просмотр" : "Исходник"}</button>` : ""}
        <button type="button" class="ta-auto-btn" data-a="ta-res-copy-uri" data-uri="${esc(selUri)}">${isCopied ? "Скопировано" : "Копировать URI"}</button>
        <button type="button" class="ta-auto-primary-btn" id="ta-res-insert-btn" data-a="ta-res-insert-chat" data-uri="${esc(selUri)}">В чат с агентом</button>
      </div>
    </div>
    <div class="ta-res-reader-body">${bodyHTML}</div>`;
  }

  function renderResTriggerBtnHTML() {
    ensureResState();
    if (state.mainMode !== "work") return "";
    const count = Array.isArray(state.mcpResources.resources) ? state.mcpResources.resources.length : 0;
    const cls = `ta-res-toggle-btn${state.resModalOpen ? " is-open" : ""}`;
    return `<button type="button" class="${cls}" id="ta-res-toggle" data-a="ta-res-open" aria-expanded="${state.resModalOpen}" title="Проводник read-only ресурсов MCP (vektor://)">
      ${svgLayers()}
      <span class="ta-res-toggle-lbl">Ресурсы</span>
      ${count > 0 ? `<span class="ta-res-nav-badge">${count}</span>` : ""}
    </button>`;
  }

  function renderResModalHTML() {
    ensureResState();
    if (state.mainMode !== "work" || !state.resModalOpen) return "";
    const cats = Array.isArray(state.mcpResources.categories) && state.mcpResources.categories.length
      ? state.mcpResources.categories
      : DEFAULT_CATEGORIES;
    const tplsCnt = Array.isArray(state.mcpResources.templates) ? state.mcpResources.templates.length : 0;
    const closeSvg = (typeof uiIcon === "function" && uiIcon("close")) || "✕";
    const refreshSvg = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/></svg>';

    return `<div class="ta-res-backdrop" id="ta-res-backdrop">
      <div class="ta-res-backdrop-scrim" id="ta-res-backdrop-scrim" data-a="ta-res-close" aria-hidden="true"></div>
      <div class="ta-res-modal" id="ta-res-modal" role="dialog" aria-modal="true" aria-labelledby="ta-res-modal-title">
        <div class="ta-res-head">
          <div class="ta-res-head-left">
            <span class="ta-res-head-ico" aria-hidden="true">${svgLayers()}</span>
            <div class="ta-res-head-copy">
              <h2 id="ta-res-modal-title">Ресурсы MCP (vektor://)</h2>
              <p>Read-only каталог курсов, расписаний, черновиков и проектов, доступный ИИ-агенту через mcp-resources.</p>
            </div>
          </div>
          <div class="ta-res-head-acts">
            <button type="button" class="ta-auto-icon-btn" data-a="ta-res-refresh" title="Обновить" aria-label="Обновить каталог ресурсов"${state.resLoading ? " disabled" : ""}>${refreshSvg}</button>
            <button type="button" class="ta-auto-icon-btn" id="ta-res-close-btn" data-a="ta-res-close" title="Закрыть" aria-label="Закрыть проводник">${closeSvg}</button>
          </div>
        </div>
        <div class="ta-res-toolbar">
          <div class="ta-res-search-wrap">
            <span class="ta-res-search-ico">${svgSearch()}</span>
            <input type="search" class="ta-res-search-inp" id="ta-res-search-inp" data-ta-input="resSearch" value="${esc(state.resSearch)}" placeholder="Поиск по URI или названию…">
          </div>
          <div class="ta-res-cats" role="group" aria-label="Категории ресурсов">
            <button type="button" class="ta-res-cat-chip${!state.resShowTemplates && state.resCategory === "all" ? " is-active" : ""}" data-a="ta-res-cat" data-cat="all">Все</button>
            ${cats.map((c) => `<button type="button" class="ta-res-cat-chip${!state.resShowTemplates && state.resCategory === c.id ? " is-active" : ""}" data-a="ta-res-cat" data-cat="${esc(c.id)}">${esc(c.label)}</button>`).join("")}
            <button type="button" class="ta-res-cat-chip${state.resShowTemplates ? " is-active" : ""}" id="ta-res-tpl-btn" data-a="ta-res-templates-toggle">Шаблоны URI${tplsCnt ? ` (${tplsCnt})` : ""}</button>
          </div>
        </div>
        ${state.resError ? `<div class="ta-auto-banner-err" style="margin:10px 20px 0">${esc(state.resError)}</div>` : ""}
        <div class="ta-res-split${(state.resMobileDetail || state.resShowTemplates) ? " is-mobile-detail" : ""}">
          <aside class="ta-res-sidebar" aria-label="Список MCP-ресурсов">
            <div class="ta-res-list-inner" id="ta-res-list-inner">
              ${renderResourcesListHTML()}
            </div>
          </aside>
          <section class="ta-res-reader" aria-label="Содержимое ресурса">
            ${renderReaderPaneHTML()}
          </section>
        </div>
      </div>
    </div>`;
  }

  function handleResInput(key, val) {
    ensureResState();
    if (key !== "resSearch") return false;
    state.resSearch = val;
    const box = typeof document !== "undefined" && document.getElementById("ta-res-list-inner");
    if (box) {
      box.innerHTML = renderResourcesListHTML();
      return true;
    }
    renderApp();
    return true;
  }

  function registerResActions(ACTIONS) {
    ensureResState();
    if (!ACTIONS) return;

    ACTIONS["ta-res-open"] = () => {
      ensureResState();
      if (state.mainMode !== "work") return;
      state.resModalOpen = true;
      state.resMobileDetail = false;
      renderApp();
      refreshMcpResources(false);
    };
    ACTIONS["ta-res-close"] = () => {
      ensureResState();
      state.resModalOpen = false;
      renderApp();
    };
    ACTIONS["ta-res-refresh"] = () => {
      refreshMcpResources(false);
    };
    ACTIONS["ta-res-cat"] = (el) => {
      ensureResState();
      state.resShowTemplates = false;
      state.resMobileDetail = false;
      state.resCategory = (el && el.dataset && el.dataset.cat) || "all";
      renderApp();
    };
    ACTIONS["ta-res-templates-toggle"] = () => {
      ensureResState();
      state.resShowTemplates = !state.resShowTemplates;
      state.resMobileDetail = state.resShowTemplates;
      renderApp();
    };
    ACTIONS["ta-res-pick"] = (el) => {
      const uri = (el && el.dataset && el.dataset.uri) || "";
      if (!uri) return;
      selectMcpResource(uri, { mobileDetail: true });
    };
    ACTIONS["ta-res-raw-toggle"] = () => {
      ensureResState();
      state.resRawMode = !state.resRawMode;
      renderApp();
    };
    ACTIONS["ta-res-mobile-back"] = () => {
      ensureResState();
      state.resMobileDetail = false;
      state.resShowTemplates = false;
      renderApp();
    };
    ACTIONS["ta-res-copy-uri"] = async (el) => {
      const uri = (el && el.dataset && el.dataset.uri) || "";
      if (!uri) return;
      try {
        if (typeof TA.copyTextToClipboard === "function") await TA.copyTextToClipboard(uri);
        else if (typeof navigator !== "undefined" && navigator.clipboard) await navigator.clipboard.writeText(uri);
      } catch (e) { /* игнор */ }
      state.resCopiedUri = uri;
      renderApp();
      setTimeout(() => {
        if (state.resCopiedUri === uri) {
          state.resCopiedUri = "";
          if (state.resModalOpen) renderApp();
        }
      }, 1500);
    };
    ACTIONS["ta-res-insert-chat"] = (el) => {
      const uri = (el && el.dataset && el.dataset.uri) || state.resSelectedUri || "";
      if (!uri) return;
      state.resModalOpen = false;
      state.resMobileDetail = false;
      const snippet = `Прочитай MCP-ресурс \`${uri}\` и кратко разбери ключевое: `;
      state.chatInput = snippet;
      if (state.mainMode === "work") state.workDraftInput = snippet;
      else state.chatDraftInput = snippet;
      renderApp();
      if (typeof document !== "undefined") {
        const ta = document.getElementById("ta-chat-input");
        if (ta) {
          ta.focus();
          if (typeof syncChatInputHeight === "function") syncChatInputHeight(ta);
        }
      }
      if (typeof notify === "function") notify("URI ресурса вставлен в поле запроса");
    };
  }

  function closeResModal() {
    ensureResState();
    if (!state.resModalOpen) return false;
    state.resModalOpen = false;
    renderApp();
    return true;
  }

  TA.refreshMcpResources = refreshMcpResources;
  TA.selectMcpResource = selectMcpResource;
  TA.closeResModal = closeResModal;
  TA.renderResTriggerBtnHTML = renderResourcesBtnSafe;
  TA.renderResModalHTML = renderResModalHTML;
  TA.handleResInput = handleResInput;
  TA.registerResActions = registerResActions;

  function renderResourcesBtnSafe() {
    return renderResTriggerBtnHTML();
  }
})();
