/* Представление ИИ-помощника преподавателя вуза (/teacher-agent и вкладка в /tutor). */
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
    TA_PROVIDER_META,
    inferModelProviderInfo,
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
    checkSubscriptionExpiryNotice,
    markSessionUnread,
    clearSessionUnread
  } = TA;


  const {
    buildVoiceMirrorInnerHTML,
    chatInputPlaceholder,
    syncChatInputHeight,
    syncVoiceMirrorDom,
    stopVoiceRecording,
    speakTextWithSaluteSpeech,
    toggleVoiceFromShortcut,
    buildScheduleReply,
    buildTaskProposalLocal,
    buildSearchReply,
    renderDraftTabHTML,
    renderScheduleTabHTML,
    renderGroupChatTabHTML,
    renderJournalTabHTML,
    ensureProposalUiState,
    renderProposalCoursesListHTML,
    cardSvgs,
    renderCourseProposalCardHTML,
    ensurePublishProposalUiState,
    renderReviewCardHTML,
    renderPublishCoursesListHTML,
    renderPublishProposalCardHTML,
    composeAnnouncementText,
    ensureAnnouncementUiState,
    renderAnnouncementCardHTML,
    _extractDocPreviewMeta,
    stepDocPreviewPage,
    renderDocPreviewStageHTML,
    renderDocLightboxHTML,
    ensureDocLightboxKeyListeners,
    handleDocLightboxKey,
    formatElapsedDuration,
    fileAttachBadgeMeta,
    formatGeneratedFileTitle,
    fileCardIconSVG,
    renderActivityTraceHTML,
    renderStreamMetaHTML,
    renderStreamAnswerHTML,
    renderStreamBubbleInnerHTML,
    ensureProjectFormState,
    renderProjCourseMenuItemsHTML,
    railSvgs,
    envIconAndLabel,
    renderCtxProjectRowsHTML,
    renderChatsRailHTML,
    renderProjectsRailHTML,
    clampRailWidth,
    ensureRailResizerListeners,
    ensureTaDropListeners,
    ensureRailDragReorderListeners,
    commitRailDrop,
    registerAgentActions,
    registerAgentForms
  } = TA;

  function renderAssistantMarkdownHTML(rawText) {
    const text = String(rawText == null ? "" : rawText);
    if (!text.trim()) return "";
    if (EGE.utils && typeof EGE.utils.richBlocks === "function") {
      return EGE.utils.richBlocks(text);
    }
    return esc(text);
  }

  function formatRelativeMsgTime(isoStr) {
    if (!isoStr) return "";
    const ts = Date.parse(String(isoStr));
    if (!Number.isFinite(ts)) return "";
    const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
    if (diffSec < 60) return "только что";
    const diffMin = Math.floor(diffSec / 60);
    if (diffMin < 60) return `${diffMin} мин назад`;
    const diffHr = Math.floor(diffMin / 60);
    if (diffHr < 24) return `${diffHr} ч назад`;
    const diffDays = Math.floor(diffHr / 24);
    return `${diffDays} дн. назад`;
  }

  function formatQuotaResetEta(isoStr, fallbackSec, nowMs) {
    const now = Number.isFinite(Number(nowMs)) ? Number(nowMs) : Date.now();
    let diffSec = null;
    let hasValidIso = false;
    const raw = String(isoStr || "").trim();
    if (raw) {
      const ts = Date.parse(raw);
      if (Number.isFinite(ts)) {
        hasValidIso = true;
        diffSec = Math.floor((ts - now) / 1000);
      }
    }
    if (diffSec == null && fallbackSec != null && Number.isFinite(Number(fallbackSec))) {
      diffSec = Math.floor(Number(fallbackSec));
    }
    if (diffSec == null) return "";
    if (diffSec <= 0) return hasValidIso ? "обновляется…" : "";
    const totalMin = Math.max(1, Math.ceil(diffSec / 60));
    const days = Math.floor(totalMin / (24 * 60));
    const remMin = totalMin % (24 * 60);
    const hours = Math.floor(remMin / 60);
    const mins = remMin % 60;
    if (days > 0) return hours > 0 ? `обновится через ${days} д ${hours} ч` : `обновится через ${days} д`;
    if (hours > 0) return mins > 0 ? `обновится через ${hours} ч ${mins} мин` : `обновится через ${hours} ч`;
    return `обновится через ${mins} мин`;
  }

  let _relTimeTimerId = null;
  function ensureRelativeTimeTicker() {
    if (_relTimeTimerId) return;
    if (typeof window === "undefined" || typeof document === "undefined" || typeof setInterval !== "function" || typeof document.querySelectorAll !== "function") return;
    _relTimeTimerId = setInterval(() => {
      const nodes = document.querySelectorAll("[data-ta-rel-ts]");
      for (let i = 0; i < nodes.length; i += 1) {
        const node = nodes[i];
        const iso = node.getAttribute("data-ta-rel-ts");
        const txt = formatRelativeMsgTime(iso);
        if (txt && node.textContent !== txt) node.textContent = txt;
      }
      const resetNodes = document.querySelectorAll("[data-ta-reset-at]");
      for (let i = 0; i < resetNodes.length; i += 1) {
        const node = resetNodes[i];
        const iso = node.getAttribute("data-ta-reset-at");
        const txt = formatQuotaResetEta(iso);
        if (txt && node.textContent !== txt) node.textContent = txt;
      }
    }, 30000);
  }

  async function copyTextToClipboard(rawText) {
    const txt = String(rawText || "");
    if (!txt) return false;
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(txt);
        return true;
      }
    } catch (e) { /* запасной путь через execCommand */ }
    try {
      if (typeof document !== "undefined" && typeof document.createElement === "function" && document.body) {
        const ta = document.createElement("textarea");
        ta.value = txt;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        const ok = typeof document.execCommand === "function" ? document.execCommand("copy") : false;
        document.body.removeChild(ta);
        return !!ok;
      }
    } catch (e) { /* игнор */ }
    return true;
  }

  function formatScheduleCardText(sc) {
    if (!sc || typeof sc !== "object") return "";
    const weeks = (Array.isArray(sc.weeks) && sc.weeks.length)
      ? sc.weeks
      : (Array.isArray(sc.days)
        ? [{
            key: "single",
            label: sc.periodLabel || "Расписание",
            days: sc.days
          }]
        : []);
    if (!weeks.length) return "";
    const firstKey = String((weeks[0] && weeks[0].key) || "");
    const firstLabel = String((weeks[0] && weeks[0].label) || "").trim();
    const isSingleDay = weeks.length === 1 && (/^(?:mcp-(?:today|tomorrow)|day-)/i.test(firstKey) || /^(?:сегодня|завтра)\b/i.test(firstLabel));
    const blocks = weeks.map((w) => {
      const lines = [];
      const days = Array.isArray(w && w.days) ? w.days : [];
      const wTitle = String((w && w.label) || "Расписание").trim();
      if (!(isSingleDay && days.length) && wTitle) {
        lines.push(wTitle);
      }
      if (!days.length) {
        lines.push(String((w && w.emptyMessage) || "Нет занятий на выбранный период."));
        return lines.join("\n");
      }
      for (const day of days) {
        const dLabel = String((day && day.label) || "").trim();
        if (dLabel) lines.push(dLabel);
        const items = Array.isArray(day && day.items) ? day.items : [];
        for (const it of items) {
          if (!it) continue;
          const timePart = String(it.time || "").trim();
          const titlePart = String(it.title || "").trim();
          const metaPart = String(it.meta || "").trim();
          const tagPart = String(it.tag || "").trim();
          let head = [timePart, titlePart].filter(Boolean).join(" ");
          if (metaPart) head = head ? `${head} · ${metaPart}` : metaPart;
          const row = [head, tagPart].filter(Boolean).join(" ");
          if (row) lines.push(row);
        }
      }
      return lines.join("\n");
    }).filter(Boolean);
    return blocks.join("\n\n");
  }

  function resolveRenderableUiBlocks(m) {
    if (!m || typeof m !== "object") return [];
    const genFiles = Array.isArray(m.generatedFiles)
      ? m.generatedFiles.filter((gf) => gf && (gf.filename || gf.downloadUrl))
      : [];
    const rawBlocks = Array.isArray(m.uiBlocks) ? m.uiBlocks : [];
    if (rawBlocks.length > 0) {
      const liveMap = {
        course_proposal: m.courseProposal,
        publish_proposal: m.publishProposal,
        announcement_proposal: m.announcementProposal,
        review: m.reviewCard,
        presentation: m.presentation,
        pdf: m.pdfDocument
      };
      const out = [];
      for (let i = 0; i < rawBlocks.length; i += 1) {
        const b = rawBlocks[i];
        if (!b || typeof b !== "object" || !b.type) continue;
        const btype = String(b.type);
        if (btype === "draft" || btype === "preview") continue;
        if (btype === "search" && (!b.data || !Array.isArray(b.data.results))) continue;
        const data = (liveMap[btype] && typeof liveMap[btype] === "object") ? liveMap[btype] : b.data;
        if (!data) continue;
        out.push({ type: btype, data });
      }
      if (genFiles.length && !out.some((b) => b.type === "generated_file")) {
        for (let j = 0; j < genFiles.length; j += 1) {
          out.push({ type: "generated_file", data: genFiles[j] });
        }
      }
      return out;
    }

    const hasAssignProp = Boolean(m.courseProposal && m.courseProposal.kind !== "search_enrichment");
    const hasPrimaryDeliverable = Boolean(
      hasAssignProp || m.publishProposal || m.announcementProposal || m.reviewCard
      || m.presentation || m.pdfDocument || genFiles.length || m.hasDraft
      || m.readOnlyBlocked || m.needsClarification
    );
    const hasSearchRaw = Boolean(m.searchCard && Array.isArray(m.searchCard.results));
    const allowScheduleCard = Boolean(
      m.scheduleCard && ((!hasPrimaryDeliverable && !hasSearchRaw) || m.triggeredCommand === "@расписание")
    );
    const allowSearchCard = Boolean(
      hasSearchRaw && (!hasPrimaryDeliverable || m.triggeredCommand === "@поиск")
    );
    const effCourseProposal = (m.courseProposal && !(m.courseProposal.kind === "search_enrichment" && hasPrimaryDeliverable))
      ? m.courseProposal
      : null;
    const out = [];
    if (allowScheduleCard) out.push({ type: "schedule", data: m.scheduleCard });
    if (allowSearchCard) out.push({ type: "search", data: m.searchCard });
    if (m.reviewCard) out.push({ type: "review", data: m.reviewCard });
    if (effCourseProposal) out.push({ type: "course_proposal", data: effCourseProposal });
    if (m.publishProposal) out.push({ type: "publish_proposal", data: m.publishProposal });
    if (m.announcementProposal) out.push({ type: "announcement_proposal", data: m.announcementProposal });
    if (m.presentation) out.push({ type: "presentation", data: m.presentation });
    if (m.pdfDocument) out.push({ type: "pdf", data: m.pdfDocument });
    for (let j = 0; j < genFiles.length; j += 1) {
      out.push({ type: "generated_file", data: genFiles[j] });
    }
    return out;
  }

  function resolveDisplayArtifacts(m) {
    if (!m || typeof m !== "object") {
      return { scheduleCard: null, searchCard: null, courseProposal: null, showRequirementsCard: false, uiBlocks: [] };
    }
    const uiBlocks = resolveRenderableUiBlocks(m);
    const schedBlk = uiBlocks.find((b) => b.type === "schedule");
    const searchBlk = uiBlocks.find((b) => b.type === "search");
    const propBlk = uiBlocks.find((b) => b.type === "course_proposal");
    const hasGenFiles = uiBlocks.some((b) => b.type === "generated_file");
    const hasPres = uiBlocks.some((b) => b.type === "presentation");
    const hasPdf = uiBlocks.some((b) => b.type === "pdf");
    const hasReview = uiBlocks.some((b) => b.type === "review");
    const hasPub = uiBlocks.some((b) => b.type === "publish_proposal");
    const hasAnn = uiBlocks.some((b) => b.type === "announcement_proposal");
    const showRequirementsCard = Boolean(
      !searchBlk && Array.isArray(m.requirementsCard) && m.requirementsCard.length
      && !hasPres && !hasPdf && !hasReview && !hasPub && !hasAnn && !hasGenFiles && !m.readOnlyBlocked
    );
    return {
      scheduleCard: schedBlk ? schedBlk.data : null,
      searchCard: searchBlk ? searchBlk.data : null,
      courseProposal: propBlk ? propBlk.data : null,
      showRequirementsCard,
      uiBlocks
    };
  }

  function formatAssistantMsgExportText(m) {
    if (!m || typeof m !== "object") return "";
    const disp = resolveDisplayArtifacts(m);
    const scText = disp.scheduleCard ? formatScheduleCardText(disp.scheduleCard) : "";
    const hasSearch = Boolean(disp.searchCard && Array.isArray(disp.searchCard.results));
    const hideScheduleBody = Boolean(
      scText && !hasSearch && !disp.courseProposal && !m.publishProposal && !m.announcementProposal && !m.hasDraft && !m.presentation && !m.pdfDocument && !(m.generatedFiles && m.generatedFiles.length) && !m.readOnlyBlocked
    );
    if (hideScheduleBody) return scText;
    const parts = [];
    const body = String(m.content || "").trim();
    if (body) parts.push(body);
    if (scText) parts.push(scText);
    if (m.announcementProposal && typeof m.announcementProposal === "object") {
      const aui = ensureAnnouncementUiState(m.announcementProposal);
      const annTxt = String((aui && aui.body) || m.announcementProposal.announcementText || "").trim();
      if (annTxt && annTxt !== body) parts.push(annTxt);
    }
    const reqs = [];
    if (disp.searchCard && Array.isArray(disp.searchCard.requirements)) reqs.push(...disp.searchCard.requirements);
    else if (disp.showRequirementsCard && Array.isArray(m.requirementsCard)) reqs.push(...m.requirementsCard);
    if (reqs.length) {
      const reqLines = [];
      for (const rq of reqs) {
        if (!rq) continue;
        const cite = [rq.docTitle, rq.section ? `раздел «${rq.section}»` : ""].filter(Boolean).join(" · ");
        if (cite && !body.includes(cite)) {
          reqLines.push(cite);
          if (Array.isArray(rq.items)) {
            for (const item of rq.items) {
              const s = String(item || "").trim();
              if (s) reqLines.push(`- ${s}`);
            }
          } else if (rq.excerpt) {
            reqLines.push(String(rq.excerpt).trim());
          }
          const meta = [
            rq.deliverableFormat ? `Формат: ${rq.deliverableFormat}` : "",
            rq.rubricSummary ? `Шкала: ${rq.rubricSummary}` : "",
            rq.deadline ? `Срок: ${rq.deadline}` : ""
          ].filter(Boolean).join(" | ");
          if (meta) reqLines.push(meta);
        }
      }
      if (reqLines.length) parts.push(reqLines.join("\n"));
    }
    return parts.join("\n\n");
  }


  function getModelThinkingLevels(m) {
    if (!m || !m.hasThinking) return [];
    if (Array.isArray(m.thinkingLevels) && m.thinkingLevels.length) return m.thinkingLevels;
    return THINKING_LEVELS;
  }

  function getModelEffort(m) {
    const levels = getModelThinkingLevels(m);
    if (!levels.length) return "";
    const map = (state.modelEfforts && typeof state.modelEfforts === "object") ? state.modelEfforts : {};
    const saved = m && m.id ? map[m.id] : "";
    if (saved && levels.includes(saved)) return saved;
    if (m && m.defaultEffort && levels.includes(m.defaultEffort)) return m.defaultEffort;
    if (state.thinkingEffort && levels.includes(state.thinkingEffort)) return state.thinkingEffort;
    if (m && m.id === "orchestrator" && levels.includes("High")) return "High";
    return levels[0];
  }

  function effortToWire(eff) {
    const clean = String(eff || "").trim().toLowerCase();
    if (!clean) return "";
    if (clean === "extra high") return "xhigh";
    return clean;
  }

  const EFFORT_CHECK_SVG = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5 9.5 17 19 7"/></svg>`;

  let _effortCloseTimer = null;
  let _effortSwitchTimer = null;
  let _modelFlyoutListenersBound = false;

  function clearEffortFlyoutTimers() {
    if (typeof clearTimeout !== "function") {
      _effortCloseTimer = null;
      _effortSwitchTimer = null;
      return;
    }
    if (_effortCloseTimer) {
      clearTimeout(_effortCloseTimer);
      _effortCloseTimer = null;
    }
    if (_effortSwitchTimer) {
      clearTimeout(_effortSwitchTimer);
      _effortSwitchTimer = null;
    }
  }

  function renderEffortFlyoutHTML(modelObj) {
    if (!modelObj || modelObj.locked || !modelObj.hasThinking) return "";
    const tLevels = getModelThinkingLevels(modelObj);
    if (!tLevels.length) return "";
    const curEffort = getModelEffort(modelObj);
    return `<div class="ta-effort-flyout" id="ta-thinking-popover" data-flyout-model="${esc(modelObj.id)}" role="menu" aria-label="${esc(modelObj.name)}">
      <div class="ta-thinking-list" role="group" aria-label="${esc(modelObj.name)}">
        ${tLevels.map((lvl) => {
          const isActiveLvl = curEffort === lvl;
          return `<button type="button" class="ta-thinking-opt${isActiveLvl ? " is-active" : ""}" role="menuitemradio" aria-checked="${isActiveLvl ? "true" : "false"}" data-a="ta-thinking-pick" data-model="${esc(modelObj.id)}" data-level="${esc(lvl)}">
            <span>${esc(lvl)}</span>
            <span class="ta-model-opt-right">${isActiveLvl ? `<span class="ta-model-check" aria-hidden="true">${EFFORT_CHECK_SVG}</span>` : ""}</span>
          </button>`;
        }).join("")}
      </div>
    </div>`;
  }

  function positionEffortFlyout() {
    if (typeof document === "undefined" || typeof document.getElementById !== "function") return;
    const mp = document.getElementById("ta-model-popover");
    const fly = document.getElementById("ta-thinking-popover");
    if (!mp || !fly || typeof mp.querySelectorAll !== "function" || typeof mp.getBoundingClientRect !== "function") return;
    const targetId = String(state.effortFlyoutModelId || "");
    if (!targetId) return;
    let rowEl = null;
    mp.querySelectorAll(".ta-model-opt-row").forEach((el) => {
      if (!rowEl && el && el.dataset && el.dataset.modelRow === targetId) rowEl = el;
    });
    if (!rowEl || typeof rowEl.getBoundingClientRect !== "function") return;
    const listEl = typeof mp.querySelector === "function" ? mp.querySelector(".ta-model-list") : null;
    const rowRect = rowEl.getBoundingClientRect();
    if (listEl && typeof listEl.getBoundingClientRect === "function") {
      const listRect = listEl.getBoundingClientRect();
      if (listRect.height > 0 && (rowRect.bottom < listRect.top + 4 || rowRect.top > listRect.bottom - 4)) {
        closeEffortFlyout(true);
        return;
      }
    }
    const mpRect = mp.getBoundingClientRect();
    const flyRect = typeof fly.getBoundingClientRect === "function" ? fly.getBoundingClientRect() : { width: 196, height: 180 };
    const flyW = Math.max(180, Math.round(flyRect.width || 196));
    const flyH = Math.max(100, Math.round(flyRect.height || 180));
    const vw = (typeof window !== "undefined" && window.innerWidth) ? window.innerWidth : 1024;
    const vh = (typeof window !== "undefined" && window.innerHeight) ? window.innerHeight : 768;
    if (fly.classList) {
      fly.classList.remove("is-flip-left", "is-inset");
      if (mpRect.right + 8 + flyW <= vw - 12) {
        // по умолчанию справа от карточки моделей
      } else if (mpRect.left - 8 - flyW >= 12) {
        fly.classList.add("is-flip-left");
      } else {
        fly.classList.add("is-inset");
      }
    }
    let top = Math.round(rowRect.top - mpRect.top - 6);
    const minTop = Math.max(-12, Math.round(12 - mpRect.top));
    const maxTop = Math.max(minTop, Math.min(Math.round(mpRect.height - flyH + 8), Math.round(vh - 12 - flyH - mpRect.top)));
    if (top > maxTop) top = maxTop;
    if (top < minTop) top = minTop;
    if (fly.style) fly.style.top = `${top}px`;
  }

  function syncEffortFlyoutDom() {
    if (typeof document === "undefined" || typeof document.getElementById !== "function") return false;
    const mp = document.getElementById("ta-model-popover");
    if (!mp || typeof mp.querySelectorAll !== "function" || typeof mp.insertAdjacentHTML !== "function") return false;
    const curId = (state.modelMenuOpen && !state.modelSubmenu && state.effortFlyoutModelId) ? String(state.effortFlyoutModelId) : "";
    mp.querySelectorAll(".ta-model-opt-row").forEach((row) => {
      if (!row || !row.classList || !row.dataset) return;
      row.classList.toggle("is-flyout-open", Boolean(curId && row.dataset.modelRow === curId));
    });
    mp.querySelectorAll(".ta-model-effort-trigger").forEach((btn) => {
      if (!btn || !btn.dataset) return;
      const on = Boolean(curId && btn.dataset.model === curId);
      if (btn.classList) btn.classList.toggle("is-open", on);
      if (typeof btn.setAttribute === "function") btn.setAttribute("aria-expanded", on ? "true" : "false");
    });
    const existing = document.getElementById("ta-thinking-popover");
    if (curId) {
      const list = typeof getAvailableModels === "function" ? getAvailableModels() : AI_MODELS;
      const model = list.find((m) => m && m.id === curId && !m.locked && m.hasThinking);
      if (!model) {
        if (existing && typeof existing.remove === "function") existing.remove();
        return true;
      }
      const existingModel = existing && existing.dataset ? existing.dataset.flyoutModel : "";
      if (!existing || existingModel !== model.id) {
        if (existing && typeof existing.remove === "function") existing.remove();
        const html = renderEffortFlyoutHTML(model);
        if (html) mp.insertAdjacentHTML("beforeend", html);
      }
      positionEffortFlyout();
    } else if (existing && typeof existing.remove === "function") {
      existing.remove();
    }
    return true;
  }

  function openEffortFlyout(modelId, opts) {
    clearEffortFlyoutTimers();
    const cleanId = String(modelId || "").trim();
    if (!cleanId) return false;
    const list = typeof getAvailableModels === "function" ? getAvailableModels() : AI_MODELS;
    const m = list.find((x) => x && x.id === cleanId && !x.locked && x.hasThinking);
    if (!m) return false;
    state.effortFlyoutModelId = m.id;
    if (opts && typeof opts.pinned === "boolean") state.effortFlyoutPinned = opts.pinned;
    if (!syncEffortFlyoutDom()) renderApp();
    return true;
  }

  function closeEffortFlyout(domOnly) {
    clearEffortFlyoutTimers();
    const had = Boolean(state.effortFlyoutModelId || state.effortFlyoutPinned);
    state.effortFlyoutModelId = "";
    state.effortFlyoutPinned = false;
    if (!syncEffortFlyoutDom() && had && !domOnly) renderApp();
    return had;
  }

  function scheduleEffortFlyoutClose(delayMs) {
    clearEffortFlyoutTimers();
    if (typeof setTimeout !== "function") return;
    _effortCloseTimer = setTimeout(() => {
      _effortCloseTimer = null;
      if (!state.effortFlyoutPinned) closeEffortFlyout(true);
    }, Number(delayMs) || 165);
  }

  function ensureModelFlyoutListeners() {
    if (_modelFlyoutListenersBound || typeof document === "undefined" || typeof document.addEventListener !== "function") return;
    _modelFlyoutListenersBound = true;
    document.addEventListener("pointerover", (e) => {
      if (!e || e.pointerType === "touch") return;
      if (!state.modelMenuOpen || state.modelSubmenu) return;
      const target = e.target;
      if (!target || typeof target.closest !== "function") return;
      if (target.closest("#ta-thinking-popover")) {
        clearEffortFlyoutTimers();
        return;
      }
      const trig = target.closest(".ta-model-effort-trigger");
      if (trig) {
        clearEffortFlyoutTimers();
        const mid = String((trig.dataset && trig.dataset.model) || "").trim();
        if (!mid) return;
        if (state.effortFlyoutModelId === mid) {
          positionEffortFlyout();
          return;
        }
        if (!state.effortFlyoutModelId) {
          openEffortFlyout(mid, { pinned: false });
        } else if (typeof setTimeout === "function") {
          _effortSwitchTimer = setTimeout(() => {
            _effortSwitchTimer = null;
            if (state.modelMenuOpen && !state.modelSubmenu) {
              openEffortFlyout(mid, { pinned: state.effortFlyoutPinned });
            }
          }, 75);
        }
        return;
      }
      if (target.closest("#ta-model-popover") && state.effortFlyoutModelId && !state.effortFlyoutPinned) {
        scheduleEffortFlyoutClose(160);
      }
    });
    document.addEventListener("pointerout", (e) => {
      if (!e || e.pointerType === "touch") return;
      if (!state.modelMenuOpen || state.modelSubmenu || !state.effortFlyoutModelId || state.effortFlyoutPinned) return;
      const target = e.target;
      if (!target || typeof target.closest !== "function") return;
      if (!target.closest("#ta-thinking-popover") && !target.closest(".ta-model-effort-trigger")) return;
      const rel = e.relatedTarget;
      const stillInside = Boolean(
        rel && typeof rel.closest === "function" &&
        (rel.closest("#ta-thinking-popover") || rel.closest(".ta-model-effort-trigger"))
      );
      if (!stillInside) scheduleEffortFlyoutClose(170);
    });
    document.addEventListener("scroll", (e) => {
      if (!state.modelMenuOpen || !state.effortFlyoutModelId) return;
      const t = e && e.target;
      if (t && t.classList && typeof t.classList.contains === "function" && t.classList.contains("ta-model-list")) {
        positionEffortFlyout();
      }
    }, true);
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener("resize", () => {
        if (state.modelMenuOpen && state.effortFlyoutModelId) positionEffortFlyout();
      }, { passive: true });
    }
  }

  let _chatScrollUiListenersBound = false;
  function syncChatScrollUi(el) {
    if (typeof document === "undefined" || typeof document.getElementById !== "function") return;
    const logEl = el || document.getElementById("ta-chat-log");
    const btn = document.getElementById("ta-scroll-down-btn");
    if (!logEl) {
      if (btn && btn.classList) {
        btn.classList.remove("is-visible");
        if (typeof btn.setAttribute === "function") btn.setAttribute("aria-hidden", "true");
        btn.tabIndex = -1;
      }
      return;
    }
    const maxScroll = Math.max(0, (Number(logEl.scrollHeight) || 0) - (Number(logEl.clientHeight) || 0));
    const scrollTop = Math.max(0, Number(logEl.scrollTop) || 0);
    const dist = Math.max(0, maxScroll - scrollTop);
    const hasTopFade = maxScroll > 4 && scrollTop > 6;
    const hasFade = maxScroll > 4 && dist > 6;
    const showBtn = maxScroll > 4 && dist > 56;
    if (logEl.classList && typeof logEl.classList.toggle === "function") {
      logEl.classList.toggle("has-top-fade", hasTopFade);
      logEl.classList.toggle("has-bottom-fade", hasFade);
    }
    if (btn && btn.classList && typeof btn.classList.toggle === "function") {
      btn.classList.toggle("is-visible", showBtn);
      if (typeof btn.setAttribute === "function") btn.setAttribute("aria-hidden", showBtn ? "false" : "true");
      btn.tabIndex = showBtn ? 0 : -1;
    }
  }

  function ensureChatScrollUiListeners() {
    if (_chatScrollUiListenersBound || typeof document === "undefined" || typeof document.addEventListener !== "function") return;
    _chatScrollUiListenersBound = true;
    document.addEventListener("scroll", (e) => {
      const t = e && e.target;
      if (t && t.id === "ta-chat-log") syncChatScrollUi(t);
    }, { capture: true, passive: true });
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener("resize", () => syncChatScrollUi(), { passive: true });
    }
  }

  function formatTokenCount(n) {
    return String(Math.max(0, Math.round(Number(n) || 0))).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  }

  function fetchUsageSnapshot() {
    if (typeof fetch !== "function") return Promise.resolve(null);
    const isWork = activeSessionMode() === "work";
    const sid = (isWork ? state.activeWorkSessionId : state.activeChatSessionId) || "";
    const params = [];
    if (sid) params.push(`sessionId=${encodeURIComponent(sid)}`);
    params.push(`mode=${encodeURIComponent(isWork ? "work" : "chat")}`);
    if (state.selectedModel) params.push(`model=${encodeURIComponent(state.selectedModel)}`);
    return apiCall(`/api/teacher-agent/usage?${params.join("&")}`)
      .then((res) => {
        state.usage = res;
        state.modelSlideDir = "";
        renderApp();
        return res;
      })
      .catch((e) => {
        state.usage = { ok: false, error: (e && e.message) || "Ошибка" };
        renderApp();
        return null;
      });
  }

  function activeModelDisplay() {
    const list = typeof getAvailableModels === "function" ? getAvailableModels() : AI_MODELS;
    const m = list.find((x) => x && x.id === state.selectedModel && !x.locked)
      || list.find((x) => x && !x.locked)
      || list[0];
    if (!m) return { name: "Нет активных моделей", sub: "каталог пуст", unavailable: true };
    if (m.id === "gigachat3") return { name: m.name || "GigaChat 3", sub: m.sub || "10B" };
    if (m.id === "deepseek-harness") return { name: m.name || "DeepSeek Harness", sub: m.sub || "Sandbox" };
    if (m.id === "orchestrator") {
      return { name: m.name || "Orchestrator", sub: `Gemini 4 Neon ${getModelEffort(m) || state.thinkingEffort}` };
    }
    if (m.hasThinking) return { name: m.name, sub: getModelEffort(m) || state.thinkingEffort };
    if (m.sub) return { name: m.name, sub: m.sub };
    const provInfo = typeof inferModelProviderInfo === "function" ? inferModelProviderInfo(m) : null;
    return { name: m.name, sub: (provInfo && provInfo.key !== "custom" ? provInfo.label : "") };
  }

  function renderModelListItemsHTML(modelsList, activeModelObj, st) {
    const list = Array.isArray(modelsList) ? modelsList.filter(Boolean) : [];
    const targetState = st || state;
    if (!list.length) {
      return `<div class="ta-model-empty"><b>Нет активных моделей</b><span>Администратор временно отключил все модели. Попробуйте позже.</span></div>`;
    }
    const chevRightSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>`;
    const checkSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 13l4 4L19 7"/></svg>`;
    const lockSvg = `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 1 1 8 0v4"/></svg>`;
    return list.map((m) => {
      const pInfo = typeof inferModelProviderInfo === "function" ? inferModelProviderInfo(m) : { key: "custom", label: "", tone: "slate" };
      const isLocked = Boolean(m.locked);
      const isSel = !isLocked && activeModelObj && activeModelObj.id === m.id;
      const modelEffort = m.hasThinking ? (getModelEffort(m) || targetState.thinkingEffort) : "";
      const subTxt = m.id === "gemini4-neon"
        ? modelEffort
        : (m.id === "orchestrator" ? `Gemini 4 Neon ${modelEffort}` : (m.sub || (pInfo.key !== "custom" ? pInfo.label : "")));
      const dotCls = m.tone ? `is-${m.tone}` : (pInfo.tone ? `is-${pInfo.tone}` : `is-${m.id}`);
      const isRecommended = Boolean(m.recommended || m.badge === "Рекомендуем");
      const extraBadge = isRecommended
        ? "Рекомендуем"
        : ((m.badge && m.badge !== "По умолчанию") ? m.badge : "");
      const badgeCls = extraBadge === "Бесплатно" ? " is-free" : (isRecommended ? " is-rec" : "");
      const badgeHTML = extraBadge
        ? `<span class="ta-model-badge${badgeCls}">${esc(extraBadge)}</span>`
        : "";
      if (!isLocked && m.hasThinking) {
        const isFlyoutOpen = targetState.effortFlyoutModelId === m.id;
        const leftRightSlot = `${badgeHTML}${isSel ? `<span class="ta-model-check" aria-hidden="true">${checkSvg}</span>` : ""}`;
        return `<div class="ta-model-opt-row${isSel ? " is-active" : ""}${isRecommended ? " is-recommended" : ""}${isFlyoutOpen ? " is-flyout-open" : ""}" data-model-row="${esc(m.id)}">
          <button type="button" class="ta-model-opt ta-model-opt-pick${isSel ? " is-active" : ""}${isRecommended ? " is-recommended" : ""}" data-a="ta-model-pick" data-model="${esc(m.id)}">
            <span class="ta-model-opt-main">
              <span class="ta-model-dot ${esc(dotCls)}" aria-hidden="true"></span>
              <b>${esc(m.name)}</b>
              ${subTxt ? `<span class="ta-model-opt-sub">${esc(subTxt)}</span>` : ""}
            </span>
            ${leftRightSlot ? `<span class="ta-model-opt-right">${leftRightSlot}</span>` : ""}
          </button>
          <button type="button" class="ta-model-effort-trigger${isFlyoutOpen ? " is-open" : ""}" data-a="ta-model-effort-open" data-model="${esc(m.id)}" aria-haspopup="menu" aria-expanded="${isFlyoutOpen ? "true" : "false"}" aria-label="Уровень рассуждения для ${esc(m.name)}" title="Выбрать уровень рассуждения">
            <span class="ta-model-chev" aria-hidden="true">${chevRightSvg}</span>
          </button>
        </div>`;
      }
      const rightSlot = isLocked
        ? `${isRecommended ? badgeHTML : ""}<span class="ta-model-lock-pill">${lockSvg}<span>${esc(m.requiredPlanLabel || "Подписка")}</span></span>`
        : `${badgeHTML}${isSel ? `<span class="ta-model-check" aria-hidden="true">${checkSvg}</span>` : ""}`;
      return `<button type="button" class="ta-model-opt${isSel ? " is-active" : ""}${isRecommended ? " is-recommended" : ""}${isLocked ? " is-locked" : ""}" data-a="ta-model-pick" data-model="${esc(m.id)}"${isLocked ? ` data-locked="1" data-req-plan="${esc(m.requiredPlan || "start")}"` : ""}>
        <span class="ta-model-opt-main">
          <span class="ta-model-dot ${esc(dotCls)}" aria-hidden="true"></span>
          <b>${esc(m.name)}</b>
          ${subTxt ? `<span class="ta-model-opt-sub">${esc(subTxt)}</span>` : ""}
        </span>
        <span class="ta-model-opt-right">${rightSlot}</span>
      </button>`;
    }).join("");
  }

  function filteredMentions(q) {
    const clean = String(q || "").trim().toLowerCase();
    if (!clean) return MENTION_COMMANDS;
    return MENTION_COMMANDS.filter((c) => {
      const bare = c.token.replace(/^@/, "").toLowerCase();
      return bare.indexOf(clean) !== -1 || c.label.toLowerCase().indexOf(clean) !== -1;
    });
  }

  function syncMentionFromInput(val) {
    const prevOpen = state.mentionMenuOpen;
    const prevQuery = state.mentionQuery;
    const m = String(val || "").match(/(?:^|\s)@([^\s]*)$/);
    if (m) {
      const list = filteredMentions(m[1]);
      if (list.length) {
        state.mentionMenuOpen = true;
        state.mentionQuery = m[1];
        if (state.mentionIdx >= list.length) state.mentionIdx = 0;
        state.modelMenuOpen = false;
        state.permMenuOpen = false;
        return !prevOpen || prevQuery !== state.mentionQuery;
      }
    }
    state.mentionMenuOpen = false;
    state.mentionQuery = "";
    state.mentionIdx = 0;
    return prevOpen;
  }

  const MENTION_HINT_META = {
    search: {
      token: "@поиск",
      title: "Умный поиск по всей системе (RAG)",
      desc: "Ищет сразу по всей платформе — среди всех курсов, тем, задач, методичек, расписания, презентаций и преподавателей. Пишите запрос свободным текстом:",
      examples: [
        "найди задачи по математическому анализу Соколовского",
        "материалы и ДЗ по SQL JOIN",
        "задачи по Python и аналитике данных"
      ]
    },
    task: {
      token: "@задание",
      title: "Создание задания или ДЗ",
      desc: "Укажите тему после @задание — предложу создать практику, ДЗ для группы или дополнить курс.",
      examples: ["по нормализации", "по SQL JOIN", "по анализу данных"]
    }
  };

  function detectActiveMentionHint(val) {
    const s = String(val || "");
    if (/(?:^|\s)@поиск(?=$|[\s.,!?:;])/i.test(s)) return "search";
    if (/(?:^|\s)@задание(?=$|[\s.,!?:;])/i.test(s)) return "task";
    return "";
  }

  function detectAutoCommand(text, hasFiles) {
    const clean = String(text || "").replace(/\s+/g, " ").trim();
    if (!clean) return { command: "", auto: false, cleanQuery: "" };
    if (/(?:^|\s)@расписание(?=$|[\s.,!?:;])/i.test(clean)) {
      return { command: "@расписание", auto: false, cleanQuery: clean.replace(/(?:^|\s)@расписание(?=$|[\s.,!?:;])/ig, "").trim() };
    }
    if (/(?:^|\s)@поиск(?=$|[\s.,!?:;])/i.test(clean)) {
      return { command: "@поиск", auto: false, cleanQuery: clean.replace(/(?:^|\s)@поиск(?=$|[\s.,!?:;])/ig, "").trim() };
    }
    if (/(?:^|\s)@задание(?=$|[\s.,!?:;])/i.test(clean)) {
      return { command: "@задание", auto: false, cleanQuery: clean.replace(/(?:^|\s)@задание(?=$|[\s.,!?:;])/ig, "").trim() };
    }

    const low = clean.toLowerCase().replace(/ё/g, "е");
    if (hasFiles || /(слайд|презентац|pptx|опублик|публик|задай срок|установи срок|объявлен|проверь работу|проверь домашн|отзыв на работу)/i.test(low)) {
      return { command: "", auto: false, cleanQuery: clean };
    }

    const hasCreateBlock = /(подготов|созда|состав|сдела|придума|сгенер|добав)/i.test(low);
    const hasSearchBlock = /(требует|требован|что сдавать|найди|поищи)/i.test(low);
    if (!hasCreateBlock && !hasSearchBlock) {
      if (
        /что\s+у\s+меня.*?(?:сегодн|завтра|недел|недл|месяц|месц|по\s+парам|по\s+расписан|ближайш)/i.test(low) ||
        /какие\s+(?:у\s+меня\s+)?(?:пары|занятия)/i.test(low) ||
        /^(?:мо[её]|покажи|какое)?\s*расписание\b/i.test(low) ||
        /(?:что|какие)\s+(?:сегодн|завтра)\s+(?:по\s+парам|пары|занятия)/i.test(low) ||
        /ближайш(?:ая|ее|ие)\s+(?:пар|занят)/i.test(low)
      ) {
        return { command: "@расписание", auto: true, cleanQuery: clean };
      }
    }

    if (
      /(?:^|\s)(?:подготов|состав|созда|сдела|сгенер|придума|разработ|напиш|сформир)[а-яёa-z]*/i.test(low) &&
      /(?:практик|задан|дз\b|домашн|лабораторн|контрольн|упражнен|тест|кейс|план\s+занятия|план\s+и\s+задан)/i.test(low) &&
      !/(провер|отзыв)/i.test(low)
    ) {
      return { command: "@задание", auto: true, cleanQuery: clean };
    }

    if (
      /(?:что|какие)\s+(?:требует|требован|нужно|надо|сдавать)/i.test(low) ||
      /требован(?:ия|ий|ие)\s+(?:к|для|по)/i.test(low) ||
      /^(?:найди|поищи|ищи|покажи|где\s+(?:найти|леж|материал|методичк|требован|задач))/i.test(low) ||
      /(?:материал|методичк|критери|шкал|дедлайн|срок\s+сдачи)[а-яё]*.*(?:по|для|у|курса|практик|тем)/i.test(low)
    ) {
      return { command: "@поиск", auto: true, cleanQuery: clean };
    }

    return { command: "", auto: false, cleanQuery: clean };
  }

  function renderMentionHintHTML(val) {
    const kind = detectActiveMentionHint(val);
    if (kind && state.dismissedMentionHint !== kind) {
      const meta = MENTION_HINT_META[kind];
      if (!meta) return "";
      return `<div class="ta-cmd-hint" id="ta-cmd-hint" data-cmd-hint="${esc(kind)}">
        <div class="ta-cmd-hint-head">
          <span class="ta-cmd-hint-badge">${esc(meta.token)}</span>
          <b class="ta-cmd-hint-title">${esc(meta.title)}</b>
          <button type="button" class="ta-cmd-hint-close" data-a="ta-cmd-hint-close" aria-label="Скрыть подсказку" title="Скрыть подсказку">×</button>
        </div>
        <span class="ta-cmd-hint-desc">${esc(meta.desc)}</span>
        <div class="ta-cmd-hint-ex">${meta.examples.map((ex) => `<button type="button" class="ta-cmd-hint-chip" data-a="ta-cmd-hint-example" data-full="${esc(`${meta.token} ${ex}`)}">${esc(`${meta.token} ${ex}`)}</button>`).join("")}</div>
      </div>`;
    }
    return "";
  }

  function syncMentionHintFromInput(val) {
    const prev = state.activeMentionHint || "";
    const next = detectActiveMentionHint(val);
    if (!next) {
      state.dismissedMentionHint = "";
    } else if (state.dismissedMentionHint && state.dismissedMentionHint !== next) {
      state.dismissedMentionHint = "";
    }
    state.activeMentionHint = next;
    state.activeAutoHint = "";
    const slot = (typeof document !== "undefined" && typeof document.getElementById === "function")
      ? document.getElementById("ta-cmd-hint-slot")
      : null;
    if (slot) {
      slot.innerHTML = renderMentionHintHTML(val);
      return false;
    }
    return prev !== next;
  }

  function applyMentionToken(token) {
    const tok = String(token || "").trim();
    if (!tok) return;
    const cur = String(state.chatInput || "");
    if (/(?:^|\s)@([^\s]*)$/.test(cur)) {
      state.chatInput = cur.replace(/(^|\s)@([^\s]*)$/, `$1${tok} `);
    } else {
      state.chatInput = (cur ? cur.replace(/\s*$/, " ") : "") + `${tok} `;
    }
    state.mentionMenuOpen = false;
    state.mentionQuery = "";
    state.mentionIdx = 0;
    state.dismissedMentionHint = "";
    state.activeMentionHint = detectActiveMentionHint(state.chatInput);
    renderApp();
    if (typeof setTimeout === "function") {
      setTimeout(() => {
        try {
          if (typeof document === "undefined" || !document.getElementById) return;
          const inp = document.getElementById("ta-chat-input");
          if (inp && !inp.disabled && typeof inp.focus === "function") {
            inp.focus({ preventScroll: true });
            if (typeof inp.setSelectionRange === "function") {
              const len = String(inp.value || "").length;
              inp.setSelectionRange(len, len);
            }
          }
        } catch (e) { /* игнор */ }
      }, 0);
    }
  }


  function resolveWelcomeFirstName() {
    const ctx = typeof getCtx === "function" ? getCtx() : null;
    const prof = (ctx && typeof ctx.profile === "function") ? ctx.profile() : null;
    const ctxStore = (ctx && ctx.store) || {};
    const ctxUi = (ctx && ctx.ui) || {};
    const isTutorRole = ctxUi.role === "tutor";
    const tcMod = EGE.views && EGE.views.tutorCabinet;
    const tcProf = (isTutorRole && tcMod && typeof tcMod.tState === "function") ? tcMod.tState().profile : null;
    const usr = (typeof currentCtxUser === "function" ? currentCtxUser() : null) || ctxStore.user || null;
    const meObj = ctxStore.me || null;
    const generic = new Set(["гость", "этот браузер", "преподаватель", "ученик", "администратор", "admin", "tutor", "student", "user"]);
    const candidates = [
      prof && prof.name,
      tcProf && tcProf.name,
      usr && usr.displayName,
      usr && usr.name,
      meObj && meObj.name
    ];
    for (const raw of candidates) {
      const cleaned = String(raw || "").trim();
      if (!cleaned) continue;
      const firstWord = cleaned.split(/\s+/)[0].replace(/[,.;:!?]+$/, "");
      if (!firstWord || /^[+\d]/.test(firstWord) || !/[А-Яа-яЁёA-Za-z]/.test(firstWord)) continue;
      if (generic.has(firstWord.toLowerCase()) || generic.has(cleaned.toLowerCase())) continue;
      return firstWord;
    }
    return "";
  }

  function viewTeacherAgent(opts) {
    ensureRailResizerListeners();
    ensureTaDropListeners();
    ensureRailDragReorderListeners();
    ensureDocLightboxKeyListeners();
    ensureChatScrollUiListeners();
    ensureRelativeTimeTicker();
    syncUserSession();
    const standalone = !!(opts && opts.inside === false);
    setStandalone(standalone);
    ensureLoaded(false);
    const st = state.data.standState || {};
    const cfg = state.data.config || {};
    const draftsCount = (state.data.drafts || []).length;
    const pubsCount = (state.data.publications || []).length;
    const workBadgeCount = draftsCount + pubsCount;
    const effScope = state.loaded ? (state.resolvedScope || activeScope(opts)) : activeScope(opts);
    const authed = state.authenticated || !!currentCtxUser();
    const modelDisp = activeModelDisplay();

    const sparkSvg = `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l1.9 5.3L19 10.2l-5.1 1.9L12 17.5l-1.9-5.4L5 10.2l5.1-1.9L12 3z"/><path d="M19 3v3M20.5 4.5h-3M5 17v3M6.5 18.5h-3"/></svg>`;
    const plusSvg = `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>`;
    const chevDownSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>`;
    const chevRightSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>`;
    const chevLeftSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m15 18-6-6 6-6"/></svg>`;
    const shieldSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l7 3v5c0 4.5-3 8.4-7 10-4-1.6-7-5.5-7-10V6l7-3z"/><path d="M12 8v4M12 15h.01"/></svg>`;
    const micSvg = `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3M9 21h6"/></svg>`;
    const arrowRightSvg = `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>`;
    const checkSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5 9.5 17 19 7"/></svg>`;
    const copySvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>`;
    const undoSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/></svg>`;
    const usageSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3a9 9 0 1 0 9 9"/><path d="M12 12l5-5"/><circle cx="12" cy="12" r="1.5"/></svg>`;
    const lockSvg = `<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>`;
    const boltSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z"/></svg>`;
    const globeSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3a14 14 0 0 1 0 18"/><path d="M12 3a14 14 0 0 0 0 18"/></svg>`;
    const cardSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2.5" y="5" width="19" height="14" rx="2.5"/><path d="M2.5 10h19"/><path d="M7 15h4"/></svg>`;
    const sparkSubSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z"/></svg>`;
    const clockSubSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>`;
    const tgPlaneSvg = (EGE.ui && EGE.ui.TELEGRAM_SVG) || `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m21.5 3.5-19 7.3 6.8 2.6 2.7 6.8 3.6-4.5 5.3 3.9 1.6-16.1Z"/><path d="m9.3 13.4 9-6.6"/></svg>`;
    const OWNER_TG_HANDLE = String((cfg && cfg.supportTelegram) || "willagex").replace(/^@/, "") || "willagex";
    const ownerTelegramUrl = (text) => {
      const base = `https://t.me/${encodeURIComponent(OWNER_TG_HANDLE)}`;
      return text ? `${base}?text=${encodeURIComponent(text)}` : base;
    };
    const closeMiniSvg = `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>`;
    const calSvg = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="18" rx="3"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>`;
    const searchSvg = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>`;
    const taskSvg = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>`;
    const mentionIconFor = (id) => (id === "schedule" ? calSvg : (id === "search" ? searchSvg : taskSvg));
    const usageRingSvg = (pct, tone) => {
      const p = Math.max(0, Math.min(100, Number(pct) || 0));
      const circ = 43.98;
      const offset = (circ * (1 - p / 100)).toFixed(2);
      const cls = tone === "api" ? "ta-ring-api" : (tone === "warn" ? "ta-ring-warn" : "ta-ring-ok");
      return `<svg class="ta-usage-ring ${cls}" viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><circle class="ta-ring-track" cx="10" cy="10" r="7"/><circle class="ta-ring-fill" cx="10" cy="10" r="7" stroke-dasharray="${circ}" stroke-dashoffset="${offset}"/></svg>`;
    };

    const retryIconSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l7 3v5c0 4.5-3 8.4-7 10-4-1.6-7-5.5-7-10V6l7-3z"/><path d="M12 8v4M12 15h.01"/></svg>`;
    const permEyeSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6z"/><circle cx="12" cy="12" r="2.5"/></svg>`;
    const permLockSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>`;
    const permShieldSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l7 3v5c0 4.5-3 8.4-7 10-4-1.6-7-5.5-7-10V6l7-3z"/></svg>`;
    const permIconFor = (pid) => (pid === "review" ? permEyeSvg : (pid === "default" ? permLockSvg : (pid === "auto" ? permShieldSvg : retryIconSvg)));
    const activePerm = PERM_MODES.find((p) => p.id === state.permMode) || PERM_MODES[3];

    const standBar = "";

    const isWorkMode = activeSessionMode() === "work";
    const isAiMode = Boolean(TA.isAiWorkspaceMode && TA.isAiWorkspaceMode());
    const activeMsgs = getActiveMessages();
    const sessionsList = isWorkMode ? (state.data.workSessions || []) : (state.data.chatSessions || []);
    const activeSessId = isWorkMode ? state.activeWorkSessionId : state.activeChatSessionId;
    const activeSessObj = sessionsList.find((s) => s.id === activeSessId) || null;
    const historySvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>`;

    const isBlankNew = isWorkMode ? Boolean(state.workNewBlank) : Boolean(state.chatNewBlank);
    const activeStreamMsg = getActiveStreamMsg(isWorkMode ? "work" : "chat", activeSessId);
    const streamMsgHTML = activeStreamMsg
      ? `<div class="ta-msg is-assistant is-streaming" id="ta-stream-msg">
          <div class="ta-msg-head">
            <span class="ta-msg-who">${sparkSvg}<span>${esc(activeStreamMsg.modelLabel || modelDisp.name || "ИИ-ассистент")}</span></span>
          </div>
          <div class="ta-msg-body is-md" id="ta-stream-msg-body">${renderStreamBubbleInnerHTML(activeStreamMsg)}</div>
        </div>`
      : "";

    const chatHTML = (activeMsgs.length || streamMsgHTML)
      ? activeMsgs.map((m, msgIdx) => {
          if (m.role === "user") {
            const atts = Array.isArray(m.attachments) ? m.attachments : [];
            const imgs = atts.filter((a) => a && a.kind === "image" && (a.dataUrl || a.url));
            const docBadges = atts.filter((a) => a && (a.kind !== "image" || !(a.dataUrl || a.url)));
            const attHTML = (imgs.length || docBadges.length)
              ? `<div class="ta-msg-thumbs">${imgs.map((a) => `<img class="ta-msg-thumb" src="${esc(a.dataUrl || a.url)}" alt="${esc(a.name)}">`).join("")}${docBadges.map((a) => {
                  const fm = fileAttachBadgeMeta(a.name);
                  return `<span class="ta-msg-file-chip" title="${esc(a.name)}"><span class="ta-ag-file-ext ${fm.cls}" aria-hidden="true">${esc(fm.extLabel)}</span><span class="ta-msg-file-name">${esc(fm.baseName)}</span></span>`;
                }).join("")}</div>`
              : "";
            const userMsgKey = String(m.id || `u-${msgIdx}`);
            const isCopied = state.copiedMsgKey === userMsgKey;
            const relTime = formatRelativeMsgTime(m.createdAt);
            return `<div class="ta-user-turn">
              <div class="ta-msg is-user">
                ${attHTML}
                <div class="ta-msg-body">${esc(String(m.content || "").trim())}</div>
              </div>
              <div class="ta-user-msg-bar">
                ${relTime ? `<span class="ta-user-msg-time" data-ta-rel-ts="${esc(m.createdAt || "")}">${esc(relTime)}</span>` : ""}
                <button type="button" class="ta-user-act-btn${isCopied ? " is-copied" : ""}" data-a="ta-user-copy" data-msg-idx="${msgIdx}" aria-label="Скопировать сообщение" title="${isCopied ? "Скопировано" : "Скопировать"}">${isCopied ? checkSvg : copySvg}<span class="ta-btn-tip is-right" role="tooltip">${isCopied ? "Скопировано" : "Скопировать"}</span></button>
                <button type="button" class="ta-user-act-btn" data-a="ta-user-undo" data-msg-idx="${msgIdx}" data-msg-id="${esc(m.id || "")}" aria-label="Откатить до этого момента" title="Откатить до этого момента">${undoSvg}<span class="ta-btn-tip is-right" role="tooltip">Откатить до этого момента</span></button>
              </div>
            </div>`;
          }
          const toolsHTML = "";
          const disp = resolveDisplayArtifacts(m);
          const scReqs = (disp.searchCard && Array.isArray(disp.searchCard.requirements)) ? disp.searchCard.requirements : [];
          const rawBody = String(m.content || "").trim();
          const isShortFallbackReqBody = Boolean(scReqs.length && /^Требования\s*\(/i.test(rawBody));
          const hasDetailedBody = Boolean(rawBody.length > 140 && !isShortFallbackReqBody);
          const choicesHTML = (m.courseChoices && m.courseChoices.length)
            ? `<div class="ta-choice-card">
                <div class="ta-choice-head"><span class="ta-choice-ico" aria-hidden="true">${cardSvgs.book}</span><span>Уточните курс</span></div>
                <div class="ta-choice-grid">${m.courseChoices.map((c) => `<button type="button" class="ta-choice-opt" data-a="ta-pick-course" data-course="${esc(c.courseTitle)}" data-q="${esc(m.origQuery || "Что сдавать по JOIN?")}"><span class="ta-choice-opt-title">${esc(c.courseTitle)}</span><span class="ta-choice-opt-arrow" aria-hidden="true">${cardSvgs.arrowRight}</span></button>`).join("")}</div>
              </div>`
            : "";
          const draftJumpHTML = m.hasDraft
            ? `<div class="ta-msg-actions"><button type="button" class="btn soft sm" data-a="ta-open-work-draft">Открыть черновик</button></div>`
            : "";
          const handoffHTML = (m.readOnlyBlocked || m.suggestedMode === "work")
            ? `<div class="ta-msg-actions"><button type="button" class="btn soft sm" data-a="ta-handoff-to-work" data-q="${esc(m.origQuery || "")}">Перенести в «Работу»</button></div>`
            : "";
          const dlIcoSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>`;
          const openIcoSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/></svg>`;
          const renderPresHTML = (pr) => {
            if (!pr) return "";
            const rawUrl = String(pr.downloadUrl || "");
            const dlUrl = rawUrl + (rawUrl && !rawUrl.includes("?") ? scopeQuery() : "");
            const slideNote = pr.slideCount ? ` (${esc(String(pr.slideCount))} сл.)` : "";
            const fname = String(pr.filename || "presentation.pptx");
            const displayTitle = formatGeneratedFileTitle(fname, pr.title || pr.topic || fname);
            const srcList = Array.isArray(pr.sources) ? pr.sources : [];
            const srcText = srcList.slice(0, 2).map((s) => `${s.docTitle || ""}${s.section ? ` — ${s.section}` : ""}`).filter(Boolean).join("; ");
            const previewMeta = _extractDocPreviewMeta("presentation", pr, rawUrl);
            const previewHTML = previewMeta
              ? renderDocPreviewStageHTML({
                  ...previewMeta,
                  title: displayTitle,
                  unitLabel: "slide",
                  totalHint: pr.slideCount || 0,
                  downloadUrl: dlUrl,
                  filename: fname
                })
              : "";
            return `<div class="ta-doc-card-group">
              <div class="ta-pdf-card${srcText ? " has-src" : ""}">
                <div class="ta-file-card-main" title="${esc(fname)}">
                  <span class="ta-file-ico is-ppt" aria-hidden="true">${fileCardIconSVG("is-ppt", "pptx")}</span>
                  <div class="ta-pdf-card-meta">
                    <div class="ta-pdf-card-title">${esc(displayTitle)}</div>
                    <div class="ta-pdf-card-sub"><span class="ta-file-ext-tag is-ppt">PPTX</span>${pr.slideCount ? `<span class="ta-file-meta-dot" aria-hidden="true">·</span><span class="ta-file-meta-size">${esc(String(pr.slideCount))} сл.</span>` : ""}</div>
                  </div>
                </div>
                ${dlUrl ? `<div class="ta-pdf-card-acts">
                  <a class="ta-file-pill is-accent" href="${esc(dlUrl)}" download="${esc(fname)}" title="Скачать ${esc(fname)}">${dlIcoSvg}<span>Скачать ${esc(fname)}${slideNote}</span></a>
                </div>` : ""}
                ${srcText ? `<div class="ta-doc-card-src"><span class="ta-doc-card-src-ico" aria-hidden="true">${cardSvgs.file}</span><span>Источник: ${esc(srcText)}</span></div>` : ""}
              </div>
              ${previewHTML}
            </div>`;
          };
          const renderPdfHTML = (pd) => {
            if (!pd) return "";
            const pdId = String(pd.id || pd.pdfId || "").trim();
            const rawUrl = String(pd.downloadUrl || (pdId ? `/api/teacher-agent/pdfs/${encodeURIComponent(pdId)}/download` : ""));
            const dlUrl = rawUrl + (rawUrl && !rawUrl.includes("?") ? scopeQuery() : "");
            const viewUrl = dlUrl ? `${dlUrl}${dlUrl.includes("?") ? "&inline=1" : "?inline=1"}` : "";
            const fname = String(pd.filename || "document.pdf");
            const displayTitle = formatGeneratedFileTitle(fname, pd.title);
            const pages = Number(pd.pageCount) || 1;
            const sz = Number(pd.sizeBytes) || 0;
            const szLabel = sz >= 1048576
              ? `${(sz / 1048576).toFixed(1)} МБ`
              : (sz > 0 ? `${Math.max(1, Math.round(sz / 1024))} КБ` : "");
            const subParts = ["PDF", `${pages} стр.`];
            if (szLabel) subParts.push(szLabel);
            const previewMeta = _extractDocPreviewMeta("pdf", pd, rawUrl);
            const previewHTML = previewMeta
              ? renderDocPreviewStageHTML({
                  ...previewMeta,
                  title: displayTitle,
                  unitLabel: "page",
                  totalHint: pages,
                  downloadUrl: dlUrl,
                  filename: fname
                })
              : "";
            return `<div class="ta-doc-card-group">
              <div class="ta-pdf-card">
                <div class="ta-file-card-main" title="${esc(fname)}">
                  <span class="ta-file-ico is-pdf" aria-hidden="true">${fileCardIconSVG("is-pdf", "pdf")}</span>
                  <div class="ta-pdf-card-meta">
                    <div class="ta-pdf-card-title">${esc(displayTitle)}</div>
                    <div class="ta-pdf-card-sub"><span class="ta-file-ext-tag is-pdf">${esc(subParts[0])}</span><span class="ta-file-meta-dot" aria-hidden="true">·</span><span class="ta-file-meta-size">${esc(subParts.slice(1).join(" · "))}</span></div>
                  </div>
                </div>
                ${dlUrl ? `<div class="ta-pdf-card-acts">
                  <a class="ta-file-pill" href="${esc(viewUrl)}" target="_blank" rel="noopener">Открыть</a>
                  <a class="ta-file-pill is-accent" href="${esc(dlUrl)}" download="${esc(fname)}">${dlIcoSvg}<span>Скачать PDF</span></a>
                </div>` : ""}
              </div>
              ${previewHTML}
            </div>`;
          };
          const renderGenFilesHTML = (gfItems) => {
            if (!Array.isArray(gfItems) || !gfItems.length) return "";
            return `<div class="ta-gen-files" data-count="${gfItems.length === 1 ? "1" : "many"}">${gfItems.map((gf) => {
              const gfId = String(gf.id || gf.fileId || "").trim();
              const rawUrl = String(gf.downloadUrl || (gfId ? `/api/teacher-agent/files/${encodeURIComponent(gfId)}/download` : ""));
              const dlUrl = rawUrl + (rawUrl && !rawUrl.includes("?") ? scopeQuery() : "");
              const viewUrl = dlUrl ? `${dlUrl}${dlUrl.includes("?") ? "&inline=1" : "?inline=1"}` : "";
              const fname = String(gf.filename || gf.title || "file");
              const badge = fileAttachBadgeMeta(fname);
              const extLow = String(gf.ext || "").trim().toLowerCase() || (fname.includes(".") ? fname.split(".").pop().toLowerCase() : "");
              const sz = Number(gf.sizeBytes) || 0;
              const szLabel = sz >= 1048576
                ? `${(sz / 1048576).toFixed(1)} МБ`
                : (sz > 0 ? `${Math.max(1, Math.round(sz / 1024))} КБ` : "");
              const isVideo = /^(mp4|webm|mov)$/.test(extLow);
              const isAudio = /^(mp3|wav|ogg)$/.test(extLow);
              const isImage = /^(png|jpg|jpeg|webp|gif|svg)$/.test(extLow);
              const isOfficePreview = /^(pptx?|pdf|docx?|xlsx?)$/.test(extLow);
              const icoCls = isImage ? "is-img" : badge.cls;
              const displayTitle = formatGeneratedFileTitle(fname, gf.title);
              let mediaHTML = "";
              if (viewUrl && isVideo) {
                mediaHTML = `<video class="ta-gen-media-video" controls preload="metadata" src="${esc(viewUrl)}"></video>`;
              } else if (viewUrl && isAudio) {
                mediaHTML = `<audio class="ta-gen-media-audio" controls preload="metadata" src="${esc(viewUrl)}"></audio>`;
              } else if (viewUrl && isImage) {
                mediaHTML = `<a class="ta-gen-media-link" href="${esc(viewUrl)}" target="_blank" rel="noopener" title="Открыть изображение в полном размере"><img class="ta-gen-media-img" loading="lazy" src="${esc(viewUrl)}" alt="${esc(fname)}"></a>`;
              }
              const officeMeta = isOfficePreview ? _extractDocPreviewMeta("file", gf, rawUrl) : null;
              const officePreviewHTML = officeMeta
                ? renderDocPreviewStageHTML({
                    ...officeMeta,
                    title: displayTitle,
                    unitLabel: /^pptx?$/.test(extLow) ? "slide" : "page",
                    totalHint: 0,
                    downloadUrl: dlUrl,
                    filename: fname
                  })
                : "";
              const canOpen = Boolean(dlUrl && (gf.previewable || isVideo || isAudio || isImage || extLow === "pdf" || extLow === "md" || extLow === "html" || extLow === "txt" || extLow === "csv"));
              const mainInner = `<span class="ta-file-ico ${icoCls}" aria-hidden="true">${fileCardIconSVG(icoCls, extLow)}</span>
                  <div class="ta-pdf-card-meta">
                    <div class="ta-pdf-card-title">${esc(displayTitle)}</div>
                    <div class="ta-pdf-card-sub"><span class="ta-file-ext-tag ${icoCls}">${esc(badge.extLabel)}</span>${szLabel ? `<span class="ta-file-meta-dot" aria-hidden="true">·</span><span class="ta-file-meta-size">${esc(szLabel)}</span>` : ""}</div>
                  </div>`;
              const mainBlock = dlUrl
                ? `<a class="ta-file-card-main" href="${esc(dlUrl)}" download="${esc(fname)}" title="${esc(fname)}">${mainInner}</a>`
                : `<div class="ta-file-card-main" title="${esc(fname)}">${mainInner}</div>`;
              return `<div class="ta-gen-file-wrap${mediaHTML ? " has-media" : ""}${officePreviewHTML ? " has-preview" : ""}">
                ${mediaHTML}
                <div class="ta-pdf-card">
                  ${mainBlock}
                  ${dlUrl ? `<div class="ta-pdf-card-acts">
                    ${canOpen ? `<a class="ta-file-act-ico" href="${esc(viewUrl)}" target="_blank" rel="noopener" title="Открыть ${esc(fname)}" aria-label="Открыть ${esc(fname)}">${openIcoSvg}</a>` : ""}
                    <a class="ta-file-act-ico is-dl" href="${esc(dlUrl)}" download="${esc(fname)}" title="Скачать ${esc(fname)}" aria-label="Скачать ${esc(fname)}">${dlIcoSvg}</a>
                  </div>` : ""}
                </div>
                ${officePreviewHTML}
              </div>`;
            }).join("")}</div>`;
          };
          const renderSchedHTML = (schedObj) => {
            const schedWeeks = (schedObj && Array.isArray(schedObj.weeks) && schedObj.weeks.length)
              ? schedObj.weeks
              : ((schedObj && Array.isArray(schedObj.days))
                ? [{
                    key: "single",
                    label: schedObj.periodLabel || "Расписание",
                    rangeLabel: "",
                    uniCount: schedObj.uniCount || 0,
                    tutorCount: schedObj.tutorCount || 0,
                    days: schedObj.days
                  }]
                : null);
            if (!schedWeeks) return "";
            return `<div class="ta-rich-sched${schedWeeks.length === 1 ? " is-single" : ""}">
              ${(schedWeeks.length > 2 && schedObj && schedObj.periodLabel) ? `<div class="ta-sched-month-head">
                <b>${esc(schedObj.periodLabel)}</b>
                <span class="ta-num">Всего пар: ${esc(String(schedObj.uniCount || 0))}${schedObj.tutorCount ? ` · Реп.: ${esc(String(schedObj.tutorCount))}` : ""}</span>
              </div>` : ""}
              <div class="ta-sched-weeks${schedWeeks.length > 1 ? " is-dual" : ""}">
                ${schedWeeks.map((w) => {
                  const uniC = Number(w.uniCount || 0);
                  const tutC = Number(w.tutorCount || 0);
                  const countLabel = (tutC === 0 && uniC > 0)
                    ? `Пар: ${uniC}`
                    : `Пар: ${uniC} · Реп.: ${tutC}`;
                  return `<section class="ta-sched-week">
                    <div class="ta-sched-head">
                      <span class="ta-sched-head-left">
                        <span class="ta-sched-ico" aria-hidden="true">${cardSvgs.calendar}</span>
                        <b>${esc(w.label || "Расписание")}</b>
                        ${w.rangeLabel ? `<span class="ta-sched-range ta-num">${esc(w.rangeLabel)}</span>` : ""}
                      </span>
                      <span class="ta-sched-counts ta-num">${esc(countLabel)}</span>
                    </div>
                    ${(w.days || []).map((day) => `<div class="ta-sched-day">
                      <div class="ta-sched-day-title">${esc(day.label)}</div>
                      ${(day.items || []).map((it) => `<div class="ta-sched-row ${it.kind === "uni" ? "is-uni" : "is-tutor"}" title="${esc(it.time + " · " + it.title + (it.meta ? " · " + it.meta : "") + " · " + it.tag)}">
                        <span class="ta-sched-time">${esc(it.time)}</span>
                        <span class="ta-sched-main">
                          <span class="ta-sched-title">${esc(it.title)}</span>
                          ${it.meta ? `<span class="ta-sched-meta">${esc(it.meta)}</span>` : ""}
                        </span>
                        <span class="ta-sched-tag ${it.kind === "uni" ? "is-uni" : "is-tutor"}">${esc(it.tag)}</span>
                      </div>`).join("")}
                    </div>`).join("") || `<div class="small muted">${esc(w.emptyMessage || "Нет занятий на выбранный период.")}</div>`}
                  </section>`;
                }).join("")}
              </div>
            </div>
            <div class="ta-msg-actions"><button type="button" class="btn soft sm" data-a="go" data-v="tutor-calendar">Открыть календарь</button></div>`;
          };
          const renderSearchHTML = (sc) => {
            if (!sc || !Array.isArray(sc.results)) return "";
            const badgeTxt = sc.engine === "hybrid_embeddings"
              ? "RAG · Giga-Embeddings"
              : `RAG · ${String(sc.corpusCount || sc.results.length)} записей`;
            const reqsList = Array.isArray(sc.requirements) ? sc.requirements : [];
            const renderReqMeta = (rq, emptyDeadlineLabel) => `<div class="ta-req-meta">
              ${rq.deliverableFormat ? `<div class="ta-req-kv"><span class="ta-req-k">Формат</span><span class="ta-req-v">${esc(rq.deliverableFormat)}</span></div>` : ""}
              ${rq.rubricSummary ? `<div class="ta-req-kv"><span class="ta-req-k">Шкала</span><span class="ta-req-v">${esc(rq.rubricSummary)}</span></div>` : ""}
              <div class="ta-req-kv${rq.deadline ? "" : " is-missing"}"><span class="ta-req-k">Срок</span><span class="ta-req-v ta-num${rq.deadline ? "" : " is-muted"}">${!rq.deadline ? `<span class="ta-req-miss-dot" aria-hidden="true"></span>` : ""}${esc(rq.deadline || emptyDeadlineLabel)}</span></div>
            </div>`;
            const reqsHTML = reqsList.length
              ? (hasDetailedBody
                  ? `<div class="ta-req-box is-compact">
                      ${reqsList.slice(0, 1).map((rq) => `<div class="ta-req-item is-compact">
                        <div class="ta-req-cite">
                          <span class="ta-req-cite-ico" aria-hidden="true">${railSvgs.file}</span>
                          <b>${esc(rq.docTitle || "Документ")}</b>
                          <span class="ta-req-sec-chip">Раздел «${esc(rq.section || "Общий")}»</span>
                          ${rq.scopeLabel ? `<span class="ta-scope-pill${rq.courseScope === "own" ? " is-own" : " is-dept"}">${esc(rq.scopeLabel)}</span>` : ""}
                          ${rq.courseId ? `<button type="button" class="btn ghost sm ta-rag-go" data-a="ta-rag-open-course" data-course-id="${esc(rq.courseId)}" data-topic-id="${esc(rq.topicId || "")}" data-tab="materials">Открыть</button>` : ""}
                        </div>
                        ${renderReqMeta(rq, "не задан в методичке")}
                      </div>`).join("")}
                    </div>`
                  : `<div class="ta-req-box">
                      <div class="ta-req-box-title">Требования (документ и раздел)</div>
                      ${reqsList.map((rq) => `<div class="ta-req-item">
                        <div class="ta-req-cite">
                          <span class="ta-req-cite-ico" aria-hidden="true">${railSvgs.file}</span>
                          <b>${esc(rq.docTitle || "Документ")}</b>
                          <span class="ta-req-sec-chip">Раздел «${esc(rq.section || "Общий")}»</span>
                          ${rq.scopeLabel ? `<span class="ta-scope-pill${rq.courseScope === "own" ? " is-own" : " is-dept"}">${esc(rq.scopeLabel)}</span>` : ""}
                        </div>
                        ${(rq.items && rq.items.length)
                          ? `<ul class="ta-req-list">${rq.items.map((it) => `<li>${esc(it)}</li>`).join("")}</ul>`
                          : (rq.excerpt ? `<div class="ta-rag-snip">${esc(rq.excerpt)}</div>` : "")}
                        ${renderReqMeta(rq, "не задан в методичке")}
                      </div>`).join("")}
                    </div>`)
              : "";
            const renderRagRow = (r) => {
              const rKind = String(r.kind || "course");
              let actionBtn = "";
              if (r.downloadUrl) {
                const sep = String(r.downloadUrl).includes("?") ? "" : scopeQuery();
                actionBtn = `<a class="btn ghost sm ta-rag-go" href="${esc(r.downloadUrl + sep)}" download>PPTX</a>`;
              } else if (r.kind === "schedule") {
                actionBtn = `<button type="button" class="btn ghost sm ta-rag-go" data-a="go" data-v="tutor-calendar">Календарь</button>`;
              } else if (r.courseId) {
                actionBtn = `<button type="button" class="btn ghost sm ta-rag-go" data-a="ta-rag-open-course" data-course-id="${esc(r.courseId)}" data-topic-id="${esc(r.topicId || "")}" data-tab="${esc(r.tab || "structure")}">Открыть</button>`;
              }
              const scopeTag = r.scopeLabel ? `<span class="ta-scope-pill${r.courseScope === "own" ? " is-own" : (r.courseScope === "department" ? " is-dept" : "")}">${esc(r.scopeLabel)}</span>` : "";
              return `<div class="ta-rag-row">
                <div class="ta-rag-row-top">
                  <span class="ta-rag-kind is-${esc(rKind)}">${esc(r.kindLabel || "Материал")}</span>
                  ${scopeTag}
                  <span class="ta-rag-title">${esc(r.title || "")}</span>
                  ${actionBtn}
                </div>
                ${r.source ? `<div class="ta-rag-src">${esc(r.source)}</div>` : ""}
                ${r.snippet ? `<div class="ta-rag-snip">${esc(r.snippet)}</div>` : ""}
              </div>`;
            };
            let resultsBlockHTML = "";
            if (reqsList.length) {
              resultsBlockHTML = sc.results.length
                ? `<details class="ta-rag-more"><summary>Материалы по теме (${sc.results.length})</summary><div class="ta-rag-list">${sc.results.map(renderRagRow).join("")}</div></details>`
                : "";
            } else if (sc.results.length) {
              const headRows = sc.results.slice(0, 3).map(renderRagRow).join("");
              const tailRows = sc.results.length > 3
                ? `<details class="ta-rag-more"><summary>Показать ещё (${sc.results.length - 3})</summary><div class="ta-rag-list">${sc.results.slice(3).map(renderRagRow).join("")}</div></details>`
                : "";
              resultsBlockHTML = `<div class="ta-rag-list">${headRows}</div>${tailRows}`;
            } else {
              resultsBlockHTML = `<div class="small muted">Попробуйте переформулировать запрос или добавить материалы в разделе «Курсы».</div>`;
            }
            return `<div class="ta-rag-card${reqsList.length ? " is-req-focused" : ""}">
              ${!reqsList.length ? `<div class="ta-rag-head">
                <span class="ta-rag-head-left">
                  <b>${esc(sc.searchScopeLabel || "Поиск по системе")}</b>
                  <span class="ta-rag-badge ta-num">${esc(badgeTxt)}</span>
                </span>
                <span class="ta-num">Найдено: ${esc(String(sc.results.length))}</span>
              </div>` : ""}
              ${reqsHTML}
              ${resultsBlockHTML}
            </div>`;
          };
          const taskReqsHTML = (disp.showRequirementsCard && Array.isArray(m.requirementsCard) && m.requirementsCard.length)
            ? `<div class="ta-req-box is-compact">
                ${m.requirementsCard.slice(0, 1).map((rq) => `<div class="ta-req-item is-compact">
                  <div class="ta-req-cite">
                    <span class="ta-req-cite-ico" aria-hidden="true">${railSvgs.file}</span>
                    <b>${esc(rq.docTitle || "Документ")}</b>
                    <span class="ta-req-sec-chip">Раздел «${esc(rq.section || "Общий")}»</span>
                  </div>
                  <div class="ta-req-meta">
                    ${rq.deliverableFormat ? `<div class="ta-req-kv"><span class="ta-req-k">Формат</span><span class="ta-req-v">${esc(rq.deliverableFormat)}</span></div>` : ""}
                    ${rq.rubricSummary ? `<div class="ta-req-kv"><span class="ta-req-k">Шкала</span><span class="ta-req-v">${esc(rq.rubricSummary)}</span></div>` : ""}
                    <div class="ta-req-kv${rq.deadline ? "" : " is-missing"}"><span class="ta-req-k">Срок</span><span class="ta-req-v ta-num${rq.deadline ? "" : " is-muted"}">${!rq.deadline ? `<span class="ta-req-miss-dot" aria-hidden="true"></span>` : ""}${esc(rq.deadline || "не задан в методичке")}</span></div>
                  </div>
                </div>`).join("")}
              </div>`
            : "";
          const srcHTML = (m.sources && m.sources.length)
            ? `<div class="ta-msg-tags">${m.sources.slice(0, 8).map((s) => {
                const rawUrl = String((s && s.url) || "").trim();
                const isWebUrl = /^https?:\/\//i.test(rawUrl);
                const docTitle = String((s && s.docTitle) || "").trim();
                const sec = String((s && s.section) || "").trim();
                const secSuffix = sec && sec.toLowerCase() !== docTitle.toLowerCase() ? ` · ${esc(sec)}` : "";
                if (isWebUrl) {
                  return `<a class="ta-pill ta-source-chip is-clickable is-web" href="${esc(rawUrl)}" target="_blank" rel="noopener noreferrer" title="${esc(rawUrl)}"><span class="ta-source-ico" aria-hidden="true">${cardSvgs.globe || cardSvgs.file}</span><span>${esc(docTitle || sec || rawUrl)}${secSuffix}</span></a>`;
                }
                return `<button type="button" class="ta-pill ta-source-chip is-clickable" data-a="ta-source-open" data-doc-id="${esc((s && s.docId) || "")}" data-doc-title="${esc(docTitle)}" data-section="${esc(sec)}" data-course-id="${esc((s && s.courseId) || "")}" title="Открыть материал"><span class="ta-source-ico" aria-hidden="true">${cardSvgs.file}</span><span>${esc(docTitle)}${sec ? ` · ${esc(sec)}` : ""}</span></button>`;
              }).join("")}</div>`
            : "";
          const renderBlocks = Array.isArray(disp.uiBlocks) ? disp.uiBlocks : [];
          const genFilesList = renderBlocks.filter((b) => b.type === "generated_file").map((b) => b.data);
          const genFilesHTML = renderGenFilesHTML(genFilesList);
          let emittedGenFiles = false;
          const uiBlocksHTML = renderBlocks.map((b) => {
            if (b.type === "schedule") return renderSchedHTML(b.data);
            if (b.type === "search") return renderSearchHTML(b.data);
            if (b.type === "review") return renderReviewCardHTML(b.data);
            if (b.type === "course_proposal") return renderCourseProposalCardHTML(b.data, msgIdx);
            if (b.type === "publish_proposal") return renderPublishProposalCardHTML(b.data, msgIdx);
            if (b.type === "announcement_proposal") return renderAnnouncementCardHTML(b.data, msgIdx);
            if (b.type === "presentation") return renderPresHTML(b.data);
            if (b.type === "pdf") return renderPdfHTML(b.data);
            if (b.type === "generated_file") {
              if (emittedGenFiles) return "";
              emittedGenFiles = true;
              return genFilesHTML;
            }
            return "";
          }).join("");
          const taskAskHTML = (!isAiMode && m.taskPrompt && Array.isArray(m.taskPrompt.groups))
            ? `<div class="ta-task-choices">
                ${m.taskPrompt.groups.map((grp) => `
                  <button type="button" class="btn soft sm" data-a="ta-task-create" data-kind="practice" data-group="${esc(grp)}" data-topic="${esc(m.taskPrompt.topic || "")}">Задание · ${esc(grp)}</button>
                  <button type="button" class="btn ghost sm" data-a="ta-task-create" data-kind="homework" data-group="${esc(grp)}" data-topic="${esc(m.taskPrompt.topic || "")}">ДЗ · ${esc(grp)}</button>
                `).join("")}
                <button type="button" class="btn ghost sm ta-task-full" data-a="ta-task-create" data-kind="course" data-group="" data-topic="${esc(m.taskPrompt.topic || "")}">Дополнить ваш курс</button>
              </div>`
            : "";
          const goCourseHTML = (!isAiMode && m.canGoCourses)
            ? `<div class="ta-msg-actions"><button type="button" class="btn sm" data-a="go" data-v="tutor-courses">Перейти в курс</button></div>`
            : "";
          const retryHTML = m.canRetryLocal
            ? `<div class="ta-msg-actions">
                <button type="button" class="btn soft sm" data-a="ta-retry-local" data-q="${esc(m.origQuery || "")}">Ответить локально</button>
                <button type="button" class="btn ghost sm" data-a="ta-quick-prompt" data-text="${esc(m.origQuery || "")}">Повторить</button>
              </div>`
            : "";
          const msgKey = String(m.id || m.traceId || `idx-${msgIdx}`);
          const aiCopyKey = `a:${msgKey}`;
          const isAiCopied = state.copiedMsgKey === aiCopyKey;
          const hasExportableText = Boolean(formatAssistantMsgExportText(m));
          const aiRelTime = formatRelativeMsgTime(m.createdAt);
          const aiBarHTML = (hasExportableText || aiRelTime)
            ? `<div class="ta-ai-msg-bar">
                ${hasExportableText ? `<button type="button" class="ta-msg-act-btn${isAiCopied ? " is-copied" : ""}" data-a="ta-ai-copy" data-msg-idx="${msgIdx}" aria-label="Скопировать ответ" title="${isAiCopied ? "Скопировано" : "Скопировать"}">${isAiCopied ? checkSvg : copySvg}<span class="ta-btn-tip is-left" role="tooltip">${isAiCopied ? "Скопировано" : "Скопировать"}</span></button>` : ""}
                ${aiRelTime ? `<span class="ta-ai-msg-time" data-ta-rel-ts="${esc(m.createdAt || "")}">${esc(aiRelTime)}</span>` : ""}
              </div>`
            : "";
          const hasBlockType = (t) => renderBlocks.some((b) => b && b.type === t);
          const hideScheduleBody = Boolean(
            hasBlockType("schedule") && !hasBlockType("search") && !hasBlockType("course_proposal")
            && !hasBlockType("publish_proposal") && !hasBlockType("announcement_proposal")
            && !hasBlockType("review") && !draftJumpHTML && !hasBlockType("presentation")
            && !hasBlockType("pdf") && !genFilesList.length && !m.readOnlyBlocked
            && !m.needsClarification && !(m.courseChoices && m.courseChoices.length)
          );
          const hideReqFallbackBody = Boolean(hasBlockType("search") && isShortFallbackReqBody);
          const bodyHTML = (!hideScheduleBody && !hideReqFallbackBody && m.content)
            ? `<div class="ta-msg-body is-md">${renderAssistantMarkdownHTML(m.content)}</div>`
            : "";
          const dw = m.dshWorker && typeof m.dshWorker === "object" ? m.dshWorker : null;
          const dwFiles = (dw && Array.isArray(dw.workspaceFiles) && dw.workspaceFiles.length) ? dw.workspaceFiles : [];
          const dshMetaHTML = (dw && dwFiles.length)
            ? `<div class="ta-dsh-meta">
                ${dw.agentMode === "work" ? `<span class="ta-dsh-pill">Песочница</span>` : ""}
                <span>Файлы: ${esc(dwFiles.join(", "))}</span>
              </div>`
            : "";
          const traceHTML = m.activityTrace
            ? renderActivityTraceHTML(m.activityTrace, { traceKey: msgKey, isStreaming: false })
            : "";
          return `<div class="ta-msg is-assistant">
            <div class="ta-msg-head">
              <span class="ta-msg-who">${sparkSvg}<span>${esc(m.modelLabel || modelDisp.name || "ИИ-ассистент")}</span></span>
            </div>
            ${traceHTML}
            ${dshMetaHTML}
            ${bodyHTML}
            ${uiBlocksHTML}${taskReqsHTML}${taskAskHTML}${goCourseHTML}${toolsHTML}${srcHTML}${choicesHTML}${handoffHTML}${draftJumpHTML}${isWorkMode && typeof TA.renderAutoChatCtaHTML === "function" ? TA.renderAutoChatCtaHTML(m) : ""}${retryHTML}${aiBarHTML}
          </div>`;
        }).join("") + streamMsgHTML
      : (() => {
          const curActiveSid = isWorkMode ? state.activeWorkSessionId : state.activeChatSessionId;
          if (state.sessionLoadingId && curActiveSid && state.sessionLoadingId === curActiveSid) {
            return `<div class="ta-chat-loading" role="status" aria-live="polite" style="padding:32px 16px;text-align:center;color:var(--muted);font-size:13.5px;">Загружаю чат…</div>`;
          }
          const welcomeName = resolveWelcomeFirstName();
          const welcomeStarD = (EGE.ui && EGE.ui.VEKTOR_STAR_D)
            || "M32.00 4.40C33.25 4.40 35.57 16.51 39.60 18.84C43.63 21.16 55.28 17.12 55.90 18.20C56.53 19.28 47.20 27.35 47.20 32.00C47.20 36.65 56.53 44.72 55.90 45.80C55.28 46.88 43.63 42.84 39.60 45.16C35.57 47.49 33.25 59.60 32.00 59.60C30.75 59.60 28.43 47.49 24.40 45.16C20.37 42.84 8.72 46.88 8.10 45.80C7.47 44.72 16.80 36.65 16.80 32.00C16.80 27.35 7.47 19.28 8.10 18.20C8.72 17.12 20.37 21.16 24.40 18.84C28.43 16.51 30.75 4.40 32.00 4.40Z";
          const welcomeAction = isWorkMode ? "Что сделаем сегодня?" : "Чем помочь сегодня?";
          const welcomeTitle = welcomeName
            ? `С возвращением, ${esc(welcomeName)}. ${welcomeAction}`
            : welcomeAction;
          return `<div class="ta-welcome">
            <div class="ta-welcome-logo" aria-hidden="true">
              <svg viewBox="0 0 64 64" fill="none">
                <defs>
                  <linearGradient id="ta-welcome-logo-grad" x1="32" y1="6" x2="32" y2="58" gradientUnits="userSpaceOnUse">
                    <stop class="ta-wm-s1" offset="0%"/>
                    <stop class="ta-wm-s2" offset="56%"/>
                    <stop class="ta-wm-s3" offset="100%"/>
                  </linearGradient>
                </defs>
                <path d="${welcomeStarD}" fill="url(#ta-welcome-logo-grad)"/>
              </svg>
            </div>
            <div class="ta-welcome-title">${welcomeTitle}</div>
          </div>`;
        })();

    const tabContent = state.rightTab === "schedule"
      ? renderScheduleTabHTML()
      : (state.rightTab === "courses"
        ? TA.renderCoursesTabHTML()
        : (state.rightTab === "chat"
          ? renderGroupChatTabHTML()
          : (state.rightTab === "journal" ? renderJournalTabHTML() : renderDraftTabHTML())));

    const buildModeSegHTML = (idAttr, extraCls) => `<div class="hh-seg equal ${extraCls || "ta-mode-seg"}"${idAttr ? ` id="${idAttr}"` : ""} role="group" aria-label="Режим ИИ">
      <button type="button" data-a="ta-main-mode" data-mode="chat" aria-pressed="${state.mainMode === "chat"}">Чат</button>
      <button type="button" data-a="ta-main-mode" data-mode="work" aria-pressed="${state.mainMode === "work"}">Работа${workBadgeCount > 0 ? ` (${workBadgeCount})` : ""}</button>
    </div>`;
    const modeSegHTML = buildModeSegHTML("ta-mode-seg", "ta-mode-seg");
    const inlineModeSegHTML = buildModeSegHTML("", "ta-mode-seg ta-mode-seg-inline");

    const modelsList = typeof getAvailableModels === "function" ? getAvailableModels() : AI_MODELS;
    const activeSub = (state.subscription && typeof state.subscription === "object") ? state.subscription : null;
    const activePlanId = String((activeSub && activeSub.planId) || "free").toLowerCase();
    const activePlanName = String((activeSub && activeSub.planName) || "Бесплатный");
    const activeModelObj = modelsList.find((m) => m && m.id === state.selectedModel && !m.locked)
      || modelsList.find((m) => m && !m.locked)
      || modelsList[0]
      || { id: "", name: "Нет активных моделей", tone: "slate", hasThinking: false, thinkingLevels: [], contextWindow: 128000, unavailable: true };
    const slideCls = state.modelSlideDir === "forward" ? " is-slide-fwd" : (state.modelSlideDir === "back" ? " is-slide-back" : "");
    const limitsNoticePopoverHTML = (!state.limitsNoticeDismissed && (activePlanId === "free" || activePlanId === "start"))
      ? `<div class="ta-limits-notice" id="ta-limits-popover-notice" role="status">
          <span class="ta-limits-notice-ico" aria-hidden="true">${boltSvg}</span>
          <span class="ta-limits-notice-copy">
            <b>Расширенные квоты «Вектор ИИ»</b>
            <span>Доступ в РФ из браузера · СБП и карты РФ · от 490 ₽/мес</span>
          </span>
          <button type="button" class="ta-limits-close" data-a="ta-dismiss-limits-notice" title="Закрыть уведомление" aria-label="Закрыть уведомление">${closeMiniSvg}</button>
        </div>`
      : "";
    let popoverBodyHTML = "";
    if (state.modelMenuOpen && state.modelSubmenu === "usage") {
      const qData = (state.usage && state.usage.quota) || (activeSub && activeSub.quota) || null;
      const pct7d = qData && qData.remaining7dPct != null ? Number(qData.remaining7dPct) : 100;
      const pct5h = qData && qData.remaining5hPct != null ? Number(qData.remaining5hPct) : 100;
      const has5h = !(qData && qData.has5hLimit === false);
      const sub5h = !has5h ? "Без ограничений" : "5-часовое окно";
      const sub7d = "Недельное окно";
      const resetEta5h = (has5h && qData) ? formatQuotaResetEta(qData.resetAt5h, qData.resetIn5hSec) : "";
      const resetEta7d = qData ? formatQuotaResetEta(qData.resetAt7d, qData.resetIn7dSec) : "";
      const ctxInfo = (state.usage && state.usage.context) || null;
      const ctxWin = Number((activeModelObj && activeModelObj.contextWindow) || (ctxInfo && ctxInfo.contextWindow) || 128000);
      let ctxUsed = (ctxInfo && ctxInfo.usedTokens != null && activeSessId) ? (Number(ctxInfo.usedTokens) || 0) : 0;
      if (ctxUsed <= 0 && activeMsgs.length > 0) {
        const totalChars = activeMsgs.reduce((acc, m) => acc + String((m && m.content) || "").length, 0);
        ctxUsed = Math.round(totalChars / 3.2) + 1200;
      }
      const ctxPct = (ctxUsed > 0 && ctxWin > 0) ? Math.max(1, Math.min(100, Math.round((ctxUsed / ctxWin) * 100))) : 0;
      const canCompact = Boolean(activeSessId && activeMsgs.length && !state.busy);
      popoverBodyHTML = `<div class="ta-pop-view${slideCls}" id="ta-usage-popover" role="group" aria-label="Квоты моделей">
        <div class="ta-subpop-head">
          <button type="button" class="ta-subpop-back" data-a="ta-model-back">${chevLeftSvg}<span>Квота</span></button>
          <span class="ta-subpop-acts">
            <button type="button" class="ta-subpop-compact" data-a="ta-dsh-compact" title="Сжать контекст диалога (/compact)"${canCompact ? "" : " disabled"}>Сжать</button>
            <button type="button" class="ta-subpop-refresh" data-a="ta-check-usage">Обновить</button>
          </span>
        </div>
        <div class="ta-usage-row">
          <div class="ta-usage-copy">
            <span class="ta-usage-label">Лимит 5ч</span>
            <span class="ta-usage-sub ta-num">${esc(sub5h)}</span>
            ${resetEta5h ? `<span class="ta-usage-reset${pct5h === 0 ? " is-exceeded" : ""} ta-num"${qData && qData.resetAt5h ? ` data-ta-reset-at="${esc(qData.resetAt5h)}"` : ""}>${esc(resetEta5h)}</span>` : ""}
          </div>
          <div class="ta-usage-meter">${has5h ? `<span class="ta-usage-val ta-num">${pct5h}%</span>${usageRingSvg(pct5h, pct5h === 0 ? "warn" : "ok")}` : `<span class="ta-pill is-ok">Без лимита</span>`}</div>
        </div>
        <div class="ta-usage-row">
          <div class="ta-usage-copy">
            <span class="ta-usage-label">Недельный лимит</span>
            <span class="ta-usage-sub ta-num">${esc(sub7d)}</span>
            ${resetEta7d ? `<span class="ta-usage-reset${pct7d === 0 ? " is-exceeded" : ""} ta-num"${qData && qData.resetAt7d ? ` data-ta-reset-at="${esc(qData.resetAt7d)}"` : ""}>${esc(resetEta7d)}</span>` : ""}
          </div>
          <div class="ta-usage-meter"><span class="ta-usage-val ta-num">${pct7d}%</span>${usageRingSvg(pct7d, pct7d === 0 ? "warn" : "ok")}</div>
        </div>
        <div class="ta-usage-row">
          <div class="ta-usage-copy">
            <span class="ta-usage-label">Контекстное окно</span>
            <span class="ta-usage-sub ta-num">${esc(formatTokenCount(ctxUsed))} из ${esc(formatTokenCount(ctxWin))} · ${esc(activeModelObj.name)}</span>
          </div>
          <div class="ta-usage-meter"><span class="ta-usage-val ta-num">${ctxPct}%</span>${usageRingSvg(ctxPct, "api")}</div>
        </div>
        ${(qData && qData.exceeded) ? `<div class="ta-usage-upgrade-row"><button type="button" class="ta-usage-upgrade-btn" data-a="ta-sub-open">Повысить тариф</button></div>` : ""}
      </div>`;
    } else if (state.modelMenuOpen) {
      const provOrder = ["anthropic", "gemini", "openai", "deepseek", "gigachat", "openrouter", "custom"];
      const provCounts = {};
      const provLabels = {};
      modelsList.forEach((m) => {
        if (!m) return;
        const pInfo = typeof inferModelProviderInfo === "function" ? inferModelProviderInfo(m) : { key: "custom", label: "Другая" };
        provCounts[pInfo.key] = (provCounts[pInfo.key] || 0) + 1;
        if (!provLabels[pInfo.key]) provLabels[pInfo.key] = pInfo.label;
      });
      const provKeys = provOrder.filter((k) => provCounts[k] > 0).concat(
        Object.keys(provCounts).filter((k) => !provOrder.includes(k))
      );
      const dynamicPaidProviders = provKeys
        .filter((pk) => pk !== "gigachat")
        .map((pk) => provLabels[pk] || (TA_PROVIDER_META && TA_PROVIDER_META[pk] && TA_PROVIDER_META[pk].label) || pk)
        .slice(0, 4);
      const dynamicSubMeta = dynamicPaidProviders.length
        ? dynamicPaidProviders.join(", ")
        : "Все модели платформы";
      popoverBodyHTML = `<div class="ta-pop-view${slideCls}" id="ta-model-list-view">
        <div class="ta-model-sec-title">Модель</div>
        ${limitsNoticePopoverHTML}
        <div class="ta-model-list" id="ta-model-list-items">
          ${renderModelListItemsHTML(modelsList, activeModelObj, state)}
        </div>
        <div class="ta-model-sep"></div>
        <div class="ta-model-footer">
          ${(() => {
            const subDateStr = activePlanId !== "free" ? formatSubExpiresDate(activeSub && activeSub.expiresAt) : "";
            const subExpiring = activePlanId !== "free" && isSubExpiringSoon(activeSub);
            const isPaidSub = activePlanId !== "free";
            const subTitle = isPaidSub ? `Подписка · ${esc(activePlanName)}` : "Купить подписку";
            const subMeta = !isPaidSub
              ? esc(dynamicSubMeta)
              : (subExpiring
                  ? `Остался 1 день · до ${esc(subDateStr)}`
                  : (subDateStr ? `Активна до ${esc(subDateStr)}` : "Активна"));
            const subPill = !isPaidSub ? "от 490 ₽" : (subExpiring ? "Продлить" : "Тарифы");
            const rightSubHTML = (!isPaidSub || subExpiring)
              ? `<span class="ta-model-buy-price">${subPill}</span>`
              : `<span class="ta-model-sub-act"><span>${subPill}</span><span class="ta-model-chev" aria-hidden="true">${chevRightSvg}</span></span>`;
            return `<button type="button" class="ta-model-buy-btn${isPaidSub ? " is-manage" : ""}${subExpiring ? " is-expiring" : ""}" data-a="ta-sub-open">
              <span class="ta-model-sub-main">
                <span class="ta-model-sub-ico" aria-hidden="true">${sparkSvg}</span>
                <span class="ta-model-sub-copy">
                  <span class="ta-model-sub-title">${subTitle}</span>
                  <span class="ta-model-sub-meta">${subMeta}</span>
                </span>
              </span>
              ${rightSubHTML}
            </button>`;
          })()}
          <button type="button" class="ta-model-usage-btn" data-a="ta-usage-toggle">
            <span class="ta-model-opt-main">
              <span class="ta-model-usage-ico" aria-hidden="true">${usageSvg}</span>
              <span class="ta-model-usage-title">Квота</span>
            </span>
            <span class="ta-model-opt-right"><span class="ta-model-chev" aria-hidden="true">${chevRightSvg}</span></span>
          </button>
        </div>
      </div>`;
    }

    const flyoutModelObj = (state.modelMenuOpen && !state.modelSubmenu && state.effortFlyoutModelId)
      ? modelsList.find((m) => m && m.id === state.effortFlyoutModelId && !m.locked && m.hasThinking)
      : null;
    const effortFlyoutHTML = flyoutModelObj ? renderEffortFlyoutHTML(flyoutModelObj) : "";
    if (effortFlyoutHTML && typeof requestAnimationFrame === "function") {
      requestAnimationFrame(() => positionEffortFlyout());
    }

    const modelEnterCls = state.modelJustOpened ? " is-pop-enter" : "";
    state.modelJustOpened = false;
    const modelPopoverHTML = state.modelMenuOpen
      ? `<div class="ta-model-popover${modelEnterCls}" id="ta-model-popover" role="dialog" aria-label="Выбор модели">${popoverBodyHTML}${effortFlyoutHTML}</div>`
      : "";

    const permEnterCls = state.permJustOpened ? " is-pop-enter" : "";
    state.permJustOpened = false;
    const wt = (state.workTools && typeof state.workTools === "object")
      ? state.workTools
      : { codeMode: true, subagent: true, subagentFork: true, agentTeam: true, workflow: true, skills: true, web: true, askUser: true, mcpResources: true };
    const workToolRows = [
      { id: "codeMode", name: "Code Mode (Python)", desc: isAiMode ? "Цепочки инструментов и фильтрация в Rust-песочнице Python" : "Скриптовый вызов и фильтрация инструментов в Rust-песочнице Python" },
      { id: "subagent", name: "Субагенты", desc: isAiMode ? "Параллельная обработка нескольких задач" : "Параллельная проверка пачки работ" },
      { id: "subagentFork", name: "Форк субагента", desc: "Ответвление с копией истории чата" },
      { id: "agentTeam", name: "Команда агентов", desc: "Общая доска задач для команды" },
      { id: "workflow", name: "Пайплайны", desc: "Декларативные многошаговые сценарии" },
      { id: "skills", name: "Навыки SKILL.md", desc: isAiMode ? "Динамические навыки агента" : "Динамические методические навыки" },
      { id: "web", name: "Веб-источники", desc: "Поиск и загрузка материалов в сети" },
      { id: "askUser", name: "Карточки уточнения", desc: "Нативные вопросы перед действием" },
      { id: "mcpResources", name: "Ресурсы MCP", desc: isAiMode ? "Чтение файлов и проектов рабочей среды" : "Чтение живых курсов, черновиков и проектов (vektor://)" }
    ];
    const permPopoverHTML = (state.mainMode === "work" && state.permMenuOpen)
      ? `<div class="ta-perm-popover${permEnterCls}" id="ta-perm-popover" role="dialog" aria-label="Разрешения">
          <div class="ta-model-sec-title">Разрешения</div>
          <div class="ta-model-list">
            ${PERM_MODES.map((p) => {
              const isSel = state.permMode === p.id;
              return `<button type="button" class="ta-perm-opt${isSel ? " is-active" : ""}" data-a="ta-perm-pick" data-perm="${esc(p.id)}">
                <span class="ta-perm-ico" aria-hidden="true">${permIconFor(p.id)}</span>
                <span class="ta-perm-copy">
                  <span class="ta-model-opt-main"><b>${esc(p.name)}</b>${p.badge ? `<span class="ta-model-badge">${esc(p.badge)}</span>` : ""}</span>
                  <span class="ta-perm-desc">${esc(p.desc)}</span>
                </span>
                <span class="ta-model-opt-right">${isSel ? checkSvg : ""}</span>
              </button>`;
            }).join("")}
          </div>
          <div class="ta-perm-tools-sec">
            <div class="ta-model-sec-title">Инструменты работы</div>
            <div class="ta-work-tools-list">
              ${workToolRows.map((tr) => {
                const isOn = wt[tr.id] !== false;
                return `<button type="button" class="ta-work-tool-row${isOn ? " is-on" : ""}" role="switch" aria-checked="${isOn ? "true" : "false"}" data-a="ta-work-tool-toggle" data-tool="${esc(tr.id)}">
                  <span class="ta-work-tool-copy">
                    <b>${esc(tr.name)}</b>
                    <span>${esc(tr.desc)}</span>
                  </span>
                  <span class="ta-work-tool-switch${isOn ? " is-on" : ""}" aria-hidden="true"><span></span></span>
                </button>`;
              }).join("")}
            </div>
          </div>
        </div>`
      : "";

    const workDrawerHTML = (state.mainMode === "work" && state.workToolOpen && state.workToolOpen !== "stand")
      ? `<section class="ta-panel ta-work-drawer" aria-label="Рабочая панель преподавателя"><div class="ta-row-between"><b class="small muted">Рабочая панель</b><button type="button" class="btn ghost sm" data-a="ta-work-drawer-close">Закрыть</button></div>${tabContent}</section>`
      : "";

    const pendingList = state.pendingFiles.length ? state.pendingFiles : (state.pendingFile ? [state.pendingFile] : []);
    const thumbCloseSvg = `<svg viewBox="0 0 12 12" width="10" height="10" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" aria-hidden="true"><path d="M2.5 2.5l7 7M9.5 2.5l-7 7"/></svg>`;
    const pendingRowHTML = pendingList.length
      ? `<div class="ta-ag-files-row">${pendingList.map((att, idx) => {
          if (att.kind === "image") {
            return `<div class="ta-ag-thumb-item" title="${esc(att.name)}">
              ${att.dataUrl ? `<img class="ta-ag-thumb-img" src="${esc(att.dataUrl)}" alt="${esc(att.name)}">` : `<span class="ta-ag-thumb-ph">Фото</span>`}
              <button type="button" class="ta-ag-thumb-x" data-a="ta-clear-file" data-idx="${idx}" aria-label="Убрать фото">${thumbCloseSvg}</button>
            </div>`;
          }
          const fm = fileAttachBadgeMeta(att.name);
          const statusTxt = att.extracting
            ? "Читаю…"
            : (att.extractError ? "Ошибка" : (att.metaSummary || ""));
          const statusCls = att.extracting
            ? " is-loading"
            : (att.extractError ? " is-error" : "");
          return `<div class="ta-ag-file-card${att.extractError ? " is-error" : ""}" title="${esc(att.extractError ? `${att.name}: ${att.extractError}` : att.name)}">
            <span class="ta-ag-file-ext ${fm.cls}" aria-hidden="true">${esc(fm.extLabel)}</span>
            <span class="ta-ag-file-meta">
              <span class="ta-ag-file-name">${esc(fm.baseName)}</span>
              ${statusTxt ? `<span class="ta-ag-file-status${statusCls}">${esc(statusTxt)}</span>` : ""}
            </span>
            <button type="button" class="ta-ag-thumb-x" data-a="ta-clear-file" data-idx="${idx}" aria-label="Убрать файл">${thumbCloseSvg}</button>
          </div>`;
        }).join("")}</div>`
      : "";

    const mentionItems = state.mentionMenuOpen ? filteredMentions(state.mentionQuery) : [];
    const mentionPopoverHTML = (state.mentionMenuOpen && mentionItems.length)
      ? `<div class="ta-mention-popover" id="ta-mention-popover" role="listbox" aria-label="Команды через @">
          <div class="ta-mention-sec-title">Команды</div>
          <div class="ta-model-list">
            ${mentionItems.map((cmd, idx) => {
              const isAct = idx === state.mentionIdx;
              return `<button type="button" class="ta-mention-opt${isAct ? " is-active" : ""}" role="option" aria-selected="${isAct}" data-a="ta-mention-pick" data-token="${esc(cmd.token)}">
                <span class="ta-mention-ico" aria-hidden="true">${mentionIconFor(cmd.id)}</span>
                <span class="ta-mention-label">${esc(cmd.label)}</span>
                <span class="ta-mention-desc">${esc(cmd.desc)}</span>
              </button>`;
            }).join("")}
          </div>
        </div>`
      : "";

    const hasInterim = Boolean(String(state.voiceInterim || "").trim());
    const micEqualizerHTML = `<span class="ta-mic-eq" aria-hidden="true"><span></span><span></span><span></span></span>`;
    const micBusyDotsHTML = `<span class="ta-mic-eq is-busy" aria-hidden="true"><span></span><span></span><span></span></span>`;
    const micBtnInner = state.listening
      ? `${micEqualizerHTML}<span class="ta-btn-tip" role="tooltip">Остановить запись <kbd>⌃M</kbd></span>`
      : (state.voiceBusy ? micBusyDotsHTML : micSvg);
    const micAriaLabel = state.listening ? "Остановить запись" : "Голосовой ввод";
    const micTitle = state.listening ? "Остановить запись (Ctrl+M)" : "Голосовой ввод (GigaASR)";
    const sendTipHTML = state.listening ? `<span class="ta-btn-tip is-right" role="tooltip">Остановить и отправить</span>` : "";

    const liveQuota = (state.usage && state.usage.quota) || (activeSub && activeSub.quota) || null;
    const limitsBannerHTML = (liveQuota && liveQuota.exceeded)
      ? (() => {
          const exWin = liveQuota.exceededWindow === "5h" ? "5h" : "7d";
          const exResetIso = exWin === "5h"
            ? (liveQuota.resetAt5h || liveQuota.resetAt)
            : (liveQuota.resetAt7d || liveQuota.resetAt);
          const exResetSec = exWin === "5h"
            ? (liveQuota.resetIn5hSec != null ? liveQuota.resetIn5hSec : liveQuota.resetInSec)
            : (liveQuota.resetIn7dSec != null ? liveQuota.resetIn7dSec : liveQuota.resetInSec);
          const exEta = formatQuotaResetEta(exResetIso, exResetSec);
          return `<div class="ta-limits-bar is-quota-exceeded" id="ta-quota-exceeded-banner" role="alert">
            <div class="ta-limits-bar-main">
              <span class="ta-limits-notice-ico" aria-hidden="true">${boltSvg}</span>
              <span class="ta-limits-bar-text"><b>Исчерпан ${exWin === "5h" ? "5-часовой" : "недельный"} лимит</b>${exEta ? ` · <span class="ta-num"${exResetIso ? ` data-ta-reset-at="${esc(exResetIso)}"` : ""}>${esc(exEta)}</span>` : ""}</span>
            </div>
            <div class="ta-limits-bar-acts">
              <button type="button" class="ta-limits-cta-btn" data-a="ta-sub-open">Повысить тариф</button>
            </div>
          </div>`;
        })()
      : ((!state.limitsNoticeDismissed && !state.modelMenuOpen && activePlanId === "free")
        ? `<div class="ta-limits-bar" id="ta-limits-banner" role="status">
            <div class="ta-limits-bar-main">
              <span class="ta-limits-notice-ico" aria-hidden="true">${boltSvg}</span>
              <span class="ta-limits-bar-text"><b>Расширенные квоты «Вектор ИИ»</b> · доступ в РФ · СБП и карты РФ</span>
            </div>
            <div class="ta-limits-bar-acts">
              <button type="button" class="ta-limits-cta-btn" data-a="ta-sub-open">Купить подписку</button>
              <button type="button" class="ta-limits-close" data-a="ta-dismiss-limits-notice" title="Закрыть уведомление" aria-label="Закрыть уведомление">${closeMiniSvg}</button>
            </div>
          </div>`
        : "");

    const activeProjectObj = isWorkMode && state.activeProjectId
      ? (state.data.workProjects || []).find((p) => p.id === state.activeProjectId) || null
      : null;
    const activeProjCourse = activeProjectObj && activeProjectObj.courseId
      ? (state.data.courses || []).find((c) => c.id === activeProjectObj.courseId) || null
      : null;
    const activeProjCourseTitle = activeProjCourse ? activeProjCourse.title : (activeProjectObj && activeProjectObj.courseId ? activeProjectObj.courseId : "");
    const isNewWorkChat = isWorkMode && !activeSessId && activeMsgs.length === 0 && !activeStreamMsg;
    const rawEnvMode = isWorkMode
      ? ((activeProjectObj && activeProjectObj.sourceMode) || state.workEnvMode || (isAiMode ? "remote" : "courses"))
      : (isAiMode ? "remote" : "courses");
    const effEnvMode = (isAiMode && rawEnvMode === "courses") ? "remote" : rawEnvMode;
    const envMeta = envIconAndLabel(effEnvMode);
    const projFileNames = (activeProjectObj && Array.isArray(activeProjectObj.files))
      ? activeProjectObj.files.map((f) => f && f.name).filter(Boolean)
      : [];
    const sessFileNames = Array.isArray(activeSessObj && activeSessObj.workspaceFiles)
      ? activeSessObj.workspaceFiles
      : (Array.isArray(state.activeWorkWorkspaceFiles) ? state.activeWorkWorkspaceFiles : []);
    const allCtxFiles = [];
    projFileNames.concat(sessFileNames).forEach((fn) => {
      if (fn && !allCtxFiles.includes(fn)) allCtxFiles.push(fn);
    });

    const ctxEnvPopoverHTML = (isNewWorkChat && state.ctxEnvMenuOpen)
      ? `<div class="ta-ctx-popover is-env" id="ta-ctx-env-popover" role="menu" aria-label="Среда работы">
          ${(isAiMode ? ["remote"] : ["courses", "remote"]).map((mKey) => {
            const meta = envIconAndLabel(mKey);
            const isSel = effEnvMode === mKey;
            return `<button type="button" class="ta-ctx-env-opt${isSel ? " is-active" : ""}" role="menuitemradio" aria-checked="${isSel}" data-a="ta-ctx-env-pick" data-mode="${mKey}">
              <span class="ta-ctx-env-ico">${meta.icon}</span>
              <span class="ta-ctx-env-copy"><b>${esc(meta.label)}</b><span>${esc(meta.desc)}</span></span>
              <span class="ta-ctx-env-right">${isSel ? checkSvg : ""}</span>
            </button>`;
          }).join("")}
          <div class="ta-ctx-divider"></div>
          <button type="button" class="ta-ctx-env-opt${effEnvMode === "computer" ? " is-active" : ""}" role="menuitemradio" aria-checked="${effEnvMode === "computer"}" data-a="ta-ctx-env-pick" data-mode="computer">
            <span class="ta-ctx-env-ico">${railSvgs.pc}</span>
            <span class="ta-ctx-env-copy"><b>Компьютер</b><span>Локальные папки · в приложении</span></span>
            <span class="ta-ctx-env-right">${effEnvMode === "computer" ? checkSvg : chevRightSvg}</span>
          </button>
          ${effEnvMode === "computer" ? `<div class="ta-ctx-env-dl" id="ta-ctx-env-dl">
            <button type="button" class="ta-proj-dl-btn" data-a="ta-proj-download-app" data-platform="exe">${railSvgs.win}<span>Скачать на компьютер</span></button>
            <button type="button" class="ta-proj-dl-btn" data-a="ta-proj-download-app" data-platform="dmg">${railSvgs.mac}<span>Скачать на Mac</span></button>
          </div>` : ""}
        </div>`
      : "";

    const ctxProjPopoverHTML = (isNewWorkChat && state.ctxProjMenuOpen)
      ? `<div class="ta-ctx-popover is-proj" id="ta-ctx-proj-popover" role="dialog" aria-label="Выбор проекта">
          <div class="ta-ctx-proj-search-wrap">
            ${railSvgs.search}
            <input type="search" class="ta-ctx-proj-search-inp" id="ta-ctx-proj-search" data-ta-input="ctxProjSearch" value="${esc(state.ctxProjSearch || "")}" placeholder="Поиск проектов…" aria-label="Поиск проектов">
          </div>
          <div class="ta-ctx-proj-list" id="ta-ctx-proj-list">${renderCtxProjectRowsHTML()}</div>
          <div class="ta-ctx-divider"></div>
          <button type="button" class="ta-ctx-footer-btn" data-a="ta-ctx-new-project">${railSvgs.folderPlus}<span>Новый проект</span></button>
          <button type="button" class="ta-ctx-footer-btn${!state.activeProjectId ? " is-active" : ""}" data-a="ta-ctx-pick-project" data-id="">${railSvgs.folderOff}<span>Без проекта</span></button>
        </div>`
      : "";

    const ctxFilesPopoverHTML = (isNewWorkChat && state.ctxFilesMenuOpen && allCtxFiles.length)
      ? `<div class="ta-ctx-popover is-files" id="ta-ctx-files-popover" role="dialog" aria-label="Файлы чата">
          <div class="ta-ctx-files-title">Файлы проекта и чата (${allCtxFiles.length})</div>
          <div class="ta-ctx-files-list">${allCtxFiles.map((fn) => `<div class="ta-ctx-file-row">${railSvgs.file}<span>${esc(fn)}</span></div>`).join("")}</div>
        </div>`
      : "";

    const workCtxBarHTML = isNewWorkChat
      ? `<div class="ta-ctx-bar" id="ta-composer-ctx-bar">
          <span class="ta-ctx-anchor">
            ${ctxEnvPopoverHTML}
            <button type="button" class="ta-ctx-pill${state.ctxEnvMenuOpen ? " is-open" : ""}" id="ta-ctx-env-btn" data-a="ta-ctx-env-toggle" aria-expanded="${state.ctxEnvMenuOpen}">${envMeta.icon}<span>${esc(envMeta.label)}</span>${chevDownSvg}</button>
          </span>
          <span class="ta-ctx-anchor">
            ${ctxProjPopoverHTML}
            <button type="button" class="ta-ctx-pill${state.ctxProjMenuOpen ? " is-open" : ""}" id="ta-ctx-proj-btn" data-a="ta-ctx-proj-toggle" aria-expanded="${state.ctxProjMenuOpen}">${activeProjectObj ? `<span class="ta-proj-folder-ico is-${esc(activeProjectObj.color || "blue")}">${railSvgs.folder}</span>` : railSvgs.folderOff}<span>${esc(activeProjectObj ? activeProjectObj.title : "Без проекта")}</span>${chevDownSvg}</button>
          </span>
          ${(!isAiMode && activeProjCourseTitle && effEnvMode === "courses") ? `<span class="ta-ctx-meta-chip" title="Привязанный курс">${railSvgs.book}<span>${esc(activeProjCourseTitle)}</span></span>` : ""}
          ${allCtxFiles.length ? `<span class="ta-ctx-anchor ta-ctx-files-anchor">${ctxFilesPopoverHTML}<button type="button" class="ta-ctx-meta-chip is-btn" data-a="ta-ctx-files-toggle" aria-expanded="${state.ctxFilesMenuOpen}" title="${esc(allCtxFiles.join(", "))}">${railSvgs.file}<span>${allCtxFiles.length} ${ruPlur(allCtxFiles.length, "файл", "файла", "файлов")}</span></button></span>` : ""}
        </div>`
      : "";

    const curSessBusy = isSessionBusy(isWorkMode ? "work" : "chat", activeSessId);
    const hasComposerContent = Boolean(
      String(state.chatInput || "").trim() ||
      String(state.voiceInterim || "").trim() ||
      state.pendingFiles.length ||
      state.pendingFile
    );
    const sendBtnAria = state.listening
      ? "Остановить и отправить"
      : (curSessBusy ? "Добавить в очередь" : "Отправить");
    const stopBtnHTML = curSessBusy
      ? `<button type="button" id="ta-stop-btn" class="ta-ag-stop-btn" data-a="ta-stop-gen" aria-label="Остановить ответ" title="Остановить ответ"><span class="ta-ag-stop-sq" aria-hidden="true"></span></button>`
      : "";
    const queueTrayHTML = renderQueueTrayHTML(activeQueueKey());

    const isMobileComposerOpen = Boolean(
      state.mobileComposerExpanded ||
      state.modelMenuOpen ||
      state.permMenuOpen ||
      state.mentionMenuOpen ||
      state.listening ||
      hasComposerContent
    );
    const composerFormHTML = `<form class="ta-ag-composer${isMobileComposerOpen ? " is-mobile-expanded" : ""}${hasComposerContent ? " has-content" : ""}" data-f="ta-chat-form">
        <div id="ta-cmd-hint-slot">${renderMentionHintHTML(state.chatInput)}</div>
        ${pendingRowHTML}
        <div class="ta-input-stage${hasInterim ? " has-interim" : ""}" id="ta-voice-stage">
          <div class="ta-input-mirror" id="ta-voice-mirror" aria-hidden="true">${hasInterim ? buildVoiceMirrorInnerHTML(state.chatInput, state.voiceInterim) : ""}</div>
          <textarea class="ta-ag-input" id="ta-chat-input" data-ta-input="chatInput" rows="1" enterkeyhint="send" placeholder="${chatInputPlaceholder(hasInterim)}">${esc(state.chatInput)}</textarea>
        </div>
        <div class="ta-ag-bar">
          ${modelPopoverHTML}
          <div class="ta-ag-bar-left">
            <label class="ta-ag-icon-btn" title="Прикрепить фото или любой файл" aria-label="Прикрепить фото или любой файл">${plusSvg}<input type="file" id="ta-sql-file" multiple hidden></label>
            <button type="button" class="ta-ag-model-btn${state.modelMenuOpen ? " is-open" : ""}${modelDisp.unavailable ? " is-unavailable" : ""}" data-a="ta-model-menu-toggle" aria-expanded="${state.modelMenuOpen}">
              <b>${esc(modelDisp.name)}</b>
              ${modelDisp.sub ? `<span class="ta-ag-model-sub">${esc(modelDisp.sub)}</span>` : ""}
              ${chevDownSvg}
            </button>
          </div>
          <div class="ta-ag-bar-right">
            ${state.mainMode === "work" ? `<span class="ta-ag-perm-anchor">${permPopoverHTML}<button type="button" class="ta-ag-mode-btn${state.permMode === "turbo" ? " is-turbo" : ""}${state.permMenuOpen ? " is-open" : ""}" data-a="ta-perm-menu-toggle" aria-expanded="${state.permMenuOpen}" title="Уровень автономности агента">${shieldSvg}<span>${esc(activePerm.name)}</span>${chevDownSvg}</button></span>` : ""}
            <button type="button" id="ta-voice-btn" class="ta-ag-icon-btn${state.listening ? " is-listening" : ""}${state.voiceBusy ? " is-busy" : ""}" data-a="ta-voice-toggle" aria-label="${micAriaLabel}" title="${micTitle}">${micBtnInner}</button>
            <button type="submit" id="ta-send-btn" class="ta-ag-send-btn${state.listening ? " is-voice-send" : ""}${curSessBusy ? " is-queue-send" : ""}${curSessBusy && !hasComposerContent ? " is-empty" : ""}" aria-label="${sendBtnAria}" title="${sendBtnAria}"${curSessBusy && !hasComposerContent ? " disabled" : ""}>${arrowRightSvg}${sendTipHTML}</button>
            ${stopBtnHTML}
          </div>
        </div>
        <div class="ta-drop-overlay" id="ta-drop-overlay" aria-hidden="true">
          <div class="ta-drop-overlay-card">
            <span class="ta-drop-overlay-ico">${railSvgs.file}</span>
            <div class="ta-drop-overlay-copy">
              <b>Отпустите, чтобы прикрепить файл</b>
              <span>Фото, SQL, TXT, MD, CSV, PDF и документы · до 6 файлов</span>
            </div>
          </div>
        </div>
      </form>`;

    const scrollDownSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 5v14"/><path d="m6 13 6 6 6-6"/></svg>`;
    const composerBlockHTML = `<div class="ta-ag-composer-wrap">
      <button type="button" class="ta-scroll-down-btn" id="ta-scroll-down-btn" data-a="ta-scroll-bottom" aria-label="Прокрутить вниз" title="Вниз" aria-hidden="true" tabindex="-1">${scrollDownSvg}</button>
      ${limitsBannerHTML}
      ${mentionPopoverHTML}
      ${queueTrayHTML}
      ${isNewWorkChat ? `<div class="ta-ag-composer-shell">${workCtxBarHTML}${composerFormHTML}</div>` : composerFormHTML}
    </div>`;

    const topNavHTML = standalone
      ? `<div class="ta-top-row"><button type="button" class="btn ghost sm ta-back-cab-btn" data-a="go" data-v="cabinet">← В кабинет</button></div>`
      : "";

    const useUnifiedSide = true;
    const railToggleLabel = isWorkMode ? "Проекты" : "Чаты";
    const railToggleSvg = railSvgs.panel;
    const isMobileVp = typeof window !== "undefined" && window.innerWidth < 960;
    const railIsOpen = isMobileVp ? !!state.mobileRailOpen : !state.railCollapsed;
    const railHTML = useUnifiedSide
      ? ""
      : (isWorkMode
        ? renderProjectsRailHTML(sessionsList, activeSessId, modeSegHTML)
        : renderChatsRailHTML(sessionsList, activeSessId, modeSegHTML));

    const sessionBarHTML = `<div class="ta-session-bar">
      <div class="ta-session-bar-left">
        ${useUnifiedSide ? "" : `<button type="button" class="ta-rail-toggle-btn${railIsOpen ? " is-open" : ""}" id="ta-rail-toggle" data-a="ta-rail-toggle" aria-expanded="${railIsOpen}" aria-label="${esc(railToggleLabel)}" title="${isWorkMode ? "Показать или скрыть проекты" : "Показать или скрыть чаты"}">
          ${railToggleSvg}
          <span class="ta-rail-toggle-label">${railToggleLabel}</span>
        </button>
        ${inlineModeSegHTML}`}
      </div>
      <div class="ta-session-bar-right">
        ${typeof TA.renderAdminStandTriggerBtnHTML === "function" ? TA.renderAdminStandTriggerBtnHTML() : ""}
        ${typeof TA.renderMemoryTriggerBtnHTML === "function" ? TA.renderMemoryTriggerBtnHTML() : ""}
        ${typeof TA.renderFilesTriggerBtnHTML === "function" ? TA.renderFilesTriggerBtnHTML() : ""}
        ${isWorkMode && typeof TA.renderResTriggerBtnHTML === "function" ? TA.renderResTriggerBtnHTML() : ""}
        ${isWorkMode && typeof TA.renderAutoTriggerBtnHTML === "function" ? TA.renderAutoTriggerBtnHTML() : ""}
        ${effScope === "demo" ? `<button type="button" class="ta-stand-toggle-btn${state.workToolOpen === "stand" ? " is-open" : ""}" id="ta-stand-toggle" data-a="ta-stand-toggle" aria-expanded="${state.workToolOpen === "stand"}" title="Панель демо-стенда Кейса №3">Стенд</button>` : ""}
        ${useUnifiedSide ? modeSegHTML : ""}
      </div>
    </div>`;

    const railW = clampRailWidth(state.railWidth || TA.RAIL_WIDTH_DEFAULT || 272, 0);

    const fallbackStartNames = modelsList.filter((m) => m && m.requiredPlan === "start").slice(0, 4).map((m) => m.name).filter(Boolean);
    const fallbackFlagshipNames = modelsList.filter((m) => m && (m.requiredPlan === "pro" || m.requiredPlan === "ultra")).slice(0, 3).map((m) => m.name).filter(Boolean);
    const fallbackPlans = [
      {
        id: "start",
        name: "Старт",
        priceRub: 490,
        priceFormatted: "490 ₽",
        periodLabel: "в месяц",
        badge: "1× лимиты",
        popular: false,
        has5hLimit: true,
        tagline: "Для повседневных учебных и рабочих задач",
        features: [
          "Работает в РФ напрямую из браузера",
          "Оплата по СБП (0%) и картой РФ (МИР)",
          fallbackStartNames.length
            ? `Базовые модели каталога: ${fallbackStartNames.join(", ")} и другие`
            : "Доступ ко всем базовым моделям каталога платформы"
        ]
      },
      {
        id: "pro",
        name: "Про",
        priceRub: 1990,
        priceFormatted: "1 990 ₽",
        periodLabel: "в месяц",
        badge: "Популярный · 5×",
        popular: true,
        has5hLimit: true,
        tagline: "Все передовые модели платформы и расширенные квоты",
        features: [
          "Работает в РФ напрямую из браузера",
          "Оплата по СБП (0%) и картой РФ (МИР)",
          fallbackFlagshipNames.length
            ? `Все передовые модели каталога, включая ${fallbackFlagshipNames.join(" и ")}`
            : "Все передовые и флагманские модели каталога платформы",
          "Расширенные квоты (в 5× выше «Старта») за счёт умного кэширования контекста"
        ]
      },
      {
        id: "ultra",
        name: "Максимум",
        priceRub: 9900,
        priceFormatted: "9 900 ₽",
        periodLabel: "в месяц",
        badge: "25× · без 5ч лимита",
        popular: false,
        has5hLimit: false,
        tagline: "Без 5-часовых ограничений для интенсивной работы",
        features: [
          "Работает в РФ напрямую из браузера",
          "Оплата по СБП (0%) и картой РФ (МИР)",
          fallbackFlagshipNames.length
            ? `Все передовые модели каталога, включая ${fallbackFlagshipNames.join(" и ")}`
            : "Все передовые и флагманские модели каталога платформы",
          "Максимальные квоты (в 5× выше «Про») за счёт умного кэширования контекста",
          "Нет 5-часовых лимитов — только большой недельный запас"
        ]
      }
    ];
    const modalPlans = (Array.isArray(state.subscriptionPlans) && state.subscriptionPlans.length)
      ? state.subscriptionPlans
      : fallbackPlans;
    const subDemoEnabled = false;
    const paymentsConfigured = Boolean(cfg && cfg.paymentsConfigured === true && !state.subPaymentsUnavailable);
    const subPayMethod = state.subPayMethod === "card" ? "card" : "sbp";
    const activeExpDateStr = activePlanId !== "free" ? formatSubExpiresDate(activeSub && activeSub.expiresAt) : "";
    const subModalHTML = state.subModalOpen
      ? `<div class="ta-sub-backdrop" id="ta-sub-backdrop" data-a="ta-sub-close">
          <div class="ta-sub-modal" id="ta-sub-modal" role="dialog" aria-modal="true" aria-labelledby="ta-sub-modal-title" data-a="ta-sub-stay">
            <div class="ta-sub-head">
              <div class="ta-sub-title-wrap">
                ${paymentsConfigured
                  ? `<div class="ta-sub-kickers"><span class="ta-sub-kicker">${cardSvg}<span>Прямая оплата по СБП и картой РФ (МИР)</span></span></div>`
                  : ""}
                <h2 id="ta-sub-modal-title">Выберите подписку на «Вектор ИИ»</h2>
                <p class="ta-sub-sub">Доступ ко всем ИИ-моделям платформы на 30 дней с расширенными квотами за счёт умного кэширования контекста.</p>
                ${activePlanId !== "free"
                  ? `<p class="ta-sub-active-line">Активная подписка: <b>${esc(activePlanName)}</b>${activeExpDateStr ? ` · действует до <b class="num">${esc(activeExpDateStr)}</b>` : ""}. Повторная покупка добавит +1 месяц (30 дней).</p>`
                  : ""}
              </div>
              <button type="button" class="ta-sub-close-btn" data-a="ta-sub-close" aria-label="Закрыть окно подписки" title="Закрыть">${closeMiniSvg}</button>
            </div>
            ${paymentsConfigured
              ? `<div class="adm-filter-pills" role="radiogroup" aria-label="Способ оплаты подписки">
                  <button type="button" class="adm-filter-btn" data-a="ta-sub-method" data-v="sbp" aria-pressed="${subPayMethod === "sbp" ? "true" : "false"}">СБП (0%)</button>
                  <button type="button" class="adm-filter-btn" data-a="ta-sub-method" data-v="card" aria-pressed="${subPayMethod === "card" ? "true" : "false"}">Карта РФ (МИР / Visa / MC)</button>
                </div>`
              : `<div class="ta-sub-tg-notice">
                  <span class="ta-sub-tg-ico" aria-hidden="true">${tgPlaneSvg}</span>
                  <div class="ta-sub-tg-copy">
                    <b>Онлайн-оплата временно не работает — подключим подписку вручную</b>
                    <span>Напишите мне в Telegram <a href="${esc(ownerTelegramUrl("Здравствуйте! Хочу подключить подписку на «Вектор ИИ».") )}" target="_blank" rel="noopener">@${esc(OWNER_TG_HANDLE)}</a>, и я сам активирую выбранный тариф для вашего аккаунта.</span>
                  </div>
                </div>`}
            ${state.subError ? `<div class="ta-sub-error">${esc(state.subError)}</div>` : ""}
            ${state.subQr ? (() => {
              const qr = state.subQr;
              const bankHref = qr.sbpPayload || qr.confirmationUrl || "";
              const showPayUrl = Boolean(qr.paymentUrl && qr.paymentUrl !== bankHref);
              return `<div style="display:grid;gap:12px;justify-items:center;text-align:center;padding:12px 4px">
                <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;justify-content:center">
                  <b>Подписка «${esc(qr.planName || "")}» · ${esc(qr.priceFormatted || "")}</b>
                  ${qr.sandbox ? '<span class="ta-pill is-accent">Sandbox</span>' : ""}
                </div>
                <p style="margin:0;color:var(--muted,#667085);font-size:13.5px;max-width:420px">Отсканируйте QR-код СБП камерой телефона или откройте приложение своего банка. Подписка активируется автоматически.</p>
                ${qr.sbpQrDataUri ? `<img src="${esc(qr.sbpQrDataUri)}" alt="QR-код СБП" width="212" height="212" style="display:block;border-radius:12px;border:1px solid var(--line,rgba(0,0,0,.12));background:#fff;padding:6px">` : ""}
                <div style="display:flex;gap:8px;flex-wrap:wrap;justify-content:center">
                  ${bankHref ? `<a class="ta-sub-buy-btn" style="text-decoration:none;width:auto;padding:10px 18px" href="${esc(bankHref)}" target="_blank" rel="noopener">Открыть в приложении банка (СБП)</a>` : ""}
                  ${showPayUrl ? `<a class="ta-sub-free-reset" style="text-decoration:none;display:inline-flex;align-items:center" href="${esc(qr.paymentUrl)}" target="_blank" rel="noopener">Страница Т-Кассы</a>` : ""}
                </div>
                <div style="display:flex;gap:8px;flex-wrap:wrap;justify-content:center">
                  <button type="button" class="ta-sub-free-reset" data-a="ta-sub-qr-check"${qr.checking ? " disabled" : ""}>${qr.checking ? "Проверяем…" : "Я оплатил — проверить"}</button>
                  <button type="button" class="ta-sub-free-reset" data-a="ta-sub-qr-back">Назад к тарифам</button>
                </div>
                ${(qr.sandbox && qr.localMock) ? `<button type="button" class="ta-sub-buy-btn" style="max-width:300px" data-a="ta-sub-qr-sim"${qr.checking ? " disabled" : ""}>Тест: подтвердить оплату (Sandbox)</button>` : ""}
                ${qr.error ? `<div style="color:#d92d20;font-size:13px;font-weight:600">${esc(qr.error)}</div>` : ""}
              </div>`;
            })() : `<div class="ta-sub-grid">
              ${modalPlans.map((p) => {
                const isCur = activePlanId === p.id;
                const isHl = !isCur && (state.subHighlightPlan ? state.subHighlightPlan === p.id : Boolean(p.popular));
                const isBusy = state.subBusyPlanId === p.id;
                const cardCls = `ta-sub-card${p.popular ? " is-popular" : ""}${isHl ? " is-highlight" : ""}${isCur ? " is-current" : ""}`;
                const priceLabel = p.priceFormatted || `${p.priceRub} ₽`;
                const nbPriceLabel = String(priceLabel).replace(/\s+/g, "\u00A0");
                const badgeTxt = isCur ? (activeExpDateStr ? `Активен до ${activeExpDateStr}` : "Активный тариф") : (p.badge || "");
                const btnLabel = isBusy
                  ? "Оформление…"
                  : (isCur ? `Продлить на месяц · ${nbPriceLabel}` : `Купить на 1 мес · ${nbPriceLabel}`);
                return `<article class="${cardCls}">
                  <div class="ta-sub-card-top">
                    <span class="ta-sub-card-name">${esc(p.name)}</span>
                    ${badgeTxt ? `<span class="ta-sub-card-badge">${esc(badgeTxt)}</span>` : ""}
                  </div>
                  <div class="ta-sub-price-row">
                    <span class="ta-sub-price">${esc(nbPriceLabel)}</span>
                    <span class="ta-sub-period">/ ${esc(p.periodLabel || "в месяц")}</span>
                  </div>
                  <div class="ta-sub-tagline">${esc(p.tagline || "")}</div>
                  <ul class="ta-sub-features">
                    ${(Array.isArray(p.features) ? p.features : []).map((ft) => {
                      const s = String(ft || "");
                      if (s.indexOf("Работает в РФ") === 0) return `<li class="is-perk">${globeSvg}<span>${esc(s)}</span></li>`;
                      if (s.indexOf("Оплата по СБП") === 0 || s.indexOf("Оплата картой РФ") === 0) return `<li class="is-perk">${cardSvg}<span>${esc(s)}</span></li>`;
                      if (s.indexOf("Расширенные квоты") === 0 || s.indexOf("Максимальные квоты") === 0) return `<li class="is-emphasis">${sparkSubSvg}<strong>${esc(s)}</strong></li>`;
                      if (s.indexOf("Нет 5-часовых лимитов") === 0) return `<li class="is-emphasis">${clockSubSvg}<strong>${esc(s)}</strong></li>`;
                      return `<li>${checkSvg}<span>${esc(s)}</span></li>`;
                    }).join("")}
                  </ul>
                  ${paymentsConfigured
                    ? `<button type="button" class="ta-sub-buy-btn" data-a="ta-sub-buy" data-plan="${esc(p.id)}"${Boolean(state.subBusyPlanId) ? " disabled" : ""}>${esc(btnLabel)}</button>`
                    : (() => {
                        const tgText = `Здравствуйте! Хочу ${isCur ? "продлить" : "подключить"} подписку «${p.name}» (${priceLabel}/мес) в «Вектор ИИ».`;
                        const tgHref = ownerTelegramUrl(tgText);
                        return `<a class="ta-sub-buy-btn is-tg" href="${esc(tgHref)}" target="_blank" rel="noopener">${tgPlaneSvg}<span>Написать @${esc(OWNER_TG_HANDLE)} · ${esc(nbPriceLabel)}</span></a>`;
                      })()}
                </article>`;
              }).join("")}
            </div>`}
            <div class="ta-sub-foot">
              <span>Бесплатно навсегда: <b>модели GigaChat (0 ₽)</b> — безлимитно, сразу в браузере.</span>
              ${(subDemoEnabled && activePlanId !== "free")
                ? `<button type="button" class="ta-sub-free-reset" data-a="ta-sub-buy" data-plan="free"${state.subBusyPlanId ? " disabled" : ""}>Вернуться на Бесплатный (демо)</button>`
                : ""}
              <div class="ta-sub-legal-links">Оплачивая подписку, вы принимаете <a href="/terms" target="_blank" rel="noopener">Публичную оферту</a>, <a href="/refunds" target="_blank" rel="noopener">Правила оплаты и возврата</a> и <a href="/privacy" target="_blank" rel="noopener">Политику 152-ФЗ</a>${paymentsConfigured ? " · Принимаем СБП (0%) и карты РФ (МИР, Visa, Mastercard) через Т-Кассу." : ` · Пока платёжка не работает, напишите в Telegram <a href="${esc(ownerTelegramUrl())}" target="_blank" rel="noopener">@${esc(OWNER_TG_HANDLE)}</a> — подключу вручную.`}</div>
            </div>
          </div>
        </div>`
      : "";

    const renderSourcePreviewModalHTML = () => {
      const sp = state.sourcePreview && typeof state.sourcePreview === "object" ? state.sourcePreview : null;
      if (!sp) return "";
      const rubList = Array.isArray(sp.rubric) ? sp.rubric : [];
      const bodyMd = String(sp.contentMd || "").trim();
      const bodyTitle = String(sp.title || "").trim();
      const bodyHTML = bodyMd
        ? `<div class="ta-msg-body is-md">${renderAssistantMarkdownHTML(bodyMd)}</div>`
        : (bodyTitle
          ? `<p class="ta-src-empty-note">${esc(bodyTitle)}</p>`
          : `<p class="ta-src-empty-note muted">Полный текст фрагмента не загружен. Вы можете открыть материалы курса целиком.</p>`);
      return `<div class="ta-src-backdrop" id="ta-source-modal" role="presentation">
        <div class="ta-src-backdrop-scrim" data-a="ta-source-close"></div>
        <div class="ta-src-modal" role="dialog" aria-modal="true" aria-labelledby="ta-src-modal-title">
          <div class="ta-src-head">
            <div class="ta-src-head-main">
              <span class="ta-src-head-ico" aria-hidden="true">${cardSvgs.file}</span>
              <div class="ta-src-head-titles">
                <h2 id="ta-src-modal-title">${esc(sp.docTitle || "Материал курса")}</h2>
                <div class="ta-src-badges">
                  ${sp.section ? `<span class="ta-pill is-accent">${esc(sp.section)}</span>` : ""}
                  ${sp.courseTitle ? `<span class="ta-pill">${esc(sp.courseTitle)}</span>` : ""}
                </div>
              </div>
            </div>
            <button type="button" class="ta-rail-icon-btn" data-a="ta-source-close" title="Закрыть" aria-label="Закрыть">${closeMiniSvg}</button>
          </div>
          <div class="ta-src-scroll">
            ${(sp.deliverableFormat || sp.deadline || bodyTitle) ? `<div class="ta-src-meta">
              ${bodyTitle && bodyMd ? `<div class="ta-src-kv"><span>Тема раздела</span><b>${esc(bodyTitle)}</b></div>` : ""}
              ${sp.deliverableFormat ? `<div class="ta-src-kv"><span>Формат сдачи</span><b>${esc(sp.deliverableFormat)}</b></div>` : ""}
              <div class="ta-src-kv"><span>Срок сдачи</span><b>${esc(sp.deadline || "не указан в методичке")}</b></div>
            </div>` : ""}
            ${rubList.length ? `<div class="ta-src-rubric">
              <div class="ta-src-rubric-head">Критерии оценивания</div>
              <ul>${rubList.map((r) => `<li><span>${esc((r && (r.name || r.criterion || r.label || r.title)) || "")}</span><b class="ta-num">${esc(String((r && (r.points != null ? r.points : r.maxPoints)) != null ? (r.points != null ? r.points : r.maxPoints) : 0))} б.</b></li>`).join("")}</ul>
            </div>` : ""}
            <div class="ta-src-body">${bodyHTML}</div>
          </div>
          <div class="ta-src-foot">
            ${(!isAiMode && sp.courseId) ? `<button type="button" class="btn primary sm" data-a="ta-rag-open-course" data-course-id="${esc(sp.courseId)}" data-tab="materials">Открыть в курсе</button>` : "<span></span>"}
            <button type="button" class="btn ghost sm" data-a="ta-source-close">Закрыть</button>
          </div>
        </div>
      </div>`;
    };

    return `<section class="ta-shell" id="ta-workspace" data-mode="${esc(state.mainMode)}">
      <h1 class="sr">${isAiMode ? "Вектор ИИ" : "Помощник преподавателя вуза"}</h1>
      ${topNavHTML}
      ${standBar}
      ${workDrawerHTML}
      <div class="ta-workspace-body${useUnifiedSide ? " is-unified-side" : (state.railCollapsed ? " is-collapsed" : "")}" id="ta-workspace-body"${useUnifiedSide ? "" : ` style="--ta-rail-w:${railW}px"`}>
        ${useUnifiedSide ? "" : `<div class="ta-rail-backdrop${state.mobileRailOpen ? " is-open" : ""}" data-a="ta-rail-close"></div>
        <aside class="ta-entity-rail${state.mobileRailOpen ? " is-open" : ""}" id="ta-entity-rail" aria-label="${railToggleLabel}">
          ${railHTML}
        </aside>
        <div class="ta-rail-resizer" id="ta-rail-resizer" role="separator" aria-orientation="vertical" aria-label="Изменить ширину панели чатов и проектов" aria-valuemin="216" aria-valuemax="460" aria-valuenow="${railW}" tabindex="0" title="Потяните, чтобы изменить ширину (двойной клик — сбросить)"></div>`}
        <section class="ta-open-chat" aria-label="Чат с ИИ-агентом">
          ${sessionBarHTML}
          ${(!isAiMode && state.selectedCourse) ? `<div class="ta-course-pill-row"><span class="ta-pill is-accent">Курс: ${esc(state.selectedCourse)}</span></div>` : ""}
          <div class="ta-chat-log" id="ta-chat-log" data-chat-key="${esc(`${state.mainMode}:${activeSessId || "new"}`)}" data-msg-count="${activeMsgs.length}" data-busy="${curSessBusy ? "1" : "0"}"><div class="ta-chat-inner">${chatHTML}</div></div>
          ${composerBlockHTML}
        </section>
      </div>
      ${subModalHTML}
      ${renderSourcePreviewModalHTML()}
      ${isWorkMode && typeof TA.renderAutoModalHTML === "function" ? TA.renderAutoModalHTML() : ""}
      ${isWorkMode && typeof TA.renderResModalHTML === "function" ? TA.renderResModalHTML() : ""}
      ${typeof TA.renderFilesModalHTML === "function" ? TA.renderFilesModalHTML() : ""}
      ${typeof TA.renderMemoryModalHTML === "function" ? TA.renderMemoryModalHTML() : ""}
      ${typeof TA.renderAdminStandModalHTML === "function" ? TA.renderAdminStandModalHTML() : ""}
      ${renderDocLightboxHTML()}
    </section>`;
  }

  function getLessonsForDay(dayIso, dayDow, weekOffset) {
    syncUserSession();
    ensureLoaded(false);
    const lessons = state.data.schedule || [];
    const targetIso = String(dayIso || "").trim();
    const stCab = (EGE.views && EGE.views.tutorCabinet && typeof EGE.views.tutorCabinet.tState === "function")
      ? (EGE.views.tutorCabinet.tState() || {})
      : {};
    const timeOvMap = (stCab.uniTimeOverrides && typeof stCab.uniTimeOverrides === "object") ? stCab.uniTimeOverrides : {};
    const resolveEffDay = (l) => {
      const ov = l && timeOvMap[l.id];
      const hasDayOv = Boolean(ov && typeof ov === "object" && (ov.dayIso || (ov.dow !== undefined && ov.dow !== null && String(ov.dow) !== "")));
      const effIso = (ov && ov.dayIso) ? String(ov.dayIso).trim() : String((l && l.dateIso) || "").trim();
      let effDow = null;
      if (ov && typeof ov === "object" && ov.dow !== undefined && ov.dow !== null && String(ov.dow) !== "") {
        effDow = Number(ov.dow);
      } else if (effIso) {
        const dt = new Date(`${effIso}T12:00:00`);
        if (!Number.isNaN(dt.getTime())) effDow = dt.getDay();
      }
      return { ov, hasDayOv, effIso, effDow };
    };
    const effStart = (l) => {
      const ov = l && timeOvMap[l.id];
      return String((ov && ov.startTime) || (l && l.startTime) || "");
    };
    const nativeExact = [];
    const movedExact = [];
    if (targetIso) {
      for (const l of lessons) {
        if (!l) continue;
        const { hasDayOv, effIso } = resolveEffDay(l);
        if (!hasDayOv && String(l.dateIso || "") === targetIso) {
          nativeExact.push(l);
        } else if (hasDayOv && effIso === targetIso) {
          movedExact.push(Object.assign({}, l, { dateIso: targetIso }));
        }
      }
    }
    if (nativeExact.length) {
      const combined = nativeExact.slice();
      const seenExact = new Set(combined.map((l) => l.id));
      for (const m of movedExact) {
        if (!seenExact.has(m.id)) {
          seenExact.add(m.id);
          combined.push(m);
        }
      }
      return combined.sort((a, b) => effStart(a).localeCompare(effStart(b)));
    }
    const off = Number(weekOffset);
    const out = movedExact.slice();
    if (!Number.isFinite(off) || off < 0 || off > 8) {
      return out.sort((a, b) => effStart(a).localeCompare(effStart(b)));
    }
    const dowNum = Number(dayDow);
    if (!Number.isFinite(dowNum)) {
      return out.sort((a, b) => effStart(a).localeCompare(effStart(b)));
    }
    const seenIds = new Set(out.map((l) => l.id));
    const seen = new Set(out.map((l) => `${l.courseId}|${l.groupName}|${l.startTime}|${l.topic}`));
    for (const l of lessons) {
      if (!l || l.status === "cancelled" || seenIds.has(l.id)) continue;
      const { effIso, effDow } = resolveEffDay(l);
      if (!effIso || effDow !== dowNum) continue;
      const sig = `${l.courseId}|${l.groupName}|${l.startTime}|${l.topic}`;
      if (seen.has(sig)) continue;
      seen.add(sig);
      seenIds.add(l.id);
      out.push(Object.assign({}, l, { dateIso: targetIso || effIso, isWeeklyMirror: true }));
    }
    return out.sort((a, b) => effStart(a).localeCompare(effStart(b)));
  }

  function renderCalendarWidgetHTML() {
    syncUserSession();
    ensureLoaded(false);
    const effScope = state.loaded ? (state.resolvedScope || activeScope({ inside: true })) : activeScope({ inside: true });
    const courses = state.data.courses || [];
    const lessons = state.data.schedule || [];
    const first = lessons.find((l) => l.status !== "cancelled") || lessons[0] || null;
    const summaryText = first
      ? `В расписании ${lessons.length} пар(ы) вуза · Ближайшая: ${first.courseTitle} (${first.groupName}) — ${first.topic}`
      : (effScope === "workspace" && !courses.length
        ? "Пар вуза пока нет — создайте курс в разделе «Курсы» или переключитесь на демо-стенд."
        : "Расписание пар пока пусто.");
    return `<section class="ta-cal-widget" id="ta-cal-widget" aria-label="Управление парами вуза и ИИ">
      <div class="ta-row-between">
        <div>
          <b>Пары вуза и ИИ</b>
          <div class="small muted">${esc(summaryText)}</div>
        </div>
        <div class="row" style="gap:6px;flex-wrap:wrap">
          <a class="btn ghost sm" href="/api/teacher-agent/schedule.ics${scopeQuery({ inside: true })}" download="teacher-schedule.ics">Календарь .ics</a>
          <button type="button" class="btn ghost sm" data-a="ta-open-schedule">Управлять парами</button>
          <button type="button" class="btn sm" data-a="go" data-v="teacher-agent">Открыть ИИ</button>
        </div>
      </div>
    </section>`;
  }

  async function persistLocalSessionEntry(isWork, userText, assistantMsg, modelLabel, pendingList) {
    if (typeof fetch !== "function") return;
    const base = isWork ? "/api/teacher-agent/work-sessions" : "/api/teacher-agent/chat-sessions";
    const curSid = isWork ? state.activeWorkSessionId : state.activeChatSessionId;
    const targetSid = curSid || "new";
    try {
      const res = await apiCall(`${base}/${encodeURIComponent(targetSid)}/entries`, {
        method: "POST",
        body: JSON.stringify({
          userContent: userText,
          assistantContent: assistantMsg.content || "",
          modelLabel: modelLabel || "",
          model: state.selectedModel,
          permMode: state.permMode,
          projectId: isWork ? (state.activeProjectId || null) : null,
          attachments: (pendingList || []).map((a) => ({ name: a.name, kind: a.kind })),
          assistantMeta: {
            scheduleCard: assistantMsg.scheduleCard || null,
            searchCard: assistantMsg.searchCard || null,
            taskPrompt: assistantMsg.taskPrompt || null,
            courseProposal: assistantMsg.courseProposal || null,
            publishProposal: assistantMsg.publishProposal || null,
            announcementProposal: assistantMsg.announcementProposal || null,
            presentation: assistantMsg.presentation || null,
            pdfDocument: assistantMsg.pdfDocument || null,
            generatedFiles: Array.isArray(assistantMsg.generatedFiles) ? assistantMsg.generatedFiles : [],
            requirementsCard: assistantMsg.requirementsCard || null,
            triggeredCommand: assistantMsg.triggeredCommand || "",
            triggeredAuto: !!assistantMsg.triggeredAuto,
            canGoCourses: !!assistantMsg.canGoCourses
          }
        })
      });
      if (res && Array.isArray(res.messages) && res.messages.length && assistantMsg) {
        const srvAssist = [...res.messages].reverse().find((m) => m && m.role === "assistant");
        if (srvAssist && srvAssist.id) {
          assistantMsg.id = srvAssist.id;
          if (assistantMsg.courseProposal && assistantMsg.courseProposal.uiState && assistantMsg.courseProposal.uiState.dismissed && TA.markProposalDismissed) {
            TA.markProposalDismissed(srvAssist.id, "course");
          }
          if (assistantMsg.publishProposal && assistantMsg.publishProposal.uiState && assistantMsg.publishProposal.uiState.dismissed && TA.markProposalDismissed) {
            TA.markProposalDismissed(srvAssist.id, "publish");
          }
        }
      }
      if (res && res.session && res.session.id) {
        migrateSessionQueue(isWork ? "work" : "chat", res.session.id);
        if (isWork) {
          state.activeWorkSessionId = res.session.id;
          state.workNewBlank = false;
          state.activeWorkWorkspaceFiles = Array.isArray(res.session.workspaceFiles) ? res.session.workspaceFiles : [];
          state.data.workSessions = [res.session].concat((state.data.workSessions || []).filter((s) => s.id !== res.session.id));
        } else {
          state.activeChatSessionId = res.session.id;
          state.chatNewBlank = false;
          state.data.chatSessions = [res.session].concat((state.data.chatSessions || []).filter((s) => s.id !== res.session.id));
        }
        renderApp();
      }
    } catch (e) { /* игнор при офлайн-смоке */ }
  }


  const STREAM_PAINT_INTERVAL_MS = 85;
  let _streamPaintRaf = 0;
  let _streamPaintTimer = 0;
  let _streamLastPaintAt = 0;
  let _streamDirtyMeta = false;
  let _streamDirtyAnswer = false;
  let _streamPendingStick = false;
  let _streamTimerId = 0;
  let _turnSeq = 0;
  let _queueSeq = 0;

  function isTeacherAgentMounted() {
    return typeof TA.isTeacherAgentMounted === "function" ? TA.isTeacherAgentMounted() : true;
  }

  function ensureActiveTurns() {
    if (!state.activeTurns || typeof state.activeTurns !== "object") {
      state.activeTurns = {};
    }
    return state.activeTurns;
  }

  function activeTurnEntries() {
    return Object.values(ensureActiveTurns()).filter(Boolean);
  }

  function activeQueueKey(modeOverride, sidOverride) {
    const mode = modeOverride || activeSessionMode();
    const sid = sidOverride !== undefined
      ? sidOverride
      : (mode === "work" ? state.activeWorkSessionId : state.activeChatSessionId);
    return `${mode}:${sid || "new"}`;
  }

  function getTurnForSession(modeOverride, sidOverride) {
    const mode = modeOverride || activeSessionMode();
    const isW = mode === "work";
    const activeSid = sidOverride !== undefined
      ? sidOverride
      : (isW ? state.activeWorkSessionId : state.activeChatSessionId);
    const isBlankNew = sidOverride === undefined && (isW ? Boolean(state.workNewBlank) : Boolean(state.chatNewBlank));
    if (!activeSid && isBlankNew) return null;
    const key = activeQueueKey(mode, activeSid);
    return ensureActiveTurns()[key] || null;
  }

  function isLegacyManualStreamMsg(msg) {
    return Boolean(msg && typeof msg === "object" && !msg._turnOwned);
  }

  function isSessionBusy(modeOverride, sidOverride) {
    const mode = modeOverride || activeSessionMode();
    const isW = mode === "work";
    const activeSid = sidOverride !== undefined
      ? sidOverride
      : (isW ? state.activeWorkSessionId : state.activeChatSessionId);
    const isBlankNew = sidOverride === undefined && (isW ? Boolean(state.workNewBlank) : Boolean(state.chatNewBlank));
    if (!(!activeSid && isBlankNew)) {
      const key = activeQueueKey(mode, activeSid);
      if (ensureActiveTurns()[key]) return true;
    }
    const entries = activeTurnEntries();
    if (isLegacyManualStreamMsg(state.streamMsg) && !entries.some((t) => t && t.streamMsg === state.streamMsg)) {
      return state.streamMsg.mode === mode
        && (activeSid
          ? (!state.streamMsg.sessionId || state.streamMsg.sessionId === activeSid)
          : (!isBlankNew && (!state.streamMsg.sessionId || state.streamMsg.sessionId === "new")));
    }
    if (entries.length === 0) {
      return Boolean(state.busy);
    }
    return false;
  }

  function getActiveStreamMsg(modeOverride, sidOverride) {
    const mode = modeOverride || activeSessionMode();
    const isW = mode === "work";
    const activeSid = sidOverride !== undefined
      ? sidOverride
      : (isW ? state.activeWorkSessionId : state.activeChatSessionId);
    const isBlankNew = sidOverride === undefined && (isW ? Boolean(state.workNewBlank) : Boolean(state.chatNewBlank));
    const turns = ensureActiveTurns();
    if (activeSid) {
      const turn = turns[`${mode}:${activeSid}`];
      if (turn && turn.streamMsg) return turn.streamMsg;
    } else if (!isBlankNew) {
      const turn = turns[`${mode}:new`];
      if (turn && turn.streamMsg) return turn.streamMsg;
    }
    const entries = activeTurnEntries();
    if (isLegacyManualStreamMsg(state.streamMsg) && !entries.some((t) => t && t.streamMsg === state.streamMsg)) {
      if (
        state.streamMsg.mode === mode &&
        (activeSid
          ? (!state.streamMsg.sessionId || state.streamMsg.sessionId === activeSid)
          : (!isBlankNew || !state.streamMsg.sessionId || state.streamMsg.sessionId === "new"))
      ) {
        return state.streamMsg;
      }
    }
    return null;
  }

  function syncLegacyBusyMirror() {
    const entries = activeTurnEntries();
    state.busy = entries.length > 0;
    const curTurn = getTurnForSession();
    state.streamMsg = (curTurn && curTurn.streamMsg)
      ? curTurn.streamMsg
      : (isLegacyManualStreamMsg(state.streamMsg) ? state.streamMsg : null);
  }

  function isViewingTurn(turnObj) {
    if (!turnObj) return false;
    const isW = turnObj.mode === "work";
    if (activeSessionMode() !== turnObj.mode) return false;
    const curSid = isW ? state.activeWorkSessionId : state.activeChatSessionId;
    const curBlank = isW ? Boolean(state.workNewBlank) : Boolean(state.chatNewBlank);
    if (turnObj.sessionId && turnObj.sessionId !== "new") {
      return curSid === turnObj.sessionId;
    }
    return !curSid && !curBlank;
  }

  function getSessionQueue(queueKey, create) {
    if (!state.queuedBySession || typeof state.queuedBySession !== "object") {
      state.queuedBySession = {};
    }
    const k = String(queueKey || "chat:new");
    if (!Array.isArray(state.queuedBySession[k])) {
      if (!create) return [];
      state.queuedBySession[k] = [];
    }
    return state.queuedBySession[k];
  }

  function migrateSessionQueue(mode, newSid) {
    const sid = String(newSid || "").trim();
    if (!sid || sid === "new") return;
    if (!state.queuedBySession || typeof state.queuedBySession !== "object") return;
    const oldKey = `${mode}:new`;
    const newKey = `${mode}:${sid}`;
    if (oldKey === newKey) return;
    const pending = state.queuedBySession[oldKey];
    if (Array.isArray(pending) && pending.length) {
      const target = getSessionQueue(newKey, true);
      pending.forEach((it) => target.push(it));
    }
    delete state.queuedBySession[oldKey];
  }

  function enqueueChatMessage(cleanText, attachments, extra) {
    const key = activeQueueKey();
    const q = getSessionQueue(key, true);
    q.push({
      id: `q-${Date.now()}-${++_queueSeq}`,
      text: String(cleanText || ""),
      attachments: Array.isArray(attachments) ? attachments.slice() : [],
      extra: (extra && typeof extra === "object") ? Object.assign({}, extra) : null,
      createdAt: Date.now()
    });
    state.chatInput = "";
    state.activeMentionHint = "";
    state.dismissedMentionHint = "";
    state.pendingFiles = [];
    state.pendingFile = null;
    if (activeSessionMode() === "work") state.workDraftInput = "";
    else state.chatDraftInput = "";
    state.queueCollapsed = false;
    renderApp();
  }

  function dispatchQueuedItem(item, targetMode, targetSid) {
    if (!item) return;
    const nextExtra = Object.assign({}, (item.extra && typeof item.extra === "object") ? item.extra : {}, {
      fromQueue: true,
      attachments: Array.isArray(item.attachments) ? item.attachments.slice() : []
    });
    if (targetMode) nextExtra._targetMode = targetMode;
    if (targetSid !== undefined) nextExtra._targetSessionId = targetSid;
    sendChat(item.text || "", nextExtra);
  }

  function drainSessionQueueIfReady(mode, sid, opts) {
    const o = opts || {};
    const effMode = mode || activeSessionMode();
    const effSid = sid !== undefined ? (sid || "") : "";
    if (o.forcedItem) {
      const dispatch = () => dispatchQueuedItem(o.forcedItem, effMode, effSid);
      if (typeof queueMicrotask === "function") queueMicrotask(dispatch);
      else setTimeout(dispatch, 0);
      return true;
    }
    if (!o.allowAutoDrain || isSessionBusy(effMode, effSid)) return false;
    const qKey = activeQueueKey(effMode, effSid || "new");
    const qArr = getSessionQueue(qKey, false);
    if (!qArr.length) return false;
    const nextItem = qArr.shift();
    renderApp();
    const dispatchNext = () => dispatchQueuedItem(nextItem, effMode, effSid);
    if (typeof setTimeout === "function") setTimeout(dispatchNext, 0);
    else if (typeof queueMicrotask === "function") queueMicrotask(dispatchNext);
    else dispatchNext();
    return true;
  }

  function renderQueueTrayHTML(queueKey) {
    const q = getSessionQueue(queueKey, false);
    if (!q.length) return "";
    const chevSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>`;
    const sendNowSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>`;
    const editSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>`;
    const trashSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6M14 11v6"/></svg>`;
    const parts = String(queueKey || "chat:new").split(":");
    const qMode = parts[0] === "work" ? "work" : "chat";
    const qSidRaw = parts.slice(1).join(":");
    const qBusy = isSessionBusy(qMode, qSidRaw === "new" ? "" : qSidRaw);
    const subTxt = qBusy ? "Отправится после ответа агента" : "На паузе — нажмите → чтобы отправить";
    const listHTML = state.queueCollapsed
      ? ""
      : `<div class="ta-queue-list">${q.map((item) => {
          const previewText = item.text || (item.attachments && item.attachments.length ? `Файлы: ${item.attachments.map((a) => a.name).join(", ")}` : "");
          const attsHTML = (item.attachments && item.attachments.length)
            ? `<div class="ta-queue-atts">${item.attachments.map((a) => `<span class="ta-queue-att-chip">${esc(a.name || "файл")}</span>`).join("")}</div>`
            : "";
          return `<div class="ta-queue-item" data-qid="${esc(item.id)}">
            <div class="ta-queue-text-wrap">
              <div class="ta-queue-text">${esc(previewText)}</div>
              ${attsHTML}
            </div>
            <div class="ta-queue-acts">
              <button type="button" class="ta-queue-act-btn is-send" data-a="ta-queue-send-now" data-qid="${esc(item.id)}" title="Отправить сейчас" aria-label="Отправить сейчас">${sendNowSvg}</button>
              <button type="button" class="ta-queue-act-btn" data-a="ta-queue-edit" data-qid="${esc(item.id)}" title="Редактировать" aria-label="Редактировать">${editSvg}</button>
              <button type="button" class="ta-queue-act-btn is-del" data-a="ta-queue-remove" data-qid="${esc(item.id)}" title="Удалить из очереди" aria-label="Удалить из очереди">${trashSvg}</button>
            </div>
          </div>`;
        }).join("")}</div>`;
    return `<div class="ta-queue-tray${state.queueCollapsed ? " is-collapsed" : ""}" id="ta-queue-tray" role="region" aria-label="Очередь сообщений">
      <div class="ta-queue-head">
        <button type="button" class="ta-queue-head-main" data-a="ta-queue-toggle" aria-expanded="${!state.queueCollapsed}">
          <span class="ta-queue-title">Очередь сообщений</span>
          <span class="ta-queue-count">${q.length}</span>
          <span class="ta-queue-sub">${esc(subTxt)}</span>
        </button>
        <button type="button" class="ta-queue-toggle" data-a="ta-queue-toggle" aria-expanded="${!state.queueCollapsed}" title="${state.queueCollapsed ? "Развернуть очередь" : "Свернуть очередь"}" aria-label="${state.queueCollapsed ? "Развернуть очередь" : "Свернуть очередь"}">${chevSvg}</button>
      </div>
      ${listHTML}
    </div>`;
  }
  function hasAnyStreamingTurn() {
    return activeTurnEntries().some((t) => Boolean(t && t.streamMsg)) || isLegacyManualStreamMsg(state.streamMsg);
  }
  function stopStreamTimer() {
    if (_streamTimerId && typeof clearInterval === "function") {
      clearInterval(_streamTimerId);
    }
    _streamTimerId = 0;
  }
  function startStreamTimer() {
    if (_streamTimerId) return;
    if (typeof setInterval !== "function") return;
    _streamTimerId = setInterval(() => {
      if (!hasAnyStreamingTurn()) {
        stopStreamTimer();
        return;
      }
      if (typeof document === "undefined" || typeof document.getElementById !== "function") return;
      const curStream = getActiveStreamMsg();
      if (!curStream) return;
      const el = document.getElementById("ta-stream-elapsed");
      if (el) {
        el.textContent = formatElapsedDuration(Date.now() - (Number(curStream.startedAt) || Date.now()));
      }
    }, 1000);
  }
  function cancelPendingStreamPaint() {
    if (!hasAnyStreamingTurn()) stopStreamTimer();
    if (_streamPaintTimer && typeof clearTimeout === "function") {
      clearTimeout(_streamPaintTimer);
    }
    _streamPaintTimer = 0;
    if (_streamPaintRaf && typeof cancelAnimationFrame === "function") {
      cancelAnimationFrame(_streamPaintRaf);
    }
    _streamPaintRaf = 0;
    _streamDirtyMeta = false;
    _streamDirtyAnswer = false;
    _streamPendingStick = false;
  }
  function flushStreamBubbleDom() {
    _streamPaintRaf = 0;
    _streamPaintTimer = 0;
    _streamLastPaintAt = Date.now();
    const stick = _streamPendingStick;
    const dirtyMeta = _streamDirtyMeta;
    const dirtyAnswer = _streamDirtyAnswer;
    _streamPendingStick = false;
    _streamDirtyMeta = false;
    _streamDirtyAnswer = false;
    if (typeof document === "undefined" || typeof document.getElementById !== "function") return;
    const bodyEl = document.getElementById("ta-stream-msg-body");
    const curStream = getActiveStreamMsg();
    if (!bodyEl || !curStream) return;
    const logEl = document.getElementById("ta-chat-log");
    const wasNearBottom = logEl
      ? ((Number(logEl.scrollHeight) || 0) - (Number(logEl.clientHeight) || 0) - (Number(logEl.scrollTop) || 0)) <= 96
      : false;
    const metaEl = typeof bodyEl.querySelector === "function" ? bodyEl.querySelector("#ta-stream-meta") : null;
    const ansEl = typeof bodyEl.querySelector === "function" ? bodyEl.querySelector("#ta-stream-answer") : null;
    if (metaEl && ansEl && typeof renderStreamMetaHTML === "function" && typeof renderStreamAnswerHTML === "function") {
      if (dirtyMeta || (!dirtyMeta && !dirtyAnswer)) {
        metaEl.innerHTML = renderStreamMetaHTML(curStream);
      }
      if (dirtyAnswer || (!dirtyMeta && !dirtyAnswer)) {
        const ansHTML = renderStreamAnswerHTML(curStream);
        ansEl.innerHTML = ansHTML;
        ansEl.hidden = !ansHTML;
      }
    } else {
      bodyEl.innerHTML = renderStreamBubbleInnerHTML(curStream);
    }
    if (logEl && (stick || wasNearBottom)) {
      logEl.scrollTop = Number(logEl.scrollHeight) || 0;
    }
    if (logEl) syncChatScrollUi(logEl);
  }
  function patchStreamBubbleDom(shouldStickBottom, immediate, part) {
    if (shouldStickBottom) _streamPendingStick = true;
    const p = part || "both";
    if (p === "meta" || p === "both") _streamDirtyMeta = true;
    if (p === "answer" || p === "both") _streamDirtyAnswer = true;
    if (typeof requestAnimationFrame !== "function") {
      flushStreamBubbleDom();
      return;
    }
    if (immediate) {
      if (_streamPaintTimer && typeof clearTimeout === "function") {
        clearTimeout(_streamPaintTimer);
        _streamPaintTimer = 0;
      }
      if (!_streamPaintRaf) {
        _streamPaintRaf = requestAnimationFrame(flushStreamBubbleDom);
      }
      return;
    }
    if (_streamPaintRaf || _streamPaintTimer) return;
    const elapsed = Date.now() - _streamLastPaintAt;
    const waitMs = STREAM_PAINT_INTERVAL_MS - elapsed;
    if (waitMs <= 0 || typeof setTimeout !== "function") {
      _streamPaintRaf = requestAnimationFrame(flushStreamBubbleDom);
    } else {
      _streamPaintTimer = setTimeout(() => {
        _streamPaintTimer = 0;
        if (!_streamPaintRaf) {
          _streamPaintRaf = requestAnimationFrame(flushStreamBubbleDom);
        }
      }, waitMs);
    }
  }

  async function streamSessionMessage(url, payload, callbacks, signal) {
    if (typeof fetch !== "function") return null;
    const fetchOpts = {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
        "X-Teacher-Agent-Scope": activeScope()
      },
      body: JSON.stringify(payload || {})
    };
    if (signal) fetchOpts.signal = signal;
    const resp = await fetch(url, fetchOpts);
    if (!resp.ok) {
      const data = await resp.json().catch(() => ({}));
      const detail = data && data.detail;
      const msg = (detail && typeof detail === "object" ? detail.message : detail) || data.error || ("HTTP " + resp.status);
      const err = new Error(msg);
      err.status = resp.status;
      err.detail = detail;
      throw err;
    }
    const ct = (resp.headers && typeof resp.headers.get === "function") ? String(resp.headers.get("content-type") || "") : "";
    if (!resp.body || typeof resp.body.getReader !== "function" || ct.includes("application/json")) {
      return await resp.json().catch(() => ({}));
    }
    const reader = resp.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buf = "";
    let donePayload = null;
    const handleFrame = (frame) => {
      const lines = frame.split(/\r?\n/);
      let evtName = "message";
      const dataLines = [];
      for (let i = 0; i < lines.length; i += 1) {
        const line = lines[i];
        if (!line || line.startsWith(":")) continue;
        if (line.startsWith("event:")) {
          evtName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trimStart());
        }
      }
      if (!dataLines.length) return;
      let obj = null;
      try {
        obj = JSON.parse(dataLines.join("\n"));
      } catch (_err) {
        if (evtName === "error") {
          throw new Error(dataLines.join("\n") || "Ошибка потоковой генерации.");
        }
        return;
      }
      if (evtName === "status" && callbacks && typeof callbacks.onStatus === "function") {
        callbacks.onStatus(obj);
      } else if (evtName === "step" && callbacks && typeof callbacks.onStep === "function") {
        callbacks.onStep(obj);
      } else if (evtName === "checklist" && callbacks && typeof callbacks.onChecklist === "function") {
        callbacks.onChecklist(obj);
      } else if (evtName === "approval_request" && callbacks && typeof callbacks.onApprovalRequest === "function") {
        callbacks.onApprovalRequest(obj);
      } else if (evtName === "approval_resolved" && callbacks && typeof callbacks.onApprovalResolved === "function") {
        callbacks.onApprovalResolved(obj);
      } else if (evtName === "user_question" && callbacks && typeof callbacks.onUserQuestion === "function") {
        callbacks.onUserQuestion(obj);
      } else if (evtName === "user_question_resolved" && callbacks && typeof callbacks.onUserQuestionResolved === "function") {
        callbacks.onUserQuestionResolved(obj);
      } else if (evtName === "delta" && callbacks && typeof callbacks.onDelta === "function") {
        callbacks.onDelta(obj);
      } else if (evtName === "done") {
        donePayload = obj;
        if (callbacks && typeof callbacks.onDone === "function") callbacks.onDone(obj);
      } else if (evtName === "error") {
        throw new Error((obj && obj.error) || "Ошибка потоковой генерации.");
      }
    };
    try {
      while (true) {
        const step = await reader.read();
        if (step.done) break;
        buf += decoder.decode(step.value, { stream: true });
        let match;
        while ((match = /\r?\n\r?\n/.exec(buf)) !== null) {
          const frame = buf.slice(0, match.index);
          buf = buf.slice(match.index + match[0].length);
          if (frame.trim()) handleFrame(frame);
          if (donePayload !== null) break;
        }
        if (donePayload !== null) break;
      }
    } catch (err) {
      if (typeof reader.cancel === "function") Promise.resolve(reader.cancel()).catch(() => {});
      throw err;
    }
    if (donePayload !== null) {
      if (typeof reader.cancel === "function") Promise.resolve(reader.cancel()).catch(() => {});
    } else {
      buf += decoder.decode();
      if (buf.trim()) handleFrame(buf);
    }
    return donePayload;
  }

  async function sendChat(text, extra) {
    const fromQueue = Boolean(extra && extra.fromQueue);
    const clean = String(text || "").trim();
    const pendingList = fromQueue
      ? (Array.isArray(extra.attachments) ? extra.attachments.slice() : [])
      : (state.pendingFiles.length ? state.pendingFiles.slice() : (state.pendingFile ? [state.pendingFile] : []));
    if (!clean && !pendingList.length) return;
    const readyWaiters = pendingList.map((a) => a && a._readyPromise).filter(Boolean);
    if (readyWaiters.length) {
      await Promise.all(readyWaiters.map((p) => p.catch(() => null)));
    }
    const imgFilesEarly = pendingList.filter((a) => a && a.kind === "image");
    const docFilesEarly = pendingList.filter((a) => a && a.kind !== "image" && !a.extractError);
    if (!clean && !imgFilesEarly.length && !docFilesEarly.length && pendingList.some((a) => a && a.extractError)) {
      const firstErr = pendingList.find((a) => a && a.extractError);
      notify(`${firstErr.name}: ${firstErr.extractError}`);
      renderApp();
      return;
    }
    const hasExplicitTarget = Boolean(extra && extra._targetMode);
    const turnMode = (extra && extra._targetMode)
      ? (extra._targetMode === "work" ? "work" : "chat")
      : activeSessionMode();
    const isWork = turnMode === "work";
    const explicitSid = (extra && extra._targetSessionId !== undefined && extra._targetSessionId !== null)
      ? String(extra._targetSessionId).trim()
      : "";
    const curModeSid = isWork ? state.activeWorkSessionId : state.activeChatSessionId;
    const sid = hasExplicitTarget
      ? (explicitSid || "new")
      : (curModeSid || "new");

    if (isSessionBusy(turnMode, sid === "new" ? "" : sid) && !fromQueue) {
      enqueueChatMessage(clean, pendingList, extra);
      return;
    }
    const useForceLocal = Boolean((extra && extra.forceLocal) || state.forceLocal);
    const cfgNow = (state.data && state.data.config) || {};
    const modelsAvailNow = typeof getAvailableModels === "function" ? getAvailableModels() : AI_MODELS;
    if (cfgNow.modelsCatalogManaged === true && !modelsAvailNow.length && !useForceLocal) {
      notify("Сейчас нет активных моделей. Попробуйте позже.");
      renderApp();
      return;
    }
    const shown = clean || (pendingList[0].kind === "image"
      ? `Фото: ${pendingList.map((a) => a.name).join(", ")}`
      : (docFilesEarly.length === 1 && /\.sql$/i.test(String(docFilesEarly[0].name || ""))
        ? `Проверь работу ${docFilesEarly[0].name}`
        : (docFilesEarly.length > 1
          ? `Проанализируй документы: ${docFilesEarly.map((a) => a.name).join(", ")}`
          : `Проанализируй документ ${(docFilesEarly[0] || pendingList[0]).name}`)));
    const viewingTurnTarget = (
      activeSessionMode() === turnMode &&
      (sid === "new" ? !curModeSid : curModeSid === sid)
    );
    const turnUserMsg = !(extra && extra.skipUserBubble)
      ? {
          role: "user",
          content: shown,
          createdAt: new Date().toISOString(),
          attachments: pendingList.map((a) => ({ name: a.name, kind: a.kind, dataUrl: a.dataUrl || "" }))
        }
      : null;
    if (viewingTurnTarget) {
      const targetMessages = isWork ? state.workMessages : state.chatMessages;
      state.messages = targetMessages;
      if (sid === "new") {
        if (isWork) state.workNewBlank = false;
        else state.chatNewBlank = false;
      }
      if (turnUserMsg) targetMessages.push(turnUserMsg);
      state.pendingChatScroll = "bottom";
      if (!fromQueue) {
        state.pendingFiles = [];
        state.pendingFile = null;
        state.chatInput = "";
        state.activeMentionHint = "";
        state.dismissedMentionHint = "";
        if (isWork) state.workDraftInput = "";
        else state.chatDraftInput = "";
      }
    }
    const md = activeModelDisplay();
    const modelLabel = `${md.name}${md.sub ? " · " + md.sub : ""}`;
    let textFile = null;
    if (docFilesEarly.length === 1) {
      textFile = docFilesEarly[0];
    } else if (docFilesEarly.length > 1) {
      const combinedText = docFilesEarly
        .map((f) => `=== Документ: ${f.name} ===\n${String(f.text || "").trim()}`)
        .join("\n\n")
        .slice(0, 190000);
      textFile = {
        name: docFilesEarly.map((f) => f.name).join(", ").slice(0, 250),
        kind: "file",
        text: combinedText,
        extracted: true,
        rawFile: null
      };
    } else if (extra && extra.useLastAttachment && state.lastSentAttachment) {
      textFile = { name: state.lastSentAttachment.name, kind: "file", text: state.lastSentAttachment.text };
    }
    if (textFile && textFile.text) {
      state.lastSentAttachment = { name: textFile.name || "document.txt", text: textFile.text };
    } else if (!(extra && extra.skipUserBubble)) {
      state.lastSentAttachment = null;
    }
    const imgFiles = pendingList.filter((a) => a.kind === "image");
    const attachmentImages = imgFiles
      .filter((x) => x && x.dataUrl && String(x.dataUrl).indexOf("data:image/") === 0)
      .map((x) => ({
        name: x.name,
        dataUrl: x.dataUrl,
        mimeType: x.mimeType || ""
      }));
    state.modelMenuOpen = false;
    state.modelSubmenu = "";
    state.modelSlideDir = "";
    state.effortFlyoutModelId = "";
    state.effortFlyoutPinned = false;
    clearEffortFlyoutTimers();
    state.mentionMenuOpen = false;
    state.mentionQuery = "";
    state.mentionIdx = 0;
    state.permMenuOpen = false;
    state.sessionMenuOpen = false;
    state.mobileComposerExpanded = false;
    closeWorkPopovers();

    const detCmd = detectAutoCommand(clean, pendingList.length > 0);
    const isLiveHttp = typeof fetch === "function";
    const useFrontendShortcut = Boolean(detCmd.command) && (!detCmd.auto || !isLiveHttp);
    if (useFrontendShortcut && detCmd.command === "@расписание") {
      const schedOut = buildScheduleReply(clean);
      const aMsg = {
        role: "assistant",
        content: schedOut.content,
        modelLabel,
        triggeredCommand: "@расписание",
        triggeredAuto: !!detCmd.auto,
        scheduleCard: schedOut.scheduleCard,
        createdAt: new Date().toISOString()
      };
      if (viewingTurnTarget) {
        (isWork ? state.workMessages : state.chatMessages).push(aMsg);
        renderApp();
      }
      persistLocalSessionEntry(isWork, shown, aMsg, modelLabel, pendingList);
      return;
    }
    if (useFrontendShortcut && detCmd.command === "@поиск") {
      const ragQuery = detCmd.cleanQuery || String(clean || "").replace(/(?:^|\s)@поиск(?=$|[\s.,!?:;])/ig, "").trim();
      if (!ragQuery || !isLiveHttp) {
        const searchOut = buildSearchReply(clean);
        const aMsg = {
          role: "assistant",
          content: searchOut.content,
          modelLabel,
          triggeredCommand: "@поиск",
          triggeredAuto: !!detCmd.auto,
          searchCard: searchOut.searchCard || null,
          courseProposal: searchOut.courseProposal || null,
          createdAt: new Date().toISOString()
        };
        if (viewingTurnTarget) {
          (isWork ? state.workMessages : state.chatMessages).push(aMsg);
          renderApp();
        }
        persistLocalSessionEntry(isWork, shown, aMsg, modelLabel, pendingList);
        return;
      }
      const turnsMap = ensureActiveTurns();
      const sTurnKey = `${turnMode}:${sid}`;
      if (sid === "new" && turnsMap[sTurnKey]) {
        const prevT = turnsMap[sTurnKey];
        const orphanKey = `${turnMode}:pending-${prevT.turnId}`;
        prevT.key = orphanKey;
        turnsMap[orphanKey] = prevT;
      }
      const sTurn = { turnId: ++_turnSeq, key: sTurnKey, mode: turnMode, sessionId: sid, streamMsg: null, abortCtrl: null, abortReason: "", pendingForceQueueItem: null, pendingTitle: shown.slice(0, 60) || "Новый чат", userMsg: turnUserMsg, startedAt: Date.now() };
      turnsMap[sTurnKey] = sTurn;
      syncLegacyBusyMirror();
      renderApp();
      let searchErr = false;
      try {
        const ragRes = await apiCall("/api/teacher-agent/rag-search", {
          method: "POST",
          body: JSON.stringify({ query: ragQuery, limit: 8, scope: "department", includeProposal: true })
        });
        const aMsg = (ragRes && ragRes.ok)
          ? {
              role: "assistant",
              content: ragRes.summary || `Результаты поиска по запросу «${ragQuery}»:`,
              modelLabel,
              triggeredCommand: "@поиск",
              triggeredAuto: !!detCmd.auto,
              searchCard: {
                query: ragRes.query || ragQuery,
                engine: ragRes.engine || "lexical",
                embeddingsModel: ragRes.embeddingsModel || "",
                corpusCount: Number(ragRes.corpusCount || 0),
                searchScopeLabel: ragRes.searchScopeLabel || "Свои курсы и кафедра",
                requirements: Array.isArray(ragRes.requirements) ? ragRes.requirements : [],
                results: Array.isArray(ragRes.results) ? ragRes.results : []
              },
              courseProposal: ragRes.proposal || null,
              createdAt: new Date().toISOString()
            }
          : (() => {
              const fb = buildSearchReply(clean);
              return { role: "assistant", content: fb.content, modelLabel, triggeredCommand: "@поиск", triggeredAuto: !!detCmd.auto, searchCard: fb.searchCard || null, courseProposal: fb.courseProposal || null, createdAt: new Date().toISOString() };
            })();
        if (isViewingTurn(sTurn)) (isWork ? state.workMessages : state.chatMessages).push(aMsg);
        else if (sid !== "new") markSessionUnread(sid);
        await persistLocalSessionEntry(isWork, shown, aMsg, modelLabel, pendingList);
      } catch (err) {
        searchErr = true;
        const fb = buildSearchReply(clean);
        const aMsg = { role: "assistant", content: fb.content, modelLabel, triggeredCommand: "@поиск", triggeredAuto: !!detCmd.auto, searchCard: fb.searchCard || null, courseProposal: fb.courseProposal || null, createdAt: new Date().toISOString() };
        if (isViewingTurn(sTurn)) (isWork ? state.workMessages : state.chatMessages).push(aMsg);
        persistLocalSessionEntry(isWork, shown, aMsg, modelLabel, pendingList);
      } finally {
        if (ensureActiveTurns()[sTurn.key] === sTurn) delete ensureActiveTurns()[sTurn.key];
        syncLegacyBusyMirror();
        renderApp();
        drainSessionQueueIfReady(turnMode, sid === "new" ? "" : sid, {
          allowAutoDrain: !searchErr
        });
      }
      return;
    }
    if (useFrontendShortcut && detCmd.command === "@задание") {
      const taskQuery = detCmd.cleanQuery || clean;
      if (!isLiveHttp) {
        const locTask = buildTaskProposalLocal(clean);
        const aMsg = {
          role: "assistant",
          content: locTask.content,
          modelLabel,
          triggeredCommand: "@задание",
          triggeredAuto: !!detCmd.auto,
          requirementsCard: locTask.requirements || [],
          courseProposal: locTask.proposal,
          createdAt: new Date().toISOString()
        };
        if (viewingTurnTarget) {
          (isWork ? state.workMessages : state.chatMessages).push(aMsg);
          renderApp();
        }
        return;
      }
      const turnsMap = ensureActiveTurns();
      const tTurnKey = `${turnMode}:${sid}`;
      if (sid === "new" && turnsMap[tTurnKey]) {
        const prevT = turnsMap[tTurnKey];
        const orphanKey = `${turnMode}:pending-${prevT.turnId}`;
        prevT.key = orphanKey;
        turnsMap[orphanKey] = prevT;
      }
      const tTurn = { turnId: ++_turnSeq, key: tTurnKey, mode: turnMode, sessionId: sid, streamMsg: null, abortCtrl: null, abortReason: "", pendingForceQueueItem: null, pendingTitle: shown.slice(0, 60) || "Новый чат", userMsg: turnUserMsg, startedAt: Date.now() };
      turnsMap[tTurnKey] = tTurn;
      syncLegacyBusyMirror();
      renderApp();
      let taskErr = false;
      try {
        const tpRes = await apiCall("/api/teacher-agent/task-proposal", {
          method: "POST",
          body: JSON.stringify({ query: taskQuery })
        });
        const aMsg = (tpRes && tpRes.ok && tpRes.proposal)
          ? {
              role: "assistant",
              content: tpRes.summary || "Подготовил практику. Выберите, создать новый курс или дополнить существующий:",
              modelLabel,
              triggeredCommand: "@задание",
              triggeredAuto: !!detCmd.auto,
              requirementsCard: Array.isArray(tpRes.requirements) ? tpRes.requirements : [],
              courseProposal: tpRes.proposal,
              createdAt: new Date().toISOString()
            }
          : (() => {
              const fb = buildTaskProposalLocal(clean);
              return { role: "assistant", content: fb.content, modelLabel, triggeredCommand: "@задание", triggeredAuto: !!detCmd.auto, requirementsCard: fb.requirements || [], courseProposal: fb.proposal, createdAt: new Date().toISOString() };
            })();
        if (isViewingTurn(tTurn)) (isWork ? state.workMessages : state.chatMessages).push(aMsg);
        else if (sid !== "new") markSessionUnread(sid);
        await persistLocalSessionEntry(isWork, shown, aMsg, modelLabel, pendingList);
      } catch (err) {
        taskErr = true;
        const fb = buildTaskProposalLocal(clean);
        const aMsg = { role: "assistant", content: fb.content, modelLabel, triggeredCommand: "@задание", triggeredAuto: !!detCmd.auto, requirementsCard: fb.requirements || [], courseProposal: fb.proposal, createdAt: new Date().toISOString() };
        if (isViewingTurn(tTurn)) (isWork ? state.workMessages : state.chatMessages).push(aMsg);
        persistLocalSessionEntry(isWork, shown, aMsg, modelLabel, pendingList);
      } finally {
        if (ensureActiveTurns()[tTurn.key] === tTurn) delete ensureActiveTurns()[tTurn.key];
        syncLegacyBusyMirror();
        if (isViewingTurn(tTurn)) state.pendingChatScroll = "bottom";
        renderApp();
        drainSessionQueueIfReady(turnMode, sid === "new" ? "" : sid, {
          allowAutoDrain: !taskErr
        });
      }
      return;
    }

    if (sid !== "new") clearSessionUnread(sid);
    let resolvedSid = sid;
    const safeAttMeta = pendingList.map((a) => ({ name: a.name, kind: a.kind }));
    const modelsCat = typeof getAvailableModels === "function" ? getAvailableModels() : AI_MODELS;
    const curModelObj = modelsCat.find((m) => m && m.id === state.selectedModel) || null;
    const wireEffort = curModelObj && curModelObj.hasThinking ? effortToWire(getModelEffort(curModelObj)) : "";
    const useLegacyWorkUpload = Boolean(
      isWork &&
      textFile &&
      textFile.rawFile &&
      !textFile.extracted &&
      !textFile.text &&
      !attachmentImages.length &&
      typeof FormData !== "undefined"
    );
    const canStreamTurn = Boolean(
      !useLegacyWorkUpload &&
      typeof fetch === "function" &&
      typeof TextDecoder !== "undefined" &&
      typeof ReadableStream !== "undefined"
    );

    const turnStream = canStreamTurn
      ? {
          _turnOwned: true,
          mode: turnMode,
          sessionId: sid,
          pendingTitle: String(shown || "").trim().slice(0, 60) || "Новый чат",
          modelLabel: useForceLocal ? "Локально" : modelLabel,
          statusLabel: "Думаю…",
          startedAt: Date.now(),
          steps: [],
          checklist: [],
          approvals: [],
          questions: [],
          content: ""
        }
      : null;
    if (canStreamTurn) {
      state.traceOpenMap = state.traceOpenMap || {};
      state.traceOpenMap.stream = true;
    }
    const abortCtrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    const turnsMap = ensureActiveTurns();
    const initialTurnKey = `${turnMode}:${sid}`;
    if (sid === "new" && turnsMap[initialTurnKey]) {
      const prevNewTurn = turnsMap[initialTurnKey];
      const orphanKey = `${turnMode}:pending-${prevNewTurn.turnId}`;
      prevNewTurn.key = orphanKey;
      turnsMap[orphanKey] = prevNewTurn;
    }
    const turn = {
      turnId: ++_turnSeq,
      key: initialTurnKey,
      mode: turnMode,
      sessionId: sid,
      streamMsg: turnStream,
      abortCtrl,
      abortReason: "",
      pendingForceQueueItem: null,
      pendingTitle: String(shown || "").trim().slice(0, 60) || "Новый чат",
      userMsg: turnUserMsg,
      startedAt: Date.now()
    };
    turnsMap[initialTurnKey] = turn;
    syncLegacyBusyMirror();
    if (canStreamTurn) startStreamTimer();
    if (viewingTurnTarget) state.pendingChatScroll = "bottom";
    renderApp();

    let turnAborted = false;
    let turnHadError = false;
    try {
      let res;
      const syncStreamSessId = (ev) => {
        if (ev && ev.sessionId && turn.sessionId === "new") {
          const nextSid = String(ev.sessionId);
          const wasViewingNew = isViewingTurn(turn);
          resolvedSid = nextSid;
          migrateSessionQueue(turnMode, nextSid);
          const mapNow = ensureActiveTurns();
          if (mapNow[turn.key] === turn) delete mapNow[turn.key];
          turn.key = `${turnMode}:${nextSid}`;
          turn.sessionId = nextSid;
          mapNow[turn.key] = turn;
          if (turnStream) turnStream.sessionId = nextSid;
          const stubTitle = (turnStream && turnStream.pendingTitle) || turn.pendingTitle || "Новый чат";
          let insertedStub = false;
          if (isWork) {
            if (wasViewingNew) {
              state.activeWorkSessionId = nextSid;
              state.workNewBlank = false;
            }
            const ws = Array.isArray(state.data.workSessions) ? state.data.workSessions : (state.data.workSessions = []);
            if (!ws.some((x) => x && x.id === nextSid)) {
              ws.unshift({
                id: nextSid,
                title: stubTitle,
                messageCount: 1,
                lastMessagePreview: "",
                updatedAt: new Date().toISOString(),
                projectId: state.activeProjectId || null
              });
              insertedStub = true;
            }
          } else {
            if (wasViewingNew) {
              state.activeChatSessionId = nextSid;
              state.chatNewBlank = false;
            }
            const cs = Array.isArray(state.data.chatSessions) ? state.data.chatSessions : (state.data.chatSessions = []);
            if (!cs.some((x) => x && x.id === nextSid)) {
              cs.unshift({
                id: nextSid,
                title: stubTitle,
                messageCount: 1,
                lastMessagePreview: "",
                updatedAt: new Date().toISOString()
              });
              insertedStub = true;
            }
          }
          syncLegacyBusyMirror();
          if (insertedStub && isTeacherAgentMounted()) renderApp();
        }
      };
      const onStreamStatus = (ev) => {
        if (!turnStream) return;
        if (ev && ev.label) turnStream.statusLabel = String(ev.label);
        syncStreamSessId(ev);
        if (isViewingTurn(turn)) patchStreamBubbleDom(false, true, "meta");
      };
      const onStreamStep = (ev) => {
        if (!turnStream) return;
        syncStreamSessId(ev);
        const st = ev && ev.step && typeof ev.step === "object" ? ev.step : null;
        if (!st) return;
        const steps = Array.isArray(turnStream.steps) ? turnStream.steps : (turnStream.steps = []);
        const stId = String(st.id || `s-${steps.length + 1}`);
        const idx = steps.findIndex((x) => x && x.id === stId);
        if (idx >= 0) steps[idx] = st;
        else if (steps.length < 24) steps.push(st);
        if (st.label && st.status === "running") {
          turnStream.statusLabel = String(st.label);
        }
        if (Array.isArray(st.diff) && st.diff.length) {
          state.traceDiffOpenMap = state.traceDiffOpenMap || {};
          const dk = `stream:${stId}`;
          if (!(dk in state.traceDiffOpenMap)) state.traceDiffOpenMap[dk] = true;
        }
        if (isViewingTurn(turn)) patchStreamBubbleDom(false, true, "meta");
      };
      const onStreamChecklist = (ev) => {
        if (!turnStream) return;
        syncStreamSessId(ev);
        if (ev && Array.isArray(ev.items)) {
          turnStream.checklist = ev.items.slice(0, 12);
          if (isViewingTurn(turn)) patchStreamBubbleDom(false, true, "meta");
        }
      };
      const onStreamApprovalRequest = (ev) => {
        if (!turnStream) return;
        syncStreamSessId(ev);
        const ap = ev && ev.approval && typeof ev.approval === "object" ? ev.approval : null;
        if (!ap || !ap.approvalId) return;
        const list = Array.isArray(turnStream.approvals) ? turnStream.approvals : (turnStream.approvals = []);
        const idx = list.findIndex((x) => x && x.approvalId === ap.approvalId);
        if (idx >= 0) list[idx] = ap;
        else list.push(ap);
        turnStream.statusLabel = "Жду подтверждения команды…";
        if (isViewingTurn(turn)) patchStreamBubbleDom(false, true, "meta");
      };
      const onStreamApprovalResolved = (ev) => {
        if (!turnStream) return;
        syncStreamSessId(ev);
        const ap = ev && ev.approval && typeof ev.approval === "object" ? ev.approval : null;
        if (!ap || !ap.approvalId) return;
        if (state.approvalBusyIds) delete state.approvalBusyIds[ap.approvalId];
        const list = Array.isArray(turnStream.approvals) ? turnStream.approvals : (turnStream.approvals = []);
        const idx = list.findIndex((x) => x && x.approvalId === ap.approvalId);
        if (idx >= 0) list[idx] = ap;
        else list.push(ap);
        if (isViewingTurn(turn)) patchStreamBubbleDom(false, true, "meta");
      };
      const onStreamUserQuestion = (ev) => {
        if (!turnStream) return;
        syncStreamSessId(ev);
        const qb = ev && ev.question && typeof ev.question === "object" ? ev.question : null;
        if (!qb || !qb.questionId) return;
        const list = Array.isArray(turnStream.questions) ? turnStream.questions : (turnStream.questions = []);
        const idx = list.findIndex((x) => x && x.questionId === qb.questionId);
        if (idx >= 0) list[idx] = qb;
        else list.push(qb);
        turnStream.statusLabel = "Жду ответа преподавателя…";
        if (isViewingTurn(turn)) patchStreamBubbleDom(false, true, "meta");
      };
      const onStreamUserQuestionResolved = (ev) => {
        if (!turnStream) return;
        syncStreamSessId(ev);
        const qb = ev && ev.question && typeof ev.question === "object" ? ev.question : null;
        if (!qb || !qb.questionId) return;
        if (state.questionBusyIds) delete state.questionBusyIds[qb.questionId];
        if (state.questionDrafts) delete state.questionDrafts[qb.questionId];
        const list = Array.isArray(turnStream.questions) ? turnStream.questions : (turnStream.questions = []);
        const idx = list.findIndex((x) => x && x.questionId === qb.questionId);
        if (idx >= 0) list[idx] = qb;
        else list.push(qb);
        if (isViewingTurn(turn)) patchStreamBubbleDom(false, true, "meta");
      };
      const onStreamDelta = (ev) => {
        if (!turnStream) return;
        const piece = ev && ev.text != null ? String(ev.text) : "";
        if (!piece) return;
        turnStream.content = String(turnStream.content || "") + piece;
        if (isViewingTurn(turn)) patchStreamBubbleDom(false, false, "answer");
      };
      if (isWork) {
        if (useLegacyWorkUpload) {
          const fd = new FormData();
          fd.append("message", shown);
          if (state.selectedCourse) fd.append("selected_course", state.selectedCourse);
          if (state.activeProjectId) fd.append("project_id", state.activeProjectId);
          if (state.activeDraftId) fd.append("active_draft_id", state.activeDraftId);
          fd.append("perm_mode", state.permMode);
          fd.append("model", state.selectedModel);
          fd.append("model_label", modelLabel);
          if (wireEffort) fd.append("reasoning_effort", wireEffort);
          fd.append("file", textFile.rawFile, textFile.name);
          res = await apiCall(`/api/teacher-agent/work-sessions/${encodeURIComponent(sid)}/upload`, { method: "POST", body: fd });
        } else {
          const msgForApi = textFile
            ? shown
            : (attachmentImages.length
              ? shown
              : (imgFiles.length ? `${shown}\n[Прикреплены фото: ${imgFiles.map((x) => x.name).join(", ")}]` : shown));
          const workBody = {
            message: msgForApi,
            model: state.selectedModel,
            modelLabel,
            reasoningEffort: wireEffort || null,
            permMode: state.permMode,
            workTools: state.workTools || { codeMode: true, subagent: true, subagentFork: true, agentTeam: true, workflow: true, skills: true, web: true, askUser: true, mcpResources: true },
            projectId: state.activeProjectId || null,
            activeDraftId: state.activeDraftId || null,
            selectedCourse: (extra && extra.selectedCourse) || state.selectedCourse || null,
            attachmentText: textFile ? (textFile.text || "") : null,
            attachmentFilename: textFile ? textFile.name : null,
            attachmentImages,
            forceLocal: useForceLocal,
            attachments: safeAttMeta
          };
          if (canStreamTurn) {
            res = await streamSessionMessage(
              `/api/teacher-agent/work-sessions/${encodeURIComponent(sid)}/messages/stream`,
              workBody,
              {
                onStatus: onStreamStatus,
                onStep: onStreamStep,
                onChecklist: onStreamChecklist,
                onApprovalRequest: onStreamApprovalRequest,
                onApprovalResolved: onStreamApprovalResolved,
                onUserQuestion: onStreamUserQuestion,
                onUserQuestionResolved: onStreamUserQuestionResolved,
                onDelta: onStreamDelta
              },
              abortCtrl ? abortCtrl.signal : undefined
            );
          } else {
            res = await apiCall(`/api/teacher-agent/work-sessions/${encodeURIComponent(sid)}/messages`, {
              method: "POST",
              body: JSON.stringify(workBody)
            });
          }
        }
      } else {
        const msgForApi = textFile
          ? shown
          : (attachmentImages.length
            ? shown
            : (imgFiles.length ? `${shown}\n[Прикреплены фото: ${imgFiles.map((x) => x.name).join(", ")}]` : shown));
        const chatBody = {
          message: msgForApi,
          model: state.selectedModel,
          modelLabel,
          reasoningEffort: wireEffort || null,
          workTools: state.workTools || { codeMode: true, mcpResources: true },
          selectedCourse: (extra && extra.selectedCourse) || state.selectedCourse || null,
          attachmentText: textFile ? (textFile.text || "") : null,
          attachmentFilename: textFile ? textFile.name : null,
          attachmentImages,
          forceLocal: useForceLocal,
          attachments: safeAttMeta
        };
        if (canStreamTurn) {
          res = await streamSessionMessage(
            `/api/teacher-agent/chat-sessions/${encodeURIComponent(sid)}/messages/stream`,
            chatBody,
            { onStatus: onStreamStatus, onStep: onStreamStep, onChecklist: onStreamChecklist, onDelta: onStreamDelta },
            abortCtrl ? abortCtrl.signal : undefined
          );
        } else {
          res = await apiCall(`/api/teacher-agent/chat-sessions/${encodeURIComponent(sid)}/messages`, {
            method: "POST",
            body: JSON.stringify(chatBody)
          });
        }
      }

      if (ensureActiveTurns()[turn.key] === turn) delete ensureActiveTurns()[turn.key];
      if (turnStream && state.streamMsg === turnStream) state.streamMsg = null;
      syncLegacyBusyMirror();
      cancelPendingStreamPaint();
      if (res && res.modelFallbackFrom && res.effectiveModel) {
        const effId = String(res.effectiveModel).trim();
        const fromId = String(res.modelFallbackFrom).trim();
        if (effId && effId !== state.selectedModel) {
          state.selectedModel = effId;
          if (typeof saveStoredModel === "function") saveStoredModel(effId);
        }
        const fromLbl = typeof formatModelLabel === "function" ? formatModelLabel(fromId) : fromId;
        const effLbl = typeof formatModelLabel === "function" ? formatModelLabel(effId) : effId;
        notify(`Модель «${fromLbl}» недоступна — ответ получен от ${effLbl}`);
      }
      const logElBeforeDone = (typeof document !== "undefined" && typeof document.getElementById === "function")
        ? document.getElementById("ta-chat-log")
        : null;
      const wasNearBottomDone = logElBeforeDone
        ? ((Number(logElBeforeDone.scrollHeight) || 0) - (Number(logElBeforeDone.clientHeight) || 0) - (Number(logElBeforeDone.scrollTop) || 0)) <= 96
        : true;

      const finishedSid = (res && res.session && res.session.id)
        ? String(res.session.id)
        : (resolvedSid && resolvedSid !== "new" ? String(resolvedSid) : "");
      if (res && res.session && res.session.id) {
        migrateSessionQueue(turnMode, res.session.id);
        if (isWork) {
          state.data.workSessions = [res.session].concat((state.data.workSessions || []).filter((s) => s.id !== res.session.id));
        } else {
          state.data.chatSessions = [res.session].concat((state.data.chatSessions || []).filter((s) => s.id !== res.session.id));
        }
      }
      const curModeIsSame = activeSessionMode() === turnMode;
      const curActiveSid = isWork ? state.activeWorkSessionId : state.activeChatSessionId;
      const curIsBlank = isWork ? Boolean(state.workNewBlank) : Boolean(state.chatNewBlank);
      const stillViewingThisSession = (
        curModeIsSame &&
        (
          (finishedSid && curActiveSid && curActiveSid === finishedSid) ||
          (sid === "new" && !curActiveSid && !curIsBlank && (turn.sessionId === "new" || (finishedSid && resolvedSid === finishedSid)))
        )
      );

      if (res && res.session && res.session.id && stillViewingThisSession) {
        if (isWork) {
          state.activeWorkSessionId = res.session.id;
          state.workNewBlank = false;
          state.activeWorkWorkspaceFiles = Array.isArray(res.session.workspaceFiles) ? res.session.workspaceFiles : [];
        } else {
          state.activeChatSessionId = res.session.id;
          state.chatNewBlank = false;
        }
      }
      if (finishedSid && res && Array.isArray(res.messages) && typeof TA.cacheSessionMessages === "function") {
        TA.cacheSessionMessages(turnMode, finishedSid, res.messages.map(mapServerMsgToUi));
      }
      if (stillViewingThisSession) {
        if (finishedSid) clearSessionUnread(finishedSid);
        if (res && Array.isArray(res.messages)) {
          const mapped = res.messages.map(mapServerMsgToUi);
          if (isWork) {
            state.workMessages = mapped;
            state.messages = state.workMessages;
          } else {
            state.chatMessages = mapped;
            state.messages = state.chatMessages;
          }
        } else {
          const liveTarget = isWork ? state.workMessages : state.chatMessages;
          const replyText = String((res && (res.reply || res.error)) || "Готово.");
          const isTimeout = /таймаут|timeout|GigaChat|ошибка запроса/i.test(replyText) && (!res || res.ok === false || /Повторите запрос/i.test(replyText));
          const hasDraft = Boolean(res && (res.draft || res.preview));
          liveTarget.push({
            role: "assistant",
            content: replyText,
            modelLabel: useForceLocal ? "Локально" : modelLabel,
            toolsCalled: (res && res.toolsCalled) || [],
            sources: (res && res.sources) || [],
            uiBlocks: (res && Array.isArray(res.uiBlocks)) ? res.uiBlocks : [],
            scheduleCard: (res && res.scheduleCard) || null,
            searchCard: (res && res.searchCard) || null,
            requirementsCard: (res && Array.isArray(res.requirementsCard)) ? res.requirementsCard : null,
            courseProposal: (res && res.courseProposal) || null,
            publishProposal: (res && res.publishProposal) || null,
            announcementProposal: (res && res.announcementProposal) || null,
            reviewCard: (res && res.reviewCard) || null,
            triggeredCommand: (res && res.triggeredCommand) || "",
            triggeredAuto: Boolean(res && res.triggeredAuto),
            toolRouter: (res && res.toolRouter) || "",
            routerDecision: (res && res.routerDecision) || null,
            courseChoices: (res && res.courseChoices) || [],
            presentation: (res && res.presentation) || null,
            pdfDocument: (res && res.pdfDocument) || null,
            generatedFiles: (res && Array.isArray(res.generatedFiles)) ? res.generatedFiles : [],
            hasDraft,
            traceId: res && res.traceId,
            origQuery: shown,
            canRetryLocal: isTimeout && !useForceLocal,
            readOnlyBlocked: Boolean(res && res.readOnlyBlocked),
            suggestedMode: (res && res.suggestedMode) || null,
            automationsChanged: Boolean(res && res.automationsChanged),
            activityTrace: (res && res.activityTrace) || null,
            createdAt: (res && res.createdAt) || new Date().toISOString()
          });
        }
        if (res && res.draft) {
          syncActiveDraftEdits(res.draft);
          state.rightTab = "draft";
        }
        if (res && res.preview) {
          state.activePreview = res.preview;
          state.rightTab = "draft";
        }
      } else if (finishedSid) {
        markSessionUnread(finishedSid);
      }
      if (res && (res.automationsChanged || (Array.isArray(res.messages) && res.messages.some((mm) => mm && mm.meta && mm.meta.automationsChanged)))) {
        if (typeof TA.refreshAutomations === "function") TA.refreshAutomations(true);
      }
      if (res && (res.pdfDocument || res.presentation || (Array.isArray(res.generatedFiles) && res.generatedFiles.length))) {
        state.filesLoaded = false;
        const addedCnt = (res.pdfDocument ? 1 : 0) + (res.presentation ? 1 : 0) + (Array.isArray(res.generatedFiles) ? res.generatedFiles.length : 0);
        if (state.data && typeof state.data === "object") {
          state.data.artifactsCount = Math.max(0, Number(state.data.artifactsCount || 0) + addedCnt);
        }
      }
      if (stillViewingThisSession && wasNearBottomDone) {
        state.pendingChatScroll = "bottom";
      }
      if (isTeacherAgentMounted()) renderApp();
      await refreshState({ ifMounted: true });
      if (stillViewingThisSession && state.voiceAutoSpeak) {
        const refreshedList = getActiveMessages();
        const lastMsg = refreshedList.length ? refreshedList[refreshedList.length - 1] : null;
        if (lastMsg && lastMsg.role === "assistant" && lastMsg.content) {
          const lastKey = String(lastMsg.id || lastMsg.traceId || `idx-${refreshedList.length - 1}`);
          speakTextWithSaluteSpeech(lastMsg.content, lastKey);
        }
      }
    } catch (err) {
      const aborted = Boolean((err && err.name === "AbortError") || turn.abortReason === "stop" || turn.abortReason === "send-now" || turn.abortReason === "reset");
      const viewingErr = isViewingTurn(turn);
      if (aborted) {
        turnAborted = true;
        const partial = turnStream && String(turnStream.content || "").trim();
        if (turn.abortReason === "stop" && partial && viewingErr) {
          (isWork ? state.workMessages : state.chatMessages).push({
            role: "assistant",
            content: partial + "\n\n_(Ответ остановлен)_",
            modelLabel: useForceLocal ? "Локально" : modelLabel,
            createdAt: new Date().toISOString()
          });
        }
      } else {
        turnHadError = true;
        const isSubRequired = Boolean(err && err.status === 402 && err.detail && typeof err.detail === "object" && err.detail.code === "subscription_required");
        const isQuotaExceeded = Boolean(err && err.status === 429 && err.detail && typeof err.detail === "object" && err.detail.code === "quota_exceeded");
        const isNoActiveModels = Boolean(err && err.status === 503 && err.detail && typeof err.detail === "object" && err.detail.code === "no_active_models");
        if (isSubRequired) {
          state.subHighlightPlan = err.detail.requiredPlan || "pro";
          state.subModalOpen = true;
          notify(err.message || "Выберите тариф подписки для этой модели.");
        } else if (isQuotaExceeded) {
          if (err.detail.quota && typeof err.detail.quota === "object") {
            state.usage = Object.assign({}, state.usage || {}, { quota: err.detail.quota });
            if (state.subscription && typeof state.subscription === "object") {
              state.subscription.quota = err.detail.quota;
            }
          }
          notify(err.message || "Лимит тарифа исчерпан.");
        } else if (isNoActiveModels) {
          notify(err.message || "Сейчас нет активных моделей.");
          if (typeof TA.refreshAvailableModels === "function") {
            TA.refreshAvailableModels(true).catch(() => null);
          }
        }
        if (viewingErr) {
          (isWork ? state.workMessages : state.chatMessages).push({
            role: "assistant",
            content: (err && (err.status === 402 || isQuotaExceeded || isNoActiveModels))
              ? (err.message || (isQuotaExceeded ? "Лимит тарифа исчерпан." : (isNoActiveModels ? "Сейчас нет активных моделей." : "Эта модель доступна по подписке.")))
              : ("Ошибка запроса: " + err.message),
            modelLabel,
            origQuery: shown,
            canRetryLocal: !useForceLocal && !isQuotaExceeded,
            createdAt: new Date().toISOString()
          });
          state.pendingChatScroll = "bottom";
        }
      }
    } finally {
      if (ensureActiveTurns()[turn.key] === turn) {
        delete ensureActiveTurns()[turn.key];
      }
      if (turnStream && state.streamMsg === turnStream) state.streamMsg = null;
      const abortReason = turn.abortReason;
      const forcedItem = turn.pendingForceQueueItem;
      turn.pendingForceQueueItem = null;
      syncLegacyBusyMirror();
      cancelPendingStreamPaint();
      if (isTeacherAgentMounted()) renderApp();
      const targetDrainSid = (resolvedSid && resolvedSid !== "new")
        ? resolvedSid
        : (turn.sessionId && turn.sessionId !== "new" ? turn.sessionId : "");
      if (abortReason !== "reset") {
        drainSessionQueueIfReady(turnMode, targetDrainSid, {
          forcedItem,
          allowAutoDrain: !turnAborted && !turnHadError && abortReason !== "stop"
        });
      }
    }
  }

  function closeWorkPopovers() {
    state.ctxEnvMenuOpen = false;
    state.ctxProjMenuOpen = false;
    state.ctxFilesMenuOpen = false;
    state.ctxProjSearch = "";
    state.openProjMenuId = "";
    state.openWorkMenuId = "";
  }

  function closeComposerPopovers(preserveFocus) {
    if (!state.modelMenuOpen && !state.permMenuOpen) return false;
    clearEffortFlyoutTimers();
    state.modelMenuOpen = false;
    state.modelSubmenu = "";
    state.modelSlideDir = "";
    state.modelJustOpened = false;
    state.effortFlyoutModelId = "";
    state.effortFlyoutPinned = false;
    state.permMenuOpen = false;
    state.permJustOpened = false;
    if (preserveFocus && typeof document !== "undefined" && typeof document.getElementById === "function") {
      const mp = document.getElementById("ta-model-popover");
      const pp = document.getElementById("ta-perm-popover");
      const canRmMp = !!(mp && typeof mp.remove === "function");
      const canRmPp = !!(pp && typeof pp.remove === "function");
      if (canRmMp || canRmPp) {
        if (canRmMp) mp.remove();
        if (canRmPp) pp.remove();
        if (typeof document.querySelectorAll === "function") {
          document.querySelectorAll('[data-a="ta-model-menu-toggle"], [data-a="ta-perm-menu-toggle"]').forEach((btn) => {
            if (btn.classList && typeof btn.classList.remove === "function") btn.classList.remove("is-open");
            if (typeof btn.setAttribute === "function") btn.setAttribute("aria-expanded", "false");
          });
        }
        return "dom";
      }
    }
    return "render";
  }

  function closeMenus(target) {
    if (
      !state.modelMenuOpen &&
      !state.permMenuOpen &&
      !state.mentionMenuOpen &&
      !state.sessionMenuOpen &&
      !state.sdoMenuOpen &&
      !state.sdoFormMenuOpen &&
      !state.groupPickerOpen &&
      !state.ctxEnvMenuOpen &&
      !state.ctxProjMenuOpen &&
      !state.ctxFilesMenuOpen &&
      !state.openProjMenuId &&
      !state.openWorkMenuId &&
      !state.projCourseMenuOpen &&
      !state.mobileComposerExpanded
    ) return false;
    const actEl = target && typeof target.closest === "function" ? target.closest("[data-a]") : null;
    const act = String((actEl && actEl.dataset && actEl.dataset.a) || (target && target.dataset && target.dataset.a) || "");
    const inside = (sel) => Boolean(target && typeof target.closest === "function" && target.closest(sel));
    const isInputClick = Boolean((target && target.id === "ta-chat-input") || inside("#ta-chat-input"));

    let changed = false;
    let onlyComposerClosedByDom = false;

    if (state.ctxEnvMenuOpen) {
      const keepEnv = inside("#ta-ctx-env-popover") || inside("#ta-ctx-env-btn") || ["ta-ctx-env-toggle", "ta-ctx-env-pick", "ta-proj-download-app"].includes(act);
      if (!keepEnv) {
        state.ctxEnvMenuOpen = false;
        changed = true;
      }
    }

    if (state.ctxProjMenuOpen) {
      const keepProjPop = inside("#ta-ctx-proj-popover") || inside("#ta-ctx-proj-btn") || ["ta-ctx-proj-toggle", "ta-ctx-pick-project", "ta-ctx-new-project", "ta-edit-project"].includes(act);
      if (!keepProjPop) {
        state.ctxProjMenuOpen = false;
        state.ctxProjSearch = "";
        changed = true;
      }
    }

    if (state.ctxFilesMenuOpen) {
      const keepFilesPop = inside("#ta-ctx-files-popover") || inside(".ta-ctx-files-anchor") || act === "ta-ctx-files-toggle";
      if (!keepFilesPop) {
        state.ctxFilesMenuOpen = false;
        changed = true;
      }
    }

    if (state.openProjMenuId) {
      const keepProjMenu = inside("#ta-proj-row-menu") || act === "ta-proj-menu-toggle";
      if (!keepProjMenu) {
        state.openProjMenuId = "";
        changed = true;
      }
    }

    if (state.projCourseMenuOpen) {
      const keepCourseMenu = inside("#ta-proj-course-wrap") || ["ta-proj-course-toggle", "ta-proj-course-pick"].includes(act);
      if (!keepCourseMenu) {
        state.projCourseMenuOpen = false;
        state.projCourseSearch = "";
        changed = true;
      }
    }

    if (state.openWorkMenuId) {
      const keepWorkMenu = inside("#ta-work-row-menu") || act === "ta-work-menu-toggle";
      if (!keepWorkMenu) {
        state.openWorkMenuId = "";
        changed = true;
      }
    }

    if (state.sessionMenuOpen) {
      const keepSession = inside("#ta-session-popover")
        || inside('[data-a="ta-session-menu-toggle"]')
        || ["ta-session-menu-toggle", "ta-select-session", "ta-delete-session"].includes(act);
      if (!keepSession) {
        state.sessionMenuOpen = false;
        changed = true;
      }
    }

    if (state.modelMenuOpen) {
      const keepModel = inside("#ta-model-popover")
        || inside('[data-a="ta-model-menu-toggle"]')
        || ["ta-model-menu-toggle", "ta-model-pick", "ta-model-effort-open", "ta-model-effort-close", "ta-thinking-pick", "ta-model-back", "ta-usage-toggle", "ta-check-usage", "ta-dismiss-limits-notice", "ta-dsh-compact"].includes(act);
      if (!keepModel) {
        if (isInputClick && !state.permMenuOpen && !state.mentionMenuOpen) {
          const res = closeComposerPopovers(true);
          if (res === "dom") onlyComposerClosedByDom = true;
          else if (res) changed = true;
        } else {
          clearEffortFlyoutTimers();
          state.modelMenuOpen = false;
          state.modelSubmenu = "";
          state.modelSlideDir = "";
          state.effortFlyoutModelId = "";
          state.effortFlyoutPinned = false;
          changed = true;
        }
      } else if (state.effortFlyoutModelId) {
        const keepFlyout = inside("#ta-thinking-popover")
          || inside(".ta-model-effort-trigger")
          || ["ta-model-effort-open", "ta-model-effort-close", "ta-thinking-pick"].includes(act);
        if (!keepFlyout) {
          closeEffortFlyout(true);
        }
      }
    }

    if (state.permMenuOpen) {
      const keepPerm = inside("#ta-perm-popover")
        || inside('[data-a="ta-perm-menu-toggle"]')
        || ["ta-perm-menu-toggle", "ta-perm-pick", "ta-work-tool-toggle"].includes(act);
      if (!keepPerm) {
        if (isInputClick && !changed && !state.mentionMenuOpen) {
          const res = closeComposerPopovers(true);
          if (res === "dom") onlyComposerClosedByDom = true;
          else if (res) changed = true;
        } else {
          state.permMenuOpen = false;
          changed = true;
        }
      }
    }

    if (state.mentionMenuOpen) {
      const keepMention = inside("#ta-mention-popover") || isInputClick || act === "ta-mention-pick";
      if (!keepMention) {
        state.mentionMenuOpen = false;
        state.mentionQuery = "";
        state.mentionIdx = 0;
        changed = true;
      }
    }

    if (state.sdoMenuOpen) {
      const keepSdo = inside("#cb-sdo-cat-popover")
        || inside('[data-a="ta-sdo-menu-toggle"]')
        || ["ta-sdo-menu-toggle", "ta-sdo-menu-enter", "ta-sdo-menu-back", "ta-sdo-select", "ta-sdo-course-pick"].includes(act);
      if (!keepSdo) {
        state.sdoMenuOpen = false;
        state.sdoMenuBrowsePath = "";
        state.sdoSlideDir = "";
        changed = true;
      }
    }

    if (state.sdoFormMenuOpen) {
      const keepSdoForm = inside("#cb-sdo-form-popover")
        || inside('[data-a="ta-sdo-form-menu-toggle"]')
        || ["ta-sdo-form-menu-toggle", "ta-sdo-form-menu-enter", "ta-sdo-form-menu-back", "ta-sdo-form-select"].includes(act);
      if (!keepSdoForm) {
        state.sdoFormMenuOpen = false;
        state.sdoFormBrowsePath = "";
        state.sdoFormSlideDir = "";
        changed = true;
      }
    }

    if (state.groupPickerOpen) {
      const keepGrp = inside(".cb-grp-combo")
        || ["ta-nc-group-toggle", "ta-ec-group-toggle", "ta-nc-group-add", "ta-ec-group-add", "ta-nc-group-menu-toggle", "ta-ec-group-menu-toggle", "ta-nc-group-select-all", "ta-ec-group-select-all", "ta-nc-group-clear-all", "ta-ec-group-clear-all"].includes(act);
      if (!keepGrp) {
        const pref = state.groupPickerOpen;
        state.groupPickerOpen = "";
        const isEditableTarget = Boolean(
          target && (
            target.tagName === "INPUT" ||
            target.tagName === "TEXTAREA" ||
            target.tagName === "SELECT" ||
            target.isContentEditable
          )
        );
        const menuEl = (isEditableTarget && typeof document !== "undefined" && typeof document.getElementById === "function")
          ? document.getElementById(`cb-${pref}-group-menu`)
          : null;
        if (menuEl) {
          menuEl.hidden = true;
          const comboEl = typeof document.querySelector === "function"
            ? document.querySelector(`.cb-grp-combo[data-cb-grp-combo="${pref}"]`)
            : null;
          if (comboEl && comboEl.classList && typeof comboEl.classList.remove === "function") {
            comboEl.classList.remove("is-open");
          }
          const inpEl = document.getElementById(`cb-${pref}-group-draft`);
          if (inpEl && typeof inpEl.setAttribute === "function") inpEl.setAttribute("aria-expanded", "false");
          const caretEl = comboEl && typeof comboEl.querySelector === "function"
            ? comboEl.querySelector(".cb-grp-caret")
            : null;
          if (caretEl && typeof caretEl.setAttribute === "function") caretEl.setAttribute("aria-expanded", "false");
          onlyComposerClosedByDom = true;
        } else {
          changed = true;
        }
      }
    }

    if (state.mobileComposerExpanded) {
      const keepComposer = inside(".ta-ag-composer")
        || inside(".ta-ag-composer-wrap")
        || inside("#ta-model-popover")
        || inside("#ta-perm-popover")
        || inside("#ta-mention-popover")
        || inside("#ta-thinking-popover")
        || ["ta-model-menu-toggle", "ta-model-pick", "ta-perm-menu-toggle", "ta-perm-pick", "ta-voice-toggle"].includes(act);
      const hasAnyContent = Boolean(
        String(state.chatInput || "").trim() ||
        state.pendingFiles.length ||
        state.pendingFile ||
        state.listening ||
        state.modelMenuOpen ||
        state.permMenuOpen ||
        state.mentionMenuOpen
      );
      if (!keepComposer && !hasAnyContent) {
        state.mobileComposerExpanded = false;
        if (typeof document !== "undefined" && typeof document.querySelector === "function") {
          const compEl = document.querySelector("#ta-workspace .ta-ag-composer");
          if (compEl && compEl.classList && typeof compEl.classList.remove === "function") {
            compEl.classList.remove("is-mobile-expanded");
          }
        }
        onlyComposerClosedByDom = true;
      }
    }

    if (onlyComposerClosedByDom && !changed) return false;
    return changed;
  }

  function onInput(val, id, ds) {
    const key = (ds && ds.taInput) || "";
    if (key === "chatInput" || id === "ta-chat-input") {
      state.chatInput = val;
      if (state.mainMode === "work") state.workDraftInput = val;
      else state.chatDraftInput = val;
      state.sessionMenuOpen = false;
      const popClosed = closeComposerPopovers(true);
      if (state.voiceInterim) syncVoiceMirrorDom();
      const hasC = Boolean(
        String(val || "").trim() ||
        String(state.voiceInterim || "").trim() ||
        state.pendingFiles.length ||
        state.pendingFile
      );
      if (hasC) state.mobileComposerExpanded = true;
      if (typeof document !== "undefined") {
        if (typeof document.querySelector === "function") {
          const compEl = document.querySelector("#ta-workspace .ta-ag-composer");
          if (compEl && compEl.classList) {
            if (typeof compEl.classList.toggle === "function") compEl.classList.toggle("has-content", hasC);
            else if (hasC && typeof compEl.classList.add === "function") compEl.classList.add("has-content");
            else if (!hasC && typeof compEl.classList.remove === "function") compEl.classList.remove("has-content");
            if (hasC && typeof compEl.classList.add === "function") compEl.classList.add("is-mobile-expanded");
          }
        }
        if (isSessionBusy() && typeof document.getElementById === "function") {
          const sb = document.getElementById("ta-send-btn");
          if (sb) {
            sb.disabled = !hasC;
            if (sb.classList) sb.classList.toggle("is-empty", !hasC);
          }
        }
      }
      const mentionChanged = syncMentionFromInput(val);
      const hintNeedsRender = syncMentionHintFromInput(val);
      if (mentionChanged || hintNeedsRender || popClosed === "render") renderApp();
      else syncChatInputHeight();
      return;
    }
    if (key === "draftTitle") { state.draftEdits.title = val; return; }
    if (key === "draftGroup") { state.draftEdits.groupName = val; return; }
    if (key === "draftDeadline") { state.draftEdits.deadline = val; return; }
    if (key === "draftContent") { state.draftEdits.contentMd = val; return; }
    if (key === "groupMsg") { state.groupMsgText = val; return; }
    if (key === "chatSearch") { state.chatSearch = val; renderApp(); return; }
    if (key === "renamingChatTitle") { state.renamingChatTitle = val; return; }
    if (key === "questionCustom") {
      const qid = String((ds && ds.qid) || "").trim();
      const itemId = String((ds && ds.itemId) || "").trim();
      if (!qid || !itemId) return;
      state.questionDrafts = state.questionDrafts || {};
      state.questionDrafts[qid] = state.questionDrafts[qid] || {};
      const cur = state.questionDrafts[qid][itemId] || { selected: [], custom: "" };
      cur.custom = String(val || "");
      state.questionDrafts[qid][itemId] = cur;
      return;
    }
    if (key === "projectSearch") { state.projectSearch = val; renderApp(); return; }
    if (key === "ctxProjSearch") {
      state.ctxProjSearch = val;
      const listEl = (typeof document !== "undefined" && typeof document.getElementById === "function")
        ? document.getElementById("ta-ctx-proj-list")
        : null;
      if (listEl) {
        listEl.innerHTML = renderCtxProjectRowsHTML();
        return;
      }
      renderApp();
      return;
    }
    if (key === "projTitle") { ensureProjectFormState().title = val; return; }
    if (key === "projGdriveUrl") {
      const pf = ensureProjectFormState("remote");
      pf.gdriveUrl = val;
      pf.remoteError = "";
      return;
    }
    if (key === "projGithubRepo") {
      const pf = ensureProjectFormState("remote");
      pf.githubRepo = val;
      pf.remoteError = "";
      return;
    }
    if (key === "projGithubBranch") {
      const pf = ensureProjectFormState("remote");
      pf.githubBranch = val;
      pf.remoteError = "";
      return;
    }
    if (key === "projGithubSubpath") {
      const pf = ensureProjectFormState("remote");
      pf.githubSubpath = val;
      pf.remoteError = "";
      return;
    }
    if (key === "projCourse") {
      ensureProjectFormState().courseId = val;
      renderApp();
      return;
    }
    if (key === "projCourseSearch") {
      state.projCourseSearch = val;
      const listEl = (typeof document !== "undefined" && typeof document.getElementById === "function")
        ? document.getElementById("ta-proj-course-list")
        : null;
      if (listEl) {
        const curCid = (state.projectForm && state.projectForm.courseId) || "";
        listEl.innerHTML = renderProjCourseMenuItemsHTML(state.data.courses || [], curCid, val);
        return;
      }
      renderApp();
      return;
    }
    if (key === "renamingWorkTitle") { state.renamingWorkTitle = val; return; }
    if (key && key.startsWith("prop")) {
      const mIdx = Number(ds && ds.msgIdx);
      const msg = Number.isInteger(mIdx) ? (getActiveMessages()[mIdx] || null) : null;
      const prop = msg && msg.courseProposal;
      const ui = ensureProposalUiState(prop);
      if (ui) {
        if (key === "propCourseSearch") {
          ui.courseSearch = val;
          const box = (typeof document !== "undefined" && typeof document.getElementById === "function")
            ? document.getElementById(`ta-prop-courses-${mIdx}`)
            : null;
          if (box) {
            box.innerHTML = renderProposalCoursesListHTML(prop, mIdx);
            return;
          }
          renderApp();
          return;
        }
        if (key === "propNewCourseTitle") { ui.newCourseTitle = val; return; }
        if (key === "propGroupName") { ui.groupName = val; return; }
        if (key === "propModuleTitle") { ui.moduleTitle = val; return; }
        if (key === "propTopicTitle") { ui.topicTitle = val; return; }
        if (key === "propStepTitle") { ui.stepTitle = val; return; }
      }
    }
    if (key && key.startsWith("pub")) {
      const mIdx = Number(ds && ds.msgIdx);
      const msg = Number.isInteger(mIdx) ? (getActiveMessages()[mIdx] || null) : null;
      const pp = msg && msg.publishProposal;
      const ui = ensurePublishProposalUiState(pp);
      if (ui && key === "pubDeadline") {
        ui.deadline = val;
        return;
      }
      if (ui && key === "pubContentMd") {
        ui.contentMd = val;
        return;
      }
      if (ui && key === "pubCourseSearch") {
        ui.courseSearch = val;
        const box = (typeof document !== "undefined" && typeof document.getElementById === "function")
          ? document.getElementById(`ta-pub-courses-${mIdx}`)
          : null;
        if (box) {
          box.innerHTML = renderPublishCoursesListHTML(pp, mIdx);
          return;
        }
        renderApp();
        return;
      }
    }
    if (key && key.startsWith("ann")) {
      const mIdx = Number(ds && ds.msgIdx);
      const msg = Number.isInteger(mIdx) ? (getActiveMessages()[mIdx] || null) : null;
      const ap = msg && msg.announcementProposal;
      const ui = ensureAnnouncementUiState(ap);
      if (ui) {
        if (key === "annTopic") ui.topic = val;
        else if (key === "annDate") ui.eventDate = val;
        else if (key === "annDeadline") ui.deadline = val;
        else if (key === "annBody") {
          ui.body = val;
          ui.bodyEditedManually = true;
          return;
        }
        if (!ui.bodyEditedManually) {
          ui.body = composeAnnouncementText(ap, ui);
          const bodyEl = (typeof document !== "undefined" && typeof document.getElementById === "function")
            ? document.getElementById(`ta-ann-body-${mIdx}`)
            : null;
          if (bodyEl && "value" in bodyEl) bodyEl.value = ui.body;
        }
        return;
      }
    }
    if (typeof TA.handleAutoInput === "function" && TA.handleAutoInput(key, val, id, ds)) return;
    if (typeof TA.handleResInput === "function" && TA.handleResInput(key, val, id, ds)) return;
    if (typeof TA.handleFilesInput === "function" && TA.handleFilesInput(key, val, id, ds)) return;
    if (typeof TA.handleMemoryInput === "function" && TA.handleMemoryInput(key, val, id, ds)) return;
    if (TA.handleCourseBuilderInput(key, val, id, ds)) return;
    if (key === "nlCourse") state.newLesson.courseId = val;
    else if (key === "nlGroup") state.newLesson.groupName = val;
    else if (key === "nlDate") state.newLesson.dateIso = val;
    else if (key === "nlStart") state.newLesson.startTime = val;
    else if (key === "nlEnd") state.newLesson.endTime = val;
    else if (key === "nlTopic") state.newLesson.topic = val;
    else if (key === "nlRoom") state.newLesson.room = val;
    else if (key === "rsDate") state.reschedForm.dateIso = val;
    else if (key === "rsStart") state.reschedForm.startTime = val;
    else if (key === "rsEnd") state.reschedForm.endTime = val;
    else if (key === "rsRoom") state.reschedForm.room = val;
    else if (key === "rsNote") state.reschedForm.note = val;
    else if (key === "cnNote") state.cancelForm.note = val;
  }

  function compressImageDataUrl(rawDataUrl) {
    const clean = String(rawDataUrl || "");
    if (
      !clean ||
      clean.indexOf("data:image/") !== 0 ||
      typeof Image === "undefined" ||
      typeof document === "undefined" ||
      typeof document.createElement !== "function"
    ) {
      return Promise.resolve(clean);
    }
    return new Promise((resolve) => {
      try {
        const img = new Image();
        img.onload = () => {
          try {
            const w = Number(img.naturalWidth || img.width || 0);
            const h = Number(img.naturalHeight || img.height || 0);
            if (!w || !h || (Math.max(w, h) <= 1536 && clean.length <= 450000)) {
              resolve(clean);
              return;
            }
            const scale = Math.min(1, 1536 / Math.max(w, h));
            const tw = Math.max(1, Math.round(w * scale));
            const th = Math.max(1, Math.round(h * scale));
            const canvas = document.createElement("canvas");
            if (!canvas || typeof canvas.getContext !== "function") {
              resolve(clean);
              return;
            }
            canvas.width = tw;
            canvas.height = th;
            const ctx = canvas.getContext("2d");
            if (!ctx) {
              resolve(clean);
              return;
            }
            ctx.fillStyle = "#ffffff";
            ctx.fillRect(0, 0, tw, th);
            ctx.drawImage(img, 0, 0, tw, th);
            const jpegUrl = canvas.toDataURL("image/jpeg", 0.84);
            resolve(jpegUrl && jpegUrl.length < clean.length ? jpegUrl : clean);
          } catch (e) {
            resolve(clean);
          }
        };
        img.onerror = () => resolve(clean);
        img.src = clean;
      } catch (e) {
        resolve(clean);
      }
    });
  }

  function isExtractableDocFile(fname) {
    return /\.(pdf|docx?|xlsx?|xlsm|pptx?|odt|ods|odp|rtf|epub|html?|xml|eml)$/i.test(String(fname || ""));
  }

  function isUnsupportedBinaryFile(fname) {
    return /\.(exe|dmg|pkg|msi|dll|so|dylib|bin|iso|zip|rar|7z|tar|gz|bz2|xz|mp4|mov|avi|mkv|webm|mp3|wav|ogg|flac|m4a)$/i.test(String(fname || ""));
  }

  async function extractDocumentOnServer(file) {
    if (typeof FormData === "undefined" || typeof fetch !== "function") {
      throw new Error("Загрузка документов недоступна в этой среде.");
    }
    const fd = new FormData();
    fd.append("file", file, String((file && file.name) || "document"));
    return apiCall("/api/teacher-agent/attachments/extract", { method: "POST", body: fd });
  }

  function onFilesChange(fileList) {
    const arr = Array.from(fileList || []).filter(Boolean);
    if (!arr.length) return;
    arr.slice(0, 6).forEach((file, idx) => {
      if (state.pendingFiles.length >= 6) return;
      const fname = String(file.name || "");
      const ftype = String(file.type || "");
      const isImg = ftype.indexOf("image/") === 0 || /\.(png|jpe?g|webp|gif|heic)$/i.test(fname);
      if (!isImg && isUnsupportedBinaryFile(fname)) {
        notify(`Формат файла «${fname}» пока не поддерживается для анализа.`);
        return;
      }
      const isDoc = !isImg && isExtractableDocFile(fname);
      const item = {
        id: `att-${Date.now()}-${idx}-${Math.random().toString(36).slice(2, 6)}`,
        name: fname || (isImg ? "photo.png" : "document.txt"),
        kind: isImg ? "image" : "file",
        mimeType: ftype,
        dataUrl: "",
        rawFile: file,
        text: "",
        extracting: isDoc,
        extracted: false,
        extractError: "",
        metaSummary: "",
        _readyPromise: null
      };
      state.pendingFiles.push(item);
      if (!isImg) state.pendingFile = item;
      if (isDoc) {
        item._readyPromise = extractDocumentOnServer(file).then((res) => {
          item.text = String((res && res.text) || "");
          item.extracted = true;
          item.extracting = false;
          item.extractError = "";
          item.metaSummary = String((res && res.summary) || "");
          renderApp();
          return item.text;
        }).catch((err) => {
          item.extracting = false;
          item.extracted = false;
          item.extractError = String((err && err.message) || "Не удалось прочитать файл");
          notify(`${item.name}: ${item.extractError}`);
          renderApp();
          return null;
        });
      } else if (typeof FileReader !== "undefined") {
        item._readyPromise = new Promise((resolve) => {
          try {
            const reader = new FileReader();
            reader.onload = () => {
              const rawRes = String(reader.result || "");
              if (isImg) {
                compressImageDataUrl(rawRes).then((finalUrl) => {
                  item.dataUrl = finalUrl || rawRes;
                  renderApp();
                  resolve(item.dataUrl);
                }, () => {
                  item.dataUrl = rawRes;
                  renderApp();
                  resolve(item.dataUrl);
                });
              } else {
                item.text = rawRes;
                renderApp();
                resolve(item.text);
              }
            };
            reader.onerror = () => resolve(null);
            if (isImg) reader.readAsDataURL(file);
            else reader.readAsText(file);
          } catch (e) {
            resolve(null);
          }
        });
      }
    });
    renderApp();
  }

  function onFileChange(file) {
    if (!file) return;
    onFilesChange([file]);
  }

  function onProjectFilesChange(fileList) {
    const arr = Array.from(fileList || []).filter(Boolean);
    if (!arr.length) return;
    const pf = ensureProjectFormState("remote");
    arr.slice(0, 15).forEach((file) => {
      if (pf.files.length >= 15) return;
      const cleanName = String(file.name || "notes.txt").replace(/.*[\\/]/, "").trim().slice(0, 120) || "notes.txt";
      if (isUnsupportedBinaryFile(cleanName)) {
        notify(`Формат файла «${cleanName}» пока не поддерживается для проекта.`);
        return;
      }
      if (pf.files.some((f) => f && f.name === cleanName)) return;
      const isDoc = isExtractableDocFile(cleanName);
      const item = { name: cleanName, size: Number(file.size || 0), content: "", existing: false, extracting: isDoc };
      pf.files.push(item);
      if (isDoc) {
        extractDocumentOnServer(file).then((res) => {
          item.content = String((res && res.text) || "").slice(0, 65536);
          item.size = item.content.length;
          item.extracting = false;
          renderApp();
        }).catch((err) => {
          const idxRemove = pf.files.indexOf(item);
          if (idxRemove >= 0) pf.files.splice(idxRemove, 1);
          notify(`${cleanName}: ${String((err && err.message) || "Не удалось извлечь текст")}`);
          renderApp();
        });
      } else if (typeof FileReader !== "undefined") {
        try {
          const reader = new FileReader();
          reader.onload = () => {
            item.content = String(reader.result || "").slice(0, 65536);
            item.size = item.content.length;
            renderApp();
          };
          reader.readAsText(file);
        } catch (e) { /* игнор */ }
      }
    });
    renderApp();
  }


  function onKeyDown(e) {
    if (!e) return false;
    if (state.resModalOpen && e.key === "Escape") {
      if (typeof e.preventDefault === "function") e.preventDefault();
      if (typeof TA.closeResModal === "function") TA.closeResModal();
      else {
        state.resModalOpen = false;
        renderApp();
      }
      return true;
    }
    if (state.autoModalOpen && e.key === "Escape") {
      if (typeof e.preventDefault === "function") e.preventDefault();
      if (typeof TA.closeAutoModal === "function") TA.closeAutoModal();
      else {
        state.autoModalOpen = false;
        renderApp();
      }
      return true;
    }
    if (state.docLightbox && handleDocLightboxKey(e)) return true;
    if (state.filesModalOpen && e.key === "Escape") {
      if (typeof e.preventDefault === "function") e.preventDefault();
      if (typeof TA.closeFilesModal === "function") TA.closeFilesModal();
      else {
        state.filesModalOpen = false;
        renderApp();
      }
      return true;
    }
    if (state.memoryModalOpen && e.key === "Escape") {
      if (typeof e.preventDefault === "function") e.preventDefault();
      if (typeof TA.closeMemoryModal === "function") TA.closeMemoryModal();
      else {
        state.memoryModalOpen = false;
        renderApp();
      }
      return true;
    }
    if (state.sourcePreview && e.key === "Escape") {
      if (typeof e.preventDefault === "function") e.preventDefault();
      state.sourcePreview = null;
      renderApp();
      return true;
    }
    if (state.subModalOpen && e.key === "Escape") {
      if (typeof e.preventDefault === "function") e.preventDefault();
      if (typeof TA.stopSubQrPoll === "function") TA.stopSubQrPoll();
      state.subQr = null;
      state.subModalOpen = false;
      state.subBusyPlanId = "";
      renderApp();
      return true;
    }
    if (e.ctrlKey && !e.metaKey && !e.altKey && (e.key === "m" || e.key === "M" || e.code === "KeyM")) {
      if (typeof e.preventDefault === "function") e.preventDefault();
      toggleVoiceFromShortcut();
      return true;
    }
    if (state.listening || state.voiceBusy) {
      if (e.key === "Escape") {
        if (typeof e.preventDefault === "function") e.preventDefault();
        stopVoiceRecording(true);
        return true;
      }
      if (state.listening && e.key === "Enter" && !e.shiftKey) {
        if (typeof e.preventDefault === "function") e.preventDefault();
        stopVoiceRecording(false, { sendAfter: true });
        return true;
      }
    }
    if (state.mentionMenuOpen) {
      const list = filteredMentions(state.mentionQuery);
      if (e.key === "Escape") {
        state.mentionMenuOpen = false;
        state.mentionQuery = "";
        state.mentionIdx = 0;
        if (typeof e.preventDefault === "function") e.preventDefault();
        renderApp();
        return true;
      }
      if (e.key === "ArrowDown" && list.length) {
        state.mentionIdx = (state.mentionIdx + 1) % list.length;
        if (typeof e.preventDefault === "function") e.preventDefault();
        renderApp();
        return true;
      }
      if (e.key === "ArrowUp" && list.length) {
        state.mentionIdx = (state.mentionIdx - 1 + list.length) % list.length;
        if (typeof e.preventDefault === "function") e.preventDefault();
        renderApp();
        return true;
      }
      if ((e.key === "Enter" || e.key === "Tab") && list.length) {
        const picked = list[state.mentionIdx] || list[0];
        if (typeof e.preventDefault === "function") e.preventDefault();
        applyMentionToken(picked.token);
        return true;
      }
      return false;
    }
    if (e.key === "Escape" && (state.modelMenuOpen || state.permMenuOpen || state.ctxEnvMenuOpen || state.ctxProjMenuOpen || state.ctxFilesMenuOpen || state.openProjMenuId || state.openWorkMenuId || state.projCourseMenuOpen)) {
      clearEffortFlyoutTimers();
      state.modelMenuOpen = false;
      state.modelSubmenu = "";
      state.modelSlideDir = "";
      state.effortFlyoutModelId = "";
      state.effortFlyoutPinned = false;
      state.permMenuOpen = false;
      state.ctxEnvMenuOpen = false;
      state.ctxProjMenuOpen = false;
      state.ctxFilesMenuOpen = false;
      state.openProjMenuId = "";
      state.openWorkMenuId = "";
      state.projCourseMenuOpen = false;
      state.projCourseSearch = "";
      if (typeof e.preventDefault === "function") e.preventDefault();
      renderApp();
      return true;
    }
    if (e.key === "Enter" && !e.shiftKey) {
      const hasContent = Boolean((state.chatInput || "").trim() || state.pendingFiles.length || state.pendingFile);
      if (!hasContent) return false;
      if (typeof e.preventDefault === "function") e.preventDefault();
      sendChat(state.chatInput);
      return true;
    }
    return false;
  }


  function abortGenerationForStop() {
      const turn = getTurnForSession();
      const curStream = (turn && turn.streamMsg) || getActiveStreamMsg();
      if (curStream && Array.isArray(curStream.approvals)) {
        curStream.approvals.forEach((ap) => {
          if (ap && ap.status === "pending" && ap.approvalId && typeof fetch === "function") {
            apiCall(`/api/teacher-agent/dsh-worker/approvals/${encodeURIComponent(ap.approvalId)}/resolve`, {
              method: "POST",
              body: JSON.stringify({ decision: "cancelled" })
            }).catch(() => {});
          }
        });
      }
      if (curStream && Array.isArray(curStream.questions)) {
        curStream.questions.forEach((qb) => {
          if (qb && qb.status === "pending" && qb.questionId && typeof fetch === "function") {
            apiCall(`/api/teacher-agent/dsh-worker/questions/${encodeURIComponent(qb.questionId)}/answer`, {
              method: "POST",
              body: JSON.stringify({ answers: [], cancelled: true })
            }).catch(() => {});
          }
        });
      }
      if (turn) {
        turn.abortReason = "stop";
        if (turn.abortCtrl && typeof turn.abortCtrl.abort === "function") {
          turn.abortCtrl.abort();
        } else {
          if (ensureActiveTurns()[turn.key] === turn) delete ensureActiveTurns()[turn.key];
          syncLegacyBusyMirror();
          cancelPendingStreamPaint();
          renderApp();
        }
        return;
      }
      if (state.busy || state.streamMsg) {
        state.streamMsg = null;
        state.busy = false;
        cancelPendingStreamPaint();
        renderApp();
      }
  }

  function sendQueuedItemNow(qid) {
    if (!qid) return;
    const mode = activeSessionMode();
    const sid = (mode === "work" ? state.activeWorkSessionId : state.activeChatSessionId) || "";
    const qArr = getSessionQueue(activeQueueKey(mode, sid), false);
    const idx = qArr.findIndex((it) => it && it.id === qid);
    if (idx < 0) return;
    const item = qArr.splice(idx, 1)[0];
    const turn = getTurnForSession(mode, sid);
    if (turn) {
      turn.pendingForceQueueItem = item;
      turn.abortReason = "send-now";
      if (turn.abortCtrl && typeof turn.abortCtrl.abort === "function") {
        turn.abortCtrl.abort();
      } else {
        if (ensureActiveTurns()[turn.key] === turn) delete ensureActiveTurns()[turn.key];
        turn.pendingForceQueueItem = null;
        turn.abortReason = "";
        syncLegacyBusyMirror();
        renderApp();
        dispatchQueuedItem(item, mode, sid);
      }
      return;
    }
    if (isSessionBusy(mode, sid)) {
      state.busy = false;
      state.streamMsg = null;
      renderApp();
    }
    dispatchQueuedItem(item, mode, sid);
  }

  function registerActions(ACTIONS) {
    if (typeof TA.registerAgentActions === "function") TA.registerAgentActions(ACTIONS);
    if (typeof TA.registerAutoActions === "function") TA.registerAutoActions(ACTIONS, null);
    if (typeof TA.registerResActions === "function") TA.registerResActions(ACTIONS);
    if (typeof TA.registerFilesActions === "function") TA.registerFilesActions(ACTIONS);
    if (typeof TA.registerMemoryActions === "function") TA.registerMemoryActions(ACTIONS);
    if (typeof TA.registerAdminStandActions === "function") TA.registerAdminStandActions(ACTIONS);
  }

  function registerForms(FORMS) {
    if (typeof TA.registerAgentForms === "function") TA.registerAgentForms(FORMS);
    if (typeof TA.registerCourseBuilderForms === "function") TA.registerCourseBuilderForms(FORMS);
    if (typeof TA.registerAutoActions === "function") TA.registerAutoActions(null, FORMS);
  }


  TA.renderAssistantMarkdownHTML = renderAssistantMarkdownHTML;
  TA.resolveRenderableUiBlocks = resolveRenderableUiBlocks;
  TA.formatRelativeMsgTime = formatRelativeMsgTime;
  TA.copyTextToClipboard = copyTextToClipboard;
  TA.formatScheduleCardText = formatScheduleCardText;
  TA.formatAssistantMsgExportText = formatAssistantMsgExportText;
  TA.activeModelDisplay = activeModelDisplay;
  TA.getModelThinkingLevels = getModelThinkingLevels;
  TA.getModelEffort = getModelEffort;
  TA.openEffortFlyout = openEffortFlyout;
  TA.closeEffortFlyout = closeEffortFlyout;
  TA.clearEffortFlyoutTimers = clearEffortFlyoutTimers;
  TA.positionEffortFlyout = positionEffortFlyout;
  TA.ensureModelFlyoutListeners = ensureModelFlyoutListeners;
  TA.fetchUsageSnapshot = fetchUsageSnapshot;
  TA.detectActiveMentionHint = detectActiveMentionHint;
  TA.applyMentionToken = applyMentionToken;
  TA.activeQueueKey = activeQueueKey;
  TA.ensureActiveTurns = ensureActiveTurns;
  TA.getTurnForSession = getTurnForSession;
  TA.isSessionBusy = isSessionBusy;
  TA.getActiveStreamMsg = getActiveStreamMsg;
  TA.syncLegacyBusyMirror = syncLegacyBusyMirror;
  TA.getSessionQueue = getSessionQueue;
  TA.dispatchQueuedItem = dispatchQueuedItem;
  TA.cancelPendingStreamPaint = cancelPendingStreamPaint;
  TA.patchStreamBubbleDom = patchStreamBubbleDom;
  TA.closeWorkPopovers = closeWorkPopovers;
  TA.sendChat = sendChat;
  TA.abortGenerationForStop = abortGenerationForStop;
  TA.sendQueuedItemNow = sendQueuedItemNow;
  TA.getLessonsForDay = getLessonsForDay;
  TA.onFilesChange = onFilesChange;
  TA.onProjectFilesChange = onProjectFilesChange;
  TA.onInput = onInput;
  TA.renderModelListItemsHTML = renderModelListItemsHTML;
  TA.syncChatScrollUi = syncChatScrollUi;
  TA.commitRailDrop = commitRailDrop;

  function ensureDrawerLoaded() {
    syncUserSession();
    ensureLoaded(false);
  }

  function onComposerFocus(el) {
    state.mobileComposerExpanded = true;
    try {
      const compEl = (el && typeof el.closest === "function" && el.closest(".ta-ag-composer"))
        || (typeof document !== "undefined" && typeof document.querySelector === "function"
          ? document.querySelector("#ta-workspace .ta-ag-composer")
          : null);
      if (compEl && compEl.classList && typeof compEl.classList.add === "function") {
        compEl.classList.add("is-mobile-expanded");
      }
    } catch (_e) { /* игнор */ }
  }

  function renderMobileDrawerSectionHTML(opts) {
    const o = opts || {};
    const query = String(o.searchQuery || "").trim().toLowerCase();
    const isWorkMode = activeSessionMode() === "work";
    const sortFn = typeof TA.sortPinnedFirst === "function"
      ? TA.sortPinnedFirst
      : (arr) => (Array.isArray(arr) ? arr.slice() : []);
    const busyInfo = typeof TA.getBusySessionsInfo === "function"
      ? TA.getBusySessionsInfo(isWorkMode ? "work" : "chat")
      : { ids: new Set(), ephemeral: [] };
    const unreadMap = (state.unreadSessions && typeof state.unreadSessions === "object") ? state.unreadSessions : {};
    const activeSid = isWorkMode ? state.activeWorkSessionId : state.activeChatSessionId;

    const renderSessionBtn = (s, modeKey) => {
      if (!s) return "";
      const isAct = s.id === activeSid;
      const isBusy = busyInfo.ids && typeof busyInfo.ids.has === "function" && busyInfo.ids.has(s.id);
      const isUnread = !isBusy && !isAct && Boolean(unreadMap[s.id]);
      return `<button type="button" class="mob-drawer-chat-item${isAct ? " is-active" : ""}" data-a="mob-drawer-open-chat" data-mode="${modeKey}" data-id="${esc(s.id)}">
        <span class="mob-drawer-chat-title">${esc(s.title || "Без названия")}</span>
        ${isBusy ? '<i class="mob-drawer-dot is-busy" aria-label="Отвечает"></i>' : (isUnread ? '<i class="mob-drawer-dot is-unread" aria-label="Новый ответ"></i>' : "")}
      </button>`;
    };

    if (state.loading && !(state.data.chatSessions || []).length && !(state.data.workSessions || []).length) {
      return `<div class="mob-drawer-empty">Загружаем чаты…</div>`;
    }

    if (isWorkMode) {
      const projects = sortFn(state.data.workProjects || []);
      const workSessions = sortFn(state.data.workSessions || []);
      const byProj = {};
      projects.forEach((p) => { if (p && p.id) byProj[p.id] = []; });
      const ungrouped = [];
      workSessions.forEach((s) => {
        if (!s) return;
        if (s.projectId && byProj[s.projectId]) byProj[s.projectId].push(s);
        else ungrouped.push(s);
      });
      const blocks = [];
      projects.forEach((p) => {
        const list = byProj[p.id] || [];
        const pMatch = !query || String(p.title || "").toLowerCase().indexOf(query) !== -1;
        const rows = pMatch
          ? list
          : list.filter((s) => `${s.title || ""} ${s.lastMessagePreview || ""}`.toLowerCase().indexOf(query) !== -1);
        if (!rows.length && query && !pMatch) return;
        blocks.push(`<div class="mob-drawer-sec-lbl">${esc(p.title || "Проект")}</div>`);
        if (rows.length) {
          blocks.push(`<div class="mob-drawer-chat-list">${rows.map((s) => renderSessionBtn(s, "work")).join("")}</div>`);
        }
      });
      const visUngrouped = query
        ? ungrouped.filter((s) => `${s.title || ""} ${s.lastMessagePreview || ""}`.toLowerCase().indexOf(query) !== -1)
        : ungrouped;
      if (visUngrouped.length) {
        blocks.push(`<div class="mob-drawer-sec-lbl">Чаты проектов</div>`);
        blocks.push(`<div class="mob-drawer-chat-list">${visUngrouped.map((s) => renderSessionBtn(s, "work")).join("")}</div>`);
      }
      if (!blocks.length) {
        return `<div class="mob-drawer-empty">${query ? "Проекты по запросу не найдены" : "Проектов пока нет"}</div>`;
      }
      return blocks.join("");
    }

    const sessions = sortFn(state.data.chatSessions || []);
    const filtered = query
      ? sessions.filter((s) => s && `${s.title || ""} ${s.lastMessagePreview || ""}`.toLowerCase().indexOf(query) !== -1)
      : sessions;
    const pinned = filtered.filter((s) => s && s.isPinned);
    const regular = filtered.filter((s) => s && !s.isPinned);

    if (!pinned.length && !regular.length) {
      return `<div class="mob-drawer-empty">${query ? "Чаты по запросу не найдены" : "Сохранённых чатов пока нет"}</div>`;
    }

    const parts = [];
    if (pinned.length) {
      parts.push(`<div class="mob-drawer-sec-lbl">Закреплённое</div>`);
      parts.push(`<div class="mob-drawer-chat-list">${pinned.map((s) => renderSessionBtn(s, "chat")).join("")}</div>`);
    }
    if (regular.length) {
      parts.push(`<div class="mob-drawer-sec-lbl">Чаты</div>`);
      parts.push(`<div class="mob-drawer-chat-list">${regular.map((s) => renderSessionBtn(s, "chat")).join("")}</div>`);
    }
    return parts.join("");
  }

  function renderDesktopSideSectionHTML() {
    ensureRailDragReorderListeners();
    const isWorkMode = activeSessionMode() === "work";
    const sessionsList = isWorkMode ? (state.data.workSessions || []) : (state.data.chatSessions || []);
    const activeSessId = isWorkMode ? state.activeWorkSessionId : state.activeChatSessionId;
    if (state.loading && !state.loaded && !sessionsList.length && !(state.data.workProjects || []).length) {
      return `<div class="side-ta-divider" aria-hidden="true"></div>
      <div class="side-ta-panel">
        <div class="ta-rail-body">
          <button type="button" class="ta-rail-new-btn" id="${isWorkMode ? "ta-new-work-btn" : "ta-new-chat-btn"}" data-a="ta-new-session">
            ${railSvgs.plus}
            <span>Новый чат</span>
          </button>
          <div class="ta-rail-empty">Загружаем чаты…</div>
        </div>
      </div>`;
    }
    const innerHTML = isWorkMode
      ? renderProjectsRailHTML(sessionsList, activeSessId, "", { unifiedSide: true })
      : renderChatsRailHTML(sessionsList, activeSessId, "", { unifiedSide: true });
    return `<div class="side-ta-divider" aria-hidden="true"></div>
      <div class="side-ta-panel">${innerHTML}</div>`;
  }

  function syncChatLayoutAfterRender(el) {
    if (typeof syncChatInputHeight === "function") syncChatInputHeight(el);
    syncChatScrollUi();
    if (typeof requestAnimationFrame === "function") {
      requestAnimationFrame(() => syncChatScrollUi());
    }
  }

  EGE.views = EGE.views || {};
  EGE.views.teacherAgent = {
    configure,
    ensureLoaded,
    ensureDrawerLoaded,
    renderMobileDrawerSectionHTML,
    renderDesktopSideSectionHTML,
    onComposerFocus,
    resetClientState,
    getLessonsForDay,
    displayGroupName,
    getGroupsCatalog,
    getGroupMsgDraft: () => state.groupMsgText,
    viewTeacherAgent,
    viewCourseBuilder: TA.viewCourseBuilder,
    renderCalendarWidgetHTML,
    formatScheduleCardText,
    formatAssistantMsgExportText,
    syncChatInputHeight: syncChatLayoutAfterRender,
    onInput,
    onKeyDown,
    onFileChange,
    onFilesChange,
    onProjectFilesChange,
    registerActions,
    registerForms,
    closeMenus,
    formatQuotaResetEta,
    formatSubExpiresDate,
    isSubExpiringSoon,
    checkSubscriptionExpiryNotice,
    _commitRailDrop: commitRailDrop,
    _state: state
  };
})();
