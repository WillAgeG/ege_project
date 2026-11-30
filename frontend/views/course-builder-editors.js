/* Движки редактирования шагов курса: автосохранение, Obsidian Markdown/таблицы, IDE-редактор кода и pointer drag-and-drop. */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : window;
  const EGE = (root.EGE = root.EGE || {});
  const TA = (EGE._ta = EGE._ta || {});

  const {
    esc,
    state,
    MD_COLORS,
    MD_BGS,
    MD_ELIGIBLE_INPUTS,
    getCodeLangObj,
    renderApp,
    notify,
    apiCall
  } = TA;

  let _dragBound = false;
  let _suppressMdEnterUntil = 0;
  let _suppressCodeEnterUntil = 0;
  let _ptrDrag = null;
  let _ptrDragGhost = null;
  let _ptrSettleTimer = null;
  let _justAddedTimer = null;
  let _stepAutoSaveTimer = null;
  let _stepAutoSaveSeq = 0;
  let _stepAutoSavePending = null;
  let _suppressNextClickUntil = 0;
  let _lastMdFieldEl = null;
  let _topicDrag = null;
  let _topicDragGhost = null;
  let _topicSettleTimer = null;
  let _imgResize = null;

  function getViewportScrollY() {
    if (typeof window !== "undefined" && typeof window.scrollY === "number") return window.scrollY;
    if (typeof document !== "undefined" && document.documentElement) return document.documentElement.scrollTop || 0;
    return 0;
  }

  function clearTopicDropIndicators() {
    if (typeof document === "undefined" || typeof document.querySelectorAll !== "function") return;
    document.querySelectorAll(".cb-topic-row-wrap").forEach((el) => {
      el.classList.remove("is-drop-before", "is-drop-after");
    });
    document.querySelectorAll(".crs-mod").forEach((el) => {
      el.classList.remove("is-drop-mod-end");
    });
  }

  function cleanupTopicDragVisuals() {
    if (_topicSettleTimer) {
      clearTimeout(_topicSettleTimer);
      _topicSettleTimer = null;
    }
    if (_topicDragGhost && _topicDragGhost.parentNode) {
      _topicDragGhost.parentNode.removeChild(_topicDragGhost);
    }
    _topicDragGhost = null;
    if (typeof document === "undefined" || typeof document.querySelectorAll !== "function") return;
    document.querySelectorAll(".cb-topic-drag-ghost").forEach((el) => {
      if (el.parentNode) el.parentNode.removeChild(el);
    });
    document.querySelectorAll(".cb-topic-row-wrap").forEach((el) => {
      el.classList.remove("is-topic-dragging", "is-topic-placeholder", "is-topic-shifting", "is-drop-before", "is-drop-after");
      if (el.style) {
        el.style.transform = "";
        el.style.transition = "";
      }
    });
    document.querySelectorAll(".crs-mod").forEach((el) => {
      el.classList.remove("is-drop-mod-end");
    });
    if (document.body && document.body.classList) {
      document.body.classList.remove("cb-is-reordering");
    }
  }

  function makeTopicDragGhost(rowLine, rect) {
    if (!rowLine || typeof document === "undefined" || typeof rowLine.cloneNode !== "function") return null;
    const ghost = rowLine.cloneNode(true);
    if (typeof ghost.querySelectorAll === "function") {
      ghost.querySelectorAll("[data-tip], [data-a], [data-topic-grip], [data-topic-drag-id], [data-topic-mod-id]").forEach((ch) => {
        ch.removeAttribute("data-tip");
        ch.removeAttribute("data-a");
        ch.removeAttribute("data-topic-grip");
        ch.removeAttribute("data-topic-drag-id");
        ch.removeAttribute("data-topic-mod-id");
        if (ch.classList) ch.classList.remove("is-just-created");
      });
    }
    ghost.classList.add("cb-topic-drag-ghost");
    ghost.style.left = `${rect.left}px`;
    ghost.style.top = `${rect.top}px`;
    ghost.style.width = `${rect.width}px`;
    ghost.style.height = `${rect.height}px`;
    ghost.style.boxSizing = "border-box";
    if (document.body && typeof document.body.appendChild === "function") {
      document.body.appendChild(ghost);
    }
    return ghost;
  }

  function applySameModTopicTransforms(drag, finalIdx) {
    const rows = drag.originRows || [];
    const rects = drag.originRects || [];
    const fromIdx = drag.fromIdx;
    const gap = drag.rowGap || 6;
    const dragPitch = (rects[fromIdx] ? rects[fromIdx].height : 48) + gap;
    let phShift = 0;
    for (let i = 0; i < rows.length; i++) {
      if (i === fromIdx) continue;
      const cellH = (rects[i] ? rects[i].height : 48) + gap;
      if (fromIdx < finalIdx && i > fromIdx && i <= finalIdx) {
        rows[i].style.transform = `translate3d(0, ${-dragPitch}px, 0)`;
        phShift += cellH;
      } else if (finalIdx < fromIdx && i >= finalIdx && i < fromIdx) {
        rows[i].style.transform = `translate3d(0, ${dragPitch}px, 0)`;
        phShift -= cellH;
      } else {
        rows[i].style.transform = "translate3d(0, 0, 0)";
      }
    }
    if (rows[fromIdx] && rows[fromIdx].style) {
      rows[fromIdx].style.transform = `translate3d(0, ${phShift}px, 0)`;
    }
    drag.finalIdx = finalIdx;
    drag.placeholderShiftY = phShift;
  }

  function findDropModuleEl(clientY) {
    if (typeof document === "undefined" || typeof document.querySelectorAll !== "function") return null;
    const modEls = Array.from(document.querySelectorAll(".crs-mod[data-mod-id]"));
    if (!modEls.length) return null;
    let bestMod = modEls[0];
    let bestDist = Infinity;
    for (const mEl of modEls) {
      const r = typeof mEl.getBoundingClientRect === "function" ? mEl.getBoundingClientRect() : null;
      if (!r) continue;
      if (clientY >= r.top && clientY <= r.bottom) return mEl;
      const d = clientY < r.top ? (r.top - clientY) : (clientY - r.bottom);
      if (d < bestDist) {
        bestDist = d;
        bestMod = mEl;
      }
    }
    return bestMod;
  }

  function updateCrossModDropIndicator(modEl, clientY) {
    clearTopicDropIndicators();
    if (!modEl) return 0;
    const rows = Array.from(modEl.querySelectorAll(".cb-topic-row-wrap[data-topic-drag-id]"));
    let insertIdx = rows.length;
    for (let i = 0; i < rows.length; i++) {
      const r = typeof rows[i].getBoundingClientRect === "function" ? rows[i].getBoundingClientRect() : null;
      if (!r) continue;
      if (clientY < r.top + r.height / 2) {
        insertIdx = i;
        break;
      }
    }
    if (rows.length) {
      if (insertIdx < rows.length) rows[insertIdx].classList.add("is-drop-before");
      else rows[rows.length - 1].classList.add("is-drop-after");
    } else {
      modEl.classList.add("is-drop-mod-end");
    }
    return insertIdx;
  }

  function cleanupStepDragVisuals() {
    if (_ptrSettleTimer) {
      clearTimeout(_ptrSettleTimer);
      _ptrSettleTimer = null;
    }
    if (_ptrDragGhost && _ptrDragGhost.parentNode) {
      _ptrDragGhost.parentNode.removeChild(_ptrDragGhost);
    }
    _ptrDragGhost = null;
    if (typeof document === "undefined" || typeof document.querySelectorAll !== "function") return;
    document.querySelectorAll(".cb-step-drag-ghost").forEach((el) => {
      if (el.parentNode) el.parentNode.removeChild(el);
    });
    document.querySelectorAll(".cb-step-pill-edit").forEach((el) => {
      el.classList.remove("is-dragging", "is-drag-placeholder", "is-drag-shifting", "is-drop-left", "is-drop-right");
      if (el.style) {
        el.style.transform = "";
        el.style.transition = "";
      }
    });
    if (document.body && document.body.classList) {
      document.body.classList.remove("cb-is-reordering");
    }
  }

  function updateStepSaveStatusUI(status) {
    state.stepSaveStatus = status;
    if (typeof document === "undefined" || typeof document.getElementById !== "function") return;
    const el = document.getElementById("cb-step-save-status");
    if (!el) return;
    el.classList.remove("is-saving", "is-saved", "is-err");
    el.classList.add(status === "saving" ? "is-saving" : (status === "error" ? "is-err" : "is-saved"));
    const txt = el.querySelector ? el.querySelector(".cb-save-txt") : null;
    if (txt) {
      txt.textContent = status === "saving"
        ? "Сохраняю…"
        : (status === "error"
          ? "Не удалось сохранить"
          : (status === "saved" ? "Сохранено ✓" : "Сохраняется автоматически ✓"));
    }
  }

  function cancelPendingStepAutoSave() {
    if (_stepAutoSaveTimer) {
      clearTimeout(_stepAutoSaveTimer);
      _stepAutoSaveTimer = null;
    }
    _stepAutoSavePending = null;
    _stepAutoSaveSeq++;
  }

  function syncEditorStepToCourseMemory() {
    const course = TA.getActiveStudioCourse();
    const idx = state.editingStepIdx;
    if (!course || !state.courseTopicId || !Number.isInteger(idx) || idx < 0) return null;
    const prevSteps = (course.templateSteps || []).slice();
    const nextStep = TA.buildStepPayloadFromEditor();
    if (idx < prevSteps.length) prevSteps[idx] = nextStep;
    else prevSteps.push(nextStep);
    if (course.isDraft || course.id === "__draft__") state.newCourse.steps = prevSteps;
    else course.templateSteps = prevSteps;
    if (typeof document !== "undefined" && typeof document.querySelector === "function") {
      const mainBtn = document.querySelector(`.cb-step-pill-edit[data-step-drag-idx="${state.courseStepIdx}"] .cb-step-pill-main`);
      if (mainBtn) mainBtn.setAttribute("title", `${(Number(state.courseStepIdx) || 0) + 1}. ${nextStep.title || TA.stepKindRu(nextStep)}`);
    }
    return { course, steps: prevSteps };
  }

  async function flushStepAutoSave(opts) {
    opts = opts || {};
    if (_stepAutoSaveTimer) {
      clearTimeout(_stepAutoSaveTimer);
      _stepAutoSaveTimer = null;
    }
    const snap = _stepAutoSavePending || (opts.syncNow ? syncEditorStepToCourseMemory() : null);
    _stepAutoSavePending = null;
    if (!snap || !snap.course) return;
    if (snap.course.isDraft || snap.course.id === "__draft__") {
      updateStepSaveStatusUI("saved");
      if (opts.withToast) notify("Шаг сохранён ✓");
      return;
    }
    const seq = ++_stepAutoSaveSeq;
    const url = `/api/teacher-agent/courses/${encodeURIComponent(snap.course.id)}/steps`;
    if (opts.keepalive && typeof fetch === "function") {
      try {
        fetch(url, {
          method: "PUT",
          credentials: "same-origin",
          keepalive: true,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ steps: snap.steps })
        }).catch(() => {});
      } catch (err) { /* игнор */ }
      return;
    }
    try {
      await apiCall(url, {
        method: "PUT",
        body: JSON.stringify({ steps: snap.steps })
      });
      if (seq === _stepAutoSaveSeq) updateStepSaveStatusUI("saved");
      if (opts.withToast) notify("Шаг сохранён ✓");
    } catch (e) {
      if (state.forceLocal && !opts.withToast) {
        if (seq === _stepAutoSaveSeq) updateStepSaveStatusUI("saved");
      } else {
        if (seq === _stepAutoSaveSeq) updateStepSaveStatusUI("error");
        if (opts.withToast) notify(e.message);
      }
    }
  }

  function flushPendingStepAutoSave() {
    if (_stepAutoSaveTimer || _stepAutoSavePending) flushStepAutoSave();
  }

  function scheduleStepAutoSave(immediate) {
    const snap = syncEditorStepToCourseMemory();
    if (!snap) return;
    if (snap.course.isDraft || snap.course.id === "__draft__") {
      updateStepSaveStatusUI("saved");
      return;
    }
    _stepAutoSavePending = snap;
    if (_stepAutoSaveTimer) {
      clearTimeout(_stepAutoSaveTimer);
      _stepAutoSaveTimer = null;
    }
    if (immediate) {
      updateStepSaveStatusUI("saving");
      flushStepAutoSave();
      return;
    }
    updateStepSaveStatusUI("saving");
    _stepAutoSaveTimer = setTimeout(() => {
      _stepAutoSaveTimer = null;
      flushStepAutoSave();
    }, 350);
  }

  function triggerJustAddedHighlight(stepId) {
    state.justAddedStepId = stepId || "";
    if (_justAddedTimer) {
      clearTimeout(_justAddedTimer);
      _justAddedTimer = null;
    }
    if (!state.justAddedStepId) return;
    const addedId = state.justAddedStepId;
    _justAddedTimer = setTimeout(() => {
      _justAddedTimer = null;
      if (state.justAddedStepId === addedId) {
        state.justAddedStepId = "";
        if (typeof document !== "undefined" && typeof document.querySelectorAll === "function") {
          document.querySelectorAll(".is-just-added").forEach((n) => n.classList.remove("is-just-added"));
        }
      }
    }, 750);
  }

  function syncMdFieldValue(el) {
    if (!el || !el.dataset) return;
    const key = el.dataset.taInput;
    const val = String(el.value || "");
    if (key === "nsBody") state.newStep.body = val;
    else if (key === "nsPrompt") state.newStep.prompt = val;
    else if (key === "nsCalloutText") state.newStep.calloutText = val;
    else if (key === "nsExplain") state.newStep.explain = val;
    else if (key === "nsBullet") {
      const bi = Number(el.dataset.bulletIdx);
      if (Number.isInteger(bi) && bi >= 0) {
        if (!Array.isArray(state.newStep.bullets)) state.newStep.bullets = [];
        state.newStep.bullets[bi] = val;
      }
    }
    delete state.previewAttempts.__live__;
    scheduleStepAutoSave(false);
  }

  const TBL_BAR_HTML = '<div class="cb-tbl-bar" contenteditable="false"><button type="button" class="cb-tbl-btn" data-a="ta-tbl-add-row" data-cb-tip="Добавить строку">+ Строка</button><button type="button" class="cb-tbl-btn" data-a="ta-tbl-add-col" data-cb-tip="Добавить столбец">+ Столбец</button><button type="button" class="cb-tbl-btn" data-a="ta-tbl-del-row" data-cb-tip="Удалить строку">− Строка</button><button type="button" class="cb-tbl-btn" data-a="ta-tbl-del-col" data-cb-tip="Удалить столбец">− Столбец</button><button type="button" class="cb-tbl-btn is-del" data-a="ta-tbl-del" data-cb-tip="Удалить таблицу">×</button></div>';
  const FOLD_BTN_HTML = '<button type="button" class="cb-md-fold-btn" contenteditable="false" data-a="ta-md-fold-toggle" tabindex="-1" aria-label="Свернуть или развернуть раздел" aria-expanded="true"><svg viewBox="0 0 12 12" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 4.5 6 7.5 9 4.5"/></svg></button>';
  const MD_IMG_LINE_RE = /^!\[([^\]\n]*)\]\((https?:\/\/[^\s)]+|\/[^\s)]+|data:image\/(?:png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=]+)\)$/;
  const MD_FILE_LINE_RE = /^\[file:([^\]\n]+)\]\((https?:\/\/[^\s)]+|\/[^\s)]+)\)$/;

  function parseMdFileLine(line) {
    const m = MD_FILE_LINE_RE.exec(String(line || "").trim());
    if (!m) return null;
    const parts = String(m[1] || "").split("|");
    const sizeLabel = parts.length > 1 ? parts.pop().trim() : "";
    const name = parts.join("|").trim() || "Файл";
    return { name, sizeLabel, url: m[2] };
  }

  function fileBadgeMeta(name, url) {
    const extMatch = /\.([a-z0-9]{1,8})(?:$|\?)/i.exec(String(name || "")) || /\.([a-z0-9]{1,8})(?:$|\?)/i.exec(String(url || ""));
    const ext = extMatch ? extMatch[1].toUpperCase() : "FILE";
    const low = ext.toLowerCase();
    let cls = "is-file";
    if (low === "pdf") cls = "is-pdf";
    else if (/^(docx?|rtf|odt)$/.test(low)) cls = "is-doc";
    else if (/^(xlsx?|csv|ods)$/.test(low)) cls = "is-xls";
    else if (/^(pptx?|odp)$/.test(low)) cls = "is-ppt";
    else if (/^(zip|rar|7z)$/.test(low)) cls = "is-zip";
    else if (/^(py|sql|js|ts|html|css|json|md|txt)$/.test(low)) cls = "is-code";
    return { ext, cls };
  }

  function formatFileSizeRu(bytes) {
    const n = Number(bytes) || 0;
    if (n <= 0) return "";
    if (n < 1024) return `${n} Б`;
    if (n < 1024 * 1024) return `${Math.max(1, Math.round(n / 1024))} КБ`;
    if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1).replace(/\.0$/, "")} МБ`;
    return `${(n / (1024 * 1024 * 1024)).toFixed(2).replace(/\.?0+$/, "")} ГБ`;
  }

  function buildFileDownloadUrl(url, name) {
    const rawUrl = String(url || "").trim();
    if (rawUrl.indexOf("/api/teacher-agent/files/") === 0 && rawUrl.indexOf("?") < 0 && name) {
      return `${rawUrl}?name=${encodeURIComponent(name)}`;
    }
    return rawUrl;
  }

  function renderFileWrapFromMd(name, sizeLabel, url) {
    const cleanName = String(name || "Файл").replace(/\|/g, " ").trim() || "Файл";
    const cleanSize = String(sizeLabel || "").replace(/\|/g, " ").trim();
    const cleanUrl = String(url || "").trim();
    const badge = fileBadgeMeta(cleanName, cleanUrl);
    const dlUrl = buildFileDownloadUrl(cleanUrl, cleanName);
    return `<div class="cb-live-file-wrap" data-live-file="1" data-file-url="${esc(cleanUrl)}" data-file-name="${esc(cleanName)}" data-file-size="${esc(cleanSize)}" contenteditable="false"><span class="crs-file-badge ${badge.cls}">${esc(badge.ext)}</span><div class="cb-file-meta"><a class="cb-file-name" href="${esc(dlUrl)}" target="_blank" rel="noopener" download="${esc(cleanName)}">${esc(cleanName)}</a>${cleanSize ? `<span class="cb-file-size">${esc(cleanSize)}</span>` : ""}</div><div class="cb-file-acts"><a class="cb-tbl-btn" href="${esc(dlUrl)}" target="_blank" rel="noopener" download="${esc(cleanName)}" data-cb-tip="Скачать файл">${TA.uiIcon ? TA.uiIcon("download") : "↓"} Скачать</a><button type="button" class="cb-tbl-btn is-del" data-a="ta-file-del" data-cb-tip="Удалить файл">×</button></div></div>`;
  }

  function parseMdImageLine(line) {
    const m = MD_IMG_LINE_RE.exec(String(line || "").trim());
    if (!m) return null;
    const rawAlt = String(m[1] || "");
    const parser = EGE.utils && EGE.utils.parseMdImageAltSpec;
    if (typeof parser === "function") {
      const spec = parser(rawAlt);
      return { alt: spec.alt, width: spec.width, align: spec.align, src: m[2] };
    }
    const parts = rawAlt.split("|");
    let align = "left";
    let w = 0;
    while (parts.length > 1) {
      const tail = parts[parts.length - 1].trim().toLowerCase();
      if (!w && /^\d{2,4}$/.test(tail)) {
        w = Math.max(80, Math.min(1200, Number(tail)));
        parts.pop();
        continue;
      }
      if (align === "left" && (tail === "left" || tail === "center" || tail === "right")) {
        align = tail;
        parts.pop();
        continue;
      }
      break;
    }
    return { alt: parts.join("|").trim(), width: w, align, src: m[2] };
  }

  function renderImageWrapFromMd(alt, width, src, align) {
    const w = Number(width) > 0 ? Math.max(80, Math.min(1200, Math.round(Number(width)))) : 0;
    const a = (align === "center" || align === "right") ? align : "left";
    const alignCls = a === "left" ? "" : ` is-align-${a}`;
    const cleanAlt = String(alt || "").replace(/\|/g, " ").trim();
    const lblTxt = w > 0 ? `${w} px` : "Авто";
    const alignBtns = [
      { id: "left", tip: "По левому краю", svg: '<svg viewBox="0 0 14 14" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><line x1="2" y1="3.5" x2="12" y2="3.5"/><line x1="2" y1="7" x2="8.5" y2="7"/><line x1="2" y1="10.5" x2="10.5" y2="10.5"/></svg>' },
      { id: "center", tip: "По центру", svg: '<svg viewBox="0 0 14 14" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><line x1="2" y1="3.5" x2="12" y2="3.5"/><line x1="4" y1="7" x2="10" y2="7"/><line x1="3" y1="10.5" x2="11" y2="10.5"/></svg>' },
      { id: "right", tip: "По правому краю", svg: '<svg viewBox="0 0 14 14" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><line x1="2" y1="3.5" x2="12" y2="3.5"/><line x1="5.5" y1="7" x2="12" y2="7"/><line x1="3.5" y1="10.5" x2="12" y2="10.5"/></svg>' }
    ].map((it) => `<button type="button" class="cb-tbl-btn cb-img-align-btn${a === it.id ? " is-on" : ""}" data-a="ta-img-align" data-align="${it.id}" aria-pressed="${a === it.id ? "true" : "false"}" aria-label="${it.tip}" data-cb-tip="${it.tip}">${it.svg}</button>`).join("");
    const barHtml = `<div class="cb-img-bar" contenteditable="false"><span class="cb-img-size-lbl" data-img-size-lbl="1">${lblTxt}</span><button type="button" class="cb-tbl-btn" data-a="ta-img-size" data-pct="30" data-cb-tip="Маленький (30%)">S</button><button type="button" class="cb-tbl-btn" data-a="ta-img-size" data-pct="55" data-cb-tip="Средний (55%)">M</button><button type="button" class="cb-tbl-btn" data-a="ta-img-size" data-pct="80" data-cb-tip="Крупный (80%)">L</button><button type="button" class="cb-tbl-btn" data-a="ta-img-size" data-pct="0" data-cb-tip="Во всю ширину">100%</button><span class="cb-img-bar-sep" aria-hidden="true"></span>${alignBtns}<button type="button" class="cb-tbl-btn is-del" data-a="ta-img-del" data-cb-tip="Удалить фото">×</button></div>`;
    const handlesHtml = '<span class="cb-img-resize-handle is-left" data-img-resize="left" title="Потяните, чтобы изменить ширину" aria-label="Изменить ширину"></span><span class="cb-img-resize-handle is-right" data-img-resize="right" title="Потяните, чтобы изменить ширину" aria-label="Изменить ширину"></span><span class="cb-img-resize-handle is-corner" data-img-resize="corner" title="Потяните, чтобы изменить размер" aria-label="Изменить размер"></span>';
    return `<figure class="cb-live-img-wrap${alignCls}" data-live-img="1" data-img-src="${esc(src)}" data-img-alt="${esc(cleanAlt)}" data-img-width="${w}" data-img-align="${a}" contenteditable="false">${barHtml}<div class="cb-live-img-stage"${w > 0 ? ` style="width:${w}px"` : ""}><img class="cb-live-img" src="${esc(src)}" alt="${esc(cleanAlt)}" draggable="false">${handlesHtml}</div></figure>`;
  }

  let _isMdComposing = false;

  function getHeadingLevelOfEl(el) {
    if (!el || !el.classList || !el.classList.contains("cb-md-line")) return 0;
    for (let lvl = 1; lvl <= 6; lvl++) {
      if (el.classList.contains(`is-h${lvl}`)) return lvl;
    }
    return 0;
  }

  function syncObsidianFolds(liveEl) {
    if (!liveEl || (liveEl.classList && liveEl.classList.contains("is-inline"))) return;
    const nodes = Array.from(liveEl.children || []);
    let activeFoldLevel = null;
    for (let i = 0; i < nodes.length; i++) {
      const node = nodes[i];
      if (!node || !node.classList) continue;
      const lvl = getHeadingLevelOfEl(node);
      if (lvl > 0 && activeFoldLevel !== null && lvl <= activeFoldLevel) {
        activeFoldLevel = null;
      }
      const hiddenByAncestor = activeFoldLevel !== null;
      node.classList.toggle("is-folded-hidden", hiddenByAncestor);
      if (lvl > 0) {
        const isSelfFolded = Boolean(node.dataset && node.dataset.folded === "1");
        node.classList.toggle("is-folded", isSelfFolded);
        const btn = node.querySelector ? node.querySelector(".cb-md-fold-btn") : null;
        if (btn && typeof btn.setAttribute === "function") {
          btn.setAttribute("aria-expanded", isSelfFolded ? "false" : "true");
        }
        if (!hiddenByAncestor && isSelfFolded) {
          activeFoldLevel = lvl;
        }
      } else {
        node.classList.remove("is-folded");
        if (node.dataset && node.dataset.folded !== undefined) delete node.dataset.folded;
      }
    }
  }

  function toggleObsidianHeadingFold(el) {
    const lineEl = el && el.closest ? el.closest(".cb-md-line") : null;
    const liveEl = lineEl && lineEl.closest ? lineEl.closest("[data-ta-md-live]") : null;
    if (!lineEl || !liveEl || getHeadingLevelOfEl(lineEl) <= 0) return;
    const next = lineEl.dataset && lineEl.dataset.folded === "1" ? "0" : "1";
    if (lineEl.dataset) lineEl.dataset.folded = next;
    syncObsidianFolds(liveEl);
  }

  function setAllObsidianFolds(folded) {
    const liveEl = resolveActiveMdTarget();
    if (!liveEl || !liveEl.dataset || !liveEl.dataset.taMdLive || (liveEl.classList && liveEl.classList.contains("is-inline"))) return;
    const next = folded ? "1" : "0";
    Array.from(liveEl.children || []).forEach((node) => {
      if (getHeadingLevelOfEl(node) > 0 && node.dataset) {
        node.dataset.folded = next;
      }
    });
    syncObsidianFolds(liveEl);
  }

  function cleanLiveText(s) {
    return String(s || "").replace(/\u200B/g, "").replace(/\u00A0/g, " ");
  }

  function isMdTableSepLine(line) {
    return /^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?$/.test(String(line || "").trim());
  }

  function splitMdTableLine(line) {
    let raw = String(line || "").trim();
    if (raw.startsWith("|")) raw = raw.slice(1);
    if (raw.endsWith("|")) raw = raw.slice(0, -1);
    return raw.split("|").map((c) => c.trim());
  }

  function formatObsidianInlineHTML(rawText) {
    const codeSpans = [];
    let txt = esc(rawText == null ? "" : rawText).replace(/`([^`\n]+?)`/g, (_, inner) => {
      const idx = codeSpans.length;
      codeSpans.push(`<span class="cb-md-seg is-code"><span class="cb-md-tok">\`</span><code>${inner}</code><span class="cb-md-tok">\`</span></span>`);
      return `\u0000MDCD${idx}E\u0000`;
    });
    txt = txt
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+|\/[^\s)]+)\)/g, '<span class="cb-md-seg is-link"><span class="cb-md-tok">[</span><a class="crs-md-link" href="$2" target="_blank" rel="noopener">$1</a><span class="cb-md-tok">]($2)</span></span>')
      .replace(/\*\*(.+?)\*\*/g, '<span class="cb-md-seg is-bold"><span class="cb-md-tok">**</span><b>$1</b><span class="cb-md-tok">**</span></span>')
      .replace(/\+\+([^\s+](?:[\s\S]*?[^\s+])?)\+\+/g, '<span class="cb-md-seg is-u"><span class="cb-md-tok">++</span><u>$1</u><span class="cb-md-tok">++</span></span>')
      .replace(/~~([^\s~](?:[\s\S]*?[^\s~])?)~~/g, '<span class="cb-md-seg is-s"><span class="cb-md-tok">~~</span><s>$1</s><span class="cb-md-tok">~~</span></span>')
      .replace(/(^|[^*])\*([^*\s](?:[^*\n]*?[^*\s])?)\*(?!\*)/g, '$1<span class="cb-md-seg is-i"><span class="cb-md-tok">*</span><i>$2</i><span class="cb-md-tok">*</span></span>')
      .replace(/\{c:(red|orange|green|blue|violet|muted)\}([\s\S]+?)\{\/c\}/g, '<span class="cb-md-seg is-c"><span class="cb-md-tok">{c:$1}</span><span class="md-c md-c-$1">$2</span><span class="cb-md-tok">{/c}</span></span>')
      .replace(/\{bg:(yellow|green|blue|pink|violet)\}([\s\S]+?)\{\/bg\}/g, '<span class="cb-md-seg is-bg"><span class="cb-md-tok">{bg:$1}</span><mark class="md-bg md-bg-$1">$2</mark><span class="cb-md-tok">{/bg}</span></span>');
    return txt.replace(/\u0000MDCD(\d+)E\u0000/g, (_, idx) => codeSpans[Number(idx)] || "");
  }

  function syncMdTextareaHeight(ta) {
    if (!ta || ta.tagName !== "TEXTAREA") return;
    const isCompact = ta.classList && ta.classList.contains("is-compact");
    const minH = isCompact ? 64 : 168;
    if (ta.style) {
      ta.style.height = "auto";
      const sh = Number(ta.scrollHeight || 0);
      ta.style.height = `${Math.max(minH, sh)}px`;
    }
  }

  function syncAllMdTextareas() {
    if (typeof document === "undefined" || typeof document.querySelectorAll !== "function") return;
    document.querySelectorAll('textarea[data-autogrow="1"]').forEach((ta) => syncMdTextareaHeight(ta));
  }

  function detectObsidianCodeLang(rawCode, explicitLang) {
    const fn = EGE.utils && EGE.utils.detectCodeLang;
    if (typeof fn === "function") return fn(rawCode, explicitLang);
    return String(explicitLang || "").trim().toLowerCase() || "text";
  }

  function highlightObsidianCodeHTML(rawCode, lang) {
    const fn = EGE.utils && EGE.utils.highlightCodeHTML;
    if (typeof fn === "function") return fn(rawCode, lang);
    return esc(rawCode);
  }

  function formatObsidianCodeLangLabel(lang) {
    const fn = EGE.utils && EGE.utils.formatCodeLangLabel;
    if (typeof fn === "function") return fn(lang);
    return lang && lang !== "text" ? String(lang).toUpperCase() : "Код";
  }

  const CODE_BLOCK_LANG_OPTIONS = [
    ["auto", "Авто"],
    ["python", "Python"],
    ["sql", "SQL"],
    ["javascript", "JavaScript"],
    ["typescript", "TypeScript"],
    ["cpp", "C++"],
    ["html", "HTML"],
    ["css", "CSS"],
    ["bash", "Bash"],
    ["json", "JSON"],
    ["text", "Текст"]
  ];

  function renderLiveCodeWrapFromMd(codeText, explicitLang) {
    const rawCode = String(codeText == null ? "" : codeText);
    const normExp = explicitLang ? detectObsidianCodeLang(rawCode, explicitLang) : "";
    const selectedLang = normExp && CODE_BLOCK_LANG_OPTIONS.some((it) => it[0] === normExp) ? normExp : "auto";
    const detected = detectObsidianCodeLang(rawCode, "");
    const effectiveLang = selectedLang === "auto" ? detected : selectedLang;
    const autoLbl = detected && detected !== "text" ? `Авто (${formatObsidianCodeLangLabel(detected)})` : "Авто";
    const optsHtml = CODE_BLOCK_LANG_OPTIONS.map(([val, lbl]) => {
      const showLbl = val === "auto" ? autoLbl : lbl;
      return `<option value="${val}"${selectedLang === val ? " selected" : ""}>${esc(showLbl)}</option>`;
    }).join("");
    const hlHtml = (rawCode ? highlightObsidianCodeHTML(rawCode, effectiveLang) : "") + (rawCode.endsWith("\n") || !rawCode ? "\u200b" : "");
    return (
      `<div class="cb-live-code-wrap" data-live-code="1" data-code-lang="${esc(selectedLang)}" data-code-detected="${esc(detected)}" contenteditable="false">` +
        `<div class="cb-code-head">` +
          `<select class="cb-code-lang-sel" data-cb-code-lang="1" aria-label="Язык кода">${optsHtml}</select>` +
          `<div class="cb-code-head-acts">` +
            `<button type="button" class="cb-code-copy-btn" data-a="ta-md-code-copy">Скопировать</button>` +
            `<button type="button" class="cb-tbl-btn is-del" data-a="ta-md-code-del" data-cb-tip="Удалить блок кода" aria-label="Удалить блок кода">×</button>` +
          `</div>` +
        `</div>` +
        `<div class="cb-live-code-stage">` +
          `<pre class="cb-live-code-hl" aria-hidden="true"><code>${hlHtml}</code></pre>` +
          `<textarea class="cb-live-code-ta" data-cb-code-ta="1" rows="1" spellcheck="false" autocomplete="off" autocorrect="off" autocapitalize="off" placeholder="Введите или вставьте код…">${esc(rawCode)}</textarea>` +
        `</div>` +
      `</div>`
    );
  }

  function syncLiveCodeWrap(wrap) {
    if (!wrap || !wrap.querySelector) return;
    const ta = wrap.querySelector('[data-cb-code-ta="1"]');
    const sel = wrap.querySelector('[data-cb-code-lang="1"]');
    const preCode = wrap.querySelector(".cb-live-code-hl code");
    const rawCode = ta ? String(ta.value || "") : "";
    const selectedLang = (sel && sel.value) || (wrap.dataset && wrap.dataset.codeLang) || "auto";
    const detected = detectObsidianCodeLang(rawCode, "");
    const effectiveLang = selectedLang === "auto" ? detected : selectedLang;
    if (wrap.dataset) {
      wrap.dataset.codeLang = selectedLang;
      wrap.dataset.codeDetected = detected;
    }
    if (sel) {
      const autoOpt = sel.querySelector ? sel.querySelector('option[value="auto"]') : null;
      if (autoOpt) {
        autoOpt.textContent = detected && detected !== "text" ? `Авто (${formatObsidianCodeLangLabel(detected)})` : "Авто";
      }
    }
    if (preCode) {
      preCode.innerHTML = (rawCode ? highlightObsidianCodeHTML(rawCode, effectiveLang) : "") + (rawCode.endsWith("\n") || !rawCode ? "\u200b" : "");
    }
  }

  function renderObsidianLineMeta(rawLine) {
    const raw = String(rawLine == null ? "" : rawLine);
    const hM = /^(#{1,6})(\s+)(.*)$/.exec(raw);
    if (hM) {
      return {
        cls: `cb-md-line is-h${hM[1].length}`,
        html: `${FOLD_BTN_HTML}<span class="cb-md-tok cb-md-tok-block">${esc(hM[1] + hM[2])}</span>${hM[3] ? formatObsidianInlineHTML(hM[3]) : ""}`
      };
    }
    const qM = /^(>\s?)(.*)$/.exec(raw);
    if (qM) {
      return {
        cls: "cb-md-line is-quote",
        html: `<span class="cb-md-tok cb-md-tok-block">${esc(qM[1])}</span>${qM[2] ? formatObsidianInlineHTML(qM[2]) : ""}`
      };
    }
    const uM = /^([-•]\s+)(.*)$/.exec(raw);
    if (uM) {
      return {
        cls: "cb-md-line is-ul",
        html: `<span class="cb-md-tok cb-md-tok-block">${esc(uM[1])}</span>${uM[2] ? formatObsidianInlineHTML(uM[2]) : ""}`
      };
    }
    const oM = /^(\d+\.\s+)(.*)$/.exec(raw);
    if (oM) {
      return {
        cls: "cb-md-line is-ol",
        html: `<span class="cb-md-ol-num">${esc(oM[1])}</span>${oM[2] ? formatObsidianInlineHTML(oM[2]) : ""}`
      };
    }
    return {
      cls: "cb-md-line",
      html: raw ? formatObsidianInlineHTML(raw) : "<br>"
    };
  }

  function renderTableWrapFromMd(headers, rows) {
    const richFn = TA.formatRichTextHTML || ((s) => esc(s));
    return `<div class="qtbl-wrap cb-live-tbl-wrap" data-live-tbl="1">${TBL_BAR_HTML}<table class="qtbl"><thead><tr>${headers.map((h) => `<th>${richFn(h)}</th>`).join("")}</tr></thead><tbody>${rows.map((row) => `<tr>${headers.map((_, ci) => `<td>${richFn(row[ci] || "")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }

  function markdownToEditableHTML(md, isInline) {
    const raw = String(md == null ? "" : md);
    if (isInline) {
      return raw ? formatObsidianInlineHTML(raw) : "";
    }
    if (!raw) {
      return '<div class="cb-md-line"><br></div>';
    }
    const lines = raw.replace(/\r\n?/g, "\n").split("\n");
    const out = [];
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      const trimmed = line.trim();
      if (/^```/.test(trimmed)) {
        const explicitLang = trimmed.slice(3).trim().split(/\s+/)[0] || "";
        let closeIdx = -1;
        for (let j = i + 1; j < lines.length; j++) {
          if (/^```\s*$/.test(lines[j].trim())) {
            closeIdx = j;
            break;
          }
        }
        const bodyEnd = closeIdx === -1 ? lines.length : closeIdx;
        const bodyLines = lines.slice(i + 1, bodyEnd);
        out.push(renderLiveCodeWrapFromMd(bodyLines.join("\n"), explicitLang));
        i = closeIdx !== -1 ? closeIdx : (lines.length - 1);
        continue;
      }
      if (trimmed.includes("|") && i + 1 < lines.length && isMdTableSepLine(lines[i + 1])) {
        const headers = splitMdTableLine(line);
        i += 2;
        const rows = [];
        while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
          rows.push(splitMdTableLine(lines[i]));
          i++;
        }
        i--;
        out.push(renderTableWrapFromMd(headers, rows));
        continue;
      }
      const imgMeta = parseMdImageLine(trimmed);
      if (imgMeta) {
        out.push(renderImageWrapFromMd(imgMeta.alt, imgMeta.width, imgMeta.src, imgMeta.align));
        continue;
      }
      const fileMeta = parseMdFileLine(trimmed);
      if (fileMeta) {
        out.push(renderFileWrapFromMd(fileMeta.name, fileMeta.sizeLabel, fileMeta.url));
        continue;
      }
      const meta = renderObsidianLineMeta(line, false);
      out.push(`<div class="${meta.cls}">${meta.html}</div>`);
    }
    if (!out.length) return '<div class="cb-md-line"><br></div>';
    const lastOut = out[out.length - 1];
    if (lastOut.includes('data-live-tbl="1"') || lastOut.includes('data-live-img="1"') || lastOut.includes('data-live-file="1"') || lastOut.includes('data-live-code="1"')) {
      out.push('<div class="cb-md-line"><br></div>');
    }
    return out.join("");
  }

  function getLineRawText(node) {
    if (!node) return "";
    if (node.nodeType === 3) return cleanLiveText(node.nodeValue || "");
    if (node.nodeType !== 1) return "";
    if (node.getAttribute && node.getAttribute("contenteditable") === "false") return "";
    if (node.classList && node.classList.contains("cb-tbl-bar")) return "";
    const tag = (node.tagName || "").toUpperCase();
    if (tag === "BR") return "";
    let out = "";
    const ch = node.childNodes || [];
    for (let i = 0; i < ch.length; i++) out += getLineRawText(ch[i]);
    return out;
  }

  function nodeToMdInline(node) {
    if (!node) return "";
    if (node.nodeType === 3) {
      return cleanLiveText(node.nodeValue || "");
    }
    if (node.nodeType !== 1) return "";
    if (node.getAttribute && node.getAttribute("contenteditable") === "false") return "";
    if (node.classList && node.classList.contains("cb-tbl-bar")) return "";
    const tag = (node.tagName || "").toUpperCase();
    if (tag === "BR") return "\n";
    let inner = "";
    const ch = node.childNodes || [];
    for (let i = 0; i < ch.length; i++) inner += nodeToMdInline(ch[i]);
    if (tag === "B" || tag === "STRONG") {
      return inner.trim() ? `**${inner}**` : inner;
    }
    if (tag === "I" || tag === "EM") {
      return inner.trim() ? `*${inner}*` : inner;
    }
    if (tag === "U") {
      return inner.trim() ? `++${inner}++` : inner;
    }
    if (tag === "S" || tag === "STRIKE" || tag === "DEL") {
      return inner.trim() ? `~~${inner}~~` : inner;
    }
    if (tag === "CODE") {
      const codeTxt = inner.replace(/`/g, "");
      return codeTxt.trim() ? `\`${codeTxt}\`` : codeTxt;
    }
    if (tag === "A") {
      const href = (node.getAttribute && node.getAttribute("href")) || "";
      if (href && inner.trim()) return `[${inner}](${href})`;
      return inner;
    }
    return inner;
  }

  function serializeTableElToMd(tbl) {
    if (!tbl || !tbl.querySelectorAll) return "";
    const trs = Array.from(tbl.querySelectorAll("tr"));
    if (!trs.length) return "";
    const headRow = tbl.querySelector("thead tr") || trs[0];
    const headCells = Array.from(headRow.children || []).map((c) => nodeToMdInline(c).replace(/\|/g, "\\/").replace(/\s*\n+\s*/g, " ").trim());
    if (!headCells.length) return "";
    const bodyRows = trs.filter((tr) => tr !== headRow);
    const colCount = headCells.length;
    const fmtRow = (cells) => {
      const padded = [];
      for (let i = 0; i < colCount; i++) padded.push(cells[i] || "");
      return `| ${padded.join(" | ")} |`;
    };
    const out = [
      fmtRow(headCells),
      `| ${headCells.map(() => "---").join(" | ")} |`
    ];
    bodyRows.forEach((tr) => {
      const cells = Array.from(tr.children || []).map((c) => nodeToMdInline(c).replace(/\|/g, "\\/").replace(/\s*\n+\s*/g, " ").trim());
      out.push(fmtRow(cells));
    });
    return out.join("\n");
  }

  function domToMarkdown(rootEl, isInline) {
    if (!rootEl) return "";
    if (isInline) {
      return getLineRawText(rootEl).replace(/\n+/g, " ");
    }
    const lineOut = [];
    const ch = rootEl.childNodes || [];
    for (let i = 0; i < ch.length; i++) {
      const node = ch[i];
      if (!node) continue;
      if (node.nodeType === 3) {
        const rawTxt = cleanLiveText(node.nodeValue || "");
        if (rawTxt) lineOut.push(rawTxt);
        continue;
      }
      if (node.nodeType !== 1) continue;
      if (node.classList && node.classList.contains("cb-live-img-wrap")) {
        const src = String((node.dataset && node.dataset.imgSrc) || (node.getAttribute && node.getAttribute("data-img-src")) || "").trim();
        const alt = String((node.dataset && node.dataset.imgAlt) || (node.getAttribute && node.getAttribute("data-img-alt")) || "").replace(/\|/g, " ").trim();
        const w = Number((node.dataset && node.dataset.imgWidth) || (node.getAttribute && node.getAttribute("data-img-width")) || 0);
        const rawA = String((node.dataset && node.dataset.imgAlign) || (node.getAttribute && node.getAttribute("data-img-align")) || "left").trim().toLowerCase();
        const a = (rawA === "center" || rawA === "right") ? rawA : "left";
        if (src) {
          const metaParts = [alt];
          if (w > 0) metaParts.push(String(w));
          if (a !== "left") metaParts.push(a);
          lineOut.push(`![${metaParts.join("|")}](${src})`);
        }
        continue;
      }
      if (node.classList && node.classList.contains("cb-live-file-wrap")) {
        const url = String((node.dataset && node.dataset.fileUrl) || (node.getAttribute && node.getAttribute("data-file-url")) || "").trim();
        const name = String((node.dataset && node.dataset.fileName) || (node.getAttribute && node.getAttribute("data-file-name")) || "Файл").replace(/\|/g, " ").trim();
        const size = String((node.dataset && node.dataset.fileSize) || (node.getAttribute && node.getAttribute("data-file-size")) || "").replace(/\|/g, " ").trim();
        if (url) lineOut.push(`[file:${size ? `${name}|${size}` : name}](${url})`);
        continue;
      }
      if (node.classList && node.classList.contains("cb-live-code-wrap")) {
        const ta = node.querySelector ? node.querySelector('[data-cb-code-ta="1"]') : null;
        const sel = node.querySelector ? node.querySelector('[data-cb-code-lang="1"]') : null;
        const codeVal = ta ? String(ta.value || "") : String((node.dataset && node.dataset.codeText) || "");
        const langRaw = String((sel && sel.value) || (node.dataset && node.dataset.codeLang) || (node.getAttribute && node.getAttribute("data-code-lang")) || "auto").trim().toLowerCase();
        const fenceLang = (langRaw && langRaw !== "auto" && langRaw !== "text") ? langRaw : "";
        lineOut.push("```" + fenceLang + "\n" + codeVal + "\n```");
        continue;
      }
      if (node.getAttribute && node.getAttribute("contenteditable") === "false") continue;
      const tag = (node.tagName || "").toUpperCase();
      if (tag === "BR") {
        lineOut.push("");
        continue;
      }
      if (tag === "TABLE" || (node.classList && (node.classList.contains("cb-live-tbl-wrap") || node.classList.contains("qtbl-wrap")))) {
        const tbl = tag === "TABLE" ? node : (node.querySelector ? node.querySelector("table") : null);
        const tMd = tbl ? serializeTableElToMd(tbl) : "";
        if (tMd) lineOut.push(tMd);
        continue;
      }
      lineOut.push(getLineRawText(node).replace(/\r?\n/g, ""));
    }
    if (!lineOut.some((ln) => ln.trim().length > 0)) return "";
    return lineOut.join("\n");
  }

  function syncLiveMdElement(liveEl) {
    if (!liveEl || !liveEl.dataset) return;
    const isInline = liveEl.classList && liveEl.classList.contains("is-inline");
    const md = domToMarkdown(liveEl, isInline);
    liveEl.dataset.empty = md.trim() ? "0" : "1";
    const key = liveEl.dataset.taMdLive;
    if (key === "nsBody") state.newStep.body = md;
    else if (key === "nsPrompt") state.newStep.prompt = md;
    else if (key === "nsCalloutText") state.newStep.calloutText = md;
    else if (key === "nsBullet") {
      const bi = Number(liveEl.dataset.bulletIdx);
      if (Number.isInteger(bi) && bi >= 0) {
        if (!Array.isArray(state.newStep.bullets)) state.newStep.bullets = [];
        state.newStep.bullets[bi] = md;
      }
    }
    delete state.previewAttempts.__live__;
    scheduleStepAutoSave(false);
  }

  function resolveActiveMdTarget() {
    if (typeof document === "undefined") return null;
    const active = document.activeElement;
    if (active && active.closest && active.closest("#cb-lesson-form")) {
      if (active.dataset && active.dataset.taMdLive) {
        _lastMdFieldEl = active;
        return active;
      }
      if ((active.tagName === "TEXTAREA" || active.tagName === "INPUT") && active.dataset && MD_ELIGIBLE_INPUTS.has(active.dataset.taInput)) {
        _lastMdFieldEl = active;
        return active;
      }
    }
    if (_lastMdFieldEl && _lastMdFieldEl.isConnected && _lastMdFieldEl.closest("#cb-lesson-form")) {
      return _lastMdFieldEl;
    }
    return (
      document.querySelector('#cb-lesson-form [data-ta-md-live="nsBody"]') ||
      document.querySelector('#cb-lesson-form [data-ta-md-live="nsPrompt"]') ||
      document.querySelector('#cb-lesson-form [data-ta-input="nsBody"]') ||
      document.querySelector('#cb-lesson-form [data-ta-input="nsPrompt"]') ||
      document.querySelector('#cb-lesson-form [data-ta-input="nsCalloutText"]') ||
      null
    );
  }

  function findAncestorTagInRoot(node, rootEl, matchFn) {
    let cur = node;
    while (cur && cur !== rootEl) {
      if (cur.nodeType === 1 && matchFn(cur)) return cur;
      cur = cur.parentNode;
    }
    return null;
  }

  function getCaretOffsetsInEl(el) {
    if (!el || typeof window === "undefined" || typeof window.getSelection !== "function") return null;
    const sel = window.getSelection();
    if (!sel || !sel.rangeCount) return null;
    const range = sel.getRangeAt(0);
    if (!el.contains(range.startContainer) && range.startContainer !== el) return null;
    const calcOffset = (container, offset) => {
      if (container && container.nodeType === 1 && container.getAttribute && container.getAttribute("contenteditable") === "false") {
        return 0;
      }
      let total = 0;
      let done = false;
      const walk = (n) => {
        if (!n || done) return;
        if (n === container) {
          if (n.nodeType === 3) {
            total += cleanLiveText((n.nodeValue || "").slice(0, offset)).length;
            done = true;
            return;
          }
          if (n.nodeType === 1) {
            const ch = n.childNodes || [];
            const lim = Math.min(offset, ch.length);
            for (let i = 0; i < lim && !done; i++) walk(ch[i]);
            done = true;
            return;
          }
        }
        if (n.nodeType === 3) {
          total += cleanLiveText(n.nodeValue || "").length;
          return;
        }
        if (n.nodeType === 1) {
          if (n.getAttribute && n.getAttribute("contenteditable") === "false") return;
          if (n.classList && n.classList.contains("cb-tbl-bar")) return;
          const ch = n.childNodes || [];
          for (let i = 0; i < ch.length && !done; i++) walk(ch[i]);
        }
      };
      walk(el);
      return total;
    };
    const start = calcOffset(range.startContainer, range.startOffset);
    const end = range.collapsed ? start : calcOffset(range.endContainer, range.endOffset);
    return { start: Math.min(start, end), end: Math.max(start, end) };
  }

  function setCaretOffsetsInEl(el, startOff, endOff) {
    if (!el || typeof document === "undefined" || typeof window === "undefined" || typeof window.getSelection !== "function") return;
    const sel = window.getSelection();
    if (!sel) return;
    const s = Math.max(0, Number(startOff) || 0);
    const e = Math.max(s, endOff == null ? s : Number(endOff) || 0);
    const textNodes = [];
    const walk = (n) => {
      if (!n) return;
      if (n.nodeType === 3) { textNodes.push(n); return; }
      if (n.nodeType === 1) {
        if (n.getAttribute && n.getAttribute("contenteditable") === "false") return;
        const ch = n.childNodes || [];
        for (let i = 0; i < ch.length; i++) walk(ch[i]);
      }
    };
    walk(el);
    if (!textNodes.length) {
      const nr = document.createRange();
      let pos = 0;
      const ch = el.childNodes || [];
      while (pos < ch.length && ch[pos].nodeType === 1 && ch[pos].getAttribute && ch[pos].getAttribute("contenteditable") === "false") {
        pos++;
      }
      nr.setStart(el, pos);
      nr.collapse(true);
      sel.removeAllRanges();
      sel.addRange(nr);
      return;
    }
    const resolvePos = (targetOff, preferEnd) => {
      let acc = 0;
      for (let i = 0; i < textNodes.length; i++) {
        const tn = textNodes[i];
        const len = cleanLiveText(tn.nodeValue || "").length;
        if (preferEnd ? (targetOff <= acc + len) : (targetOff < acc + len || i === textNodes.length - 1)) {
          const local = Math.max(0, Math.min(len, targetOff - acc));
          return { node: tn, offset: local };
        }
        acc += len;
      }
      const last = textNodes[textNodes.length - 1];
      return { node: last, offset: (last.nodeValue || "").length };
    };
    const p1 = resolvePos(s, s > 0 && s === e);
    const p2 = s === e ? p1 : resolvePos(e, true);
    const nr = document.createRange();
    try {
      nr.setStart(p1.node, p1.offset);
      nr.setEnd(p2.node, p2.offset);
    } catch (err) {
      nr.selectNodeContents(el);
      nr.collapse(false);
    }
    sel.removeAllRanges();
    sel.addRange(nr);
  }

  function findActiveLineEl(liveEl, node) {
    if (!liveEl || !node) return null;
    if (node === liveEl) {
      return liveEl.querySelector ? (liveEl.querySelector(".cb-md-line") || null) : null;
    }
    return findAncestorTagInRoot(node, liveEl, (el) => el.parentNode === liveEl && el.classList && el.classList.contains("cb-md-line"));
  }

  function updateActiveObsidianLines() {
    if (typeof document === "undefined" || typeof document.querySelectorAll !== "function") return;
    const allLines = document.querySelectorAll(".cb-md-live .cb-md-line.is-active-line, .cb-md-live.is-inline.is-active-line");
    const active = document.activeElement;
    const liveEl = active && active.closest ? active.closest("[data-ta-md-live]") : null;
    const sel = typeof window !== "undefined" && typeof window.getSelection === "function" ? window.getSelection() : null;
    const nextActive = new Set();

    if (liveEl && sel && sel.rangeCount) {
      const range = sel.getRangeAt(0);
      if (liveEl.contains(range.commonAncestorContainer) || range.commonAncestorContainer === liveEl) {
        if (liveEl.classList && liveEl.classList.contains("is-inline")) {
          nextActive.add(liveEl);
        } else if (!findAncestorTagInRoot(range.startContainer, liveEl, (el) => el.classList && el.classList.contains("cb-live-tbl-wrap"))) {
          const lineA = findActiveLineEl(liveEl, range.startContainer);
          const lineB = findActiveLineEl(liveEl, range.endContainer);
          const children = Array.from(liveEl.children || []).filter((c) => c.classList && c.classList.contains("cb-md-line"));
          const iA = lineA ? children.indexOf(lineA) : -1;
          const iB = lineB ? children.indexOf(lineB) : iA;
          if (iA >= 0) {
            const lo = Math.min(iA, iB >= 0 ? iB : iA);
            const hi = Math.max(iA, iB >= 0 ? iB : iA);
            for (let idx = lo; idx <= hi; idx++) nextActive.add(children[idx]);
          } else if (range.startContainer === liveEl && children[range.startOffset]) {
            nextActive.add(children[range.startOffset]);
          }
        }
      }
    }

    allLines.forEach((el) => {
      if (!nextActive.has(el)) el.classList.remove("is-active-line");
    });
    nextActive.forEach((el) => {
      el.classList.add("is-active-line");
    });
  }

  function isLineInsideFence(liveEl, targetLine) {
    if (!liveEl || !targetLine) return false;
    let inFence = false;
    const ch = Array.from(liveEl.children || []);
    for (let i = 0; i < ch.length; i++) {
      const c = ch[i];
      if (!c.classList || !c.classList.contains("cb-md-line")) continue;
      const raw = getLineRawText(c);
      const isFenceMarker = /^```/.test(raw.trim());
      if (c === targetLine) return inFence || isFenceMarker;
      if (isFenceMarker) inFence = !inFence;
    }
    return false;
  }

  function renderSingleObsidianLine(lineEl, rawText, keepActive, inFence) {
    if (!lineEl) return false;
    const meta = renderObsidianLineMeta(rawText, inFence);
    const wasFolded = !!(lineEl.dataset && lineEl.dataset.folded === "1");
    const isHeading = /\bis-h[1-6]\b/.test(meta.cls);
    const nextCls = meta.cls + (keepActive ? " is-active-line" : "") + (isHeading && wasFolded ? " is-folded" : "");
    let changed = false;
    if (lineEl.className !== nextCls) {
      lineEl.className = nextCls;
      changed = true;
    }
    if (!isHeading && lineEl.dataset && lineEl.dataset.folded !== undefined) {
      delete lineEl.dataset.folded;
    }
    if (lineEl.innerHTML !== meta.html) {
      lineEl.innerHTML = meta.html;
      changed = true;
    }
    if (isHeading && wasFolded && lineEl.querySelector) {
      const btn = lineEl.querySelector(".cb-md-fold-btn");
      if (btn) btn.setAttribute("aria-expanded", "false");
    }
    return changed;
  }

  function refreshObsidianCodeBlocks() {
    // Live code blocks use self-contained .cb-live-code-wrap widgets synced per input/change.
  }

  function insertLiveCodeBlockReplacingLine(liveEl, lineEl, explicitLang, initialCode) {
    if (!liveEl || typeof document === "undefined") return null;
    const tmp = document.createElement("div");
    tmp.innerHTML = renderLiveCodeWrapFromMd(initialCode || "", explicitLang || "");
    const wrap = tmp.firstElementChild;
    if (!wrap) return null;
    if (lineEl && lineEl.parentNode === liveEl) {
      liveEl.replaceChild(wrap, lineEl);
    } else {
      liveEl.appendChild(wrap);
    }
    if (!wrap.nextElementSibling || !wrap.nextElementSibling.classList || !wrap.nextElementSibling.classList.contains("cb-md-line")) {
      const afterLine = document.createElement("div");
      afterLine.className = "cb-md-line";
      afterLine.innerHTML = "<br>";
      if (wrap.nextSibling) liveEl.insertBefore(afterLine, wrap.nextSibling);
      else liveEl.appendChild(afterLine);
    }
    syncObsidianFolds(liveEl);
    updateActiveObsidianLines();
    syncLiveMdElement(liveEl);
    updateMdToolbarActiveState();
    const ta = wrap.querySelector ? wrap.querySelector('[data-cb-code-ta="1"]') : null;
    if (ta && typeof ta.focus === "function") {
      try {
        ta.focus({ preventScroll: true });
        if (typeof ta.setSelectionRange === "function") {
          const pos = String(ta.value || "").length;
          ta.setSelectionRange(pos, pos);
        }
      } catch (err) { /* ignore */ }
    }
    return wrap;
  }

  function deleteObsidianCodeBlock(btnEl) {
    if (!btnEl || !btnEl.closest) return;
    const wrap = btnEl.closest(".cb-live-code-wrap");
    const liveEl = btnEl.closest("[data-ta-md-live]");
    if (!wrap || !liveEl) return;
    const prev = wrap.previousElementSibling;
    const next = wrap.nextElementSibling;
    wrap.remove();
    if (!liveEl.children.length) {
      liveEl.innerHTML = '<div class="cb-md-line"><br></div>';
    }
    const target = (prev && prev.classList && prev.classList.contains("cb-md-line") ? prev : null)
      || (next && next.classList && next.classList.contains("cb-md-line") ? next : null)
      || (liveEl.querySelector && liveEl.querySelector(".cb-md-line"));
    if (target) {
      const len = getLineRawText(target).length;
      setCaretOffsetsInEl(target, len, len);
    }
    syncObsidianFolds(liveEl);
    updateActiveObsidianLines();
    syncLiveMdElement(liveEl);
    updateMdToolbarActiveState();
  }

  function handleLiveCodeTaKeyDown(e, ta) {
    if (!e || !ta) return false;
    const wrap = ta.closest ? ta.closest(".cb-live-code-wrap") : null;
    const liveEl = wrap && wrap.closest ? wrap.closest("[data-ta-md-live]") : null;
    if (!wrap || !liveEl) return false;
    const val = String(ta.value || "");
    const start = typeof ta.selectionStart === "number" ? ta.selectionStart : val.length;
    const end = typeof ta.selectionEnd === "number" ? ta.selectionEnd : val.length;

    if (e.key === "Tab") {
      e.preventDefault();
      if (start === end && !e.shiftKey) {
        ta.value = val.slice(0, start) + "  " + val.slice(end);
        if (typeof ta.setSelectionRange === "function") ta.setSelectionRange(start + 2, start + 2);
      } else {
        const lineStart = val.lastIndexOf("\n", start - 1) + 1;
        const lineEndRaw = val.indexOf("\n", end);
        const lineEnd = lineEndRaw === -1 ? val.length : lineEndRaw;
        const chunk = val.slice(lineStart, lineEnd);
        const lines = chunk.split("\n");
        let deltaFirst = 0;
        let deltaTotal = 0;
        const nextLines = lines.map((ln, idx) => {
          if (e.shiftKey) {
            const cut = ln.startsWith("  ") ? 2 : (ln.startsWith("\t") || ln.startsWith(" ") ? 1 : 0);
            if (idx === 0) deltaFirst = -cut;
            deltaTotal -= cut;
            return ln.slice(cut);
          }
          if (idx === 0) deltaFirst = 2;
          deltaTotal += 2;
          return "  " + ln;
        });
        ta.value = val.slice(0, lineStart) + nextLines.join("\n") + val.slice(lineEnd);
        if (typeof ta.setSelectionRange === "function") {
          ta.setSelectionRange(Math.max(lineStart, start + deltaFirst), Math.max(lineStart, end + deltaTotal));
        }
      }
      syncLiveCodeWrap(wrap);
      syncLiveMdElement(liveEl);
      return true;
    }

    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
      e.preventDefault();
      let next = wrap.nextElementSibling;
      if (!next || !next.classList || !next.classList.contains("cb-md-line")) {
        next = document.createElement("div");
        next.className = "cb-md-line";
        next.innerHTML = "<br>";
        if (wrap.nextSibling) liveEl.insertBefore(next, wrap.nextSibling);
        else liveEl.appendChild(next);
      }
      if (typeof liveEl.focus === "function") liveEl.focus({ preventScroll: true });
      setCaretOffsetsInEl(next, 0, 0);
      updateActiveObsidianLines();
      return true;
    }

    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      const lineStart = val.lastIndexOf("\n", start - 1) + 1;
      const curLineBefore = val.slice(lineStart, start);
      const baseIndent = (/^[ \t]*/.exec(curLineBefore) || [""])[0];
      const extraIndent = /[:{]\s*$/.test(curLineBefore) ? "  " : "";
      const ins = "\n" + baseIndent + extraIndent;
      ta.value = val.slice(0, start) + ins + val.slice(end);
      const pos = start + ins.length;
      if (typeof ta.setSelectionRange === "function") ta.setSelectionRange(pos, pos);
      syncLiveCodeWrap(wrap);
      syncLiveMdElement(liveEl);
      return true;
    }

    if (e.key === "Backspace" && !val && start === 0 && end === 0) {
      e.preventDefault();
      deleteObsidianCodeBlock(ta);
      if (typeof liveEl.focus === "function") liveEl.focus({ preventScroll: true });
      return true;
    }

    if (e.key === "ArrowDown" && start === end && !val.slice(end).includes("\n")) {
      e.preventDefault();
      let next = wrap.nextElementSibling;
      if (!next || !next.classList || !next.classList.contains("cb-md-line")) {
        next = document.createElement("div");
        next.className = "cb-md-line";
        next.innerHTML = "<br>";
        if (wrap.nextSibling) liveEl.insertBefore(next, wrap.nextSibling);
        else liveEl.appendChild(next);
      }
      if (typeof liveEl.focus === "function") liveEl.focus({ preventScroll: true });
      setCaretOffsetsInEl(next, 0, 0);
      updateActiveObsidianLines();
      return true;
    }

    if (e.key === "ArrowUp" && start === end && !val.slice(0, start).includes("\n")) {
      const prev = wrap.previousElementSibling;
      if (prev && prev.classList && prev.classList.contains("cb-md-line")) {
        e.preventDefault();
        if (typeof liveEl.focus === "function") liveEl.focus({ preventScroll: true });
        const len = getLineRawText(prev).length;
        setCaretOffsetsInEl(prev, len, len);
        updateActiveObsidianLines();
        return true;
      }
    }

    return false;
  }

  function copyObsidianCodeBlock(btnEl) {
    if (!btnEl || !btnEl.closest) return;
    let text = "";
    const wrap = btnEl.closest(".cb-live-code-wrap");
    if (wrap) {
      const ta = wrap.querySelector ? wrap.querySelector('[data-cb-code-ta="1"]') : null;
      text = ta ? String(ta.value || "") : "";
    } else {
      const openLine = btnEl.closest(".cb-md-line.is-code-open");
      if (!openLine) return;
      const codeLines = [];
      let cur = openLine.nextElementSibling;
      while (cur && cur.classList && cur.classList.contains("cb-md-line") && cur.classList.contains("is-code-body")) {
        codeLines.push(getLineRawText(cur));
        cur = cur.nextElementSibling;
      }
      text = codeLines.join("\n");
    }
    const markCopied = () => {
      btnEl.textContent = "Скопировано ✓";
      btnEl.classList.add("is-copied");
      setTimeout(() => {
        btnEl.textContent = "Скопировать";
        btnEl.classList.remove("is-copied");
      }, 1600);
    };
    if (typeof navigator !== "undefined" && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      navigator.clipboard.writeText(text).then(markCopied).catch(() => {});
    } else if (typeof document !== "undefined") {
      try {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
        markCopied();
      } catch (err) { /* ignore */ }
    }
  }

  function normalizeLiveChildren(liveEl) {
    if (!liveEl || (liveEl.classList && liveEl.classList.contains("is-inline")) || typeof document === "undefined") return;
    const children = Array.from(liveEl.childNodes || []);
    for (let i = 0; i < children.length; i++) {
      const ch = children[i];
      if (ch.nodeType === 3) {
        const txt = cleanLiveText(ch.nodeValue || "");
        if (!txt) { liveEl.removeChild(ch); continue; }
        const div = document.createElement("div");
        const meta = renderObsidianLineMeta(txt, false);
        div.className = `${meta.cls} is-active-line`;
        div.innerHTML = meta.html;
        liveEl.replaceChild(div, ch);
        setCaretOffsetsInEl(div, txt.length, txt.length);
      } else if (ch.nodeType === 1) {
        if (ch.classList && (ch.classList.contains("cb-md-line") || ch.classList.contains("cb-live-tbl-wrap") || ch.classList.contains("cb-live-img-wrap") || ch.classList.contains("cb-live-file-wrap") || ch.classList.contains("cb-live-code-wrap"))) continue;
        const txt = getLineRawText(ch);
        const div = document.createElement("div");
        const meta = renderObsidianLineMeta(txt, false);
        div.className = `${meta.cls} is-active-line`;
        div.innerHTML = meta.html;
        liveEl.replaceChild(div, ch);
      }
    }
    if (!liveEl.children.length) {
      liveEl.innerHTML = '<div class="cb-md-line is-active-line"><br></div>';
    }
  }

  function updateMdToolbarActiveState() {
    if (typeof document === "undefined" || typeof window === "undefined" || typeof window.getSelection !== "function") return;
    const form = document.getElementById("cb-lesson-form");
    if (!form || !form.querySelectorAll) return;
    const liveEl = resolveActiveMdTarget();
    const sel = window.getSelection();
    const anchor = sel && sel.rangeCount ? sel.anchorNode : null;
    const active = document.activeElement;
    const inLive = liveEl && form.contains(liveEl) && (!active || active === liveEl || active === document.body || form.contains(active));
    const map = { bold: false, italic: false, underline: false, strike: false, code: false, heading: false, quote: false, ulist: false };
    let activeHeadingLevel = 0;
    if (inLive && anchor) {
      map.bold = !!findAncestorTagInRoot(anchor, liveEl, (el) => /^(B|STRONG)$/.test(el.tagName) || (el.classList && el.classList.contains("cb-md-seg") && el.classList.contains("is-bold")));
      map.italic = !!findAncestorTagInRoot(anchor, liveEl, (el) => /^(I|EM)$/.test(el.tagName) || (el.classList && el.classList.contains("cb-md-seg") && el.classList.contains("is-i")));
      map.underline = !!findAncestorTagInRoot(anchor, liveEl, (el) => el.tagName === "U" || (el.classList && el.classList.contains("cb-md-seg") && el.classList.contains("is-u")));
      map.strike = !!findAncestorTagInRoot(anchor, liveEl, (el) => /^(S|STRIKE|DEL)$/.test(el.tagName) || (el.classList && el.classList.contains("cb-md-seg") && el.classList.contains("is-s")));
      map.code = !!findAncestorTagInRoot(anchor, liveEl, (el) => el.tagName === "CODE" || (el.classList && el.classList.contains("cb-md-seg") && el.classList.contains("is-code")));
      const lineEl = findActiveLineEl(liveEl, anchor);
      if (lineEl && lineEl.classList) {
        activeHeadingLevel = getHeadingLevelOfEl(lineEl);
        map.heading = activeHeadingLevel > 0;
        map.quote = lineEl.classList.contains("is-quote");
        map.ulist = lineEl.classList.contains("is-ul");
      }
    }
    Object.keys(map).forEach((k) => {
      form.querySelectorAll(`.cb-md-btn[data-fmt="${k}"]`).forEach((btn) => {
        const forceOpen = k === "heading" && state.mdPopover === "heading";
        btn.classList.toggle("is-on", !!map[k] || forceOpen);
        if (k === "heading") {
          const lbl = btn.querySelector ? btn.querySelector(".cb-md-h-lbl") : null;
          if (lbl) lbl.textContent = activeHeadingLevel > 0 ? `H${activeHeadingLevel}` : "H";
        }
      });
    });
    if (form.querySelectorAll) {
      form.querySelectorAll(".cb-md-h-opt[data-level]").forEach((opt) => {
        opt.classList.toggle("is-on", Number(opt.dataset.level) === activeHeadingLevel);
      });
    }
  }

  function ensureSelectionInLiveEl(liveEl) {
    if (!liveEl || typeof window === "undefined" || typeof window.getSelection !== "function") return null;
    if (typeof liveEl.focus === "function") liveEl.focus();
    const sel = window.getSelection();
    if (!sel) return null;
    if (!sel.rangeCount || (!liveEl.contains(sel.getRangeAt(0).commonAncestorContainer) && sel.getRangeAt(0).commonAncestorContainer !== liveEl)) {
      const r = document.createRange();
      const targetLine = liveEl.querySelector && (liveEl.querySelector(".cb-md-line") || liveEl);
      r.selectNodeContents(targetLine || liveEl);
      r.collapse(false);
      sel.removeAllRanges();
      sel.addRange(r);
    }
    return sel;
  }

  function applyLiveMarkdownFormat(liveEl, fmt, arg) {
    const sel = ensureSelectionInLiveEl(liveEl);
    if (!sel || !sel.rangeCount || typeof document === "undefined") return;
    const range = sel.getRangeAt(0);
    const isInlineOnly = liveEl.classList && liveEl.classList.contains("is-inline");

    if (fmt === "table") {
      if (isInlineOnly) return;
      const wrap = document.createElement("div");
      wrap.className = "qtbl-wrap cb-live-tbl-wrap";
      wrap.dataset.liveTbl = "1";
      wrap.innerHTML = `${TBL_BAR_HTML}<table class="qtbl"><thead><tr><th>Колонка 1</th><th>Колонка 2</th></tr></thead><tbody><tr><td>Значение 1</td><td>Значение 2</td></tr></tbody></table>`;
      const block = findAncestorTagInRoot(range.startContainer, liveEl, (el) => el.parentNode === liveEl);
      if (block && block.nextSibling) liveEl.insertBefore(wrap, block.nextSibling);
      else liveEl.appendChild(wrap);
      const afterLine = document.createElement("div");
      afterLine.className = "cb-md-line";
      afterLine.innerHTML = "<br>";
      if (wrap.nextSibling) liveEl.insertBefore(afterLine, wrap.nextSibling);
      else liveEl.appendChild(afterLine);
      const firstTh = wrap.querySelector("th");
      if (firstTh) {
        const nr = document.createRange();
        nr.selectNodeContents(firstTh);
        sel.removeAllRanges();
        sel.addRange(nr);
      }
      updateActiveObsidianLines();
      syncLiveMdElement(liveEl);
      updateMdToolbarActiveState();
      return;
    }

    if (fmt === "heading" || fmt === "quote" || fmt === "ulist") {
      if (isInlineOnly) return;
      if (findAncestorTagInRoot(range.startContainer, liveEl, (el) => el.tagName === "TABLE" || (el.classList && el.classList.contains("cb-live-tbl-wrap")))) {
        return;
      }
      let lineEl = findActiveLineEl(liveEl, range.startContainer);
      if (!lineEl) {
        normalizeLiveChildren(liveEl);
        lineEl = liveEl.querySelector(".cb-md-line");
      }
      if (!lineEl) return;
      const offsets = getCaretOffsetsInEl(lineEl) || { start: 0, end: 0 };
      const raw = getLineRawText(lineEl);
      let nextRaw = "";
      let delta = 0;
      if (fmt === "heading") {
        const curM = /^(#{1,6})(\s+)/.exec(raw);
        const curLvl = curM ? curM[1].length : 0;
        const curPrefLen = curM ? curM[0].length : 0;
        const reqLvl = (arg == null) ? -1 : Number(arg);
        if (reqLvl === 0 || (reqLvl < 0 && curLvl > 0) || (reqLvl > 0 && curLvl === reqLvl)) {
          nextRaw = raw.slice(curPrefLen);
          delta = -curPrefLen;
        } else {
          const targetLvl = (reqLvl >= 1 && reqLvl <= 6) ? reqLvl : 3;
          const prefix = "#".repeat(targetLvl) + " ";
          nextRaw = prefix + raw.slice(curPrefLen);
          delta = prefix.length - curPrefLen;
        }
      } else {
        const prefix = fmt === "quote" ? "> " : "- ";
        if (fmt === "quote" && /^>\s?/.test(raw)) {
          const m = /^(>\s?)/.exec(raw);
          nextRaw = raw.slice(m[1].length);
          delta = -m[1].length;
        } else if (fmt === "ulist" && /^[-•]\s+/.test(raw)) {
          const m = /^([-•]\s+)/.exec(raw);
          nextRaw = raw.slice(m[1].length);
          delta = -m[1].length;
        } else {
          nextRaw = prefix + raw;
          delta = prefix.length;
        }
      }
      renderSingleObsidianLine(lineEl, nextRaw, true, false);
      syncObsidianFolds(liveEl);
      setCaretOffsetsInEl(lineEl, Math.max(0, offsets.start + delta), Math.max(0, offsets.end + delta));
      updateActiveObsidianLines();
      syncLiveMdElement(liveEl);
      updateMdToolbarActiveState();
      return;
    }

    const tokMap = {
      bold: ["**", "**", "жирный текст"],
      italic: ["*", "*", "курсив"],
      underline: ["++", "++", "подчёркнутый"],
      strike: ["~~", "~~", "зачёркнутый"],
      code: ["`", "`", "код"],
      color: [`{c:${arg || "blue"}}`, "{/c}", "цветной текст"],
      bg: [`{bg:${arg || "yellow"}}`, "{/bg}", "выделенный текст"]
    }[fmt];
    if (!tokMap) return;
    const [openTok, closeTok, placeholder] = tokMap;
    const targetBox = isInlineOnly ? liveEl : (findActiveLineEl(liveEl, range.startContainer) || (liveEl.querySelector && liveEl.querySelector(".cb-md-line")));
    if (!targetBox) return;
    const offsets = getCaretOffsetsInEl(targetBox) || { start: getLineRawText(targetBox).length, end: getLineRawText(targetBox).length };
    const raw = getLineRawText(targetBox);
    const s = Math.max(0, Math.min(raw.length, offsets.start));
    const e = Math.max(s, Math.min(raw.length, offsets.end));
    if (fmt === "code" && !isInlineOnly && s === e && !raw.trim()) {
      insertLiveCodeBlockReplacingLine(liveEl, targetBox, "", "");
      return;
    }
    const selectedTxt = raw.slice(s, e);
    let nextRaw = "";
    let ns = s;
    let ne = e;

    if (selectedTxt && selectedTxt.startsWith(openTok) && selectedTxt.endsWith(closeTok) && selectedTxt.length > openTok.length + closeTok.length) {
      const inner = selectedTxt.slice(openTok.length, selectedTxt.length - closeTok.length);
      nextRaw = raw.slice(0, s) + inner + raw.slice(e);
      ns = s;
      ne = s + inner.length;
    } else if (s >= openTok.length && raw.slice(s - openTok.length, s) === openTok && raw.slice(e, e + closeTok.length) === closeTok) {
      nextRaw = raw.slice(0, s - openTok.length) + selectedTxt + raw.slice(e + closeTok.length);
      ns = s - openTok.length;
      ne = ns + selectedTxt.length;
    } else {
      const inner = selectedTxt || placeholder;
      nextRaw = raw.slice(0, s) + openTok + inner + closeTok + raw.slice(e);
      ns = s + openTok.length;
      ne = ns + inner.length;
    }

    if (isInlineOnly) {
      targetBox.innerHTML = nextRaw ? formatObsidianInlineHTML(nextRaw) : "";
    } else {
      renderSingleObsidianLine(targetBox, nextRaw, true, isLineInsideFence(liveEl, targetBox));
    }
    setCaretOffsetsInEl(targetBox, ns, ne);
    updateActiveObsidianLines();
    syncLiveMdElement(liveEl);
    updateMdToolbarActiveState();
  }

  function handleLiveMarkdownInput(liveEl) {
    if (!liveEl || _isMdComposing) return;
    const sel = typeof window !== "undefined" && typeof window.getSelection === "function" ? window.getSelection() : null;
    const anchor = sel && sel.rangeCount ? sel.anchorNode : null;
    if (anchor && findAncestorTagInRoot(anchor, liveEl, (el) => el.classList && el.classList.contains("cb-live-tbl-wrap"))) {
      syncLiveMdElement(liveEl);
      updateMdToolbarActiveState();
      return;
    }
    const isInline = liveEl.classList && liveEl.classList.contains("is-inline");
    if (isInline) {
      const offsets = getCaretOffsetsInEl(liveEl);
      const raw = getLineRawText(liveEl);
      const nextHtml = raw ? formatObsidianInlineHTML(raw) : "";
      if (liveEl.innerHTML !== nextHtml) {
        liveEl.innerHTML = nextHtml;
        if (offsets) setCaretOffsetsInEl(liveEl, offsets.start, offsets.end);
      }
      updateActiveObsidianLines();
      syncLiveMdElement(liveEl);
      updateMdToolbarActiveState();
      return;
    }
    normalizeLiveChildren(liveEl);
    const curSel = typeof window !== "undefined" && typeof window.getSelection === "function" ? window.getSelection() : null;
    const curAnchor = curSel && curSel.rangeCount ? curSel.anchorNode : null;
    const lineEl = findActiveLineEl(liveEl, curAnchor);
    if (lineEl) {
      const offsets = getCaretOffsetsInEl(lineEl);
      const raw = getLineRawText(lineEl);
      const fenceSpaceMatch = /^```([a-zA-Z0-9+#.-]*)\s$/.exec(raw);
      if (fenceSpaceMatch) {
        insertLiveCodeBlockReplacingLine(liveEl, lineEl, fenceSpaceMatch[1], "");
        return;
      }
      const changed = renderSingleObsidianLine(lineEl, raw, true, false);
      if (changed && offsets) {
        setCaretOffsetsInEl(lineEl, offsets.start, offsets.end);
      }
    }
    syncObsidianFolds(liveEl);
    updateActiveObsidianLines();
    syncLiveMdElement(liveEl);
    updateMdToolbarActiveState();
  }

  function handleLiveMarkdownKeyDown(e, liveEl) {
    if (!e || !liveEl || e.isComposing || _isMdComposing) return false;
    const isInline = liveEl.classList && liveEl.classList.contains("is-inline");
    if (isInline) {
      if (e.key === "Enter") {
        e.preventDefault();
        return true;
      }
      return false;
    }
    const sel = typeof window !== "undefined" && typeof window.getSelection === "function" ? window.getSelection() : null;
    if (!sel || !sel.rangeCount) return false;
    const range = sel.getRangeAt(0);
    if (findAncestorTagInRoot(range.startContainer, liveEl, (el) => el.classList && el.classList.contains("cb-live-tbl-wrap"))) {
      return false;
    }
    if (e.key !== "Enter" && e.key !== "Backspace" && e.key !== "Delete") return false;
    const lineEl = findActiveLineEl(liveEl, range.startContainer);
    if (!lineEl) return false;
    const offsets = getCaretOffsetsInEl(lineEl);
    if (!offsets) return false;

    if (e.key === "Enter" && !e.shiftKey) {
      if (range.startContainer !== range.endContainer && findActiveLineEl(liveEl, range.endContainer) !== lineEl) return false;
      e.preventDefault();
      _suppressMdEnterUntil = Date.now() + 80;
      const raw = getLineRawText(lineEl);
      const fenceEnterMatch = /^```([a-zA-Z0-9+#.-]*)$/.exec(raw.trim());
      if (fenceEnterMatch && offsets.start === offsets.end && offsets.end >= raw.length) {
        insertLiveCodeBlockReplacingLine(liveEl, lineEl, fenceEnterMatch[1], "");
        return true;
      }
      const before = raw.slice(0, offsets.start);
      let after = raw.slice(offsets.end);
      let newCaretOff = 0;

      const ulM = /^([-•]\s+)(.*)$/.exec(raw);
      const olM = /^(\d+)(\.\s+)(.*)$/.exec(raw);
      if (ulM && !ulM[2].trim() && offsets.start === raw.length && !after) {
        renderSingleObsidianLine(lineEl, "", true, false);
        setCaretOffsetsInEl(lineEl, 0, 0);
        updateActiveObsidianLines();
        syncLiveMdElement(liveEl);
        updateMdToolbarActiveState();
        return true;
      }
      if (olM && !olM[3].trim() && offsets.start === raw.length && !after) {
        renderSingleObsidianLine(lineEl, "", true, false);
        setCaretOffsetsInEl(lineEl, 0, 0);
        updateActiveObsidianLines();
        syncLiveMdElement(liveEl);
        updateMdToolbarActiveState();
        return true;
      }
      if (ulM && offsets.start >= ulM[1].length) {
        after = ulM[1] + after;
        newCaretOff = ulM[1].length;
      } else if (olM && offsets.start >= (olM[1].length + olM[2].length)) {
        const nextPrefix = `${Number(olM[1]) + 1}${olM[2]}`;
        after = nextPrefix + after;
        newCaretOff = nextPrefix.length;
      }

      if (lineEl.dataset && lineEl.dataset.folded === "1") {
        lineEl.dataset.folded = "0";
      }
      renderSingleObsidianLine(lineEl, before, false, isLineInsideFence(liveEl, lineEl));
      const newLine = document.createElement("div");
      if (lineEl.nextSibling) liveEl.insertBefore(newLine, lineEl.nextSibling);
      else liveEl.appendChild(newLine);
      renderSingleObsidianLine(newLine, after, true, isLineInsideFence(liveEl, newLine));
      refreshObsidianCodeBlocks(liveEl);
      syncObsidianFolds(liveEl);
      setCaretOffsetsInEl(newLine, newCaretOff, newCaretOff);
      updateActiveObsidianLines();
      syncLiveMdElement(liveEl);
      updateMdToolbarActiveState();
      return true;
    }

    if (e.key === "Backspace" && offsets.start === 0 && offsets.end === 0 && !e.metaKey && !e.ctrlKey && !e.altKey) {
      const prev = lineEl.previousElementSibling;
      if (!prev || !prev.classList || !prev.classList.contains("cb-md-line")) return false;
      e.preventDefault();
      const prevRaw = getLineRawText(prev);
      const curRaw = getLineRawText(lineEl);
      const joinOff = prevRaw.length;
      lineEl.remove();
      renderSingleObsidianLine(prev, prevRaw + curRaw, true, isLineInsideFence(liveEl, prev));
      refreshObsidianCodeBlocks(liveEl);
      syncObsidianFolds(liveEl);
      setCaretOffsetsInEl(prev, joinOff, joinOff);
      updateActiveObsidianLines();
      syncLiveMdElement(liveEl);
      updateMdToolbarActiveState();
      return true;
    }

    if (e.key === "Delete" && offsets.start === offsets.end && !e.metaKey && !e.ctrlKey && !e.altKey) {
      const curRaw = getLineRawText(lineEl);
      if (offsets.end !== curRaw.length) return false;
      const next = lineEl.nextElementSibling;
      if (!next || !next.classList || !next.classList.contains("cb-md-line")) return false;
      e.preventDefault();
      const nextRaw = getLineRawText(next);
      next.remove();
      renderSingleObsidianLine(lineEl, curRaw + nextRaw, true, isLineInsideFence(liveEl, lineEl));
      refreshObsidianCodeBlocks(liveEl);
      syncObsidianFolds(liveEl);
      setCaretOffsetsInEl(lineEl, curRaw.length, curRaw.length);
      updateActiveObsidianLines();
      syncLiveMdElement(liveEl);
      updateMdToolbarActiveState();
      return true;
    }

    return false;
  }

  function handleLiveMarkdownPaste(liveEl, txt) {
    if (!liveEl || typeof document === "undefined") return;
    const isInline = liveEl.classList && liveEl.classList.contains("is-inline");
    if (isInline) {
      const clean = String(txt || "").replace(/\r?\n/g, " ");
      const offsets = getCaretOffsetsInEl(liveEl) || { start: getLineRawText(liveEl).length, end: getLineRawText(liveEl).length };
      const raw = getLineRawText(liveEl);
      const nextRaw = raw.slice(0, offsets.start) + clean + raw.slice(offsets.end);
      liveEl.innerHTML = nextRaw ? formatObsidianInlineHTML(nextRaw) : "";
      const pos = offsets.start + clean.length;
      setCaretOffsetsInEl(liveEl, pos, pos);
      updateActiveObsidianLines();
      syncLiveMdElement(liveEl);
      updateMdToolbarActiveState();
      return;
    }
    const sel = typeof window !== "undefined" && typeof window.getSelection === "function" ? window.getSelection() : null;
    const anchor = sel && sel.rangeCount ? sel.anchorNode : null;
    if (anchor && findAncestorTagInRoot(anchor, liveEl, (el) => el.classList && el.classList.contains("cb-live-tbl-wrap"))) {
      try {
        if (typeof document.execCommand === "function") document.execCommand("insertText", false, String(txt || "").replace(/\r?\n/g, " "));
      } catch (err) { /* ignore */ }
      syncLiveMdElement(liveEl);
      return;
    }
    const normTxt = String(txt || "").replace(/\r\n?/g, "\n");
    const lineEl = (anchor && findActiveLineEl(liveEl, anchor)) || (liveEl.querySelector && liveEl.querySelector(".cb-md-line"));
    if (!lineEl) return;
    const offsets = getCaretOffsetsInEl(lineEl) || { start: 0, end: 0 };
    const raw = getLineRawText(lineEl);
    const before = raw.slice(0, offsets.start);
    const after = raw.slice(offsets.end);
    const pastedLines = normTxt.split("\n");
    if (pastedLines.length === 1 && !/\|/.test(normTxt)) {
      const nextRaw = before + pastedLines[0] + after;
      renderSingleObsidianLine(lineEl, nextRaw, true, isLineInsideFence(liveEl, lineEl));
      const pos = before.length + pastedLines[0].length;
      setCaretOffsetsInEl(lineEl, pos, pos);
      updateActiveObsidianLines();
      syncLiveMdElement(liveEl);
      updateMdToolbarActiveState();
      return;
    }
    const combined = [before + pastedLines[0], ...pastedLines.slice(1, -1), (pastedLines.length > 1 ? pastedLines[pastedLines.length - 1] : "") + after];
    if (pastedLines.length === 1) combined.length = 1;
    const fragHtml = markdownToEditableHTML(combined.join("\n"), false);
    const tmp = document.createElement("div");
    tmp.innerHTML = fragHtml;
    const inserted = Array.from(tmp.childNodes || []);
    if (!inserted.length) return;
    let cursorTarget = inserted[inserted.length - 1];
    inserted.forEach((node) => {
      liveEl.insertBefore(node, lineEl);
    });
    liveEl.removeChild(lineEl);
    if (cursorTarget && cursorTarget.classList && cursorTarget.classList.contains("cb-md-line")) {
      const cLen = Math.max(0, getLineRawText(cursorTarget).length - after.length);
      cursorTarget.classList.add("is-active-line");
      setCaretOffsetsInEl(cursorTarget, cLen, cLen);
    }
    refreshObsidianCodeBlocks(liveEl);
    syncObsidianFolds(liveEl);
    updateActiveObsidianLines();
    syncLiveMdElement(liveEl);
    updateMdToolbarActiveState();
  }

  function mutateLiveTable(btnEl, kind) {
    if (!btnEl || !btnEl.closest) return;
    const wrap = btnEl.closest(".cb-live-tbl-wrap");
    const liveEl = btnEl.closest("[data-ta-md-live]");
    if (!wrap || !liveEl) return;
    const tbl = wrap.querySelector("table");
    if (!tbl) return;
    const headRow = tbl.querySelector("thead tr") || tbl.querySelector("tr");
    const tbody = tbl.querySelector("tbody") || tbl;
    const colCount = headRow ? headRow.children.length : 2;
    const sel = typeof window !== "undefined" && typeof window.getSelection === "function" ? window.getSelection() : null;

    if (kind === "del") {
      wrap.remove();
      if (!liveEl.children.length) {
        liveEl.innerHTML = '<p class="crs-p"><br></p>';
      }
      syncLiveMdElement(liveEl);
      return;
    }
    if (kind === "add-row") {
      const tr = document.createElement("tr");
      for (let i = 0; i < colCount; i++) {
        const td = document.createElement("td");
        td.innerHTML = "<br>";
        tr.appendChild(td);
      }
      tbody.appendChild(tr);
      const firstTd = tr.querySelector("td");
      if (firstTd && sel) {
        const nr = document.createRange();
        nr.selectNodeContents(firstTd);
        nr.collapse(true);
        sel.removeAllRanges();
        sel.addRange(nr);
      }
    } else if (kind === "del-row") {
      const rows = Array.from(tbody.querySelectorAll("tr")).filter((tr) => tr !== headRow);
      if (rows.length > 1) rows[rows.length - 1].remove();
    } else if (kind === "add-col") {
      if (headRow) {
        const th = document.createElement("th");
        th.textContent = `Колонка ${colCount + 1}`;
        headRow.appendChild(th);
        Array.from(tbody.querySelectorAll("tr")).forEach((tr) => {
          if (tr === headRow) return;
          const td = document.createElement("td");
          td.innerHTML = "<br>";
          tr.appendChild(td);
        });
        if (sel) {
          const nr = document.createRange();
          nr.selectNodeContents(th);
          sel.removeAllRanges();
          sel.addRange(nr);
        }
      }
    } else if (kind === "del-col") {
      if (colCount > 1) {
        tbl.querySelectorAll("tr").forEach((tr) => {
          if (tr.lastElementChild) tr.lastElementChild.remove();
        });
      }
    }
    syncLiveMdElement(liveEl);
  }

  function mutateLiveImage(btnEl, kind) {
    if (!btnEl || !btnEl.closest) return;
    const wrap = btnEl.closest(".cb-live-img-wrap");
    const liveEl = btnEl.closest("[data-ta-md-live]");
    if (!wrap || !liveEl) return;
    if (kind === "del") {
      wrap.remove();
      if (!liveEl.children.length) {
        liveEl.innerHTML = '<div class="cb-md-line"><br></div>';
      }
      syncObsidianFolds(liveEl);
      syncLiveMdElement(liveEl);
      return;
    }
    if (kind === "size") {
      const pct = Number(btnEl.dataset && btnEl.dataset.pct) || 0;
      const stage = wrap.querySelector ? wrap.querySelector(".cb-live-img-stage") : null;
      const lbl = wrap.querySelector ? wrap.querySelector("[data-img-size-lbl]") : null;
      if (pct <= 0) {
        if (wrap.dataset) wrap.dataset.imgWidth = "0";
        if (stage && stage.style) stage.style.width = "";
        if (lbl) lbl.textContent = "Авто";
      } else {
        const rectW = (typeof liveEl.getBoundingClientRect === "function" ? liveEl.getBoundingClientRect().width : 0) || 640;
        const baseW = Math.max(240, rectW - 36);
        const px = Math.max(120, Math.min(1200, Math.round((baseW * pct) / 100)));
        if (wrap.dataset) wrap.dataset.imgWidth = String(px);
        if (stage && stage.style) stage.style.width = `${px}px`;
        if (lbl) lbl.textContent = `${px} px`;
      }
      syncLiveMdElement(liveEl);
      return;
    }
    if (kind === "align") {
      const nextAlign = (btnEl.dataset && (btnEl.dataset.align === "center" || btnEl.dataset.align === "right")) ? btnEl.dataset.align : "left";
      if (wrap.dataset) wrap.dataset.imgAlign = nextAlign;
      if (wrap.classList) {
        wrap.classList.toggle("is-align-left", nextAlign === "left");
        wrap.classList.toggle("is-align-center", nextAlign === "center");
        wrap.classList.toggle("is-align-right", nextAlign === "right");
      }
      if (wrap.querySelectorAll) {
        wrap.querySelectorAll('[data-a="ta-img-align"]').forEach((b) => {
          const isOn = (b.dataset && b.dataset.align) === nextAlign;
          if (b.classList) b.classList.toggle("is-on", isOn);
          if (typeof b.setAttribute === "function") b.setAttribute("aria-pressed", isOn ? "true" : "false");
        });
      }
      syncLiveMdElement(liveEl);
    }
  }

  function insertImageIntoActiveTarget(url, alt) {
    const cleanUrl = String(url || "").trim();
    if (!cleanUrl || typeof document === "undefined") return false;
    const cleanAlt = String(alt || "Фото").replace(/[\[\]|]/g, " ").trim() || "Фото";
    const el = resolveActiveMdTarget();
    if (!el) return false;
    if (el.dataset && el.dataset.taMdLive) {
      if (el.classList && el.classList.contains("is-inline")) return false;
      const tmp = document.createElement("div");
      tmp.innerHTML = renderImageWrapFromMd(cleanAlt, 0, cleanUrl);
      const fig = tmp.firstElementChild;
      if (!fig) return false;
      let insertAfterBlock = null;
      const sel = typeof window !== "undefined" && typeof window.getSelection === "function" ? window.getSelection() : null;
      if (sel && sel.rangeCount && (el.contains(sel.getRangeAt(0).startContainer) || sel.getRangeAt(0).startContainer === el)) {
        insertAfterBlock = findAncestorTagInRoot(sel.getRangeAt(0).startContainer, el, (n) => n.parentNode === el);
      }
      if (insertAfterBlock && insertAfterBlock.nextSibling) el.insertBefore(fig, insertAfterBlock.nextSibling);
      else el.appendChild(fig);
      if (!fig.nextElementSibling || !fig.nextElementSibling.classList || !fig.nextElementSibling.classList.contains("cb-md-line")) {
        const afterLine = document.createElement("div");
        afterLine.className = "cb-md-line";
        afterLine.innerHTML = "<br>";
        if (fig.nextSibling) el.insertBefore(afterLine, fig.nextSibling);
        else el.appendChild(afterLine);
      }
      syncObsidianFolds(el);
      syncLiveMdElement(el);
      updateMdToolbarActiveState();
      return true;
    }
    const val = String(el.value || "");
    const start = typeof el.selectionStart === "number" ? el.selectionStart : val.length;
    const end = typeof el.selectionEnd === "number" ? el.selectionEnd : val.length;
    const before = val.slice(0, start);
    const after = val.slice(end);
    const lead = before && !before.endsWith("\n") ? "\n" : "";
    const trail = after && !after.startsWith("\n") ? "\n" : "";
    const snippet = `![${cleanAlt}](${cleanUrl})`;
    el.value = before + lead + snippet + trail + after;
    const pos = before.length + lead.length + snippet.length;
    if (typeof el.setSelectionRange === "function") el.setSelectionRange(pos, pos);
    syncMdFieldValue(el);
    return true;
  }

  async function uploadCourseImageFile(file) {
    if (!file || !file.type || file.type.indexOf("image/") !== 0) return null;
    if (typeof fetch === "function" && typeof FormData === "function" && !state.forceLocal) {
      try {
        const fd = new FormData();
        fd.append("file", file, file.name || "image.png");
        const res = await fetch("/api/teacher-agent/media", {
          method: "POST",
          credentials: "same-origin",
          body: fd
        });
        if (res && res.ok) {
          const data = await res.json();
          if (data && data.url) return String(data.url);
        }
      } catch (err) { /* локальный fallback ниже */ }
    }
    const readFn = EGE.utils && typeof EGE.utils.readResizedPhotoFile === "function" ? EGE.utils.readResizedPhotoFile : null;
    if (!readFn) return null;
    return await new Promise((resolve) => {
      const ok = readFn(
        file,
        { maxDim: 1200, quality: 0.85, maxLen: 450000 },
        (dataUrl) => resolve(dataUrl || null),
        () => resolve(null)
      );
      if (!ok) resolve(null);
    });
  }

  async function insertCourseImageFiles(files) {
    const imgs = Array.from(files || []).filter((f) => f && f.type && f.type.indexOf("image/") === 0);
    if (!imgs.length) {
      notify("Выберите изображение PNG, JPG, WebP или GIF.");
      return;
    }
    let added = 0;
    for (const file of imgs.slice(0, 6)) {
      const url = await uploadCourseImageFile(file);
      if (url && insertImageIntoActiveTarget(url, file.name ? file.name.replace(/\.[^.]+$/, "") : "Фото")) {
        added++;
      }
    }
    if (added > 0) notify(added === 1 ? "Фото добавлено ✓" : `Добавлено фото: ${added} ✓`);
    else notify("Не удалось загрузить изображение.");
  }

  function mutateLiveFile(btnEl, kind) {
    if (!btnEl || !btnEl.closest) return;
    const wrap = btnEl.closest(".cb-live-file-wrap");
    const liveEl = btnEl.closest("[data-ta-md-live]");
    if (!wrap || !liveEl) return;
    if (kind === "del") {
      wrap.remove();
      if (!liveEl.children.length) {
        liveEl.innerHTML = '<div class="cb-md-line"><br></div>';
      }
      syncObsidianFolds(liveEl);
      syncLiveMdElement(liveEl);
      return;
    }
  }

  function insertFileIntoActiveTarget(url, name, sizeLabel) {
    const cleanUrl = String(url || "").trim();
    if (!cleanUrl || typeof document === "undefined") return false;
    const cleanName = String(name || "Файл").replace(/[\[\]|]/g, " ").trim() || "Файл";
    const cleanSize = String(sizeLabel || "").replace(/[\[\]|]/g, " ").trim();
    const el = resolveActiveMdTarget();
    if (!el) return false;
    if (el.dataset && el.dataset.taMdLive) {
      if (el.classList && el.classList.contains("is-inline")) return false;
      const tmp = document.createElement("div");
      tmp.innerHTML = renderFileWrapFromMd(cleanName, cleanSize, cleanUrl);
      const card = tmp.firstElementChild;
      if (!card) return false;
      let insertAfterBlock = null;
      const sel = typeof window !== "undefined" && typeof window.getSelection === "function" ? window.getSelection() : null;
      if (sel && sel.rangeCount && (el.contains(sel.getRangeAt(0).startContainer) || sel.getRangeAt(0).startContainer === el)) {
        insertAfterBlock = findAncestorTagInRoot(sel.getRangeAt(0).startContainer, el, (n) => n.parentNode === el);
      }
      if (insertAfterBlock && insertAfterBlock.nextSibling) el.insertBefore(card, insertAfterBlock.nextSibling);
      else el.appendChild(card);
      if (!card.nextElementSibling || !card.nextElementSibling.classList || !card.nextElementSibling.classList.contains("cb-md-line")) {
        const afterLine = document.createElement("div");
        afterLine.className = "cb-md-line";
        afterLine.innerHTML = "<br>";
        if (card.nextSibling) el.insertBefore(afterLine, card.nextSibling);
        else el.appendChild(afterLine);
      }
      syncObsidianFolds(el);
      syncLiveMdElement(el);
      updateMdToolbarActiveState();
      return true;
    }
    const val = String(el.value || "");
    const start = typeof el.selectionStart === "number" ? el.selectionStart : val.length;
    const end = typeof el.selectionEnd === "number" ? el.selectionEnd : val.length;
    const before = val.slice(0, start);
    const after = val.slice(end);
    const lead = before && !before.endsWith("\n") ? "\n" : "";
    const trail = after && !after.startsWith("\n") ? "\n" : "";
    const snippet = `[file:${cleanSize ? `${cleanName}|${cleanSize}` : cleanName}](${cleanUrl})`;
    el.value = before + lead + snippet + trail + after;
    const pos = before.length + lead.length + snippet.length;
    if (typeof el.setSelectionRange === "function") el.setSelectionRange(pos, pos);
    syncMdFieldValue(el);
    return true;
  }

  async function uploadCourseAnyFile(file) {
    if (!file) return null;
    const isRasterImg = Boolean(file.type && file.type.indexOf("image/") === 0);
    if (isRasterImg) {
      const url = await uploadCourseImageFile(file);
      if (!url) return null;
      return {
        isImage: true,
        url,
        name: file.name ? file.name.replace(/\.[^.]+$/, "") : "Фото",
        sizeLabel: formatFileSizeRu(file.size)
      };
    }
    if (typeof fetch === "function" && !state.forceLocal && (Number(file.size) || 0) > CHUNKED_UPLOAD_THRESHOLD) {
      const res = await smartUploadFile(file, { scope: "course" });
      if (!res || !res.ok || !res.data || !res.data.url) return null;
      const d = res.data;
      return {
        isImage: Boolean(d.isImage),
        url: String(d.url),
        name: String(d.originalName || file.name || "Файл"),
        sizeLabel: formatFileSizeRu(d.sizeBytes || file.size)
      };
    }
    if (typeof fetch !== "function" || typeof FormData !== "function" || state.forceLocal) {
      return null;
    }
    try {
      const fd = new FormData();
      fd.append("file", file, file.name || "file.bin");
      const res = await fetch("/api/teacher-agent/files", {
        method: "POST",
        credentials: "same-origin",
        body: fd
      });
      if (!res || !res.ok) return null;
      const data = await res.json();
      if (!data || !data.url) return null;
      return {
        isImage: Boolean(data.isImage),
        url: String(data.url),
        name: String(data.originalName || file.name || "Файл"),
        sizeLabel: formatFileSizeRu(data.sizeBytes || file.size)
      };
    } catch (err) {
      return null;
    }
  }

  async function insertCourseAnyFiles(files) {
    const list = Array.from(files || []).filter(Boolean);
    if (!list.length) return;
    let added = 0;
    for (const file of list.slice(0, 8)) {
      const up = await uploadCourseAnyFile(file);
      if (!up || !up.url) continue;
      const ok = up.isImage
        ? insertImageIntoActiveTarget(up.url, up.name)
        : insertFileIntoActiveTarget(up.url, up.name, up.sizeLabel);
      if (ok) added++;
    }
    if (added > 0) notify(added === 1 ? "Файл прикреплён ✓" : `Прикреплено файлов: ${added} ✓`);
    else notify("Не удалось загрузить файл.");
  }

  async function attachFilesToTopicById(topicId, files) {
    const tid = String(topicId || "").trim();
    const list = Array.from(files || []).filter(Boolean);
    if (!tid || !list.length) return;
    const uploaded = [];
    for (const file of list.slice(0, 8)) {
      const up = await uploadCourseAnyFile(file);
      if (up && up.url) uploaded.push(up);
    }
    if (!uploaded.length) {
      notify("Не удалось загрузить файл.");
      return;
    }
    if (typeof TA.attachUploadedItemsToTopic === "function") {
      TA.attachUploadedItemsToTopic(tid, uploaded);
    }
  }

  const MAX_MATERIAL_FILE_BYTES = 5 * 1024 * 1024 * 1024;
  const CHUNKED_UPLOAD_THRESHOLD = 4 * 1024 * 1024;
  let _activeMatUpload = null;
  let _cachedUploadConfig = null;

  function toUtf8Base64(str) {
    const txt = String(str || "");
    if (typeof TextEncoder === "function" && typeof btoa === "function") {
      try {
        const bytes = new TextEncoder().encode(txt);
        let bin = "";
        for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
        return btoa(bin);
      } catch (_) {}
    }
    if (typeof Buffer !== "undefined") {
      try { return Buffer.from(txt, "utf8").toString("base64"); } catch (_) {}
    }
    try {
      if (typeof btoa === "function") return btoa(unescape(encodeURIComponent(txt)));
    } catch (_) {}
    return "";
  }

  function encodeTusMetadata(pairs) {
    const out = [];
    const entries = Object.entries(pairs || {});
    for (let i = 0; i < entries.length; i++) {
      const k = String(entries[i][0] || "").trim();
      const v = entries[i][1];
      if (!k || v === undefined || v === null) continue;
      const b64 = toUtf8Base64(String(v));
      if (b64) out.push(`${k} ${b64}`);
    }
    return out.join(",");
  }

  function readRespHeader(res, name) {
    if (!res || !res.headers) return "";
    const low = String(name || "").toLowerCase();
    if (typeof res.headers.get === "function") {
      return String(res.headers.get(name) || res.headers.get(low) || "");
    }
    return String(res.headers[name] || res.headers[low] || "");
  }

  async function getUploadRuntimeConfig(forceRefresh) {
    if (_cachedUploadConfig && !forceRefresh) return _cachedUploadConfig;
    if (typeof fetch !== "function" || state.forceLocal) {
      return { tusEnabled: false, tusEndpoint: "", defaultEngine: "pwrite-parallel-v1" };
    }
    try {
      const res = await fetch("/api/teacher-agent/uploads/config", { credentials: "same-origin" });
      if (res && res.ok) {
        const data = await res.json().catch(() => null);
        if (data && typeof data === "object") {
          _cachedUploadConfig = {
            tusEnabled: !!data.tusEnabled,
            tusEndpoint: String(data.tusEndpoint || "").replace(/\/+$/, ""),
            defaultEngine: String(data.defaultEngine || "pwrite-parallel-v1"),
            tusChunkBytes: Number(data.tusChunkBytes) || 8 * 1024 * 1024
          };
          return _cachedUploadConfig;
        }
      }
    } catch (_) {}
    return { tusEnabled: false, tusEndpoint: "", defaultEngine: "pwrite-parallel-v1" };
  }

  function formatSpeedRu(bytesPerSec) {
    const bps = Number(bytesPerSec) || 0;
    if (bps <= 0) return "";
    if (bps >= 1024 * 1024) return `${(bps / (1024 * 1024)).toFixed(bps >= 10 * 1024 * 1024 ? 0 : 1)} МБ/с`;
    if (bps >= 1024) return `${Math.round(bps / 1024)} КБ/с`;
    return `${Math.round(bps)} Б/с`;
  }

  function formatEtaRu(seconds) {
    const sec = Math.max(0, Math.round(Number(seconds) || 0));
    if (!Number.isFinite(sec) || sec <= 0) return "";
    if (sec < 60) return `~${sec} сек`;
    const mins = Math.floor(sec / 60);
    const remSec = sec % 60;
    if (mins < 60) return remSec >= 5 ? `~${mins} мин ${remSec} сек` : `~${mins} мин`;
    const hrs = Math.floor(mins / 60);
    const remMin = mins % 60;
    return `~${hrs} ч ${remMin} мин`;
  }

  function buildFileFingerprint(file, scope) {
    const name = String((file && file.name) || "file.bin").slice(0, 120);
    const size = Number((file && file.size) || 0);
    const lm = Number((file && file.lastModified) || 0);
    return `${name}|${size}|${lm}|${String(scope || "material")}`.slice(0, 190);
  }

  function lsResumeKey(fp) {
    return "vektor:mat-upload:" + String(fp || "").slice(0, 160);
  }

  function saveResumeHint(fp, uploadId) {
    try {
      if (typeof localStorage !== "undefined" && localStorage && typeof localStorage.setItem === "function") {
        localStorage.setItem(lsResumeKey(fp), String(uploadId || ""));
      }
    } catch (_) {}
  }

  function clearResumeHint(fp) {
    try {
      if (typeof localStorage !== "undefined" && localStorage && typeof localStorage.removeItem === "function") {
        localStorage.removeItem(lsResumeKey(fp));
      }
    } catch (_) {}
  }

  function createUploadController() {
    return {
      paused: false,
      cancelled: false,
      uploadId: "",
      activeXhrs: new Set(),
      resumeWaiters: [],
      pause() {
        if (this.paused || this.cancelled) return;
        this.paused = true;
        for (const xhr of Array.from(this.activeXhrs)) {
          try { xhr._abortedByPause = true; xhr.abort(); } catch (_) {}
        }
      },
      resume() {
        if (!this.paused || this.cancelled) return;
        this.paused = false;
        const list = this.resumeWaiters.splice(0, this.resumeWaiters.length);
        list.forEach((fn) => fn());
      },
      cancel() {
        if (this.cancelled) return;
        this.cancelled = true;
        this.paused = false;
        const list = this.resumeWaiters.splice(0, this.resumeWaiters.length);
        list.forEach((fn) => fn());
        for (const xhr of Array.from(this.activeXhrs)) {
          try { xhr._abortedByCancel = true; xhr.abort(); } catch (_) {}
        }
      },
      waitIfPaused() {
        if (!this.paused || this.cancelled) return Promise.resolve();
        return new Promise((resolve) => this.resumeWaiters.push(resolve));
      }
    };
  }

  function singleFileUpload(file, scope, onProgress, controller) {
    if (typeof FormData !== "function") {
      return Promise.resolve({ error: "Загрузка недоступна в этом окружении." });
    }
    const endpoint = `/api/teacher-agent/files?scope=${encodeURIComponent(scope || "material")}`;
    const total = Number(file.size || 0);
    const t0 = Date.now();
    if (typeof XMLHttpRequest === "function") {
      return new Promise((resolve) => {
        const xhr = new XMLHttpRequest();
        if (controller && controller.activeXhrs) controller.activeXhrs.add(xhr);
        xhr.open("POST", endpoint, true);
        xhr.withCredentials = true;
        if (xhr.upload && typeof onProgress === "function") {
          xhr.upload.onprogress = (ev) => {
            if (ev && ev.lengthComputable && ev.total > 0) {
              const dt = Math.max(0.05, (Date.now() - t0) / 1000);
              const speedBps = ev.loaded / dt;
              const pct = Math.min(99, Math.round((ev.loaded / ev.total) * 100));
              onProgress({
                pct,
                uploadedBytes: ev.loaded,
                totalBytes: ev.total,
                speedBps,
                etaSec: speedBps > 0 ? (ev.total - ev.loaded) / speedBps : 0,
                concurrency: 1,
                stage: "uploading"
              });
            }
          };
        }
        const cleanup = () => {
          if (controller && controller.activeXhrs) controller.activeXhrs.delete(xhr);
        };
        xhr.onload = () => {
          cleanup();
          let data = null;
          try { data = JSON.parse(xhr.responseText || "{}"); } catch (_) { data = null; }
          if (xhr.status >= 200 && xhr.status < 300 && data && data.url) {
            if (typeof onProgress === "function") {
              onProgress({ pct: 100, uploadedBytes: total, totalBytes: total, speedBps: 0, etaSec: 0, concurrency: 1, stage: "done" });
            }
            resolve({ ok: true, data });
          } else {
            resolve({ error: (data && data.detail) || `Ошибка загрузки (${xhr.status})` });
          }
        };
        xhr.onabort = () => {
          cleanup();
          resolve({ cancelled: true });
        };
        xhr.onerror = () => {
          cleanup();
          resolve({ error: "Сбой сети при загрузке файла." });
        };
        const fd = new FormData();
        fd.append("file", file, file.name || "file.bin");
        xhr.send(fd);
      });
    }
    if (typeof fetch !== "function") {
      return Promise.resolve({ error: "Браузер не поддерживает загрузку." });
    }
    const fd = new FormData();
    fd.append("file", file, file.name || "file.bin");
    return fetch(endpoint, { method: "POST", credentials: "same-origin", body: fd })
      .then(async (res) => {
        const data = await res.json().catch(() => null);
        if (res.ok && data && data.url) return { ok: true, data };
        return { error: (data && data.detail) || `Ошибка загрузки (${res.status})` };
      })
      .catch(() => ({ error: "Сбой сети при загрузке файла." }));
  }

  function sendRawChunk(uploadId, chunkIdx, blob, controller, onChunkProgress) {
    const url = `/api/teacher-agent/uploads/${encodeURIComponent(uploadId)}/chunks/${chunkIdx}`;
    if (typeof XMLHttpRequest === "function") {
      return new Promise((resolve) => {
        const xhr = new XMLHttpRequest();
        if (controller && controller.activeXhrs) controller.activeXhrs.add(xhr);
        xhr.open("PUT", url, true);
        xhr.withCredentials = true;
        xhr.setRequestHeader("Content-Type", "application/octet-stream");
        if (xhr.upload && typeof onChunkProgress === "function") {
          xhr.upload.onprogress = (ev) => {
            if (ev && ev.lengthComputable) onChunkProgress(ev.loaded);
          };
        }
        const cleanup = () => {
          if (controller && controller.activeXhrs) controller.activeXhrs.delete(xhr);
        };
        xhr.onload = () => {
          cleanup();
          let data = null;
          try { data = JSON.parse(xhr.responseText || "{}"); } catch (_) { data = null; }
          if (xhr.status >= 200 && xhr.status < 300 && data && data.ok) {
            resolve({ ok: true, status: xhr.status, data });
          } else {
            resolve({
              ok: false,
              status: xhr.status,
              retryable: xhr.status === 0 || xhr.status === 408 || xhr.status === 429 || xhr.status >= 500,
              error: (data && data.detail) || `Ошибка фрагмента (${xhr.status})`
            });
          }
        };
        xhr.onabort = () => {
          cleanup();
          resolve({
            ok: false,
            abortedByPause: !!xhr._abortedByPause,
            abortedByCancel: !!xhr._abortedByCancel
          });
        };
        xhr.onerror = () => {
          cleanup();
          resolve({ ok: false, status: 0, retryable: true, error: "Сбой сети при передаче фрагмента." });
        };
        xhr.send(blob);
      });
    }
    return fetch(url, {
      method: "PUT",
      credentials: "same-origin",
      headers: { "Content-Type": "application/octet-stream" },
      body: blob
    })
      .then(async (res) => {
        const data = await res.json().catch(() => null);
        if (res.ok && data && data.ok) return { ok: true, status: res.status, data };
        return {
          ok: false,
          status: res.status,
          retryable: res.status === 408 || res.status === 429 || res.status >= 500,
          error: (data && data.detail) || `Ошибка фрагмента (${res.status})`
        };
      })
      .catch(() => ({ ok: false, status: 0, retryable: true, error: "Сбой сети при передаче фрагмента." }));
  }

  function waitRetryDelay(ms, controller) {
    return new Promise((resolve) => {
      let done = false;
      const finish = () => {
        if (done) return;
        done = true;
        if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
          window.removeEventListener("online", finish);
        }
        resolve();
      };
      setTimeout(finish, ms);
      if (typeof window !== "undefined" && typeof window.addEventListener === "function" && typeof navigator !== "undefined" && navigator.onLine === false) {
        window.addEventListener("online", finish, { once: true });
      }
      if (controller && controller.cancelled) finish();
    });
  }

  function sendTusPatch(tusUrl, offset, blob, controller, onChunkProgress) {
    if (typeof XMLHttpRequest === "function") {
      return new Promise((resolve) => {
        const xhr = new XMLHttpRequest();
        if (controller && controller.activeXhrs) controller.activeXhrs.add(xhr);
        xhr.open("PATCH", tusUrl, true);
        xhr.withCredentials = true;
        xhr.setRequestHeader("Tus-Resumable", "1.0.0");
        xhr.setRequestHeader("Upload-Offset", String(offset));
        xhr.setRequestHeader("Content-Type", "application/offset+octet-stream");
        if (xhr.upload && typeof onChunkProgress === "function") {
          xhr.upload.onprogress = (ev) => {
            if (ev && ev.lengthComputable) onChunkProgress(ev.loaded);
          };
        }
        const cleanup = () => {
          if (controller && controller.activeXhrs) controller.activeXhrs.delete(xhr);
        };
        xhr.onload = () => {
          cleanup();
          if (xhr.status >= 200 && xhr.status < 300) {
            const rawOff = xhr.getResponseHeader ? xhr.getResponseHeader("Upload-Offset") : "";
            const nextOff = Number(rawOff || (offset + Number(blob.size || 0)));
            resolve({ ok: true, status: xhr.status, offset: nextOff });
          } else {
            resolve({
              ok: false,
              status: xhr.status,
              retryable: xhr.status === 0 || xhr.status === 408 || xhr.status === 409 || xhr.status === 429 || xhr.status >= 500,
              error: `Ошибка TUS PATCH (${xhr.status})`
            });
          }
        };
        xhr.onabort = () => {
          cleanup();
          resolve({
            ok: false,
            abortedByPause: !!xhr._abortedByPause,
            abortedByCancel: !!xhr._abortedByCancel
          });
        };
        xhr.onerror = () => {
          cleanup();
          resolve({ ok: false, status: 0, retryable: true, error: "Сбой сети при TUS-передаче." });
        };
        xhr.send(blob);
      });
    }
    return fetch(tusUrl, {
      method: "PATCH",
      credentials: "same-origin",
      headers: {
        "Tus-Resumable": "1.0.0",
        "Upload-Offset": String(offset),
        "Content-Type": "application/offset+octet-stream"
      },
      body: blob
    })
      .then((res) => {
        if (res.ok) {
          const rawOff = readRespHeader(res, "Upload-Offset");
          const nextOff = Number(rawOff || (offset + Number(blob.size || 0)));
          return { ok: true, status: res.status, offset: nextOff };
        }
        return {
          ok: false,
          status: res.status,
          retryable: res.status === 408 || res.status === 409 || res.status === 429 || res.status >= 500,
          error: `Ошибка TUS PATCH (${res.status})`
        };
      })
      .catch(() => ({ ok: false, status: 0, retryable: true, error: "Сбой сети при TUS-передаче." }));
  }

  async function tusUploadFile(file, cfg, opts) {
    const o = opts || {};
    const scope = String(o.scope || "material");
    const onProgress = typeof o.onProgress === "function" ? o.onProgress : null;
    const controller = o.controller || null;
    const totalBytes = Number(file.size || 0);
    const endpoint = String((cfg && cfg.tusEndpoint) || "").replace(/\/+$/, "");
    if (!endpoint) return { error: "Не задан адрес TUS-сервера." };

    const fp = buildFileFingerprint(file, scope);
    const tusLsKey = "vektor:tus-url:" + String(fp || "").slice(0, 160);
    let tusUrl = "";
    let offset = 0;
    let resumed = false;

    try {
      if (typeof localStorage !== "undefined" && localStorage && typeof localStorage.getItem === "function") {
        tusUrl = String(localStorage.getItem(tusLsKey) || "");
      }
    } catch (_) {}

    if (tusUrl) {
      try {
        const headRes = await fetch(tusUrl, {
          method: "HEAD",
          credentials: "same-origin",
          headers: { "Tus-Resumable": "1.0.0" }
        });
        if (headRes && headRes.ok) {
          const curOff = Number(readRespHeader(headRes, "Upload-Offset") || 0);
          if (curOff >= 0 && curOff <= totalBytes) {
            offset = curOff;
            resumed = curOff > 0;
          } else {
            tusUrl = "";
          }
        } else {
          tusUrl = "";
        }
      } catch (_) {
        tusUrl = "";
      }
    }

    if (!tusUrl) {
      const metaHeader = encodeTusMetadata({ filename: file.name || "file.bin", scope });
      const createRes = await fetch(endpoint, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Tus-Resumable": "1.0.0",
          "Upload-Length": String(totalBytes),
          "Upload-Metadata": metaHeader
        }
      }).catch(() => null);
      if (!createRes || (!createRes.ok && createRes.status !== 201)) {
        const errBody = createRes ? await createRes.json().catch(() => null) : null;
        return { error: (errBody && errBody.detail) || `Ошибка создания TUS-загрузки (${createRes ? createRes.status : 0})` };
      }
      const loc = readRespHeader(createRes, "Location");
      if (!loc) return { error: "TUS-сервер не вернул Location." };
      tusUrl = loc.indexOf("http") === 0 || loc.charAt(0) === "/" ? loc : `${endpoint}/${loc}`;
      try {
        if (typeof localStorage !== "undefined" && localStorage && typeof localStorage.setItem === "function") {
          localStorage.setItem(tusLsKey, tusUrl);
        }
      } catch (_) {}
    }

    const tusId = tusUrl.split("?")[0].replace(/\/+$/, "").split("/").pop() || "";
    const chunkBytes = Math.max(64 * 1024, Number(o.tusChunkBytes || (cfg && cfg.tusChunkBytes) || 8 * 1024 * 1024));
    const tStart = Date.now();
    const sessionStartBytes = offset;
    const backoffMs = [600, 1500, 3000, 5000];
    let retries = 0;

    const emitTus = (uploadedNow, stage) => {
      if (!onProgress) return;
      const elapsedSec = Math.max(0.15, (Date.now() - tStart) / 1000);
      const transferred = Math.max(0, uploadedNow - sessionStartBytes);
      const speedBps = transferred > 0 ? transferred / elapsedSec : 0;
      const etaSec = speedBps > 0 ? Math.max(0, (totalBytes - uploadedNow) / speedBps) : 0;
      onProgress({
        pct: stage === "done" ? 100 : Math.min(99, Math.round((uploadedNow / totalBytes) * 100)),
        uploadedBytes: Math.min(totalBytes, uploadedNow),
        totalBytes,
        speedBps,
        etaSec,
        concurrency: 1,
        resumed,
        paused: !!(controller && controller.paused),
        engineLabel: "Rustus TUS",
        stage: stage || "uploading"
      });
    };

    emitTus(offset, "uploading");

    while (offset < totalBytes) {
      if (controller && controller.cancelled) break;
      if (controller && controller.paused) {
        await controller.waitIfPaused();
        continue;
      }
      const end = Math.min(totalBytes, offset + chunkBytes);
      const blob = file.slice(offset, end);
      const patchRes = await sendTusPatch(tusUrl, offset, blob, controller, (loaded) => {
        emitTus(offset + Math.min(end - offset, Number(loaded) || 0), "uploading");
      });
      if (patchRes.abortedByCancel || (controller && controller.cancelled)) break;
      if (patchRes.abortedByPause || (controller && controller.paused)) {
        emitTus(offset, "paused");
        continue;
      }
      if (patchRes.ok) {
        retries = 0;
        offset = Number(patchRes.offset) > offset ? Number(patchRes.offset) : end;
        emitTus(offset, "uploading");
        continue;
      }
      retries++;
      if (patchRes.retryable && retries <= backoffMs.length) {
        await waitRetryDelay(backoffMs[retries - 1], controller);
        continue;
      }
      return { error: patchRes.error || "Ошибка TUS-загрузки файла." };
    }

    if (controller && controller.cancelled) {
      fetch(tusUrl, {
        method: "DELETE",
        credentials: "same-origin",
        headers: { "Tus-Resumable": "1.0.0" }
      }).catch(() => null);
      try {
        if (typeof localStorage !== "undefined" && localStorage && typeof localStorage.removeItem === "function") {
          localStorage.removeItem(tusLsKey);
        }
      } catch (_) {}
      return { cancelled: true };
    }

    emitTus(totalBytes, "finalizing");
    let finalRes = null;
    for (let attempt = 0; attempt < 5; attempt++) {
      const r = await fetch(`/api/teacher-agent/uploads/tus/${encodeURIComponent(tusId)}`, {
        credentials: "same-origin"
      }).catch(() => null);
      if (r && r.ok) {
        const d = await r.json().catch(() => null);
        if (d && d.url) {
          finalRes = d;
          break;
        }
      }
      await waitRetryDelay(250 * (attempt + 1), controller);
    }

    if (!finalRes || !finalRes.url) {
      return { error: "Rustus принял файл, но не удалось получить итоговую ссылку." };
    }
    try {
      if (typeof localStorage !== "undefined" && localStorage && typeof localStorage.removeItem === "function") {
        localStorage.removeItem(tusLsKey);
      }
    } catch (_) {}
    emitTus(totalBytes, "done");
    return { ok: true, data: finalRes };
  }

  async function smartUploadFile(file, opts) {
    const o = opts || {};
    const scope = String(o.scope || "material");
    const onProgress = typeof o.onProgress === "function" ? o.onProgress : null;
    const controller = o.controller || null;
    const chunkThreshold = Number(o.chunkThreshold) > 0 ? Number(o.chunkThreshold) : CHUNKED_UPLOAD_THRESHOLD;
    const forceChunked = !!o.forceChunked;
    if (!file || state.forceLocal) {
      return { error: "Загрузка недоступна в локальном режиме." };
    }
    const totalBytes = Number(file.size || 0);
    if (totalBytes <= 0) return { error: "Пустой файл загрузить нельзя." };
    if (totalBytes > MAX_MATERIAL_FILE_BYTES) return { error: "Файл превышает лимит 5 ГБ." };

    const cfg = o.uploadConfig || null;
    const useTusExplicit = !!(cfg && cfg.tusEnabled && cfg.tusEndpoint);
    if (!forceChunked && !useTusExplicit && totalBytes <= chunkThreshold && typeof FormData === "function") {
      return await singleFileUpload(file, scope, onProgress, controller);
    }
    if (typeof fetch !== "function" || typeof file.slice !== "function") {
      return await singleFileUpload(file, scope, onProgress, controller);
    }

    const runtimeCfg = cfg || await getUploadRuntimeConfig();
    if (runtimeCfg && runtimeCfg.tusEnabled && runtimeCfg.tusEndpoint && (!o.forceBuiltInChunked)) {
      return await tusUploadFile(file, runtimeCfg, o);
    }

    const fingerprint = buildFileFingerprint(file, scope);
    let initRes;
    try {
      initRes = await fetch("/api/teacher-agent/uploads/init", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          filename: file.name || "file.bin",
          sizeBytes: totalBytes,
          scope,
          chunkSize: Number(o.chunkSize) > 0 ? Number(o.chunkSize) : null,
          fingerprint
        })
      });
    } catch (_) {
      return { error: "Не удалось начать загрузку файла." };
    }
    const initData = await initRes.json().catch(() => null);
    if (!initRes.ok || !initData || !initData.uploadId) {
      return { error: (initData && initData.detail) || `Ошибка инициализации (${initRes.status})` };
    }

    const uploadId = String(initData.uploadId);
    if (controller) controller.uploadId = uploadId;
    saveResumeHint(fingerprint, uploadId);

    const chunkSize = Number(initData.chunkSize) || 4 * 1024 * 1024;
    const totalChunks = Number(initData.totalChunks) || Math.ceil(totalBytes / chunkSize);
    const doneSet = new Set(Array.isArray(initData.uploadedChunks) ? initData.uploadedChunks : []);
    const pending = [];
    for (let idx = 0; idx < totalChunks; idx++) {
      if (!doneSet.has(idx)) pending.push(idx);
    }

    const workersCount = Math.max(
      1,
      Math.min(
        pending.length || 1,
        Number(o.concurrency) > 0 ? Number(o.concurrency) : (totalBytes >= 64 * 1024 * 1024 ? 4 : 3)
      )
    );
    let completedBytes = Number(initData.uploadedBytes || 0);
    const sessionStartBytes = completedBytes;
    const inFlightLoaded = new Map();
    const tStart = Date.now();
    let lastEmitTs = 0;
    let fatalError = "";
    const retriesMap = new Map();
    const backoffMs = [600, 1500, 3000, 5000];

    const emitProgress = (force, stage) => {
      if (!onProgress) return;
      const now = Date.now();
      if (!force && now - lastEmitTs < 80) return;
      lastEmitTs = now;
      let activeBytes = 0;
      for (const b of inFlightLoaded.values()) activeBytes += b;
      const uploadedBytes = Math.min(totalBytes, completedBytes + activeBytes);
      const elapsedSec = Math.max(0.15, (now - tStart) / 1000);
      const sessionTransferred = Math.max(0, uploadedBytes - sessionStartBytes);
      const speedBps = sessionTransferred > 0 ? sessionTransferred / elapsedSec : 0;
      const etaSec = speedBps > 0 ? Math.max(0, (totalBytes - uploadedBytes) / speedBps) : 0;
      const pct = stage === "done" ? 100 : Math.min(99, Math.round((uploadedBytes / totalBytes) * 100));
      onProgress({
        pct,
        uploadedBytes,
        totalBytes,
        speedBps,
        etaSec,
        concurrency: workersCount,
        resumed: !!initData.resumed,
        paused: !!(controller && controller.paused),
        stage: stage || "uploading"
      });
    };

    emitProgress(true, "uploading");

    const runQueue = async (queue) => {
      const workerCount = Math.min(workersCount, queue.length || 1);
      const worker = async () => {
        while (queue.length > 0 && !fatalError) {
          if (controller && controller.cancelled) return;
          if (controller && controller.paused) {
            await controller.waitIfPaused();
            continue;
          }
          const idx = queue.shift();
          if (idx === undefined) return;
          const start = idx * chunkSize;
          const end = Math.min(totalBytes, start + chunkSize);
          const chunkLen = Math.max(0, end - start);
          const blob = file.slice(start, end);

          const res = await sendRawChunk(uploadId, idx, blob, controller, (loaded) => {
            inFlightLoaded.set(idx, Math.min(chunkLen, Number(loaded) || 0));
            emitProgress(false, "uploading");
          });
          inFlightLoaded.delete(idx);

          if (res.abortedByCancel || (controller && controller.cancelled)) return;
          if (res.abortedByPause || (controller && controller.paused)) {
            queue.unshift(idx);
            emitProgress(true, "paused");
            continue;
          }
          if (res.ok) {
            completedBytes += chunkLen;
            emitProgress(true, "uploading");
            continue;
          }
          const attempt = (retriesMap.get(idx) || 0) + 1;
          retriesMap.set(idx, attempt);
          if (res.retryable && attempt <= backoffMs.length) {
            await waitRetryDelay(backoffMs[attempt - 1], controller);
            if (controller && controller.cancelled) return;
            queue.unshift(idx);
            continue;
          }
          fatalError = res.error || "Ошибка передачи фрагмента.";
          return;
        }
      };
      if (queue.length > 0) {
        await Promise.all(Array.from({ length: workerCount }, () => worker()));
      }
    };

    await runQueue(pending);

    if (controller && controller.cancelled) {
      fetch(`/api/teacher-agent/uploads/${encodeURIComponent(uploadId)}`, {
        method: "DELETE",
        credentials: "same-origin"
      }).catch(() => null);
      clearResumeHint(fingerprint);
      return { cancelled: true };
    }
    if (fatalError) {
      return { error: fatalError };
    }

    emitProgress(true, "finalizing");
    let completeRes = await fetch(`/api/teacher-agent/uploads/${encodeURIComponent(uploadId)}/complete`, {
      method: "POST",
      credentials: "same-origin"
    }).catch(() => null);
    if (completeRes && completeRes.status === 409) {
      const errBody = await completeRes.json().catch(() => null);
      const missing = errBody && errBody.detail && Array.isArray(errBody.detail.missingChunks)
        ? errBody.detail.missingChunks
        : [];
      if (missing.length) {
        await runQueue(missing.slice());
        if (controller && controller.cancelled) return { cancelled: true };
        if (fatalError) return { error: fatalError };
        completeRes = await fetch(`/api/teacher-agent/uploads/${encodeURIComponent(uploadId)}/complete`, {
          method: "POST",
          credentials: "same-origin"
        }).catch(() => null);
      }
    }

    if (!completeRes) {
      return { error: "Не удалось завершить сборку файла." };
    }
    const completeData = await completeRes.json().catch(() => null);
    if (!completeRes.ok || !completeData || !completeData.url) {
      return {
        error: (completeData && ((completeData.detail && completeData.detail.message) || completeData.detail))
          || `Ошибка завершения (${completeRes.status})`
      };
    }

    clearResumeHint(fingerprint);
    emitProgress(true, "done");
    return { ok: true, data: completeData };
  }

  function updateMaterialProgressDOM(info) {
    if (!state.newMat) return;
    const pct = Math.max(0, Math.min(100, Number(info.pct) || 0));
    const speedTxt = formatSpeedRu(info.speedBps);
    const etaTxt = formatEtaRu(info.etaSec);
    const upTxt = formatFileSizeRu(info.uploadedBytes || 0);
    const totTxt = formatFileSizeRu(info.totalBytes || 0);
    const statsParts = [];
    if (totTxt) statsParts.push(`${upTxt || "0 Б"} / ${totTxt}`);
    if (info.paused) statsParts.push("На паузе");
    else if (info.stage === "finalizing") statsParts.push("Сборка файла…");
    else {
      if (speedTxt) statsParts.push(speedTxt);
      if (etaTxt) statsParts.push(etaTxt);
    }
    const statsLine = statsParts.join(" · ");
    let badge = "";
    if (info.paused) badge = "Пауза";
    else if (info.stage === "finalizing") badge = "Финализация";
    else if (info.engineLabel) badge = String(info.engineLabel);
    else if (info.resumed) badge = "Возобновлено";
    else if ((info.concurrency || 1) > 1) badge = `${info.concurrency} потока`;

    state.newMat.uploadPct = pct;
    state.newMat.uploadPaused = !!info.paused;
    state.newMat.uploadStats = statsLine;
    state.newMat.uploadStateLabel = badge;

    if (typeof document !== "undefined" && typeof document.getElementById === "function") {
      const bar = document.getElementById("cb-mat-upload-bar");
      const txt = document.getElementById("cb-mat-upload-pct");
      const statsEl = document.getElementById("cb-mat-upload-stats");
      const statusEl = document.getElementById("cb-mat-upload-status");
      if (bar) bar.style.width = `${pct}%`;
      if (txt) txt.textContent = `${pct}%`;
      if (statsEl) statsEl.textContent = statsLine;
      if (statusEl) statusEl.textContent = badge;
    }
  }

  function toggleMaterialUploadPause() {
    if (!_activeMatUpload || !state.newMat || !state.newMat.uploading) return;
    if (_activeMatUpload.paused) {
      _activeMatUpload.resume();
      state.newMat.uploadPaused = false;
      state.newMat.uploadStateLabel = "Возобновление…";
    } else {
      _activeMatUpload.pause();
      state.newMat.uploadPaused = true;
      state.newMat.uploadStateLabel = "Пауза";
    }
    renderApp();
  }

  function cancelMaterialUpload() {
    if (_activeMatUpload) {
      _activeMatUpload.cancel();
      _activeMatUpload = null;
    }
    if (state.newMat) {
      state.newMat.uploading = false;
      state.newMat.uploadPaused = false;
      state.newMat.uploadName = "";
      state.newMat.uploadPct = 0;
      state.newMat.uploadStats = "";
      state.newMat.uploadStateLabel = "";
    }
    renderApp();
  }

  async function handleMaterialFilesPick(files) {
    const list = Array.from(files || []).filter(Boolean);
    if (!list.length) return;
    if (!state.newMat || typeof state.newMat !== "object") {
      state.newMat = typeof TA.defaultNewMat === "function"
        ? TA.defaultNewMat()
        : { docTitle: "Материалы курса", section: "", title: "", contentMd: "", deliverableFormat: "", files: [] };
    }
    if (!Array.isArray(state.newMat.files)) state.newMat.files = [];

    let added = 0;
    for (const file of list.slice(0, 8)) {
      if ((Number(file.size) || 0) > MAX_MATERIAL_FILE_BYTES) {
        notify(`Файл «${file.name || ""}» превышает лимит 5 ГБ`);
        continue;
      }
      if ((Number(file.size) || 0) <= 0) {
        notify(`Пустой файл «${file.name || ""}» загрузить нельзя`);
        continue;
      }
      const ctrl = createUploadController();
      _activeMatUpload = ctrl;
      state.newMat.uploading = true;
      state.newMat.uploadPaused = false;
      state.newMat.uploadName = String(file.name || "Файл");
      state.newMat.uploadPct = 0;
      state.newMat.uploadStats = `0 Б / ${formatFileSizeRu(file.size)}`;
      state.newMat.uploadStateLabel = (Number(file.size) || 0) > CHUNKED_UPLOAD_THRESHOLD ? "Подготовка…" : "";
      renderApp();

      const res = await smartUploadFile(file, {
        scope: "material",
        controller: ctrl,
        onProgress: (info) => updateMaterialProgressDOM(info)
      });
      if (_activeMatUpload === ctrl) _activeMatUpload = null;

      if (res && res.cancelled) {
        notify("Загрузка отменена");
        break;
      }
      if (!res || !res.ok || !res.data) {
        notify((res && res.error) || "Не удалось загрузить файл");
        continue;
      }
      const d = res.data;
      const origName = String(d.originalName || file.name || "Файл");
      const ext = String(d.ext || "").trim().toUpperCase();
      state.newMat.files.push({
        url: String(d.url),
        name: origName,
        ext,
        sizeBytes: Number(d.sizeBytes || file.size || 0),
        sizeLabel: formatFileSizeRu(d.sizeBytes || file.size || 0)
      });
      if (!String(state.newMat.title || "").trim()) {
        state.newMat.title = origName.replace(/\.[^.]+$/, "") || origName;
      }
      added++;
    }
    if (state.newMat) {
      state.newMat.uploading = false;
      state.newMat.uploadPaused = false;
      state.newMat.uploadName = "";
      state.newMat.uploadPct = 0;
      state.newMat.uploadStats = "";
      state.newMat.uploadStateLabel = "";
    }
    renderApp();
    if (added > 0) notify(added === 1 ? "Файл загружен ✓" : `Загружено файлов: ${added} ✓`);
  }

  async function handlePreviewHomeworkFilesPick(pKey, files) {
    const pk = String(pKey || "").trim();
    const list = Array.from(files || []).filter(Boolean);
    if (!pk || !list.length) return;
    if (!state.previewAttempts || typeof state.previewAttempts !== "object") {
      state.previewAttempts = {};
    }
    let att = state.previewAttempts[pk];
    if (!att || !Array.isArray(att.files)) {
      att = { files: [], uploading: false, uploadName: "", uploadPct: 0, uploadStats: "", checked: false, ok: false };
      state.previewAttempts[pk] = att;
    }

    let added = 0;
    for (const file of list.slice(0, 8)) {
      const fSize = Number(file.size) || 0;
      if (fSize > MAX_MATERIAL_FILE_BYTES) {
        notify(`Файл «${file.name || ""}» превышает лимит 5 ГБ`);
        continue;
      }
      if (fSize <= 0) {
        notify(`Пустой файл «${file.name || ""}» загрузить нельзя`);
        continue;
      }
      att.uploading = true;
      att.uploadName = String(file.name || "Файл");
      att.uploadPct = 0;
      att.uploadStats = `0 Б / ${formatFileSizeRu(fSize)}`;
      renderApp();

      const res = await smartUploadFile(file, {
        scope: "homework",
        onProgress: (info) => {
          if (!info) return;
          att.uploadPct = Number(info.pct || 0);
          att.uploadStats = `${formatFileSizeRu(info.loadedBytes || 0)} / ${formatFileSizeRu(info.totalBytes || fSize)}`;
          renderApp();
        }
      });
      if (!res || !res.ok || !res.data) {
        notify((res && res.error) || "Не удалось загрузить файл");
        continue;
      }
      const d = res.data;
      const origName = String(d.originalName || file.name || "Файл");
      const ext = String(d.ext || "").trim().toUpperCase();
      att.files.push({
        url: String(d.url || ""),
        name: origName,
        ext,
        sizeBytes: Number(d.sizeBytes || fSize),
        sizeLabel: formatFileSizeRu(d.sizeBytes || fSize)
      });
      added++;
    }
    att.uploading = false;
    att.uploadName = "";
    att.uploadPct = 0;
    att.uploadStats = "";
    renderApp();
    if (added > 0) notify(added === 1 ? "Файл прикреплён ✓" : `Прикреплено файлов: ${added} ✓`);
  }

  async function handleEditorHomeworkFilesPick(files) {
    const list = Array.from(files || []).filter(Boolean);
    if (!list.length || !state.newStep || typeof state.newStep !== "object") return;
    if (!Array.isArray(state.newStep.hwFiles)) state.newStep.hwFiles = [];

    let added = 0;
    for (const file of list.slice(0, 8)) {
      const fSize = Number(file.size) || 0;
      if (fSize > MAX_MATERIAL_FILE_BYTES) {
        notify(`Файл «${file.name || ""}» превышает лимит 5 ГБ`);
        continue;
      }
      if (fSize <= 0) {
        notify(`Пустой файл «${file.name || ""}» загрузить нельзя`);
        continue;
      }
      state.newStep.hwUploading = true;
      state.newStep.hwUploadName = String(file.name || "Файл");
      state.newStep.hwUploadPct = 0;
      state.newStep.hwUploadStats = `0 Б / ${formatFileSizeRu(fSize)}`;
      renderApp();

      const res = await smartUploadFile(file, {
        scope: "homework",
        onProgress: (info) => {
          if (!info || !state.newStep) return;
          state.newStep.hwUploadPct = Number(info.pct || 0);
          state.newStep.hwUploadStats = `${formatFileSizeRu(info.loadedBytes || 0)} / ${formatFileSizeRu(info.totalBytes || fSize)}`;
          renderApp();
        }
      });
      if (!res || !res.ok || !res.data) {
        notify((res && res.error) || "Не удалось загрузить файл");
        continue;
      }
      const d = res.data;
      const origName = String(d.originalName || file.name || "Файл");
      const ext = String(d.ext || "").trim().toUpperCase();
      state.newStep.hwFiles.push({
        url: String(d.url || ""),
        name: origName,
        ext,
        sizeBytes: Number(d.sizeBytes || fSize),
        sizeLabel: formatFileSizeRu(d.sizeBytes || fSize)
      });
      added++;
    }
    if (state.newStep) {
      state.newStep.hwUploading = false;
      state.newStep.hwUploadName = "";
      state.newStep.hwUploadPct = 0;
      state.newStep.hwUploadStats = "";
    }
    if (added > 0 && typeof TA.scheduleStepAutoSave === "function") {
      TA.scheduleStepAutoSave(true);
    }
    renderApp();
    if (added > 0) notify(added === 1 ? "Файл загружен ✓" : `Загружено файлов: ${added} ✓`);
  }

  function applyMarkdownFormat(fmt, arg) {
    const el = resolveActiveMdTarget();
    if (!el) return;
    if (el.dataset && el.dataset.taMdLive) {
      applyLiveMarkdownFormat(el, fmt, arg);
      return;
    }
    const val = String(el.value || "");
    const start = typeof el.selectionStart === "number" ? el.selectionStart : val.length;
    const end = typeof el.selectionEnd === "number" ? el.selectionEnd : val.length;
    const sel = val.slice(start, end);

    const setCaretAndSync = (nextVal, selStart, selEnd, needRender) => {
      el.value = nextVal;
      syncMdFieldValue(el);
      if (needRender) {
        const snapId = el.id || "";
        const snapKey = (el.dataset && el.dataset.taInput) || "";
        const snapBi = (el.dataset && el.dataset.bulletIdx) || "";
        renderApp();
        if (typeof document !== "undefined") {
          const nextEl = snapId
            ? document.getElementById(snapId)
            : (snapKey === "nsBullet"
              ? document.querySelector(`#cb-lesson-form [data-ta-input="nsBullet"][data-bullet-idx="${snapBi}"]`)
              : null);
          if (nextEl) {
            _lastMdFieldEl = nextEl;
            if (typeof nextEl.focus === "function") nextEl.focus();
            if (typeof nextEl.setSelectionRange === "function") nextEl.setSelectionRange(selStart, selEnd);
          }
        }
      } else {
        if (typeof el.focus === "function") el.focus();
        if (typeof el.setSelectionRange === "function") el.setSelectionRange(selStart, selEnd);
      }
    };

    if (fmt === "table") {
      const before = val.slice(0, start);
      const after = val.slice(end);
      const lead = before && !before.endsWith("\n") ? "\n\n" : (before && !before.endsWith("\n\n") ? "\n" : "");
      const trail = after && !after.startsWith("\n") ? "\n\n" : "";
      const tpl = "| Колонка 1 | Колонка 2 |\n| --- | --- |\n| Значение 1 | Значение 2 |";
      const nextVal = before + lead + tpl + trail + after;
      const pos = before.length + lead.length + tpl.length;
      setCaretAndSync(nextVal, pos, pos, false);
      return;
    }

    if (fmt === "heading" || fmt === "quote" || fmt === "ulist") {
      const lineStart = val.lastIndexOf("\n", Math.max(0, start - 1)) + 1;
      let lineEnd = val.indexOf("\n", end);
      if (lineEnd < 0) lineEnd = val.length;
      const block = val.slice(lineStart, lineEnd);
      let nextBlock = "";
      if (fmt === "heading") {
        const reqLvl = (arg == null) ? -1 : Number(arg);
        if (reqLvl === 0) {
          nextBlock = block.split("\n").map((ln) => ln.replace(/^#{1,6}\s+/, "")).join("\n");
          const nextVal = val.slice(0, lineStart) + nextBlock + val.slice(lineEnd);
          setCaretAndSync(nextVal, lineStart, lineStart + nextBlock.length, false);
          return;
        }
        const lvl = (reqLvl >= 1 && reqLvl <= 6) ? reqLvl : 3;
        const prefix = "#".repeat(lvl) + " ";
        if (!block.trim()) {
          nextBlock = prefix + "Подзаголовок";
          const nextVal = val.slice(0, lineStart) + nextBlock + val.slice(lineEnd);
          setCaretAndSync(nextVal, lineStart + prefix.length, lineStart + nextBlock.length, false);
          return;
        }
        const lines = block.split("\n");
        const allSame = lines.every((ln) => ln.startsWith(prefix));
        nextBlock = lines.map((ln) => (allSame ? ln.slice(prefix.length) : prefix + ln.replace(/^#{1,6}\s+/, ""))).join("\n");
        const nextVal = val.slice(0, lineStart) + nextBlock + val.slice(lineEnd);
        setCaretAndSync(nextVal, lineStart, lineStart + nextBlock.length, false);
        return;
      }
      const prefix = fmt === "quote" ? "> " : "- ";
      const placeholder = fmt === "quote" ? "Цитата" : "Пункт списка";
      if (!block.trim()) {
        nextBlock = prefix + placeholder;
        const nextVal = val.slice(0, lineStart) + nextBlock + val.slice(lineEnd);
        setCaretAndSync(nextVal, lineStart + prefix.length, lineStart + nextBlock.length, false);
        return;
      }
      const lines = block.split("\n");
      const allPrefixed = lines.every((ln) => ln.startsWith(prefix));
      nextBlock = lines.map((ln) => (allPrefixed ? ln.slice(prefix.length) : prefix + ln)).join("\n");
      const nextVal = val.slice(0, lineStart) + nextBlock + val.slice(lineEnd);
      setCaretAndSync(nextVal, lineStart, lineStart + nextBlock.length, false);
      return;
    }

    let openTok = "**";
    let closeTok = "**";
    let placeholder = "текст";
    let needRender = false;
    if (fmt === "italic") { openTok = "*"; closeTok = "*"; placeholder = "курсив"; }
    else if (fmt === "underline") { openTok = "++"; closeTok = "++"; placeholder = "подчёркнутый"; }
    else if (fmt === "strike") { openTok = "~~"; closeTok = "~~"; placeholder = "зачёркнутый"; }
    else if (fmt === "code") { openTok = "`"; closeTok = "`"; placeholder = "код"; }
    else if (fmt === "color") { openTok = `{c:${arg || "blue"}}`; closeTok = "{/c}"; placeholder = "цветной текст"; needRender = true; }
    else if (fmt === "bg") { openTok = `{bg:${arg || "yellow"}}`; closeTok = "{/bg}"; placeholder = "выделенный текст"; needRender = true; }

    if (sel && sel.startsWith(openTok) && sel.endsWith(closeTok) && sel.length > openTok.length + closeTok.length) {
      const inner = sel.slice(openTok.length, sel.length - closeTok.length);
      const nextVal = val.slice(0, start) + inner + val.slice(end);
      setCaretAndSync(nextVal, start, start + inner.length, needRender);
      return;
    }
    if (start >= openTok.length && val.slice(start - openTok.length, start) === openTok && val.slice(end, end + closeTok.length) === closeTok) {
      const nextVal = val.slice(0, start - openTok.length) + sel + val.slice(end + closeTok.length);
      const nsStart = start - openTok.length;
      setCaretAndSync(nextVal, nsStart, nsStart + sel.length, needRender);
      return;
    }

    const inner = sel || placeholder;
    const inserted = openTok + inner + closeTok;
    const nextVal = val.slice(0, start) + inserted + val.slice(end);
    setCaretAndSync(nextVal, start + openTok.length, start + openTok.length + inner.length, needRender);
  }

  function closeMdPopoversDom() {
    state.mdPopover = "";
    const wrap = typeof document !== "undefined" ? document.querySelector("#cb-lesson-form .cb-md-toolbar-wrap") : null;
    if (!wrap || typeof wrap.querySelectorAll !== "function") return;
    wrap.querySelectorAll("[data-pop-panel]").forEach((p) => { p.hidden = true; });
    wrap.querySelectorAll("[data-a='ta-md-popover']").forEach((b) => {
      b.classList.remove("is-on");
      b.setAttribute("aria-expanded", "false");
    });
  }

  function syncCodeIdeMetrics(ta) {
    if (!ta) return;
    const val = String(ta.value || "");
    const lines = Math.max(1, val.split("\n").length);
    const wrap = ta.closest ? ta.closest(".cb-code-ide") : null;
    if (wrap) {
      const gutter = wrap.querySelector(".cb-code-gutter");
      if (gutter) {
        const nums = [];
        for (let i = 1; i <= lines; i++) nums.push(i);
        const nextTxt = nums.join("\n");
        if (gutter.textContent !== nextTxt) gutter.textContent = nextTxt;
        gutter.scrollTop = ta.scrollTop;
      }
      const cntEl = wrap.querySelector("[data-code-lines]");
      if (cntEl) cntEl.textContent = `${lines} стр.`;
    }
    const minH = ta.dataset && ta.dataset.codeIde === "preview" ? 136 : 118;
    const targetH = Math.max(minH, Math.min(360, lines * 21 + 20));
    ta.style.height = `${targetH}px`;
  }

  function applyCodeTextareaEdit(ta, nextVal, nextStart, nextEnd) {
    ta.value = nextVal;
    ta.selectionStart = nextStart;
    ta.selectionEnd = nextEnd;
    if (typeof TA.onInput === "function") TA.onInput(nextVal, ta.id || "", ta.dataset || {});
    syncCodeIdeMetrics(ta);
  }

  function handleCodeIdeKeyDown(e, ta) {
    if (!e || !ta) return false;
    const mod = e.metaKey || e.ctrlKey;
    const role = (ta.dataset && ta.dataset.codeIde) || "starter";
    if (mod && !e.altKey && e.key === "Enter") {
      e.preventDefault();
      if (role === "preview") {
        const pk = (ta.dataset && ta.dataset.pkey) || "";
        if (pk) runPreviewCodeTests(pk);
      } else if (getCodeLangObj(state.newStep.lang).runnable) {
        runEditorCodeTests(role === "solution" ? "solution" : "starter");
      }
      return true;
    }

    const val = String(ta.value || "");
    const start = Number(ta.selectionStart) || 0;
    const end = Number(ta.selectionEnd) || 0;
    const indentSize = Math.max(2, Math.min(8, Number(ta.dataset && ta.dataset.indent) || 4));
    const indentStr = " ".repeat(indentSize);

    if (e.key === "Tab") {
      e.preventDefault();
      if (start === end && !e.shiftKey) {
        const nextVal = val.slice(0, start) + indentStr + val.slice(end);
        applyCodeTextareaEdit(ta, nextVal, start + indentStr.length, start + indentStr.length);
        return true;
      }
      const lineStart = val.lastIndexOf("\n", start - 1) + 1;
      let lineEnd = val.indexOf("\n", end);
      if (lineEnd < 0) lineEnd = val.length;
      if (end > start && end === lineStart) lineEnd = Math.max(lineStart, end - 1);
      const block = val.slice(lineStart, lineEnd);
      const lines = block.split("\n");
      let firstDelta = 0;
      let totalDelta = 0;
      const updated = lines.map((ln, idx) => {
        if (e.shiftKey) {
          let rm = 0;
          if (ln.startsWith("\t")) rm = 1;
          else {
            while (rm < indentSize && ln[rm] === " ") rm += 1;
          }
          if (idx === 0) firstDelta = -rm;
          totalDelta -= rm;
          return ln.slice(rm);
        }
        if (idx === 0) firstDelta = indentSize;
        totalDelta += indentSize;
        return indentStr + ln;
      }).join("\n");
      const nextVal = val.slice(0, lineStart) + updated + val.slice(lineEnd);
      const nextStart = Math.max(lineStart, start + firstDelta);
      const nextEnd = Math.max(nextStart, end + totalDelta);
      applyCodeTextareaEdit(ta, nextVal, nextStart, nextEnd);
      return true;
    }

    if (e.key === "Enter" && !mod && !e.altKey) {
      e.preventDefault();
      _suppressCodeEnterUntil = Date.now() + 80;
      const lineStart = val.lastIndexOf("\n", start - 1) + 1;
      const beforeCaret = val.slice(lineStart, start);
      const leadMatch = /^[ \t]*/.exec(beforeCaret);
      let nextIndent = leadMatch ? leadMatch[0] : "";
      const trimmedRight = beforeCaret.replace(/\s+$/, "");
      if (trimmedRight.endsWith(":") || trimmedRight.endsWith("{")) {
        nextIndent += indentStr;
      }
      const inserted = "\n" + nextIndent;
      const nextVal = val.slice(0, start) + inserted + val.slice(end);
      const pos = start + inserted.length;
      applyCodeTextareaEdit(ta, nextVal, pos, pos);
      return true;
    }

    const pairs = { "(": ")", "[": "]", "{": "}", '"': '"', "'": "'" };
    if (pairs[e.key] && !mod && !e.altKey) {
      const closeCh = pairs[e.key];
      const nextCh = val[end] || "";
      const prevCh = start > 0 ? val[start - 1] : "";
      if (start !== end) {
        e.preventDefault();
        const sel = val.slice(start, end);
        const nextVal = val.slice(0, start) + e.key + sel + closeCh + val.slice(end);
        applyCodeTextareaEdit(ta, nextVal, start + 1, end + 1);
        return true;
      }
      const isQuote = e.key === '"' || e.key === "'";
      if (nextCh === closeCh && isQuote) {
        e.preventDefault();
        ta.selectionStart = ta.selectionEnd = start + 1;
        return true;
      }
      const allowQuote = !isQuote || !/[A-Za-zА-Яа-яЁё0-9_]/.test(prevCh);
      const allowAfter = !nextCh || /[\s)\]}\.,;:]/.test(nextCh);
      if (allowQuote && allowAfter) {
        e.preventDefault();
        const nextVal = val.slice(0, start) + e.key + closeCh + val.slice(end);
        applyCodeTextareaEdit(ta, nextVal, start + 1, start + 1);
        return true;
      }
    }

    if (e.key === "Backspace" && start === end && start > 0) {
      const pair = val.slice(start - 1, start + 1);
      if (pair === "()" || pair === "[]" || pair === "{}" || pair === '""' || pair === "''") {
        e.preventDefault();
        const nextVal = val.slice(0, start - 1) + val.slice(start + 1);
        applyCodeTextareaEdit(ta, nextVal, start - 1, start - 1);
        return true;
      }
    }
    return false;
  }

  function renderCodeIdeHTML(opts) {
    const langObj = getCodeLangObj(opts.langId);
    const val = String(opts.value || "");
    const lineCount = Math.max(1, val.split("\n").length);
    const gutterNums = [];
    for (let i = 1; i <= lineCount; i++) gutterNums.push(i);
    const minRows = opts.minRows || (opts.ideRole === "preview" ? 6 : 5);
    const rows = Math.max(minRows, Math.min(16, lineCount));
    const idAttr = opts.id ? ` id="${esc(opts.id)}"` : "";
    const pkeyAttr = opts.pkey ? ` data-pkey="${esc(opts.pkey)}"` : "";
    return `<div class="cb-code-ide" data-code-ide-wrap="${esc(opts.ideRole || "starter")}">
      <div class="cb-code-ide-head">
        <div class="cb-code-ide-title">
          <span class="cb-code-lang-dot is-${esc(langObj.id)}" aria-hidden="true"></span>
          <span class="cb-code-file">${esc(langObj.file)}</span>
          ${opts.label ? `<span class="cb-code-lbl">${esc(opts.label)}</span>` : ""}
          <span class="cb-code-lines-cnt tabular-nums" data-code-lines>${lineCount} стр.</span>
        </div>
        <div class="cb-code-ide-acts">${opts.headerActionsHtml || ""}</div>
      </div>
      <div class="cb-code-ide-body">
        <div class="cb-code-gutter tabular-nums" aria-hidden="true">${gutterNums.join("\n")}</div>
        <textarea class="cb-code-ta"${idAttr} data-ta-input="${esc(opts.inputKey)}"${pkeyAttr} data-code-ide="${esc(opts.ideRole || "starter")}" data-indent="${langObj.indent || 4}" rows="${rows}" spellcheck="false" autocomplete="off" autocorrect="off" autocapitalize="off" wrap="off" placeholder="${esc(opts.placeholder || "")}"${opts.disabled ? " disabled" : ""}>${esc(val)}</textarea>
      </div>
    </div>`;
  }

  async function runPythonSuiteAPI(code, tests) {
    const res = await fetch("/api/courses/run-python", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code, tests })
    });
    let data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok) {
      const msg = (data && ((data.detail && data.detail.message) || data.detail || data.message)) || (`HTTP ${res.status}`);
      throw new Error(typeof msg === "string" ? msg : "Не удалось выполнить проверку Python");
    }
    return data || {};
  }

  async function runEditorCodeTests(source) {
    const ns = state.newStep;
    if (!ns || ns.kind !== "code") return;
    if (!getCodeLangObj(ns.lang).runnable) {
      notify("Автозапуск в песочнице сейчас доступен для Python");
      return;
    }
    const useSol = source === "solution" || (source === "auto" && ns.solutionEnabled && String(ns.solutionCode || "").trim());
    const chosenSource = useSol ? "solution" : "starter";
    const rawCode = useSol ? String(ns.solutionCode || "") : String(ns.starterCode || "");
    if (!rawCode.trim()) {
      notify(useSol ? "Напишите эталонное решение перед запуском" : "Введите код или включите «Эталонное решение» вверху");
      return;
    }
    const allTests = Array.isArray(ns.tests) ? ns.tests : [];
    const prepared = [];
    const testIndices = [];
    allTests.forEach((t, ti) => {
      const stdinVal = String((t && t.stdin) || "").replace(/\r\n/g, "\n");
      const expVal = String((t && t.expected) || "").replace(/\r\n/g, "\n").trimEnd();
      if (stdinVal.trim() || expVal.trim()) {
        prepared.push({ stdin: stdinVal, expected: expVal, hidden: false });
        testIndices.push(ti);
      }
    });
    if (!prepared.length) {
      notify("Заполните хотя бы один тест-кейс (вход или ожидаемый вывод)");
      return;
    }
    state.codeEditorRun = { running: true, source: chosenSource, error: "", resultsByIdx: {}, passed: 0, total: prepared.length, ok: false, stale: false };
    renderApp();
    try {
      const data = await runPythonSuiteAPI(rawCode, prepared.slice(0, 12));
      const rawResults = Array.isArray(data.results) ? data.results : [];
      const resultsByIdx = {};
      rawResults.forEach((r, idx) => {
        const origIdx = testIndices[idx];
        if (origIdx !== undefined) resultsByIdx[origIdx] = r;
      });
      state.codeEditorRun = {
        running: false,
        source: chosenSource,
        error: data.error || "",
        resultsByIdx,
        passed: Number(data.passed) || 0,
        total: Number(data.total) || prepared.length,
        ok: Boolean(data.ok && !data.error),
        stale: false
      };
    } catch (err) {
      state.codeEditorRun = {
        running: false,
        source: chosenSource,
        error: (err && err.message) || "Не удалось связаться с сервером проверки Python.",
        resultsByIdx: {},
        passed: 0,
        total: prepared.length,
        ok: false,
        stale: false
      };
    }
    renderApp();
  }

  async function runPreviewCodeTests(pKey) {
    const step = TA.findStepByPreviewKey(pKey);
    if (!step || TA.stepLogicalKind(step) !== "code") return;
    if (!getCodeLangObj(step.lang).runnable) return;
    const att = state.previewAttempts[pKey] || (state.previewAttempts[pKey] = TA.initPreviewAttempt(step));
    if (att.running || !String(att.code || "").trim()) return;
    const rawTests = Array.isArray(step.tests) ? step.tests.filter((t) => t && (String(t.stdin || "").trim() || String(t.expected || "").trim())) : [];
    if (!rawTests.length) {
      notify("Добавьте хотя бы один тест-кейс для проверки");
      return;
    }
    att.running = true;
    att.runError = "";
    renderApp();
    try {
      const payloadTests = rawTests.slice(0, 12).map((t) => ({
        stdin: String(t.stdin || ""),
        expected: String(t.expected || ""),
        hidden: !!t.hidden
      }));
      const data = await runPythonSuiteAPI(att.code, payloadTests);
      att.running = false;
      att.results = Array.isArray(data.results) ? data.results : [];
      att.runError = data.error || "";
      att.checked = !att.runError;
      att.ok = Boolean(data.ok && !att.runError);
      if (att.ok && typeof TA.markPreviewKeyDone === "function") {
        TA.markPreviewKeyDone(pKey, "solved");
      }
    } catch (err) {
      att.running = false;
      att.runError = (err && err.message) || "Не удалось связаться с сервером проверки Python.";
    }
    renderApp();
  }

  function reorderTopicSteps(fromIdx, toIdx) {
    flushPendingStepAutoSave();
    const cur = TA.getActiveStudioCourse();
    if (!cur) return;
    const steps = (cur.templateSteps || []).slice();
    const hier = TA.normalizeCourseHierarchy(steps);
    const topic = TA.findTopicInHierarchy(hier, state.courseTopicId);
    if (!topic || !Array.isArray(topic.steps)) return;
    const len = topic.steps.length;
    if (!Number.isInteger(fromIdx) || !Number.isInteger(toIdx) || fromIdx < 0 || toIdx < 0 || fromIdx >= len || toIdx >= len || fromIdx === toIdx) return;

    const flatIndices = topic.steps.map((r) => r.flatIdx);
    const reordered = flatIndices.map((fi) => steps[fi]);
    const moved = reordered.splice(fromIdx, 1)[0];
    reordered.splice(toIdx, 0, moved);
    for (let k = 0; k < flatIndices.length; k++) {
      steps[flatIndices[k]] = reordered[k];
    }

    const oldCur = state.courseStepIdx;
    let nextCur = oldCur;
    if (oldCur === fromIdx) nextCur = toIdx;
    else if (fromIdx < oldCur && oldCur <= toIdx) nextCur = oldCur - 1;
    else if (toIdx <= oldCur && oldCur < fromIdx) nextCur = oldCur + 1;

    state.courseStepIdx = nextCur;
    state.stepKindMenuIdx = -1;
    if (nextCur >= 0 && nextCur < flatIndices.length) {
      state.editingStepIdx = flatIndices[nextCur];
    }
    TA.commitCourseSteps(cur, steps);
  }

  function makeStepDragGhost(pill, rect) {
    if (!pill || typeof document === "undefined" || typeof pill.cloneNode !== "function") return null;
    const ghost = pill.cloneNode(true);
    ghost.removeAttribute("data-step-drag-idx");
    ghost.removeAttribute("data-step-idx");
    if (typeof ghost.querySelectorAll === "function") {
      ghost.querySelectorAll("[data-tip], [data-cb-tip], [data-a], [data-step-grip]").forEach((ch) => {
        ch.removeAttribute("data-tip");
        ch.removeAttribute("data-cb-tip");
        ch.removeAttribute("data-a");
        ch.removeAttribute("data-step-grip");
      });
    }
    ghost.classList.remove("is-drag-shifting", "is-drag-placeholder", "is-dragging");
    ghost.classList.add("cb-step-drag-ghost");
    ghost.style.left = `${rect.left}px`;
    ghost.style.top = `${rect.top}px`;
    ghost.style.width = `${rect.width}px`;
    ghost.style.height = `${rect.height}px`;
    ghost.style.transform = "translate3d(0px, -2px, 0) scale(1.06)";
    if (document.body && typeof document.body.appendChild === "function") {
      document.body.appendChild(ghost);
    }
    return ghost;
  }

  function applyStepDragTransforms(drag, finalIdx) {
    const { pills, rects, originMidX, fromIdx, gap } = drag;
    const dragPitch = (rects[fromIdx] ? rects[fromIdx].width : 90) + gap;
    let phShift = 0;
    for (let i = 0; i < pills.length; i++) {
      if (i === fromIdx) continue;
      const cellW = (rects[i] ? rects[i].width : 90) + gap;
      if (fromIdx < finalIdx && i > fromIdx && i <= finalIdx) {
        pills[i].style.transform = `translate3d(${-dragPitch}px, 0, 0)`;
        phShift += cellW;
      } else if (finalIdx < fromIdx && i >= finalIdx && i < fromIdx) {
        pills[i].style.transform = `translate3d(${dragPitch}px, 0, 0)`;
        phShift -= cellW;
      } else {
        pills[i].style.transform = "translate3d(0, 0, 0)";
      }
    }
    if (pills[fromIdx]) {
      pills[fromIdx].style.transform = `translate3d(${phShift}px, 0, 0)`;
    }
    drag.finalIdx = finalIdx;
    drag.placeholderShift = phShift;
    return originMidX;
  }

  function ensureStepDragListeners() {
    if (_dragBound || typeof document === "undefined" || typeof document.addEventListener !== "function") return;
    _dragBound = true;

    document.addEventListener("pointerdown", (e) => {
      if (!e || (e.pointerType === "mouse" && e.button !== 0)) return;
      const target = e.target && typeof e.target.closest === "function" ? e.target : null;
      if (!target) return;

      const resizeHandle = target.closest("[data-img-resize]");
      if (resizeHandle) {
        const wrap = resizeHandle.closest(".cb-live-img-wrap");
        const stage = wrap && wrap.querySelector ? wrap.querySelector(".cb-live-img-stage") : null;
        const liveEl = wrap && wrap.closest ? wrap.closest("[data-ta-md-live]") : null;
        if (wrap && stage && liveEl) {
          e.preventDefault();
          e.stopPropagation();
          const stRect = typeof stage.getBoundingClientRect === "function" ? stage.getBoundingClientRect() : null;
          const liveRect = typeof liveEl.getBoundingClientRect === "function" ? liveEl.getBoundingClientRect() : null;
          const curW = (stRect && stRect.width) || Number(wrap.dataset && wrap.dataset.imgWidth) || 320;
          const maxW = Math.max(240, ((liveRect && liveRect.width) ? liveRect.width - 36 : 800));
          wrap.classList.add("is-resizing");
          _imgResize = {
            pointerId: e.pointerId,
            wrap,
            stage,
            liveEl,
            lbl: wrap.querySelector ? wrap.querySelector("[data-img-size-lbl]") : null,
            side: (resizeHandle.dataset && resizeHandle.dataset.imgResize) || "right",
            align: (wrap.dataset && wrap.dataset.imgAlign) || "left",
            startX: e.clientX,
            startW: curW,
            maxW
          };
        }
        return;
      }

      const topicGrip = target.closest("[data-topic-grip]");
      const topicRow = target.closest(".cb-topic-row-wrap[data-topic-drag-id]");
      if (topicRow && !topicRow.classList.contains("is-editing") && !target.closest(".cb-topic-acts, .is-inline-editing, input, textarea, button[data-a='ta-topic-edit-open'], button[data-a='ta-topic-delete'], button[data-a='ta-topic-edit-save']")) {
        const topicId = topicRow.dataset.topicDragId || "";
        const modId = topicRow.dataset.topicModId || "";
        const originModEl = topicRow.closest(".crs-mod[data-mod-id]");
        if (topicId && modId && originModEl) {
          const initRows = Array.from(originModEl.querySelectorAll(".cb-topic-row-wrap[data-topic-drag-id]"));
          const fromIdx = Math.max(0, initRows.indexOf(topicRow));
          cleanupTopicDragVisuals();
          _topicDrag = {
            pointerId: e.pointerId,
            topicId,
            fromModId: modId,
            originModEl,
            fromIdx,
            targetModId: modId,
            finalIdx: fromIdx,
            renderedModId: modId,
            renderedIdx: fromIdx,
            startX: e.clientX,
            startY: e.clientY,
            startScrollY: getViewportScrollY(),
            active: false,
            immediate: !!topicGrip,
            rowWrap: topicRow,
            rowLine: topicRow.querySelector ? (topicRow.querySelector(".cb-topic-row-line") || topicRow) : topicRow,
            originRows: [],
            originRects: [],
            originRect: null,
            originMidY: [],
            rowGap: 6,
            placeholderShiftY: 0
          };
          if (topicGrip) e.preventDefault();
          return;
        }
      }

      if (target.closest(".cb-step-mini-btn")) return;
      const grip = target.closest("[data-step-grip]");
      const pill = target.closest(".cb-step-pill-edit[data-step-drag-idx]");
      if (!pill) return;
      const strip = pill.closest(".crs-step-strip");
      if (!strip) return;
      const fromIdx = Number(pill.dataset.stepDragIdx);
      if (!Number.isInteger(fromIdx)) return;
      cleanupStepDragVisuals();
      _ptrDrag = {
        pointerId: e.pointerId,
        fromIdx,
        finalIdx: fromIdx,
        renderedIdx: -1,
        startX: e.clientX,
        startY: e.clientY,
        lastX: e.clientX,
        active: false,
        immediate: !!grip,
        pill,
        strip,
        pills: [],
        rects: [],
        originMidX: [],
        gap: 6,
        ghost: null,
        placeholderShift: 0
      };
      if (grip) e.preventDefault();
    }, { passive: false });

    document.addEventListener("pointermove", (e) => {
      if (_imgResize) {
        if (_imgResize.pointerId != null && e.pointerId != null && e.pointerId !== _imgResize.pointerId) return;
        e.preventDefault();
        const mult = _imgResize.side === "left"
          ? (_imgResize.align === "center" ? -2 : -1)
          : (_imgResize.align === "center" ? 2 : 1);
        const nextW = Math.round(Math.max(120, Math.min(_imgResize.maxW, _imgResize.startW + (e.clientX - _imgResize.startX) * mult)));
        if (_imgResize.stage && _imgResize.stage.style) _imgResize.stage.style.width = `${nextW}px`;
        if (_imgResize.wrap && _imgResize.wrap.dataset) _imgResize.wrap.dataset.imgWidth = String(nextW);
        if (_imgResize.lbl) _imgResize.lbl.textContent = `${nextW} px`;
        return;
      }
      if (_topicDrag) {
        if (_topicDrag.pointerId != null && e.pointerId != null && e.pointerId !== _topicDrag.pointerId) return;
        const dx = e.clientX - _topicDrag.startX;
        const dy = e.clientY - _topicDrag.startY;
        const thr = _topicDrag.immediate ? 2 : 6;
        if (!_topicDrag.active) {
          if (Math.hypot(dx, dy) < thr) return;
          if (!_topicDrag.immediate && Math.abs(dx) > Math.abs(dy) * 1.4) {
            _topicDrag = null;
            return;
          }
          const tip = document.getElementById("tip");
          if (tip) tip.hidden = true;
          const originRows = Array.from(_topicDrag.originModEl.querySelectorAll(".cb-topic-row-wrap[data-topic-drag-id]"));
          const originRects = originRows.map((row) => (typeof row.getBoundingClientRect === "function" ? row.getBoundingClientRect() : { left: 0, top: 0, width: 420, height: 48 }));
          const originIdx = Math.max(0, originRows.indexOf(_topicDrag.rowWrap));
          const rowLineRect = typeof _topicDrag.rowLine.getBoundingClientRect === "function"
            ? _topicDrag.rowLine.getBoundingClientRect()
            : (originRects[originIdx] || { left: 0, top: 0, width: 420, height: 48 });
          const rawGap = originRects.length > 1 ? Math.round(originRects[1].top - (originRects[0].top + originRects[0].height)) : 6;
          const rowGap = Math.max(4, Math.min(16, Number.isFinite(rawGap) ? rawGap : 6));
          _topicDrag.originRows = originRows;
          _topicDrag.originRects = originRects;
          _topicDrag.fromIdx = originIdx;
          _topicDrag.finalIdx = originIdx;
          _topicDrag.renderedIdx = originIdx;
          _topicDrag.originRect = originRects[originIdx] || rowLineRect;
          _topicDrag.originMidY = originRects.map((r) => r.top + r.height / 2);
          _topicDrag.rowGap = rowGap;
          _topicDrag.startScrollY = getViewportScrollY();
          _topicDragGhost = makeTopicDragGhost(_topicDrag.rowLine, rowLineRect);
          _topicDrag.active = true;
          _topicDrag.rowWrap.classList.add("is-topic-placeholder");
          originRows.forEach((row) => row.classList.add("is-topic-shifting"));
          if (document.body && document.body.classList) {
            document.body.classList.add("cb-is-reordering");
          }
        }
        e.preventDefault();
        if (_topicDragGhost) {
          const dxClamped = Math.max(-16, Math.min(16, dx * 0.16));
          _topicDragGhost.style.transform = `translate3d(${dxClamped}px, ${dy}px, 0) scale(1.012)`;
        }
        const ghostCenterY = _topicDrag.originRect.top + _topicDrag.originRect.height / 2 + dy;
        const bestMod = findDropModuleEl(ghostCenterY);
        const targetModId = (bestMod && bestMod.dataset && bestMod.dataset.modId) || _topicDrag.fromModId;

        if (targetModId === _topicDrag.fromModId) {
          clearTopicDropIndicators();
          const scrollDy = getViewportScrollY() - _topicDrag.startScrollY;
          const midY = _topicDrag.originMidY;
          const fromIdx = _topicDrag.fromIdx;
          let finalIdx = fromIdx;
          if (midY[fromIdx] != null) {
            const originMidCur = midY[fromIdx] - scrollDy;
            if (ghostCenterY > originMidCur) {
              for (let j = fromIdx + 1; j < midY.length; j++) {
                if (ghostCenterY > (midY[j] - scrollDy)) finalIdx = j;
              }
            } else if (ghostCenterY < originMidCur) {
              for (let j = fromIdx - 1; j >= 0; j--) {
                if (ghostCenterY < (midY[j] - scrollDy)) finalIdx = j;
              }
            }
          }
          _topicDrag.targetModId = _topicDrag.fromModId;
          if (_topicDrag.renderedModId !== _topicDrag.fromModId || finalIdx !== _topicDrag.renderedIdx) {
            _topicDrag.renderedModId = _topicDrag.fromModId;
            _topicDrag.renderedIdx = finalIdx;
            applySameModTopicTransforms(_topicDrag, finalIdx);
          }
        } else {
          if (_topicDrag.renderedModId === _topicDrag.fromModId && _topicDrag.renderedIdx !== _topicDrag.fromIdx) {
            applySameModTopicTransforms(_topicDrag, _topicDrag.fromIdx);
          }
          const insertIdx = updateCrossModDropIndicator(bestMod, ghostCenterY);
          _topicDrag.targetModId = targetModId;
          _topicDrag.finalIdx = insertIdx;
          _topicDrag.renderedModId = targetModId;
          _topicDrag.renderedIdx = insertIdx;
          _topicDrag.placeholderShiftY = 0;
        }
        return;
      }
      if (!_ptrDrag) return;
      if (_ptrDrag.pointerId != null && e.pointerId != null && e.pointerId !== _ptrDrag.pointerId) return;
      const dx = e.clientX - _ptrDrag.startX;
      const dy = e.clientY - _ptrDrag.startY;
      const thr = _ptrDrag.immediate ? 2 : 6;
      if (!_ptrDrag.active) {
        if (Math.hypot(dx, dy) < thr) return;
        if (!_ptrDrag.immediate && Math.abs(dy) > Math.abs(dx) * 1.4) {
          _ptrDrag = null;
          return;
        }
        const tip = document.getElementById("tip");
        if (tip) tip.hidden = true;
        const pills = Array.from(_ptrDrag.strip.querySelectorAll(".cb-step-pill-edit[data-step-drag-idx]"));
        const rects = pills.map((p) => (typeof p.getBoundingClientRect === "function" ? p.getBoundingClientRect() : { left: 0, top: 0, width: 90, height: 34 }));
        const originRect = rects[_ptrDrag.fromIdx];
        if (!originRect) {
          _ptrDrag = null;
          return;
        }
        const gap = rects.length > 1 ? Math.max(2, Math.round(rects[1].left - (rects[0].left + rects[0].width))) : 6;
        const originMidX = rects.map((r) => r.left + r.width / 2);
        const ghost = makeStepDragGhost(_ptrDrag.pill, originRect);
        _ptrDragGhost = ghost;
        _ptrDrag.active = true;
        _ptrDrag.pills = pills;
        _ptrDrag.rects = rects;
        _ptrDrag.originRect = originRect;
        _ptrDrag.originMidX = originMidX;
        _ptrDrag.gap = gap;
        _ptrDrag.ghost = ghost;
        _ptrDrag.pill.classList.add("is-drag-placeholder");
        pills.forEach((p) => p.classList.add("is-drag-shifting"));
        if (document.body && document.body.classList) {
          document.body.classList.add("cb-is-reordering");
        }
      }
      e.preventDefault();
      const dyClamped = Math.max(-12, Math.min(12, dy * 0.25));
      const vx = e.clientX - _ptrDrag.lastX;
      const tilt = Math.max(-3, Math.min(3, vx * 0.25));
      _ptrDrag.lastX = e.clientX;
      if (_ptrDrag.ghost) {
        _ptrDrag.ghost.style.transform = `translate3d(${dx}px, ${dyClamped - 2}px, 0) scale(1.06) rotate(${tilt.toFixed(2)}deg)`;
      }
      const { originRect, originMidX, fromIdx } = _ptrDrag;
      const ghostCenterX = originRect.left + originRect.width / 2 + dx;
      let finalIdx = fromIdx;
      if (ghostCenterX > originMidX[fromIdx]) {
        for (let j = fromIdx + 1; j < originMidX.length; j++) {
          if (ghostCenterX > originMidX[j]) finalIdx = j;
        }
      } else if (ghostCenterX < originMidX[fromIdx]) {
        for (let j = fromIdx - 1; j >= 0; j--) {
          if (ghostCenterX < originMidX[j]) finalIdx = j;
        }
      }
      if (finalIdx !== _ptrDrag.renderedIdx) {
        _ptrDrag.renderedIdx = finalIdx;
        applyStepDragTransforms(_ptrDrag, finalIdx);
      }
    }, { passive: false });

    document.addEventListener("pointerup", () => {
      if (_imgResize) {
        const drag = _imgResize;
        _imgResize = null;
        if (drag.wrap && drag.wrap.classList) drag.wrap.classList.remove("is-resizing");
        if (drag.liveEl) syncLiveMdElement(drag.liveEl);
        return;
      }
      if (_topicDrag) {
        const drag = _topicDrag;
        _topicDrag = null;
        if (!drag.active) return;
        _suppressNextClickUntil = Date.now() + 300;
        const targetModId = drag.targetModId || drag.fromModId;
        const sameMod = targetModId === drag.fromModId;
        if (sameMod && _topicDragGhost) {
          const scrollDy = getViewportScrollY() - drag.startScrollY;
          const settleY = (drag.placeholderShiftY || 0) - scrollDy;
          _topicDragGhost.classList.add("is-settling");
          _topicDragGhost.style.transform = `translate3d(0px, ${settleY}px, 0) scale(1)`;
          _topicSettleTimer = setTimeout(() => {
            _topicSettleTimer = null;
            cleanupTopicDragVisuals();
            if (drag.finalIdx !== drag.fromIdx && typeof TA.reorderCourseTopic === "function") {
              TA.reorderCourseTopic(drag.topicId, drag.fromModId, drag.finalIdx, { isFinalIdx: true });
            }
          }, 160);
        } else {
          cleanupTopicDragVisuals();
          if (typeof TA.reorderCourseTopic === "function") {
            if (!sameMod || drag.finalIdx !== drag.fromIdx) {
              TA.reorderCourseTopic(drag.topicId, targetModId, drag.finalIdx, { isFinalIdx: true });
            }
          }
        }
        return;
      }
      if (!_ptrDrag) return;
      const drag = _ptrDrag;
      _ptrDrag = null;
      if (!drag.active) return;
      _suppressNextClickUntil = Date.now() + 260;
      const { fromIdx, finalIdx, ghost, placeholderShift } = drag;
      if (ghost) {
        ghost.classList.add("is-settling");
        ghost.style.transform = `translate3d(${placeholderShift}px, 0px, 0) scale(1) rotate(0deg)`;
      }
      _ptrSettleTimer = setTimeout(() => {
        _ptrSettleTimer = null;
        cleanupStepDragVisuals();
        if (Number.isInteger(fromIdx) && Number.isInteger(finalIdx) && fromIdx !== finalIdx) {
          reorderTopicSteps(fromIdx, finalIdx);
        }
      }, 165);
    });

    document.addEventListener("pointercancel", () => {
      if (_imgResize) {
        const drag = _imgResize;
        _imgResize = null;
        if (drag.wrap && drag.wrap.classList) drag.wrap.classList.remove("is-resizing");
        if (drag.liveEl) syncLiveMdElement(drag.liveEl);
      }
      if (_topicDrag) {
        _topicDrag = null;
        cleanupTopicDragVisuals();
      }
      if (!_ptrDrag) return;
      _ptrDrag = null;
      cleanupStepDragVisuals();
    });

    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener("blur", () => {
        if (_imgResize) {
          const drag = _imgResize;
          _imgResize = null;
          if (drag.wrap && drag.wrap.classList) drag.wrap.classList.remove("is-resizing");
          if (drag.liveEl) syncLiveMdElement(drag.liveEl);
        }
        if (_topicDrag) {
          _topicDrag = null;
          cleanupTopicDragVisuals();
        }
        if (_ptrDrag) {
          _ptrDrag = null;
          cleanupStepDragVisuals();
        }
      });
    }

    document.addEventListener("click", (e) => {
      if (Date.now() < _suppressNextClickUntil) {
        e.preventDefault();
        e.stopPropagation();
      }
    }, true);

    document.addEventListener("mousedown", (e) => {
      const target = e && e.target && typeof e.target.closest === "function" ? e.target : null;
      if (target && target.closest("[data-a^='ta-md-'], [data-a^='ta-tbl-'], [data-a^='ta-img-'], [data-a^='ta-file-']")) {
        e.preventDefault();
      }
    });

    document.addEventListener("change", (e) => {
      const target = e && e.target;
      if (!target || !target.dataset) return;
      if (target.dataset.cbCodeLang === "1") {
        const wrap = target.closest ? target.closest(".cb-live-code-wrap") : null;
        const liveEl = wrap && wrap.closest ? wrap.closest("[data-ta-md-live]") : null;
        if (wrap) {
          if (wrap.dataset) wrap.dataset.codeLang = target.value || "auto";
          syncLiveCodeWrap(wrap);
          if (liveEl) syncLiveMdElement(liveEl);
        }
        return;
      }
      if (target.dataset.cbImgUpload === "1") {
        const files = Array.from(target.files || []);
        try { target.value = ""; } catch (err) { /* ignore */ }
        if (files.length) insertCourseImageFiles(files);
        return;
      }
      if (target.dataset.cbFileUpload === "1") {
        const files = Array.from(target.files || []);
        try { target.value = ""; } catch (err) { /* ignore */ }
        if (files.length) insertCourseAnyFiles(files);
        return;
      }
      if (target.dataset.cbMatFileUpload === "1") {
        const files = Array.from(target.files || []);
        try { target.value = ""; } catch (err) { /* ignore */ }
        if (files.length) handleMaterialFilesPick(files);
        return;
      }
      if (target.dataset.cbNsHwUpload === "1") {
        const files = Array.from(target.files || []);
        try { target.value = ""; } catch (err) { /* ignore */ }
        if (files.length) handleEditorHomeworkFilesPick(files);
        return;
      }
      if (target.dataset.cbPrevHwUpload === "1") {
        const pKey = String(target.dataset.pkey || "");
        const files = Array.from(target.files || []);
        try { target.value = ""; } catch (err) { /* ignore */ }
        if (files.length) handlePreviewHomeworkFilesPick(pKey, files);
      }
    });

    document.addEventListener("focusin", (e) => {
      const target = e && e.target;
      if (target && target.dataset && target.dataset.cbGrpInput) {
        if (typeof TA.refreshGroupPickerDropdownDOM === "function") TA.refreshGroupPickerDropdownDOM(target.dataset.cbGrpInput);
      }
      if (target && target.closest && target.closest("#cb-lesson-form")) {
        if (target.dataset && target.dataset.taMdLive) {
          _lastMdFieldEl = target;
          updateMdToolbarActiveState();
        } else if (target.closest(".cb-live-code-wrap")) {
          const liveParent = target.closest("[data-ta-md-live]");
          if (liveParent) _lastMdFieldEl = liveParent;
        } else if ((target.tagName === "TEXTAREA" || target.tagName === "INPUT") && target.dataset && MD_ELIGIBLE_INPUTS.has(target.dataset.taInput)) {
          _lastMdFieldEl = target;
        }
      }
      updateActiveObsidianLines();
    });

    document.addEventListener("focusout", () => {
      if (typeof setTimeout === "function") {
        setTimeout(() => {
          updateActiveObsidianLines();
          updateMdToolbarActiveState();
        }, 0);
      } else {
        updateActiveObsidianLines();
      }
    });

    document.addEventListener("compositionstart", () => {
      _isMdComposing = true;
    });

    document.addEventListener("compositionend", (e) => {
      _isMdComposing = false;
      const target = e && e.target;
      const liveEl = target && target.closest ? target.closest("[data-ta-md-live]") : null;
      if (liveEl) handleLiveMarkdownInput(liveEl);
    });

    document.addEventListener("beforeinput", (e) => {
      const target = e && e.target;
      if (!target || !target.closest) return;
      if (target.dataset && target.dataset.cbCodeTa === "1") return;
      const liveEl = target.closest("[data-ta-md-live]");
      if (liveEl && (e.inputType === "insertParagraph" || e.inputType === "insertLineBreak")) {
        if (Date.now() <= _suppressMdEnterUntil) {
          _suppressMdEnterUntil = 0;
          e.preventDefault();
        }
        return;
      }
      if (target.tagName === "TEXTAREA" && target.dataset && target.dataset.codeIde && Date.now() <= _suppressCodeEnterUntil) {
        if (e.inputType === "insertLineBreak" || e.inputType === "insertParagraph" || e.data === "\n" || e.data === "\r") {
          _suppressCodeEnterUntil = 0;
          e.preventDefault();
        }
      }
    });

    document.addEventListener("input", (e) => {
      const target = e && e.target;
      if (!target) return;
      if (target.dataset && target.dataset.cbCodeTa === "1") {
        const wrap = target.closest ? target.closest(".cb-live-code-wrap") : null;
        const liveEl = wrap && wrap.closest ? wrap.closest("[data-ta-md-live]") : null;
        if (wrap) syncLiveCodeWrap(wrap);
        if (liveEl) syncLiveMdElement(liveEl);
        return;
      }
      if (target.tagName === "TEXTAREA" && target.dataset && target.dataset.codeIde) {
        syncCodeIdeMetrics(target);
        return;
      }
      if (target.tagName === "TEXTAREA" && target.dataset && target.dataset.autogrow === "1") {
        syncMdTextareaHeight(target);
      }
      if (!target.closest) return;
      const liveEl = target.closest ? target.closest("[data-ta-md-live]") : null;
      if (!liveEl) return;
      handleLiveMarkdownInput(liveEl);
    });

    document.addEventListener("scroll", (e) => {
      const target = e && e.target;
      if (!target || target.tagName !== "TEXTAREA" || !target.dataset || !target.dataset.codeIde) return;
      const wrap = target.closest ? target.closest(".cb-code-ide") : null;
      const gutter = wrap ? wrap.querySelector(".cb-code-gutter") : null;
      if (gutter) gutter.scrollTop = target.scrollTop;
    }, true);

    document.addEventListener("keydown", (e) => {
      const target = e && e.target;
      if (target && (target.id === "cb-inline-topic-title" || target.id === "cb-inline-topic-code")) {
        if (e.key === "Enter") {
          e.preventDefault();
          const wrap = target.closest ? target.closest(".cb-topic-row-wrap") : null;
          const saveBtn = wrap && wrap.querySelector ? wrap.querySelector('[data-a="ta-topic-edit-save"]') : null;
          if (saveBtn && typeof saveBtn.click === "function") saveBtn.click();
          return;
        }
        if (e.key === "Escape") {
          e.preventDefault();
          state.editingTopicId = "";
          renderApp();
          return;
        }
      }
      if (target && (target.id === "cb-inline-mod-title" || target.id === "cb-inline-mod-sub")) {
        if (e.key === "Enter") {
          e.preventDefault();
          const headRow = target.closest ? target.closest(".cb-mod-head-row") : null;
          const saveBtn = headRow && headRow.querySelector ? headRow.querySelector('[data-a="ta-mod-edit-save"]') : null;
          if (saveBtn && typeof saveBtn.click === "function") saveBtn.click();
          return;
        }
        if (e.key === "Escape") {
          e.preventDefault();
          state.editingModId = "";
          renderApp();
          return;
        }
      }
      if (e.key === "Escape" && state.groupPickerOpen) {
        e.preventDefault();
        state.groupPickerOpen = "";
        renderApp();
        return;
      }
      if (target && target.dataset && target.dataset.cbGrpInput) {
        const pref = target.dataset.cbGrpInput;
        const draft = pref === "nc" ? state.newCourse : state.editCourse;
        if (e.key === "Escape") {
          e.preventDefault();
          state.groupPickerOpen = "";
          renderApp();
          return;
        }
        if (e.key === "Enter") {
          e.preventDefault();
          const qVal = String(target.value || "").trim();
          if (qVal) {
            const curG = Array.isArray(draft.groups) ? [...draft.groups] : [];
            const matches = typeof TA.filterGroupSuggestions === "function" ? TA.filterGroupSuggestions(qVal, curG) : [];
            const dispFn = TA.displayGroupName || ((x) => String(x || "").trim());
            const firstNew = matches.find((m) => !curG.some((x) => dispFn(x) === dispFn(m.code)));
            const toAdd = firstNew ? dispFn(firstNew.code) : dispFn(qVal);
            if (toAdd && !curG.some((x) => dispFn(x) === toAdd)) curG.push(toAdd);
            draft.groups = curG;
            draft.groupDraft = "";
            state.groupPickerOpen = pref;
            renderApp();
            setTimeout(() => {
              const nextInp = document.getElementById(`cb-${pref}-group-draft`);
              if (nextInp && typeof nextInp.focus === "function") nextInp.focus();
            }, 0);
          }
          return;
        }
        if (e.key === "Backspace" && !target.value && Array.isArray(draft.groups) && draft.groups.length) {
          e.preventDefault();
          draft.groups = draft.groups.slice(0, -1);
          state.groupPickerOpen = pref;
          renderApp();
          setTimeout(() => {
            const nextInp = document.getElementById(`cb-${pref}-group-draft`);
            if (nextInp && typeof nextInp.focus === "function") nextInp.focus();
          }, 0);
        }
        return;
      }
      if (target && target.dataset && target.dataset.cbCodeTa === "1") {
        handleLiveCodeTaKeyDown(e, target);
        return;
      }
      if (target && target.tagName === "TEXTAREA" && target.dataset && target.dataset.codeIde) {
        handleCodeIdeKeyDown(e, target);
        return;
      }
      const liveEl = target && target.closest ? target.closest("[data-ta-md-live]") : null;
      if (!liveEl) return;
      const mod = e.metaKey || e.ctrlKey;
      if (mod && !e.altKey) {
        const low = String(e.key || "").toLowerCase();
        if (low === "b") { e.preventDefault(); applyLiveMarkdownFormat(liveEl, "bold"); return; }
        if (low === "i") { e.preventDefault(); applyLiveMarkdownFormat(liveEl, "italic"); return; }
        if (low === "u") { e.preventDefault(); applyLiveMarkdownFormat(liveEl, "underline"); return; }
      }
      if (handleLiveMarkdownKeyDown(e, liveEl)) {
        return;
      }
      const sel = typeof window !== "undefined" && typeof window.getSelection === "function" ? window.getSelection() : null;
      const anchor = sel && sel.rangeCount ? sel.anchorNode : null;
      const cell = anchor ? findAncestorTagInRoot(anchor, liveEl, (el) => el.tagName === "TD" || el.tagName === "TH") : null;
      if (cell) {
        const tbl = cell.closest("table");
        if (tbl && (e.key === "Tab" || e.key === "Enter")) {
          e.preventDefault();
          const allCells = Array.from(tbl.querySelectorAll("th, td"));
          const idx = allCells.indexOf(cell);
          if (e.key === "Tab") {
            const nextIdx = e.shiftKey ? idx - 1 : idx + 1;
            if (nextIdx >= 0 && nextIdx < allCells.length) {
              const nr = document.createRange();
              nr.selectNodeContents(allCells[nextIdx]);
              nr.collapse(false);
              sel.removeAllRanges();
              sel.addRange(nr);
            } else if (!e.shiftKey) {
              const barBtn = tbl.closest(".cb-live-tbl-wrap") && tbl.closest(".cb-live-tbl-wrap").querySelector('[data-a="ta-tbl-add-row"]');
              if (barBtn) mutateLiveTable(barBtn, "add-row");
            }
          } else if (e.key === "Enter") {
            const tr = cell.parentNode;
            const colIdx = Array.from(tr.children || []).indexOf(cell);
            const allRows = Array.from(tbl.querySelectorAll("tr"));
            const rIdx = allRows.indexOf(tr);
            if (rIdx >= 0 && rIdx + 1 < allRows.length && allRows[rIdx + 1].children[colIdx]) {
              const nextCell = allRows[rIdx + 1].children[colIdx];
              const nr = document.createRange();
              nr.selectNodeContents(nextCell);
              nr.collapse(false);
              sel.removeAllRanges();
              sel.addRange(nr);
            } else {
              const barBtn = tbl.closest(".cb-live-tbl-wrap") && tbl.closest(".cb-live-tbl-wrap").querySelector('[data-a="ta-tbl-add-row"]');
              if (barBtn) mutateLiveTable(barBtn, "add-row");
            }
          }
          return;
        }
      }
    });

    document.addEventListener("paste", (e) => {
      const target = e && e.target;
      if (target && target.dataset && target.dataset.cbCodeTa === "1") return;
      const liveEl = target && target.closest ? target.closest("[data-ta-md-live]") : null;
      const rawTa = (!liveEl && target && (target.tagName === "TEXTAREA" || target.tagName === "INPUT") && target.dataset && MD_ELIGIBLE_INPUTS.has(target.dataset.taInput)) ? target : null;
      if (!liveEl && !rawTa) return;
      const cbData = e.clipboardData;
      const pastedFiles = [];
      if (cbData && cbData.items) {
        for (let i = 0; i < cbData.items.length; i++) {
          const it = cbData.items[i];
          if (it && it.kind === "file" && typeof it.getAsFile === "function") {
            const f = it.getAsFile();
            if (f) pastedFiles.push(f);
          }
        }
      } else if (cbData && cbData.files) {
        for (let i = 0; i < cbData.files.length; i++) {
          if (cbData.files[i]) pastedFiles.push(cbData.files[i]);
        }
      }
      if (pastedFiles.length && !(liveEl && liveEl.classList && liveEl.classList.contains("is-inline"))) {
        e.preventDefault();
        _lastMdFieldEl = liveEl || rawTa;
        insertCourseAnyFiles(pastedFiles);
        return;
      }
      if (!liveEl) return;
      const txt = cbData ? cbData.getData("text/plain") : "";
      if (txt == null) return;
      e.preventDefault();
      handleLiveMarkdownPaste(liveEl, txt);
    });

    document.addEventListener("dragover", (e) => {
      const target = e && e.target;
      if (!target || !target.closest) return;
      const dt = e.dataTransfer;
      const hasFiles = dt && dt.types && Array.from(dt.types).includes("Files");
      if (!hasFiles) return;
      const matDrop = target.closest(".cb-mat-drop");
      if (matDrop) {
        e.preventDefault();
        if (matDrop.classList) matDrop.classList.add("is-drop-over");
        return;
      }
      const hwDrop = target.closest("[data-cb-hw-editor-drop=\"1\"], [data-cb-prev-hw-drop=\"1\"]");
      if (hwDrop) {
        e.preventDefault();
        if (hwDrop.classList) hwDrop.classList.add("is-drop-over");
        return;
      }
      const liveEl = target.closest("[data-ta-md-live]") || (target.closest("#cb-lesson-form") ? document.querySelector('#cb-lesson-form [data-ta-md-live="nsBody"]') : null);
      if (!liveEl || (liveEl.classList && liveEl.classList.contains("is-inline"))) return;
      e.preventDefault();
      if (liveEl.classList) liveEl.classList.add("is-img-drop-over");
    });

    document.addEventListener("dragleave", (e) => {
      const target = e && e.target;
      if (!target || !target.closest) return;
      const matDrop = target.closest(".cb-mat-drop");
      if (matDrop && matDrop.classList) matDrop.classList.remove("is-drop-over");
      const hwDrop = target.closest("[data-cb-hw-editor-drop=\"1\"], [data-cb-prev-hw-drop=\"1\"]");
      if (hwDrop && hwDrop.classList) hwDrop.classList.remove("is-drop-over");
      const liveEl = target.closest("[data-ta-md-live]");
      if (liveEl && liveEl.classList) liveEl.classList.remove("is-img-drop-over");
    });

    document.addEventListener("drop", (e) => {
      const target = e && e.target;
      if (typeof document.querySelectorAll === "function") {
        document.querySelectorAll(".cb-md-live.is-img-drop-over").forEach((n) => n.classList.remove("is-img-drop-over"));
        document.querySelectorAll(".cb-mat-drop.is-drop-over, .cb-hw-drop.is-drop-over").forEach((n) => n.classList.remove("is-drop-over"));
      }
      if (!target || !target.closest) return;
      const files = e.dataTransfer && e.dataTransfer.files ? Array.from(e.dataTransfer.files).filter(Boolean) : [];
      if (!files.length) return;
      const matDrop = target.closest(".cb-mat-drop");
      if (matDrop) {
        e.preventDefault();
        handleMaterialFilesPick(files);
        return;
      }
      const edHwDrop = target.closest("[data-cb-hw-editor-drop=\"1\"]");
      if (edHwDrop) {
        e.preventDefault();
        handleEditorHomeworkFilesPick(files);
        return;
      }
      const prevHwDrop = target.closest("[data-cb-prev-hw-drop=\"1\"]");
      if (prevHwDrop) {
        e.preventDefault();
        const pk = String((prevHwDrop.dataset && prevHwDrop.dataset.pkey) || "");
        if (pk) handlePreviewHomeworkFilesPick(pk, files);
        return;
      }
      const liveEl = target.closest("[data-ta-md-live]") || (target.closest("#cb-lesson-form") ? document.querySelector('#cb-lesson-form [data-ta-md-live="nsBody"]') : null);
      if (!liveEl || (liveEl.classList && liveEl.classList.contains("is-inline"))) return;
      e.preventDefault();
      _lastMdFieldEl = liveEl;
      insertCourseAnyFiles(files);
    });

    document.addEventListener("selectionchange", () => {
      updateActiveObsidianLines();
      updateMdToolbarActiveState();
    });

    document.addEventListener("mouseup", () => {
      updateActiveObsidianLines();
    });

    document.addEventListener("keyup", () => {
      updateActiveObsidianLines();
    });

    document.addEventListener("click", (e) => {
      const t = e && e.target;
      if (t && t.id === "cb-ns-deadline" && typeof t.showPicker === "function") {
        try { t.showPicker(); } catch (_) {}
        return;
      }
      const lbl = t && t.closest ? t.closest("label[for]") : null;
      if (!lbl) return;
      const fid = lbl.getAttribute("for");
      const targetEl = fid ? document.getElementById(fid) : null;
      if (fid === "cb-ns-deadline" && targetEl && typeof targetEl.showPicker === "function") {
        try { targetEl.showPicker(); } catch (_) {}
        return;
      }
      if (targetEl && targetEl.getAttribute && targetEl.getAttribute("contenteditable") === "true") {
        targetEl.focus();
      }
    });

    const flushOnHide = () => {
      if (_stepAutoSaveTimer || _stepAutoSavePending) {
        flushStepAutoSave({ keepalive: true });
      }
    };
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "hidden") flushOnHide();
    });
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener("pagehide", flushOnHide);
    }
  }

  Object.assign(TA, {
    updateStepSaveStatusUI,
    cancelPendingStepAutoSave,
    syncEditorStepToCourseMemory,
    flushStepAutoSave,
    flushPendingStepAutoSave,
    scheduleStepAutoSave,
    triggerJustAddedHighlight,
    formatObsidianInlineHTML,
    domToMarkdown,
    markdownToEditableHTML,
    syncObsidianFolds,
    toggleObsidianHeadingFold,
    setAllObsidianFolds,
    refreshObsidianCodeBlocks,
    copyObsidianCodeBlock,
    deleteObsidianCodeBlock,
    syncAllMdTextareas,
    updateMdToolbarActiveState,
    mutateLiveTable,
    mutateLiveImage,
    mutateLiveFile,
    insertImageIntoActiveTarget,
    insertFileIntoActiveTarget,
    parseMdImageLine,
    parseMdFileLine,
    buildFileDownloadUrl,
    formatFileSizeRu,
    formatSpeedRu,
    formatEtaRu,
    getUploadRuntimeConfig,
    tusUploadFile,
    smartUploadFile,
    toggleMaterialUploadPause,
    cancelMaterialUpload,
    handleMaterialFilesPick,
    handleEditorHomeworkFilesPick,
    handlePreviewHomeworkFilesPick,
    applyMarkdownFormat,
    closeMdPopoversDom,
    syncCodeIdeMetrics,
    renderCodeIdeHTML,
    runEditorCodeTests,
    runPreviewCodeTests,
    reorderTopicSteps,
    ensureStepDragListeners
  });
})();
