/* Проводник сгенерированных ИИ-артефактов («Мои файлы» · PDF, PPTX, документы · S3 30 дней). */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : window;
  const EGE = (root.EGE = root.EGE || {});
  const TA = (EGE._ta = EGE._ta || {});

  const { esc, ruPlur, uiIcon, apiCall, notify, renderApp, scopeQuery } = TA;
  const state = TA.state;

  function ensureFilesState() {
    if (typeof state.filesModalOpen !== "boolean") state.filesModalOpen = false;
    if (typeof state.filesLoading !== "boolean") state.filesLoading = false;
    if (typeof state.filesLoaded !== "boolean") state.filesLoaded = false;
    if (typeof state.filesError !== "string") state.filesError = "";
    if (typeof state.filesSearch !== "string") state.filesSearch = "";
    if (typeof state.filesKind !== "string" || !state.filesKind) state.filesKind = "all";
    if (!Array.isArray(state.filesItems)) state.filesItems = [];
    if (!state.filesCounts || typeof state.filesCounts !== "object") {
      state.filesCounts = { all: 0, pdf: 0, presentation: 0, file: 0 };
    }
    if (typeof state.filesTotalSizeBytes !== "number") state.filesTotalSizeBytes = 0;
    if (typeof state.filesRetentionDays !== "number" || !state.filesRetentionDays) {
      state.filesRetentionDays = Number((state.data && state.data.artifactsRetentionDays) || 30) || 30;
    }
    if (typeof state.filesStorageDriver !== "string") state.filesStorageDriver = "local";
    if (typeof state.filesDeletingKey !== "string") state.filesDeletingKey = "";
    if (typeof state.filesPreviewBusyKey !== "string") state.filesPreviewBusyKey = "";
  }

  ensureFilesState();

  function _withScopeUrl(rawUrl) {
    const u = String(rawUrl || "").trim();
    if (!u) return "";
    const q = typeof scopeQuery === "function" ? scopeQuery() : "";
    if (!q) return u;
    if (u.includes("?")) {
      const sep = q.startsWith("?") ? q.slice(1) : q;
      return sep ? `${u}&${sep}` : u;
    }
    return `${u}${q}`;
  }

  function svgFolderFiles() {
    return '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/></svg>';
  }

  function svgSearch() {
    return '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';
  }

  function svgEye() {
    return '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7z"/><circle cx="12" cy="12" r="3"/></svg>';
  }

  function svgDownload() {
    return '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>';
  }

  function svgTrash() {
    return '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/></svg>';
  }

  function formatBytesRu(rawBytes) {
    const b = Math.max(0, Number(rawBytes) || 0);
    if (!b) return "";
    if (b < 1024) return `${b} Б`;
    if (b < 1024 * 1024) return `${Math.max(1, Math.round(b / 1024))} КБ`;
    return `${(b / (1024 * 1024)).toFixed(b >= 10 * 1024 * 1024 ? 0 : 1).replace(".", ",")} МБ`;
  }

  function formatShortDate(isoStr, includeYear) {
    if (!isoStr) return "";
    const ms = Date.parse(String(isoStr));
    if (!Number.isFinite(ms)) return "";
    const d = new Date(ms);
    const dd = String(d.getDate()).padStart(2, "0");
    const mm = String(d.getMonth() + 1).padStart(2, "0");
    if (!includeYear) return `${dd}.${mm}`;
    return `${dd}.${mm}.${d.getFullYear()}`;
  }

  function formatDaysLeftRu(days) {
    const n = Math.max(0, Number(days) || 0);
    if (n === 0) return "сегодня";
    return `${n} ${typeof ruPlur === "function" ? ruPlur(n, "день", "дня", "дней") : "дн."}`;
  }

  function extBadgeMeta(item) {
    const ext = String((item && item.ext) || (item && item.kind === "pdf" ? "pdf" : (item && item.kind === "presentation" ? "pptx" : "file")) || "file").toUpperCase();
    const shortExt = ext.slice(0, 4);
    let cls = "is-doc";
    if (ext === "PDF") cls = "is-pdf";
    else if (ext === "PPTX" || ext === "PPT") cls = "is-pptx";
    else if (ext === "XLSX" || ext === "XLS" || ext === "CSV") cls = "is-xlsx";
    else if (["PNG", "JPG", "JPEG", "WEBP", "GIF", "SVG"].includes(ext)) cls = "is-img";
    return { label: shortExt, cls };
  }

  function getFilteredArtifacts() {
    ensureFilesState();
    const kind = state.filesKind || "all";
    const q = String(state.filesSearch || "").trim().toLowerCase();
    return state.filesItems.filter((item) => {
      if (!item || item.expired) return false;
      if (kind !== "all" && item.kind !== kind) return false;
      if (!q) return true;
      const hay = `${item.title || ""} ${item.subtitle || ""} ${item.filename || ""}`.toLowerCase();
      return hay.includes(q);
    });
  }

  function recomputeLocalCounts() {
    ensureFilesState();
    const active = state.filesItems.filter((it) => it && !it.expired);
    const counts = { all: active.length, pdf: 0, presentation: 0, file: 0 };
    let totalBytes = 0;
    active.forEach((it) => {
      if (it.kind && Object.prototype.hasOwnProperty.call(counts, it.kind)) counts[it.kind] += 1;
      totalBytes += Math.max(0, Number(it.sizeBytes) || 0);
    });
    state.filesCounts = counts;
    state.filesTotalSizeBytes = totalBytes;
    if (state.data && typeof state.data === "object") {
      state.data.artifactsCount = counts.all;
    }
  }

  async function refreshArtifacts(silent) {
    ensureFilesState();
    if (!silent) {
      state.filesLoading = true;
      state.filesError = "";
      renderApp();
    }
    try {
      const res = await apiCall("/api/teacher-agent/artifacts?limit=200");
      if (res && res.ok) {
        state.filesItems = Array.isArray(res.artifacts) ? res.artifacts : [];
        state.filesCounts = (res.counts && typeof res.counts === "object")
          ? Object.assign({ all: 0, pdf: 0, presentation: 0, file: 0 }, res.counts)
          : { all: state.filesItems.length, pdf: 0, presentation: 0, file: 0 };
        state.filesTotalSizeBytes = Number(res.totalSizeBytes || (res.counts && res.counts.totalSizeBytes) || 0) || 0;
        if (res.retentionDays) state.filesRetentionDays = Number(res.retentionDays) || 30;
        if (res.storageDriver) state.filesStorageDriver = String(res.storageDriver);
        state.filesLoaded = true;
        state.filesError = "";
        if (state.data && typeof state.data === "object") {
          state.data.artifactsCount = Number(state.filesCounts.all || 0);
          state.data.artifactsRetentionDays = state.filesRetentionDays;
        }
      }
    } catch (err) {
      state.filesError = (err && err.message) || "Не удалось загрузить список файлов.";
    } finally {
      state.filesLoading = false;
      renderApp();
    }
  }

  function renderFilesListHTML() {
    ensureFilesState();
    if (state.filesLoading && !state.filesItems.length) {
      return '<div class="ta-files-empty">Загрузка сохранённых документов из хранилища…</div>';
    }
    const items = getFilteredArtifacts();
    if (!items.length) {
      const hasFilter = Boolean(String(state.filesSearch || "").trim() || state.filesKind !== "all");
      return `<div class="ta-files-empty">
        <b>${hasFilter ? "Ничего не найдено по фильтру" : "Сохранённых ИИ-файлов пока нет"}</b>
        <span>${hasFilter
          ? "Попробуйте очистить поиск или выбрать другой формат."
          : `PDF-конспекты, презентации PPTX и документы от ИИ автоматически сохраняются сюда на ${state.filesRetentionDays} дней.`}</span>
      </div>`;
    }

    return `<div class="ta-files-list">${items.map((item) => {
      const key = `${item.kind}:${item.id}`;
      const badge = extBadgeMeta(item);
      const sizeStr = formatBytesRu(item.sizeBytes);
      const unitStr = item.kind === "pdf" && item.pageCount
        ? `${item.pageCount} стр.`
        : (item.kind === "presentation" && item.slideCount ? `${item.slideCount} сл.` : "");
      const createdStr = formatShortDate(item.createdAt, false);
      const expDateStr = formatShortDate(item.expiresAt, false);
      const daysLeft = item.daysLeft != null ? Number(item.daysLeft) : null;
      const isExpiringSoon = daysLeft !== null && daysLeft <= 3;
      const dlHref = _withScopeUrl(item.downloadUrl || "");
      const isDeleting = state.filesDeletingKey === key;
      const isPrevBusy = state.filesPreviewBusyKey === key;
      const canPreview = Boolean(item.previewManifestUrl || item.previewable);

      const metaParts = [sizeStr, unitStr, createdStr ? `от ${createdStr}` : ""].filter(Boolean);

      return `<article class="ta-files-row" data-artifact-key="${esc(key)}">
        <div class="ta-files-row-main">
          <span class="ta-files-ext ${badge.cls}">${esc(badge.label)}</span>
          <div class="ta-files-copy">
            <div class="ta-files-title-line">
              <b class="ta-files-title" title="${esc(item.title || item.filename)}">${esc(item.title || item.filename)}</b>
              ${expDateStr ? `<span class="ta-files-ttl-pill${isExpiringSoon ? " is-expiring" : ""}" title="Автоудаление из хранилища ${esc(expDateStr)}">До ${esc(expDateStr)}${daysLeft !== null ? ` · ${esc(formatDaysLeftRu(daysLeft))}` : ""}</span>` : ""}
            </div>
            <div class="ta-files-sub-line">
              <span class="ta-files-fname" title="${esc(item.filename)}">${esc(item.filename)}</span>
              ${item.subtitle ? `<span class="ta-files-sep">·</span><span class="ta-files-sub">${esc(item.subtitle)}</span>` : ""}
              ${metaParts.length ? `<span class="ta-files-sep">·</span><span class="ta-files-meta">${esc(metaParts.join(" · "))}</span>` : ""}
            </div>
          </div>
        </div>
        <div class="ta-files-acts">
          ${canPreview ? `<button type="button" class="ta-files-btn" data-a="ta-files-preview" data-kind="${esc(item.kind)}" data-id="${esc(item.id)}"${isPrevBusy ? " disabled" : ""}>${svgEye()}<span>${isPrevBusy ? "Открываю…" : "Просмотр"}</span></button>` : ""}
          ${dlHref ? `<a class="ta-files-btn is-primary" href="${esc(dlHref)}" download="${esc(item.filename || "document")}">${svgDownload()}<span>Скачать</span></a>` : ""}
          <button type="button" class="ta-files-icon-del" data-a="ta-files-delete" data-kind="${esc(item.kind)}" data-id="${esc(item.id)}" title="Удалить файл" aria-label="Удалить файл ${esc(item.filename || "")}"${isDeleting ? " disabled" : ""}>${svgTrash()}</button>
        </div>
      </article>`;
    }).join("")}</div>`;
  }

  function renderFilesTriggerBtnHTML() {
    ensureFilesState();
    const count = state.filesLoaded
      ? Number((state.filesCounts && state.filesCounts.all) || 0)
      : Number((state.data && state.data.artifactsCount) || 0);
    const cls = `ta-files-toggle-btn${state.filesModalOpen ? " is-open" : ""}`;
    return `<button type="button" class="${cls}" id="ta-files-toggle" data-a="ta-files-open" aria-expanded="${Boolean(state.filesModalOpen)}" title="Мои файлы от ИИ (PDF, презентации, документы · хранение ${state.filesRetentionDays} дней)">
      ${svgFolderFiles()}
      <span class="ta-files-toggle-lbl">Файлы</span>
      ${count > 0 ? `<span class="ta-files-nav-badge">${count}</span>` : ""}
    </button>`;
  }

  function renderFilesModalHTML() {
    ensureFilesState();
    if (!state.filesModalOpen) return "";
    const counts = state.filesCounts || { all: 0, pdf: 0, presentation: 0, file: 0 };
    const closeSvg = (typeof uiIcon === "function" && uiIcon("close")) || "✕";
    const refreshSvg = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/></svg>';
    const storageHint = state.filesStorageDriver === "s3" ? "в S3" : "в хранилище";
    const totalSizeStr = formatBytesRu(state.filesTotalSizeBytes);

    const tabs = [
      { id: "all", label: "Все", cnt: counts.all || 0 },
      { id: "pdf", label: "PDF", cnt: counts.pdf || 0 },
      { id: "presentation", label: "Презентации", cnt: counts.presentation || 0 },
      { id: "file", label: "Документы", cnt: counts.file || 0 }
    ];

    return `<div class="ta-files-backdrop" id="ta-files-backdrop">
      <div class="ta-files-backdrop-scrim" id="ta-files-backdrop-scrim" data-a="ta-files-close" aria-hidden="true"></div>
      <div class="ta-files-modal" id="ta-files-modal" role="dialog" aria-modal="true" aria-labelledby="ta-files-modal-title">
        <div class="ta-files-head">
          <div class="ta-files-head-left">
            <span class="ta-files-head-ico" aria-hidden="true">${svgFolderFiles()}</span>
            <div class="ta-files-head-copy">
              <h2 id="ta-files-modal-title">Мои файлы</h2>
              <p>PDF, презентации и документы от ИИ · хранятся ${esc(storageHint)} ${state.filesRetentionDays} дней</p>
            </div>
          </div>
          <div class="ta-files-head-acts">
            <button type="button" class="ta-auto-icon-btn" data-a="ta-files-refresh" title="Обновить список" aria-label="Обновить список файлов"${state.filesLoading ? " disabled" : ""}>${refreshSvg}</button>
            <button type="button" class="ta-auto-icon-btn" id="ta-files-close-btn" data-a="ta-files-close" title="Закрыть" aria-label="Закрыть Мои файлы">${closeSvg}</button>
          </div>
        </div>
        <div class="ta-files-toolbar">
          <div class="ta-files-search-wrap">
            <span class="ta-files-search-ico">${svgSearch()}</span>
            <input type="search" class="ta-files-search-inp" id="ta-files-search-inp" data-ta-input="filesSearch" value="${esc(state.filesSearch)}" placeholder="Поиск по названию или файлу…">
          </div>
          <div class="ta-files-cats" role="group" aria-label="Фильтр по типу файлов">
            ${tabs.map((t) => `<button type="button" class="ta-files-cat-chip${state.filesKind === t.id ? " is-active" : ""}" data-a="ta-files-kind" data-kind="${esc(t.id)}"><span>${esc(t.label)}</span><span class="ta-files-chip-cnt">${Number(t.cnt) || 0}</span></button>`).join("")}
          </div>
        </div>
        ${state.filesError ? `<div class="ta-auto-banner-err" style="margin:10px 20px 0">${esc(state.filesError)}</div>` : ""}
        <div class="ta-files-scroll" id="ta-files-list-inner">
          ${renderFilesListHTML()}
        </div>
        <div class="ta-files-foot">
          <span class="ta-files-foot-stats">${Number(counts.all) || 0} ${typeof ruPlur === "function" ? ruPlur(Number(counts.all) || 0, "файл", "файла", "файлов") : "ф."}${totalSizeStr ? ` · ${esc(totalSizeStr)}` : ""}</span>
          <span class="ta-files-foot-note">Автоудаление через ${state.filesRetentionDays} дней после создания</span>
        </div>
      </div>
    </div>`;
  }

  function handleFilesInput(key, val) {
    ensureFilesState();
    if (key !== "filesSearch") return false;
    state.filesSearch = String(val || "");
    const box = typeof document !== "undefined" && document.getElementById("ta-files-list-inner");
    if (box) {
      box.innerHTML = renderFilesListHTML();
      return true;
    }
    renderApp();
    return true;
  }

  function closeFilesModal() {
    ensureFilesState();
    if (!state.filesModalOpen) return false;
    state.filesModalOpen = false;
    renderApp();
    return true;
  }

  function registerFilesActions(ACTIONS) {
    ensureFilesState();
    if (!ACTIONS) return;

    ACTIONS["ta-files-open"] = () => {
      ensureFilesState();
      state.filesModalOpen = true;
      renderApp();
      refreshArtifacts(false);
    };
    ACTIONS["ta-files-close"] = () => {
      closeFilesModal();
    };
    ACTIONS["ta-files-refresh"] = () => {
      refreshArtifacts(false);
    };
    ACTIONS["ta-files-kind"] = (el) => {
      ensureFilesState();
      const k = (el && el.dataset && el.dataset.kind) || "all";
      state.filesKind = ["all", "pdf", "presentation", "file"].includes(k) ? k : "all";
      renderApp();
    };
    ACTIONS["ta-files-preview"] = async (el) => {
      ensureFilesState();
      const kind = String((el && el.dataset && el.dataset.kind) || "");
      const id = String((el && el.dataset && el.dataset.id) || "");
      const item = state.filesItems.find((it) => it && it.kind === kind && it.id === id);
      if (!item) return;

      if (!item.previewManifestUrl) {
        if (item.downloadUrl && root && typeof root.open === "function") {
          const base = String(item.downloadUrl);
          const inlineUrl = _withScopeUrl(base + (base.includes("?") ? "&inline=1" : "?inline=1"));
          root.open(inlineUrl, "_blank", "noopener");
        }
        return;
      }

      const key = `${item.kind}:${item.id}`;
      const unitLabel = item.kind === "presentation" ? "slide" : "page";
      if (!state.docPreviews || typeof state.docPreviews !== "object") state.docPreviews = {};
      const existing = state.docPreviews[key];
      if (existing && existing.status === "ready" && Array.isArray(existing.pages) && existing.pages.length) {
        state.docLightbox = {
          key,
          title: item.title || item.filename || "Документ",
          unitLabel,
          downloadUrl: item.downloadUrl || "",
          filename: item.filename || "document",
          zoomMode: unitLabel === "slide" ? "fit" : "zoom",
          zoom: 1
        };
        renderApp();
        return;
      }

      state.filesPreviewBusyKey = key;
      state.filesError = "";
      renderApp();
      try {
        const res = await apiCall(item.previewManifestUrl, { method: "GET" });
        const pages = (res && Array.isArray(res.pages)) ? res.pages : [];
        if (!pages.length) {
          throw new Error("Страницы документа не найдены.");
        }
        state.docPreviews[key] = {
          status: "ready",
          manifestUrl: item.previewManifestUrl,
          pages,
          totalPages: Number((res && (res.pageCount || res.totalPages)) || pages.length) || pages.length,
          page: 1,
          collapsed: false,
          error: "",
          backend: String((res && res.backend) || "")
        };
        state.docLightbox = {
          key,
          title: item.title || item.filename || "Документ",
          unitLabel,
          downloadUrl: item.downloadUrl || "",
          filename: item.filename || "document",
          zoomMode: unitLabel === "slide" ? "fit" : "zoom",
          zoom: 1
        };
      } catch (err) {
        const msg = (err && err.message) || "Не удалось открыть предпросмотр.";
        state.filesError = msg;
        if (typeof notify === "function") notify(msg, "error");
      } finally {
        state.filesPreviewBusyKey = "";
        renderApp();
      }
    };
    ACTIONS["ta-files-delete"] = async (el) => {
      ensureFilesState();
      const kind = String((el && el.dataset && el.dataset.kind) || "");
      const id = String((el && el.dataset && el.dataset.id) || "");
      if (!kind || !id) return;
      const key = `${kind}:${id}`;
      state.filesDeletingKey = key;
      state.filesError = "";
      renderApp();
      try {
        await apiCall(`/api/teacher-agent/artifacts/${encodeURIComponent(kind)}/${encodeURIComponent(id)}`, {
          method: "DELETE"
        });
        state.filesItems = state.filesItems.filter((it) => !(it && it.kind === kind && it.id === id));
        if (state.docPreviews && state.docPreviews[key]) delete state.docPreviews[key];
        recomputeLocalCounts();
        if (typeof notify === "function") notify("Файл удалён");
      } catch (err) {
        state.filesError = (err && err.message) || "Не удалось удалить файл.";
      } finally {
        state.filesDeletingKey = "";
        renderApp();
      }
    };
  }

  TA.ensureFilesState = ensureFilesState;
  TA.refreshArtifacts = refreshArtifacts;
  TA.renderFilesTriggerBtnHTML = renderFilesTriggerBtnHTML;
  TA.renderFilesModalHTML = renderFilesModalHTML;
  TA.handleFilesInput = handleFilesInput;
  TA.closeFilesModal = closeFilesModal;
  TA.registerFilesActions = registerFilesActions;
})();
