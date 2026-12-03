/* Голосовой ввод (MediaRecorder/SpeechRecognition) и озвучка SaluteSpeech для teacher-agent. */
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
  let _voiceStarting = false;
  let _voiceAbortCtrl = null;
  let _voiceStopGuardTimer = null;
  let _voiceSessionGen = 0;
  let _ttsAudio = null;
  let _ttsUrl = "";
  let _ttsAudioCtx = null;
  let _ttsSource = null;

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
  const TA_CHAT_INPUT_MIN_H_MOBILE = 24;
  const TA_CHAT_INPUT_MAX_H = 240;
  const TA_CHAT_INPUT_MAX_H_MOBILE = 140;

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
    const isMob = typeof window !== "undefined" && Number(window.innerWidth) > 0 && window.innerWidth <= 899;
    const minH = isMob ? TA_CHAT_INPUT_MIN_H_MOBILE : TA_CHAT_INPUT_MIN_H;
    const maxH = (typeof window !== "undefined" && Number(window.innerHeight) > 0)
      ? (isMob
        ? Math.min(TA_CHAT_INPUT_MAX_H_MOBILE, Math.max(96, Math.floor(window.innerHeight * 0.24)))
        : Math.min(TA_CHAT_INPUT_MAX_H, Math.max(140, Math.floor(window.innerHeight * 0.34))))
      : (isMob ? TA_CHAT_INPUT_MAX_H_MOBILE : TA_CHAT_INPUT_MAX_H);
    const prevScrollTop = Number(ta.scrollTop) || 0;
    ta.style.height = "0px";
    const rawH = Number(ta.scrollHeight) || 0;
    if (!rawH) {
      ta.style.height = "";
      ta.style.overflowY = "hidden";
      return;
    }
    const nextH = Math.max(minH, Math.min(rawH, maxH));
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
    const hasComposerC = Boolean(
      String(state.chatInput || "").trim() ||
      hasInterim ||
      (Array.isArray(state.pendingFiles) && state.pendingFiles.length) ||
      state.pendingFile
    );
    if (typeof document.querySelector === "function") {
      const compEl = document.querySelector("#ta-workspace .ta-ag-composer");
      if (compEl && compEl.classList) {
        if (typeof compEl.classList.toggle === "function") compEl.classList.toggle("has-content", hasComposerC);
        else if (hasComposerC && typeof compEl.classList.add === "function") compEl.classList.add("has-content");
        else if (!hasComposerC && typeof compEl.classList.remove === "function") compEl.classList.remove("has-content");
      }
    }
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
      TA.sendChat(state.chatInput);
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

  function abortVoiceBusy() {
    _voiceSessionGen += 1;
    if (_voiceAbortCtrl) {
      const ctrl = _voiceAbortCtrl;
      _voiceAbortCtrl = null;
      try { if (typeof ctrl.abort === "function") ctrl.abort(); } catch (e) {}
    }
    cleanupVoiceCapture();
    resetVoiceDraftBuffers();
    _voiceSendAfterStop = false;
    _voiceCancelled = true;
    state.listening = false;
    state.voiceBusy = false;
    state.voiceSec = 0;
    syncVoiceMirrorDom();
    renderApp();
  }

  function cleanupVoiceCapture() {
    _voiceStarting = false;
    if (_voiceTimer) { clearInterval(_voiceTimer); _voiceTimer = null; }
    if (_voiceVadTimer) { clearInterval(_voiceVadTimer); _voiceVadTimer = null; }
    if (_voiceSilenceTimer) { clearTimeout(_voiceSilenceTimer); _voiceSilenceTimer = null; }
    if (_voiceStopGuardTimer) { clearTimeout(_voiceStopGuardTimer); _voiceStopGuardTimer = null; }
    if (_voiceSpeechRec) {
      const rec = _voiceSpeechRec;
      _voiceSpeechRec = null;
      try { rec.onresult = null; rec.onend = null; rec.onerror = null; } catch (e) {}
      try { if (typeof rec.abort === "function") rec.abort(); else if (typeof rec.stop === "function") rec.stop(); } catch (e) {}
    }
    if (_voiceRecorder) {
      const mrec = _voiceRecorder;
      _voiceRecorder = null;
      try { mrec.onstop = null; mrec.ondataavailable = null; mrec.onerror = null; } catch (e) {}
      try {
        if (mrec.state && mrec.state !== "inactive" && typeof mrec.stop === "function") mrec.stop();
      } catch (e) {}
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
    _voiceChunks = [];
  }

  function stopVoiceRecording(discard, opts) {
    if (state.voiceBusy && !state.listening && !_voiceStarting) {
      abortVoiceBusy();
      return;
    }
    _voiceSessionGen += 1;
    const myGen = _voiceSessionGen;
    _voiceCancelled = !!discard;
    const sendAfter = Boolean(!discard && opts && opts.sendAfter);
    const liveFallback = String((_voiceLiveFinal + " " + _voiceLiveInterim) || state.voiceInterim || "").trim();
    const hadSpeech = Boolean(_voiceHeardSpeech || liveFallback);

    if (_voiceTimer) { clearInterval(_voiceTimer); _voiceTimer = null; }
    if (_voiceVadTimer) { clearInterval(_voiceVadTimer); _voiceVadTimer = null; }
    if (_voiceSilenceTimer) { clearTimeout(_voiceSilenceTimer); _voiceSilenceTimer = null; }
    if (_voiceStopGuardTimer) { clearTimeout(_voiceStopGuardTimer); _voiceStopGuardTimer = null; }

    // Мгновенно останавливаем SpeechRecognition и WebAudio, если живой текст уже есть или диктовка отменена
    const hasActiveRecorder = Boolean(_voiceRecorder && _voiceRecorder.state && _voiceRecorder.state !== "inactive");
    if (discard || liveFallback || !hadSpeech || !hasActiveRecorder) {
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
      return;
    }

    // Фоллбэк (браузер без SpeechRecognition, но с речью в MediaRecorder):
    // сразу выключаем состояние записи и микрофонный индикатор, затем ждём onstop (с предохранителем)
    _voiceSendAfterStop = sendAfter;
    _voiceStarting = false;
    state.listening = false;
    state.voiceBusy = true;
    state.voiceSec = 0;
    if (_voiceSpeechRec) {
      const srec = _voiceSpeechRec;
      _voiceSpeechRec = null;
      try { srec.onresult = null; srec.onend = null; srec.onerror = null; } catch (e) {}
      try { if (typeof srec.abort === "function") srec.abort(); else if (typeof srec.stop === "function") srec.stop(); } catch (e) {}
    }
    if (typeof document !== "undefined" && typeof document.getElementById === "function") {
      const btn = document.getElementById("ta-voice-btn");
      if (btn && btn.style) btn.style.removeProperty("--ta-mic-lvl");
    }
    renderApp();
    if (typeof setTimeout === "function") {
      _voiceStopGuardTimer = setTimeout(() => {
        _voiceStopGuardTimer = null;
        if (myGen !== _voiceSessionGen) return;
        cleanupVoiceCapture();
        commitVoiceText("", sendAfter);
      }, 350);
    }
    try {
      _voiceRecorder.stop();
    } catch (e) {
      cleanupVoiceCapture();
      commitVoiceText("", sendAfter);
    }
  }

  async function transcribeRecordedBlob(rawBlob, opts) {
    const o = opts || {};
    const myGen = (o.gen !== undefined) ? o.gen : _voiceSessionGen;
    const liveFallback = String(o.liveFallback || "").trim();
    const sendAfter = Boolean(o.sendAfter);
    const hadSpeech = Boolean(o.hadSpeech || liveFallback);
    state.listening = false;
    if (liveFallback || !hadSpeech || !rawBlob || !rawBlob.size) {
      commitVoiceText(liveFallback, sendAfter);
      return;
    }
    if (myGen !== _voiceSessionGen) return;
    state.voiceBusy = true;
    renderApp();
    if (_voiceAbortCtrl) {
      try { _voiceAbortCtrl.abort(); } catch (e) {}
    }
    const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    _voiceAbortCtrl = ctrl;
    const abortTimer = (ctrl && typeof setTimeout === "function")
      ? setTimeout(() => { try { ctrl.abort(); } catch (e) {} }, 6000)
      : null;
    try {
      const prepared = await blobToWavBlob(rawBlob);
      if (myGen !== _voiceSessionGen) return;
      const fd = new FormData();
      const asrModel = (state.data && state.data.config && state.data.config.asrModel) || "GigaChat/GigaASR";
      fd.append("model", asrModel);
      fd.append("file", prepared.blob, prepared.name);
      const fetchOpts = {
        method: "POST",
        credentials: "same-origin",
        body: fd
      };
      if (ctrl) fetchOpts.signal = ctrl.signal;
      const res = await fetch("/api/teacher-agent/audio/transcriptions", fetchOpts);
      if (myGen !== _voiceSessionGen) return;
      const data = res ? await res.json().catch(() => null) : null;
      if (myGen !== _voiceSessionGen) return;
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
      if (myGen !== _voiceSessionGen) return;
      if (err && err.name === "AbortError") {
        commitVoiceText(liveFallback, sendAfter);
        return;
      }
      if (liveFallback) {
        commitVoiceText(liveFallback, sendAfter);
      } else {
        if (o.hadSpeech) notify("Ошибка распознавания речи: " + (err && err.message ? err.message : "сеть"));
        commitVoiceText("", sendAfter);
      }
    } finally {
      if (abortTimer) clearTimeout(abortTimer);
      if (_voiceAbortCtrl === ctrl) _voiceAbortCtrl = null;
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


  function toggleVoiceFromShortcut() {
    if (state.voiceBusy) {
      abortVoiceBusy();
      return;
    }
    if (state.listening || _voiceStarting) {
      stopVoiceRecording(false, { sendAfter: false });
      return;
    }
    if (typeof TA.startVoiceCapture === "function") TA.startVoiceCapture();
  }


    async function startVoiceCapture() {
      if (state.voiceBusy) {
        abortVoiceBusy();
        return;
      }
      if (state.listening || _voiceStarting) {
        stopVoiceRecording(false, { sendAfter: false });
        return;
      }
      _voiceSessionGen += 1;
      const myGen = _voiceSessionGen;
      resetVoiceDraftBuffers();
      _voiceCancelled = false;
      _voiceSendAfterStop = false;
      _voiceStartedAt = Date.now();
      _voiceLastSpeechAt = _voiceStartedAt;

      const Rec = root.SpeechRecognition || root.webkitSpeechRecognition;
      const hasMedia = typeof navigator !== "undefined" && navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === "function" && typeof root.MediaRecorder === "function";

      const focusChatInputSoon = () => {
        if (typeof setTimeout === "function") {
          setTimeout(() => {
            try {
              const ta = typeof document !== "undefined" && document.getElementById ? document.getElementById("ta-chat-input") : null;
              if (ta && !ta.disabled && typeof ta.focus === "function") ta.focus({ preventScroll: true });
            } catch (e) {}
          }, 0);
        }
      };

      const startMediaRecorderCapture = async (gen) => {
        if (!hasMedia) return false;
        _voiceStarting = true;
        state.listening = true;
        state.voiceSec = 0;
        renderApp();
        focusChatInputSoon();
        try {
          _voiceChunks = [];
          const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
          if (gen !== _voiceSessionGen || _voiceCancelled || !state.listening) {
            if (stream && typeof stream.getTracks === "function") {
              stream.getTracks().forEach((tr) => { try { tr.stop(); } catch (e) {} });
            }
            _voiceStarting = false;
            return false;
          }
          _voiceStarting = false;
          _voiceStream = stream;
          const rec = new root.MediaRecorder(_voiceStream);
          _voiceRecorder = rec;
          rec.ondataavailable = (ev) => {
            if (ev && ev.data && ev.data.size > 0) _voiceChunks.push(ev.data);
          };
          rec.onstop = () => {
            if (gen !== _voiceSessionGen) {
              if (_voiceStopGuardTimer) { clearTimeout(_voiceStopGuardTimer); _voiceStopGuardTimer = null; }
              return;
            }
            const chunks = _voiceChunks.slice();
            const mimeType = (rec && rec.mimeType) || "audio/webm";
            const liveFallback = String((_voiceLiveFinal + " " + _voiceLiveInterim) || state.voiceInterim || "").trim();
            const sendAfter = Boolean(_voiceSendAfterStop);
            const hadSpeech = Boolean(_voiceHeardSpeech || liveFallback);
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
            transcribeRecordedBlob(rawBlob, { liveFallback, sendAfter, hadSpeech, gen });
          };
          rec.onerror = () => {
            if (gen !== _voiceSessionGen) return;
            cleanupVoiceCapture();
            resetVoiceDraftBuffers();
            state.listening = false;
            state.voiceBusy = false;
            state.voiceSec = 0;
            notify("Ошибка записи с микрофона");
            renderApp();
          };
          rec.start();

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
                if (gen !== _voiceSessionGen || !state.listening || !_voiceAnalyser) return;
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
                } else if (_voiceHeardSpeech && (now - _voiceLastSpeechAt >= 2200)) {
                  stopVoiceRecording(false, { sendAfter: false });
                } else if (!_voiceHeardSpeech && (now - _voiceStartedAt >= 8000)) {
                  stopVoiceRecording(true);
                }
              }, 75);
            } catch (e) { /* без AudioContext продолжаем обычную запись */ }
          }
          return true;
        } catch (err) {
          _voiceStarting = false;
          if (gen !== _voiceSessionGen) return false;
          cleanupVoiceCapture();
          resetVoiceDraftBuffers();
          state.listening = false;
          state.voiceBusy = false;
          state.voiceSec = 0;
          renderApp();
          notify("Разрешите доступ к микрофону в браузере");
          return false;
        }
      };

      // Приоритет 1: мгновенный нативный SpeechRecognition (0 мс старт и 0 мс стоп, без задержки getUserMedia и WAV)
      if (Rec) {
        try {
          const rec = new Rec();
          _voiceSpeechRec = rec;
          rec.lang = "ru-RU";
          rec.continuous = true;
          rec.interimResults = true;
          const armSilenceTimer = () => {
            if (_voiceSilenceTimer) clearTimeout(_voiceSilenceTimer);
            if (typeof setTimeout === "function") {
              _voiceSilenceTimer = setTimeout(() => {
                if (myGen === _voiceSessionGen && state.listening) {
                  if (_voiceHeardSpeech) stopVoiceRecording(false, { sendAfter: false });
                  else stopVoiceRecording(true);
                }
              }, _voiceHeardSpeech ? 2200 : 8000);
            }
          };
          rec.onresult = (ev) => {
            if (myGen !== _voiceSessionGen || !ev || !ev.results) return;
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
            armSilenceTimer();
          };
          rec.onerror = (ev) => {
            if (myGen !== _voiceSessionGen) return;
            const errCode = String((ev && ev.error) || "");
            if (
              hasMedia &&
              !_voiceCancelled &&
              (errCode === "service-not-allowed" || errCode === "network" || errCode === "language-not-supported" || errCode === "audio-capture")
            ) {
              cleanupVoiceCapture();
              startMediaRecorderCapture(myGen);
              return;
            }
            if (state.listening) stopVoiceRecording(true);
          };
          rec.onend = () => {
            if (myGen !== _voiceSessionGen) return;
            if (state.listening && !_voiceRecorder) {
              const liveTxt = String((_voiceLiveFinal + " " + _voiceLiveInterim) || state.voiceInterim || "").trim();
              cleanupVoiceCapture();
              commitVoiceText(liveTxt, _voiceSendAfterStop);
            }
          };
          state.listening = true;
          state.voiceSec = 0;
          rec.start();
          armSilenceTimer();
          renderApp();
          focusChatInputSoon();
          return;
        } catch (err) {
          _voiceSpeechRec = null;
          state.listening = false;
        }
      }

      if (hasMedia) {
        await startMediaRecorderCapture(myGen);
        return;
      }

      notify("Голосовой ввод доступен в браузерах с микрофоном");
    }
    TA.startVoiceCapture = startVoiceCapture;


  TA.buildVoiceMirrorInnerHTML = buildVoiceMirrorInnerHTML;
  TA.chatInputPlaceholder = chatInputPlaceholder;
  TA.syncChatInputHeight = syncChatInputHeight;
  TA.syncVoiceMirrorDom = syncVoiceMirrorDom;
  TA.encodeAudioBufferToWav = encodeAudioBufferToWav;
  TA.blobToWavBlob = blobToWavBlob;
  TA.resetVoiceDraftBuffers = resetVoiceDraftBuffers;
  TA.commitVoiceText = commitVoiceText;
  TA.abortVoiceBusy = abortVoiceBusy;
  TA.cleanupVoiceCapture = cleanupVoiceCapture;
  TA.stopVoiceRecording = stopVoiceRecording;
  TA.transcribeRecordedBlob = transcribeRecordedBlob;
  TA.stopSaluteSpeech = stopSaluteSpeech;
  TA.speakTextWithSaluteSpeech = speakTextWithSaluteSpeech;
  TA.toggleVoiceFromShortcut = toggleVoiceFromShortcut;
  TA.startVoiceCapture = startVoiceCapture;
})();
