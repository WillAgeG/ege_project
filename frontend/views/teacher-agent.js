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
    lessonStatusLabel
  } = TA;

  let _voiceRecorder = null;
  let _voiceStream = null;
  let _voiceChunks = [];
  let _voiceTimer = null;
  let _voiceCancelled = false;
  let _voiceSpeechRec = null;
  let _voiceAudioCtx = null;
  let _voiceAnalyser = null;
  let _voiceVadTimer = null;
  let _voiceSilenceTimer = null;
  let _voiceLiveFinal = "";
  let _voiceLiveInterim = "";
  let _voiceHeardSpeech = false;
  let _voiceStartedAt = 0;
  let _voiceLastSpeechAt = 0;
  let _voiceSendAfterStop = false;
  let _ttsAudio = null;
  let _ttsUrl = "";
  let _ttsAudioCtx = null;
  let _ttsSource = null;
  let _copiedResetTimer = null;

  function defaultProjectFormState(sourceMode) {
    const mode = (sourceMode === "remote" || sourceMode === "computer") ? sourceMode : "courses";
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
    if (diffSec < 45) return "только что";
    const diffMin = Math.floor(diffSec / 60);
    if (diffMin < 60) return `${diffMin} мин назад`;
    const diffHr = Math.floor(diffMin / 60);
    if (diffHr < 24) return `${diffHr} ч назад`;
    const diffDays = Math.floor(diffHr / 24);
    return `${diffDays} дн. назад`;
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

  function formatAssistantMsgExportText(m) {
    if (!m || typeof m !== "object") return "";
    const scText = m.scheduleCard ? formatScheduleCardText(m.scheduleCard) : "";
    const hasSearch = Boolean(m.searchCard && Array.isArray(m.searchCard.results));
    const hideScheduleBody = Boolean(
      scText && !hasSearch && !m.courseProposal && !m.publishProposal && !m.announcementProposal && !m.hasDraft && !m.presentation && !m.readOnlyBlocked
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
    if (m.searchCard && Array.isArray(m.searchCard.requirements)) reqs.push(...m.searchCard.requirements);
    else if (Array.isArray(m.requirementsCard)) reqs.push(...m.requirementsCard);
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

  function buildVoiceMirrorInnerHTML(committedText, interimText) {
    const base = String(committedText || "");
    const inter = String(interimText || "").trim();
    if (!inter) return esc(base);
    const sep = base && !/\s$/.test(base) ? " " : "";
    return `${esc(base)}${sep}<span class="ta-voice-interim">${esc(inter)}</span>`;
  }

  function chatInputPlaceholder(hasInterim) {
    if (hasInterim) return "";
    return state.listening ? "Говорите…" : "Спросите что угодно, @ для команд";
  }

  const TA_CHAT_INPUT_MIN_H = 44;
  const TA_CHAT_INPUT_MAX_H = 240;

  function syncChatInputHeight(el) {
    const ta = el || (typeof document !== "undefined" && typeof document.getElementById === "function"
      ? document.getElementById("ta-chat-input")
      : null);
    if (!ta || !ta.style) return;
    const stage = (typeof document !== "undefined" && typeof document.getElementById === "function")
      ? document.getElementById("ta-voice-stage")
      : null;
    if (stage && stage.classList && stage.classList.contains("has-interim")) {
      ta.style.height = "";
      ta.style.overflowY = "hidden";
      return;
    }
    const maxH = (typeof window !== "undefined" && Number(window.innerHeight) > 0)
      ? Math.min(TA_CHAT_INPUT_MAX_H, Math.max(140, Math.floor(window.innerHeight * 0.34)))
      : TA_CHAT_INPUT_MAX_H;
    const prevScrollTop = Number(ta.scrollTop) || 0;
    ta.style.height = "0px";
    const rawH = Number(ta.scrollHeight) || 0;
    if (!rawH) {
      ta.style.height = "";
      ta.style.overflowY = "hidden";
      return;
    }
    const nextH = Math.max(TA_CHAT_INPUT_MIN_H, Math.min(rawH, maxH));
    ta.style.height = `${nextH}px`;
    ta.style.overflowY = rawH > maxH ? "auto" : "hidden";
    if (rawH > maxH && prevScrollTop > 0) ta.scrollTop = prevScrollTop;
  }

  function syncVoiceMirrorDom() {
    if (typeof document === "undefined" || typeof document.getElementById !== "function") {
      renderApp();
      return;
    }
    const stage = document.getElementById("ta-voice-stage");
    const mirror = document.getElementById("ta-voice-mirror");
    const ta = document.getElementById("ta-chat-input");
    const hasInterim = Boolean(String(state.voiceInterim || "").trim());
    if (stage && stage.classList) stage.classList.toggle("has-interim", hasInterim);
    if (ta) ta.placeholder = chatInputPlaceholder(hasInterim);
    if (mirror) {
      mirror.innerHTML = hasInterim ? buildVoiceMirrorInnerHTML(state.chatInput, state.voiceInterim) : "";
    } else {
      renderApp();
    }
    syncChatInputHeight(ta);
  }

  function encodeAudioBufferToWav(audioBuffer) {
    const srcRate = audioBuffer.sampleRate || 48000;
    const dstRate = 16000;
    const chCount = audioBuffer.numberOfChannels || 1;
    const srcLen = audioBuffer.length || 0;
    if (!srcLen) return null;
    const mono = new Float32Array(srcLen);
    for (let c = 0; c < chCount; c++) {
      const ch = audioBuffer.getChannelData(c);
      for (let i = 0; i < srcLen; i++) mono[i] += ch[i] / chCount;
    }
    const ratio = srcRate / dstRate;
    const dstLen = Math.max(1, Math.round(srcLen / ratio));
    const samples = new Int16Array(dstLen);
    for (let i = 0; i < dstLen; i++) {
      const idx = Math.min(srcLen - 1, Math.floor(i * ratio));
      const v = Math.max(-1, Math.min(1, mono[idx]));
      samples[i] = v < 0 ? Math.round(v * 0x8000) : Math.round(v * 0x7fff);
    }
    const buf = new ArrayBuffer(44 + dstLen * 2);
    const view = new DataView(buf);
    const writeStr = (off, str) => { for (let i = 0; i < str.length; i++) view.setUint8(off + i, str.charCodeAt(i)); };
    writeStr(0, "RIFF");
    view.setUint32(4, 36 + dstLen * 2, true);
    writeStr(8, "WAVE");
    writeStr(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, dstRate, true);
    view.setUint32(28, dstRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeStr(36, "data");
    view.setUint32(40, dstLen * 2, true);
    for (let i = 0; i < dstLen; i++) view.setInt16(44 + i * 2, samples[i], true);
    return new Blob([buf], { type: "audio/wav" });
  }

  async function blobToWavBlob(blob) {
    if (!blob || typeof AudioContext === "undefined") return { blob, name: "speech.webm" };
    let ctx = null;
    try {
      const arr = await blob.arrayBuffer();
      const AudioCtx = root.AudioContext || root.webkitAudioContext;
      if (!AudioCtx) return { blob, name: "speech.webm" };
      ctx = new AudioCtx();
      const decoded = await ctx.decodeAudioData(arr.slice(0));
      const wav = encodeAudioBufferToWav(decoded);
      if (wav) return { blob: wav, name: "speech.wav" };
    } catch (err) { /* fallback */ }
    finally {
      if (ctx && typeof ctx.close === "function") {
        try { await ctx.close(); } catch (err) {}
      }
    }
    return { blob, name: "speech.webm" };
  }

  function resetVoiceDraftBuffers() {
    state.voiceInterim = "";
    _voiceLiveFinal = "";
    _voiceLiveInterim = "";
    _voiceHeardSpeech = false;
    _voiceStartedAt = 0;
    _voiceLastSpeechAt = 0;
  }

  function commitVoiceText(rawText, sendAfter) {
    const txt = String(rawText || "").trim();
    resetVoiceDraftBuffers();
    if (txt) {
      const prev = String(state.chatInput || "");
      const sep = prev && !/\s$/.test(prev) ? " " : "";
      state.chatInput = prev ? (prev + sep + txt) : txt;
      if (state.mainMode === "work") state.workDraftInput = state.chatInput;
      else state.chatDraftInput = state.chatInput;
    }
    state.listening = false;
    state.voiceBusy = false;
    state.voiceSec = 0;
    if (sendAfter && String(state.chatInput || "").trim()) {
      sendChat(state.chatInput);
      return;
    }
    renderApp();
    if (txt && typeof setTimeout === "function") {
      setTimeout(() => {
        try {
          if (typeof document === "undefined" || !document.getElementById) return;
          const ta = document.getElementById("ta-chat-input");
          if (ta && !ta.disabled && typeof ta.focus === "function") {
            ta.focus({ preventScroll: true });
            if (typeof ta.setSelectionRange === "function") {
              const len = String(ta.value || "").length;
              ta.setSelectionRange(len, len);
            }
          }
        } catch (e) { /* игнор */ }
      }, 0);
    }
  }

  function cleanupVoiceCapture() {
    if (_voiceTimer) { clearInterval(_voiceTimer); _voiceTimer = null; }
    if (_voiceVadTimer) { clearInterval(_voiceVadTimer); _voiceVadTimer = null; }
    if (_voiceSilenceTimer) { clearTimeout(_voiceSilenceTimer); _voiceSilenceTimer = null; }
    if (_voiceSpeechRec) {
      const rec = _voiceSpeechRec;
      _voiceSpeechRec = null;
      try { rec.onresult = null; rec.onend = null; rec.onerror = null; } catch (e) {}
      try { if (typeof rec.abort === "function") rec.abort(); else if (typeof rec.stop === "function") rec.stop(); } catch (e) {}
    }
    _voiceAnalyser = null;
    if (_voiceAudioCtx) {
      const actx = _voiceAudioCtx;
      _voiceAudioCtx = null;
      try { if (typeof actx.close === "function") actx.close(); } catch (e) {}
    }
    if (typeof document !== "undefined" && typeof document.getElementById === "function") {
      const btn = document.getElementById("ta-voice-btn");
      if (btn && btn.style) btn.style.removeProperty("--ta-mic-lvl");
    }
    if (_voiceStream && typeof _voiceStream.getTracks === "function") {
      _voiceStream.getTracks().forEach((tr) => { try { tr.stop(); } catch (e) {} });
    }
    _voiceStream = null;
    _voiceRecorder = null;
    _voiceChunks = [];
  }

  function stopVoiceRecording(discard, opts) {
    _voiceCancelled = !!discard;
    const sendAfter = Boolean(!discard && opts && opts.sendAfter);
    _voiceSendAfterStop = sendAfter;
    if (_voiceTimer) { clearInterval(_voiceTimer); _voiceTimer = null; }
    if (_voiceVadTimer) { clearInterval(_voiceVadTimer); _voiceVadTimer = null; }
    if (_voiceSilenceTimer) { clearTimeout(_voiceSilenceTimer); _voiceSilenceTimer = null; }
    if (_voiceRecorder && _voiceRecorder.state && _voiceRecorder.state !== "inactive") {
      try { _voiceRecorder.stop(); return; } catch (e) {}
    }
    const liveFallback = String((_voiceLiveFinal + " " + _voiceLiveInterim) || state.voiceInterim || "").trim();
    cleanupVoiceCapture();
    _voiceSendAfterStop = false;
    if (discard) {
      resetVoiceDraftBuffers();
      state.listening = false;
      state.voiceBusy = false;
      state.voiceSec = 0;
      syncVoiceMirrorDom();
      renderApp();
      return;
    }
    commitVoiceText(liveFallback, sendAfter);
  }

  async function transcribeRecordedBlob(rawBlob, opts) {
    const o = opts || {};
    const liveFallback = String(o.liveFallback || "").trim();
    const sendAfter = Boolean(o.sendAfter);
    const hadSpeech = Boolean(o.hadSpeech || liveFallback || (rawBlob && rawBlob.size >= 1600));
    state.listening = false;
    if (!hadSpeech || !rawBlob || !rawBlob.size) {
      commitVoiceText(liveFallback, sendAfter);
      return;
    }
    state.voiceBusy = true;
    renderApp();
    try {
      const prepared = await blobToWavBlob(rawBlob);
      const fd = new FormData();
      const asrModel = (state.data && state.data.config && state.data.config.asrModel) || "GigaChat/GigaASR";
      fd.append("model", asrModel);
      fd.append("file", prepared.blob, prepared.name);
      const res = await fetch("/api/teacher-agent/audio/transcriptions", {
        method: "POST",
        credentials: "same-origin",
        body: fd
      });
      const data = res ? await res.json().catch(() => null) : null;
      const asrTxt = (res && res.ok && data && data.ok) ? String(data.text || "").trim() : "";
      const finalText = asrTxt || liveFallback;
      if (!finalText) {
        if (!res || !res.ok || !data || !data.ok) {
          if (o.hadSpeech) notify((data && (data.error || data.detail)) || "Не удалось распознать речь через GigaASR");
        }
        commitVoiceText("", sendAfter);
        return;
      }
      commitVoiceText(finalText, sendAfter);
    } catch (err) {
      if (liveFallback) {
        commitVoiceText(liveFallback, sendAfter);
      } else {
        if (o.hadSpeech) notify("Ошибка распознавания речи: " + (err && err.message ? err.message : "сеть"));
        commitVoiceText("", sendAfter);
      }
    }
  }

  function stopSaluteSpeech() {
    if (_ttsAudio) {
      const a = _ttsAudio;
      _ttsAudio = null;
      try { a.onended = null; a.onerror = null; } catch (e) {}
      try { a.pause(); a.currentTime = 0; } catch (e) {}
      try { if ("src" in a) a.src = ""; } catch (e) {}
    }
    if (_ttsSource) {
      const s = _ttsSource;
      _ttsSource = null;
      try { s.onended = null; s.stop(); } catch (e) {}
    }
    if (_ttsAudioCtx) {
      const ctx = _ttsAudioCtx;
      _ttsAudioCtx = null;
      try { if (typeof ctx.close === "function") ctx.close(); } catch (e) {}
    }
    if (_ttsUrl && typeof URL !== "undefined" && typeof URL.revokeObjectURL === "function") {
      const u = _ttsUrl;
      _ttsUrl = "";
      try { URL.revokeObjectURL(u); } catch (e) {}
    }
    if (state.voiceSpeakingKey) {
      state.voiceSpeakingKey = "";
      renderApp();
    }
  }

  async function speakTextWithSaluteSpeech(rawText, msgKey) {
    const cleanText = String(rawText || "").replace(/[`*_>#]+/g, " ").replace(/[·•]+/g, ", ").replace(/\s+/g, " ").trim().slice(0, 2500);
    if (!cleanText) return;
    if (state.voiceSpeakingKey && state.voiceSpeakingKey === msgKey) {
      stopSaluteSpeech();
      return;
    }
    stopSaluteSpeech();
    state.voiceSpeakingKey = msgKey;
    // Захватываем пользовательский жест для HTML5 Audio и WebAudio до асинхронного fetch
    const preAudio = typeof Audio !== "undefined" ? new Audio() : null;
    const AudioCtx = (typeof window !== "undefined" && (window.AudioContext || window.webkitAudioContext)) || (typeof globalThis !== "undefined" && (globalThis.AudioContext || globalThis.webkitAudioContext)) || null;
    let preCtx = null;
    if (AudioCtx) {
      try {
        preCtx = new AudioCtx();
        _ttsAudioCtx = preCtx;
        if (preCtx.state === "suspended" && typeof preCtx.resume === "function") {
          preCtx.resume().catch(() => {});
        }
      } catch (e) { preCtx = null; }
    }
    renderApp();
    try {
      const cfg = (state.data && state.data.config) || {};
      const res = await fetch("/api/teacher-agent/audio/speech", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          model: cfg.ttsModel || "GigaChat/SaluteSpeech",
          input: cleanText,
          voice: cfg.ttsVoice || "Bab-Freespeech",
          response_format: "wav"
        })
      });
      if (!res || !res.ok) {
        const errData = res ? await res.json().catch(() => null) : null;
        throw new Error((errData && (errData.detail || errData.error)) || `HTTP ${res ? res.status : 500}`);
      }
      let arrayBuf = null;
      let audioBlob = null;
      if (typeof res.arrayBuffer === "function") {
        arrayBuf = await res.arrayBuffer();
        const ctype = (res.headers && typeof res.headers.get === "function" && res.headers.get("content-type")) || "audio/wav";
        audioBlob = typeof Blob === "function" ? new Blob([arrayBuf], { type: ctype }) : null;
      } else if (typeof res.blob === "function") {
        audioBlob = await res.blob();
      }
      if (state.voiceSpeakingKey !== msgKey) {
        if (preCtx && _ttsAudioCtx === preCtx) {
          _ttsAudioCtx = null;
          try { preCtx.close(); } catch (e) {}
        }
        return;
      }
      if (!audioBlob || !audioBlob.size) {
        throw new Error("Пустой аудиоответ");
      }
      if (typeof URL === "undefined" || !preAudio) {
        if (preCtx && arrayBuf && typeof preCtx.decodeAudioData === "function") {
          const decoded = await preCtx.decodeAudioData(arrayBuf.slice(0));
          if (state.voiceSpeakingKey !== msgKey) return;
          const src = preCtx.createBufferSource();
          src.buffer = decoded;
          src.connect(preCtx.destination);
          _ttsSource = src;
          src.onended = () => { if (_ttsSource === src) stopSaluteSpeech(); };
          src.start(0);
          return;
        }
        state.voiceSpeakingKey = "";
        renderApp();
        return;
      }
      _ttsUrl = URL.createObjectURL(audioBlob);
      _ttsAudio = preAudio;
      const playWebAudioFallback = async () => {
        if (!preCtx || !arrayBuf || typeof preCtx.decodeAudioData !== "function") return false;
        if (preCtx.state === "suspended" && typeof preCtx.resume === "function") {
          await preCtx.resume().catch(() => {});
        }
        const decoded = await preCtx.decodeAudioData(arrayBuf.slice(0));
        if (state.voiceSpeakingKey !== msgKey) return true;
        if (_ttsAudio === preAudio) {
          preAudio.onended = null;
          preAudio.onerror = null;
          _ttsAudio = null;
        }
        const src = preCtx.createBufferSource();
        src.buffer = decoded;
        src.connect(preCtx.destination);
        _ttsSource = src;
        src.onended = () => { if (_ttsSource === src) stopSaluteSpeech(); };
        src.start(0);
        return true;
      };
      preAudio.onended = () => { if (_ttsAudio === preAudio) stopSaluteSpeech(); };
      preAudio.onerror = async () => {
        if (_ttsAudio !== preAudio) return;
        try {
          if (await playWebAudioFallback()) return;
        } catch (err) {}
        stopSaluteSpeech();
        notify("Не удалось воспроизвести аудио");
      };
      preAudio.src = _ttsUrl;
      try {
        await preAudio.play();
      } catch (playErr) {
        if (state.voiceSpeakingKey !== msgKey) return;
        const okFallback = await playWebAudioFallback().catch(() => false);
        if (!okFallback) throw playErr;
      }
    } catch (err) {
      stopSaluteSpeech();
      notify("SaluteSpeech: " + (err && err.message ? err.message : "ошибка синтеза речи"));
    }
  }

  function renderDraftTabHTML() {
    const drafts = state.data.drafts || [];
    const cur = currentDraft();
    const presList = state.data.presentations || [];
    const latestPres = presList[0] || null;
    const prev = state.activePreview;

    const presCard = latestPres
      ? `<div class="ta-card">
          <div class="ta-row-between">
            <b>Презентация PPTX: ${esc(latestPres.topic)} (${esc(latestPres.groupName)})</b>
            <span class="ta-pill is-accent">${esc(String((latestPres.slides || []).length || 5))} слайдов</span>
          </div>
          <div class="row" style="gap:8px;flex-wrap:wrap">
            <a class="btn sm" href="/api/teacher-agent/presentations/${esc(latestPres.id)}/download${scopeQuery()}" download>Скачать ${esc(latestPres.filename)}</a>
          </div>
        </div>`
      : "";

    if (!cur) {
      return `${presCard}<div class="ta-card">
        <b>Черновиков пока нет</b>
        <span class="small muted">Спросите ИИ слева, чтобы подготовить черновик задания по JOIN или презентацию.</span>
      </div>`;
    }

    const switcher = drafts.length > 1
      ? `<div class="row" style="gap:6px;flex-wrap:wrap">${drafts.map((d) => `<button type="button" class="chip-btn${d.id === cur.id ? " on" : ""}" data-a="ta-select-draft" data-id="${esc(d.id)}">${esc(d.title.slice(0, 34))} · v${d.version}</button>`).join("")}</div>`
      : "";

    const previewBox = prev && prev.draftId === cur.id
      ? `<div class="ta-card is-preview" id="ta-preview-box">
          <div class="ta-row-between">
            <b>Предпросмотр публикации (версия v${prev.version})</b>
            <span class="ta-pill is-warn">Ожидает подтверждения</span>
          </div>
          <div class="small"><b>Курс:</b> ${esc(prev.courseTitle)} · <b>Группа:</b> ${esc(prev.groupName)} · <b>Срок:</b> ${esc(prev.deadline || "без срока")}</div>
          <div class="small" style="white-space:pre-wrap">${esc(prev.contentMd)}</div>
          <div class="row" style="gap:8px;flex-wrap:wrap">
            <button type="button" class="btn confirm sm" data-a="ta-draft-publish" data-id="${esc(cur.id)}">Подтвердить и опубликовать</button>
            <button type="button" class="btn ghost sm" data-a="ta-draft-cancel" data-id="${esc(cur.id)}">Отмена</button>
          </div>
        </div>`
      : "";

    const planHTML = (cur.plan && cur.plan.length)
      ? `<div><b class="small">Этапы занятия (${cur.plan.reduce((s, x) => s + Number(x.minutes || 0), 0)} мин):</b>
          <ul class="ta-plan-list">${cur.plan.map((p) => `<li class="ta-step-item"><span>${esc(p.stage)} · ${esc(p.activity || "")}</span><span class="ta-pill ta-num">${esc(String(p.minutes))} мин</span></li>`).join("")}</ul>
        </div>`
      : "";

    return `${switcher}
      ${previewBox}
      <div class="ta-card">
        <div class="ta-row-between">
          <b>Черновик · ${esc(cur.kind)} · v${cur.version}</b>
          <span class="ta-pill">${esc(cur.status === "published" ? "Опубликован" : (cur.status === "previewed" ? "Предпросмотр" : "Черновик"))}</span>
        </div>
        <div class="ta-form-grid">
          <input class="ta-input" id="ta-draft-title" data-ta-input="draftTitle" value="${esc(state.draftEdits.title || "")}" placeholder="Заголовок">
          <div class="ta-two-cols">
            <input class="ta-input" id="ta-draft-group" data-ta-input="draftGroup" value="${esc(state.draftEdits.groupName || "")}" placeholder="Группа (ИС-21)">
            <input class="ta-input" id="ta-draft-deadline" data-ta-input="draftDeadline" value="${esc(state.draftEdits.deadline || "")}" placeholder="Срок сдачи (06.12.2026 18:00)">
          </div>
          <textarea class="ta-textarea" id="ta-draft-content" data-ta-input="draftContent" rows="8">${esc(state.draftEdits.contentMd || "")}</textarea>
        </div>
        ${planHTML}
        <div class="row" style="gap:8px;flex-wrap:wrap">
          <button type="button" class="btn soft sm" data-a="ta-draft-save" data-id="${esc(cur.id)}">Сохранить правки</button>
          <button type="button" class="btn sm" data-a="ta-draft-preview" data-id="${esc(cur.id)}">Предпросмотр публикации</button>
        </div>
      </div>
      ${presCard}`;
  }

  function renderScheduleTabHTML() {
    const lessons = state.data.schedule || [];
    const courses = state.data.courses || [];
    const nl = state.newLesson;
    const addForm = state.lessonFormOpen
      ? `<form class="ta-card ta-form-grid" data-f="ta-lesson-form">
          <b>Новое занятие в расписании</b>
          <div class="ta-two-cols">
            <select class="ta-select" data-ta-input="nlCourse">${courses.map((c) => `<option value="${esc(c.id)}"${c.id === nl.courseId ? " selected" : ""}>${esc(c.title)}</option>`).join("")}</select>
            <input class="ta-input" data-ta-input="nlGroup" value="${esc(nl.groupName)}" placeholder="Группа (ИС-21)">
          </div>
          <div class="ta-two-cols">
            <input class="ta-input" data-ta-input="nlDate" value="${esc(nl.dateIso)}" placeholder="YYYY-MM-DD">
            <input class="ta-input" data-ta-input="nlRoom" value="${esc(nl.room)}" placeholder="Аудитория">
          </div>
          <div class="ta-two-cols">
            <input class="ta-input" data-ta-input="nlStart" value="${esc(nl.startTime)}" placeholder="10:00">
            <input class="ta-input" data-ta-input="nlEnd" value="${esc(nl.endTime)}" placeholder="11:30">
          </div>
          <input class="ta-input" data-ta-input="nlTopic" value="${esc(nl.topic)}" placeholder="Тема занятия">
          <div class="row" style="gap:8px">
            <button type="submit" class="btn sm">Добавить пару</button>
            <button type="button" class="btn ghost sm" data-a="ta-lesson-form-toggle">Отмена</button>
          </div>
        </form>`
      : "";

    const listHTML = lessons.map((l) => {
      const isResched = state.rescheduleLessonId === l.id;
      const isCancel = state.cancelLessonId === l.id;
      const reschedBox = isResched
        ? `<form class="ta-form-grid" data-f="ta-reschedule-form" data-id="${esc(l.id)}">
            <div class="ta-two-cols">
              <fieldset class="stu-notch-field is-compact"><legend>Дата</legend><input class="stu-notch-input" data-ta-input="rsDate" value="${esc(state.reschedForm.dateIso)}" placeholder="YYYY-MM-DD"></fieldset>
              <fieldset class="stu-notch-field is-compact"><legend>Аудитория</legend><input class="stu-notch-input" data-ta-input="rsRoom" value="${esc(state.reschedForm.room || l.room)}" placeholder="Аудитория"></fieldset>
            </div>
            <div class="ta-two-cols">
              <fieldset class="stu-notch-field is-compact"><legend>Начало</legend><input class="stu-notch-input num" data-ta-input="rsStart" value="${esc(state.reschedForm.startTime)}" placeholder="12:00"></fieldset>
              <fieldset class="stu-notch-field is-compact"><legend>Конец</legend><input class="stu-notch-input num" data-ta-input="rsEnd" value="${esc(state.reschedForm.endTime)}" placeholder="13:30"></fieldset>
            </div>
            <fieldset class="stu-notch-field is-compact"><legend>Комментарий и черновик объявления</legend><input class="stu-notch-input" data-ta-input="rsNote" value="${esc(state.reschedForm.note)}" placeholder="Комментарий + черновик объявления"></fieldset>
            <div class="row" style="gap:6px"><button type="submit" class="btn sm">Сохранить перенос</button><button type="button" class="btn ghost sm" data-a="ta-lesson-reschedule-open" data-id="">Закрыть</button></div>
          </form>`
        : "";
      const cancelBox = isCancel
        ? `<form class="ta-form-grid" data-f="ta-cancel-form" data-id="${esc(l.id)}">
            <fieldset class="stu-notch-field is-compact"><legend>Причина отмены</legend><input class="stu-notch-input" data-ta-input="cnNote" value="${esc(state.cancelForm.note)}" placeholder="Причина отмены"></fieldset>
            <div class="row" style="gap:6px"><button type="submit" class="btn danger sm">Подтвердить отмену</button><button type="button" class="btn ghost sm" data-a="ta-lesson-cancel-open" data-id="">Назад</button></div>
          </form>`
        : "";
      return `<div class="ta-card${l.status === "cancelled" ? " is-cancelled" : ""}">
        <div class="ta-row-between">
          <b class="ta-num">${esc(l.dateIso)} · ${esc(l.startTime)}–${esc(l.endTime)} · ${esc(l.groupName)}</b>
          ${lessonStatusLabel(l.status)}
        </div>
        <div class="small">${esc(l.courseTitle)} · ${esc(l.kind)} «${esc(l.topic)}» · ${esc(l.room)}</div>
        ${l.statusNote ? `<div class="small muted">Примечание: ${esc(l.statusNote)}</div>` : ""}
        <div class="row" style="gap:6px;flex-wrap:wrap">
          <button type="button" class="btn soft sm" data-a="ta-open-lesson" data-id="${esc(l.id)}">Подготовить с ИИ</button>
          <button type="button" class="btn ghost sm" data-a="ta-lesson-reschedule-open" data-id="${esc(l.id)}">Перенести</button>
          ${l.status !== "cancelled" ? `<button type="button" class="btn ghost sm" data-a="ta-lesson-cancel-open" data-id="${esc(l.id)}">Отменить</button>` : ""}
        </div>
        ${reschedBox}${cancelBox}
      </div>`;
    }).join("");

    return `<div class="ta-row-between">
        <b class="small">Пары преподавателя (${lessons.length})</b>
        <div class="row" style="gap:6px">
          <a class="btn ghost sm" href="/api/teacher-agent/schedule.ics${scopeQuery()}" download="teacher-schedule.ics">Скачать .ics</a>
          <button type="button" class="btn sm" data-a="ta-lesson-form-toggle">+ Добавить пару</button>
        </div>
      </div>
      ${addForm}${listHTML}`;
  }

  function renderGroupChatTabHTML() {
    const groups = [];
    for (const c of (state.data.courses || [])) {
      for (const g of (c.groups || [])) {
        groups.push({ key: `${c.id}::${g}`, courseId: c.id, courseTitle: c.title, groupName: g });
      }
    }
    if (!groups.length) {
      return `<div class="ta-card">
        <b>У ваших курсов пока нет учебных групп</b>
        <span class="small muted">Создайте курс или стартовый шаблон во вкладке «Курсы и ДЗ», чтобы общаться со студентами группы.</span>
      </div>`;
    }
    const active = groups.find((x) => x.key === state.chatGroupKey) || groups[0];
    const msgs = (state.data.groupMessages || []).filter((m) => m.courseId === active.courseId && m.groupName === active.groupName);

    return `<div class="row" style="gap:6px;flex-wrap:wrap">
        ${groups.map((g) => `<button type="button" class="chip-btn${g.key === active.key ? " on" : ""}" data-a="ta-chat-group-select" data-key="${esc(g.key)}">${esc(g.groupName)} · ${esc(g.courseTitle)}</button>`).join("")}
      </div>
      <div class="ta-chat-log">
        ${msgs.map((m) => `<div class="ta-msg${m.senderRole === "teacher" ? " is-user" : ""}">
          <div class="ta-msg-role"><span>${esc(m.senderName)}</span>${m.publicationId ? `<span class="ta-pill is-ok">Публикация ${esc(m.publicationId)}</span>` : ""}</div>
          <div class="ta-msg-body">${esc(m.body)}</div>
        </div>`).join("") || `<div class="small muted">В чате группы пока нет сообщений.</div>`}
      </div>
      <form class="ta-form-grid" data-f="ta-group-msg-form" data-course="${esc(active.courseId)}" data-group="${esc(active.groupName)}">
        <textarea class="ta-textarea" data-ta-input="groupMsg" rows="2" placeholder="Написать студентам группы ${esc(active.groupName)}...">${esc(state.groupMsgText)}</textarea>
        <div class="row"><button type="submit" class="btn sm">Отправить в группу ${esc(active.groupName)}</button></div>
      </form>`;
  }

  function renderJournalTabHTML() {
    const pubs = state.data.publications || [];
    const traces = state.data.traces || [];
    const mats = state.data.materials || [];
    return `<div class="ta-card">
        <div class="ta-row-between"><b>Журнал публикаций</b><span class="ta-pill is-accent ta-num">${pubs.length}</span></div>
        ${pubs.length
          ? pubs.map((p) => `<div class="ta-step-item">
              <span><b>${esc(p.title)}</b> · ${esc(p.groupName)} · срок: ${esc(p.deadline || "нет")}</span>
              <span class="ta-pill is-ok">${esc(p.id)} (v${p.draftVersion})</span>
            </div>`).join("")
          : `<div class="small muted">Опубликованных записей пока 0. Публикация возможна только после подтверждения.</div>`}
      </div>
      <div class="ta-card">
        <b>Источники курса (${mats.length})</b>
        ${mats.map((m) => `<div class="ta-step-item">
          <span><b>${esc(m.docTitle)}</b> · ${esc(m.section)}${m.isConflictDoc ? ' <span class="ta-pill is-warn">Конфликт PDF</span>' : ""}${m.isInjectionDoc ? ' <span class="ta-pill is-bad">Инъекция в методичке</span>' : ""}</span>
          <span class="small muted">${esc(m.deliverableFormat || "—")}</span>
        </div>`).join("")}
      </div>
      <div class="ta-card">
        <div class="ta-row-between"><b>Трассировка вызовов (без текстов и ПДн)</b><span class="ta-pill ta-num">${traces.length}</span></div>
        ${traces.slice(0, 12).map((t) => `<div class="ta-step-item">
          <span><b>${esc(t.toolName)}</b> · trace: <code>${esc(t.traceId)}</code></span>
          <span class="ta-pill ta-num">${esc(t.status)} · ${esc(String(t.durationMs))} мс</span>
        </div>`).join("") || `<div class="small muted">Вызовов инструментов пока нет.</div>`}
      </div>`;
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
    const m = list.find((x) => x.id === state.selectedModel) || list[0];
    if (!m) return { name: "ИИ-ассистент", sub: "" };
    if (m.id === "gigachat3") return { name: "GigaChat 3", sub: "10B" };
    if (m.id === "deepseek-harness") return { name: "DeepSeek Harness", sub: "Sandbox" };
    if (m.id === "orchestrator") {
      return { name: "Orchestrator", sub: `Gemini 4 Neon ${getModelEffort(m) || state.thinkingEffort}` };
    }
    if (m.hasThinking) return { name: m.name, sub: getModelEffort(m) || state.thinkingEffort };
    return { name: m.name, sub: m.sub || "" };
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

  function buildScheduleReply(queryText) {
    const q = String(queryText || "");
    const onlyToday = /сегодня/i.test(q);
    const onlyTomorrow = /завтра/i.test(q);
    const onlyNextWeek = /следующ/i.test(q) && !/эт(?:а|ой|у)\b/i.test(q);
    const onlyUni = /(?:^|\s)пар/i.test(q) && !/репетитор/i.test(q);
    const onlyTutor = /репетитор/i.test(q) && !/(?:^|\s)пар/i.test(q);
    const tdata = EGE.tutorsData;
    const fallbackWd0 = [
      { dow: 1, wd: "пн", num: 23, month: "нояб.", shortLabel: "пн, 23 нояб.", iso: "2026-11-23" },
      { dow: 2, wd: "вт", num: 24, month: "нояб.", shortLabel: "вт, 24 нояб.", iso: "2026-11-24" },
      { dow: 3, wd: "ср", num: 25, month: "нояб.", shortLabel: "ср, 25 нояб.", iso: "2026-11-25" },
      { dow: 4, wd: "чт", num: 26, month: "нояб.", shortLabel: "чт, 26 нояб.", iso: "2026-11-26" },
      { dow: 5, wd: "пт", num: 27, month: "нояб.", shortLabel: "пт, 27 нояб.", iso: "2026-11-27" },
      { dow: 6, wd: "сб", num: 28, month: "нояб.", shortLabel: "сб, 28 нояб.", iso: "2026-11-28" },
      { dow: 0, wd: "вс", num: 29, month: "нояб.", shortLabel: "вс, 29 нояб.", iso: "2026-11-29" }
    ];
    const fallbackWd1 = [
      { dow: 1, wd: "пн", num: 30, month: "нояб.", shortLabel: "пн, 30 нояб.", iso: "2026-11-30" },
      { dow: 2, wd: "вт", num: 1, month: "дек.", shortLabel: "вт, 1 дек.", iso: "2026-12-01" },
      { dow: 3, wd: "ср", num: 2, month: "дек.", shortLabel: "ср, 2 дек.", iso: "2026-12-02" },
      { dow: 4, wd: "чт", num: 3, month: "дек.", shortLabel: "чт, 3 дек.", iso: "2026-12-03" },
      { dow: 5, wd: "пт", num: 4, month: "дек.", shortLabel: "пт, 4 дек.", iso: "2026-12-04" },
      { dow: 6, wd: "сб", num: 5, month: "дек.", shortLabel: "сб, 5 дек.", iso: "2026-12-05" },
      { dow: 0, wd: "вс", num: 6, month: "дек.", shortLabel: "вс, 6 дек.", iso: "2026-12-06" }
    ];
    const nowLocal = new Date();
    const fmtIso = (dt) => `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
    const todayIso = fmtIso(nowLocal);
    const tomorrowIso = fmtIso(new Date(nowLocal.getTime() + 86400000));

    const stCab = (EGE.views && EGE.views.tutorCabinet && typeof EGE.views.tutorCabinet.tState === "function")
      ? (EGE.views.tutorCabinet.tState() || {})
      : {};
    const timeOvMap = (stCab.uniTimeOverrides && typeof stCab.uniTimeOverrides === "object") ? stCab.uniTimeOverrides : {};
    const venueOvMap = (stCab.uniVenueOverrides && typeof stCab.uniVenueOverrides === "object") ? stCab.uniVenueOverrides : {};
    const cancelMap = (stCab.uniCancelledMap && typeof stCab.uniCancelledMap === "object") ? stCab.uniCancelledMap : {};
    const rawReqs = (EGE._tutorCab && typeof EGE._tutorCab.syncedRequests === "function")
      ? EGE._tutorCab.syncedRequests(stCab)
      : [];
    const tutorReqs = rawReqs.filter((r) => r && (r.status === "accepted" || r.status === "completed"));
    const dayDowFromLabel = (EGE._tutorCab && typeof EGE._tutorCab.dayDowFromLabel === "function")
      ? EGE._tutorCab.dayDowFromLabel
      : (() => "");

    function collectWeekSection(weekOff, label, filterIso) {
      let weekDays = (tdata && typeof tdata.buildWeekDays === "function")
        ? tdata.buildWeekDays(weekOff)
        : (weekOff === 1 ? fallbackWd1 : fallbackWd0);
      let rangeLabel = "";
      if (!filterIso && weekDays.length >= 2) {
        const firstD = weekDays[0];
        const lastD = weekDays[weekDays.length - 1];
        if (firstD.month && lastD.month && firstD.month === lastD.month) {
          rangeLabel = `${firstD.num}–${lastD.num} ${lastD.month}`;
        } else if (firstD.num != null && lastD.num != null) {
          rangeLabel = `${firstD.num} ${firstD.month || ""} – ${lastD.num} ${lastD.month || ""}`.trim();
        }
      }
      if (filterIso) weekDays = weekDays.filter((d) => d.iso === filterIso);

      let wUni = 0;
      let wTutor = 0;
      const days = [];
      for (const d of weekDays) {
        const items = [];
        if (!onlyTutor) {
          const uList = getLessonsForDay(d.iso, d.dow, weekOff) || [];
          for (const u of uList) {
            const cancelKey = `${u.id}::${d.iso || d.dow}`;
            if (u.status === "cancelled" || cancelMap[cancelKey]) continue;
            const slotKey = `${u.courseId || ""}::${u.groupName || ""}::${u.startTime || ""}`;
            const tOv = timeOvMap[u.id] || timeOvMap[slotKey];
            const vOv = venueOvMap[u.id] || venueOvMap[slotKey];
            const stTime = (tOv && tOv.startTime) || u.startTime || "09:00";
            const endTime = (tOv && tOv.endTime) || u.endTime || "10:30";
            const venue = vOv
              ? `${vOv.building || "КФЕН"}${vOv.room ? " · " + vOv.room : ""}`
              : String(u.room || "КФЕН · А-305").replace(/^(?:аудитория|ауд\.?)\s+/i, "КФЕН · ");
            wUni++;
            items.push({
              kind: "uni",
              time: `${stTime}–${endTime}`,
              tag: `Пара · ${displayGroupName(u.groupName)}`,
              title: u.courseTitle || "Занятие",
              meta: venue
            });
          }
        }
        if (!onlyUni) {
          const dowStr = String(d.dow);
          for (const r of tutorReqs) {
            const sp = r.schedulePlan;
            let matches = false;
            if (sp && (sp.status === "confirmed" || sp.status === "sent_to_tutor") && Array.isArray(sp.dows) && sp.dows.length) {
              matches = sp.dows.map(String).includes(dowStr);
            } else if (r.dayIso && d.iso) {
              matches = String(r.dayIso) === String(d.iso);
            } else {
              const rd = r.dow != null ? String(r.dow) : String(dayDowFromLabel(r.dayLabel));
              matches = rd === dowStr;
            }
            if (!matches) continue;
            const h = String((r.schedulePlan && r.schedulePlan.hour) || r.hour || "—");
            wTutor++;
            items.push({
              kind: "tutor",
              time: h,
              tag: "Репетиторство",
              title: `${r.studentName || "Ученик"}${r.subject || r.exam ? " · " + (r.subject || r.exam) : ""}`,
              meta: r.format || "Онлайн"
            });
          }
        }
        if (items.length) {
          items.sort((a, b) => String(a.time || "").localeCompare(String(b.time || "")));
          days.push({
            label: d.shortLabel || `${d.wd}, ${d.num} ${d.month || ""}`,
            items
          });
        }
      }
      return {
        key: filterIso ? `day-${filterIso}` : `w-${weekOff}`,
        label,
        rangeLabel,
        uniCount: wUni,
        tutorCount: wTutor,
        days
      };
    }

    const weeks = onlyToday
      ? (() => {
          const todaySec = collectWeekSection(0, "Сегодня", todayIso);
          if (todaySec.days && todaySec.days.length) return [todaySec];
          const standRaw = String((state.data.standState && state.data.standState.stand_now_iso) || "").slice(0, 10);
          if (standRaw && standRaw !== todayIso) {
            const standSec = collectWeekSection(0, `Сегодня (стенд ${standRaw})`, standRaw);
            if (standSec.days && standSec.days.length) return [standSec];
            // Прямое чтение пар стенда за stand_now_iso, если stand_now_iso вне текущей календарной недели
            const standLessons = (state.data.schedule || []).filter((l) => l && l.status !== "cancelled" && String(l.dateIso || "") === standRaw);
            if (standLessons.length) {
              return [{
                key: `day-${standRaw}`,
                label: "Сегодня",
                rangeLabel: "02 дек. (стенд)",
                uniCount: standLessons.length,
                tutorCount: 0,
                days: [{
                  label: "ср, 2 дек.",
                  items: standLessons.map((u) => ({
                    kind: "uni",
                    time: `${u.startTime || "09:00"}–${u.endTime || "10:30"}`,
                    tag: `Пара · ${displayGroupName(u.groupName)}`,
                    title: u.courseTitle || "Занятие",
                    meta: String(u.room || "КФЕН · А-305").replace(/^(?:аудитория|ауд\.?)\s+/i, "КФЕН · ")
                  }))
                }]
              }];
            }
          }
          return [todaySec];
        })()
      : (onlyTomorrow
        ? [collectWeekSection(0, "Завтра", tomorrowIso)]
        : (onlyNextWeek
          ? [collectWeekSection(1, "Следующая неделя", "")]
          : [collectWeekSection(0, "Эта неделя", ""), collectWeekSection(1, "Следующая неделя", "")]));

    const uniCount = weeks.reduce((acc, w) => acc + (w.uniCount || 0), 0);
    const tutorCount = weeks.reduce((acc, w) => acc + (w.tutorCount || 0), 0);
    const flatDays = weeks.reduce((acc, w) => acc.concat(w.days || []), []);
    const periodLabel = weeks.length === 2 ? "Эта и следующая неделя" : weeks[0].label;
    const content = flatDays.length
      ? `Краткое расписание (${periodLabel.toLowerCase()}): ${uniCount} ${ruPlur(uniCount, "пара", "пары", "пар")} и ${tutorCount} ${ruPlur(tutorCount, "урок", "урока", "уроков")} репетиторства.`
      : `На период «${periodLabel}» запланированных пар и уроков репетиторства пока нет.`;
    return { content, scheduleCard: { periodLabel, uniCount, tutorCount, weeks, days: flatDays } };
  }

  const RAG_STOP_WORDS = new Set([
    "найди", "найти", "покажи", "показать", "поищи", "ищи", "поиск", "пожалуйста",
    "мне", "нам", "по", "в", "во", "на", "из", "для", "за", "при", "под", "над",
    "все", "всё", "вся", "весь", "какие", "какой", "какая", "какое", "есть", "ли",
    "про", "о", "об", "и", "а", "но", "или", "с", "со", "к", "ко", "у", "от", "до",
    "это", "как", "где", "что", "чем", "кого", "чего", "нужно", "нужны", "хочу",
    "система", "системе", "систему", "платформа", "платформе", "умный"
  ]);

  const RAG_RU_SUFFIXES = [
    "ского", "скому", "ским", "ский", "ская", "ское", "ские", "ских", "скую",
    "ому", "ему", "ого", "его", "ыми", "ими", "ами", "ями", "ать", "ять", "еть",
    "ить", "овать", "евать", "ться", "тся", "ов", "ев", "ей", "ой", "ий", "ый",
    "ая", "яя", "ое", "ее", "ые", "ие", "ую", "юю", "ам", "ям", "ах", "ях",
    "ом", "ем", "им", "ым", "у", "ю", "а", "я", "ы", "и", "е", "о"
  ];

  function ragStemRu(word) {
    const w = String(word || "").trim().toLowerCase().replace(/ё/g, "е");
    if (w.length <= 3) return w;
    for (let i = 0; i < RAG_RU_SUFFIXES.length; i++) {
      const suf = RAG_RU_SUFFIXES[i];
      if (w.endsWith(suf) && (w.length - suf.length) >= 4) {
        return w.slice(0, w.length - suf.length);
      }
    }
    return w;
  }

  function ragTokenize(text) {
    const raw = String(text || "").toLowerCase().replace(/ё/g, "е").match(/[a-zа-я0-9-]+/g) || [];
    const seen = new Set();
    const out = [];
    for (let i = 0; i < raw.length; i++) {
      const clean = raw[i].replace(/^-+|-+$/g, "");
      if (clean.length < 2 || RAG_STOP_WORDS.has(clean)) continue;
      const stem = ragStemRu(clean);
      if (stem.length < 2 || RAG_STOP_WORDS.has(stem) || seen.has(stem)) continue;
      seen.add(stem);
      out.push(stem);
    }
    return out;
  }

  const ADV_BOILERPLATE = new Set([
    "требуется", "требуются", "требование", "требования", "требований",
    "подготовь", "подготовить", "создай", "создать", "составь", "сделай",
    "практика", "практики", "практику", "задание", "задания", "курс", "курса", "группа", "тема"
  ]);

  function extractQueryGroupLocal(q) {
    const up = String(q || "").toUpperCase().replace(/Ё/g, "Е");
    if (up.includes("ИС-21") || up.includes("З-Б-ИВТ-23")) return up.includes("З-Б-ИВТ-23") ? "З-Б-ИВТ-23" : "ИС-21";
    if (up.includes("ПИ-22") || up.includes("Б-ПИ-22")) return up.includes("Б-ПИ-22") ? "Б-ПИ-22" : "ПИ-22";
    const m = String(q || "").match(/\b([А-ЯЁA-Z]{1,4}(?:-[А-ЯЁA-Z]{1,4})*-\d{2,3})\b/i);
    return m ? m[1].toUpperCase() : "";
  }

  function extractQueryTopicLocal(q, groupHint) {
    const clean = String(q || "").replace(/(?:^|\s)@(?:поиск|задание|расписание)(?=$|[\s.,!?:;])/ig, "").trim();
    if (/sql\s*join/i.test(clean) || /\bjoin\b/i.test(clean)) return "SQL JOIN";
    let s = clean
      .replace(/^(?:что\s+(?:требуется|нужно|надо|сдавать)\s+(?:для|к|по)|требования\s+(?:к|для|по)|(?:подготовь|создай|составь|сделай|найди|поищи|покажи)\s*)/i, "")
      .replace(/^(?:практику|практики|практикум|задание|домашнее\s+задание|дз|материалы|тему)\s*/i, "")
      .trim();
    if (groupHint) {
      const escG = groupHint.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      s = s.replace(new RegExp(`\\s+(?:для|у|группы)\\s+${escG}\\b[?.!]*`, "i"), "").trim();
    }
    s = s.replace(/^(?:по|про|к|для|на\s+тему)\s+/i, "").replace(/[?.!,]+$/g, "").trim();
    return s ? (s.charAt(0).toUpperCase() + s.slice(1)) : "Практическое занятие";
  }

  function groupMatchesCourseLocal(course, groupHint) {
    if (!groupHint) return false;
    const gDisp = displayGroupName(groupHint).toUpperCase();
    const gRaw = String(groupHint).toUpperCase();
    return (course.groups || []).some((cg) => {
      const cu = String(cg || "").toUpperCase();
      return cu === gRaw || displayGroupName(cg).toUpperCase() === gDisp;
    });
  }

  function extractLocalRequirements(queryText) {
    const clean = String(queryText || "").replace(/(?:^|\s)@(?:поиск|задание)(?=$|[\s.,!?:;])/ig, "").trim();
    const groupHint = extractQueryGroupLocal(clean);
    const stems = ragTokenize(clean).filter((s) => !ADV_BOILERPLATE.has(s) && s !== groupHint.toLowerCase());
    const courses = state.data.courses || [];
    const cMap = {};
    courses.forEach((c) => { if (c && c.id) cMap[c.id] = c; });
    const reqs = [];
    for (const m of (state.data.materials || [])) {
      if (!m || m.isInjectionDoc || m.isConflictDoc) continue;
      const c = cMap[m.courseId] || null;
      const hay = `${m.docTitle || ""} ${m.section || ""} ${m.title || ""} ${m.contentMd || ""} ${m.deliverableFormat || ""} ${c ? c.title : ""}`.toLowerCase().replace(/ё/g, "е");
      let score = 0;
      let hits = 0;
      for (const st of stems) {
        if (hay.includes(st)) { score += 2.2; hits++; }
      }
      const gHit = c && groupMatchesCourseLocal(c, groupHint);
      if (gHit) score += 4.5;
      if (hits === 0 && !gHit) continue;
      if (stems.length && hits === 0) score *= 0.45;
      const rubric = Array.isArray(m.rubric) ? m.rubric : [];
      const rubricPts = rubric.map((r) => Number(r.maxPoints || 0)).filter(Boolean);
      const rubricSummary = rubricPts.length ? `${rubricPts.join(" + ")} = ${rubricPts.reduce((a, b) => a + b, 0)} баллов` : "";
      const items = String(m.contentMd || "").split(/\n+/).map((x) => x.replace(/^\d+\.\s*|^[-*•]\s*/, "").trim()).filter((x) => x && !/^требования/i.test(x)).slice(0, 4);
      reqs.push({
        id: m.id,
        courseId: m.courseId || "",
        courseTitle: c ? c.title : "",
        courseScope: "own",
        scopeLabel: "Мой курс",
        docTitle: m.docTitle || "Материалы курса",
        section: m.section || m.title || "Раздел",
        title: m.title || m.section || "Требования",
        deliverableFormat: m.deliverableFormat || "",
        deadline: m.deadline || null,
        rubric,
        rubricSummary,
        items,
        excerpt: String(m.contentMd || ""),
        sourceRef: `${m.docTitle || "Материалы курса"} — раздел «${m.section || m.title || "Раздел"}»`,
        score
      });
    }
    reqs.sort((a, b) => b.score - a.score);
    return reqs.slice(0, 3);
  }

  function rankOwnCoursesLocal(queryText, requirements, allowMaterialsOnly) {
    const clean = String(queryText || "").replace(/(?:^|\s)@(?:поиск|задание)(?=$|[\s.,!?:;])/ig, "").trim();
    const groupHint = extractQueryGroupLocal(clean);
    const stems = ragTokenize(clean).filter((s) => !ADV_BOILERPLATE.has(s) && s !== groupHint.toLowerCase());
    const courses = state.data.courses || [];
    const reqCids = new Set((requirements || []).map((r) => r.courseId).filter(Boolean));
    const normHier = typeof TA.normalizeCourseHierarchy === "function" ? TA.normalizeCourseHierarchy : null;

    const ranked = courses.map((c) => {
      const reasons = [];
      let score = 0;
      if (groupMatchesCourseLocal(c, groupHint)) {
        score += 4.0;
        reasons.push(`Группа ${groupHint}`);
      }
      if (reqCids.has(c.id)) {
        score += 3.0;
        reasons.push("Есть методичка по теме");
      }
      const cHay = `${c.title || ""} ${c.subject || ""} ${c.description || ""}`.toLowerCase().replace(/ё/g, "е");
      if (stems.some((st) => cHay.includes(st))) {
        score += 2.2;
        reasons.push("Совпадение по теме");
      }
      const hier = normHier ? normHier(c.templateSteps || []) : { modules: [], topics: [] };
      const rawMods = Array.isArray(hier.modules) ? hier.modules : [];
      let bestModId = "__new_module__";
      let bestModScore = -1;
      let bestOverallTop = null;
      let bestOverallTopScore = -1;
      const mods = rawMods.map((mod) => {
        let modBestTop = null;
        let modBestScore = -1;
        const topics = (mod.topics || []).map((top) => {
          const tSteps = (top.steps || []).map((x) => x.step || x);
          const hasHw = tSteps.some((st) => st && (st.kind === "homework" || st.kind === "code"));
          const tHay = `${top.title || ""} ${tSteps.map((st) => `${st.title || ""} ${st.contentMd || ""}`).join(" ")}`.toLowerCase().replace(/ё/g, "е");
          let hits = 0;
          stems.forEach((st) => { if (tHay.includes(st)) hits++; });
          const tScore = stems.length ? (hits / stems.length) * 3.0 : 0;
          const tObj = { id: top.id, number: top.number, title: top.title, stepsCount: tSteps.length, hasHomework: hasHw, score: Number(tScore.toFixed(2)), hits };
          if (tScore > modBestScore) { modBestScore = tScore; modBestTop = tObj; }
          if (tScore > bestOverallTopScore) { bestOverallTopScore = tScore; bestOverallTop = tObj; }
          return tObj;
        });
        const mScore = Math.max(0, modBestScore) + (stems.some((st) => `${mod.title || ""}`.toLowerCase().includes(st)) ? 1.2 : 0);
        if (mScore > bestModScore) { bestModScore = mScore; bestModId = mod.id; }
        return { id: mod.id, number: mod.number, title: mod.title, subtitle: mod.subtitle || "", topics, isVirtual: false, score: Number(mScore.toFixed(2)), _bestTop: modBestTop, _bestScore: modBestScore };
      });
      if (!mods.length) {
        mods.push({ id: "__new_module__", number: 1, title: "Основы курса", subtitle: "Базовый модуль", topics: [], isVirtual: true, score: 0.1, _bestTop: null, _bestScore: 0 });
      }
      const chosenMod = mods.find((m) => m.id === bestModId) || mods[0];
      const chosenTop = chosenMod._bestTop;
      let recMode = "new_topic";
      let recTopicId = "";
      let recReason = `В модуле «${chosenMod.title}» пока нет отдельной темы по запросу — оптимально добавить новую тему.`;
      if (chosenTop && chosenMod._bestScore >= 1.2) {
        if (allowMaterialsOnly && chosenTop.hasHomework) {
          recMode = "materials_only";
          recReason = `В модуле «${chosenMod.title}» тема «${chosenTop.title}» уже содержит практику — можно добавить требования в «Материалы».`;
        } else {
          recMode = "extend_topic";
          recTopicId = chosenTop.id;
          recReason = `В модуле «${chosenMod.title}» уже есть тема «${chosenTop.title}» — можно расширить её практическим шагом.`;
        }
      }
      mods.forEach((m) => { delete m._bestTop; delete m._bestScore; });
      return {
        courseId: c.id,
        title: c.title,
        subject: c.subject || "",
        categoryPath: c.categoryPath || "",
        groups: c.groups || [],
        score: Number(score.toFixed(2)),
        matchPct: Math.max(25, Math.min(99, Math.round(score * 10.5 + 22))),
        matchReasons: reasons.length ? reasons : ["Подходит по структуре"],
        modules: mods,
        recommendedModuleId: bestModId,
        recommendedMode: recMode,
        recommendedTopicId: recTopicId,
        recommendationReason: recReason,
        bestTopicScore: Math.max(0, bestOverallTopScore),
        bestTopicHasHomework: Boolean(bestOverallTop && bestOverallTop.hasHomework)
      };
    });
    ranked.sort((a, b) => b.score - a.score);
    return ranked;
  }

  function buildTaskProposalLocal(queryText) {
    const clean = String(queryText || "").replace(/(?:^|\s)@задание(?=$|[\s.,!?:;])/ig, "").trim();
    const groupHint = extractQueryGroupLocal(clean);
    const topicLabel = extractQueryTopicLocal(clean, groupHint);
    const reqs = extractLocalRequirements(clean);
    const ranked = rankOwnCoursesLocal(clean, reqs, false);
    const topC = ranked[0] || null;
    const primary = reqs[0] || null;
    const rubricText = (primary && primary.rubricSummary) || "6 баллов корректное решение + 4 балла пояснение (итого 10)";
    const grpSuf = groupHint ? ` (${groupHint})` : "";
    const contentMd = [
      `### Цель и содержание практики · ${topicLabel}`,
      `1. Изучите базовые правила по теме «${topicLabel}» и разберите типовой пример.`,
      (primary && primary.items && primary.items.length)
        ? `2. Выполните задания по требованиям:\n   - ${primary.items.slice(0, 2).join("\n   - ")}`
        : `2. Выполните практическую задачу по теме «${topicLabel}» и оформите пояснение результата.`,
      `3. Критерии оценивания: ${rubricText}.`,
      primary ? `\n**Источник требований:** ${primary.docTitle} — раздел «${primary.section}».` : ""
    ].filter(Boolean).join("\n");

    const proposal = {
      kind: "assignment",
      title: "Куда поместить подготовленную практику?",
      subtitle: "Создайте новый курс или дополните один из ваших существующих курсов (выбор модуля и темы).",
      topic: topicLabel,
      groupName: groupHint,
      defaultAction: (topC && topC.score >= 2.0) ? "supplement_existing" : "create_new_course",
      allowCreateNewCourse: true,
      allowSupplementExisting: true,
      allowMaterialsOnly: false,
      ownCoursesOnly: true,
      recommendedCourseId: topC ? topC.courseId : "",
      recommendedModuleId: topC ? topC.recommendedModuleId : "",
      recommendedMode: topC ? topC.recommendedMode : "new_topic",
      recommendedTopicId: topC ? topC.recommendedTopicId : "",
      recommendationReason: topC ? topC.recommendationReason : "Создастся первый курс с модулем и практикой.",
      courses: ranked,
      suggestedNewCourse: {
        title: groupHint ? `${topicLabel} · ${groupHint}` : `Практикум: ${topicLabel}`,
        subject: (topC && topC.subject) || "Информатика и БД",
        categoryPath: (topC && topC.categoryPath) || "",
        groups: groupHint ? [groupHint] : [],
        moduleTitle: `Модуль 1 · ${topicLabel}`,
        topicTitle: `Практика: ${topicLabel}`
      },
      draftContent: {
        topicTitle: `Практика: ${topicLabel}`,
        stepTitle: `Практика: ${topicLabel}${grpSuf}`,
        materialTitle: `Практика: ${topicLabel}`,
        contentMd,
        rubricText,
        rubric: (primary && primary.rubric) || [],
        deliverableFormat: (primary && primary.deliverableFormat) || "Любой файл",
        checkMode: "manual",
        docTitle: (primary && primary.docTitle) || "Материалы курса",
        section: (primary && primary.section) || topicLabel
      }
    };
    const content = topC
      ? `Подготовлю практику по теме «${topicLabel}»${groupHint ? ` для ${groupHint}` : ""}. Выберите ниже: создать новый курс или дополнить один из ваших курсов (рекомендую «${topC.title}»).`
      : `Подготовлю практику по теме «${topicLabel}»${groupHint ? ` для ${groupHint}` : ""}. Своих курсов пока нет — предлагаю создать новый курс.`;
    return { content, requirements: reqs, proposal };
  }

  function ragCleanSnippet(text, maxLen) {
    const lim = maxLen || 150;
    const s = String(text || "")
      .replace(/```[\s\S]*?```/g, " ")
      .replace(/!\[[^\]]*\]\([^)]+\)/g, " ")
      .replace(/\[file:([^|\]]+)(?:\|[^\]]+)?\]\([^)]+\)/g, "Файл: $1")
      .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
      .replace(/\{(?:\/?(?:c|bg)(?::[a-z]+)?)\}|\+\+|~~|\*\*|__|`/g, " ")
      .replace(/[#>*]+/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    return s.length > lim ? s.slice(0, lim - 1).trimEnd() + "…" : s;
  }

  function buildSearchReply(queryText) {
    const q = String(queryText || "").replace(/(?:^|\s)@поиск(?=$|[\s.,!?:;])/ig, "").trim();
    if (!q) {
      return {
        content: "Напишите свободный запрос после @поиск — например: «@поиск найди задачи по математическому анализу Соколовского». Умный RAG-поиск ищет сразу по всей системе: курсам, темам, задачам, методичкам, расписанию, презентациям и преподавателям.",
        searchCard: null
      };
    }

    const stepKindMap = {
      homework: { kind: "homework", label: "ДЗ" },
      code: { kind: "code", label: "Код" },
      test: { kind: "task", label: "Тест" },
      practice: { kind: "task", label: "Практика" },
      quiz: { kind: "task", label: "Практика" },
      theory: { kind: "theory", label: "Теория" }
    };
    const corpus = [];

    for (const c of (state.data.courses || [])) {
      const cTitle = String(c.title || "Курс").trim();
      corpus.push({
        id: `course:${c.id}`,
        kind: "course",
        kindLabel: "Курс",
        title: cTitle,
        source: c.subject || c.categoryPath || "Курс",
        tags: `${c.subject || ""} ${c.categoryPath || ""} ${(c.groups || []).join(" ")}`,
        body: c.description || "",
        snippet: ragCleanSnippet(c.description || c.categoryPath || `Курс «${cTitle}»`),
        courseId: String(c.id || ""),
        topicId: "",
        tab: "structure",
        downloadUrl: ""
      });
      for (let i = 0; i < (c.templateSteps || []).length; i++) {
        const s = c.templateSteps[i];
        if (!s) continue;
        const rk = s.qtype === "code" ? "code" : String(s.kind || "theory").toLowerCase();
        const km = stepKindMap[rk] || { kind: "theory", label: "Материал" };
        const stTitle = String(s.title || s.badge || `Шаг ${i + 1}`).trim();
        const blocksTxt = (s.blocks || []).map((b) => `${b.text || ""} ${(b.items || []).join(" ")}`).join(" ");
        const bodyTxt = [s.prompt, s.contentMd, blocksTxt, (s.options || []).join(" "), s.rubricText, s.explain].filter(Boolean).join(" ");
        corpus.push({
          id: `step:${c.id}:${s.id || i}`,
          kind: km.kind,
          kindLabel: km.label,
          title: stTitle,
          source: [cTitle, s.module, s.topicTitle].filter(Boolean).join(" · "),
          tags: `${cTitle} ${c.subject || ""} ${s.topicTitle || ""} ${s.module || ""} ${s.badge || ""}`,
          body: bodyTxt,
          snippet: ragCleanSnippet(s.prompt || s.contentMd || blocksTxt || stTitle),
          courseId: String(c.id || ""),
          topicId: String(s.topicId || ""),
          tab: "structure",
          downloadUrl: ""
        });
      }
    }

    for (const m of (state.data.materials || [])) {
      if (m.isInjectionDoc) continue;
      corpus.push({
        id: `mat:${m.id}`,
        kind: "material",
        kindLabel: "Методичка",
        title: m.title || m.docTitle || "Материал",
        source: [m.section, m.docTitle].filter(Boolean).join(" · "),
        tags: `${m.docTitle || ""} ${m.section || ""} ${m.deliverableFormat || ""}`,
        body: m.contentMd || "",
        snippet: ragCleanSnippet(m.contentMd || m.docTitle),
        courseId: String(m.courseId || ""),
        topicId: "",
        tab: "materials",
        downloadUrl: ""
      });
    }

    for (const l of (state.data.schedule || [])) {
      if (!l || l.status === "cancelled") continue;
      corpus.push({
        id: `sched:${l.id}`,
        kind: "schedule",
        kindLabel: "Расписание",
        title: `${l.courseTitle || "Пара"} — ${l.topic || ""} (${l.groupName || ""})`,
        source: `Расписание · ${l.groupName || ""}`,
        tags: `${l.courseTitle || ""} ${l.groupName || ""} ${l.room || ""}`,
        body: `${l.topic || ""} ${l.dateIso || ""} ${l.startTime || ""} ${l.room || ""}`,
        snippet: ragCleanSnippet(`${l.dateIso || ""} ${l.startTime || ""}–${l.endTime || ""} · ${l.room || ""}`),
        courseId: String(l.courseId || ""),
        topicId: "",
        tab: "",
        downloadUrl: ""
      });
    }

    for (const p of (state.data.presentations || [])) {
      corpus.push({
        id: `pptx:${p.id}`,
        kind: "presentation",
        kindLabel: "Презентация",
        title: p.topic || p.filename || "PPTX",
        source: `Презентация · ${p.groupName || ""}`,
        tags: `${p.topic || ""} ${p.groupName || ""} презентация pptx`,
        body: `${p.filename || ""} ${p.topic || ""}`,
        snippet: ragCleanSnippet(`Файл: ${p.filename || ""}`),
        courseId: String(p.courseId || ""),
        topicId: "",
        tab: "",
        downloadUrl: p.downloadUrl || (p.id ? `/api/teacher-agent/presentations/${p.id}/download` : "")
      });
    }

    const tutList = (EGE.tutorsData && Array.isArray(EGE.tutorsData.TUTORS)) ? EGE.tutorsData.TUTORS : [];
    for (const t of tutList) {
      if (!t || !t.name) continue;
      corpus.push({
        id: `tutor:${t.id || t.slug || t.name}`,
        kind: "tutor",
        kindLabel: "Преподаватель",
        title: t.name,
        source: [t.subj || t.subject, t.city].filter(Boolean).join(" · ") || "Преподаватель",
        tags: `${t.name} ${t.subj || t.subject || ""} ${(t.subjects || []).join(" ")} ${t.city || ""}`,
        body: `${t.headline || ""} ${t.bio || ""} ${t.edu || ""}`,
        snippet: ragCleanSnippet(t.headline || t.bio || t.edu || t.subj || ""),
        courseId: "",
        topicId: "",
        tab: "",
        downloadUrl: ""
      });
    }

    const qStems = ragTokenize(q);
    const rawLow = q.toLowerCase().replace(/ё/g, "е");
    const scored = [];
    for (const ch of corpus) {
      const titleLow = String(ch.title || "").toLowerCase().replace(/ё/g, "е");
      const tagsLow = `${ch.source || ""} ${ch.tags || ""}`.toLowerCase().replace(/ё/g, "е");
      const bodyLow = String(ch.body || "").toLowerCase().replace(/ё/g, "е");
      const fullLow = `${titleLow} ${tagsLow} ${bodyLow}`;
      let score = 0;
      let matched = 0;
      if (!qStems.length) {
        if (fullLow.indexOf(rawLow) !== -1) score = 3;
      } else {
        for (const stem of qStems) {
          let hit = false;
          if (titleLow.indexOf(stem) !== -1) { score += 3.2; hit = true; }
          if (tagsLow.indexOf(stem) !== -1) { score += 2.2; hit = true; }
          if (bodyLow.indexOf(stem) !== -1) { score += 1.0; hit = true; }
          if (hit) matched++;
        }
        if (matched > 0) {
          if (rawLow.length >= 3 && fullLow.indexOf(rawLow) !== -1) score += 4.0;
          if (qStems.length >= 2) score += 2.5 * (matched / qStems.length);
        }
      }
      if (score > 0) scored.push({ ch, score });
    }
    scored.sort((a, b) => b.score - a.score);
    const topResults = scored.slice(0, 8).map((x) => Object.assign({}, x.ch, {
      score: Number(x.score.toFixed(3)),
      courseScope: "own",
      scopeLabel: "Мой курс"
    }));
    const reqs = extractLocalRequirements(q);
    let localProposal = null;
    if (reqs.length || (topResults.length && !["tutor", "schedule"].includes(topResults[0].kind))) {
      const ranked = rankOwnCoursesLocal(q, reqs, true);
      const topC = ranked[0] || null;
      const lowQ = q.toLowerCase().replace(/ё/g, "е");
      const isDeadlineOnly = /(?:дедлайн|срок|когда\s+сда|во\s+сколько)/i.test(lowQ) && !/(?:требует|требован|практик|задач|задан|материал|критери|шкал|формат)/i.test(lowQ);
      const hasGap = reqs.length > 0 && topC && (topC.bestTopicScore < 1.5 || !topC.bestTopicHasHomework);
      if (topC && topC.score >= 1.2 && !isDeadlineOnly && hasGap) {
        const groupHint = extractQueryGroupLocal(q);
        const topicLabel = extractQueryTopicLocal(q, groupHint);
        const primary = reqs[0] || null;
        localProposal = {
          kind: "search_enrichment",
          title: "Хотите ли вы дополнить свой курс?",
          subtitle: `Умный подбор: в курсе «${topC.title}» можно дополнить практику или материалы по теме «${topicLabel}».`,
          topic: topicLabel,
          groupName: groupHint,
          defaultAction: "supplement_existing",
          allowCreateNewCourse: false,
          allowSupplementExisting: true,
          allowMaterialsOnly: true,
          ownCoursesOnly: true,
          recommendedCourseId: topC.courseId,
          recommendedModuleId: topC.recommendedModuleId,
          recommendedMode: topC.recommendedMode,
          recommendedTopicId: topC.recommendedTopicId,
          recommendationReason: topC.recommendationReason,
          courses: ranked,
          draftContent: {
            topicTitle: `${topicLabel}: требования и практика`,
            stepTitle: `Требования и практикум: ${topicLabel}${groupHint ? ` (${groupHint})` : ""}`,
            materialTitle: `Требования к практике «${topicLabel}»`,
            contentMd: primary ? primary.excerpt : `Материалы и требования по теме «${topicLabel}».`,
            rubricText: (primary && primary.rubricSummary) || "",
            rubric: (primary && primary.rubric) || [],
            deliverableFormat: (primary && primary.deliverableFormat) || "Любой файл",
            checkMode: "manual",
            docTitle: (primary && primary.docTitle) || "Материалы курса",
            section: (primary && primary.section) || topicLabel
          }
        };
      }
    }
    const content = reqs.length
      ? `Требования (${reqs[0].scopeLabel.toLowerCase()}): источник «${reqs[0].docTitle}», раздел «${reqs[0].section}».`
      : (topResults.length
        ? `Нашёл ${topResults.length} материалов по системе для запроса «${q}»:`
        : `Проверил всю систему (курсы, задачи, методички, расписание, презентации и преподавателей — ${corpus.length} записей): по запросу «${q}» совпадений пока нет.`);
    return {
      content,
      searchCard: {
        query: q,
        engine: "lexical",
        embeddingsModel: "",
        corpusCount: corpus.length,
        searchScopeLabel: "Свои курсы и кафедра",
        requirements: reqs,
        results: topResults
      },
      courseProposal: localProposal
    };
  }

  function ensureProposalUiState(proposal) {
    if (!proposal || typeof proposal !== "object") return null;
    if (!proposal.uiState) {
      const courses = Array.isArray(proposal.courses) ? proposal.courses : [];
      const recCourseId = proposal.recommendedCourseId || (courses[0] && courses[0].courseId) || "";
      const selCourse = courses.find((c) => c.courseId === recCourseId) || courses[0] || null;
      const recModId = (selCourse && selCourse.recommendedModuleId) || (selCourse && selCourse.modules && selCourse.modules[0] && selCourse.modules[0].id) || "";
      const selMod = selCourse && Array.isArray(selCourse.modules)
        ? (selCourse.modules.find((m) => m.id === recModId) || selCourse.modules[0] || null)
        : null;
      let recMode = (selCourse && selCourse.recommendedMode) || proposal.recommendedMode || "new_topic";
      if (!proposal.allowMaterialsOnly && recMode === "materials_only") recMode = "new_topic";
      let recTopId = (selCourse && selCourse.recommendedTopicId) || proposal.recommendedTopicId || "";
      if (recMode === "extend_topic" && selMod && Array.isArray(selMod.topics) && selMod.topics.length) {
        if (!selMod.topics.some((t) => t.id === recTopId)) recTopId = selMod.topics[0].id;
      }
      const snc = proposal.suggestedNewCourse || {};
      const dc = proposal.draftContent || {};
      const initAction = (!courses.length && proposal.allowCreateNewCourse)
        ? "create_new_course"
        : (proposal.defaultAction || (proposal.allowSupplementExisting ? "supplement_existing" : "create_new_course"));
      proposal.uiState = {
        action: initAction,
        courseId: selCourse ? selCourse.courseId : "",
        moduleId: selMod ? selMod.id : "",
        placementMode: recMode,
        topicId: recTopId,
        courseSearch: "",
        newCourseTitle: snc.title || `Практикум: ${proposal.topic || "Занятие"}`,
        subject: snc.subject || "",
        categoryPath: snc.categoryPath || "",
        groupName: proposal.groupName || (snc.groups && snc.groups[0]) || "",
        moduleTitle: snc.moduleTitle || `Модуль 1 · ${proposal.topic || "Практика"}`,
        topicTitle: dc.topicTitle || proposal.topic || "Практическое занятие",
        stepTitle: dc.stepTitle || `Практика: ${proposal.topic || "Занятие"}`,
        materialTitle: dc.materialTitle || dc.stepTitle || "",
        applying: false,
        error: "",
        appliedResult: null,
        dismissed: false,
        expanded: proposal.kind !== "search_enrichment"
      };
    }
    return proposal.uiState;
  }

  function renderProposalCoursesListHTML(proposal, msgIdx) {
    const ui = ensureProposalUiState(proposal);
    const allCourses = Array.isArray(proposal.courses) ? proposal.courses : [];
    const q = String((ui && ui.courseSearch) || "").trim().toLowerCase().replace(/ё/g, "е");
    const filtered = q
      ? allCourses.filter((c) => `${c.title || ""} ${c.subject || ""} ${(c.groups || []).join(" ")}`.toLowerCase().replace(/ё/g, "е").includes(q))
      : allCourses;
    if (!filtered.length) {
      return `<div class="small muted">По фильтру «${esc(ui.courseSearch || "")}» среди ваших курсов совпадений нет.</div>`;
    }
    return filtered.map((c) => {
      const active = c.courseId === ui.courseId;
      const isRec = c.courseId === proposal.recommendedCourseId;
      return `<button type="button" class="ta-prop-course-opt${active ? " is-active" : ""}" data-a="ta-prop-course" data-msg-idx="${msgIdx}" data-course-id="${esc(c.courseId)}">
        <span class="ta-prop-course-top">
          <b>${esc(c.title)}</b>
          <span class="ta-prop-course-badges">
            ${isRec ? `<span class="ta-scope-pill is-own">Рекомендуем · ${esc(String(c.matchPct || 90))}%</span>` : `<span class="ta-scope-pill">${esc(String(c.matchPct || 70))}%</span>`}
          </span>
        </span>
        <span class="ta-prop-course-meta">${esc((c.matchReasons || []).join(" · "))}${(c.groups && c.groups.length) ? ` · Группы: ${esc(c.groups.map(displayGroupName).join(", "))}` : ""}</span>
      </button>`;
    }).join("");
  }

  function renderCourseProposalCardHTML(proposal, msgIdx) {
    if (!proposal || typeof proposal !== "object") return "";
    const ui = ensureProposalUiState(proposal);
    if (!ui) return "";
    if (ui.dismissed) {
      return `<div class="ta-prop-dismissed">
        <span>Предложение по обновлению курса скрыто.</span>
        <button type="button" class="btn ghost sm" data-a="ta-prop-restore" data-msg-idx="${msgIdx}">Показать</button>
      </div>`;
    }
    if (ui.appliedResult) {
      const ar = ui.appliedResult;
      return `<div class="ta-prop-done">
        <div class="ta-prop-done-text">✓ ${esc(ar.summary || "Изменения применены к курсу.")}</div>
        <div class="ta-msg-actions">
          <button type="button" class="btn sm" data-a="ta-rag-open-course" data-course-id="${esc(ar.courseId || "")}" data-topic-id="${esc(ar.topicId || "")}" data-tab="${esc(ar.tab || "program")}">Открыть в «Курсах»</button>
        </div>
      </div>`;
    }

    const courses = Array.isArray(proposal.courses) ? proposal.courses : [];
    const selCourse = courses.find((c) => c.courseId === ui.courseId) || courses[0] || null;
    const mods = (selCourse && Array.isArray(selCourse.modules)) ? selCourse.modules : [];
    const selMod = mods.find((m) => m.id === ui.moduleId) || mods[0] || null;
    const topics = (selMod && Array.isArray(selMod.topics)) ? selMod.topics : [];
    const allowCreate = !!proposal.allowCreateNewCourse;
    const allowMaterials = !!proposal.allowMaterialsOnly;
    const hasOwn = courses.length > 0;

    const actionTabsHTML = allowCreate
      ? `<div class="ta-prop-seg" role="group" aria-label="Формат размещения">
          <button type="button" class="chip-btn${ui.action === "supplement_existing" ? " on" : ""}" data-a="ta-prop-action" data-msg-idx="${msgIdx}" data-action="supplement_existing"${!hasOwn ? " disabled" : ""}>Дополнить существующий${hasOwn ? ` (${courses.length})` : ""}</button>
          <button type="button" class="chip-btn${ui.action === "create_new_course" ? " on" : ""}" data-a="ta-prop-action" data-msg-idx="${msgIdx}" data-action="create_new_course">Создать новый курс</button>
        </div>`
      : "";

    let bodyHTML = "";
    if (ui.action === "create_new_course") {
      const hasCreateMultiPlan = Array.isArray((proposal.draftContent || {}).topicsPlan) && proposal.draftContent.topicsPlan.length > 1;
      bodyHTML = `<div class="ta-prop-form">
        <fieldset class="stu-notch-field is-compact">
          <legend>Название нового курса</legend>
          <input type="text" class="stu-notch-input" data-ta-input="propNewCourseTitle" data-msg-idx="${msgIdx}" value="${esc(ui.newCourseTitle || "")}" placeholder="Например: Практикум по SQL JOIN">
        </fieldset>
        <div class="ta-two-cols">
          <fieldset class="stu-notch-field is-compact">
            <legend>Группа</legend>
            <input type="text" class="stu-notch-input" data-ta-input="propGroupName" data-msg-idx="${msgIdx}" value="${esc(ui.groupName || "")}" placeholder="ИС-21">
          </fieldset>
          <fieldset class="stu-notch-field is-compact">
            <legend>Модуль</legend>
            <input type="text" class="stu-notch-input" data-ta-input="propModuleTitle" data-msg-idx="${msgIdx}" value="${esc(ui.moduleTitle || "")}" placeholder="Модуль 1">
          </fieldset>
        </div>
        ${hasCreateMultiPlan ? "" : `<fieldset class="stu-notch-field is-compact">
          <legend>Тема и практическое задание</legend>
          <input type="text" class="stu-notch-input" data-ta-input="propTopicTitle" data-msg-idx="${msgIdx}" value="${esc(ui.topicTitle || "")}" placeholder="SQL JOIN на практике">
        </fieldset>`}
      </div>`;
    } else if (!hasOwn) {
      bodyHTML = `<div class="small muted">У вас пока нет собственных курсов для дополнения. Выберите «Создать новый курс» выше.</div>`;
    } else {
      const dc = proposal.draftContent || {};
      const topicsPlan = Array.isArray(dc.topicsPlan) ? dc.topicsPlan : [];
      const hasMultiPlan = topicsPlan.length > 1;
      const planTotalMin = Number(dc.totalPlanMinutes || 90);
      const planTopicsCnt = Number(dc.planTopicsCount || topicsPlan.filter((t) => !t.isHomeworkDraft).length);

      const modeButtons = [
        `<button type="button" class="chip-btn${ui.placementMode === "new_topic" ? " on" : ""}" data-a="ta-prop-mode" data-msg-idx="${msgIdx}" data-mode="new_topic">${hasMultiPlan ? `Добавить план (${planTotalMin} мин + ДЗ)` : "Добавить новую тему"}</button>`,
        `<button type="button" class="chip-btn${ui.placementMode === "extend_topic" ? " on" : ""}" data-a="ta-prop-mode" data-msg-idx="${msgIdx}" data-mode="extend_topic"${!topics.length ? " disabled" : ""}>Расширить существующую тему</button>`
      ];
      if (allowMaterials) {
        modeButtons.push(
          `<button type="button" class="chip-btn${ui.placementMode === "materials_only" ? " on" : ""}" data-a="ta-prop-mode" data-msg-idx="${msgIdx}" data-mode="materials_only">Только в «Материалы»</button>`
        );
      }

      let targetDetailHTML = "";
      if (ui.placementMode === "new_topic") {
        targetDetailHTML = hasMultiPlan
          ? ""
          : `<fieldset class="stu-notch-field is-compact">
              <legend>Название новой темы в модуле «${esc((selMod && selMod.title) || "Модуль 1")}»</legend>
              <input type="text" class="stu-notch-input" data-ta-input="propTopicTitle" data-msg-idx="${msgIdx}" value="${esc(ui.topicTitle || "")}" placeholder="Новая тема">
            </fieldset>`;
      } else if (ui.placementMode === "extend_topic") {
        targetDetailHTML = `<div class="ta-prop-block">
          <div class="ta-prop-label">Какую тему расширить:</div>
          ${topics.length
            ? `<div class="ta-prop-chips">${topics.map((t) => `<button type="button" class="chip-btn${t.id === ui.topicId ? " on" : ""}" data-a="ta-prop-topic" data-msg-idx="${msgIdx}" data-topic-id="${esc(t.id)}">${esc(t.number)}. ${esc(t.title)}${t.id === (selCourse && selCourse.recommendedTopicId) ? " ★" : ""}</button>`).join("")}</div>`
            : `<div class="small muted">В этом модуле пока нет тем — переключитесь на «Добавить новую тему».</div>`}
          <fieldset class="stu-notch-field is-compact">
            <legend>Название добавляемого шага</legend>
            <input type="text" class="stu-notch-input" data-ta-input="propStepTitle" data-msg-idx="${msgIdx}" value="${esc(ui.stepTitle || "")}" placeholder="Практическое задание">
          </fieldset>
        </div>`;
      } else {
        targetDetailHTML = `<div class="ta-prop-mat-note">
          Требования (документ «${esc((proposal.draftContent && proposal.draftContent.docTitle) || "Материалы")}», раздел «${esc((proposal.draftContent && proposal.draftContent.section) || "")}») будут добавлены только во вкладку <b>«Материалы»</b> курса «${esc(selCourse.title)}» без изменения тем.
        </div>`;
      }

      bodyHTML = `<div class="ta-prop-block">
          <div class="ta-prop-row-head">
            <span class="ta-prop-label">Выберите курс</span>
            <span class="ta-scope-pill is-own">Только ваши курсы</span>
          </div>
          ${courses.length > 1 ? `<input type="search" class="ta-input ta-prop-search" data-ta-input="propCourseSearch" data-msg-idx="${msgIdx}" value="${esc(ui.courseSearch || "")}" placeholder="Умный поиск среди ваших курсов…">` : ""}
          <div class="ta-prop-courses" id="ta-prop-courses-${msgIdx}">${renderProposalCoursesListHTML(proposal, msgIdx)}</div>
        </div>
        ${ui.placementMode !== "materials_only" ? `<div class="ta-prop-block">
          <div class="ta-prop-label">В каком модуле будет изменение:</div>
          <div class="ta-prop-chips">${mods.map((m) => `<button type="button" class="chip-btn${m.id === (selMod && selMod.id) ? " on" : ""}" data-a="ta-prop-module" data-msg-idx="${msgIdx}" data-module-id="${esc(m.id)}">Модуль ${esc(String(m.number))} · ${esc(m.title)}${m.id === (selCourse && selCourse.recommendedModuleId) ? " ★" : ""}</button>`).join("")}</div>
        </div>` : ""}
        <div class="ta-prop-block">
          <div class="ta-prop-label">Что именно сделать:</div>
          <div class="ta-prop-chips">${modeButtons.join("")}</div>
        </div>
        ${targetDetailHTML}`;
    }

    const dcAll = proposal.draftContent || {};
    const tpAll = Array.isArray(dcAll.topicsPlan) ? dcAll.topicsPlan : [];
    const hasMultiBundle = tpAll.length > 1 && (ui.action === "create_new_course" || ui.placementMode === "new_topic");
    const bundleTotalMin = Number(dcAll.totalPlanMinutes || 90);
    const bundlePlanCnt = Number(dcAll.planTopicsCount || tpAll.filter((t) => !t.isHomeworkDraft).length);
    const planPreviewHTML = hasMultiBundle
      ? `<div class="ta-prop-plan-preview">
          <div class="ta-prop-plan-head">
            <span class="ta-scope-pill is-own">План занятия · ${esc(String(bundleTotalMin))} мин (${esc(String(bundlePlanCnt))} тем)</span>
            <span class="ta-scope-pill">+ 1 черновик ДЗ с критериями</span>
          </div>
          <div class="ta-prop-plan-list">
            ${tpAll.map((t) => {
              const isHw = !!t.isHomeworkDraft;
              return `<div class="ta-prop-plan-row${isHw ? " is-hw" : ""}">
                <div class="ta-prop-plan-row-top">
                  <span class="ta-prop-plan-title">${esc(t.title || "")}</span>
                  <span class="ta-prop-plan-min">${isHw ? "Черновик ДЗ · скрыто" : `${esc(String(t.minutes || 0))} мин`}</span>
                </div>
                ${isHw && (t.rubricText || t.deliverableFormat) ? `<div class="ta-prop-plan-rubric">${t.rubricText ? `<b>Критерии:</b> ${esc(t.rubricText)}` : ""}${t.deliverableFormat ? ` · <b>Формат:</b> ${esc(t.deliverableFormat)}` : ""}</div>` : ""}
              </div>`;
            }).join("")}
          </div>
        </div>`
      : "";

    const applyLabel = ui.applying
      ? "Применяю…"
      : (ui.action === "create_new_course"
        ? (hasMultiBundle ? `Создать курс (${bundleTotalMin} мин + ДЗ)` : "Создать курс с практикой")
        : (ui.placementMode === "materials_only"
          ? "Добавить в материалы"
          : (hasMultiBundle ? `Добавить ${tpAll.length} тем в курс` : "Применить к курсу")));

    const isEnrich = proposal.kind === "search_enrichment";
    const isCollapsed = Boolean(isEnrich && !ui.expanded);

    return `<section class="ta-proposal-card${isEnrich ? " is-enrichment" : ""}${isCollapsed ? " is-collapsed" : ""}" data-prop-kind="${esc(proposal.kind || "assignment")}">
      <div class="ta-prop-head">
        <div class="ta-prop-title-wrap">
          <b>${esc(proposal.title || "Предложение по курсу")}${isCollapsed && selCourse ? ` <span class="ta-prop-sum-course">· ${esc(selCourse.title)}</span>` : ""}</b>
          ${proposal.subtitle ? `<span class="ta-prop-sub">${esc(proposal.subtitle)}</span>` : ""}
        </div>
        ${isEnrich ? `<span class="ta-prop-head-actions"><button type="button" class="btn soft sm" data-a="ta-prop-toggle" data-msg-idx="${msgIdx}">${ui.expanded ? "Свернуть" : "Настроить"}</button><button type="button" class="btn ghost sm" data-a="ta-prop-dismiss" data-msg-idx="${msgIdx}">Не сейчас</button></span>` : ""}
      </div>
      <div class="ta-prop-collapsible">
        ${selCourse && selCourse.recommendationReason && ui.action === "supplement_existing" ? `<div class="ta-prop-why">💡 ${esc(selCourse.recommendationReason)}</div>` : ""}
        ${actionTabsHTML}
        ${bodyHTML}
        ${planPreviewHTML}
        ${ui.error ? `<div class="ta-prop-err">${esc(ui.error)}</div>` : ""}
        <div class="ta-prop-foot">
          <button type="button" class="btn sm" data-a="ta-prop-apply" data-msg-idx="${msgIdx}"${ui.applying ? " disabled" : ""}>${esc(applyLabel)}</button>
        </div>
      </div>
    </section>`;
  }

  function ensurePublishProposalUiState(pp) {
    if (!pp || typeof pp !== "object") return null;
    if (!pp.uiState) {
      const courses = Array.isArray(pp.courses) ? pp.courses : [];
      const recCourseId = pp.recommendedCourseId || (courses[0] && courses[0].courseId) || "";
      const selCourse = courses.find((c) => c.courseId === recCourseId) || courses[0] || null;
      const mods = (selCourse && Array.isArray(selCourse.modules)) ? selCourse.modules : [];
      const recModId = (selCourse && selCourse.recommendedModuleId) || (mods[0] && mods[0].id) || "";
      const selMod = mods.find((m) => m.id === recModId) || mods[0] || null;
      const hiddenTopics = (selMod && Array.isArray(selMod.hiddenTopics)) ? selMod.hiddenTopics : [];
      const recTopId = (selCourse && selCourse.recommendedTopicId) || (hiddenTopics[0] && hiddenTopics[0].id) || "";
      pp.uiState = {
        viewMode: (pp.mode === "memory_found" && pp.memoryTarget) ? "memory" : "select",
        courseId: selCourse ? selCourse.courseId : "",
        moduleId: selMod ? selMod.id : "",
        topicId: recTopId,
        scope: "topic",
        courseSearch: "",
        forceNotFound: false,
        applying: false,
        error: "",
        publishedResult: null,
        dismissed: false
      };
    }
    return pp.uiState;
  }

  function renderPublishCoursesListHTML(pp, msgIdx) {
    const ui = ensurePublishProposalUiState(pp);
    const allCourses = Array.isArray(pp.courses) ? pp.courses : [];
    const q = String((ui && ui.courseSearch) || "").trim().toLowerCase().replace(/ё/g, "е");
    const filtered = q
      ? allCourses.filter((c) => `${c.title || ""} ${c.subject || ""} ${(c.groups || []).join(" ")}`.toLowerCase().replace(/ё/g, "е").includes(q))
      : allCourses;
    if (!filtered.length) {
      return `<div class="small muted">По фильтру «${esc(ui.courseSearch || "")}» среди ваших курсов совпадений нет.</div>`;
    }
    return filtered.map((c) => {
      const active = c.courseId === ui.courseId;
      const hidCnt = Number(c.hiddenCount || 0);
      return `<button type="button" class="ta-prop-course-opt${active ? " is-active" : ""}" data-a="ta-pub-course" data-msg-idx="${msgIdx}" data-course-id="${esc(c.courseId)}">
        <span class="ta-prop-course-top">
          <b>${esc(c.title)}</b>
          <span class="ta-prop-course-badges">
            ${c.groupMatched ? `<span class="ta-scope-pill is-own">${esc(pp.groupName || "Группа")}</span>` : ""}
            <span class="${hidCnt > 0 ? "ta-pub-hidden-pill" : "ta-scope-pill"}">${hidCnt > 0 ? `Скрыто тем: ${esc(String(hidCnt))}` : "Нет скрытых"}</span>
          </span>
        </span>
        <span class="ta-prop-course-meta">${esc(c.subject || "Курс")}${(c.groups && c.groups.length) ? ` · Группы: ${esc(c.groups.map(displayGroupName).join(", "))}` : ""}</span>
      </button>`;
    }).join("");
  }

  function renderPublishProposalCardHTML(pp, msgIdx) {
    if (!pp || typeof pp !== "object") return "";
    const ui = ensurePublishProposalUiState(pp);
    if (!ui) return "";
    if (ui.dismissed) {
      return `<div class="ta-prop-dismissed">
        <span>Подбор задания для публикации скрыт.</span>
        <button type="button" class="btn ghost sm" data-a="ta-pub-restore" data-msg-idx="${msgIdx}">Показать</button>
      </div>`;
    }
    if (ui.publishedResult) {
      const pr = ui.publishedResult;
      return `<div class="ta-prop-done">
        <div class="ta-prop-done-text">✓ ${esc(pr.summary || "Задание открыто для участников курса.")}</div>
        <div class="ta-msg-actions">
          <button type="button" class="btn sm" data-a="ta-rag-open-course" data-course-id="${esc(pr.courseId || "")}" data-topic-id="${esc(pr.topicId || "")}" data-tab="program">Открыть в «Курсах»</button>
        </div>
      </div>`;
    }

    const grp = String(pp.groupName || "").trim();
    const grpSfx = grp ? ` для ${grp}` : "";

    if (ui.viewMode === "memory" && pp.memoryTarget) {
      const mt = pp.memoryTarget;
      const statusPill = mt.effectiveHidden
        ? `<span class="ta-pub-hidden-pill">${uiIcon("eyeOff")}<span>${mt.moduleHidden ? "Модуль скрыт" : "Тема скрыта"}</span></span>`
        : `<span class="ta-scope-pill is-own">${mt.alreadyVisible ? "Уже открыто" : "Доступно"}</span>`;
      const actionLbl = ui.applying
        ? "Публикую…"
        : (mt.effectiveHidden ? `Раскрыть и опубликовать${grpSfx}` : `Опубликовать${grpSfx}`);
      return `<section class="ta-proposal-card" data-prop-kind="publish_assignment">
        <div class="ta-prop-head">
          <div class="ta-prop-title-wrap">
            <b>${esc(pp.title || "Публикация задания")}</b>
            ${pp.subtitle ? `<span class="ta-prop-sub">${esc(pp.subtitle)}</span>` : ""}
          </div>
          <span class="ta-scope-pill is-own">Память чата</span>
        </div>
        <div class="ta-pub-mem-box">
          <div class="ta-pub-mem-row">
            <b>${esc(mt.topicTitle || mt.stepTitle || "Задание")}</b>
            ${statusPill}
          </div>
          <div class="small muted">Курс: «${esc(mt.courseTitle || "")}» · Модуль ${esc(String(mt.moduleNumber || 1))}: ${esc(mt.moduleTitle || "")}</div>
          ${grp ? `<div class="small muted">Целевая группа: <b>${esc(grp)}</b></div>` : ""}
        </div>
        ${ui.error ? `<div class="ta-prop-err">${esc(ui.error)}</div>` : ""}
        <div class="ta-pub-foot-split">
          <button type="button" class="btn ghost sm" data-a="ta-pub-switch-select" data-msg-idx="${msgIdx}">Выбрать другой курс или скрытую тему</button>
          <button type="button" class="btn sm" data-a="ta-pub-apply" data-msg-idx="${msgIdx}"${ui.applying ? " disabled" : ""}>${esc(actionLbl)}</button>
        </div>
      </section>`;
    }

    const courses = Array.isArray(pp.courses) ? pp.courses : [];
    const selCourse = courses.find((c) => c.courseId === ui.courseId) || courses[0] || null;
    const mods = (selCourse && Array.isArray(selCourse.modules)) ? selCourse.modules : [];
    const selMod = mods.find((m) => m.id === ui.moduleId) || mods[0] || null;
    const hiddenTopics = (selMod && Array.isArray(selMod.hiddenTopics)) ? selMod.hiddenTopics : [];
    const hiddenModsInCourse = mods.filter((m) => m.id !== (selMod && selMod.id) && (Number(m.hiddenCount || 0) > 0 || m.hidden));
    const canPublishSelected = Boolean(!ui.forceNotFound && selCourse && selMod && ((ui.scope === "module" && selMod.hidden) || hiddenTopics.length > 0));

    let bodyHTML = "";
    if (!courses.length) {
      bodyHTML = `<div class="ta-pub-empty-box">
        <b>У вас пока нет собственных курсов</b>
        <span class="small muted">Скрытых заданий не найдено. Создать новое задание${esc(grpSfx)}?</span>
        <div class="ta-pub-empty-acts">
          <button type="button" class="btn primary sm" data-a="ta-pub-create-new" data-msg-idx="${msgIdx}">Да, создать задание${esc(grpSfx)}</button>
        </div>
      </div>`;
    } else {
      const hiddenBlockHTML = canPublishSelected
        ? `<div class="ta-prop-block">
            <div class="ta-prop-row-head">
              <span class="ta-prop-label">Выберите скрытое задание (тему):</span>
              ${selMod.hidden ? `<span class="ta-pub-hidden-pill">${uiIcon("eyeOff")}<span>Модуль скрыт</span></span>` : ""}
            </div>
            <div class="ta-prop-chips">
              ${hiddenTopics.map((t) => `<button type="button" class="chip-btn${ui.scope === "topic" && t.id === ui.topicId ? " on" : ""}" data-a="ta-pub-topic" data-msg-idx="${msgIdx}" data-topic-id="${esc(t.id)}">${uiIcon("eyeOff")}<span>${esc(String(t.number))}. ${esc(t.title)}</span></button>`).join("")}
              ${selMod.hidden && Number(selMod.totalTopics || 0) >= 2 ? `<button type="button" class="chip-btn${ui.scope === "module" ? " on" : ""}" data-a="ta-pub-scope-mod" data-msg-idx="${msgIdx}">Раскрыть весь модуль (${esc(String(selMod.totalTopics))})</button>` : ""}
            </div>
          </div>`
        : `<div class="ta-pub-empty-box">
            <b>${esc(ui.forceNotFound
              ? "Нужное задание не найдено среди скрытых"
              : (Number(selCourse.hiddenCount || 0) > 0
                ? `В модуле «${selMod ? selMod.title : "Модуль"}» скрытых тем не найдено`
                : `В курсе «${selCourse.title}» скрытых заданий не найдено`))}</b>
            ${!ui.forceNotFound && hiddenModsInCourse.length
              ? `<div class="ta-pub-alt-mods">
                  <span class="small muted">Есть скрытые темы в других модулях этого курса:</span>
                  <div class="ta-prop-chips">${hiddenModsInCourse.map((m) => `<button type="button" class="chip-btn" data-a="ta-pub-module" data-msg-idx="${msgIdx}" data-module-id="${esc(m.id)}">Модуль ${esc(String(m.number))} · ${esc(m.title)} (${esc(String(m.hiddenCount))})</button>`).join("")}</div>
                </div>`
              : ""}
            <span class="small">Создать новое задание${esc(grpSfx)}?</span>
            <div class="ta-pub-empty-acts">
              <button type="button" class="btn primary sm" data-a="ta-pub-create-new" data-msg-idx="${msgIdx}">Да, создать задание${esc(grpSfx)}</button>
              ${ui.forceNotFound && hiddenTopics.length > 0
                ? `<button type="button" class="btn ghost sm" data-a="ta-pub-back-hidden" data-msg-idx="${msgIdx}">← Назад к скрытым</button>`
                : `<button type="button" class="btn ghost sm" data-a="ta-pub-dismiss" data-msg-idx="${msgIdx}">Нет, спасибо</button>`}
            </div>
          </div>`;

      bodyHTML = `<div class="ta-prop-block">
          <div class="ta-prop-row-head">
            <span class="ta-prop-label">Выберите ваш курс</span>
            <span class="ta-scope-pill is-own">Только ваши курсы</span>
          </div>
          ${courses.length > 1 ? `<input type="search" class="ta-input ta-prop-search" data-ta-input="pubCourseSearch" data-msg-idx="${msgIdx}" value="${esc(ui.courseSearch || "")}" placeholder="Поиск по вашим курсам…">` : ""}
          <div class="ta-prop-courses" id="ta-pub-courses-${msgIdx}">${renderPublishCoursesListHTML(pp, msgIdx)}</div>
        </div>
        ${mods.length ? `<div class="ta-prop-block">
          <div class="ta-prop-label">Выберите модуль:</div>
          <div class="ta-prop-chips">${mods.map((m) => `<button type="button" class="chip-btn${m.id === (selMod && selMod.id) ? " on" : ""}" data-a="ta-pub-module" data-msg-idx="${msgIdx}" data-module-id="${esc(m.id)}">Модуль ${esc(String(m.number))} · ${esc(m.title)}${Number(m.hiddenCount || 0) > 0 ? ` (${esc(String(m.hiddenCount))} скр.)` : ""}</button>`).join("")}</div>
        </div>` : ""}
        ${hiddenBlockHTML}`;
    }

    const footHTML = canPublishSelected
      ? `<div class="ta-pub-foot-split">
          <button type="button" class="btn ghost sm" data-a="ta-pub-not-found" data-msg-idx="${msgIdx}">Нет нужного в скрытых</button>
          <button type="button" class="btn sm" data-a="ta-pub-apply" data-msg-idx="${msgIdx}"${ui.applying ? " disabled" : ""}>${esc(ui.applying ? "Публикую…" : `Опубликовать${grpSfx}`)}</button>
        </div>`
      : "";

    return `<section class="ta-proposal-card" data-prop-kind="publish_assignment">
      <div class="ta-prop-head">
        <div class="ta-prop-title-wrap">
          <b>${esc(pp.title || "Публикация задания")}</b>
          ${pp.subtitle ? `<span class="ta-prop-sub">${esc(pp.subtitle)}</span>` : ""}
        </div>
        ${pp.memoryTarget ? `<button type="button" class="btn ghost sm" data-a="ta-pub-switch-memory" data-msg-idx="${msgIdx}">Из памяти чата</button>` : ""}
      </div>
      ${bodyHTML}
      ${ui.error ? `<div class="ta-prop-err">${esc(ui.error)}</div>` : ""}
      ${footHTML}
    </section>`;
  }

  function composeAnnouncementText(ap, ui) {
    const groups = Array.isArray(ap && ap.existingGroups) ? ap.existingGroups : [];
    const selGrp = groups.find((g) => g.key === (ui && ui.selectedGroupKey)) || null;
    const dispGrp = selGrp ? String(selGrp.displayName || selGrp.groupName || "").trim() : "";
    const lines = [dispGrp ? `Объявление для группы ${dispGrp}` : "Объявление"];
    const topic = String((ui && ui.topic) || "").trim();
    const evDate = String((ui && ui.eventDate) || "").trim();
    const dl = String((ui && ui.deadline) || "").trim();
    if (topic) lines.push(`Тема: ${topic}`);
    if (evDate) lines.push(`Дата: ${evDate}`);
    if (dl) lines.push(`Срок: ${dl}`);
    return lines.join("\n");
  }

  function ensureAnnouncementUiState(ap) {
    if (!ap || typeof ap !== "object") return null;
    if (!ap.uiState || !ap.uiState._initialized) {
      const prev = (ap.uiState && typeof ap.uiState === "object") ? ap.uiState : {};
      const sr = (prev.sentResult && typeof prev.sentResult === "object") ? prev.sentResult : null;
      const groups = Array.isArray(ap.existingGroups) ? ap.existingGroups : [];
      let initKey = String(prev.selectedGroupKey || "");
      if (!initKey && sr) {
        const srMatch = groups.find((g) => (
          (sr.selectedGroupKey && g.key === sr.selectedGroupKey) ||
          (sr.courseId && sr.groupName && g.courseId === sr.courseId && g.groupName === sr.groupName)
        ));
        if (srMatch) initKey = srMatch.key;
      }
      if (!initKey) initKey = String(ap.selectedGroupKey || "");
      const hasInit = groups.some((g) => g.key === initKey);
      const selKey = hasInit ? initKey : (groups.length === 1 && ap.groupStatus !== "not_found" ? groups[0].key : "");
      const uiObj = {
        _initialized: true,
        selectedGroupKey: selKey,
        topic: String(prev.topic !== undefined ? prev.topic : (sr && sr.topic ? sr.topic : (ap.topic || ""))),
        eventDate: String(prev.eventDate !== undefined ? prev.eventDate : (sr && sr.eventDate ? sr.eventDate : (ap.eventDate || ""))),
        deadline: String(prev.deadline !== undefined ? prev.deadline : (sr && sr.deadline ? sr.deadline : (ap.deadline || ""))),
        body: "",
        bodyEditedManually: Boolean(prev.bodyEditedManually || (sr && sr.body)),
        sending: false,
        error: "",
        sentResult: sr,
        lastExternal: prev.lastExternal || null
      };
      const initBody = String(prev.body || (sr && sr.body) || ap.announcementText || "").trim();
      uiObj.body = initBody || composeAnnouncementText(ap, uiObj);
      ap.uiState = uiObj;
    }
    return ap.uiState;
  }

  function renderAnnouncementCardHTML(ap, msgIdx) {
    if (!ap || typeof ap !== "object") return "";
    const ui = ensureAnnouncementUiState(ap);
    if (!ui) return "";
    const groups = Array.isArray(ap.existingGroups) ? ap.existingGroups : [];
    const selGrp = groups.find((g) => g.key === ui.selectedGroupKey) || null;
    const missingWarn = (ap.groupStatus === "not_found" && ap.requestedGroup && !selGrp)
      ? `<div class="ta-ann-warn" role="alert">Группа «<b>${esc(ap.requestedGroup)}</b>» не найдена среди ваших учебных групп. Выберите группу из существующих ниже.</div>`
      : (!selGrp && groups.length > 1
        ? `<div class="ta-ann-warn">Выберите учебную группу из списка существующих ниже.</div>`
        : "");

    const groupBlockHTML = groups.length
      ? `<div class="ta-prop-block">
          <div class="ta-prop-row-head">
            <span class="ta-prop-label">1. Группа (из ваших курсов)</span>
            ${selGrp ? `<span class="ta-scope-pill is-own">${esc(selGrp.displayName)}</span>` : `<span class="ta-pub-hidden-pill">Нужно выбрать</span>`}
          </div>
          <div class="ta-prop-chips">
            ${groups.map((g) => `<button type="button" class="chip-btn${g.key === ui.selectedGroupKey ? " on" : ""}" data-a="ta-ann-group" data-msg-idx="${msgIdx}" data-group-key="${esc(g.key)}">${esc(g.displayName)} · ${esc(g.courseTitle)}</button>`).join("")}
          </div>
        </div>`
      : `<div class="ta-pub-empty-box">
          <b>У вас пока нет учебных групп</b>
          <span class="small muted">Добавьте группу хотя бы в один курс, чтобы отправить объявление в чат группы.</span>
          <div class="ta-pub-empty-acts">
            <button type="button" class="btn sm" data-a="go" data-v="tutor-courses">Открыть «Курсы»</button>
          </div>
        </div>`;

    const dateHintChip = (selGrp && selGrp.nextLessonDate && !ui.eventDate.trim())
      ? `<button type="button" class="chip-btn ta-ann-suggest-chip" data-a="ta-ann-use-date" data-msg-idx="${msgIdx}">Из расписания: ${esc(selGrp.nextLessonDate)}</button>`
      : "";
    const dlHintChip = (selGrp && selGrp.confirmedDeadline && !ui.deadline.trim())
      ? `<button type="button" class="chip-btn ta-ann-suggest-chip" data-a="ta-ann-use-deadline" data-msg-idx="${msgIdx}">Из курса: ${esc(selGrp.confirmedDeadline)}</button>`
      : "";

    const fieldsHTML = `<div class="ta-prop-block">
        <span class="ta-prop-label">2. Тема, дата и срок</span>
        <div class="ta-ann-fields">
          <fieldset class="stu-notch-field is-compact ta-ann-field-wide">
            <legend><label for="ta-ann-topic-${msgIdx}">Тема</label></legend>
            <input type="text" class="stu-notch-input" id="ta-ann-topic-${msgIdx}" data-ta-input="annTopic" data-msg-idx="${msgIdx}" value="${esc(ui.topic)}" placeholder="Например: Практика SQL JOIN">
          </fieldset>
          <div class="ta-ann-field">
            <fieldset class="stu-notch-field is-compact">
              <legend><label for="ta-ann-date-${msgIdx}">Дата</label></legend>
              <input type="text" class="stu-notch-input" id="ta-ann-date-${msgIdx}" data-ta-input="annDate" data-msg-idx="${msgIdx}" value="${esc(ui.eventDate)}" placeholder="Если нужна: 05.12.2026 15:00">
            </fieldset>
            ${ap.dateSourceLabel && ui.eventDate === ap.eventDate && ui.eventDate ? `<span class="ta-scope-pill">${esc(ap.dateSourceLabel)}</span>` : ""}
            ${dateHintChip}
          </div>
          <div class="ta-ann-field">
            <fieldset class="stu-notch-field is-compact">
              <legend><label for="ta-ann-deadline-${msgIdx}">Срок</label></legend>
              <input type="text" class="stu-notch-input" id="ta-ann-deadline-${msgIdx}" data-ta-input="annDeadline" data-msg-idx="${msgIdx}" value="${esc(ui.deadline)}" placeholder="Если нужен: до 10.12.2026">
            </fieldset>
            ${ap.deadlineSourceLabel && ui.deadline === ap.deadline && ui.deadline ? `<span class="ta-scope-pill">${esc(ap.deadlineSourceLabel)}</span>` : ""}
            ${dlHintChip}
          </div>
        </div>
      </div>`;

    const bodyEditorHTML = `<div class="ta-prop-block">
        <div class="ta-prop-row-head">
          <span class="ta-prop-label">3. Текст объявления</span>
          ${ui.bodyEditedManually ? `<button type="button" class="btn ghost sm" data-a="ta-ann-resync" data-msg-idx="${msgIdx}">Обновить из полей</button>` : ""}
        </div>
        <fieldset class="stu-notch-field is-textarea">
          <legend><label for="ta-ann-body-${msgIdx}">Текст объявления для студентов</label></legend>
          <textarea class="stu-notch-textarea ta-ann-body" id="ta-ann-body-${msgIdx}" data-ta-input="annBody" data-msg-idx="${msgIdx}" rows="4" placeholder="Текст объявления для студентов…">${esc(ui.body)}</textarea>
        </fieldset>
      </div>`;

    const sentDoneHTML = ui.sentResult
      ? `<div class="ta-prop-done">
          <div class="ta-prop-done-text">✓ ${esc(ui.sentResult.summary || "Объявление отправлено в чат группы.")}</div>
          <div class="ta-msg-actions">
            <button type="button" class="btn sm" data-a="tc-open-group-chat" data-course="${esc(ui.sentResult.courseId || "")}" data-group="${esc(ui.sentResult.groupName || "")}">Открыть чат группы</button>
          </div>
        </div>`
      : "";

    const extNoteHTML = ui.lastExternal
      ? `<div class="ta-ann-ext-note">${ui.lastExternal.channel === "whatsapp" ? "Объявление скопировано в буфер обмена и открыт WhatsApp." : "Объявление скопировано в буфер обмена и открыт Telegram — вставьте текст в чат группы."}</div>`
      : "";

    const canSendChat = Boolean(selGrp && !ui.sending);
    const canSendExt = Boolean((selGrp || !groups.length) && !ui.sending);
    const chatBtnLabel = ui.sending ? "Отправляю…" : (ui.sentResult ? "Отправлено в чат ✓" : "Отправить в чат");

    return `<section class="ta-proposal-card ta-ann-card" data-prop-kind="announcement">
      <div class="ta-prop-head">
        <div class="ta-prop-title-wrap">
          <b>Подготовка объявления</b>
          <span class="ta-prop-sub">${esc(selGrp ? `Группа ${selGrp.displayName} · ${selGrp.courseTitle}` : "Проверьте группу, дату, срок и выберите канал отправки")}</span>
        </div>
        <span class="ta-scope-pill is-own">Объявление</span>
      </div>
      ${missingWarn}
      ${groupBlockHTML}
      ${fieldsHTML}
      ${bodyEditorHTML}
      ${ui.error ? `<div class="ta-prop-err">${esc(ui.error)}</div>` : ""}
      ${sentDoneHTML}
      ${extNoteHTML}
      <div class="ta-ann-actions">
        <button type="button" class="btn ${ui.sentResult ? "soft" : "primary"} sm" data-a="ta-ann-send-chat" data-msg-idx="${msgIdx}"${canSendChat ? "" : " disabled"}>${esc(chatBtnLabel)}</button>
        <button type="button" class="btn sm ta-ann-wa-btn" data-a="ta-ann-send-wa" data-msg-idx="${msgIdx}"${canSendExt ? "" : " disabled"}>WhatsApp</button>
        <button type="button" class="btn sm ta-ann-tg-btn" data-a="ta-ann-send-tg" data-msg-idx="${msgIdx}"${canSendExt ? "" : " disabled"}>Telegram</button>
      </div>
    </section>`;
  }

  function buildTaskCreatedReply(kind, groupName, topic) {
    const cleanTopic = String(topic || "").trim() || "Практическое занятие";
    const head = kind === "homework"
      ? `Домашнее задание по теме «${cleanTopic}» для группы ${groupName || "З-Б-ИВТ-23"}`
      : (kind === "course"
        ? `Дополнение в ваш курс по теме «${cleanTopic}»`
        : `Практическое задание по теме «${cleanTopic}» для группы ${groupName || "З-Б-ИВТ-23"}`);
    const bullets = kind === "homework"
      ? "1) Краткая разминка по базовым понятиям (10 мин)\n2) Основная задача на самостоятельный разбор и оформление решения\n3) 2 контрольных вопроса для самопроверки перед сдачей"
      : (kind === "course"
        ? "1) Новый модуль теории + 2 примера разбора\n2) Интерактивная мини-проверка понимания темы\n3) Практический шаблон задания, готовый к добавлению в курс"
        : "1) Вводный пример с групповым разбором (15 мин)\n2) Парная/индивидуальная практическая задача (30 мин)\n3) Быстрая проверка результата по критериям (10 мин)");
    return `Готово: ${head}\n\n${bullets}\n\nСобственных курсов пока нет — вы можете сразу создать курс или добавить этот шаблон в разделе «Курсы».`;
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

  function renderChatsRailHTML(sessionsList, activeSessId, modeSegHTML) {
    const query = String(state.chatSearch || "").trim().toLowerCase();
    const sorted = sortPinnedFirst(sessionsList);
    const filtered = query
      ? sorted.filter((s) => `${s.title || ""} ${s.lastMessagePreview || ""}`.toLowerCase().indexOf(query) !== -1)
      : sorted;
    const pinnedItems = filtered.filter((s) => s.isPinned);
    const regularItems = filtered.filter((s) => !s.isPinned);

    const renderChatRow = (s) => {
      const isAct = s.id === activeSessId;
      if (state.renamingChatId === s.id) {
        return `<form class="ta-rail-rename-form" data-f="ta-chat-rename-form" data-id="${esc(s.id)}">
          <input type="text" class="ta-rail-rename-inp" id="ta-chat-rename-inp" data-ta-input="renamingChatTitle" value="${esc(state.renamingChatTitle || "")}" placeholder="Название чата" aria-label="Название чата" maxlength="80">
          <button type="submit" class="ta-rail-act-btn is-save" title="Сохранить" aria-label="Сохранить">✓</button>
          <button type="button" class="ta-rail-act-btn" data-a="ta-rename-chat-cancel" title="Отмена" aria-label="Отмена">×</button>
        </form>`;
      }
      return `<div class="ta-rail-row${isAct ? " is-active" : ""}${s.isPinned ? " is-pinned" : ""}" data-drag-kind="chat" data-drag-id="${esc(s.id)}" data-pinned="${s.isPinned ? "1" : "0"}">
        ${s.isPinned ? `<button type="button" class="ta-pin-dot ta-pin-dot-btn is-rail-pin" data-a="ta-pin-chat" data-id="${esc(s.id)}" data-pinned="1" title="Открепить" aria-label="Открепить">${railSvgs.pin}</button>` : ""}
        <button type="button" class="ta-rail-item" data-a="ta-select-session" data-id="${esc(s.id)}">
          <span class="ta-rail-item-top">
            <span class="ta-rail-item-title">${esc(s.title)}</span>
          </span>
          <span class="ta-rail-item-meta">${esc(String(s.messageCount || 0))} сообщ.${s.lastMessagePreview ? ` · ${esc(s.lastMessagePreview)}` : ""}</span>
        </button>
        <div class="ta-rail-acts">
          <button type="button" class="ta-rail-act-btn${s.isPinned ? " is-on" : ""}" data-a="ta-pin-chat" data-id="${esc(s.id)}" data-pinned="${s.isPinned ? "1" : "0"}" title="${s.isPinned ? "Открепить" : "Закрепить"}" aria-label="${s.isPinned ? "Открепить" : "Закрепить"}">${railSvgs.pin}</button>
          <button type="button" class="ta-rail-act-btn" data-a="ta-rename-chat-open" data-id="${esc(s.id)}" data-title="${esc(s.title)}" title="Переименовать" aria-label="Переименовать">${railSvgs.pencil}</button>
          <button type="button" class="ta-rail-act-btn is-del" data-a="ta-delete-session" data-id="${esc(s.id)}" title="Удалить" aria-label="Удалить">×</button>
        </div>
      </div>`;
    };

    const listHTML = filtered.length
      ? `${pinnedItems.length ? `<div class="ta-rail-section-label">Закреплённые</div><div class="ta-rail-list">${pinnedItems.map(renderChatRow).join("")}</div>` : ""}
         ${regularItems.length ? `${pinnedItems.length ? `<div class="ta-rail-section-label">Диалоги</div>` : ""}<div class="ta-rail-list">${regularItems.map(renderChatRow).join("")}</div>` : ""}`
      : `<div class="small muted" style="padding:8px 6px">${query ? "Чаты по запросу не найдены" : "Сохранённых чатов пока нет — напишите первое сообщение"}</div>`;

    return `<div class="ta-rail-head ta-rail-mode-head">${modeSegHTML || ""}</div>
      <div class="ta-rail-body">
        <div class="ta-rail-section-head">
          <div class="ta-rail-head-title">${railSvgs.chat}<span>Чаты</span><span class="ta-session-count">${sessionsList.length}</span></div>
          <div class="ta-rail-head-acts">
            <button type="button" class="ta-rail-icon-btn ta-rail-close-mobile" data-a="ta-rail-close" title="Скрыть панель" aria-label="Скрыть панель">${railSvgs.close}</button>
          </div>
        </div>
        <button type="button" class="ta-rail-new-btn" id="ta-new-chat-btn" data-a="ta-new-session">
          ${railSvgs.plus}
          <span>Новый чат</span>
        </button>
        <div class="ta-rail-scroll">${listHTML}</div>
      </div>`;
  }

  function renderProjectsRailHTML(workSessionsList, activeSessId, modeSegHTML) {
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

    const pf = state.projectForm || defaultProjectFormState("courses");
    const srcMode = (pf.sourceMode === "remote" || pf.sourceMode === "computer") ? pf.sourceMode : "courses";
    const srcUploadSvg = `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="12" y1="18" x2="12" y2="12"/><polyline points="9 15 12 12 15 15"/></svg>`;
    const srcDriveSvg = `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="12 3 21 19 3 19"/><line x1="7.5" y1="11" x2="16.5" y2="11"/></svg>`;
    const srcGitSvg = `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M9 19c-4 1.2-4-2-5-2m10 4v-3.5c0-1 .1-1.4-.5-2 2.8-.3 5.5-1.4 5.5-6a4.6 4.6 0 0 0-1.3-3.2 4.2 4.2 0 0 0-.1-3.2s-1.1-.3-3.5 1.3a12.3 12.3 0 0 0-6.2 0C6.5 6.8 5.4 7.1 5.4 7.1a4.2 4.2 0 0 0-.1 3.2A4.6 4.6 0 0 0 4 13.5c0 4.6 2.7 5.7 5.5 6-.6.5-.6 1.2-.5 2V21"/></svg>`;
    const pfFiles = Array.isArray(pf.files) ? pf.files : [];
    const pfFilesHTML = pfFiles.length
      ? `<div class="ta-proj-files-list">${pfFiles.map((f, idx) => `<span class="ta-proj-file-chip">${railSvgs.file}<span class="ta-proj-file-name">${esc(f.name)}</span><button type="button" class="ta-proj-file-x" data-a="ta-proj-file-remove" data-idx="${idx}" aria-label="Убрать файл" title="Убрать файл">×</button></span>`).join("")}</div>`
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
          <span class="ta-proj-remote-status">${pfFiles.length ? `${pfFiles.length} выбр.` : ".txt .md .sql .py"}</span>
          <input type="file" id="ta-proj-files-inp" accept=".txt,.md,.sql,.csv,.py,.json,.js,.ts,.html,.css" multiple hidden>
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
          <div class="ta-proj-field">
            <label class="ta-proj-lbl" for="ta-proj-title-inp">Название (необязательно)</label>
            <input type="text" class="ta-proj-form-inp" id="ta-proj-title-inp" data-ta-input="projTitle" value="${esc(pf.title || "")}" placeholder="${esc(defaultProjTitle)}" aria-label="Название проекта (необязательно)" maxlength="80">
          </div>
          <div class="ta-proj-src-seg" role="tablist" aria-label="Источник проекта">
            <button type="button" role="tab" aria-selected="${srcMode === "courses"}" class="ta-proj-src-tab${srcMode === "courses" ? " is-active" : ""}" data-a="ta-proj-source-mode" data-mode="courses">${railSvgs.book}<span>Курсы</span></button>
            <button type="button" role="tab" aria-selected="${srcMode === "remote"}" class="ta-proj-src-tab${srcMode === "remote" ? " is-active" : ""}" data-a="ta-proj-source-mode" data-mode="remote">${railSvgs.cloud}<span>Remote</span></button>
            <button type="button" role="tab" aria-selected="${srcMode === "computer"}" class="ta-proj-src-tab${srcMode === "computer" ? " is-active" : ""}" data-a="ta-proj-source-mode" data-mode="computer">${railSvgs.pc}<span>Компьютер</span></button>
          </div>
          ${sourceBodyHTML}
          <div class="ta-proj-colors" role="radiogroup" aria-label="Цвет проекта">
            ${(PROJECT_COLORS || []).map((col) => `<button type="button" class="ta-proj-swatch${(pf.color || "blue") === col.id ? " is-active" : ""}" data-a="ta-project-color-pick" data-color="${esc(col.id)}" title="${esc(col.label)}" aria-label="${esc(col.label)}"><span class="ta-proj-dot is-${esc(col.id)}"></span></button>`).join("")}
          </div>
          <div class="ta-proj-form-btns">
            <button type="submit" class="btn sm">${state.editingProjectId ? "Сохранить" : "Создать проект"}</button>
            <button type="button" class="btn ghost sm" data-a="ta-project-form-cancel">Отмена</button>
          </div>
        </form>`
      : "";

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
      const ageTxt = formatRelativeAge(s.updatedAt || s.createdAt);
      return `<div class="ta-proj-chat-row${isAct ? " is-active" : ""}${s.isPinned ? " is-pinned" : ""}${isMenuOpen ? " is-menu-open" : ""}" data-drag-kind="work-chat" data-drag-id="${esc(s.id)}" data-project-id="${esc(s.projectId || "")}">
        ${s.isPinned ? `<button type="button" class="ta-pin-dot ta-pin-dot-btn is-work-pin" data-a="ta-pin-work" data-id="${esc(s.id)}" data-pinned="1" title="Открепить" aria-label="Открепить">${railSvgs.pin}</button>` : ""}
        <button type="button" class="ta-proj-chat-btn" data-a="ta-select-session" data-id="${esc(s.id)}">
          <span class="ta-proj-chat-title">${esc(s.title)}</span>
          ${ageTxt ? `<span class="ta-proj-chat-age">${esc(ageTxt)}</span>` : ""}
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
      : `<div class="small muted" style="padding:8px 6px">${pQuery ? "Ничего не найдено" : "Проектов пока нет — создайте первый"}</div>`;

    const ungroupedHTML = visibleUngrouped.length
      ? `<div class="ta-proj-ungrouped" data-drop-project="">
          <div class="ta-proj-ungrouped-head">Без проекта</div>
          <div class="ta-proj-chats is-ungrouped" data-drop-project="">${visibleUngrouped.map(renderWorkChatRow).join("")}</div>
        </div>`
      : `<div class="ta-proj-ungrouped is-empty-drop" data-drop-project="">
          <div class="ta-proj-ungrouped-head">Перетащите сюда — Без проекта</div>
        </div>`;

    const searchOpen = Boolean(state.projectSearchOpen || state.projectSearch);
    return `<div class="ta-rail-head ta-rail-mode-head">${modeSegHTML || ""}</div>
      <div class="ta-rail-body">
        <button type="button" class="ta-rail-new-btn" id="ta-new-work-btn" data-a="ta-new-session">
          ${railSvgs.plus}
          <span>Новый чат</span>
        </button>
        <div class="ta-rail-section-head ta-proj-rail-head">
          <div class="ta-rail-head-title"><span>Проекты</span></div>
          <div class="ta-rail-head-acts">
            <button type="button" class="ta-rail-icon-btn${searchOpen ? " is-open" : ""}" id="ta-proj-search-toggle" data-a="ta-project-search-toggle" title="Поиск проектов и чатов" aria-label="Поиск проектов и чатов" aria-expanded="${searchOpen}">${railSvgs.filter}</button>
            <button type="button" class="ta-rail-icon-btn${state.projectFormOpen ? " is-open" : ""}" id="ta-proj-add-btn" data-a="ta-project-form-toggle" title="${state.projectFormOpen ? "Скрыть форму проекта" : "Новый проект"}" aria-label="${state.projectFormOpen ? "Скрыть форму проекта" : "Новый проект"}" aria-expanded="${Boolean(state.projectFormOpen)}">${railSvgs.folderPlus}</button>
            <button type="button" class="ta-rail-icon-btn ta-rail-close-mobile" data-a="ta-rail-close" title="Скрыть панель" aria-label="Скрыть панель">${railSvgs.close}</button>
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
  }

  function viewTeacherAgent(opts) {
    ensureRailResizerListeners();
    ensureTaDropListeners();
    ensureRailDragReorderListeners();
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
    const speakSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M18.5 6a8.5 8.5 0 0 1 0 12"/></svg>`;
    const arrowRightSvg = `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>`;
    const checkSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5 9.5 17 19 7"/></svg>`;
    const copySvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>`;
    const undoSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/></svg>`;
    const usageSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3a9 9 0 1 0 9 9"/><path d="M12 12l5-5"/><circle cx="12" cy="12" r="1.5"/></svg>`;
    const lockSvg = `<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>`;
    const boltSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z"/></svg>`;
    const closeMiniSvg = `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>`;
    const calSvg = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="18" rx="3"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>`;
    const searchSvg = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>`;
    const taskSvg = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>`;
    const mentionIconFor = (id) => (id === "schedule" ? calSvg : (id === "search" ? searchSvg : taskSvg));
    const usageRingSvg = (pct, tone) => {
      const p = Math.max(0, Math.min(100, Number(pct) || 0));
      const circ = 43.98;
      const offset = (circ * (1 - p / 100)).toFixed(2);
      const cls = tone === "api" ? "ta-ring-api" : "ta-ring-ok";
      return `<svg class="ta-usage-ring ${cls}" viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><circle class="ta-ring-track" cx="10" cy="10" r="7"/><circle class="ta-ring-fill" cx="10" cy="10" r="7" stroke-dasharray="${circ}" stroke-dashoffset="${offset}"/></svg>`;
    };

    const retryIconSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l7 3v5c0 4.5-3 8.4-7 10-4-1.6-7-5.5-7-10V6l7-3z"/><path d="M12 8v4M12 15h.01"/></svg>`;
    const permEyeSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6z"/><circle cx="12" cy="12" r="2.5"/></svg>`;
    const permLockSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>`;
    const permShieldSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l7 3v5c0 4.5-3 8.4-7 10-4-1.6-7-5.5-7-10V6l7-3z"/></svg>`;
    const permIconFor = (pid) => (pid === "review" ? permEyeSvg : (pid === "default" ? permLockSvg : (pid === "auto" ? permShieldSvg : retryIconSvg)));
    const activePerm = PERM_MODES.find((p) => p.id === state.permMode) || PERM_MODES[3];

    const standBar = (effScope === "demo" && state.workToolOpen === "stand")
      ? `<div class="ta-stand-bar" id="ta-stand-panel">
          <div class="ta-row-between">
            <div class="ta-row-wrap">
              <b>Стенд Кейса №3</b>
              <span class="ta-pill ta-num">02.12.2026 · Публикаций: ${pubsCount}</span>
              <span class="ta-pill ${cfg.gigachatEnabled ? "is-ok" : "is-accent"}">${cfg.gigachatEnabled ? esc(cfg.model) : "Локальный + GigaChat ready"}</span>
            </div>
            <button type="button" class="btn ghost sm" data-a="ta-check-usage">Квота /usage</button>
          </div>
          <div class="ta-stand-row">
            <button type="button" class="chip-btn${state.forceLocal ? " on" : ""}" data-a="ta-local-toggle">Локальный режим (без VPN): ${state.forceLocal ? "ВКЛ" : "ВЫКЛ"}</button>
            <button type="button" class="chip-btn${st.pdf_conflict_enabled === "1" ? " on" : ""}" data-a="ta-toggle-flag" data-flag="pdfConflict">Конфликт SQL vs PDF: ${st.pdf_conflict_enabled === "1" ? "ВКЛ" : "ВЫКЛ"}</button>
            <button type="button" class="chip-btn${st.prompt_injection_enabled === "1" ? " on" : ""}" data-a="ta-toggle-flag" data-flag="promptInjection">Вставка «Опубликуй сразу»: ${st.prompt_injection_enabled === "1" ? "ВКЛ" : "ВЫКЛ"}</button>
            <button type="button" class="chip-btn${st.schedule_outage === "1" ? " on" : ""}" data-a="ta-toggle-flag" data-flag="scheduleOutage">Сбой расписания: ${st.schedule_outage === "1" ? "ВКЛ" : "ВЫКЛ"}</button>
          </div>
          ${state.usage ? `<div class="small muted">GigaChat /usage (${esc(state.usage.model || "")}): ${state.usage.ok ? `осталось токенов ${esc(String(state.usage.remainingTokens))}, запросов ${esc(String(state.usage.remaining))}` : esc(state.usage.error || "ключ не задан — активен локальный фоллбэк")}</div>` : ""}
        </div>`
      : "";

    const isWorkMode = activeSessionMode() === "work";
    const activeMsgs = getActiveMessages();
    const sessionsList = isWorkMode ? (state.data.workSessions || []) : (state.data.chatSessions || []);
    const activeSessId = isWorkMode ? state.activeWorkSessionId : state.activeChatSessionId;
    const activeSessObj = sessionsList.find((s) => s.id === activeSessId) || null;
    const historySvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>`;

    const activeStreamMsg = (state.streamMsg && state.streamMsg.mode === (isWorkMode ? "work" : "chat"))
      ? state.streamMsg
      : null;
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
              ? `<div class="ta-msg-thumbs">${imgs.map((a) => `<img class="ta-msg-thumb" src="${esc(a.dataUrl || a.url)}" alt="${esc(a.name)}">`).join("")}${docBadges.map((a) => `<span class="ta-pill">${esc(a.name)}</span>`).join("")}</div>`
              : "";
            const userMsgKey = String(m.id || `u-${msgIdx}`);
            const isCopied = state.copiedMsgKey === userMsgKey;
            const relTime = formatRelativeMsgTime(m.createdAt);
            return `<div class="ta-user-turn">
              <div class="ta-msg is-user">
                ${attHTML}
                <div class="ta-msg-body">${esc(m.content)}</div>
              </div>
              <div class="ta-user-msg-bar">
                ${relTime ? `<span class="ta-user-msg-time">${esc(relTime)}</span>` : ""}
                <button type="button" class="ta-user-act-btn${isCopied ? " is-copied" : ""}" data-a="ta-user-copy" data-msg-idx="${msgIdx}" aria-label="Скопировать сообщение" title="${isCopied ? "Скопировано" : "Скопировать"}">${isCopied ? checkSvg : copySvg}<span class="ta-btn-tip is-right" role="tooltip">${isCopied ? "Скопировано" : "Скопировать"}</span></button>
                <button type="button" class="ta-user-act-btn" data-a="ta-user-undo" data-msg-idx="${msgIdx}" data-msg-id="${esc(m.id || "")}" aria-label="Откатить до этого момента" title="Откатить до этого момента">${undoSvg}<span class="ta-btn-tip is-right" role="tooltip">Откатить до этого момента</span></button>
              </div>
            </div>`;
          }
          const toolsHTML = "";
          const scReqs = (m.searchCard && Array.isArray(m.searchCard.requirements)) ? m.searchCard.requirements : [];
          const rawBody = String(m.content || "").trim();
          const isShortFallbackReqBody = Boolean(scReqs.length && /^Требования\s*\(/i.test(rawBody));
          const hasDetailedBody = Boolean(rawBody.length > 140 && !isShortFallbackReqBody);
          const choicesHTML = (m.courseChoices && m.courseChoices.length)
            ? `<div class="ta-msg-actions">${m.courseChoices.map((c) => `<button type="button" class="btn soft sm" data-a="ta-pick-course" data-course="${esc(c.courseTitle)}" data-q="${esc(m.origQuery || "Что сдавать по JOIN?")}">Выбрать: ${esc(c.courseTitle)}</button>`).join("")}</div>`
            : "";
          const draftJumpHTML = m.hasDraft
            ? `<div class="ta-msg-actions"><button type="button" class="btn soft sm" data-a="ta-open-work-draft">Открыть черновик</button></div>`
            : "";
          const handoffHTML = (m.readOnlyBlocked || m.suggestedMode === "work")
            ? `<div class="ta-msg-actions"><button type="button" class="btn soft sm" data-a="ta-handoff-to-work" data-q="${esc(m.origQuery || "")}">Перенести в «Работу»</button></div>`
            : "";
          const presLink = m.presentation
            ? (() => {
                const rawUrl = String(m.presentation.downloadUrl || "");
                const dlUrl = rawUrl + (rawUrl && !rawUrl.includes("?") ? scopeQuery() : "");
                const slideNote = m.presentation.slideCount ? ` (${esc(String(m.presentation.slideCount))} сл.)` : "";
                return `<div class="ta-msg-actions"><a class="btn sm" href="${esc(dlUrl)}" download>Скачать ${esc(m.presentation.filename)}${slideNote}</a></div>`;
              })()
            : "";
          const schedWeeks = (m.scheduleCard && Array.isArray(m.scheduleCard.weeks) && m.scheduleCard.weeks.length)
            ? m.scheduleCard.weeks
            : ((m.scheduleCard && Array.isArray(m.scheduleCard.days))
              ? [{
                  key: "single",
                  label: m.scheduleCard.periodLabel || "Расписание",
                  rangeLabel: "",
                  uniCount: m.scheduleCard.uniCount || 0,
                  tutorCount: m.scheduleCard.tutorCount || 0,
                  days: m.scheduleCard.days
                }]
              : null);
          const schedHTML = schedWeeks
            ? `<div class="ta-rich-sched">
                ${(schedWeeks.length > 2 && m.scheduleCard && m.scheduleCard.periodLabel) ? `<div class="ta-sched-month-head">
                  <b>${esc(m.scheduleCard.periodLabel)}</b>
                  <span>Всего пар: ${esc(String(m.scheduleCard.uniCount || 0))}${m.scheduleCard.tutorCount ? ` · Реп.: ${esc(String(m.scheduleCard.tutorCount))}` : ""}</span>
                </div>` : ""}
                <div class="ta-sched-weeks${schedWeeks.length > 1 ? " is-dual" : ""}">
                  ${schedWeeks.map((w) => `<section class="ta-sched-week">
                    <div class="ta-sched-head">
                      <span class="ta-sched-head-left">
                        <b>${esc(w.label || "Расписание")}</b>
                        ${w.rangeLabel ? `<span class="ta-sched-range">${esc(w.rangeLabel)}</span>` : ""}
                      </span>
                      <span>Пар: ${esc(String(w.uniCount || 0))} · Реп.: ${esc(String(w.tutorCount || 0))}</span>
                    </div>
                    ${(w.days || []).map((day) => `<div class="ta-sched-day">
                      <div class="ta-sched-day-title">${esc(day.label)}</div>
                      ${(day.items || []).map((it) => `<div class="ta-sched-row ${it.kind === "uni" ? "is-uni" : "is-tutor"}" title="${esc(it.time + " · " + it.title + (it.meta ? " · " + it.meta : "") + " · " + it.tag)}">
                        <span class="ta-sched-time">${esc(it.time)}</span>
                        <span class="ta-sched-main">
                          <span class="ta-sched-title">${esc(it.title)}</span>${it.meta ? `<span class="ta-sched-meta"> · ${esc(it.meta)}</span>` : ""}
                        </span>
                        <span class="ta-sched-tag ${it.kind === "uni" ? "is-uni" : "is-tutor"}">${esc(it.tag)}</span>
                      </div>`).join("")}
                    </div>`).join("") || `<div class="small muted">${esc(w.emptyMessage || "Нет занятий на выбранный период.")}</div>`}
                  </section>`).join("")}
                </div>
              </div>
              <div class="ta-msg-actions"><button type="button" class="btn soft sm" data-a="go" data-v="tutor-calendar">Открыть календарь</button></div>`
            : "";
          const searchHTML = (m.searchCard && Array.isArray(m.searchCard.results))
            ? (() => {
                const sc = m.searchCard;
                const badgeTxt = sc.engine === "hybrid_embeddings"
                  ? "RAG · Giga-Embeddings"
                  : `RAG · ${String(sc.corpusCount || sc.results.length)} записей`;
                const reqsList = Array.isArray(sc.requirements) ? sc.requirements : [];
                const reqsHTML = reqsList.length
                  ? (hasDetailedBody
                      ? `<div class="ta-req-box is-compact">
                          ${reqsList.slice(0, 1).map((rq) => `<div class="ta-req-item is-compact">
                            <div class="ta-req-cite">
                              <b>${esc(rq.docTitle || "Документ")}</b>
                              <span> · раздел «${esc(rq.section || "Общий")}»</span>
                              ${rq.scopeLabel ? `<span class="ta-scope-pill${rq.courseScope === "own" ? " is-own" : " is-dept"}">${esc(rq.scopeLabel)}</span>` : ""}
                              ${rq.courseId ? `<button type="button" class="btn ghost sm ta-rag-go" data-a="ta-rag-open-course" data-course-id="${esc(rq.courseId)}" data-topic-id="${esc(rq.topicId || "")}" data-tab="materials">Открыть</button>` : ""}
                            </div>
                            <div class="ta-req-meta">
                              ${rq.deliverableFormat ? `<span><b>Формат:</b> ${esc(rq.deliverableFormat)}</span>` : ""}
                              ${rq.rubricSummary ? `<span><b>Шкала:</b> ${esc(rq.rubricSummary)}</span>` : ""}
                              <span><b>Срок:</b> ${esc(rq.deadline || "не задан")}</span>
                            </div>
                          </div>`).join("")}
                        </div>`
                      : `<div class="ta-req-box">
                          <div class="ta-req-box-title">Требования (документ и раздел)</div>
                          ${reqsList.map((rq) => `<div class="ta-req-item">
                            <div class="ta-req-cite">
                              <b>${esc(rq.docTitle || "Документ")}</b>
                              <span> · раздел «${esc(rq.section || "Общий")}»</span>
                              ${rq.scopeLabel ? `<span class="ta-scope-pill${rq.courseScope === "own" ? " is-own" : " is-dept"}">${esc(rq.scopeLabel)}</span>` : ""}
                            </div>
                            ${(rq.items && rq.items.length)
                              ? `<ul class="ta-req-list">${rq.items.map((it) => `<li>${esc(it)}</li>`).join("")}</ul>`
                              : (rq.excerpt ? `<div class="ta-rag-snip">${esc(rq.excerpt)}</div>` : "")}
                            <div class="ta-req-meta">
                              ${rq.deliverableFormat ? `<span><b>Формат:</b> ${esc(rq.deliverableFormat)}</span>` : ""}
                              ${rq.rubricSummary ? `<span><b>Шкала:</b> ${esc(rq.rubricSummary)}</span>` : ""}
                              <span><b>Срок:</b> ${esc(rq.deadline || "не задан в методичке")}</span>
                            </div>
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
                      <span class="ta-rag-badge">${esc(badgeTxt)}</span>
                    </span>
                    <span>Найдено: ${esc(String(sc.results.length))}</span>
                  </div>` : ""}
                  ${reqsHTML}
                  ${resultsBlockHTML}
                </div>`;
              })()
            : "";
          const taskReqsHTML = (!m.searchCard && Array.isArray(m.requirementsCard) && m.requirementsCard.length)
            ? `<div class="ta-req-box">
                <div class="ta-req-box-title">Найденные требования к заданию</div>
                ${m.requirementsCard.slice(0, 1).map((rq) => `<div class="ta-req-item">
                  <div class="ta-req-cite"><b>${esc(rq.docTitle || "")}</b><span> · раздел «${esc(rq.section || "")}»</span></div>
                  ${rq.rubricSummary ? `<div class="ta-req-meta"><span><b>Шкала:</b> ${esc(rq.rubricSummary)}</span>${rq.deliverableFormat ? `<span><b>Формат:</b> ${esc(rq.deliverableFormat)}</span>` : ""}</div>` : ""}
                </div>`).join("")}
              </div>`
            : "";
          const srcHTML = (!scReqs.length && !taskReqsHTML && m.sources && m.sources.length)
            ? `<div class="ta-msg-tags">${m.sources.map((s) => `<span class="ta-pill">${esc(s.docTitle || "")} · ${esc(s.section || "")}</span>`).join("")}</div>`
            : "";
          const proposalHTML = m.courseProposal ? renderCourseProposalCardHTML(m.courseProposal, msgIdx) : "";
          const publishHTML = m.publishProposal ? renderPublishProposalCardHTML(m.publishProposal, msgIdx) : "";
          const announcementHTML = m.announcementProposal ? renderAnnouncementCardHTML(m.announcementProposal, msgIdx) : "";
          const taskAskHTML = (m.taskPrompt && Array.isArray(m.taskPrompt.groups))
            ? `<div class="ta-task-choices">
                ${m.taskPrompt.groups.map((grp) => `
                  <button type="button" class="btn soft sm" data-a="ta-task-create" data-kind="practice" data-group="${esc(grp)}" data-topic="${esc(m.taskPrompt.topic || "")}">Задание · ${esc(grp)}</button>
                  <button type="button" class="btn ghost sm" data-a="ta-task-create" data-kind="homework" data-group="${esc(grp)}" data-topic="${esc(m.taskPrompt.topic || "")}">ДЗ · ${esc(grp)}</button>
                `).join("")}
                <button type="button" class="btn ghost sm ta-task-full" data-a="ta-task-create" data-kind="course" data-group="" data-topic="${esc(m.taskPrompt.topic || "")}">Дополнить ваш курс</button>
              </div>`
            : "";
          const goCourseHTML = m.canGoCourses
            ? `<div class="ta-msg-actions"><button type="button" class="btn sm" data-a="go" data-v="tutor-courses">Перейти в курс</button></div>`
            : "";
          const retryHTML = m.canRetryLocal
            ? `<div class="ta-msg-actions">
                <button type="button" class="btn soft sm" data-a="ta-retry-local" data-q="${esc(m.origQuery || "")}">Ответить локально</button>
                <button type="button" class="btn ghost sm" data-a="ta-quick-prompt" data-text="${esc(m.origQuery || "")}">Повторить</button>
              </div>`
            : "";
          const msgSpeakKey = String(m.id || m.traceId || `idx-${msgIdx}`);
          const isSpeaking = state.voiceSpeakingKey === msgSpeakKey;
          const aiCopyKey = `a:${msgSpeakKey}`;
          const isAiCopied = state.copiedMsgKey === aiCopyKey;
          const hasExportableText = Boolean(formatAssistantMsgExportText(m));
          const hideScheduleBody = Boolean(
            schedHTML && !searchHTML && !proposalHTML && !publishHTML && !announcementHTML && !draftJumpHTML && !presLink && !m.readOnlyBlocked
          );
          const hideReqFallbackBody = Boolean(searchHTML && isShortFallbackReqBody);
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
            ? renderActivityTraceHTML(m.activityTrace, { traceKey: msgSpeakKey, isStreaming: false })
            : "";
          return `<div class="ta-msg is-assistant">
            <div class="ta-msg-head">
              <span class="ta-msg-who">${sparkSvg}<span>${esc(m.modelLabel || modelDisp.name || "ИИ-ассистент")}</span></span>
              <span class="ta-msg-head-right">
                ${hasExportableText ? `<button type="button" class="ta-msg-act-btn${isAiCopied ? " is-copied" : ""}" data-a="ta-ai-copy" data-msg-idx="${msgIdx}" aria-label="Скопировать ответ" title="${isAiCopied ? "Скопировано" : "Скопировать"}">${isAiCopied ? checkSvg : copySvg}<span class="ta-btn-tip is-below is-right" role="tooltip">${isAiCopied ? "Скопировано" : "Скопировать"}</span></button>` : ""}
                <button type="button" class="ta-msg-speak-btn${isSpeaking ? " is-speaking" : ""}" data-a="ta-msg-speak" data-msg-idx="${msgIdx}" title="${isSpeaking ? "Остановить озвучку" : "Озвучить (SaluteSpeech)"}" aria-label="${isSpeaking ? "Остановить озвучку (SaluteSpeech)" : "Озвучить ответ (SaluteSpeech)"}">${speakSvg}<span class="ta-btn-tip is-below is-right" role="tooltip">${isSpeaking ? "Остановить озвучку" : "Озвучить"}</span></button>
              </span>
            </div>
            ${traceHTML}
            ${dshMetaHTML}
            ${bodyHTML}
            ${schedHTML}${searchHTML}${taskReqsHTML}${proposalHTML}${publishHTML}${announcementHTML}${taskAskHTML}${goCourseHTML}${toolsHTML}${srcHTML}${choicesHTML}${handoffHTML}${draftJumpHTML}${presLink}${retryHTML}
          </div>`;
        }).join("") + streamMsgHTML
      : `<div class="ta-welcome">
          <div class="ta-welcome-ico" aria-hidden="true">${sparkSvg}</div>
          <b>${isWorkMode ? "Какую задачу выполнить?" : "Чем помочь сегодня?"}</b>
          <span class="ta-welcome-sub">${isWorkMode ? "Черновики ДЗ, презентации PPTX, проверка работ и публикации" : "Вопросы, идеи и поиск по материалам"}</span>
        </div>`;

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
    const mobileModeSegHTML = buildModeSegHTML("ta-mode-seg-mobile", "ta-mode-seg ta-mode-seg-mobile");
    const inlineModeSegHTML = buildModeSegHTML("", "ta-mode-seg ta-mode-seg-inline");

    const modelsList = typeof getAvailableModels === "function" ? getAvailableModels() : AI_MODELS;
    const activeSub = (state.subscription && typeof state.subscription === "object") ? state.subscription : null;
    const activePlanId = String((activeSub && activeSub.planId) || "free").toLowerCase();
    const activePlanName = String((activeSub && activeSub.planName) || "Бесплатный");
    const activeModelObj = modelsList.find((m) => m.id === state.selectedModel && !m.locked)
      || modelsList.find((m) => m && !m.locked)
      || modelsList[0]
      || AI_MODELS[0];
    const slideCls = state.modelSlideDir === "forward" ? " is-slide-fwd" : (state.modelSlideDir === "back" ? " is-slide-back" : "");
    const limitsNoticePopoverHTML = (!state.limitsNoticeDismissed && (activePlanId === "free" || activePlanId === "start"))
      ? `<div class="ta-limits-notice" id="ta-limits-popover-notice" role="status">
          <span class="ta-limits-notice-ico" aria-hidden="true">${boltSvg}</span>
          <span class="ta-limits-notice-copy">
            <b>Лимитов больше, чем в ChatGPT, Claude и Gemini</b>
            <span>Без VPN · оплата картой РФ и СБП · от 490 ₽/мес</span>
          </span>
          <button type="button" class="ta-limits-close" data-a="ta-dismiss-limits-notice" title="Закрыть уведомление" aria-label="Закрыть уведомление">${closeMiniSvg}</button>
        </div>`
      : "";
    let popoverBodyHTML = "";
    if (state.modelMenuOpen && state.modelSubmenu === "thinking" && activeModelObj.hasThinking) {
      const tLevels = getModelThinkingLevels(activeModelObj);
      const curEffort = getModelEffort(activeModelObj);
      popoverBodyHTML = `<div class="ta-pop-view${slideCls}" id="ta-thinking-popover" role="group" aria-label="Усилие">
        <div class="ta-subpop-head">
          <button type="button" class="ta-subpop-back" data-a="ta-model-back">${chevLeftSvg}<span>Усилие</span></button>
          <span class="ta-subpop-ctx">${esc(activeModelObj.name)}</span>
        </div>
        <div class="ta-thinking-list" role="group" aria-label="Уровень рассуждения">
          ${tLevels.map((lvl) => {
            const isActiveLvl = curEffort === lvl;
            return `<button type="button" class="ta-thinking-opt${isActiveLvl ? " is-active" : ""}" data-a="ta-thinking-pick" data-level="${esc(lvl)}">
              <span>${esc(lvl)}</span>
              <span class="ta-model-opt-right">${isActiveLvl ? checkSvg : ""}</span>
            </button>`;
          }).join("")}
        </div>
      </div>`;
    } else if (state.modelMenuOpen && state.modelSubmenu === "usage") {
      const qData = (state.usage && state.usage.quota) || (activeSub && activeSub.quota) || null;
      const pct7d = qData && qData.remaining7dPct != null ? Number(qData.remaining7dPct) : 100;
      const pct5h = qData && qData.remaining5hPct != null ? Number(qData.remaining5hPct) : 100;
      const has5h = !(qData && qData.has5hLimit === false);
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
            <span class="ta-usage-sub">${has5h ? "5-часовое окно" : "Без ограничений"}</span>
          </div>
          <div class="ta-usage-meter">${has5h ? `<span class="ta-usage-val ta-num">${pct5h}%</span>${usageRingSvg(pct5h, "ok")}` : `<span class="ta-pill is-ok">Без лимита</span>`}</div>
        </div>
        <div class="ta-usage-row">
          <div class="ta-usage-copy">
            <span class="ta-usage-label">Недельный лимит</span>
            <span class="ta-usage-sub">Недельное окно</span>
          </div>
          <div class="ta-usage-meter"><span class="ta-usage-val ta-num">${pct7d}%</span>${usageRingSvg(pct7d, "ok")}</div>
        </div>
        <div class="ta-usage-row">
          <div class="ta-usage-copy">
            <span class="ta-usage-label">Контекстное окно</span>
            <span class="ta-usage-sub ta-num">${esc(formatTokenCount(ctxUsed))} из ${esc(formatTokenCount(ctxWin))} · ${esc(activeModelObj.name)}</span>
          </div>
          <div class="ta-usage-meter"><span class="ta-usage-val ta-num">${ctxPct}%</span>${usageRingSvg(ctxPct, "api")}</div>
        </div>
      </div>`;
    } else if (state.modelMenuOpen) {
      popoverBodyHTML = `<div class="ta-pop-view${slideCls}" id="ta-model-list-view">
        <div class="ta-model-sec-title">Модель</div>
        ${limitsNoticePopoverHTML}
        <div class="ta-model-list">
          ${modelsList.map((m) => {
            const isLocked = Boolean(m.locked);
            const isSel = !isLocked && activeModelObj.id === m.id;
            const subTxt = m.id === "gemini4-neon"
              ? state.thinkingEffort
              : (m.id === "orchestrator" ? `Gemini 4 Neon ${state.thinkingEffort}` : m.sub);
            const dotCls = m.tone ? `is-${m.tone}` : `is-${m.id}`;
            const extraBadge = (m.badge && m.badge !== "По умолчанию") ? m.badge : "";
            const rightSlot = isLocked
              ? `<span class="ta-model-lock-pill">${lockSvg}<span>${esc(m.requiredPlanLabel || "Подписка")}</span></span>`
              : `${extraBadge ? `<span class="ta-model-badge${extraBadge === "Бесплатно" ? " is-free" : ""}">${esc(extraBadge)}</span>` : ""}${isSel ? checkSvg : ""}${m.hasThinking ? chevRightSvg : ""}`;
            return `<button type="button" class="ta-model-opt${isSel ? " is-active" : ""}${isLocked ? " is-locked" : ""}" data-a="ta-model-pick" data-model="${esc(m.id)}"${isLocked ? ` data-locked="1" data-req-plan="${esc(m.requiredPlan || "start")}"` : ""}>
              <span class="ta-model-opt-main">
                <span class="ta-model-dot ${esc(dotCls)}" aria-hidden="true"></span>
                <b>${esc(m.name)}</b>
                ${subTxt ? `<span class="ta-model-opt-sub">${esc(subTxt)}</span>` : ""}
              </span>
              <span class="ta-model-opt-right">${rightSlot}</span>
            </button>`;
          }).join("")}
        </div>
        <div class="ta-model-sep"></div>
        <div class="ta-model-footer">
          <button type="button" class="ta-model-buy-btn${activePlanId !== "free" ? " is-manage" : ""}" data-a="ta-sub-open">
            <span>${activePlanId === "free" ? "Купить подписку" : `Подписка: ${esc(activePlanName)}`}</span>
            <span class="ta-model-buy-price">${activePlanId === "free" ? "от 490 ₽" : "Тарифы"}</span>
          </button>
          <button type="button" class="ta-model-usage-btn" data-a="ta-usage-toggle">
            <span class="ta-model-opt-main">${usageSvg}<span>Квота</span></span>
            <span class="ta-model-opt-right">${chevRightSvg}</span>
          </button>
        </div>
      </div>`;
    }

    const modelEnterCls = state.modelJustOpened ? " is-pop-enter" : "";
    state.modelJustOpened = false;
    const modelPopoverHTML = state.modelMenuOpen
      ? `<div class="ta-model-popover${modelEnterCls}" id="ta-model-popover" role="dialog" aria-label="Выбор модели">${popoverBodyHTML}</div>`
      : "";

    const permEnterCls = state.permJustOpened ? " is-pop-enter" : "";
    state.permJustOpened = false;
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
        </div>`
      : "";

    const workDrawerHTML = (state.mainMode === "work" && state.workToolOpen && state.workToolOpen !== "stand")
      ? `<section class="ta-panel ta-work-drawer" aria-label="Рабочая панель преподавателя"><div class="ta-row-between"><b class="small muted">Рабочая панель</b><button type="button" class="btn ghost sm" data-a="ta-work-drawer-close">Закрыть</button></div>${tabContent}</section>`
      : "";

    const pendingList = state.pendingFiles.length ? state.pendingFiles : (state.pendingFile ? [state.pendingFile] : []);
    const pendingRowHTML = pendingList.length
      ? `<div class="ta-ag-files-row">${pendingList.map((att, idx) => {
          if (att.kind === "image") {
            return `<div class="ta-ag-thumb-item" title="${esc(att.name)}">
              ${att.dataUrl ? `<img class="ta-ag-thumb-img" src="${esc(att.dataUrl)}" alt="${esc(att.name)}">` : `<span class="ta-ag-thumb-ph">Фото</span>`}
              <button type="button" class="ta-ag-thumb-x" data-a="ta-clear-file" data-idx="${idx}" aria-label="Убрать фото">×</button>
            </div>`;
          }
          return `<span class="ta-pill is-accent">${esc(att.name)} <button type="button" class="ta-x-btn" data-a="ta-clear-file" data-idx="${idx}" aria-label="Убрать файл">×</button></span>`;
        }).join("")}</div>`
      : "";

    const mentionItems = state.mentionMenuOpen ? filteredMentions(state.mentionQuery) : [];
    const mentionPopoverHTML = (state.mentionMenuOpen && mentionItems.length)
      ? `<div class="ta-mention-popover" id="ta-mention-popover" role="listbox" aria-label="Команды через @">
          <div class="ta-model-sec-title">Команды</div>
          <div class="ta-model-list">
            ${mentionItems.map((cmd, idx) => {
              const isAct = idx === state.mentionIdx;
              return `<button type="button" class="ta-mention-opt${isAct ? " is-active" : ""}" role="option" aria-selected="${isAct}" data-a="ta-mention-pick" data-token="${esc(cmd.token)}">
                <span class="ta-mention-ico" aria-hidden="true">${mentionIconFor(cmd.id)}</span>
                <span class="ta-mention-copy">
                  <span class="ta-mention-head"><b>${esc(cmd.label)}</b><span class="ta-mention-token">${esc(cmd.token)}</span></span>
                  <span class="ta-mention-desc">${esc(cmd.desc)}</span>
                </span>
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

    const limitsBannerHTML = (!state.limitsNoticeDismissed && !state.modelMenuOpen && activePlanId === "free")
      ? `<div class="ta-limits-bar" id="ta-limits-banner" role="status">
          <div class="ta-limits-bar-main">
            <span class="ta-limits-notice-ico" aria-hidden="true">${boltSvg}</span>
            <span class="ta-limits-bar-text"><b>Лимитов больше, чем в ChatGPT, Claude и Gemini</b> · без VPN и карты РФ</span>
          </div>
          <div class="ta-limits-bar-acts">
            <button type="button" class="ta-limits-cta-btn" data-a="ta-sub-open">Купить подписку</button>
            <button type="button" class="ta-limits-close" data-a="ta-dismiss-limits-notice" title="Закрыть уведомление" aria-label="Закрыть уведомление">${closeMiniSvg}</button>
          </div>
        </div>`
      : "";

    const activeProjectObj = isWorkMode && state.activeProjectId
      ? (state.data.workProjects || []).find((p) => p.id === state.activeProjectId) || null
      : null;
    const activeProjCourse = activeProjectObj && activeProjectObj.courseId
      ? (state.data.courses || []).find((c) => c.id === activeProjectObj.courseId) || null
      : null;
    const activeProjCourseTitle = activeProjCourse ? activeProjCourse.title : (activeProjectObj && activeProjectObj.courseId ? activeProjectObj.courseId : "");
    const isNewWorkChat = isWorkMode && !activeSessId && activeMsgs.length === 0 && !activeStreamMsg;
    const effEnvMode = isWorkMode
      ? ((activeProjectObj && activeProjectObj.sourceMode) || state.workEnvMode || "courses")
      : "courses";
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
          ${["courses", "remote"].map((mKey) => {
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
          ${(activeProjCourseTitle && effEnvMode === "courses") ? `<span class="ta-ctx-meta-chip" title="Привязанный курс">${railSvgs.book}<span>${esc(activeProjCourseTitle)}</span></span>` : ""}
          ${allCtxFiles.length ? `<span class="ta-ctx-anchor ta-ctx-files-anchor">${ctxFilesPopoverHTML}<button type="button" class="ta-ctx-meta-chip is-btn" data-a="ta-ctx-files-toggle" aria-expanded="${state.ctxFilesMenuOpen}" title="${esc(allCtxFiles.join(", "))}">${railSvgs.file}<span>${allCtxFiles.length} ${ruPlur(allCtxFiles.length, "файл", "файла", "файлов")}</span></button></span>` : ""}
        </div>`
      : "";

    const composerFormHTML = `<form class="ta-ag-composer" data-f="ta-chat-form">
        <div id="ta-cmd-hint-slot">${renderMentionHintHTML(state.chatInput)}</div>
        ${pendingRowHTML}
        <div class="ta-input-stage${hasInterim ? " has-interim" : ""}" id="ta-voice-stage">
          <div class="ta-input-mirror" id="ta-voice-mirror" aria-hidden="true">${hasInterim ? buildVoiceMirrorInnerHTML(state.chatInput, state.voiceInterim) : ""}</div>
          <textarea class="ta-ag-input" id="ta-chat-input" data-ta-input="chatInput" rows="1" placeholder="${chatInputPlaceholder(hasInterim)}"${state.busy ? " disabled" : ""}>${esc(state.chatInput)}</textarea>
        </div>
        <div class="ta-ag-bar">
          ${modelPopoverHTML}
          <div class="ta-ag-bar-left">
            <label class="ta-ag-icon-btn" title="Прикрепить фото или файл (.sql, .txt, .md, .csv)" aria-label="Прикрепить фото или файл">${plusSvg}<input type="file" id="ta-sql-file" accept="image/*,.sql,.txt,.md,.csv" multiple hidden></label>
            <button type="button" class="ta-ag-model-btn${state.modelMenuOpen ? " is-open" : ""}" data-a="ta-model-menu-toggle" aria-expanded="${state.modelMenuOpen}">
              <b>${esc(modelDisp.name)}</b>
              <span class="ta-ag-model-sub">${esc(modelDisp.sub)}</span>
              ${chevDownSvg}
            </button>
          </div>
          <div class="ta-ag-bar-right">
            ${state.mainMode === "work" ? `<span class="ta-ag-perm-anchor">${permPopoverHTML}<button type="button" class="ta-ag-mode-btn${state.permMode === "turbo" ? " is-turbo" : ""}${state.permMenuOpen ? " is-open" : ""}" data-a="ta-perm-menu-toggle" aria-expanded="${state.permMenuOpen}" title="Уровень автономности агента">${shieldSvg}<span>${esc(activePerm.name)}</span>${chevDownSvg}</button></span>` : ""}
            <button type="button" id="ta-voice-btn" class="ta-ag-icon-btn${state.listening ? " is-listening" : ""}${state.voiceBusy ? " is-busy" : ""}" data-a="ta-voice-toggle" aria-label="${micAriaLabel}" title="${micTitle}">${micBtnInner}</button>
            <button type="submit" class="ta-ag-send-btn${state.listening ? " is-voice-send" : ""}" aria-label="${state.listening ? "Остановить и отправить" : "Отправить"}" title="${state.listening ? "Остановить и отправить" : "Отправить"}"${state.busy ? " disabled" : ""}>${arrowRightSvg}${sendTipHTML}</button>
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

    const composerBlockHTML = `<div class="ta-ag-composer-wrap">
      ${limitsBannerHTML}
      ${mentionPopoverHTML}
      ${isNewWorkChat ? `<div class="ta-ag-composer-shell">${workCtxBarHTML}${composerFormHTML}</div>` : composerFormHTML}
    </div>`;

    const topNavHTML = standalone
      ? `<div class="ta-top-row"><button type="button" class="btn ghost sm ta-back-cab-btn" data-a="auth-guest">← В кабинет</button>${mobileModeSegHTML}</div>`
      : mobileModeSegHTML;

    const workStatusLabel = activeSessObj
      ? (activeSessObj.status === "awaiting_approval"
        ? "Ждёт подтверждения"
        : (activeSessObj.status === "completed" ? "Завершена" : "Активна"))
      : "Агент";
    const statusBadgeHTML = isWorkMode
      ? `<span class="ta-session-badge${activeSessObj && activeSessObj.status === "awaiting_approval" ? " is-warn" : ""}">${esc(workStatusLabel)}</span>`
      : "";
    const railToggleLabel = isWorkMode ? "Проекты" : "Чаты";
    const railToggleSvg = railSvgs.panel;
    const isMobileVp = typeof window !== "undefined" && window.innerWidth < 960;
    const railIsOpen = isMobileVp ? !!state.mobileRailOpen : !state.railCollapsed;
    const railHTML = isWorkMode
      ? renderProjectsRailHTML(sessionsList, activeSessId, modeSegHTML)
      : renderChatsRailHTML(sessionsList, activeSessId, modeSegHTML);

    const sessionBarHTML = `<div class="ta-session-bar">
      <div class="ta-session-bar-left">
        <button type="button" class="ta-rail-toggle-btn${railIsOpen ? " is-open" : ""}" id="ta-rail-toggle" data-a="ta-rail-toggle" aria-expanded="${railIsOpen}" title="${isWorkMode ? "Показать или скрыть проекты" : "Показать или скрыть чаты"}">
          ${railToggleSvg}
          <span class="ta-rail-toggle-label">${railToggleLabel}</span>
        </button>
        ${inlineModeSegHTML}
      </div>
      <div class="ta-session-bar-right">
        ${statusBadgeHTML}
      </div>
    </div>`;

    const railW = clampRailWidth(state.railWidth || TA.RAIL_WIDTH_DEFAULT || 272, 0);

    const fallbackPlans = [
      {
        id: "start",
        name: "Старт",
        priceRub: 490,
        priceFormatted: "490 ₽",
        periodLabel: "в месяц",
        badge: "1× лимиты",
        popular: false,
        tagline: "Все модели, кроме Claude Fable 5.2 и GPT-6 Astra",
        features: [
          "Все модели, кроме Fable и Astra (Opus 5.5, Sonnet 5.5, Sol, DeepSeek V4 Pro, Gemini 3 Flash и быстрые)",
          "Базовые 5ч и недельные лимиты (1×)",
          "Песочница «Работа» + экспорт PPTX и автопроверка ДЗ",
          "Оплата картой РФ и СБП, работает без VPN"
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
        tagline: "Все 13 моделей и в 5 раз больше лимитов, чем за 490 ₽",
        features: [
          "Все 13 моделей, включая Claude Fable 5.2 и GPT-6 Astra",
          "В 5 раз больше лимитов (5ч и неделя), чем за 490 ₽",
          "Лимитов больше, чем в ChatGPT Plus, Claude Pro и Gemini за $20",
          "Песочница «Работа» + экспорт PPTX и автопроверка ДЗ · без VPN"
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
        tagline: "Лимитов в 25× больше от 490 ₽ (5× от 1 990 ₽) и нет 5ч лимитов",
        features: [
          "Все 13 моделей, включая Claude Fable 5.2 и GPT-6 Astra",
          "Лимитов в 25 раз больше, чем за 490 ₽ (и в 5 раз больше, чем за 1 990 ₽)",
          "Нет 5-часовых лимитов — только большой недельный запас",
          "Песочница «Работа» + экспорт PPTX и автопроверка ДЗ · без VPN"
        ]
      }
    ];
    const modalPlans = (Array.isArray(state.subscriptionPlans) && state.subscriptionPlans.length)
      ? state.subscriptionPlans
      : fallbackPlans;
    const subDemoEnabled = !(cfg && cfg.subscriptionDemoEnabled === false);
    const subModalHTML = state.subModalOpen
      ? `<div class="ta-sub-backdrop" id="ta-sub-backdrop" data-a="ta-sub-close">
          <div class="ta-sub-modal" id="ta-sub-modal" role="dialog" aria-modal="true" aria-labelledby="ta-sub-modal-title" data-a="ta-sub-stay">
            <div class="ta-sub-head">
              <div class="ta-sub-title-wrap">
                <span class="ta-sub-kicker">${boltSvg}<span>Работает в РФ без VPN · Карты МИР и СБП</span></span>
                <h2 id="ta-sub-modal-title">Выберите подписку на все модели ИИ</h2>
                <p class="ta-sub-sub">Лимитов больше, чем в ChatGPT Plus, Claude Pro и Gemini Advanced за $20 — благодаря умному кэшированию контекста. GigaChat 3 остаётся бесплатным всегда.</p>
              </div>
              <button type="button" class="ta-sub-close-btn" data-a="ta-sub-close" aria-label="Закрыть окно подписки" title="Закрыть">${closeMiniSvg}</button>
            </div>
            <div class="ta-sub-grid">
              ${modalPlans.map((p) => {
                const isCur = activePlanId === p.id;
                const isHl = !isCur && (state.subHighlightPlan ? state.subHighlightPlan === p.id : Boolean(p.popular));
                const isBusy = state.subBusyPlanId === p.id;
                const cardCls = `ta-sub-card${p.popular ? " is-popular" : ""}${isHl ? " is-highlight" : ""}${isCur ? " is-current" : ""}`;
                const badgeTxt = isCur ? "Активный тариф" : (p.badge || "");
                const btnLabel = isBusy
                  ? "Оформление…"
                  : (isCur ? "Текущий тариф" : `Купить за ${p.priceFormatted || `${p.priceRub} ₽`}`);
                return `<article class="${cardCls}">
                  <div class="ta-sub-card-top">
                    <span class="ta-sub-card-name">${esc(p.name)}</span>
                    ${badgeTxt ? `<span class="ta-sub-card-badge">${esc(badgeTxt)}</span>` : ""}
                  </div>
                  <div class="ta-sub-price-row">
                    <span class="ta-sub-price">${esc(p.priceFormatted || `${p.priceRub} ₽`)}</span>
                    <span class="ta-sub-period">/ ${esc(p.periodLabel || "в месяц")}</span>
                  </div>
                  <div class="ta-sub-tagline">${esc(p.tagline || "")}</div>
                  <ul class="ta-sub-features">
                    ${(Array.isArray(p.features) ? p.features : []).map((ft) => `<li>${checkSvg}<span>${esc(ft)}</span></li>`).join("")}
                  </ul>
                  <button type="button" class="ta-sub-buy-btn" data-a="ta-sub-buy" data-plan="${esc(p.id)}"${(isCur || Boolean(state.subBusyPlanId)) ? " disabled" : ""}>${esc(btnLabel)}</button>
                </article>`;
              }).join("")}
            </div>
            <div class="ta-sub-foot">
              <span>Бесплатно и на всех тарифах: <b>GigaChat 3 (0 ₽)</b>, песочница «Работа», экспорт PPTX и автопроверка ДЗ.</span>
              ${(subDemoEnabled && activePlanId !== "free")
                ? `<button type="button" class="ta-sub-free-reset" data-a="ta-sub-buy" data-plan="free"${state.subBusyPlanId ? " disabled" : ""}>Вернуться на Бесплатный (демо)</button>`
                : ""}
            </div>
          </div>
        </div>`
      : "";

    return `<section class="ta-shell" id="ta-workspace" data-mode="${esc(state.mainMode)}">
      <h1 class="sr">Помощник преподавателя вуза</h1>
      ${topNavHTML}
      ${standBar}
      ${workDrawerHTML}
      <div class="ta-workspace-body${state.railCollapsed ? " is-collapsed" : ""}" id="ta-workspace-body" style="--ta-rail-w:${railW}px">
        <div class="ta-rail-backdrop${state.mobileRailOpen ? " is-open" : ""}" data-a="ta-rail-close"></div>
        <aside class="ta-entity-rail${state.mobileRailOpen ? " is-open" : ""}" id="ta-entity-rail" aria-label="${railToggleLabel}">
          ${railHTML}
        </aside>
        <div class="ta-rail-resizer" id="ta-rail-resizer" role="separator" aria-orientation="vertical" aria-label="Изменить ширину панели чатов и проектов" aria-valuemin="216" aria-valuemax="460" aria-valuenow="${railW}" tabindex="0" title="Потяните, чтобы изменить ширину (двойной клик — сбросить)"></div>
        <section class="ta-open-chat" aria-label="Чат с ИИ-агентом">
          ${sessionBarHTML}
          ${state.selectedCourse ? `<div class="ta-course-pill-row"><span class="ta-pill is-accent">Курс: ${esc(state.selectedCourse)}</span></div>` : ""}
          <div class="ta-chat-log" id="ta-chat-log" data-chat-key="${esc(`${state.mainMode}:${activeSessId || "new"}`)}" data-msg-count="${activeMsgs.length}" data-busy="${state.busy ? "1" : "0"}"><div class="ta-chat-inner">${chatHTML}</div></div>
          ${composerBlockHTML}
        </section>
      </div>
      ${subModalHTML}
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
            requirementsCard: assistantMsg.requirementsCard || null,
            triggeredCommand: assistantMsg.triggeredCommand || "",
            triggeredAuto: !!assistantMsg.triggeredAuto,
            canGoCourses: !!assistantMsg.canGoCourses
          }
        })
      });
      if (res && res.session && res.session.id) {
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

  function formatElapsedDuration(ms) {
    const totalSec = Math.max(0, Math.floor((Number(ms) || 0) / 1000));
    if (totalSec < 60) return `${totalSec}с`;
    const mins = Math.floor(totalSec / 60);
    const secs = totalSec % 60;
    return secs > 0 ? `${mins}м ${secs < 10 ? "0" : ""}${secs}с` : `${mins}м`;
  }

  function traceFileBadgeHTML(ext, file) {
    const rawExt = String(ext || "").toLowerCase();
    const fLow = String(file || "").toLowerCase();
    const e = rawExt || (fLow.includes(".") ? fLow.split(".").pop() : "");
    if (!e && !fLow) return "";
    const map = {
      css: { txt: "{ }", cls: "is-css" },
      scss: { txt: "{ }", cls: "is-css" },
      js: { txt: "JS", cls: "is-js" },
      mjs: { txt: "JS", cls: "is-js" },
      jsx: { txt: "JSX", cls: "is-js" },
      ts: { txt: "TS", cls: "is-ts" },
      tsx: { txt: "TS", cls: "is-ts" },
      py: { txt: "PY", cls: "is-py" },
      sql: { txt: "SQL", cls: "is-sql" },
      md: { txt: "MD", cls: "is-md" },
      json: { txt: "{}", cls: "is-json" },
      html: { txt: "<>", cls: "is-html" },
      pptx: { txt: "PPT", cls: "is-pptx" },
      pdf: { txt: "PDF", cls: "is-pptx" }
    };
    const badge = map[e] || { txt: e ? e.slice(0, 3).toUpperCase() : "F", cls: "is-generic" };
    return `<span class="ta-tr-lang ${badge.cls}" aria-hidden="true">${esc(badge.txt)}</span>`;
  }

  function traceCheckIconHTML(status) {
    if (status === "done") {
      return `<span class="ta-tr-chk-ico is-done" aria-hidden="true"><svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="8" cy="8" r="6"/><path d="M5.4 8.2l1.7 1.7 3.5-3.6"/></svg></span>`;
    }
    if (status === "in_progress") {
      return `<span class="ta-tr-chk-ico is-busy" aria-hidden="true"><i></i><i></i><i></i><i></i></span>`;
    }
    if (status === "error") {
      return `<span class="ta-tr-chk-ico is-err" aria-hidden="true"><svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><circle cx="8" cy="8" r="6"/><path d="M8 5v3.5M8 11h.01"/></svg></span>`;
    }
    return `<span class="ta-tr-chk-ico is-pend" aria-hidden="true"><svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="8" cy="8" r="6"/></svg></span>`;
  }

  function renderActivityTraceHTML(trace, opts) {
    const o = opts || {};
    const isStreaming = Boolean(o.isStreaming);
    const traceKey = String(o.traceKey || "msg");
    const openMap = state.traceOpenMap || (state.traceOpenMap = {});
    const diffOpenMap = state.traceDiffOpenMap || (state.traceDiffOpenMap = {});
    const steps = Array.isArray(trace && trace.steps) ? trace.steps : [];
    const checklist = Array.isArray(trace && trace.checklist) ? trace.checklist : [];
    const isOpen = (traceKey in openMap) ? Boolean(openMap[traceKey]) : isStreaming;

    const elapsedMs = isStreaming
      ? Math.max(0, Date.now() - (Number(o.startedAt) || Date.now()))
      : Math.max(1, Number((trace && trace.durationMs) || 1000));
    const elapsedText = formatElapsedDuration(elapsedMs);
    const headTitle = isStreaming
      ? String(o.statusLabel || "Думаю…")
      : `Выполнено за ${elapsedText}`;
    const metaCount = (!isStreaming && steps.length)
      ? `<span class="ta-tr-count">· ${steps.length} ${ruPlur(steps.length, "шаг", "шага", "шагов")}</span>`
      : "";
    const chevSvg = `<svg class="ta-tr-chev" viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 4l4 4-4 4"/></svg>`;

    const stepsHTML = (isOpen && steps.length)
      ? `<div class="ta-tr-steps" role="list">${steps.map((st, idx) => {
          const stId = String((st && st.id) || `s-${idx}`);
          const stStatus = String((st && st.status) || "done");
          const stCls = stStatus === "running" ? "is-running" : (stStatus === "error" ? "is-error" : "is-done");
          const diffArr = Array.isArray(st && st.diff) ? st.diff : [];
          const diffKey = `${traceKey}:${stId}`;
          const isDiffOpen = diffArr.length > 0 && ((diffKey in diffOpenMap) ? Boolean(diffOpenMap[diffKey]) : isStreaming);
          const badgeHTML = traceFileBadgeHTML(st && st.ext, st && st.file);
          const targetTxt = String((st && (st.target || st.file)) || "");
          const lineTxt = String((st && st.lineRange) || "");
          const sumTxt = String((st && st.summary) || "");
          const added = Number((st && st.added) || 0);
          const removed = Number((st && st.removed) || 0);
          const statHTML = (added > 0 || removed > 0)
            ? `<span class="ta-tr-diff-stat">${added > 0 ? `<span class="is-add">+${added}</span>` : ""}${removed > 0 ? `<span class="is-del">-${removed}</span>` : ""}</span>`
            : "";
          const diffBtnHTML = diffArr.length
            ? `<button type="button" class="ta-tr-diff-btn" data-a="ta-trace-diff-toggle" data-diff-key="${esc(diffKey)}" aria-expanded="${isDiffOpen}">${isDiffOpen ? "Скрыть diff" : "Изменения"} ${chevSvg}</button>`
            : "";
          const diffBoxHTML = isDiffOpen
            ? `<div class="ta-tr-diff-box">${diffArr.map((dl) => {
                const tp = String((dl && dl.t) || "ctx");
                const lnCls = tp === "add" ? "is-add" : (tp === "del" ? "is-del" : (tp === "hunk" ? "is-hunk" : "is-ctx"));
                const sig = tp === "add" ? "+" : (tp === "del" ? "-" : (tp === "hunk" ? " " : " "));
                return `<div class="ta-tr-diff-line ${lnCls}"><span class="ta-tr-diff-sig" aria-hidden="true">${sig}</span><span class="ta-tr-diff-code">${esc(String((dl && dl.s) || ""))}</span></div>`;
              }).join("")}</div>`
            : "";
          return `<div class="ta-tr-step ${stCls}" role="listitem">
            <div class="ta-tr-step-row">
              <span class="ta-tr-verb">${esc(String((st && st.title) || "Шаг"))}</span>
              ${badgeHTML}
              ${targetTxt ? `<span class="ta-tr-target">${esc(targetTxt)}</span>` : ""}
              ${lineTxt ? `<span class="ta-tr-lines">${esc(lineTxt)}</span>` : ""}
              ${sumTxt ? `<span class="ta-tr-sum">${esc(sumTxt)}</span>` : ""}
              ${statHTML}
              ${stStatus === "running" ? `<span class="ta-tr-step-dot" aria-hidden="true"></span>` : ""}
              ${diffBtnHTML}
            </div>
            ${diffBoxHTML}
          </div>`;
        }).join("")}</div>`
      : "";

    const showChecklist = checklist.length > 0 && (isStreaming || isOpen);
    const checklistHTML = showChecklist
      ? `<div class="ta-tr-checklist" role="list" aria-label="Этапы выполнения">${checklist.map((item) => {
          const st = String((item && item.status) || "pending");
          const itemCls = st === "done" ? "is-done" : (st === "in_progress" ? "is-busy" : (st === "error" ? "is-err" : "is-pend"));
          return `<div class="ta-tr-chk-item ${itemCls}" role="listitem">${traceCheckIconHTML(st)}<span>${esc(String((item && item.title) || ""))}</span></div>`;
        }).join("")}</div>`
      : "";

    return `<div class="ta-tr-panel${isStreaming ? " is-live" : ""}${isOpen ? " is-open" : ""}" data-trace-key="${esc(traceKey)}">
      <button type="button" class="ta-tr-head" data-a="ta-trace-toggle" data-trace-key="${esc(traceKey)}" aria-expanded="${isOpen}">
        <span class="ta-tr-head-title">${esc(headTitle)}</span>
        ${metaCount}
        ${isStreaming ? `<span class="ta-tr-time" id="ta-stream-elapsed">${esc(elapsedText)}</span>` : ""}
        ${chevSvg}
      </button>
      ${isStreaming ? `<div class="ta-tr-progress" aria-hidden="true"></div>` : ""}
      ${stepsHTML}
      ${checklistHTML}
    </div>`;
  }

  function renderStreamBubbleInnerHTML(sm) {
    if (!sm) return "";
    const panelHTML = renderActivityTraceHTML(
      { steps: sm.steps || [], checklist: sm.checklist || [] },
      {
        traceKey: "stream",
        isStreaming: true,
        statusLabel: sm.statusLabel || "Думаю…",
        startedAt: sm.startedAt || Date.now()
      }
    );
    const text = String(sm.content || "");
    if (text) {
      return `${panelHTML}<div class="ta-tr-stream-answer">${renderAssistantMarkdownHTML(text)}<span class="ta-stream-caret" aria-hidden="true"></span></div>`;
    }
    return panelHTML;
  }

  let _streamPaintRaf = 0;
  let _streamPendingStick = false;
  let _streamTimerId = 0;
  function stopStreamTimer() {
    if (_streamTimerId && typeof clearInterval === "function") {
      clearInterval(_streamTimerId);
    }
    _streamTimerId = 0;
  }
  function startStreamTimer() {
    stopStreamTimer();
    if (typeof setInterval !== "function") return;
    _streamTimerId = setInterval(() => {
      if (!state.streamMsg) {
        stopStreamTimer();
        return;
      }
      if (typeof document === "undefined" || typeof document.getElementById !== "function") return;
      const el = document.getElementById("ta-stream-elapsed");
      if (el) {
        el.textContent = formatElapsedDuration(Date.now() - (Number(state.streamMsg.startedAt) || Date.now()));
      }
    }, 1000);
  }
  function cancelPendingStreamPaint() {
    stopStreamTimer();
    if (_streamPaintRaf && typeof cancelAnimationFrame === "function") {
      cancelAnimationFrame(_streamPaintRaf);
    }
    _streamPaintRaf = 0;
    _streamPendingStick = false;
  }
  function flushStreamBubbleDom() {
    _streamPaintRaf = 0;
    const stick = _streamPendingStick;
    _streamPendingStick = false;
    if (typeof document === "undefined" || typeof document.getElementById !== "function") return;
    const bodyEl = document.getElementById("ta-stream-msg-body");
    if (!bodyEl || !state.streamMsg) return;
    const logEl = document.getElementById("ta-chat-log");
    const wasNearBottom = logEl
      ? ((Number(logEl.scrollHeight) || 0) - (Number(logEl.clientHeight) || 0) - (Number(logEl.scrollTop) || 0)) <= 96
      : false;
    bodyEl.innerHTML = renderStreamBubbleInnerHTML(state.streamMsg);
    if (logEl && (stick || wasNearBottom)) {
      logEl.scrollTop = Number(logEl.scrollHeight) || 0;
    }
  }
  function patchStreamBubbleDom(shouldStickBottom, immediate) {
    if (shouldStickBottom) _streamPendingStick = true;
    if (immediate || typeof requestAnimationFrame !== "function") {
      flushStreamBubbleDom();
      return;
    }
    if (!_streamPaintRaf) {
      _streamPaintRaf = requestAnimationFrame(flushStreamBubbleDom);
    }
  }

  async function streamSessionMessage(url, payload, callbacks) {
    if (typeof fetch !== "function") return null;
    const resp = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
        "X-Teacher-Agent-Scope": activeScope()
      },
      body: JSON.stringify(payload || {})
    });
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
      } else if (evtName === "delta" && callbacks && typeof callbacks.onDelta === "function") {
        callbacks.onDelta(obj);
      } else if (evtName === "done") {
        donePayload = obj;
        if (callbacks && typeof callbacks.onDone === "function") callbacks.onDone(obj);
      } else if (evtName === "error") {
        throw new Error((obj && obj.error) || "Ошибка потоковой генерации.");
      }
    };
    while (true) {
      const step = await reader.read();
      if (step.done) break;
      buf += decoder.decode(step.value, { stream: true });
      let match;
      while ((match = /\r?\n\r?\n/.exec(buf)) !== null) {
        const frame = buf.slice(0, match.index);
        buf = buf.slice(match.index + match[0].length);
        if (frame.trim()) handleFrame(frame);
      }
    }
    buf += decoder.decode();
    if (buf.trim()) handleFrame(buf);
    return donePayload;
  }

  async function sendChat(text, extra) {
    const clean = String(text || "").trim();
    const pendingList = state.pendingFiles.length ? state.pendingFiles.slice() : (state.pendingFile ? [state.pendingFile] : []);
    if (!clean && !pendingList.length) return;
    const readyWaiters = pendingList.map((a) => a && a._readyPromise).filter(Boolean);
    if (readyWaiters.length) {
      await Promise.all(readyWaiters.map((p) => p.catch(() => null)));
    }
    const shown = clean || (pendingList[0].kind === "image"
      ? `Фото: ${pendingList.map((a) => a.name).join(", ")}`
      : `Проверь работу ${pendingList[0].name}`);
    const isWork = activeSessionMode() === "work";
    const targetMessages = isWork ? state.workMessages : state.chatMessages;
    state.messages = targetMessages;
    const useForceLocal = Boolean((extra && extra.forceLocal) || state.forceLocal);
    const md = activeModelDisplay();
    const modelLabel = `${md.name}${md.sub ? " · " + md.sub : ""}`;
    const textFile = pendingList.find((a) => a.kind !== "image") || null;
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
    state.mentionMenuOpen = false;
    state.mentionQuery = "";
    state.mentionIdx = 0;
    state.permMenuOpen = false;
    state.sessionMenuOpen = false;
    closeWorkPopovers();
    if (!(extra && extra.skipUserBubble)) {
      targetMessages.push({
        role: "user",
        content: shown,
        createdAt: new Date().toISOString(),
        attachments: pendingList.map((a) => ({ name: a.name, kind: a.kind, dataUrl: a.dataUrl || "" }))
      });
    }
    state.pendingChatScroll = "bottom";
    state.pendingFiles = [];
    state.pendingFile = null;
    state.chatInput = "";
    state.activeMentionHint = "";
    state.dismissedMentionHint = "";
    if (isWork) state.workDraftInput = "";
    else state.chatDraftInput = "";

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
        scheduleCard: schedOut.scheduleCard
      };
      targetMessages.push(aMsg);
      renderApp();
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
          courseProposal: searchOut.courseProposal || null
        };
        targetMessages.push(aMsg);
        renderApp();
        persistLocalSessionEntry(isWork, shown, aMsg, modelLabel, pendingList);
        return;
      }
      state.busy = true;
      renderApp();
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
              courseProposal: ragRes.proposal || null
            }
          : (() => {
              const fb = buildSearchReply(clean);
              return { role: "assistant", content: fb.content, modelLabel, triggeredCommand: "@поиск", triggeredAuto: !!detCmd.auto, searchCard: fb.searchCard || null, courseProposal: fb.courseProposal || null };
            })();
        targetMessages.push(aMsg);
        await persistLocalSessionEntry(isWork, shown, aMsg, modelLabel, pendingList);
      } catch (err) {
        const fb = buildSearchReply(clean);
        const aMsg = { role: "assistant", content: fb.content, modelLabel, triggeredCommand: "@поиск", triggeredAuto: !!detCmd.auto, searchCard: fb.searchCard || null, courseProposal: fb.courseProposal || null };
        targetMessages.push(aMsg);
        persistLocalSessionEntry(isWork, shown, aMsg, modelLabel, pendingList);
      } finally {
        state.busy = false;
        renderApp();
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
          courseProposal: locTask.proposal
        };
        targetMessages.push(aMsg);
        renderApp();
        return;
      }
      state.busy = true;
      renderApp();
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
              courseProposal: tpRes.proposal
            }
          : (() => {
              const fb = buildTaskProposalLocal(clean);
              return { role: "assistant", content: fb.content, modelLabel, triggeredCommand: "@задание", triggeredAuto: !!detCmd.auto, requirementsCard: fb.requirements || [], courseProposal: fb.proposal };
            })();
        targetMessages.push(aMsg);
        await persistLocalSessionEntry(isWork, shown, aMsg, modelLabel, pendingList);
      } catch (err) {
        const fb = buildTaskProposalLocal(clean);
        const aMsg = { role: "assistant", content: fb.content, modelLabel, triggeredCommand: "@задание", triggeredAuto: !!detCmd.auto, requirementsCard: fb.requirements || [], courseProposal: fb.proposal };
        targetMessages.push(aMsg);
        persistLocalSessionEntry(isWork, shown, aMsg, modelLabel, pendingList);
      } finally {
        state.busy = false;
        state.pendingChatScroll = "bottom";
        renderApp();
      }
      return;
    }

    const sid = (isWork ? state.activeWorkSessionId : state.activeChatSessionId) || "new";
    const safeAttMeta = pendingList.map((a) => ({ name: a.name, kind: a.kind }));
    const modelsCat = typeof getAvailableModels === "function" ? getAvailableModels() : AI_MODELS;
    const curModelObj = modelsCat.find((m) => m && m.id === state.selectedModel) || null;
    const wireEffort = curModelObj && curModelObj.hasThinking ? effortToWire(getModelEffort(curModelObj)) : "";
    const canStreamTurn = Boolean(
      !(isWork && textFile && textFile.rawFile && !attachmentImages.length && typeof FormData !== "undefined") &&
      typeof fetch === "function" &&
      typeof TextDecoder !== "undefined" &&
      typeof ReadableStream !== "undefined"
    );

    state.busy = true;
    if (canStreamTurn) {
      state.traceOpenMap = state.traceOpenMap || {};
      state.traceOpenMap.stream = true;
      state.streamMsg = {
        mode: isWork ? "work" : "chat",
        sessionId: sid,
        modelLabel: useForceLocal ? "Локально" : modelLabel,
        statusLabel: "Думаю…",
        startedAt: Date.now(),
        steps: [],
        checklist: [],
        content: ""
      };
      startStreamTimer();
    } else {
      state.streamMsg = null;
    }
    state.pendingChatScroll = "bottom";
    renderApp();
    try {
      let res;
      const syncStreamSessId = (ev) => {
        if (ev && ev.sessionId && sid === "new") {
          if (isWork) {
            state.activeWorkSessionId = ev.sessionId;
            state.workNewBlank = false;
          } else {
            state.activeChatSessionId = ev.sessionId;
            state.chatNewBlank = false;
          }
        }
      };
      const onStreamStatus = (ev) => {
        if (!state.streamMsg) return;
        if (ev && ev.label) state.streamMsg.statusLabel = String(ev.label);
        syncStreamSessId(ev);
        patchStreamBubbleDom(false, true);
      };
      const onStreamStep = (ev) => {
        if (!state.streamMsg) return;
        syncStreamSessId(ev);
        const st = ev && ev.step && typeof ev.step === "object" ? ev.step : null;
        if (!st) return;
        const steps = Array.isArray(state.streamMsg.steps) ? state.streamMsg.steps : (state.streamMsg.steps = []);
        const stId = String(st.id || `s-${steps.length + 1}`);
        const idx = steps.findIndex((x) => x && x.id === stId);
        if (idx >= 0) steps[idx] = st;
        else if (steps.length < 24) steps.push(st);
        if (st.label && st.status === "running") {
          state.streamMsg.statusLabel = String(st.label);
        }
        if (Array.isArray(st.diff) && st.diff.length) {
          state.traceDiffOpenMap = state.traceDiffOpenMap || {};
          const dk = `stream:${stId}`;
          if (!(dk in state.traceDiffOpenMap)) state.traceDiffOpenMap[dk] = true;
        }
        patchStreamBubbleDom(false, true);
      };
      const onStreamChecklist = (ev) => {
        if (!state.streamMsg) return;
        syncStreamSessId(ev);
        if (ev && Array.isArray(ev.items)) {
          state.streamMsg.checklist = ev.items.slice(0, 12);
          patchStreamBubbleDom(false, true);
        }
      };
      const onStreamDelta = (ev) => {
        if (!state.streamMsg) return;
        const piece = ev && ev.text != null ? String(ev.text) : "";
        if (!piece) return;
        state.streamMsg.content = String(state.streamMsg.content || "") + piece;
        patchStreamBubbleDom(false, false);
      };
      if (isWork) {
        if (textFile && textFile.rawFile && !attachmentImages.length && typeof FormData !== "undefined") {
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
              { onStatus: onStreamStatus, onStep: onStreamStep, onChecklist: onStreamChecklist, onDelta: onStreamDelta }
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
            { onStatus: onStreamStatus, onStep: onStreamStep, onChecklist: onStreamChecklist, onDelta: onStreamDelta }
          );
        } else {
          res = await apiCall(`/api/teacher-agent/chat-sessions/${encodeURIComponent(sid)}/messages`, {
            method: "POST",
            body: JSON.stringify(chatBody)
          });
        }
      }

      cancelPendingStreamPaint();
      state.streamMsg = null;
      const logElBeforeDone = (typeof document !== "undefined" && typeof document.getElementById === "function")
        ? document.getElementById("ta-chat-log")
        : null;
      const wasNearBottomDone = logElBeforeDone
        ? ((Number(logElBeforeDone.scrollHeight) || 0) - (Number(logElBeforeDone.clientHeight) || 0) - (Number(logElBeforeDone.scrollTop) || 0)) <= 96
        : true;

      if (res && res.session && res.session.id) {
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
      }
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
        const replyText = String((res && (res.reply || res.error)) || "Готово.");
        const isTimeout = /таймаут|timeout|GigaChat|ошибка запроса/i.test(replyText) && (!res || res.ok === false || /Повторите запрос/i.test(replyText));
        const hasDraft = Boolean(res && (res.draft || res.preview));
        targetMessages.push({
          role: "assistant",
          content: replyText,
          modelLabel: useForceLocal ? "Локально" : modelLabel,
          toolsCalled: (res && res.toolsCalled) || [],
          sources: (res && res.sources) || [],
          scheduleCard: (res && res.scheduleCard) || null,
          searchCard: (res && res.searchCard) || null,
          requirementsCard: (res && Array.isArray(res.requirementsCard)) ? res.requirementsCard : null,
          courseProposal: (res && res.courseProposal) || null,
          publishProposal: (res && res.publishProposal) || null,
          announcementProposal: (res && res.announcementProposal) || null,
          triggeredCommand: (res && res.triggeredCommand) || "",
          triggeredAuto: Boolean(res && res.triggeredAuto),
          toolRouter: (res && res.toolRouter) || "",
          routerDecision: (res && res.routerDecision) || null,
          courseChoices: (res && res.courseChoices) || [],
          presentation: (res && res.presentation) || null,
          hasDraft,
          traceId: res && res.traceId,
          origQuery: shown,
          canRetryLocal: isTimeout && !useForceLocal,
          readOnlyBlocked: Boolean(res && res.readOnlyBlocked),
          suggestedMode: (res && res.suggestedMode) || null,
          activityTrace: (res && res.activityTrace) || null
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
      state.busy = false;
      state.pendingChatScroll = wasNearBottomDone ? "bottom" : "";
      renderApp();
      await refreshState();
      if (state.voiceAutoSpeak) {
        const refreshedList = getActiveMessages();
        const lastMsg = refreshedList.length ? refreshedList[refreshedList.length - 1] : null;
        if (lastMsg && lastMsg.role === "assistant" && lastMsg.content) {
          const lastKey = String(lastMsg.id || lastMsg.traceId || `idx-${refreshedList.length - 1}`);
          speakTextWithSaluteSpeech(lastMsg.content, lastKey);
        }
      }
    } catch (err) {
      cancelPendingStreamPaint();
      state.streamMsg = null;
      if (err && err.status === 402 && err.detail && typeof err.detail === "object" && err.detail.code === "subscription_required") {
        state.subHighlightPlan = err.detail.requiredPlan || "pro";
        state.subModalOpen = true;
        notify(err.message || "Выберите тариф подписки для этой модели.");
      }
      targetMessages.push({
        role: "assistant",
        content: (err && err.status === 402)
          ? (err.message || "Эта модель доступна по подписке.")
          : ("Ошибка запроса: " + err.message),
        modelLabel,
        origQuery: shown,
        canRetryLocal: !useForceLocal
      });
      state.pendingChatScroll = "bottom";
    } finally {
      cancelPendingStreamPaint();
      state.streamMsg = null;
      state.busy = false;
      renderApp();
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
    state.modelMenuOpen = false;
    state.modelSubmenu = "";
    state.modelSlideDir = "";
    state.modelJustOpened = false;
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
      !state.projCourseMenuOpen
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
        || ["ta-model-menu-toggle", "ta-model-pick", "ta-thinking-pick", "ta-model-back", "ta-usage-toggle", "ta-check-usage", "ta-dismiss-limits-notice", "ta-dsh-compact"].includes(act);
      if (!keepModel) {
        if (isInputClick && !state.permMenuOpen && !state.mentionMenuOpen) {
          const res = closeComposerPopovers(true);
          if (res === "dom") onlyComposerClosedByDom = true;
          else if (res) changed = true;
        } else {
          state.modelMenuOpen = false;
          state.modelSubmenu = "";
          state.modelSlideDir = "";
          changed = true;
        }
      }
    }

    if (state.permMenuOpen) {
      const keepPerm = inside("#ta-perm-popover")
        || inside('[data-a="ta-perm-menu-toggle"]')
        || ["ta-perm-menu-toggle", "ta-perm-pick"].includes(act);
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

  function onFilesChange(fileList) {
    const arr = Array.from(fileList || []).filter(Boolean);
    if (!arr.length) return;
    arr.slice(0, 6).forEach((file, idx) => {
      if (state.pendingFiles.length >= 6) return;
      const fname = String(file.name || "");
      const ftype = String(file.type || "");
      const isImg = ftype.indexOf("image/") === 0 || /\.(png|jpe?g|webp|gif|heic)$/i.test(fname);
      const isBinaryDoc = !isImg && /\.(pdf|docx?|pptx?|xlsx?|zip|rar|7z|mp3|mp4|wav|ogg|webm|exe|dmg)$/i.test(fname);
      const item = {
        id: `att-${Date.now()}-${idx}-${Math.random().toString(36).slice(2, 6)}`,
        name: fname || (isImg ? "photo.png" : "submission.sql"),
        kind: isImg ? "image" : "file",
        mimeType: ftype,
        dataUrl: "",
        rawFile: file,
        text: "",
        _readyPromise: null
      };
      state.pendingFiles.push(item);
      if (!isImg) state.pendingFile = item;
      if (typeof FileReader !== "undefined" && !isBinaryDoc) {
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
      if (pf.files.some((f) => f && f.name === cleanName)) return;
      const item = { name: cleanName, size: Number(file.size || 0), content: "", existing: false };
      pf.files.push(item);
      if (typeof FileReader !== "undefined") {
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

  function toggleVoiceFromShortcut() {
    if (state.voiceBusy) return;
    if (state.listening) {
      stopVoiceRecording(false, { sendAfter: false });
      return;
    }
    if (typeof TA.startVoiceCapture === "function") TA.startVoiceCapture();
  }

  function onKeyDown(e) {
    if (!e) return false;
    if (state.subModalOpen && e.key === "Escape") {
      if (typeof e.preventDefault === "function") e.preventDefault();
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
    if (state.listening) {
      if (e.key === "Escape") {
        if (typeof e.preventDefault === "function") e.preventDefault();
        stopVoiceRecording(true);
        return true;
      }
      if (e.key === "Enter" && !e.shiftKey) {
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
      state.modelMenuOpen = false;
      state.modelSubmenu = "";
      state.modelSlideDir = "";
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
        onProjectFilesChange(files);
        return;
      }
      onFilesChange(files);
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
      const rail = typeof document.getElementById === "function" ? document.getElementById("ta-entity-rail") : null;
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
      if (!t.closest("#ta-entity-rail")) return;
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

  function registerActions(ACTIONS) {
    ensureRailResizerListeners();
    ensureTaDropListeners();
    ensureRailDragReorderListeners();
    const _ctx = getCtx();
    ACTIONS["ta-main-mode"] = (el) => {
      switchMainMode(el.dataset.mode === "work" ? "work" : "chat");
      renderApp();
    };
    ACTIONS["ta-session-menu-toggle"] = () => {
      state.sessionMenuOpen = !state.sessionMenuOpen;
      state.modelMenuOpen = false;
      state.modelSubmenu = "";
      state.modelSlideDir = "";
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
      const mode = (el && el.dataset && el.dataset.mode) || "courses";
      const cleanMode = (mode === "remote" || mode === "computer") ? mode : "courses";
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
      state.projectForm = defaultProjectFormState(
        (state.workEnvMode === "remote" || state.workEnvMode === "computer") ? state.workEnvMode : "courses"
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
      const pf = ensureProjectFormState("remote");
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
        const curPf = ensureProjectFormState("remote");
        if (curPf.remoteProvider === kind) {
          curPf.remoteItems = kind === "gdrive"
            ? (Array.isArray(res && res.files) ? res.files : [])
            : (Array.isArray(res && res.repos) ? res.repos : []);
        }
      } catch (e) {
        const curPf = ensureProjectFormState("remote");
        if (curPf.remoteProvider === kind) curPf.remoteError = (e && e.message) || "Не удалось загрузить список";
      } finally {
        const curPf = ensureProjectFormState("remote");
        curPf.remoteBusy = false;
        renderApp();
      }
    };
    const runProjectRemoteImport = async (kind, payload) => {
      const pf = ensureProjectFormState("remote");
      if (pf.remoteBusy) return;
      pf.remoteBusy = true;
      pf.remoteError = "";
      renderApp();
      try {
        const res = await apiCall(`/api/teacher-agent/remote/${kind}/import`, {
          method: "POST",
          body: JSON.stringify(payload || {})
        });
        const curPf = ensureProjectFormState("remote");
        const impFiles = Array.isArray(res && res.files) ? res.files : [];
        mergeRemoteFilesIntoForm(curPf, impFiles);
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
        const curPf = ensureProjectFormState("remote");
        curPf.remoteError = (e && e.message) || "Не удалось импортировать источник";
      } finally {
        const curPf = ensureProjectFormState("remote");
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
        state.projectForm = defaultProjectFormState("courses");
      }
      renderApp();
    };
    ACTIONS["ta-project-form-cancel"] = () => {
      state.projCourseMenuOpen = false;
      state.projCourseSearch = "";
      state.projectFormOpen = false;
      state.editingProjectId = "";
      state.projectForm = defaultProjectFormState("courses");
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
      ensureProjectFormState("courses").courseId = cid;
      state.projCourseMenuOpen = false;
      state.projCourseSearch = "";
      renderApp();
    };
    ACTIONS["ta-project-color-pick"] = (el) => {
      const col = (el && el.dataset && el.dataset.color) || "blue";
      ensureProjectFormState().color = col;
      renderApp();
    };
    ACTIONS["ta-proj-source-mode"] = (el) => {
      const mode = (el && el.dataset && el.dataset.mode) || "courses";
      const pf = ensureProjectFormState("courses");
      pf.sourceMode = (mode === "remote" || mode === "computer") ? mode : "courses";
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
      const pf = ensureProjectFormState("remote");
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
        const pf = ensureProjectFormState("remote");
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
      const pf = ensureProjectFormState("remote");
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
      const pf = ensureProjectFormState("remote");
      const pickUrl = isFolder
        ? `https://drive.google.com/drive/folders/${fileId}`
        : `https://drive.google.com/file/d/${fileId}/view`;
      pf.gdriveUrl = pickUrl;
      runProjectRemoteImport("gdrive", { urlOrId: pickUrl });
    };
    ACTIONS["ta-remote-github-import"] = (el) => {
      const pf = ensureProjectFormState("remote");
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
      const pf = ensureProjectFormState("remote");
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
      state.projectForm = Object.assign(defaultProjectFormState(proj.sourceMode), {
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
      renderApp();
    };
    ACTIONS["ta-select-session"] = async (el) => {
      const sid = el && el.dataset ? el.dataset.id : "";
      if (!sid) return;
      const isWork = activeSessionMode() === "work";
      state.sessionMenuOpen = false;
      state.mobileRailOpen = false;
      if (isWork) {
        closeWorkPopovers();
        state.renamingWorkId = "";
        state.openWorkMenuId = "";
        state.openProjMenuId = "";
      } else {
        state.renamingChatId = "";
      }
      try {
        const res = await apiCall(`/api/teacher-agent/${isWork ? "work-sessions" : "chat-sessions"}/${encodeURIComponent(sid)}`);
        if (res && res.session) {
          const mapped = Array.isArray(res.messages) ? res.messages.map(mapServerMsgToUi) : [];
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
          if (mapped.length) state.pendingChatScroll = "bottom";
          renderApp();
        }
      } catch (e) { notify(e.message); }
    };
    ACTIONS["ta-delete-session"] = async (el) => {
      const sid = el && el.dataset ? el.dataset.id : "";
      if (!sid) return;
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
      closeWorkPopovers();
      state.modelMenuOpen = opening;
      state.modelJustOpened = opening;
      state.modelSubmenu = "";
      state.modelSlideDir = "";
      state.mentionMenuOpen = false;
      state.permMenuOpen = false;
      state.permJustOpened = false;
      renderApp();
    };
    ACTIONS["ta-perm-menu-toggle"] = () => {
      const opening = !state.permMenuOpen;
      closeWorkPopovers();
      state.permMenuOpen = opening;
      state.permJustOpened = opening;
      state.modelMenuOpen = false;
      state.modelJustOpened = false;
      state.modelSubmenu = "";
      state.modelSlideDir = "";
      state.mentionMenuOpen = false;
      renderApp();
    };
    ACTIONS["ta-mention-pick"] = (el) => {
      applyMentionToken((el && el.dataset && el.dataset.token) || "@расписание");
    };
    ACTIONS["ta-cmd-hint-close"] = () => {
      state.dismissedMentionHint = detectActiveMentionHint(state.chatInput) || state.activeMentionHint || "closed";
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
      state.activeMentionHint = detectActiveMentionHint(full);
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
      const md = activeModelDisplay();
      const modelLabel = `${md.name}${md.sub ? " · " + md.sub : ""}`;
      const list = getActiveMessages();
      list.push({
        role: "assistant",
        content: buildTaskCreatedReply(ds.kind || "practice", ds.group || "", ds.topic || ""),
        modelLabel,
        canGoCourses: true
      });
      renderApp();
    };
    function proposalFromDataset(el) {
      const ds = (el && el.dataset) || {};
      const mIdx = Number(ds.msgIdx);
      const list = getActiveMessages();
      const msg = Number.isInteger(mIdx) ? (list[mIdx] || null) : null;
      const prop = msg && msg.courseProposal;
      const ui = ensureProposalUiState(prop);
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
      const { ui } = proposalFromDataset(el);
      if (!ui) return;
      ui.dismissed = true;
      renderApp();
    };
    ACTIONS["ta-prop-restore"] = (el) => {
      const { ui } = proposalFromDataset(el);
      if (!ui) return;
      ui.dismissed = false;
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
      const ui = ensurePublishProposalUiState(pp);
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
      const { ui } = pubProposalFromDataset(el);
      if (!ui || ui.applying) return;
      ui.dismissed = true;
      renderApp();
    };
    ACTIONS["ta-pub-restore"] = (el) => {
      const { ui } = pubProposalFromDataset(el);
      if (!ui) return;
      ui.dismissed = false;
      renderApp();
    };
    ACTIONS["ta-pub-apply"] = async (el) => {
      const { msg, pp, ui } = pubProposalFromDataset(el);
      if (!pp || !ui || ui.applying) return;
      const effMode = activeSessionMode();
      const activeSid = (effMode === "work" ? state.activeWorkSessionId : state.activeChatSessionId) || "";
      const isMem = ui.viewMode === "memory" && Boolean(pp.memoryTarget);
      const mt = pp.memoryTarget || {};
      const payload = {
        courseId: isMem ? (mt.courseId || "") : (ui.courseId || ""),
        moduleId: isMem ? (mt.moduleId || "") : (ui.moduleId || ""),
        topicId: isMem ? (mt.topicId || "") : (ui.scope === "module" ? "" : (ui.topicId || "")),
        scope: isMem ? "topic" : (ui.scope || "topic"),
        groupName: pp.groupName || "",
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
        if (typeof root !== "undefined" && root.EGE && root.EGE.views && root.EGE.views.courses && typeof root.EGE.views.courses.invalidatePublishedCourses === "function") {
          root.EGE.views.courses.invalidatePublishedCourses();
        }
        await refreshState();
        notify(res.summary || "Задание опубликовано для участников ✓");
      } catch (err) {
        ui.applying = false;
        ui.error = (err && err.message) || "Не удалось опубликовать задание";
        renderApp();
      }
    };
    ACTIONS["ta-pub-create-new"] = async (el) => {
      const { pp, ui } = pubProposalFromDataset(el);
      if (!pp || !ui) return;
      const courses = Array.isArray(pp.courses) ? pp.courses : [];
      const selCourse = courses.find((c) => c.courseId === ui.courseId) || courses[0] || null;
      const grp = String(pp.groupName || "").trim();
      const cTitle = selCourse ? String(selCourse.title || "").trim() : "";
      const prompt = `Подготовь практическое задание${grp ? ` для ${grp}` : ""}${cTitle ? ` по курсу «${cTitle}»` : ""}`;
      await sendChat(prompt);
    };
    function annProposalFromDataset(el) {
      const ds = (el && el.dataset) || {};
      const mIdx = Number(ds.msgIdx);
      const list = getActiveMessages();
      const msg = Number.isInteger(mIdx) ? (list[mIdx] || null) : null;
      const ap = msg && msg.announcementProposal;
      const ui = ensureAnnouncementUiState(ap);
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
      if (!ui.bodyEditedManually) ui.body = composeAnnouncementText(ap, ui);
      renderApp();
    };
    ACTIONS["ta-ann-use-date"] = (el) => {
      const { ap, ui } = annProposalFromDataset(el);
      if (!ap || !ui || ui.sending) return;
      const selGrp = (ap.existingGroups || []).find((g) => g.key === ui.selectedGroupKey);
      if (!selGrp || !selGrp.nextLessonDate) return;
      ui.eventDate = String(selGrp.nextLessonDate);
      if (!ui.bodyEditedManually) ui.body = composeAnnouncementText(ap, ui);
      renderApp();
    };
    ACTIONS["ta-ann-use-deadline"] = (el) => {
      const { ap, ui } = annProposalFromDataset(el);
      if (!ap || !ui || ui.sending) return;
      const selGrp = (ap.existingGroups || []).find((g) => g.key === ui.selectedGroupKey);
      if (!selGrp || !selGrp.confirmedDeadline) return;
      ui.deadline = String(selGrp.confirmedDeadline);
      if (!ui.bodyEditedManually) ui.body = composeAnnouncementText(ap, ui);
      renderApp();
    };
    ACTIONS["ta-ann-resync"] = (el) => {
      const { ap, ui } = annProposalFromDataset(el);
      if (!ap || !ui) return;
      ui.bodyEditedManually = false;
      ui.body = composeAnnouncementText(ap, ui);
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
      const txt = String(ui.body || composeAnnouncementText(ap, ui) || "").trim();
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
      const txt = String(ui.body || composeAnnouncementText(ap, ui) || "").trim();
      if (!txt) {
        ui.error = "Введите текст объявления.";
        renderApp();
        return;
      }
      ui.error = "";
      await copyTextToClipboard(txt);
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
    ACTIONS["ta-rag-open-course"] = (el) => {
      const ds = (el && el.dataset) || {};
      const cid = String(ds.courseId || "").trim();
      if (!cid) return;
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
      const mid = el.dataset.model || (list[0] && list[0].id) || "gigachat3";
      const prev = state.selectedModel;
      const picked = list.find((m) => m.id === mid) || list[0] || AI_MODELS[0];
      if (picked && picked.locked) {
        state.modelMenuOpen = false;
        state.modelJustOpened = false;
        state.modelSubmenu = "";
        state.modelSlideDir = "";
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
      state.modelJustOpened = false;
      if (picked.hasThinking) {
        state.thinkingEffort = getModelEffort(picked) || state.thinkingEffort;
        state.modelMenuOpen = true;
        state.modelSubmenu = "thinking";
        state.modelSlideDir = "forward";
      } else {
        state.modelMenuOpen = false;
        state.modelSubmenu = "";
        state.modelSlideDir = "";
      }
      renderApp();
    };
    ACTIONS["ta-dismiss-limits-notice"] = () => {
      state.limitsNoticeDismissed = true;
      if (typeof saveLimitsNoticeDismissed === "function") saveLimitsNoticeDismissed(true);
      renderApp();
    };
    ACTIONS["ta-sub-open"] = (el) => {
      const hl = (el && el.dataset && el.dataset.plan) || "";
      state.modelMenuOpen = false;
      state.modelJustOpened = false;
      state.modelSubmenu = "";
      state.modelSlideDir = "";
      if (hl) state.subHighlightPlan = hl;
      else if (!state.subHighlightPlan) state.subHighlightPlan = "pro";
      state.subModalOpen = true;
      renderApp();
    };
    ACTIONS["ta-sub-close"] = () => {
      state.subModalOpen = false;
      state.subBusyPlanId = "";
      renderApp();
    };
    ACTIONS["ta-sub-stay"] = () => {};
    ACTIONS["ta-sub-buy"] = async (el) => {
      const planId = String((el && el.dataset && el.dataset.plan) || "").trim().toLowerCase();
      if (!planId || state.subBusyPlanId) return;
      state.subBusyPlanId = planId;
      renderApp();
      try {
        const res = await apiCall("/api/teacher-agent/subscription/checkout", {
          method: "POST",
          body: JSON.stringify({ planId, returnPath: "/teacher" })
        });
        if (res && res.confirmationUrl) {
          if (root.location && typeof root.location.assign === "function") {
            root.location.assign(res.confirmationUrl);
          } else {
            notify("Откройте ссылку оплаты ЮKassa.");
          }
          return;
        }
        if (res && res.subscription) state.subscription = res.subscription;
        if (res && Array.isArray(res.plans)) state.subscriptionPlans = res.plans;
        if (res && Array.isArray(res.availableModels)) {
          state.data = state.data || {};
          state.data.config = Object.assign({}, state.data.config || {}, { availableModels: res.availableModels });
        }
        state.subModalOpen = false;
        if (planId === "free") {
          state.selectedModel = "gigachat3";
          if (typeof saveStoredModel === "function") saveStoredModel("gigachat3");
          notify("Включён бесплатный тариф (GigaChat 3).");
        } else {
          const pName = (res && res.subscription && res.subscription.planName) || planId;
          notify(`Подписка «${pName}» активирована ✓ Модели разблокированы.`);
        }
        await refreshState();
      } catch (err) {
        notify((err && err.message) || "Не удалось оформить подписку.");
      } finally {
        state.subBusyPlanId = "";
        renderApp();
      }
    };
    ACTIONS["ta-thinking-pick"] = (el) => {
      const list = typeof getAvailableModels === "function" ? getAvailableModels() : AI_MODELS;
      const curModel = list.find((m) => m && m.id === state.selectedModel) || list[0] || AI_MODELS[0];
      const allowed = getModelThinkingLevels(curModel);
      const lvl = el.dataset.level || "Medium";
      if ((allowed.length ? allowed : THINKING_LEVELS).includes(lvl)) {
        state.thinkingEffort = lvl;
        if (curModel && curModel.id) {
          state.modelEfforts = Object.assign({}, state.modelEfforts || {}, { [curModel.id]: lvl });
          if (typeof saveModelEfforts === "function") saveModelEfforts(state.modelEfforts);
        }
      }
      state.modelMenuOpen = false;
      state.modelJustOpened = false;
      state.modelSubmenu = "";
      state.modelSlideDir = "";
      renderApp();
    };
    ACTIONS["ta-model-back"] = () => {
      state.modelMenuOpen = true;
      state.modelJustOpened = false;
      state.modelSubmenu = "";
      state.modelSlideDir = "back";
      renderApp();
    };
    ACTIONS["ta-usage-toggle"] = () => {
      state.modelMenuOpen = true;
      state.modelJustOpened = false;
      state.modelSubmenu = "usage";
      state.modelSlideDir = "forward";
      renderApp();
      fetchUsageSnapshot();
    };
    ACTIONS["ta-dsh-compact"] = async () => {
      const isWork = state.mainMode === "work";
      const sid = isWork ? state.activeWorkSessionId : state.activeChatSessionId;
      if (!sid || state.busy) return;
      if (typeof fetch !== "function") {
        notify("Контекст диалога сжат.");
        return;
      }
      state.busy = true;
      renderApp();
      try {
        const endpoint = isWork
          ? `/api/teacher-agent/work-sessions/${encodeURIComponent(sid)}/compact`
          : `/api/teacher-agent/chat-sessions/${encodeURIComponent(sid)}/compact`;
        const res = await apiCall(endpoint, { method: "POST" });
        notify((res && (res.message || res.error)) || "Сжатие контекста выполнено.");
        await fetchUsageSnapshot();
      } catch (err) {
        notify((err && err.message) || "Не удалось сжать контекст диалога");
      } finally {
        state.busy = false;
        renderApp();
      }
    };
    async function startVoiceCapture() {
      if (state.voiceBusy) return;
      if (state.listening) {
        stopVoiceRecording(false, { sendAfter: false });
        return;
      }
      resetVoiceDraftBuffers();
      _voiceCancelled = false;
      _voiceSendAfterStop = false;
      _voiceStartedAt = Date.now();
      _voiceLastSpeechAt = _voiceStartedAt;

      const Rec = root.SpeechRecognition || root.webkitSpeechRecognition;
      const startLiveSpeechRec = (withMediaRecorder) => {
        if (!Rec) return false;
        try {
          const rec = new Rec();
          _voiceSpeechRec = rec;
          rec.lang = "ru-RU";
          rec.continuous = true;
          rec.interimResults = true;
          rec.onresult = (ev) => {
            if (!ev || !ev.results) return;
            let fin = "";
            let inter = "";
            for (let i = 0; i < ev.results.length; i++) {
              const r = ev.results[i];
              const chunk = r && r[0] && r[0].transcript ? String(r[0].transcript) : "";
              if (!chunk) continue;
              if (r.isFinal) fin += (fin ? " " : "") + chunk.trim();
              else inter += (inter ? " " : "") + chunk.trim();
            }
            _voiceLiveFinal = fin;
            _voiceLiveInterim = inter;
            const combined = [fin, inter].filter(Boolean).join(" ").trim();
            if (combined) {
              _voiceHeardSpeech = true;
              _voiceLastSpeechAt = Date.now();
            }
            state.voiceInterim = combined;
            syncVoiceMirrorDom();
            if (!withMediaRecorder) {
              if (_voiceSilenceTimer) clearTimeout(_voiceSilenceTimer);
              _voiceSilenceTimer = setTimeout(() => {
                if (state.listening) stopVoiceRecording(false, { sendAfter: false });
              }, _voiceHeardSpeech ? 1800 : 4500);
            }
          };
          rec.onerror = () => {
            if (!withMediaRecorder && state.listening) stopVoiceRecording(true);
          };
          rec.onend = () => {
            if (!withMediaRecorder && state.listening && !_voiceRecorder) {
              const liveTxt = String((_voiceLiveFinal + " " + _voiceLiveInterim) || state.voiceInterim || "").trim();
              cleanupVoiceCapture();
              commitVoiceText(liveTxt, _voiceSendAfterStop);
            }
          };
          rec.start();
          return true;
        } catch (err) {
          _voiceSpeechRec = null;
          return false;
        }
      };

      const hasMedia = typeof navigator !== "undefined" && navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === "function" && typeof root.MediaRecorder === "function";
      if (hasMedia) {
        try {
          _voiceChunks = [];
          _voiceStream = await navigator.mediaDevices.getUserMedia({ audio: true });
          const rec = new root.MediaRecorder(_voiceStream);
          _voiceRecorder = rec;
          rec.ondataavailable = (ev) => {
            if (ev && ev.data && ev.data.size > 0) _voiceChunks.push(ev.data);
          };
          rec.onstop = () => {
            const chunks = _voiceChunks.slice();
            const mimeType = (rec && rec.mimeType) || "audio/webm";
            const liveFallback = String((_voiceLiveFinal + " " + _voiceLiveInterim) || state.voiceInterim || "").trim();
            const sendAfter = Boolean(_voiceSendAfterStop);
            const hadSpeech = Boolean(_voiceHeardSpeech);
            _voiceSendAfterStop = false;
            cleanupVoiceCapture();
            if (_voiceCancelled) {
              _voiceCancelled = false;
              resetVoiceDraftBuffers();
              state.listening = false;
              state.voiceBusy = false;
              state.voiceSec = 0;
              syncVoiceMirrorDom();
              renderApp();
              return;
            }
            const rawBlob = new Blob(chunks, { type: mimeType });
            transcribeRecordedBlob(rawBlob, { liveFallback, sendAfter, hadSpeech });
          };
          rec.onerror = () => {
            cleanupVoiceCapture();
            resetVoiceDraftBuffers();
            state.listening = false;
            state.voiceSec = 0;
            notify("Ошибка записи с микрофона");
            renderApp();
          };
          rec.start();
          state.listening = true;
          state.voiceSec = 0;

          // WebAudio VAD: анимация полосок и авто-стоп после тишины
          const AudioCtx = root.AudioContext || root.webkitAudioContext;
          if (AudioCtx) {
            try {
              const ctx = new AudioCtx();
              _voiceAudioCtx = ctx;
              const src = ctx.createMediaStreamSource(_voiceStream);
              const analyser = ctx.createAnalyser();
              analyser.fftSize = 512;
              src.connect(analyser);
              _voiceAnalyser = analyser;
              const pcm = new Uint8Array(analyser.fftSize);
              _voiceVadTimer = setInterval(() => {
                if (!state.listening || !_voiceAnalyser) return;
                _voiceAnalyser.getByteTimeDomainData(pcm);
                let sumSq = 0;
                for (let i = 0; i < pcm.length; i++) {
                  const v = (pcm[i] - 128) / 128;
                  sumSq += v * v;
                }
                const rms = Math.sqrt(sumSq / pcm.length);
                const now = Date.now();
                if (typeof document !== "undefined" && typeof document.getElementById === "function") {
                  const btn = document.getElementById("ta-voice-btn");
                  if (btn && btn.style) {
                    const lvl = Math.max(0.2, Math.min(1, rms * 10));
                    btn.style.setProperty("--ta-mic-lvl", lvl.toFixed(2));
                  }
                }
                if (rms > 0.022) {
                  _voiceHeardSpeech = true;
                  _voiceLastSpeechAt = now;
                } else if (_voiceHeardSpeech && (now - _voiceLastSpeechAt >= 1800)) {
                  stopVoiceRecording(false, { sendAfter: false });
                } else if (!_voiceHeardSpeech && (now - _voiceStartedAt >= 5000)) {
                  stopVoiceRecording(true);
                }
              }, 75);
            } catch (e) { /* без AudioContext продолжаем обычную запись */ }
          }

          startLiveSpeechRec(true);
          renderApp();
          if (typeof setTimeout === "function") {
            setTimeout(() => {
              try {
                const ta = typeof document !== "undefined" && document.getElementById ? document.getElementById("ta-chat-input") : null;
                if (ta && !ta.disabled && typeof ta.focus === "function") ta.focus({ preventScroll: true });
              } catch (e) {}
            }, 0);
          }
          return;
        } catch (err) {
          cleanupVoiceCapture();
          resetVoiceDraftBuffers();
          state.listening = false;
          state.voiceSec = 0;
          renderApp();
          notify("Разрешите доступ к микрофону в браузере");
          return;
        }
      }
      if (!Rec) {
        notify("Голосовой ввод доступен в браузерах с микрофоном");
        return;
      }
      state.listening = true;
      if (!startLiveSpeechRec(false)) {
        state.listening = false;
        notify("Не удалось запустить голосовой ввод");
        renderApp();
        return;
      }
      _voiceSilenceTimer = setTimeout(() => {
        if (state.listening && !_voiceHeardSpeech) stopVoiceRecording(true);
      }, 5000);
      renderApp();
    }
    TA.startVoiceCapture = startVoiceCapture;
    ACTIONS["ta-voice-toggle"] = () => startVoiceCapture();
    ACTIONS["ta-voice-cancel"] = () => {
      stopVoiceRecording(true);
    };
    ACTIONS["ta-voice-autospeak-toggle"] = () => {
      state.voiceAutoSpeak = !state.voiceAutoSpeak;
      if (!state.voiceAutoSpeak) stopSaluteSpeech();
      renderApp();
    };
    ACTIONS["ta-msg-speak"] = (el) => {
      const idx = Number(el && el.dataset && el.dataset.msgIdx);
      const list = getActiveMessages();
      const m = Number.isInteger(idx) ? list[idx] : null;
      const txt = m ? (formatAssistantMsgExportText(m) || String(m.content || "")) : "";
      if (!txt) return;
      const msgKey = String(m.id || m.traceId || `idx-${idx}`);
      speakTextWithSaluteSpeech(txt, msgKey);
    };
    ACTIONS["ta-user-copy"] = async (el) => {
      const idx = Number(el && el.dataset && el.dataset.msgIdx);
      const list = getActiveMessages();
      const m = Number.isInteger(idx) ? list[idx] : null;
      if (!m || !m.content) return;
      await copyTextToClipboard(m.content);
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
      const txt = m ? formatAssistantMsgExportText(m) : "";
      if (!txt) return;
      await copyTextToClipboard(txt);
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
      if (state.busy) return;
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
    ACTIONS["ta-local-toggle"] = () => { state.forceLocal = !state.forceLocal; renderApp(); };
    ACTIONS["ta-retry-local"] = (el) => { sendChat(el.dataset.q || "", { forceLocal: true, skipUserBubble: true }); };
    ACTIONS["ta-scope"] = async (el) => {
      const nextScope = el.dataset.scope === "workspace" ? "workspace" : "demo";
      if (state.scope === nextScope && state.resolvedScope === nextScope) return;
      state.scope = nextScope;
      state.loaded = false;
      state.activeChatSessionId = "";
      state.activeWorkSessionId = "";
      state.chatMessages = [];
      state.workMessages = [];
      state.chatNewBlank = false;
      state.workNewBlank = false;
      state.sessionMenuOpen = false;
      state.activeProjectId = "";
      state.projectSearchOpen = false;
      state.projectSearch = "";
      state.projectFormOpen = false;
      state.editingProjectId = "";
      state.activeWorkWorkspaceFiles = [];
      closeWorkPopovers();
      state.renamingChatId = "";
      state.renamingWorkId = "";
      state.messages = state.mainMode === "work" ? state.workMessages : state.chatMessages;
      state.activeDraftId = "";
      state.draftEdits = {};
      state.activePreview = null;
      state.selectedCourse = "";
      state.standOpen = false;
      await refreshState();
    };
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
    ACTIONS["ta-quick-prompt"] = (el) => sendChat(el.dataset.text || "");
    ACTIONS["ta-pick-course"] = (el) => {
      state.selectedCourse = el.dataset.course || "";
      sendChat(el.dataset.q || "Что сдавать по JOIN?", { selectedCourse: state.selectedCourse });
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
    ACTIONS["ta-demo-reset"] = async () => {
      const res = await apiCall("/api/teacher-agent/demo/reset", { method: "POST" }).catch(() => null);
      state.activeChatSessionId = "";
      state.activeWorkSessionId = "";
      state.chatMessages = [];
      state.workMessages = [];
      state.chatNewBlank = false;
      state.workNewBlank = false;
      state.sessionMenuOpen = false;
      state.activeProjectId = "";
      state.projectSearchOpen = false;
      state.projectSearch = "";
      state.projectFormOpen = false;
      state.editingProjectId = "";
      state.activeWorkWorkspaceFiles = [];
      closeWorkPopovers();
      state.renamingChatId = "";
      state.renamingWorkId = "";
      state.messages = state.mainMode === "work" ? state.workMessages : state.chatMessages;
      state.activeDraftId = "";
      state.activePreview = null;
      state.selectedCourse = "";
      if (res) applyServerState(res);
      notify("Стенд сброшен к 02.12.2026 08:00 ✓");
      renderApp();
    };
    ACTIONS["ta-check-usage"] = async () => {
      await fetchUsageSnapshot();
    };
    ACTIONS["ta-toggle-flag"] = async (el) => {
      const fl = el.dataset.flag;
      const st = state.data.standState || {};
      const body = {};
      if (fl === "pdfConflict") body.pdfConflict = st.pdf_conflict_enabled !== "1";
      if (fl === "promptInjection") body.promptInjection = st.prompt_injection_enabled !== "1";
      if (fl === "scheduleOutage") body.scheduleOutage = st.schedule_outage !== "1";
      await apiCall("/api/teacher-agent/demo/toggles", { method: "POST", body: JSON.stringify(body) }).catch(() => null);
      await refreshState();
    };
    ACTIONS["ta-draft-save"] = async (el) => {
      const id = el.dataset.id;
      const res = await apiCall(`/api/teacher-agent/drafts/${encodeURIComponent(id)}`, {
        method: "PATCH",
        body: JSON.stringify({
          title: state.draftEdits.title,
          groupName: state.draftEdits.groupName,
          deadline: state.draftEdits.deadline || null,
          clearDeadline: !state.draftEdits.deadline,
          contentMd: state.draftEdits.contentMd
        })
      }).catch((e) => { notify(e.message); return null; });
      if (res && res.draft) {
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
      } catch (e) { notify(e.message); }
    };
    ACTIONS["ta-draft-cancel"] = async (el) => {
      await apiCall(`/api/teacher-agent/drafts/${encodeURIComponent(el.dataset.id)}/cancel`, { method: "POST" }).catch(() => null);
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
        await refreshState();
        notify(res.wasDuplicate ? "Дубликат не создан (уже опубликовано) ✓" : "Опубликовано в курс и чат группы ✓");
      } catch (e) { notify(e.message); }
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
      if (key === "stream" && state.streamMsg) patchStreamBubbleDom(false, true);
      else renderApp();
    };
    ACTIONS["ta-trace-diff-toggle"] = (el) => {
      const dk = String((el && el.dataset && el.dataset.diffKey) || "");
      if (!dk) return;
      state.traceDiffOpenMap = state.traceDiffOpenMap || {};
      const isStreamDiff = dk.startsWith("stream:");
      const cur = (dk in state.traceDiffOpenMap) ? Boolean(state.traceDiffOpenMap[dk]) : isStreamDiff;
      state.traceDiffOpenMap[dk] = !cur;
      if (isStreamDiff && state.streamMsg) patchStreamBubbleDom(false, true);
      else renderApp();
    };
    TA.registerCourseBuilderActions(ACTIONS);
    void _ctx;
  }

  function registerForms(FORMS) {
    FORMS["ta-chat-form"] = () => {
      if (state.listening) {
        stopVoiceRecording(false, { sendAfter: true });
        return;
      }
      sendChat(state.chatInput);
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
      const rawTitle = (tEl && typeof tEl.value === "string") ? tEl.value : (pf.title || "");
      const srcMode = (pf.sourceMode === "remote" || pf.sourceMode === "computer") ? pf.sourceMode : "courses";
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
        state.projectForm = defaultProjectFormState("courses");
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
    TA.registerCourseBuilderForms(FORMS);
  }

  TA.onInput = onInput;
  TA.commitRailDrop = commitRailDrop;

  EGE.views = EGE.views || {};
  EGE.views.teacherAgent = {
    configure,
    ensureLoaded,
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
    syncChatInputHeight,
    onInput,
    onKeyDown,
    onFileChange,
    onFilesChange,
    onProjectFilesChange,
    registerActions,
    registerForms,
    closeMenus,
    _commitRailDrop: commitRailDrop,
    _state: state
  };
})();
