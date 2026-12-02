/* Фасад кабинета преподавателя: вкладки «Заявки» и «Профиль», сборка кабинета и обработчики событий. */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : window;
  const EGE = (root.EGE = root.EGE || {});
  const {
    esc, plural, initials,
    WEEK_DAYS_RU: TC_DAYS_UI, SCHED_HOURS_RU: TC_HOURS_UI,
    sortDows: tcSortDows, formatDaysShort: tcDaysShort, formatWeeklyBotPhrase: tcBotPhrase,
    readResizedPhotoFile
  } = EGE.utils || { esc: (s) => String(s || ""), plural: (n, a) => a, initials: () => "П" };
  const { icon, sakhaPatternSVG, sakhaOhyorHTML, GOOGLE_SVG, GITHUB_SVG, TELEGRAM_SVG } = EGE.ui || { icon: () => "", sakhaPatternSVG: () => "", sakhaOhyorHTML: () => "", GOOGLE_SVG: "", GITHUB_SVG: "", TELEGRAM_SVG: "" };
  const { priceHeadlineHTML, priceDiffTagsHTML, feeSplitHTML, hhSelectHTML, hhMultiSelectHTML, tutorAvatarHTML } = EGE.hh || { priceHeadlineHTML: () => "", priceDiffTagsHTML: () => "", feeSplitHTML: () => "", hhSelectHTML: null, hhMultiSelectHTML: null, tutorAvatarHTML: null };

  const TC = EGE._tutorCab;
  const {
    TC_LS_KEY, DAY_MS, FOUR_HOURS_MS, DAY_LIST, EXAM_OPTIONS, FORMAT_OPTIONS,
    CITY_OPTIONS, TZ_OPTIONS, WA_LEAD_OPTIONS, DEFAULT_WA_LEADS, AUTO_CHANNELS, AUTO_BUMP_HOURS, HOURS_24,
    GOAL_PRESETS, QUICK_TEMPLATES, DEFAULT_REQUESTS, DEFAULT_STUDENTS,
    SAMPLE_GCAL_ICS, MIN_PAYOUT_RUB, PAYOUT_BANKS, validateInn12,
    isDevDemoMode, setDemoMode, hydrateFromBackend, ensureServerHydrated, resetSession,
    getCtx, configure, getTDATA, getTutorSlug, syncTutorCalendar, publishRtUpdate,
    formatPhone, formatTelegram, formatCardMask, normalizeChannelList, normalizeLeadList,
    copyStr, formatTimestamp, defaultState, tState, saveState,
    markSwitchAnim, consumeSwitchAnimClass,
    ensureTelemostUrl, resolveLessonContacts, getLessonNotifyConfig, getLessonPaymentState, renderLessonNotifyHTML, renderLessonPaymentHTML,
    checkAutoBumpDue, formatCountdown, autoBumpRemainingMs, manualBumpRemainingMs,
    payRemindRemainingMs, markPayRemindAnim,
    ensureCountdownTimer, ensureRealtimeConnected, clampStep, profileCompleteness,
    buildMarketTutorPayload, normalizeSlotsMap, countSlots, mergeAllProfileSlots,
    createEmptySearchProfile, getEditingSearchProfile, syncProfileMirror, applyServerProfile, applyServerProfiles,
    syncPublishedTutor, dayDowFromLabel, syncedRequests,
    findReq, updateReq, pendingCount, calcLessonSplit, renderDataTable, getTab, setTab, getStudentsSubView, setStudentsSubView, toggleArrayVal,
    parseTimeToMinutes, formatMinutesToHHMM, snapToQuarter, openCalAddDraft
  } = TC;

  const { renderCalendarTab, renderLeadsTab, formatWaReminderText, studentWaHref, studentReminderUrl } = TC;
  const { renderPayoutStatsBlocks, renderPayoutWalletSection, renderPayoutHistorySection, getWalletSummary, recordDeposit, rollbackDeposit, applyServerSummary, sideBalanceWidgetHTML, desktopDockHTML, mobileTopWidgetHTML, payoutModalHTML, submitPayout, viewPayouts } = TC;
  let tcNameSaveTimer = null;

  function getReqCurrentDows(req) {
    const sp = req && req.schedulePlan;
    if (sp && sp.altDows && sp.altDows.length) return tcSortDows(sp.altDows);
    if (sp && sp.dows && sp.dows.length) return tcSortDows(sp.dows);
    if (req && Array.isArray(req.dows) && req.dows.length) return tcSortDows(req.dows);
    const reqDow = req && req.dow != null && req.dow !== "" ? Number(req.dow) : NaN;
    if (Number.isInteger(reqDow) && reqDow >= 0 && reqDow <= 6) return [reqDow];
    return [6];
  }

  function getReqCurrentHour(req) {
    const sp = req && req.schedulePlan;
    return String((sp && sp.altHour) || (sp && sp.hour) || (req && req.hour) || "16:00");
  }

  function ensureReqScheduleDraft(st, req) {
    const drafts = st.schedAltDrafts || (st.schedAltDrafts = {});
    if (!drafts[req.id]) {
      drafts[req.id] = {
        dows: getReqCurrentDows(req),
        hour: getReqCurrentHour(req)
      };
    }
    return drafts[req.id];
  }

  function renderTutorScheduleEditorHTML(req, st) {
    if (!req) return "";
    const dr = ensureReqScheduleDraft(st, req);
    const dows = tcSortDows(dr.dows);
    const ready = dows.length >= 1;
    return `<div class="tc-sched-box is-editing" data-sched-editor="${esc(req.id)}">
      <b class="small">Изменить расписание:</b>
      <div class="tc-sched-days-grid">
        ${TC_DAYS_UI.map((d) => `<button type="button" class="chip-btn${dows.includes(d.dow) ? " on" : ""}" data-a="tc-sched-alt-day" data-id="${esc(req.id)}" data-dow="${d.dow}">${d.short}</button>`).join("")}
      </div>
      <div class="tc-sched-hours-grid">
        ${HOURS_24.map((h) => `<button type="button" class="chip-btn${dr.hour === h ? " on" : ""}" data-a="tc-sched-alt-hour" data-id="${esc(req.id)}" data-hour="${h}">${h}</button>`).join("")}
      </div>
      <div class="tc-sched-actions">
        <button type="button" class="btn confirm sm" data-a="tc-sched-save" data-id="${esc(req.id)}"${ready ? "" : " disabled"}>Сохранить расписание</button>
        <button type="button" class="btn soft sm" data-a="tc-sched-alt-send" data-id="${esc(req.id)}"${ready ? "" : " disabled"}>Предложить ученику</button>
        <button type="button" class="btn ghost sm" data-a="tc-sched-alt-cancel" data-id="${esc(req.id)}">Отмена</button>
      </div>
    </div>`;
  }

  function renderTutorScheduleBotHTML(req, st) {
    const sp = req && req.schedulePlan;
    if (!sp || sp.status === "needs_pick") return "";
    if (st.schedAltId === req.id) return "";
    const weekly = sp.weekly !== false;
    if (sp.status === "sent_to_tutor") {
      return `<div class="tc-sched-box" style="display:grid;gap:6px;padding:8px 10px;border-radius:10px;border:1px solid color-mix(in srgb,var(--accent) 28%,transparent);background:var(--accent-soft);width:100%">
        <b class="small" style="color:var(--accent)">Бот Вектора: ученик хочет заниматься ${esc(sp.botText || tcBotPhrase(sp.dows, sp.hour, weekly))}</b>
        <div class="row" style="gap:6px;flex-wrap:wrap">
          <button type="button" class="btn confirm sm" data-a="tc-sched-accept" data-id="${esc(req.id)}">Подтвердить график</button>
          <button type="button" class="btn soft sm" data-a="tc-sched-alt-open" data-id="${esc(req.id)}">Выбрать другие даты</button>
        </div>
      </div>`;
    }
    if (sp.status === "tutor_proposed") {
      return `<div class="tc-sched-box" style="display:grid;gap:4px;padding:8px 10px;border-radius:10px;border:1px solid color-mix(in srgb,var(--notif) 32%,transparent);background:var(--notif-soft);width:100%">
        <span class="small">Предложили ученику: <b>${esc(tcDaysShort(sp.altDows))} · ${esc(sp.altHour || "17:00")}</b> · ждём подтверждения</span>
      </div>`;
    }
    return `<div class="tc-sched-box" style="display:grid;gap:6px;padding:8px 10px;border-radius:10px;border:1px solid color-mix(in srgb,var(--confirm) 30%,transparent);background:var(--confirm-soft);width:100%">
      <span class="small" style="color:var(--confirm)"><b>✓ График закреплён:</b> ${esc(tcDaysShort(sp.dows))} · ${esc(sp.hour || req.hour)}${weekly ? " · каждую неделю" : ""}</span>
      <div class="row" style="gap:6px;flex-wrap:wrap">
        <button type="button" class="btn soft sm" data-a="tc-sched-alt-open" data-id="${esc(req.id)}">Выбрать другие даты</button>
      </div>
    </div>`;
  }

  function renderRequestCard(req, st, isFirstPending) {
    const TDATA = getTDATA();
    const bidRate = Number(req.counterPrice || req.offerPrice) || st.profile.price;
    const tutorRate = Number(req.tutorPrice) || st.profile.price;
    const mktRate = Number(req.marketPrice) || Math.round(tutorRate * 1.25);
    const sp = typeof calcLessonSplit === "function"
      ? calcLessonSplit(bidRate, req, TDATA)
      : (TDATA && typeof TDATA.commissionSplit === "function"
        ? TDATA.commissionSplit(bidRate)
        : { total: bidRate, fee: Math.round(bidRate * 0.05), sbpFee: Math.round(bidRate * 0.01), payout: Math.max(0, bidRate - Math.round(bidRate * 0.05) - Math.round(bidRate * 0.01)), pct: 5, sbpPct: 1 });
    const isPending = req.status === "pending";
    const isAccepted = req.status === "accepted";
    const isCountered = req.status === "countered";
    const isCompleted = req.status === "completed";
    const isCancelled = req.status === "declined" || req.status === "cancelled";

    const isRateChanged = bidRate !== Number(req.offerPrice);
    const statusBadge = isCompleted
      ? `<span class="chip confirm">✓ Проведён</span>`
      : isAccepted
        ? `<span class="chip confirm">✓ Подтверждено</span>`
        : isCountered
          ? `<span class="chip accent">Предложена ставка ${bidRate.toLocaleString("ru-RU")} ₽/ч</span>`
          : isCancelled
            ? `<span class="chip bad">${req.status === "cancelled" ? "Отменено" : "Отклонено"}</span>`
            : "";

    const reqPriceHTML = bidRate !== tutorRate
      ? `<s class="hh-price-old num">${tutorRate.toLocaleString("ru-RU")} ₽</s><b class="hh-price-now num">${bidRate.toLocaleString("ru-RU")} ₽/ч</b>`
      : `<b class="hh-price-now num">${bidRate.toLocaleString("ru-RU")} ₽/ч</b>`;
    const rawDiffHtml = priceDiffTagsHTML({ tutorPrice: tutorRate, marketPrice: mktRate, offerPrice: bidRate, qualBadge: "Повышенная ставка · Профи" });
    const diffTags = rawDiffHtml.match(/<span\b[^>]*>[\s\S]*?<\/span>/g) || [];

    return `<article class="tc-req-card${isPending ? " is-pending" : (isAccepted || isCompleted) ? " is-accepted" : ""}"${isFirstPending ? ' id="tc-first-pending"' : ""}>
      <div class="tc-req-head">
        <div class="tc-req-who">
          <span class="tutor-avatar" aria-hidden="true">${esc(initials(req.studentName))}</span>
          <div class="stack" style="gap:1px;min-width:0;flex:1 1 0">
            <b>${esc(req.studentName)}</b>
            <div class="small muted">${esc(req.exam)} · ${esc(req.subjectName)}</div>
          </div>
        </div>
        <div class="tc-req-head-right">
          ${statusBadge}
          <div class="hh-price-row tc-req-price-row">${reqPriceHTML}</div>
        </div>
      </div>

      <div class="tc-req-meta-stack">
        ${req.status === "accepted"
          ? `<button type="button" class="tc-req-slot-btn${st.schedAltId === req.id ? " is-open" : ""}" data-a="tc-sched-alt-open" data-id="${esc(req.id)}" aria-expanded="${st.schedAltId === req.id ? "true" : "false"}">
              <span class="tc-req-slot-main">${icon("cal")}<span>${esc(req.dayLabel)} · <b class="num">${esc(req.hour)}</b> · ${esc(req.format || "Онлайн")}</span></span>
              <span class="tc-req-slot-edit">${st.schedAltId === req.id ? "Свернуть" : "Изменить"}</span>
            </button>
            ${st.schedAltId === req.id ? renderTutorScheduleEditorHTML(req, st) : ""}`
          : `<div class="tc-req-slot-line">${icon("cal")}<span>${esc(req.dayLabel)} · <b class="num">${esc(req.hour)}</b> · ${esc(req.format || "Онлайн")}</span></div>`}

        ${diffTags.length ? `<div class="tc-req-price-block">
          <div class="hh-diff-strip is-1row">
            <div class="tc-diff-row">${diffTags.join("")}</div>
          </div>
        </div>` : ""}
      </div>

      ${req.note ? `<div class="tc-req-quote">${esc(req.note)}</div>` : ""}

      ${(isPending || isCountered) ? `<div class="tc-req-offer-bar">
        <div class="hh-price-stepper compact">
          <button type="button" class="hh-step-btn" data-a="tc-req-step" data-id="${esc(req.id)}" data-step="-50">−50 ₽</button>
          <div class="hh-step-readout"><b class="num">${bidRate.toLocaleString("ru-RU")} ₽/ч</b></div>
          <button type="button" class="hh-step-btn" data-a="tc-req-step" data-id="${esc(req.id)}" data-step="50">+50 ₽</button>
        </div>
        <div class="tc-req-actions">
          ${isRateChanged
            ? `<button type="button" class="btn sm" data-a="tc-req-counter" data-id="${esc(req.id)}"><span>Отправить контр-ставку ${bidRate.toLocaleString("ru-RU")} ₽</span></button>`
            : `<button type="button" class="btn confirm sm" data-a="tc-req-accept" data-id="${esc(req.id)}">${icon("check")}<span>Подтвердить ${bidRate.toLocaleString("ru-RU")} ₽</span></button>`}
          <button type="button" class="btn ghost sm" data-a="tc-req-decline" data-id="${esc(req.id)}">Отклонить</button>
        </div>
      </div>` : isAccepted ? (() => {
        const tmUrl = typeof ensureTelemostUrl === "function" ? ensureTelemostUrl(st, req) : "";
        const reqNameLower = String(req.studentName || "").trim().toLowerCase();
        const stuMatch = (st.students || []).find((x) => x && ((req.studentId && x.id === req.studentId) || (reqNameLower && String(x.name || "").trim().toLowerCase() === reqNameLower))) || null;
        const contacts = typeof resolveLessonContacts === "function"
          ? resolveLessonContacts(st, req, stuMatch)
          : { entity: { id: req.id, name: req.studentName, whatsapp: req.whatsapp || (isDevDemoMode() ? "79142100511" : ""), telegram: req.telegram || "", maxHandle: req.maxHandle || "" }, available: null };
        return `<div class="stack tc-req-accepted-body" style="gap:8px;width:100%">
          ${renderTutorScheduleBotHTML(req, st)}
          ${typeof renderLessonPaymentHTML === "function" ? renderLessonPaymentHTML(st, req, stuMatch) : ""}
          <div class="tc-connect-row${tmUrl ? "" : " is-no-video"}">
            ${tmUrl ? `<a class="btn soft sm bid-telemost-join tc-connect-btn" href="${esc(tmUrl)}" target="_blank" rel="noopener noreferrer" title="Подключиться к видеоуроку (Яндекс Телемост)">${icon("video")}<span>Подключиться</span></a>` : ""}
            ${EGE.kit && typeof EGE.kit.messengerLinksHTML === "function"
              ? EGE.kit.messengerLinksHTML({
                  entity: contacts.entity,
                  available: contacts.available,
                  message: `Здравствуйте, ${req.studentName}! Подтверждаю урок (${req.subjectName}, ${req.dayLabel} в ${req.hour}) через Вектор.`,
                  primaryTitle: "Написать ученику · WhatsApp",
                  iconOnly: true,
                  allowHoldAdd: true,
                  compact: true
                })
              : `<button type="button" class="btn confirm sm" data-a="tc-req-msg" data-id="${esc(req.id)}">${icon("msg")}<span>Написать</span></button>`}
          </div>
          <div class="small muted tc-hold-hint">Удерживайте иконку, чтобы изменить контакт</div>
          ${typeof renderLessonNotifyHTML === "function" ? renderLessonNotifyHTML(st, req, stuMatch) : ""}
        </div>`;
      })() : isCompleted ? `
        <div class="stack" style="gap:6px;width:100%">
          <div class="small" style="color:var(--confirm)"><b>Урок завершён</b> · выплата <b class="num">${sp.payout.toLocaleString("ru-RU")} ₽</b> зачислена на баланс</div>
        </div>` : (!req.fromServer ? `
        <div class="row" style="gap:8px">
          <button type="button" class="btn soft sm" data-a="tc-req-restore" data-id="${esc(req.id)}">Вернуть в рассмотрение</button>
        </div>` : "")}
    </article>`;
  }

  let _slotPaintBound = false;
  let _slotPaintSuppressClickUntil = 0;

  function commitProfileSlots(st, p, rtSummary, toastMsg) {
    syncProfileMirror(st);
    syncPublishedTutor(st);
    saveState();
    if (!st.creatingSearchProfile && typeof isServerProfileId === "function" && isServerProfileId(p.id)) {
      if (typeof persistTutorProfileToServer === "function") persistTutorProfileToServer(st, p, { silent: true });
    }
    publishRtUpdate("calendar.slot.updated", "Обновлено окно в расписании", rtSummary, { tutorId: p.id || "" });
    syncTutorCalendar(st);
    if (toastMsg && typeof getCtx().toast === "function") getCtx().toast(toastMsg);
    if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
  }

  function ensureSlotPaintBound() {
    if (_slotPaintBound || typeof document === "undefined" || typeof document.addEventListener !== "function") return;
    _slotPaintBound = true;
    let drag = null;
    const setBtnPreview = (btn, on) => {
      if (!btn || !btn.classList) return;
      btn.classList.toggle("on", Boolean(on));
      if (typeof btn.setAttribute === "function") btn.setAttribute("aria-pressed", on ? "true" : "false");
      if (typeof btn.querySelector === "function") {
        const cnt = btn.querySelector(".hr-cnt");
        if (cnt) cnt.textContent = on ? "✓" : "—";
      }
    };
    const findHrBtn = (ev) => {
      let node = null;
      if (typeof document.elementFromPoint === "function" && Number.isFinite(ev.clientX) && Number.isFinite(ev.clientY)) {
        node = document.elementFromPoint(ev.clientX, ev.clientY);
      }
      if (!node) node = ev.target;
      if (!node || typeof node.closest !== "function") return null;
      const box = node.closest("#tc-sp-slots-box");
      if (!box) return null;
      return node.closest('.hr-cir[data-a="tc-slot-toggle"]');
    };
    document.addEventListener("pointerdown", (e) => {
      if (e.button !== undefined && e.button !== 0) return;
      const btn = findHrBtn(e);
      if (!btn || !btn.dataset || !btn.dataset.hour) return;
      drag = {
        active: true,
        dragged: false,
        targetOn: !btn.classList.contains("on"),
        startHour: String(btn.dataset.hour),
        hours: new Set([String(btn.dataset.hour)]),
        startBtn: btn
      };
    });
    document.addEventListener("pointermove", (e) => {
      if (!drag || !drag.active) return;
      const btn = findHrBtn(e);
      if (!btn || !btn.dataset || !btn.dataset.hour) return;
      const h = String(btn.dataset.hour);
      if (!drag.dragged && h === drag.startHour) return;
      if (!drag.dragged) {
        drag.dragged = true;
        setBtnPreview(drag.startBtn, drag.targetOn);
      }
      if (!drag.hours.has(h)) drag.hours.add(h);
      setBtnPreview(btn, drag.targetOn);
    });
    const finishDrag = () => {
      if (!drag || !drag.active) {
        drag = null;
        return;
      }
      const cur = drag;
      drag = null;
      if (!cur.dragged || !cur.hours.size) return;
      _slotPaintSuppressClickUntil = Date.now() + 120;
      const st = tState();
      const dow = st.activeDow || "6";
      const p = getEditingSearchProfile(st);
      p.slots = normalizeSlotsMap(p.slots);
      const set = new Set(Array.isArray(p.slots[dow]) ? p.slots[dow] : []);
      cur.hours.forEach((h) => {
        if (cur.targetOn) set.add(h);
        else set.delete(h);
      });
      p.slots[dow] = Array.from(set).sort();
      commitProfileSlots(st, p, `${dow}: ${p.slots[dow].length} ч`);
    };
    document.addEventListener("pointerup", finishDrag);
    document.addEventListener("pointercancel", finishDrag);
    document.addEventListener("click", (e) => {
      if (Date.now() < _slotPaintSuppressClickUntil && e.target && typeof e.target.closest === "function" && e.target.closest('#tc-sp-slots-box .hr-cir[data-a="tc-slot-toggle"]')) {
        e.preventDefault();
        e.stopPropagation();
      }
    }, true);
  }

  function renderSlotsPanelHTML(st, TDATA, sp) {
    ensureSlotPaintBound();
    const targetSp = sp || getEditingSearchProfile(st);
    const activeDayObj = DAY_LIST.find((d) => d.dow === st.activeDow) || DAY_LIST[5];
    const slotsMap = normalizeSlotsMap(targetSp && targetSp.slots);
    const daySlots = Array.isArray(slotsMap[activeDayObj.dow]) ? slotsMap[activeDayObj.dow] : [];
    const totalSlotsCount = countSlots(slotsMap);
    const hours = Array.isArray(HOURS_24) && HOURS_24.length ? HOURS_24 : Array.from({ length: 24 }, (_, h) => `${String(h).padStart(2, "0")}:00`);
    const MORNING_HRS = ["08:00", "09:00", "10:00", "11:00", "12:00"];
    const AFTERNOON_HRS = ["13:00", "14:00", "15:00", "16:00", "17:00"];
    const EVENING_HRS = ["18:00", "19:00", "20:00", "21:00", "22:00"];
    const hasAll = (arr) => arr.every((h) => daySlots.includes(h));
    const isDayAll = hours.length > 0 && daySlots.length >= hours.length;
    const isWeekAll = totalSlotsCount >= hours.length * DAY_LIST.length;
    const wdShort = activeDayObj.wd;
    return `<div class="stack tc-sp-slots-box" id="tc-sp-slots-box" role="region" aria-label="Свободные окна профиля 00:00–23:00">
      <div class="row between" style="gap:8px;flex-wrap:wrap;align-items:center">
        <div>
          <div class="eyebrow">4. Свободные окна профиля · 00:00–23:00</div>
          <h3 class="h2">Свободные окна (${totalSlotsCount})</h3>
        </div>
        <span class="chip accent num">${esc(wdShort)}: ${daySlots.length} ч</span>
      </div>
      <div class="cal-days is-7days" aria-label="День недели">
        ${DAY_LIST.map((d) => {
          const cnt = Array.isArray(slotsMap[d.dow]) ? slotsMap[d.dow].length : 0;
          return `<button type="button" class="day-cir${st.activeDow === d.dow ? " on" : ""}" data-a="tc-day" data-dow="${d.dow}" aria-pressed="${st.activeDow === d.dow}">
            <span class="day-wd">${d.wd}</span>
            <span class="day-dot">${cnt}</span>
            <span class="day-cnt">${cnt ? "откр." : "выкл."}</span>
          </button>`;
        }).join("")}
      </div>
      <div class="tc-slots-toolbar" role="group" aria-label="Быстрый выбор окон">
        <div class="tc-slots-tool-row">
          <span class="tc-slots-tool-lbl">На ${esc(wdShort)}:</span>
          <button type="button" class="tc-slot-preset${isDayAll ? " on" : ""}" data-a="tc-slot-bulk" data-mode="day-all">Весь день</button>
          <button type="button" class="tc-slot-preset${hasAll(MORNING_HRS) ? " on" : ""}" data-a="tc-slot-bulk" data-mode="day-morning">Утро 08–12</button>
          <button type="button" class="tc-slot-preset${hasAll(AFTERNOON_HRS) ? " on" : ""}" data-a="tc-slot-bulk" data-mode="day-afternoon">День 13–17</button>
          <button type="button" class="tc-slot-preset${hasAll(EVENING_HRS) ? " on" : ""}" data-a="tc-slot-bulk" data-mode="day-evening">Вечер 18–22</button>
          <button type="button" class="tc-slot-preset is-danger" data-a="tc-slot-bulk" data-mode="day-clear"${daySlots.length ? "" : " disabled"}>Очистить</button>
        </div>
        <div class="tc-slots-tool-row">
          <span class="tc-slots-tool-lbl">На неделю:</span>
          <button type="button" class="tc-slot-preset" data-a="tc-slot-bulk" data-mode="copy-all"${daySlots.length ? "" : " disabled"}>Как в ${esc(wdShort)} → все дни</button>
          <button type="button" class="tc-slot-preset" data-a="tc-slot-bulk" data-mode="copy-weekdays"${daySlots.length ? "" : " disabled"}>Как в ${esc(wdShort)} → Пн–Пт</button>
          <button type="button" class="tc-slot-preset${isWeekAll ? " on" : ""}" data-a="tc-slot-bulk" data-mode="week-all">Вся неделя 24/7</button>
          <button type="button" class="tc-slot-preset is-danger" data-a="tc-slot-bulk" data-mode="week-clear"${totalSlotsCount ? "" : " disabled"}>Сбросить всё</button>
        </div>
      </div>
      <div class="hour-circles" aria-label="Часы на день">
        ${hours.map((h) => {
          const on = daySlots.includes(h);
          return `<button type="button" class="hr-cir${on ? " on" : ""}" data-a="tc-slot-toggle" data-hour="${h}" aria-pressed="${on}">
            <span>${h}</span>
            <span class="hr-cnt">${on ? "✓" : "—"}</span>
          </button>`;
        }).join("")}
      </div>
      <span class="small muted">Нажмите или проведите мышкой по часам, чтобы быстро отметить интервал на ${esc(activeDayObj.full.toLowerCase())}.</span>
    </div>`;
  }


  function renderRequestsTab(st, TDATA, allReqs, pendingList, acceptedList) {
    const reqFilter = ["pending", "accepted"].includes(st.filter) ? st.filter : "all";
    const firstPending = allReqs.find((r) => r.status === "pending");
    const firstPendingId = firstPending ? firstPending.id : "";
    const filteredReqs = allReqs.filter((r) => {
      if (reqFilter === "pending" && r.status !== "pending") return false;
      if (reqFilter === "accepted" && r.status !== "accepted") return false;
      return true;
    });

    const isProd = !isDevDemoMode();
    const ctxStore = getCtx().store;
    const isAuthed = !!(ctxStore && ctxStore.user);

    let cardsHtml = "";
    if (isProd && !isAuthed) {
      cardsHtml = `<div class="empty" id="tc-prod-auth-empty">
        <b>Войдите в аккаунт преподавателя</b>
        <span>После авторизации здесь появятся реальные заявки учеников, расписание уроков и ваш баланс на вывод.</span>
        <button type="button" class="btn sm" data-a="auth-modal-open">Войти или зарегистрироваться</button>
      </div>`;
    } else if (isProd && st._serverLoading && !st._serverLoaded) {
      cardsHtml = `<div class="empty" id="tc-requests-loading">
        <b>Загружаем заявки и данные кабинета…</b>
        <span>Получаем актуальный список бронирований и баланс эскроу с сервера.</span>
      </div>`;
    } else if (filteredReqs.length) {
      const renderReqGrid = (list) => `<div class="tc-req-list${list.length === 1 ? " is-single" : ""}">${list.map((r) => renderRequestCard(r, st, r.id === firstPendingId)).join("")}</div>`;
      if (reqFilter === "all") {
        const pendingGroup = filteredReqs.filter((r) => r.status === "pending" || r.status === "countered");
        const acceptedGroup = filteredReqs.filter((r) => r.status === "accepted");
        const otherGroup = filteredReqs.filter((r) => r.status !== "pending" && r.status !== "countered" && r.status !== "accepted");
        const groups = [
          { key: "pending", title: "Ждут ответа", tone: "accent", items: pendingGroup },
          { key: "accepted", title: "Принятые", tone: "good", items: acceptedGroup },
          { key: "other", title: "Завершённые и отклонённые", tone: "", items: otherGroup }
        ].filter((g) => g.items.length);
        cardsHtml = groups.length > 1
          ? `<div class="tc-req-groups">${groups.map((g) => `<div class="tc-req-group" data-req-group="${g.key}"><div class="tc-req-group-head"><span class="tc-req-group-title">${g.title}</span><span class="chip${g.tone ? " " + g.tone : ""} num">${g.items.length}</span></div>${renderReqGrid(g.items)}</div>`).join("")}</div>`
          : renderReqGrid(filteredReqs);
      } else {
        cardsHtml = renderReqGrid(filteredReqs);
      }
    } else if (isProd && allReqs.length === 0) {
      cardsHtml = `<div class="empty" id="tc-requests-empty">
        <b>Входящих заявок пока нет</b>
        <span>${st.published
          ? "Ваша анкета опубликована в каталоге — новые ставки и отклики учеников появятся здесь автоматически."
          : "Создайте профиль для поиска и откройте свободные окна во вкладке «Профиль»."}</span>
        <div class="row" style="gap:8px;flex-wrap:wrap;justify-content:center">
          ${!st.published
            ? `<button type="button" class="btn sm" data-a="tc-tab" data-tab="profile">Заполнить анкету</button>`
            : `<button type="button" class="btn soft sm" data-a="tc-tab" data-tab="leads">Запросы учеников</button>`}
          <button type="button" class="btn ghost sm" data-a="tc-refresh-server">Обновить</button>
        </div>
      </div>`;
    } else {
      cardsHtml = `<div class="empty">
        <b>По выбранному фильтру заявок нет</b>
        <span>${isProd ? "Сбросьте фильтр или обновите список заявок." : "Сбросьте фильтр или обновите пример заявок."}</span>
        <div class="row" style="gap:8px;flex-wrap:wrap;justify-content:center">
          <button type="button" class="btn soft sm" data-a="tc-req-tbl-filter" data-v="all">Показать все заявки</button>
        </div>
      </div>`;
    }

    const reqHeading = reqFilter === "pending"
      ? "Ожидающие заявки учеников"
      : reqFilter === "accepted"
        ? "Принятые заявки учеников"
        : "Входящие заявки учеников";

    return `<div class="stack" style="gap:16px">
      <section class="stack tc-req-section" id="tc-requests-table" aria-label="${reqHeading}">
        <h2 class="h2">${reqHeading}</h2>

        <div class="hh-seg equal tc-req-filter-seg" role="group" aria-label="Фильтр заявок">
          <button type="button" data-a="tc-req-tbl-filter" data-v="all" aria-pressed="${reqFilter === "all"}">Все (${allReqs.length})</button>
          <button type="button" data-a="tc-req-tbl-filter" data-v="pending" aria-pressed="${reqFilter === "pending"}">Ждут (${pendingList.length})</button>
          <button type="button" data-a="tc-req-tbl-filter" data-v="accepted" aria-pressed="${reqFilter === "accepted"}">Принято (${acceptedList.length})</button>
        </div>

        ${cardsHtml}
      </section>
    </div>`;
  }

  function renderProfileTab(st, TDATA, baseSplit) {
    syncProfileMirror(st);
    const acc = st.account || {};
    const spList = Array.isArray(st.searchProfiles) ? st.searchProfiles : [];
    const isCreating = !!st.creatingSearchProfile;
    const p = getEditingSearchProfile(st);
    const isEditingExisting = !isCreating && !!st.spEditorOpen && spList.some((item) => item && item.id === String(p.id || ""));
    const showEditor = isCreating || isEditingExisting;
    const subjects = (TDATA && TDATA.SUBJECTS) ? TDATA.SUBJECTS : [{ id: "bio", name: "Биология" }];
    const subjectNameOf = (ids) => {
      const cleanIds = Array.isArray(ids) && ids.length ? ids : ["bio"];
      if (TDATA && typeof TDATA.subjectNamesForIds === "function") {
        const res = TDATA.subjectNamesForIds(cleanIds);
        if (Array.isArray(res) && res.length) return res.join(" · ");
      }
      return cleanIds.map((sid) => {
        const hit = subjects.find((item) => item.id === sid);
        return hit ? hit.name : sid;
      }).filter(Boolean).join(" · ");
    };
    const mergedForMeter = Object.assign({}, acc, p);
    const comp = profileCompleteness(mergedForMeter, p.slots);
    const effSplit = (TDATA && typeof TDATA.commissionSplit === "function") ? TDATA.commissionSplit(p.price) : baseSplit;
    const previewCard = (showEditor && st.profilePreview && EGE.views.marketplace && typeof EGE.views.marketplace.tutorCardHTML === "function")
      ? EGE.views.marketplace.tutorCardHTML(buildMarketTutorPayload(st, p))
      : "";
    const accPhoto = acc.hasPhoto === false ? "" : String(acc.photo || "");
    const avHTML = typeof tutorAvatarHTML === "function"
      ? tutorAvatarHTML({ photo: accPhoto, name: acc.name }, { cls: "lg" })
      : `<span class="tutor-avatar lg is-no-photo"><span>Без фото</span></span>`;
    const mRem = manualBumpRemainingMs(st);
    const ctxStore = getCtx().store || {};
    const ctxUi = getCtx().ui || {};
    const ctxUser = ctxStore.user || null;
    const ctxLp = (ctxUser && ctxUser.linkedProviders) || {};
    const profDoc = (ctxStore.docs && ctxStore.docs.profile && typeof ctxStore.docs.profile === "object") ? ctxStore.docs.profile : {};
    const openCh = String(st.msgrLinkOpen || "");
    const linkDrafts = st.msgrLinkDraft && typeof st.msgrLinkDraft === "object" ? st.msgrLinkDraft : {};

    const googleOAuthLinked = Boolean((ctxUser && ctxUser.authProvider === "google") || (ctxLp.google && ctxLp.google.connected));
    const profGoogleEmail = (profDoc.linkedGoogle && profDoc.linkedGoogle.connected) ? String(profDoc.linkedGoogle.email || "").trim() : "";
    const googleManualEmail = String(acc.google || profGoogleEmail || "").trim();
    const googleLinked = Boolean(googleOAuthLinked || googleManualEmail);
    const googleEmail = String((ctxLp.google && ctxLp.google.email) || googleManualEmail || (ctxUser && ctxUser.email) || "").trim();
    const canUnlinkGoogle = Boolean(googleLinked && !googleOAuthLinked);
    const hasServerGoogle = Boolean(ctxStore.authProviders && ctxStore.authProviders.google);
    const googleNextUrl = encodeURIComponent(((typeof location !== "undefined" && location.pathname) || "/tutor") + "#tutor-profile");

    const githubOAuthLinked = Boolean((ctxUser && ctxUser.authProvider === "github") || (ctxLp.github && ctxLp.github.connected));
    const profGithubHandle = (profDoc.linkedGithub && profDoc.linkedGithub.connected) ? String(profDoc.linkedGithub.username || "").trim() : "";
    const githubManualHandle = String(acc.github || profGithubHandle || "").trim();
    const githubLinked = Boolean(githubOAuthLinked || githubManualHandle);
    const githubHandle = String((ctxLp.github && ctxLp.github.username) || githubManualHandle || (ctxLp.github && ctxLp.github.email) || (ctxUser && ctxUser.authProvider === "github" && ctxUser.username) || "").trim();
    const canUnlinkGithub = Boolean(githubLinked && !githubOAuthLinked);
    const hasServerGithub = Boolean(ctxStore.authProviders && ctxStore.authProviders.github);
    const githubNextUrl = encodeURIComponent(((typeof location !== "undefined" && location.pathname) || "/tutor") + "#tutor-profile");

    const tgBot = ctxStore.telegramBinding && ctxStore.telegramBinding.chatId ? ctxStore.telegramBinding : null;
    const tgBotConnected = Boolean(tgBot);
    const tgServerHandle = (tgBot && tgBot.telegramUsername ? "@" + tgBot.telegramUsername : "")
      || (ctxLp.telegram && ctxLp.telegram.username ? "@" + ctxLp.telegram.username : "")
      || (ctxUser && ctxUser.authProvider === "telegram" && ctxUser.username ? "@" + ctxUser.username : "");
    const tgOAuthLinked = Boolean((ctxUser && ctxUser.authProvider === "telegram") || (ctxLp.telegram && ctxLp.telegram.connected));
    const hasManualTg = String(acc.telegram || "").trim().length >= 3;
    const tgLinked = Boolean(tgBotConnected || tgOAuthLinked || hasManualTg);
    const tgVal = formatTelegram(acc.telegram || tgServerHandle || "");
    const canUnlinkTg = Boolean(tgLinked && (tgBotConnected || hasManualTg || !tgOAuthLinked));
    const tgBotUsername = String(ctxStore.telegramBotUsername || "").trim().replace(/^@+/, "");
    const canLinkTgBot = Boolean(ctxStore.backend && ctxStore.user && tgBotUsername && EGE.api && EGE.api.telegram);
    const ctxMkt = typeof getCtx().mkt === "function" ? getCtx().mkt() : null;
    const vc = ctxMkt && ctxMkt.verifiedContact;
    const authed = Boolean(ctxStore.backend && ctxStore.user);
    const heroPhoto = acc.photo
      ? String(acc.photo)
      : (acc.hasPhoto === false && !profDoc.photo ? "" : String(profDoc.photo || (ctxUser && ctxUser.avatarUrl) || ""));
    const heroName = String((ctxUser && (!acc.name || acc.name === "Анна Соколова"))
      ? (profDoc.name || ctxUser.displayName || ctxUser.username || acc.name || "Преподаватель")
      : (acc.name || profDoc.name || (ctxUser && (ctxUser.displayName || ctxUser.username)) || "Преподаватель")).trim() || "Преподаватель";
    const curTzOpt = TZ_OPTIONS.find((tz) => tz.id === (acc.timezone || "UTC+3"));
    const heroSub = (curTzOpt && curTzOpt.label) || String(acc.city || acc.timezone || "Москва, Стамбул (UTC+3)");
    const heroAvatarEl = heroPhoto
      ? `<img class="stu-profile-avatar" src="${esc(heroPhoto)}" alt="Фото профиля">`
      : `<span class="stu-profile-avatar is-fallback" aria-hidden="true">${esc(initials(heroName || "П"))}</span>`;

    const accountSectionHTML = `<section class="stack tc-account-section" id="tc-account-section">
      <section class="card stu-hero-card" aria-label="Карточка профиля">
        <div class="stu-hero-top">
          <label class="stu-avatar-trigger" for="tc-photo-file" title="${heroPhoto ? "Изменить фото" : "Добавить фото"}">
            ${heroAvatarEl}
            <span class="stu-avatar-cam" aria-hidden="true">${icon("upload")}</span>
          </label>
          <div class="stu-hero-meta">
            <h2 class="stu-hero-name">${esc(heroName)}</h2>
            <div class="stu-hero-sub small muted">${esc(heroSub)}</div>
            <div class="stu-profile-head-chips">
              <span class="chip gold">Преподаватель</span>
              ${vc && vc.value ? `<span class="chip good">Телефон подтверждён ✓</span>` : ""}
            </div>
          </div>
        </div>
        <div class="stu-hero-foot">
          <label class="btn soft sm stu-photo-btn" for="tc-photo-file" style="cursor:pointer">${icon("upload")}<span>${heroPhoto ? "Изменить фото" : "Добавить фото"}</span></label>
          <input type="file" id="tc-photo-file" accept="image/*" data-tc-photo="1" hidden>
          <button type="button" class="btn ${st.accountEditOpen ? "ghost" : ""} sm stu-edit-acc-btn" data-a="tc-account-edit" aria-expanded="${st.accountEditOpen ? "true" : "false"}">${icon("sliders")}<span>${st.accountEditOpen ? "Свернуть" : "Редактировать"}</span></button>
          ${heroPhoto ? `<button type="button" class="btn ghost sm" data-a="tc-photo-clear">Удалить фото</button>` : ""}
          ${authed ? `<div class="stu-hero-logout-group"><button type="button" class="btn ghost sm stu-hero-logout-btn tc-prof-logout-btn" data-a="auth-logout">${icon("logout")}<span>Выйти</span></button><button type="button" class="btn ghost sm stu-hero-logout-all-btn tc-prof-logout-all-btn" id="tc-logout-all-btn" data-a="auth-logout-all-ask"${ctxUi.logoutAllBusy ? " disabled" : ""}><span>Выйти на всех устройствах</span></button></div>` : ""}
        </div>
        ${authed && ctxUi.confirm && ctxUi.confirm.kind === "logout-all" ? `<div class="confirm" id="tc-logout-all-confirm"><b>Выйти из аккаунта на всех устройствах?</b><span class="small">Все активные сессии в других браузерах и на телефонах будут завершены — понадобится войти заново.</span><div class="row"><button type="button" class="btn danger sm" data-a="auth-logout-all-do"${ctxUi.logoutAllBusy ? " disabled" : ""}>${ctxUi.logoutAllBusy ? "Выходим…" : "Выйти везде"}</button><button type="button" class="btn ghost sm" data-a="confirm-cancel">Отмена</button></div></div>` : ""}
        ${st.accountEditOpen ? `<div class="stu-acc-edit-form" id="tc-account-edit-form">
          <fieldset class="stu-notch-field">
            <legend><label for="tc-hh-name">Имя и фамилия</label></legend>
            <input class="stu-notch-input" id="tc-hh-name" name="name" data-tc="name" value="${esc(heroName)}" maxlength="48" placeholder="${isDevDemoMode() ? "Анна Соколова" : "Имя и фамилия"}">
          </fieldset>
          <fieldset class="stu-notch-field is-select">
            <legend>Часовой пояс (UTC)</legend>
            ${typeof hhSelectHTML === "function"
              ? hhSelectHTML({
                  id: "tc-timezone",
                  options: TZ_OPTIONS,
                  value: acc.timezone || "UTC+3",
                  open: !!st.tzMenuOpen,
                  toggleAction: "tc-tz-toggle",
                  pickAction: "tc-tz-pick",
                  ariaLabel: "Часовой пояс"
                })
              : `<select class="stu-notch-select" id="tc-timezone" data-tc="timezone">${TZ_OPTIONS.map((tz) => `<option value="${esc(tz.id)}"${(acc.timezone || "UTC+3") === tz.id ? " selected" : ""}>${esc(tz.label)}</option>`).join("")}</select>`}
          </fieldset>
          <div class="stu-acc-edit-actions">
            <button type="button" class="btn sm" data-a="tc-account-edit-save">${icon("check")}<span>Сохранить аккаунт</span></button>
            <button type="button" class="btn ghost sm" data-a="tc-account-edit-cancel">Отмена</button>
          </div>
        </div>` : ""}
      </section>

      ${EGE.ui && typeof EGE.ui.workspaceModeCardHTML === "function" ? EGE.ui.workspaceModeCardHTML() : ""}

      <section class="card pad stu-linked-card tc-messengers-box" id="tc-linked-accounts" role="group" aria-label="Привязанные аккаунты">
        <h2 class="h2">Привязанные аккаунты</h2>
        <div class="stu-link-list tc-link-list">
          <div class="stu-link-row${googleLinked ? " is-linked" : ""}${!googleLinked && openCh === "google" ? " is-editing" : ""}" data-ch="google">
            <div class="stu-link-brand">
              <span class="stu-link-icon" aria-hidden="true">${GOOGLE_SVG || icon("user")}</span>
              <div class="stu-link-copy">
                <div class="stu-link-title">
                  <b>Google</b>
                  ${googleLinked ? `<span class="chip good stu-link-badge">Привязан ✓</span>` : ""}
                </div>
                ${googleLinked ? `<span class="small muted">${esc(googleEmail || "Подключён")}</span>` : ""}
              </div>
            </div>
            ${googleLinked
              ? (canUnlinkGoogle ? `<div class="stu-link-act"><button type="button" class="btn ghost sm tc-msgr-act is-unlink" data-a="tc-messenger-unlink" data-ch="google">Отвязать</button></div>` : "")
              : `<div class="stu-link-act">${openCh === "google"
                  ? `<div class="stu-link-inline">
                      <input class="input" id="tc-hh-google" type="email" name="google" data-tc="google" value="${esc(linkDrafts.google != null ? linkDrafts.google : (acc.google || ""))}" placeholder="name@gmail.com">
                      <button type="button" class="btn sm" data-a="tc-messenger-link" data-ch="google">Привязать</button>
                      <button type="button" class="btn ghost sm" data-a="tc-messenger-cancel">Отмена</button>
                      ${ctxStore.backend && !hasServerGoogle ? `<span class="small muted" style="flex:1 0 100%">Google OAuth не настроен на этом сервере — укажите email вручную.</span>` : ""}
                    </div>`
                  : (hasServerGoogle
                      ? `<a class="btn soft sm" href="/api/auth/google/start?${ctxUser ? "mode=link&" : ""}role=tutor&next=${googleNextUrl}">Привязать Google</a>`
                      : `<button type="button" class="btn soft sm" data-a="tc-messenger-open" data-ch="google">Привязать Google</button>`)}</div>`}
          </div>
          <div class="stu-link-row${githubLinked ? " is-linked" : ""}${!githubLinked && openCh === "github" ? " is-editing" : ""}" data-ch="github">
            <div class="stu-link-brand">
              <span class="stu-link-icon" aria-hidden="true">${GITHUB_SVG || icon("user")}</span>
              <div class="stu-link-copy">
                <div class="stu-link-title">
                  <b>GitHub</b>
                  ${githubLinked ? `<span class="chip good stu-link-badge">Привязан ✓</span>` : ""}
                </div>
                ${githubLinked ? `<span class="small muted">${esc(githubHandle ? (githubHandle.startsWith("@") ? githubHandle : "@" + githubHandle) : "Подключён")}</span>` : `<span class="small muted">Для входа и репозиториев ИИ</span>`}
              </div>
            </div>
            ${githubLinked
              ? (canUnlinkGithub ? `<div class="stu-link-act"><button type="button" class="btn ghost sm tc-msgr-act is-unlink" data-a="tc-messenger-unlink" data-ch="github">Отвязать</button></div>` : "")
              : `<div class="stu-link-act">${openCh === "github"
                  ? `<div class="stu-link-inline">
                      <input class="input" id="tc-hh-github" type="text" name="github" data-tc="github" value="${esc(linkDrafts.github != null ? linkDrafts.github : (acc.github || ""))}" placeholder="username или github.com/user">
                      <button type="button" class="btn sm" data-a="tc-messenger-link" data-ch="github">Привязать</button>
                      <button type="button" class="btn ghost sm" data-a="tc-messenger-cancel">Отмена</button>
                      ${ctxStore.backend && !hasServerGithub ? `<span class="small muted" style="flex:1 0 100%">GitHub OAuth не настроен на этом сервере — укажите логин вручную.</span>` : ""}
                    </div>`
                  : (hasServerGithub
                      ? `<a class="btn soft sm" href="/api/auth/github/start?${ctxUser ? "mode=link&scope=repo&" : ""}role=tutor&next=${githubNextUrl}">Привязать GitHub</a>`
                      : `<button type="button" class="btn soft sm" data-a="tc-messenger-open" data-ch="github">Привязать GitHub</button>`)}</div>`}
          </div>
          <div class="stu-link-row${tgLinked ? " is-linked" : ""}${tgBotConnected ? " is-bot" : ""}${!tgLinked && openCh === "telegram" ? " is-editing" : ""}" data-ch="telegram">
            <div class="stu-link-brand">
              <span class="stu-link-icon" aria-hidden="true">${TELEGRAM_SVG || icon("send")}</span>
              <div class="stu-link-copy">
                <div class="stu-link-title">
                  <b>Telegram</b>
                  ${tgBotConnected
                    ? `<span class="chip good stu-link-badge">Бот активен ✓</span>`
                    : (tgLinked ? `<span class="chip good stu-link-badge">Привязан ✓</span>` : "")}
                </div>
                ${(tgBotConnected || tgLinked) ? `<span class="small muted">${tgBotConnected
                  ? `${tgVal ? esc(tgVal) + " · " : ""}${tgBot.notificationsEnabled !== false ? "Уведомления включены" : "Уведомления выключены"}`
                  : esc(tgVal || "Подключён")}</span>` : ""}
              </div>
            </div>
            ${tgLinked
              ? ((tgBotConnected || canUnlinkTg)
                  ? `<div class="stu-link-act">${tgBotConnected ? `<button type="button" class="btn soft sm" data-a="pf-tg-notify-toggle">${tgBot.notificationsEnabled !== false ? "Уведомления: Вкл" : "Уведомления: Выкл"}</button>` : ""}${canUnlinkTg ? `<button type="button" class="btn ghost sm tc-msgr-act is-unlink" data-a="tc-messenger-unlink" data-ch="telegram">Отвязать</button>` : ""}</div>`
                  : "")
              : `<div class="stu-link-act">${openCh === "telegram"
                  ? `<div class="stu-link-inline">
                      <input class="input" id="tc-hh-tg" type="text" name="telegram" data-tc="telegram" value="${esc(formatTelegram(linkDrafts.telegram != null ? linkDrafts.telegram : (acc.telegram || "")))}" maxlength="36" placeholder="@username">
                      <button type="button" class="btn sm" data-a="tc-messenger-link" data-ch="telegram">Привязать</button>
                      <button type="button" class="btn ghost sm" data-a="tc-messenger-cancel">Отмена</button>
                    </div>`
                  : `<div class="row" style="gap:6px;flex-wrap:wrap">
                      ${canLinkTgBot ? `<button type="button" class="btn soft sm" data-a="pf-link-tg-bot"${ctxUi.tgLinkBusy ? " disabled" : ""}>${ctxUi.tgLinkBusy ? "Создаём ссылку…" : "Подключить бота"}</button>` : ""}
                      <button type="button" class="btn ${canLinkTgBot ? "ghost" : "soft"} sm" data-a="tc-messenger-open" data-ch="telegram">${canLinkTgBot ? "Указать @username" : "Привязать Telegram"}</button>
                    </div>`}</div>`}
          </div>
          ${!tgBotConnected && ctxUi.tgLinkDeepUrl ? `<div class="stu-tg-bot-box" id="tc-tg-bot-link-box">
            <div class="stack" style="gap:3px">
              <b>Откройте Telegram и нажмите «Запустить» (Start)</b>
              <span class="small muted">Ссылка одноразовая и действует 15 минут.</span>
            </div>
            <div class="row" style="gap:8px;flex-wrap:wrap">
              <a class="btn sm" href="${esc(ctxUi.tgLinkDeepUrl)}" target="_blank" rel="noopener">Открыть @${esc(tgBotUsername || "vektor_bot")}</a>
              <button type="button" class="btn soft sm" data-a="pf-tg-check">Проверить привязку</button>
            </div>
          </div>` : ""}
        </div>
      </section>
    </section>`;

    const activeSubjLabel = subjectNameOf(p.subjects && p.subjects.length ? p.subjects : [p.subject || "bio"]);
    const editorHTML = showEditor ? `<div class="stack tc-sp-editor" id="tc-sp-editor" style="gap:12px">
      <div class="tc-sp-editor-head">
        <div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">
          <b>${isCreating ? "Новый профиль для поиска" : `Настройка профиля: ${esc(activeSubjLabel)}`}</b>
          ${isCreating ? `<span class="chip accent">Черновик нового профиля</span>` : ""}
        </div>
        ${isCreating ? `<button type="button" class="btn ghost sm" data-a="tc-sp-cancel-new">Отмена</button>` : ""}
      </div>

      <div class="card tc-prof-compact-card">
        <div class="tc-prof-compact-head">
          <b class="tc-compact-title">Заполненность профиля: <span class="num savings-gold-txt">${comp.pct}%</span></b>
          ${(p.published !== false && !isCreating) ? `<span class="chip confirm tc-compact-chip">✓ Опубликована для учеников</span>` : `<span class="chip notif tc-compact-chip">Черновик</span>`}
        </div>
        <div class="tc-hh-meter" aria-label="Прогресс заполнения профиля"><i style="width:${comp.pct}%"></i></div>
        <div class="tc-prof-compact-foot">
          <div class="tc-compact-note">${comp.missing.length ? "Осталось: " + esc(comp.missing.slice(0, 2).join(", ")) + "." : "Профиль на 100% — приоритет в поиске."}</div>
          <button type="button" class="btn soft sm tc-prof-preview-btn" data-a="tc-preview-toggle">${st.profilePreview ? "Скрыть превью" : "Как видит ученик"}</button>
        </div>
      </div>

      ${previewCard ? `<div class="stack" style="gap:8px"><div class="eyebrow">Живой вид вашей карточки для учеников</div>${previewCard}</div>` : ""}

      <form class="stack tc-profile-form" style="gap:10px" data-f="tc-profile">
        <div class="row between" style="gap:8px;flex-wrap:wrap">
          <h3 class="h2">1. Предметы и специализация профиля</h3>
          <span class="chip${p.price >= 1400 ? " pro" : " accent"}">${p.price >= 1400 ? "Эксперт выше рынка" : "Доступная ставка"}</span>
        </div>

        <fieldset class="stu-notch-field is-textarea">
          <legend><label for="tc-hh-headline">Заголовок специализации</label></legend>
          <textarea class="textarea tc-field-wrap" id="tc-hh-headline" name="headline" data-tc="headline" rows="2" maxlength="72" placeholder="Эксперт ЕГЭ по биологии · медвуз">${esc(p.headline || "")}</textarea>
        </fieldset>

        <div class="field">
          <span class="label">Предметы преподавания (мультивыбор)</span>
          <input type="hidden" name="subject" value="${esc(p.subject)}">
          ${typeof hhMultiSelectHTML === "function"
            ? hhMultiSelectHTML({
                id: "tc-subjects",
                options: subjects.map((sb) => ({ id: sb.id, label: sb.name, short: sb.short })),
                values: Array.isArray(p.subjects) && p.subjects.length ? p.subjects : [p.subject || "bio"],
                placeholder: "Выберите предметы",
                open: !!st.subjMenuOpen,
                toggleAction: "tc-subj-toggle",
                pickAction: "tc-subj-pick",
                ariaLabel: "Предметы преподавания"
              })
            : (typeof hhSelectHTML === "function"
              ? hhSelectHTML({
                  id: "tc-subjects",
                  options: subjects.map((sb) => ({ id: sb.id, label: sb.name })),
                  value: p.subject,
                  open: !!st.subjMenuOpen,
                  toggleAction: "tc-subj-toggle",
                  pickAction: "tc-subj-pick",
                  ariaLabel: "Предметы преподавания"
                })
              : `<select class="select" id="tc-subjects" data-tc="subject">${subjects.map((sb) => `<option value="${esc(sb.id)}"${sb.id === p.subject ? " selected" : ""}>${esc(sb.name)}</option>`).join("")}</select>`)}
        </div>

        <div class="tc-two-col">
          <div class="field">
            <span class="label">Экзамены и направления</span>
            <div class="tc-tag-grid">
              ${EXAM_OPTIONS.map((ex) => {
                const on = Array.isArray(p.exams) && p.exams.includes(ex);
                return `<button type="button" class="tc-tag" data-a="tc-exam-toggle" data-v="${esc(ex)}" aria-pressed="${on}">${esc(ex)}</button>`;
              }).join("")}
            </div>
          </div>
          <div class="field">
            <span class="label">Формат занятий</span>
            <div class="tc-tag-grid">
              ${FORMAT_OPTIONS.map((fm) => {
                const on = Array.isArray(p.formats) && p.formats.includes(fm);
                return `<button type="button" class="tc-tag" data-a="tc-format-toggle" data-v="${esc(fm)}" aria-pressed="${on}">${esc(fm)}</button>`;
              }).join("")}
            </div>
          </div>
        </div>

        <div class="eyebrow" style="margin-top:4px">2. Опыт, квалификация и плашки</div>
        <div class="tc-exp-edu-grid">
          <fieldset class="stu-notch-field">
            <legend><label for="tc-hh-exp">Стаж, лет <span style="color:var(--bad)" aria-hidden="true">*</span></label></legend>
            <input class="stu-notch-input num" id="tc-hh-exp" name="expYears" data-tc="expYears" type="number" min="1" max="50" required value="${esc(p.expYears || 1)}">
          </fieldset>
          <fieldset class="stu-notch-field is-textarea">
            <legend><label for="tc-hh-edu">Образование и квалификация</label></legend>
            <textarea class="textarea tc-field-wrap" id="tc-hh-edu" name="education" data-tc="education" rows="2" maxlength="90" placeholder="ВУЗ, эксперт ЕГЭ, олимпиадная подготовка">${esc(p.education || "")}</textarea>
          </fieldset>
        </div>

        <div class="field">
          <fieldset class="stu-notch-field is-textarea">
            <legend><label for="tc-hh-skills">Ключевые навыки и акценты подготовки</label></legend>
            <textarea class="textarea tc-field-wrap" id="tc-hh-skills" name="customSkills" data-tc="customSkills" rows="2" maxlength="120" placeholder="Например: Генетика №28, разбор пробников ФИПИ, олимпиады">${esc(p.customSkills || "")}</textarea>
          </fieldset>
          <span class="hint">Укажите сильные темы и специализацию своими словами — они помогают ученикам находить вашу анкету в поиске.</span>
        </div>

        <div class="field">
          <div class="row between" style="gap:8px;flex-wrap:wrap">
            <span class="label">Плашки квалификации на карточке (до 2 текстов)</span>
            <span class="small muted">Отображаются бейджами на вашей карточке</span>
          </div>
          <div class="tc-two-col">
            <input class="input" id="tc-badge-1" name="badge0" data-tc="badge0" maxlength="36" placeholder="Например: К.т.н. · эксперт жюри ВсОШ" value="${esc((p.customBadges && p.customBadges[0]) || "")}">
            <input class="input" id="tc-badge-2" name="badge1" data-tc="badge1" maxlength="36" placeholder="Например: Эксперт ЕГЭ · 90+ баллов" value="${esc((p.customBadges && p.customBadges[1]) || "")}">
          </div>
          <div class="row" style="gap:6px;flex-wrap:wrap;margin-top:4px">
            ${["Эксперт жюри ВсОШ", "100-балльник ЕГЭ", "Подготовка в медвуз", "Победитель олимпиад"].map((preset) => `<button type="button" class="tc-tag" data-a="tc-badge-preset" data-v="${esc(preset)}">+ ${esc(preset)}</button>`).join("")}
            <button type="button" class="btn ghost sm" data-a="tc-badge-clear">Очистить плашки</button>
          </div>
        </div>

        <div class="eyebrow" style="margin-top:4px">3. Ставка, торг ±50 ₽ и описание методики</div>
        <div class="tc-two-col">
          <div class="field">
            <span class="label">Базовая ставка (₽/ч)</span>
            <div class="hh-price-stepper compact">
              <button type="button" class="hh-step-btn" data-a="tc-rate-step" data-which="price" data-step="-50">−50 ₽</button>
              <div class="hh-step-readout"><b class="num">${p.price.toLocaleString("ru-RU")} ₽/ч</b></div>
              <button type="button" class="hh-step-btn" data-a="tc-rate-step" data-which="price" data-step="50">+50 ₽</button>
            </div>
          </div>
          <div class="field">
            <span class="label">Минимальный порог торга</span>
            <div class="hh-price-stepper compact">
              <button type="button" class="hh-step-btn" data-a="tc-rate-step" data-which="minFair" data-step="-50">−50 ₽</button>
              <div class="hh-step-readout"><b class="num">${p.minFair.toLocaleString("ru-RU")} ₽/ч</b></div>
              <button type="button" class="hh-step-btn" data-a="tc-rate-step" data-which="minFair" data-step="50">+50 ₽</button>
            </div>
          </div>
        </div>

        <div class="field">
          <span class="label">Первый урок с гарантией возврата</span>
          <div class="hh-seg equal" role="group" aria-label="Гарантия первого урока">
            <button type="button" data-a="tc-guarantee-set" data-v="1" aria-pressed="${p.firstLessonGuarantee !== false}">Готов вернуть за 1-й урок</button>
            <button type="button" data-a="tc-guarantee-set" data-v="0" aria-pressed="${p.firstLessonGuarantee === false}">Без бесплатного 1-го</button>
          </div>
          <span class="small muted" style="margin-top:4px">${p.firstLessonGuarantee !== false ? "Если первый урок не понравится ученику, платформа вернёт 100% оплаты из резерва СБП." : "На анкете будет серый статус «Без бесплатного 1-го» — все занятия оплачиваются по обычной ставке."}</span>
        </div>

        <div class="bid-fee-row">${feeSplitHTML(p.price, TDATA)}</div>
        <span class="small muted">Чистая выплата после 5% сбора: <b class="num savings-gold-txt">${effSplit.payout.toLocaleString("ru-RU")} ₽/ч</b>.</span>

        <fieldset class="stu-notch-field is-textarea">
          <legend><label for="tc-bio-full">О себе, программе и результатах учеников</label></legend>
          <textarea class="textarea" id="tc-bio-full" name="bio" data-tc="bio" rows="3" maxlength="320">${esc(p.bio || "")}</textarea>
        </fieldset>

        ${renderSlotsPanelHTML(st, TDATA, p)}

        <div class="row tc-profile-submit-row" style="gap:8px;flex-wrap:wrap">
          <button type="submit" class="btn">${icon("check")}<span>${isCreating ? "Создать и опубликовать" : "Сохранить и опубликовать"}</span></button>
          <button type="button" class="btn soft" data-a="tc-sp-save-draft">${isCreating ? "Сохранить черновиком" : "Сохранить скрытым"}</button>
          ${isCreating ? `<button type="button" class="btn ghost" data-a="tc-sp-cancel-new">Отмена</button>` : ""}
        </div>
      </form>
    </div>` : "";

    const spCardsHTML = spList.length
      ? spList.map((item) => {
          const itemId = String(item.id || "");
          const isActive = isEditingExisting && itemId && itemId === String(p.id || "");
          const isPub = item.published !== false;
          const isConfirm = st.confirmDeleteProfileId === itemId;
          const subjLabel = subjectNameOf(item.subjects && item.subjects.length ? item.subjects : [item.subject || "bio"]);
          const exLabel = Array.isArray(item.exams) && item.exams.length ? item.exams.join(" · ") : "ЕГЭ";
          const fmLabel = Array.isArray(item.formats) && item.formats.length ? item.formats.join(" · ") : "Онлайн";
          const spSlotsCnt = countSlots(item.slots);
          return `<article class="card tc-sp-card${isActive ? " is-active is-editing" : ""}${isPub ? "" : " is-hidden"}">
            <div class="tc-sp-card-top">
              <div class="stack" style="gap:3px;min-width:0">
                <div class="tc-sp-title-row">
                  <b class="tc-sp-subj">${esc(subjLabel)}</b>
                  <span class="chip ${isPub ? "confirm" : "tc-sp-off-chip"} tc-sp-status">${isPub ? "✓ В поиске" : "Скрыт"}</span>
                </div>
                <div class="tc-sp-headline">${esc(item.headline || "Специализация не указана")}</div>
              </div>
              <div class="tc-sp-price num">${Number(item.price || 1200).toLocaleString("ru-RU")} ₽/ч</div>
            </div>
            <div class="tc-sp-card-meta small muted">
              <span>${esc(exLabel)}</span>
              <span aria-hidden="true">·</span>
              <span>${esc(fmLabel)}</span>
              <span aria-hidden="true">·</span>
              <span class="num">${spSlotsCnt > 0 ? `${spSlotsCnt} ${plural(spSlotsCnt, "окно", "окна", "окон")}` : "нет окон"}</span>
              ${item.minFair ? `<span aria-hidden="true">·</span><span class="num">торг от ${Number(item.minFair).toLocaleString("ru-RU")} ₽</span>` : ""}
            </div>
            <div class="tc-sp-card-actions${isConfirm ? " is-confirming" : ""}">
              ${isConfirm
                ? `<div class="tc-sp-confirm">
                    <span class="tc-sp-confirm-label">Удалить профиль?</span>
                    <div class="tc-sp-confirm-btns">
                      <button type="button" class="btn ghost sm" data-a="tc-sp-delete-cancel">Отмена</button>
                      <button type="button" class="btn bad sm" data-a="tc-sp-delete-confirm" data-id="${esc(itemId)}">Удалить</button>
                    </div>
                  </div>`
                : `<button type="button" class="btn ${isActive ? "" : "soft "}sm tc-sp-edit-btn" data-a="${isActive ? "tc-sp-close-edit" : "tc-sp-select"}" data-id="${esc(itemId)}" aria-expanded="${isActive}">${isActive ? "Свернуть" : "Редактировать"}</button>
                   ${mRem > 0
                     ? `<button type="button" class="btn sm tc-bump-manual-btn tc-sp-bump-btn is-confirmed" data-a="tc-bump" data-id="${esc(itemId)}" title="Следующее ручное поднятие доступно через 4 ч" disabled><span>✓ Поднята · <b class="num" data-tc-manual-countdown>${formatCountdown(mRem)}</b></span></button>`
                     : `<button type="button" class="btn ghost sm tc-bump-manual-btn tc-sp-bump-btn" data-a="tc-bump" data-id="${esc(itemId)}" title="${isPub ? "Поднять анкету в поиске (раз в 4 ч)" : "Опубликуйте профиль, чтобы поднять в поиске"}"${isPub ? "" : " disabled"}><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5"/><path d="M5 12l7-7 7 7"/></svg><span>Поднять</span></button>`}
                   <button type="button" class="btn ghost sm tc-sp-pub-btn" data-a="tc-sp-toggle-pub" data-id="${esc(itemId)}">${isPub ? "Скрыть" : "В поиск"}</button>
                   <button type="button" class="btn ghost sm tc-sp-del-btn" data-a="tc-sp-delete-ask" data-id="${esc(itemId)}">Удалить</button>`}
            </div>
            ${isActive ? editorHTML : ""}
          </article>`;
        }).join("")
      : `<div class="card pad stack tc-sp-empty">
          <b>Пока нет профилей для поиска</b>
          <span class="small muted">Создайте первый профиль с предметом, ставкой и форматом занятий, чтобы ученики находили вас в каталоге.</span>
          ${isCreating ? "" : `<div><button type="button" class="btn sm" data-a="tc-sp-new">+ Создать первый профиль</button></div>`}
        </div>`;

    return `<div class="stack" style="gap:16px">
      ${(!isDevDemoMode() && !ctxUser)
        ? `<div class="card pad stack" id="tc-profile-auth-note" style="gap:8px;background:var(--surface-2);box-shadow:none">
            <span class="small ink2">Войдите в аккаунт преподавателя, чтобы сохранить данные и опубликовать профили в живом каталоге.</span>
            <div><button type="button" class="btn sm" data-a="auth-modal-open">Войти или зарегистрироваться</button></div>
          </div>`
        : ""}
      ${accountSectionHTML}
      <section class="stack tc-sp-section" id="tc-search-profiles-section" style="gap:12px">
        <div class="tc-section-head">
          <div class="stack" style="gap:3px;min-width:0">
            <div class="row" style="gap:8px;align-items:center;flex-wrap:wrap">
              <span class="eyebrow">ПОИСКОВЫЕ ПРОФИЛИ</span>
              <span class="chip num">${spList.length} из 10</span>
            </div>
            <h2 class="h2" style="margin:0">Профили для поиска</h2>
            <span class="small muted">Можно создать несколько карточек под разные предметы, экзамены и ставки — заявки по ним придут в единый кабинет.</span>
          </div>
          <button type="button" class="btn sm tc-sp-new-btn" data-a="tc-sp-new"${spList.length >= 10 || isCreating ? " disabled" : ""}>+ Новый профиль</button>
        </div>
        <div class="tc-sp-list">${spCardsHTML}</div>
        ${isCreating ? `<div class="card tc-sp-draft-wrap">${editorHTML}</div>` : ""}
      </section>
    </div>`;
  }

  const VERIF_DOC_TYPES = [
    ["diploma", "Диплом о высшем образовании"],
    ["ege_expert", "Сертификат эксперта ЕГЭ / ФИПИ"],
    ["certificate", "Диплом или сертификат курса"],
    ["other", "Другой документ"]
  ];

  function ensureVerificationsLoaded(st) {
    const ctxStore = getCtx().store;
    if (!ctxStore || !ctxStore.backend || !ctxStore.user || !EGE.api || !EGE.api.verifications) return;
    if (st._verifLoaded || st._verifLoading) return;
    st._verifLoading = true;
    EGE.api.verifications.list().then((res) => {
      st._verifLoading = false;
      st._verifLoaded = true;
      if (res && Array.isArray(res.verifications)) {
        st.verifications = res.verifications;
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      }
    }).catch(() => {
      st._verifLoading = false;
      st._verifLoaded = true;
    });
  }

  function renderVerificationBlockHTML(st) {
    ensureVerificationsLoaded(st);
    const ctxStore = getCtx().store;
    const isAuth = !!(ctxStore && ctxStore.backend && ctxStore.user);
    const draft = st.verifDraft || (st.verifDraft = { docType: "diploma", title: "" });
    const items = Array.isArray(st.verifications) ? st.verifications : [];
    const hasApproved = items.some((v) => v.status === "approved");
    const statusMap = {
      pending: { cls: "warn", label: "На проверке" },
      approved: { cls: "confirm", label: "Одобрен · синяя галочка" },
      rejected: { cls: "bad", label: "Отклонён" }
    };

    return `<div class="stack" id="tc-verification-sec" style="gap:12px;margin-top:8px;padding-top:16px;border-top:1px solid var(--line)">
      <div class="row between" style="gap:8px;flex-wrap:wrap;align-items:center">
        <div class="stack" style="gap:2px">
          <div class="eyebrow">4. Верификация документов и синяя галочка</div>
          <span class="small muted">Загрузите диплом или сертификат эксперта (PDF, JPG, PNG, WebP до 10 МБ) для проверки модератором.</span>
        </div>
        <span class="chip ${hasApproved ? "confirm" : "accent"}">${hasApproved ? "Проверенный преподаватель" : (items.length ? "На модерации" : "Не проверено")}</span>
      </div>

      ${isAuth ? `<div class="tc-photo-row">
        <div class="tc-two-col">
          <fieldset class="stu-notch-field">
            <legend><label for="tc-verif-type">Тип документа</label></legend>
            <select class="stu-notch-select" id="tc-verif-type" data-tc="verifDocType">
              ${VERIF_DOC_TYPES.map(([k, lbl]) => `<option value="${esc(k)}"${draft.docType === k ? " selected" : ""}>${esc(lbl)}</option>`).join("")}
            </select>
          </fieldset>
          <fieldset class="stu-notch-field">
            <legend><label for="tc-verif-title">Название / номер</label></legend>
            <input class="stu-notch-input" id="tc-verif-title" data-tc="verifTitle" maxlength="100" value="${esc(draft.title || "")}" placeholder="Например: Диплом МГУ · Биофак">
          </fieldset>
        </div>
        <div class="tc-photo-actions">
          <label class="btn soft sm" for="tc-diploma-file" style="cursor:pointer">${icon("upload")}<span>Загрузить скан документа</span></label>
          <input type="file" id="tc-diploma-file" accept=".pdf,image/jpeg,image/png,image/webp" data-tc-diploma-file="1" class="sr">
          <button type="button" class="btn ghost sm" data-a="tc-verif-refresh">Обновить статус</button>
        </div>
      </div>` : `<div class="card pad stack" style="gap:8px;background:var(--surface-2);box-shadow:none">
        <span class="small ink2">Войдите в аккаунт преподавателя, чтобы загрузить диплом на серверную проверку и получить синюю галочку в каталоге.</span>
        <div><button type="button" class="btn soft sm" data-a="auth-modal-open">Войти для загрузки</button></div>
      </div>`}

      ${items.length ? `<div class="stack" style="gap:8px">
        ${items.map((v) => {
          const meta = statusMap[v.status] || statusMap.pending;
          return `<div class="row between" style="gap:10px;padding:10px 12px;border-radius:12px;border:1px solid var(--line);background:var(--surface-2);flex-wrap:wrap;align-items:center">
            <div class="stack" style="gap:2px;min-width:0">
              <div class="row" style="gap:8px;align-items:center;flex-wrap:wrap">
                <b style="font-size:13.5px">${esc(v.title || v.originalFilename || v.docType)}</b>
                <span class="chip ${meta.cls}">${esc(meta.label)}</span>
              </div>
              <span class="small muted">${esc(v.originalFilename || "")} · ${(Math.max(1, Math.round((Number(v.sizeBytes) || 0) / 1024))).toLocaleString("ru-RU")} КБ${v.reviewNote ? ` · Комментарий: ${esc(v.reviewNote)}` : ""}</span>
            </div>
            ${v.fileUrl ? `<a href="${esc(v.fileUrl)}" target="_blank" rel="noopener" class="btn ghost sm">Открыть</a>` : ""}
          </div>`;
        }).join("")}
      </div>` : ""}
    </div>`;
  }


  function isServerProfileId(rawId) {
    const id = String(rawId || "").trim();
    return Boolean(id && id !== "tc-my-profile" && id.indexOf("tc-sp-") !== 0);
  }

  function refreshPublicTutorsFromServer() {
    const TDATA = getTDATA();
    if (TDATA && typeof TDATA.syncServerTutors === "function" && EGE.api && EGE.api.tutors && typeof EGE.api.tutors.list === "function") {
      EGE.api.tutors.list({ limit: 200 }).then((lr) => {
        if (lr && Array.isArray(lr.tutors)) {
          TDATA.syncServerTutors(lr.tutors, { replace: !isDevDemoMode() });
        }
      }).catch(() => {});
    }
  }

  function buildUpsertProfilePayload(st, spOverride) {
    syncProfileMirror(st);
    const acc = st.account || {};
    const p = spOverride || getEditingSearchProfile(st);
    const tp = buildMarketTutorPayload(st, p);
    const badges = (Array.isArray(p.customBadges) ? p.customBadges : [])
      .map((b) => String(b || "").trim().slice(0, 36))
      .filter(Boolean)
      .slice(0, 2);
    const srvId = isServerProfileId(p.id) ? String(p.id) : null;
    const hasPhoto = acc.hasPhoto !== false && Boolean(acc.photo);
    return {
      id: srvId,
      name: String(acc.name || p.name || "").trim(),
      headline: p.headline || "",
      photo: hasPhoto ? String(acc.photo || "") : "",
      hasPhoto,
      subject: tp.subject,
      subjectName: tp.subjectName,
      subjects: tp.subjects,
      exams: tp.exams,
      formats: tp.formats,
      city: tp.city,
      timezone: tp.timezone,
      whatsapp: acc.whatsapp || "",
      telegram: acc.telegram || "",
      maxHandle: acc.maxHandle || "",
      vk: acc.vk || "",
      education: p.education || "",
      expYears: Number(p.expYears) || 1,
      avgScore: Number(p.avgScore) >= 40 ? Number(p.avgScore) : 85,
      price: Number(p.price) || 1200,
      minFair: Number(p.minFair) || 0,
      marketPrice: tp.marketPrice,
      customSkills: p.customSkills || "",
      customBadges: badges,
      bio: p.bio || "",
      firstLessonGuarantee: p.firstLessonGuarantee !== false,
      published: p.published !== false,
      slots: normalizeSlotsMap(p.slots)
    };
  }

  function persistTutorAccountToServer(st, opts) {
    opts = opts || {};
    const ctxStore = getCtx().store;
    if (!ctxStore || !ctxStore.backend || !ctxStore.user || !EGE.api || !EGE.api.tutor || typeof EGE.api.tutor.updateAccount !== "function") {
      return null;
    }
    const acc = (st && st.account) || {};
    const cleanName = String(acc.name || "").trim();
    if (cleanName.length < 2) {
      if (!opts.silent && typeof getCtx().toast === "function") {
        getCtx().toast("Укажите имя и фамилию преподавателя (минимум 2 символа)");
      }
      return null;
    }
    const hasPhoto = acc.hasPhoto !== false && Boolean(acc.photo);
    const payload = {
      name: cleanName,
      city: acc.city || "Москва",
      timezone: acc.timezone || "UTC+3",
      photo: hasPhoto ? String(acc.photo || "") : "",
      hasPhoto,
      whatsapp: acc.whatsapp || "",
      telegram: acc.telegram || "",
      maxHandle: acc.maxHandle || "",
      vk: acc.vk || ""
    };
    return EGE.api.tutor.updateAccount(payload).then((res) => {
      if (res && res.user && ctxStore.user) {
        Object.assign(ctxStore.user, res.user);
      }
      if (res && res.account) {
        if (!ctxStore.docs || typeof ctxStore.docs !== "object") ctxStore.docs = {};
        const prevDoc = (ctxStore.docs.profile && typeof ctxStore.docs.profile === "object") ? ctxStore.docs.profile : {};
        const mergedDoc = Object.assign({}, prevDoc, res.account);
        if (prevDoc.linkedGoogle && typeof prevDoc.linkedGoogle === "object") mergedDoc.linkedGoogle = prevDoc.linkedGoogle;
        if (prevDoc.linkedGithub && typeof prevDoc.linkedGithub === "object") mergedDoc.linkedGithub = prevDoc.linkedGithub;
        ctxStore.docs.profile = mergedDoc;
      }
      if (res && Array.isArray(res.profiles)) {
        applyServerProfiles(res.profiles, st, (ctxStore.docs && ctxStore.docs.profile) || res.account);
      }
      saveState();
      refreshPublicTutorsFromServer();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (!opts.silent && typeof getCtx().notifySide === "function") {
        getCtx().notifySide("Данные аккаунта сохранены", "Имя, контакты и город обновлены во всех профилях поиска.");
      }
      return res;
    }).catch((err) => {
      if (!opts.silent && typeof getCtx().toast === "function") {
        getCtx().toast((err && err.message) || "Не удалось сохранить данные аккаунта");
      }
      return null;
    });
  }

  const _profileSaveSeq = {};

  function persistTutorProfileToServer(st, spOverride, opts) {
    if (spOverride && !opts && (Object.prototype.hasOwnProperty.call(spOverride, "silent") || Object.prototype.hasOwnProperty.call(spOverride, "createNew"))) {
      opts = spOverride;
      spOverride = null;
    }
    opts = opts || {};
    const ctxStore = getCtx().store;
    if (!ctxStore || !ctxStore.backend || !ctxStore.user || !EGE.api || !EGE.api.tutor) return null;
    const acc = st && st.account;
    if (!acc || String(acc.name || "").trim().length < 2) {
      if (!opts.silent && typeof getCtx().toast === "function") {
        getCtx().toast("Сначала заполните имя в блоке «Мой аккаунт» (минимум 2 символа)");
      }
      return null;
    }
    const sp = spOverride || getEditingSearchProfile(st);
    const payload = buildUpsertProfilePayload(st, sp);
    const isNew = Boolean(opts.createNew || !payload.id);
    const seqKey = String(payload.id || opts.replaceLocalId || "__new__");
    const mySeq = (_profileSaveSeq[seqKey] = (_profileSaveSeq[seqKey] || 0) + 1);
    const callProm = (isNew && typeof EGE.api.tutor.createProfile === "function")
      ? EGE.api.tutor.createProfile(payload)
      : ((!isNew && typeof EGE.api.tutor.updateProfile === "function")
        ? EGE.api.tutor.updateProfile(payload.id, payload)
        : EGE.api.tutor.upsertProfile(payload));
    return callProm.then((res) => {
      if (opts.silent && _profileSaveSeq[seqKey] !== mySeq) return res;
      if (opts.replaceLocalId) {
        st.searchProfiles = (st.searchProfiles || []).filter((item) => item && item.id !== opts.replaceLocalId);
      }
      if (res && res.tutor && res.tutor.id) {
        if (opts.silent && (st.creatingSearchProfile || (st.activeSearchProfileId && st.activeSearchProfileId !== String(res.tutor.id)))) {
          const idx = (st.searchProfiles || []).findIndex((item) => item && item.id === res.tutor.id);
          if (idx >= 0 && res.tutor.slots) {
            st.searchProfiles[idx].slots = normalizeSlotsMap(res.tutor.slots);
          }
        } else {
          applyServerProfile(res.tutor, st, { syncAccount: false });
        }
        saveState();
      }
      refreshPublicTutorsFromServer();
      if (!opts.silent) hydrateFromBackend({ force: true });
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return res;
    }).catch((err) => {
      if (opts.replaceLocalId && !isDevDemoMode()) {
        st.searchProfiles = (st.searchProfiles || []).filter((item) => item && item.id !== opts.replaceLocalId);
        if (st.activeSearchProfileId === opts.replaceLocalId) {
          st.activeSearchProfileId = (st.searchProfiles[0] && st.searchProfiles[0].id) || "";
        }
        syncProfileMirror(st);
        saveState();
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      }
      if (!opts.silent && typeof getCtx().toast === "function") {
        getCtx().toast((err && err.message) || "Не удалось сохранить профиль для поиска на сервере");
      }
      return null;
    });
  }

  function tgSvg(name) {
    const mApi = typeof EGE !== "undefined" && EGE.views && EGE.views.messenger;
    return mApi && typeof mApi.tgFolderIconSvg === "function" ? mApi.tgFolderIconSvg(name) : "";
  }

  function renderGroupItemHTML(g, isAct, isFav, mApi) {
    const gMsgs = Array.isArray(g.messages) ? g.messages : [];
    const lastMsg = gMsgs.length ? gMsgs[gMsgs.length - 1] : null;
    const grpTime = lastMsg && lastMsg.createdAt && mApi && typeof mApi.formatTimeShort === "function"
      ? mApi.formatTimeShort(lastMsg.createdAt)
      : "";
    const grpReceipt = lastMsg && lastMsg.senderRole === "teacher" && mApi && typeof mApi.renderReadReceiptHTML === "function"
      ? mApi.renderReadReceiptHTML(true, true)
      : "";
    const stuCnt = Array.isArray(g.students) ? g.students.length : 0;
    const grpPreview = lastMsg
      ? String(lastMsg.body || "Сообщение в чате")
      : (stuCnt > 0 ? `${stuCnt} ${plural(stuCnt, "участник", "участника", "участников")}` : "Чат группы");
    return `<div class="tc-grp-item${isAct ? " is-active" : ""}">
      <button type="button" class="tc-grp-item-main" data-a="tc-group-select" data-key="${esc(g.key)}">
        <span class="avatar" aria-hidden="true">${icon("users")}</span>
        <span class="tc-grp-item-txt">
          <span class="tc-grp-top">
            <b class="mc-thread-name"><span class="tc-tg-grp-ico" aria-hidden="true">${tgSvg("grp-mini")}</span>${esc(g.displayName)}</b>
            ${(grpReceipt || grpTime) ? `<span class="mc-thread-time-wrap">${grpReceipt}${grpTime ? `<span class="mc-thread-time num">${esc(grpTime)}</span>` : ""}</span>` : ""}
          </span>
          <span class="tc-grp-bottom">
            <span class="mc-thread-prev">${esc(grpPreview)}</span>
          </span>
        </span>
      </button>
      <button type="button" class="tc-fav-btn is-inline${isFav ? " is-fav" : ""}" data-a="tc-group-fav-toggle" data-key="${esc(g.key)}" aria-pressed="${isFav}" aria-label="${isFav ? "Убрать группу из избранного" : "Добавить группу в избранное"}" title="${isFav ? "Убрать из избранного" : "В избранное"}">${isFav ? "★" : "☆"}</button>
    </div>`;
  }

  function renderGroupPaneHTML(st, activeGroup, backAction) {
    if (!activeGroup) {
      return `<div class="comm-chat-pane tc-grp-pane is-empty">
        <div class="empty"><b>Выберите группу</b><span>Нажмите на группу, чтобы открыть чат или список участников.</span></div>
      </div>`;
    }
    const favGroups = Array.isArray(st.favoriteGroups) ? st.favoriteGroups : [];
    const favStudents = Array.isArray(st.favoriteStudents) ? st.favoriteStudents : [];
    const subView = st.groupSubView === "students" ? "students" : "chat";
    const draftText = (EGE.views && EGE.views.teacherAgent && typeof EGE.views.teacherAgent.getGroupMsgDraft === "function")
      ? EGE.views.teacherAgent.getGroupMsgDraft()
      : "";
    const isActiveFav = favGroups.includes(activeGroup.key);
    const backAct = String(backAction || "tc-group-back");
    let bodyHTML = "";
    if (subView === "students") {
      const stuList = activeGroup.students.slice().sort((a, b) => Number(favStudents.includes(b.id)) - Number(favStudents.includes(a.id)));
      const favStuCount = activeGroup.students.filter((s) => favStudents.includes(s.id)).length;
      const visibleStudents = st.groupStuFavOnly ? stuList.filter((s) => favStudents.includes(s.id)) : stuList;
      bodyHTML = `<div class="tc-grp-stu-scroll">
          <div class="tc-grp-filter-row">
            <button type="button" class="chip-btn${!st.groupStuFavOnly ? " on" : ""}" data-a="tc-group-stu-fav-filter" data-v="all">Все</button>
            <button type="button" class="chip-btn${st.groupStuFavOnly ? " on" : ""}" data-a="tc-group-stu-fav-filter" data-v="fav">★ Избранные${favStuCount > 0 ? ` (${favStuCount})` : ""}</button>
          </div>
          <div class="tc-grp-stu-list">
            ${visibleStudents.length
              ? visibleStudents.map((stu) => {
                  const sFav = favStudents.includes(stu.id);
                  return `<div class="tc-grp-stu-row">
                    <div class="tc-grp-stu-ident">
                      <span class="avatar sm" aria-hidden="true">${esc(initials(stu.name))}</span>
                      <div class="tc-grp-item-txt">
                        <b>${esc(stu.name)}</b>
                      </div>
                    </div>
                    <div class="row" style="gap:6px;flex-shrink:0">
                      <button type="button" class="tc-fav-btn${sFav ? " is-fav" : ""}" data-a="tc-group-stu-fav-toggle" data-id="${esc(stu.id)}" aria-pressed="${sFav}" aria-label="${sFav ? "Убрать из избранного" : "Добавить в избранное"}" title="${sFav ? "Убрать из избранного" : "В избранное"}">${sFav ? "★" : "☆"}</button>
                      <button type="button" class="btn soft sm" data-a="tc-stu-chat" data-id="${esc(stu.id)}" data-name="${esc(stu.name)}" data-exam="${esc(activeGroup.displayName)}">Написать</button>
                    </div>
                  </div>`;
                }).join("")
              : `<div class="small muted" style="padding:8px">В избранном пока никого нет — нажмите ☆ напротив имени.</div>`}
          </div>
        </div>`;
    } else {
      const msgs = activeGroup.messages || [];
      const mApi = EGE.views && EGE.views.messenger;
      bodyHTML = `<div class="mc-messages" id="tc-group-chat-log" data-mc-key="grp:${esc(activeGroup.key || activeGroup.displayName || "")}" data-msg-count="${msgs.length}" aria-live="polite">
          ${msgs.length
            ? msgs.map((m) => {
                const isMe = m.senderRole === "teacher";
                const timeStr = m.createdAt && mApi && typeof mApi.formatTimeShort === "function"
                  ? mApi.formatTimeShort(m.createdAt)
                  : "";
                const receiptHTML = isMe && mApi && typeof mApi.renderReadReceiptHTML === "function"
                  ? mApi.renderReadReceiptHTML(true, false)
                  : "";
                const metaHTML = (timeStr || receiptHTML)
                  ? `<span class="mc-msg-meta">${timeStr ? `<span class="mc-msg-time num">${esc(timeStr)}</span>` : ""}${receiptHTML}</span>`
                  : "";
                return `<div class="mc-msg ${isMe ? "is-me" : "is-them"}">
                  <div class="mc-msg-bubble"><div class="mc-msg-text">${esc(m.body)}</div></div>
                  ${metaHTML}
                </div>`;
              }).join("")
            : `<div class="mc-empty-thread"><b>Чат группы ${esc(activeGroup.displayName)}</b><span class="small muted">Напишите сообщение или объявление ниже.</span></div>`}
        </div>
        <form class="mc-composer" data-f="ta-group-msg-form" data-course="${esc(activeGroup.courseId)}" data-group="${esc(activeGroup.groupName)}">
          <label class="mc-attach-btn" for="tc-group-files" title="Прикрепить фото или файл" aria-label="Прикрепить фото или файл">${icon("plus")}</label>
          <input class="sr" id="tc-group-files" type="file" multiple accept="image/jpeg,image/png,image/webp,image/gif,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.csv,.md,.sql,.zip">
          <label class="sr" for="tc-group-chat-input">Сообщение</label>
          <input class="input mc-input" id="tc-group-chat-input" data-ta-input="groupMsg" type="text" maxlength="2000" autocomplete="off" placeholder="Напишите сообщение…" value="${esc(draftText)}">
          <button type="submit" class="btn mc-send-btn" aria-label="Отправить сообщение">${icon("send")}</button>
        </form>`;
    }

    return `<div class="comm-chat-pane tc-grp-pane">
      <div class="comm-pane-head tc-grp-pane-head">
        <div class="comm-pane-person">
          <button type="button" class="icon-btn sm comm-mobile-back" data-a="${esc(backAct)}" aria-label="К списку групп">${icon("back")}</button>
          <span class="avatar sm" aria-hidden="true">${icon("users")}</span>
          <div class="tc-grp-item-txt">
            <b>${esc(activeGroup.displayName)}</b>
          </div>
        </div>
        <button type="button" class="tc-fav-btn${isActiveFav ? " is-fav" : ""}" data-a="tc-group-fav-toggle" data-key="${esc(activeGroup.key)}" aria-pressed="${isActiveFav}" title="${isActiveFav ? "Убрать из избранного" : "В избранное"}">${isActiveFav ? "★ В избранном" : "☆ В избранное"}</button>
      </div>
      <div class="tc-grp-subtabs">
        <div class="ta-tabs" role="tablist">
          <button type="button" class="ta-tab-btn" role="tab" data-a="tc-group-subview" data-v="chat" aria-selected="${subView === "chat"}">Чат группы</button>
          <button type="button" class="ta-tab-btn" role="tab" data-a="tc-group-subview" data-v="students" aria-selected="${subView === "students"}">Студенты</button>
        </div>
      </div>
      ${bodyHTML}
    </div>`;
  }

  function renderCommGridSectionHTML(opts) {
    const o = opts || {};
    const mApi = o.mApi;
    if (mApi && typeof mApi.bindCommSidebarResizer === "function") mApi.bindCommSidebarResizer();
    const gAttrs = (mApi && typeof mApi.commGridAttrs === "function")
      ? mApi.commGridAttrs()
      : { compactCls: "", styleAttr: "" };
    const resizerHTML = (mApi && typeof mApi.renderCommResizerHTML === "function")
      ? mApi.renderCommResizerHTML()
      : "";
    const cls = `card comm-chat-grid${o.extraCls ? (" " + o.extraCls) : ""}${gAttrs.compactCls}${o.hasActive ? " has-active-thread" : ""}`;
    return `<section class="${cls}" id="${esc(o.id)}"${gAttrs.styleAttr} aria-label="${esc(o.label)}">${o.sidebarHTML || ""}${resizerHTML}${o.paneHTML || ""}</section>${o.afterHTML || ""}`;
  }

  function renderCommGroupsHTML(st, groups) {
    const isMobile = typeof window !== "undefined" && window.innerWidth > 0 && window.innerWidth <= 899;
    const favGroups = Array.isArray(st.favoriteGroups) ? st.favoriteGroups : [];
    const sortedGroups = groups.slice().sort((a, b) => Number(favGroups.includes(b.key)) - Number(favGroups.includes(a.key)));
    const grpQuery = String(st.grpSearchQuery || "").trim().toLowerCase();
    const baseGroups = st.groupFavOnly ? sortedGroups.filter((g) => favGroups.includes(g.key)) : sortedGroups;
    const visibleGroups = grpQuery
      ? baseGroups.filter((g) => String(g.displayName || "").toLowerCase().includes(grpQuery) || String(g.groupName || "").toLowerCase().includes(grpQuery))
      : baseGroups;
    let activeGroup = st.activeGroupKey ? groups.find((g) => g.key === st.activeGroupKey) : null;
    if (!activeGroup && visibleGroups.length && !isMobile) {
      activeGroup = visibleGroups[0];
    }
    const hasActive = Boolean(activeGroup);
    const mApi = EGE.views && EGE.views.messenger;

    const emptyGroupsSidebarHTML = `<div class="empty">
      <b>Учебных групп пока нет</b>
      <span>Создайте курс в разделе «Курсы», чтобы вести групповой чат и список участников.</span>
      <button type="button" class="btn sm" data-a="go" data-v="tutor-courses">Открыть «Курсы»</button>
    </div>`;

    const listBodyHTML = !groups.length
      ? emptyGroupsSidebarHTML
      : `<div class="tc-grp-list">
        ${visibleGroups.length
          ? visibleGroups.map((g) => renderGroupItemHTML(g, Boolean(activeGroup && g.key === activeGroup.key), favGroups.includes(g.key), mApi)).join("")
          : `<div class="small muted" style="padding:14px">${grpQuery ? "Группа не найдена. Попробуйте другой запрос." : "Нет избранных групп — нажмите ☆ рядом с группой."}</div>`}
      </div>`;

    const sidebarHTML = `<div class="comm-chat-sidebar tc-grp-sidebar">
      <div class="mc-search-wrap">
        <span class="mc-search-ico">${icon("search")}</span>
        <input class="input mc-search-inp" id="tc-grp-search" data-tc="grp-search" type="search" autocomplete="off" placeholder="Поиск чатов" value="${esc(st.grpSearchQuery || "")}">
      </div>
      ${listBodyHTML}
    </div>`;

    const paneHTML = !groups.length
      ? `<div class="comm-chat-pane tc-grp-pane is-empty">
          <div class="empty">
            <b>Учебных групп пока нет</b>
            <span>После создания курса здесь откроется групповой чат и список участников.</span>
          </div>
        </div>`
      : renderGroupPaneHTML(st, activeGroup, "tc-group-back");
    return renderCommGridSectionHTML({
      id: "tc-comm-groups",
      extraCls: "tc-grp-grid",
      label: "Учебные группы и чаты",
      hasActive,
      sidebarHTML,
      paneHTML,
      mApi
    });
  }

  function renderCommUnifiedHTML(st, groups, mApi, mode) {
    const isFavMode = mode === "fav";
    const isMobile = typeof window !== "undefined" && window.innerWidth > 0 && window.innerWidth <= 899;
    const favGroups = Array.isArray(st.favoriteGroups) ? st.favoriteGroups : [];
    const favThreads = Array.isArray(st.favoriteThreads) ? st.favoriteThreads : [];
    const allThreads = mApi && typeof mApi.listThreads === "function" ? mApi.listThreads() : [];
    const q = String(st.allSearchQuery || "").trim().toLowerCase();

    const sortedGroups = groups.slice().sort((a, b) => Number(favGroups.includes(b.key)) - Number(favGroups.includes(a.key)));
    const baseGroups = isFavMode ? sortedGroups.filter((g) => favGroups.includes(g.key)) : sortedGroups;
    const visibleGroups = q
      ? baseGroups.filter((g) => String(g.displayName || "").toLowerCase().includes(q) || String(g.groupName || "").toLowerCase().includes(q))
      : baseGroups;

    const baseThreads = isFavMode ? allThreads.filter((t) => favThreads.includes(t.threadId)) : allThreads;
    const visibleThreads = (q && mApi && typeof mApi.filterThreads === "function")
      ? mApi.filterThreads(baseThreads, q)
      : baseThreads;

    const isAdminSite = Boolean(typeof window !== "undefined" && window.EGE_HOST && window.EGE_HOST.site === "admin");
    const adminSupportThreads = (isAdminSite && !isFavMode && mApi && typeof mApi.listAdminSupportThreads === "function")
      ? mApi.listAdminSupportThreads()
      : [];
    const visibleAdminSupport = (q && mApi && typeof mApi.filterThreads === "function")
      ? mApi.filterThreads(adminSupportThreads, q)
      : adminSupportThreads;

    const supportTh = (!isAdminSite && !isFavMode && mApi && typeof mApi.getSupportThread === "function")
      ? mApi.getSupportThread()
      : null;
    const showSupport = Boolean(
      supportTh && (!q || (typeof mApi.matchesSupportQuery === "function" ? mApi.matchesSupportQuery(q, supportTh) : true))
    );

    const activeTid = mApi && typeof mApi.getActiveThreadId === "function" ? mApi.getActiveThreadId() : "";
    const activeAdminSup = (isAdminSite && activeTid && !isFavMode)
      ? (visibleAdminSupport.find((t) => t.threadId === activeTid) || adminSupportThreads.find((t) => t.threadId === activeTid) || null)
      : null;
    const isSupportActive = Boolean(
      activeAdminSup || (activeTid && showSupport && supportTh && mApi && typeof mApi.isSupportThread === "function" && mApi.isSupportThread(activeTid))
    );
    let selectedThread = activeAdminSup
      ? activeAdminSup
      : (isSupportActive
        ? supportTh
        : (activeTid ? visibleThreads.find((t) => t.threadId === activeTid) : null));
    let selectedGroup = st.activeGroupKey ? visibleGroups.find((g) => g.key === st.activeGroupKey) : null;
    let resolvedKind = "";

    if (st.allActiveKind === "group" && selectedGroup) {
      resolvedKind = "group";
    } else if (st.allActiveKind === "student" && selectedThread) {
      resolvedKind = "student";
    } else if (!st.allActiveKind && selectedThread) {
      resolvedKind = "student";
    } else if (!st.allActiveKind && selectedGroup) {
      resolvedKind = "group";
    } else if (!isMobile) {
      if (isAdminSite && visibleAdminSupport.length) {
        selectedThread = selectedThread || visibleAdminSupport[0];
        resolvedKind = "student";
      } else if (visibleThreads.length) {
        selectedThread = selectedThread || visibleThreads[0];
        resolvedKind = "student";
      } else if (visibleGroups.length) {
        selectedGroup = selectedGroup || visibleGroups[0];
        resolvedKind = "group";
      } else if (showSupport && supportTh) {
        selectedThread = supportTh;
        resolvedKind = "student";
      }
    }

    const activeThreadId = resolvedKind === "student" && selectedThread ? selectedThread.threadId : "";
    const activeGroupKey = resolvedKind === "group" && selectedGroup ? selectedGroup.key : "";
    const hasActive = Boolean(resolvedKind);

    const adminSupportItemsHTML = (visibleAdminSupport.length && mApi && typeof mApi.renderThreadItemHTML === "function")
      ? visibleAdminSupport.map((th) => mApi.renderThreadItemHTML(th, activeThreadId, true, "tc-tg-open-thread")).join("")
      : "";
    const supportItemHTML = adminSupportItemsHTML || ((showSupport && supportTh && mApi && typeof mApi.renderThreadItemHTML === "function")
      ? mApi.renderThreadItemHTML(supportTh, activeThreadId, true, "tc-tg-open-thread")
      : "");
    const groupItemsHTML = visibleGroups.map((g) => renderGroupItemHTML(g, g.key === activeGroupKey, favGroups.includes(g.key), mApi)).join("");
    const threadItemsHTML = visibleThreads.map((th) => (
      mApi && typeof mApi.renderThreadItemHTML === "function"
        ? mApi.renderThreadItemHTML(th, activeThreadId, true, "tc-tg-open-thread")
        : ""
    )).join("");
    const hasAnyVisible = visibleAdminSupport.length > 0 || showSupport || visibleGroups.length > 0 || visibleThreads.length > 0;

    const emptySidebarHTML = isFavMode
      ? `<div class="empty"><b>В избранном пока пусто</b><span>Нажмите ☆ в чате ученика или рядом с группой, чтобы закрепить диалог здесь.</span><button type="button" class="btn sm" data-a="tc-comm-mode" data-v="all">Все чаты</button></div>`
      : `<div class="empty"><b>Диалоги не найдены</b><span>Попробуйте изменить поисковый запрос или проверьте заявки.</span></div>`;

    const sidebarHTML = `<div class="comm-chat-sidebar tc-tg-unified-sidebar">
      <div class="mc-search-wrap">
        <span class="mc-search-ico">${icon("search")}</span>
        <input class="input mc-search-inp" id="tc-all-search" data-tc="all-search" type="search" autocomplete="off" placeholder="Поиск чатов" value="${esc(st.allSearchQuery || "")}">
      </div>
      ${hasAnyVisible
        ? `<div class="mc-thread-list is-full tc-tg-list">${supportItemHTML}${groupItemsHTML}${threadItemsHTML}</div>`
        : emptySidebarHTML}
    </div>`;

    let paneHTML = "";
    if (resolvedKind === "group" && selectedGroup) {
      paneHTML = renderGroupPaneHTML(st, selectedGroup, "tc-tg-back");
    } else if (resolvedKind === "student" && selectedThread && mApi && typeof mApi.renderCommPaneHTML === "function") {
      paneHTML = mApi.renderCommPaneHTML(selectedThread, visibleThreads, "tutor", { backAction: "tc-tg-back", openAction: "tc-tg-open-thread" });
    } else {
      paneHTML = `<div class="comm-chat-pane is-empty">
        <div class="empty"><b>${isFavMode && !hasAnyVisible ? "Нет избранных диалогов" : "Выберите чат слева"}</b><span>${isFavMode && !hasAnyVisible ? "Добавляйте важные чаты с учениками и учебные группы через ☆." : "Здесь объединены личные переписки с учениками и чаты учебных групп."}</span></div>
      </div>`;
    }

    const lightboxHTML = mApi && typeof mApi.renderLightboxHTML === "function" ? mApi.renderLightboxHTML(true) : "";
    const secId = isFavMode ? "tc-comm-fav" : "tc-comm-all";
    const secLabel = isFavMode ? "Избранные чаты" : "Все чаты";
    return renderCommGridSectionHTML({
      id: secId,
      extraCls: "tc-tg-unified-grid",
      label: secLabel,
      hasActive,
      sidebarHTML,
      paneHTML,
      afterHTML: lightboxHTML,
      mApi
    });
  }

  function renderCommSupportAdminHTML(st, mApi) {
    const isMobile = typeof window !== "undefined" && window.innerWidth > 0 && window.innerWidth <= 899;
    const allSup = mApi && typeof mApi.listAdminSupportThreads === "function" ? mApi.listAdminSupportThreads() : [];
    const supFilter = st.supStatusFilter || "all";
    const supQuery = String(st.supSearchQuery || "").trim().toLowerCase();
    const byStatus = allSup.filter((t) => {
      if (!t) return false;
      if (supFilter === "open") return t.supportStatus === "open" || t.supportStatus === "in_progress";
      if (supFilter === "resolved") return t.supportStatus === "resolved" || t.supportStatus === "closed";
      return true;
    });
    const visibleSup = (supQuery && mApi && typeof mApi.filterThreads === "function")
      ? mApi.filterThreads(byStatus, supQuery)
      : byStatus;
    const activeTid = mApi && typeof mApi.getActiveThreadId === "function" ? mApi.getActiveThreadId() : "";
    let selectedSup = (activeTid && mApi && typeof mApi.isAdminSupportThread === "function" && mApi.isAdminSupportThread(activeTid))
      ? (visibleSup.find((t) => t.threadId === activeTid) || allSup.find((t) => t.threadId === activeTid) || null)
      : null;
    if (!selectedSup && !isMobile && visibleSup.length) {
      selectedSup = visibleSup[0];
    }
    const activeSupId = selectedSup ? selectedSup.threadId : "";
    const hasActive = Boolean(selectedSup);

    const filterPillsHTML = `<div class="mc-sup-filters" role="group" aria-label="Статус обращений">
      ${[["all", "Все"], ["open", "Открытые"], ["resolved", "Решённые"]].map(([val, lbl]) => `<button type="button" class="mc-sup-filter-btn" data-a="tc-sup-filter" data-v="${val}" aria-pressed="${supFilter === val ? "true" : "false"}">${lbl}</button>`).join("")}
    </div>`;

    const sidebarHTML = `<div class="comm-chat-sidebar tc-tg-unified-sidebar">
      <div class="mc-search-wrap">
        <span class="mc-search-ico">${icon("search")}</span>
        <input class="input mc-search-inp" id="tc-sup-search" data-tc="sup-search" type="search" autocomplete="off" placeholder="Поиск по коду или имени…" value="${esc(st.supSearchQuery || "")}">
      </div>
      ${filterPillsHTML}
      ${visibleSup.length
        ? `<div class="mc-thread-list is-full tc-tg-list">${visibleSup.map((th) => mApi.renderThreadItemHTML(th, activeSupId, true, "tc-tg-open-thread")).join("")}</div>`
        : `<div class="empty"><b>Обращений в техподдержку нет</b><span>Когда пользователи напишут в техподдержку, диалоги появятся здесь с кодом и именем.</span></div>`}
    </div>`;

    const paneHTML = selectedSup && mApi && typeof mApi.renderCommPaneHTML === "function"
      ? mApi.renderCommPaneHTML(selectedSup, visibleSup, "tutor", { backAction: "tc-tg-back", openAction: "tc-tg-open-thread" })
      : `<div class="comm-chat-pane is-empty">
          <div class="empty"><b>Выберите обращение слева</b><span>У каждого диалога отображается код обращения и имя пользователя, чтобы отвечать точно адресату.</span></div>
        </div>`;

    const lightboxHTML = mApi && typeof mApi.renderLightboxHTML === "function" ? mApi.renderLightboxHTML(true) : "";
    return renderCommGridSectionHTML({
      id: "tc-comm-support",
      extraCls: "tc-tg-unified-grid",
      label: "Техподдержка",
      hasActive,
      sidebarHTML,
      paneHTML,
      afterHTML: lightboxHTML,
      mApi
    });
  }

  function renderCommTab(st) {
    const cur = st || tState();
    const isAdminSite = Boolean(typeof window !== "undefined" && window.EGE_HOST && window.EGE_HOST.site === "admin");
    const groups = (EGE.views && EGE.views.teacherAgent && typeof EGE.views.teacherAgent.getGroupsCatalog === "function")
      ? EGE.views.teacherAgent.getGroupsCatalog()
      : [];
    const mApi = EGE.views && EGE.views.messenger;
    if (mApi && typeof mApi.hydrateFromBackend === "function") {
      mApi.hydrateFromBackend(false);
    }
    const validModes = isAdminSite
      ? ["support", "all", "students", "groups", "fav", "unread"]
      : ["all", "students", "groups", "fav", "unread"];
    const commMode = validModes.includes(cur.commMode) ? cur.commMode : "students";
    const threads = mApi && typeof mApi.listThreads === "function" ? mApi.listThreads() : [];
    const supportThreads = (isAdminSite && mApi && typeof mApi.listAdminSupportThreads === "function")
      ? mApi.listAdminSupportThreads()
      : [];
    const unreadSupportCount = (isAdminSite && mApi && typeof mApi.getAdminSupportUnreadCount === "function")
      ? Math.max(0, Number(mApi.getAdminSupportUnreadCount() || 0))
      : 0;
    const openSupportCount = supportThreads.filter((t) => t && (t.supportStatus === "open" || t.supportStatus === "in_progress")).length;
    const unreadThreadsCount = threads.filter((t) => t && Math.max(0, Number(t.unreadCount || 0)) > 0).length;
    const unreadGroupsCount = groups.filter((g) => g && Math.max(0, Number(g.unreadCount || 0)) > 0).length;
    const unreadAllCount = unreadThreadsCount + unreadGroupsCount + unreadSupportCount;
    const favGroups = Array.isArray(cur.favoriteGroups) ? cur.favoriteGroups : [];
    const favThreads = Array.isArray(cur.favoriteThreads) ? cur.favoriteThreads : [];
    const unreadFavCount =
      groups.filter((g) => g && favGroups.includes(g.key) && Math.max(0, Number(g.unreadCount || 0)) > 0).length +
      threads.filter((t) => t && favThreads.includes(t.threadId) && Math.max(0, Number(t.unreadCount || 0)) > 0).length;

    const folders = isAdminSite
      ? [
          { id: "support", label: "Поддержка", ico: "support", count: unreadSupportCount || openSupportCount, accent: (unreadSupportCount || openSupportCount) > 0 },
          { id: "all", label: "Все чаты", ico: "all", count: unreadAllCount, accent: unreadAllCount > 0 },
          { id: "students", label: "Ученики", ico: "students", count: unreadThreadsCount, accent: unreadThreadsCount > 0 },
          { id: "groups", label: "Группы", ico: "groups", count: unreadGroupsCount, accent: unreadGroupsCount > 0 },
          { id: "fav", label: "Избранное", ico: "fav", count: unreadFavCount, accent: unreadFavCount > 0 },
          { id: "unread", label: "Непрочитанные", ico: "unread", count: unreadAllCount, accent: unreadAllCount > 0 }
        ]
      : [
          { id: "all", label: "Все чаты", ico: "all", count: unreadAllCount, accent: unreadAllCount > 0 },
          { id: "students", label: "Ученики", ico: "students", count: unreadThreadsCount, accent: unreadThreadsCount > 0 },
          { id: "groups", label: "Группы", ico: "groups", count: unreadGroupsCount, accent: unreadGroupsCount > 0 },
          { id: "fav", label: "Избранное", ico: "fav", count: unreadFavCount, accent: unreadFavCount > 0 },
          { id: "unread", label: "Непрочитанные", ico: "unread", count: unreadAllCount, accent: unreadAllCount > 0 }
        ];

    const railHTML = mApi && typeof mApi.renderTgFolderRailHTML === "function"
      ? mApi.renderTgFolderRailHTML({ folders, activeId: commMode, action: "tc-comm-mode", attrName: "data-v" })
      : "";

    let mainHTML = "";
    if (isAdminSite && commMode === "support") {
      mainHTML = renderCommSupportAdminHTML(cur, mApi);
    } else if (commMode === "groups") {
      mainHTML = renderCommGroupsHTML(cur, groups);
    } else if (commMode === "all" || commMode === "fav") {
      mainHTML = renderCommUnifiedHTML(cur, groups, mApi, commMode);
    } else {
      mainHTML = mApi && typeof mApi.renderCommWorkspaceHTML === "function"
        ? mApi.renderCommWorkspaceHTML({ compact: false, unreadOnly: commMode === "unread" })
        : `<div class="empty"><b>Чаты временно недоступны</b></div>`;
    }

    return `<div class="tc-tg-shell" id="tc-tg-shell">${railHTML}<div class="tc-tg-main">${mainHTML}</div></div>`;
  }

  function viewCabinet() {
    ensureCountdownTimer();
    ensureRealtimeConnected();
    ensureServerHydrated();
    const TDATA = getTDATA();
    const st = tState();
    const p = st.profile;
    const allReqs = syncedRequests();
    const pendingList = allReqs.filter((r) => r.status === "pending");
    const acceptedList = allReqs.filter((r) => r.status === "accepted");
    const baseSplit = TDATA && typeof TDATA.commissionSplit === "function" ? TDATA.commissionSplit(p.price) : { total: p.price, fee: Math.round(p.price * 0.05), sbpFee: Math.round(p.price * 0.01), payout: Math.max(0, p.price - Math.round(p.price * 0.05) - Math.round(p.price * 0.01)), pct: 5, sbpPct: 1 };
    const normalizedTab = st.tab === "calendar" ? "students" : st.tab;
    const activeTab = ["requests", "leads", "profile", "students", "comm"].includes(normalizedTab) ? normalizedTab : "requests";

    let bodyHTML = "";
    if (activeTab === "leads") bodyHTML = renderLeadsTab(st, TDATA);
    else if (activeTab === "profile") bodyHTML = renderProfileTab(st, TDATA, baseSplit);
    else if (activeTab === "students") bodyHTML = renderCalendarTab(st, TDATA, allReqs);
    else if (activeTab === "comm") bodyHTML = renderCommTab(st);
    else bodyHTML = renderRequestsTab(st, TDATA, allReqs, pendingList, acceptedList, baseSplit);

    return bodyHTML;
  }


  function handleAction(act, el) {
    const st = tState();
    const d = (el && el.dataset) || {};
    const id = d.id || "";

    if (act === "tc-tab") {
      const rawTab = d.tab === "calendar" ? "students" : d.tab;
      const nextTab = ["requests", "leads", "profile", "students", "comm"].includes(rawTab) ? rawTab : "requests";
      st.tab = nextTab;
      saveState();
      if (typeof getCtx().go === "function") getCtx().go("tutor-" + nextTab);
      else if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-jump-pending") {
      st.tab = "requests";
      if (st.filter === "accepted") st.filter = "all";
      saveState();
      if (typeof getCtx().go === "function") getCtx().go("tutor-requests");
      else if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender(true);
      if (typeof setTimeout === "function" && typeof document !== "undefined" && typeof document.getElementById === "function") {
        setTimeout(() => {
          const elFirst = document.getElementById("tc-first-pending");
          if (elFirst && typeof elFirst.scrollIntoView === "function") {
            elFirst.scrollIntoView({ behavior: "smooth", block: "center" });
          }
        }, 40);
      }
      return true;
    }

    if (act === "tc-bump") {
      const targetId = el && el.dataset && el.dataset.id ? String(el.dataset.id) : "";
      const spList = Array.isArray(st.searchProfiles) ? st.searchProfiles : [];
      const sp = (targetId && spList.find((x) => String(x.id || "") === targetId)) || getEditingSearchProfile(st);
      if (sp && sp.published === false) {
        if (typeof getCtx().toast === "function") getCtx().toast("Сначала верните профиль в поиск, чтобы поднять его");
        return true;
      }
      const rem = manualBumpRemainingMs(st);
      if (rem > 0) {
        if (typeof getCtx().notifySide === "function") {
          getCtx().notifySide("Ручное поднятие раз в 4 ч", `Повторить можно через ${formatCountdown(rem)} (последнее — ${formatTimestamp(st.lastManualBumpAt)}).`);
        }
        return true;
      }
      sp.bumpedToday = true;
      st.bumpedToday = true;
      st.lastManualBumpAt = Date.now();
      st.bumpCount = (Number(st.bumpCount) || 0) + 1;
      syncProfileMirror(st);
      syncPublishedTutor(st);
      saveState();
      const ctxStore = getCtx().store;
      if (ctxStore && ctxStore.backend && ctxStore.user && EGE.api && EGE.api.tutor) {
        EGE.api.tutor.bump(isServerProfileId(sp.id) ? sp.id : undefined).catch(() => {});
      }
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().notifySide === "function") {
        getCtx().notifySide("Анкета поднята в топ (0 ₽)", "Следующее ручное поднятие будет доступно через 4 часа.");
      }
      return true;
    }

    if (act === "tc-account-save") {
      if (!st.account || typeof st.account !== "object") st.account = {};
      if (typeof document !== "undefined" && typeof document.getElementById === "function") {
        const nameEl = document.getElementById("tc-hh-name");
        if (nameEl && typeof nameEl.value === "string") st.account.name = nameEl.value.trim().slice(0, 48);
        const tgEl = document.getElementById("tc-hh-tg");
        if (tgEl && typeof tgEl.value === "string") st.account.telegram = tgEl.value.trim() ? formatTelegram(tgEl.value) : "";
        const waEl = document.getElementById("tc-hh-wa");
        if (waEl && typeof waEl.value === "string") {
          const digits = waEl.value.replace(/\D+/g, "");
          st.account.whatsapp = digits.length >= 10 ? formatPhone(waEl.value) : "";
        }
        const maxEl = document.getElementById("tc-hh-max");
        if (maxEl && typeof maxEl.value === "string") st.account.maxHandle = maxEl.value.trim().slice(0, 48);
        const vkEl = document.getElementById("tc-hh-vk");
        if (vkEl && typeof vkEl.value === "string") st.account.vk = vkEl.value.trim().slice(0, 64);
      }
      if (String(st.account.name || "").trim().length < 2) {
        if (typeof getCtx().toast === "function") getCtx().toast("Укажите имя и фамилию преподавателя (минимум 2 символа)");
        return true;
      }
      syncProfileMirror(st);
      syncPublishedTutor(st);
      saveState();
      const ctxStore = getCtx().store;
      if (ctxStore && ctxStore.backend && ctxStore.user && EGE.api && EGE.api.tutor && typeof EGE.api.tutor.updateAccount === "function") {
        persistTutorAccountToServer(st, { silent: false });
      } else {
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
        if (typeof getCtx().notifySide === "function") {
          getCtx().notifySide("Данные аккаунта сохранены", `${st.account.name} · настройки применены ко всем профилям поиска.`);
        }
      }
      return true;
    }

    if (act === "tc-sp-new") {
      const spList = Array.isArray(st.searchProfiles) ? st.searchProfiles : [];
      if (spList.length >= 10) {
        if (typeof getCtx().toast === "function") getCtx().toast("Можно создать не более 10 профилей для поиска");
        return true;
      }
      st.spEditorOpen = false;
      st.creatingSearchProfile = true;
      st.newProfileDraft = createEmptySearchProfile(st.account, { published: true });
      st.confirmDeleteProfileId = null;
      st.profilePreview = false;
      syncProfileMirror(st);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof document !== "undefined" && typeof setTimeout === "function") {
        setTimeout(() => {
          const ed = document.getElementById("tc-sp-editor");
          if (ed && typeof ed.scrollIntoView === "function") ed.scrollIntoView({ behavior: "smooth", block: "start" });
        }, 30);
      }
      return true;
    }

    if (act === "tc-sp-cancel-new") {
      st.creatingSearchProfile = false;
      st.spEditorOpen = false;
      st.newProfileDraft = null;
      st.profilePreview = false;
      syncProfileMirror(st);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-sp-close-edit") {
      st.spEditorOpen = false;
      st.profilePreview = false;
      st.confirmDeleteProfileId = null;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-sp-select") {
      const tid = String(d.id || "");
      if (tid && (st.searchProfiles || []).some((item) => item && item.id === tid)) {
        if (st.spEditorOpen && !st.creatingSearchProfile && st.activeSearchProfileId === tid) {
          st.spEditorOpen = false;
          st.profilePreview = false;
        } else {
          st.creatingSearchProfile = false;
          st.newProfileDraft = null;
          st.activeSearchProfileId = tid;
          st.spEditorOpen = true;
          st.profilePreview = false;
        }
        st.confirmDeleteProfileId = null;
        syncProfileMirror(st);
        saveState();
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      }
      return true;
    }

    if (act === "tc-sp-toggle-pub") {
      const tid = String(d.id || "");
      const target = (st.searchProfiles || []).find((item) => item && item.id === tid);
      if (!target) return true;
      const nextPub = target.published === false;
      target.published = nextPub;
      syncProfileMirror(st);
      syncPublishedTutor(st);
      saveState();
      const ctxStore = getCtx().store;
      if (ctxStore && ctxStore.backend && ctxStore.user && EGE.api && EGE.api.tutor && typeof EGE.api.tutor.setProfilePublished === "function" && isServerProfileId(tid)) {
        EGE.api.tutor.setProfilePublished(tid, nextPub).then((res) => {
          if (res && res.tutor) {
            target.published = res.tutor.published !== false;
            syncProfileMirror(st);
            syncPublishedTutor(st);
            saveState();
          }
          refreshPublicTutorsFromServer();
          if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
        }).catch((err) => {
          target.published = !nextPub;
          syncProfileMirror(st);
          syncPublishedTutor(st);
          saveState();
          if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
          if (typeof getCtx().toast === "function") getCtx().toast((err && err.message) || "Не удалось изменить статус профиля");
        });
      }
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().toast === "function") getCtx().toast(nextPub ? "Профиль показан в поиске" : "Профиль скрыт из поиска");
      return true;
    }

    if (act === "tc-sp-delete-ask") {
      st.confirmDeleteProfileId = String(d.id || "") || null;
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-sp-delete-cancel") {
      st.confirmDeleteProfileId = null;
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-sp-delete-confirm") {
      const tid = String(d.id || "");
      st.confirmDeleteProfileId = null;
      if (!tid) return true;
      const applyLocalRemove = () => {
        st.searchProfiles = (st.searchProfiles || []).filter((item) => item && item.id !== tid);
        if (st.activeSearchProfileId === tid) {
          st.activeSearchProfileId = (st.searchProfiles[0] && st.searchProfiles[0].id) || "";
          st.spEditorOpen = false;
          st.profilePreview = false;
        }
        const TDATA = getTDATA();
        if (TDATA && typeof TDATA.removeCustomTutor === "function") TDATA.removeCustomTutor(tid);
        syncProfileMirror(st);
        saveState();
      };
      const ctxStore = getCtx().store;
      if (ctxStore && ctxStore.backend && ctxStore.user && EGE.api && EGE.api.tutor && typeof EGE.api.tutor.deleteProfile === "function" && isServerProfileId(tid)) {
        EGE.api.tutor.deleteProfile(tid).then((res) => {
          if (res && res.archived) {
            const target = (st.searchProfiles || []).find((item) => item && item.id === tid);
            if (target) target.published = false;
            syncProfileMirror(st);
            syncPublishedTutor(st);
            saveState();
            if (typeof getCtx().toast === "function") getCtx().toast("У профиля есть история заявок — он скрыт из поиска (архивирован)");
          } else {
            applyLocalRemove();
            if (typeof getCtx().toast === "function") getCtx().toast("Профиль для поиска удалён");
          }
          refreshPublicTutorsFromServer();
          hydrateFromBackend({ force: true });
          if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
        }).catch((err) => {
          if (typeof getCtx().toast === "function") getCtx().toast((err && err.message) || "Не удалось удалить профиль");
          if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
        });
        return true;
      }
      applyLocalRemove();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().toast === "function") getCtx().toast("Профиль для поиска удалён");
      return true;
    }

    if (act === "tc-sp-save-draft") {
      const domForm = (typeof document !== "undefined" && typeof document.querySelector === "function")
        ? document.querySelector('[data-f="tc-profile"]')
        : null;
      return submitSearchProfileForm(st, domForm, { published: false });
    }

    if (act === "tc-bump-details-toggle") {
      st.bumpDetailsOpen = !st.bumpDetailsOpen;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-autobump-toggle") {
      st.autoBump24h = !st.autoBump24h;
      markSwitchAnim("autobump", st.autoBump24h);
      if (st.autoBump24h) {
        const now = Date.now();
        st.lastAutoBumpAt = now;
        st.lastBumpAt = now;
      }
      syncPublishedTutor(st);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().notifySide === "function") {
        getCtx().notifySide(
          st.autoBump24h ? "Автопродвижение 24 ч включено" : "Автопродвижение на паузе",
          st.autoBump24h ? `Анкета будет автоматически подниматься каждые 24 часа (к ${st.autoBumpHour} Якт).` : "Поднятие доступно вручную кнопкой раз в 4 ч."
        );
      }
      return true;
    }

    if (act === "tc-messenger-cancel") {
      st.msgrLinkOpen = "";
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-messenger-open" || act === "tc-messenger-link" || act === "tc-messenger-unlink") {
      const ch = String((el && el.dataset && el.dataset.ch) || "");
      const metaMap = {
        google: { label: "Google", inputId: "tc-hh-google" },
        github: { label: "GitHub", inputId: "tc-hh-github" },
        telegram: { label: "Telegram", inputId: "tc-hh-tg" },
        whatsapp: { label: "WhatsApp", inputId: "tc-hh-wa" },
        maxHandle: { label: "MAX", inputId: "tc-hh-max" },
        vk: { label: "ВКонтакте", inputId: "tc-hh-vk" }
      };
      const meta = metaMap[ch];
      if (!meta) return false;
      const acc = st.account || (st.account = {});
      const syncProfileDoc = (patch) => {
        if (typeof getCtx().patchDoc === "function") {
          getCtx().patchDoc("profile", patch);
        } else {
          const cs = getCtx().store;
          if (cs && cs.docs) cs.docs.profile = Object.assign({}, cs.docs.profile || {}, patch);
        }
      };
      if (act === "tc-messenger-open") {
        st.msgrLinkOpen = ch;
        if (!st.msgrLinkDraft || typeof st.msgrLinkDraft !== "object") st.msgrLinkDraft = {};
        if (st.msgrLinkDraft[ch] == null) st.msgrLinkDraft[ch] = String(acc[ch] || "");
        const ctxUi = getCtx().ui;
        if (ctxUi) ctxUi.focusNext = meta.inputId;
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
        return true;
      }
      if (act === "tc-messenger-unlink") {
        acc[ch] = "";
        if (st.msgrLinkDraft) delete st.msgrLinkDraft[ch];
        if (st.msgrLinkOpen === ch) st.msgrLinkOpen = "";
        if (ch === "google") {
          syncProfileDoc({ linkedGoogle: { connected: false, email: "" } });
        } else if (ch === "github") {
          syncProfileDoc({ linkedGithub: { connected: false, username: "" } });
        } else if (ch === "telegram") {
          const cs = getCtx().store;
          const cu = getCtx().ui;
          if (cs && cs.backend && cs.user && EGE.api && EGE.api.telegram && cs.telegramBinding) {
            try { EGE.api.telegram.unlink(); } catch (e) { /* обновим локально */ }
            cs.telegramBinding = null;
          }
          if (cu) cu.tgLinkDeepUrl = "";
          syncProfileDoc({ linkedTelegram: { connected: false, handle: "" } });
        }
        syncProfileMirror(st);
        syncPublishedTutor(st);
        saveState();
        if (ch !== "google" && ch !== "github") {
          persistTutorAccountToServer(st, { silent: true });
        }
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
        if (typeof getCtx().notifySide === "function") {
          getCtx().notifySide(`Аккаунт ${meta.label} отвязан`, "Вы можете привязать его снова в профиле.");
        }
        return true;
      }
      const domInp = (typeof document !== "undefined" && typeof document.getElementById === "function")
        ? document.getElementById(meta.inputId)
        : null;
      const rawDraft = st.msgrLinkDraft && st.msgrLinkDraft[ch] != null ? String(st.msgrLinkDraft[ch]) : "";
      const rawVal = (domInp && typeof domInp.value === "string" && domInp.value.trim())
        ? domInp.value
        : (rawDraft.trim() ? rawDraft : String(acc[ch] || ""));
      let nextVal = "";
      if (rawVal.trim()) {
        if (ch === "google") nextVal = rawVal.trim().slice(0, 80);
        else if (ch === "github") nextVal = rawVal.trim().replace(/^https?:\/\/(?:www\.)?github\.com\//i, "").replace(/^@+/, "").split(/[/?#]/)[0].slice(0, 39);
        else if (ch === "telegram") nextVal = formatTelegram(rawVal);
        else if (ch === "whatsapp") nextVal = formatPhone(rawVal);
        else if (ch === "maxHandle") nextVal = rawVal.trim().slice(0, 48);
        else if (ch === "vk") nextVal = rawVal.trim().slice(0, 64);
      }
      const curVal = String(nextVal || "").trim();
      let ok = false;
      if (ch === "google") {
        const atIdx = curVal.indexOf("@");
        ok = curVal.length >= 5 && atIdx >= 1 && curVal.indexOf(".", atIdx) > atIdx + 1;
      } else if (ch === "github") {
        ok = /^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,38})$/.test(curVal);
      } else if (ch === "telegram") {
        ok = curVal.length >= 3;
      } else if (ch === "whatsapp") {
        ok = curVal.replace(/\D+/g, "").length >= 10;
      } else {
        ok = curVal.length >= 2;
      }
      if (!ok) {
        if (domInp && typeof domInp.focus === "function") domInp.focus();
        if (typeof getCtx().toast === "function") {
          getCtx().toast(ch === "google"
            ? "Укажите корректный email Google (например name@gmail.com)"
            : (ch === "github"
              ? "Укажите корректный логин GitHub (буквы, цифры и дефис)"
              : `Укажите логин, чтобы привязать ${meta.label}`));
        }
        return true;
      }
      acc[ch] = curVal;
      st.msgrLinkOpen = "";
      if (st.msgrLinkDraft) delete st.msgrLinkDraft[ch];
      if (ch === "google") {
        syncProfileDoc({ linkedGoogle: { connected: true, email: curVal } });
      } else if (ch === "github") {
        syncProfileDoc({ linkedGithub: { connected: true, username: curVal } });
      } else if (ch === "telegram") {
        syncProfileDoc({ linkedTelegram: { connected: true, handle: curVal } });
      }
      syncProfileMirror(st);
      syncPublishedTutor(st);
      saveState();
      if (ch !== "google" && ch !== "github") {
        persistTutorAccountToServer(st, { silent: true });
      }
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().notifySide === "function") {
        getCtx().notifySide(`Аккаунт ${meta.label} привязан`, `Аккаунт ${curVal} добавлен в ваш профиль.`);
      }
      return true;
    }

    if (act === "tc-photo-clear") {
      if (!st.account || typeof st.account !== "object") st.account = {};
      st.account.photo = "";
      st.account.hasPhoto = false;
      const ctx = getCtx();
      const ctxDocs = ctx.store && ctx.store.docs;
      if (typeof ctx.patchDoc === "function" && ctxDocs && ctxDocs.profile && ctxDocs.profile.photo) {
        ctx.patchDoc("profile", { photo: "" });
      }
      syncProfileMirror(st);
      syncPublishedTutor(st);
      saveState();
      persistTutorAccountToServer(st, { silent: true });
      if (typeof ctx.scheduleRender === "function") ctx.scheduleRender();
      return true;
    }

    if (act === "tc-account-edit") {
      st.accountEditOpen = !st.accountEditOpen;
      if (!st.accountEditOpen) st.tzMenuOpen = false;
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-account-edit-cancel") {
      st.accountEditOpen = false;
      st.tzMenuOpen = false;
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-account-edit-save") {
      if (!st.account || typeof st.account !== "object") st.account = {};
      const ctx = getCtx();
      if (typeof document !== "undefined" && typeof document.getElementById === "function") {
        const nameEl = document.getElementById("tc-hh-name");
        if (nameEl && typeof nameEl.value === "string") st.account.name = nameEl.value.trim().slice(0, 48);
      }
      if (String(st.account.name || "").trim().length < 2) {
        if (typeof ctx.toast === "function") ctx.toast("Укажите имя и фамилию преподавателя (минимум 2 символа)");
        return true;
      }
      if (typeof ctx.patchDoc === "function") ctx.patchDoc("profile", { name: st.account.name });
      syncProfileMirror(st);
      syncPublishedTutor(st);
      saveState();
      persistTutorAccountToServer(st, { silent: true });
      st.accountEditOpen = false;
      st.tzMenuOpen = false;
      if (typeof ctx.toast === "function") ctx.toast("Данные аккаунта сохранены");
      if (typeof ctx.scheduleRender === "function") ctx.scheduleRender();
      return true;
    }

    if (act === "tc-verif-refresh") {
      st._verifLoaded = false;
      ensureVerificationsLoaded(st);
      if (typeof getCtx().toast === "function") getCtx().toast("Статус верификации обновлён");
      return true;
    }

    if (act === "tc-city-pick") {
      if (CITY_OPTIONS.includes(d.v)) {
        if (!st.account || typeof st.account !== "object") st.account = {};
        st.account.city = d.v;
        st.account.timezone = d.v === "Москва" ? "UTC+3" : "UTC+9";
        syncProfileMirror(st);
        syncPublishedTutor(st);
        syncTutorCalendar(st);
        saveState();
        persistTutorAccountToServer(st, { silent: true });
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      }
      return true;
    }

    if (act === "tc-tz-toggle") {
      st.tzMenuOpen = !st.tzMenuOpen;
      if (st.tzMenuOpen) st.accountEditOpen = true;
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-tz-pick") {
      if (TZ_OPTIONS.some((tz) => tz.id === d.v)) {
        if (!st.account || typeof st.account !== "object") st.account = {};
        st.account.timezone = d.v;
        if (d.v === "UTC+3") st.account.city = "Москва";
        else if (d.v === "UTC+9") st.account.city = "Якутск";
      }
      st.tzMenuOpen = false;
      syncProfileMirror(st);
      syncPublishedTutor(st);
      syncTutorCalendar(st);
      saveState();
      persistTutorAccountToServer(st, { silent: true });
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-wa-panel-toggle") {
      st.waPanelOpen = !st.waPanelOpen;
      if (st.waPanelOpen) {
        st.calImportOpen = false;
        st.calAddOpen = false;
        st.calAddDraft = null;
      }
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-wa-global-toggle") {
      if (!st.waSettings) st.waSettings = { enabled: true, lead: "2h", channels: ["wa", "tg", "max"], template: "" };
      st.waSettings.enabled = !st.waSettings.enabled;
      markSwitchAnim("wa-global", st.waSettings.enabled);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-wa-channel") {
      if (!st.waSettings) st.waSettings = { enabled: true, lead: "2h", channels: ["wa", "tg", "max"], template: "" };
      const ch = String(d.ch || "");
      if (AUTO_CHANNELS.some((c) => c.id === ch)) {
        st.waSettings.channels = toggleArrayVal(normalizeChannelList(st.waSettings.channels), ch, true);
        saveState();
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      }
      return true;
    }

    if (act === "tc-wa-lead") {
      if (!st.waSettings) st.waSettings = { enabled: true, lead: "1h", leads: ["24h", "1h"], channels: ["wa", "tg", "max"], template: "" };
      if (WA_LEAD_OPTIONS.some((o) => o.id === d.v)) {
        const curLeads = normalizeLeadList(st.waSettings.leads);
        const idx = curLeads.indexOf(d.v);
        if (idx >= 0) curLeads.splice(idx, 1);
        else curLeads.push(d.v);
        st.waSettings.leads = normalizeLeadList(curLeads);
        st.waSettings.lead = d.v;
      }
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-lesson-notify-toggle") {
      if (!st.lessonAutoNotify || typeof st.lessonAutoNotify !== "object") st.lessonAutoNotify = {};
      const stu = d.stuId ? (st.students || []).find((x) => x.id === d.stuId) : null;
      const prev = getLessonNotifyConfig(st, id, stu);
      let nextEnabled = false;
      if (prev.leads.length > 0) {
        const savedLeads = prev.leads.slice();
        st.lessonAutoNotify[id] = { enabled: false, leads: [], lastLeads: savedLeads };
        if (stu) {
          stu.autoLeads = [];
          stu.autoNotify = false;
        }
      } else {
        const restored = (prev.lastLeads && prev.lastLeads.length) ? prev.lastLeads.slice() : DEFAULT_WA_LEADS.slice();
        nextEnabled = restored.length > 0;
        st.lessonAutoNotify[id] = { enabled: nextEnabled, leads: restored, lastLeads: restored.slice() };
        if (stu) {
          stu.autoLeads = restored.slice();
          stu.autoNotify = nextEnabled;
        }
      }
      markSwitchAnim("lesson:" + id, nextEnabled);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-lesson-lead-toggle") {
      if (!st.lessonAutoNotify || typeof st.lessonAutoNotify !== "object") st.lessonAutoNotify = {};
      if (!WA_LEAD_OPTIONS.some((o) => o.id === d.v)) return false;
      const stu = d.stuId ? (st.students || []).find((x) => x.id === d.stuId) : null;
      const prev = getLessonNotifyConfig(st, id, stu);
      const wasEnabled = prev.enabled;
      const nextLeads = prev.leads.slice();
      const idx = nextLeads.indexOf(d.v);
      if (idx >= 0) nextLeads.splice(idx, 1);
      else nextLeads.push(d.v);
      const normalized = normalizeLeadList(nextLeads);
      const nextEnabled = normalized.length > 0;
      const lastLeads = nextEnabled ? normalized.slice() : prev.lastLeads;
      st.lessonAutoNotify[id] = { enabled: nextEnabled, leads: normalized, lastLeads };
      if (stu) {
        stu.autoLeads = normalized.slice();
        stu.autoNotify = nextEnabled;
      }
      if (wasEnabled !== nextEnabled) markSwitchAnim("lesson:" + id, nextEnabled);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-student-autonotify") {
      const s = (st.students || []).find((x) => x.id === id);
      if (s) {
        s.autoNotify = !s.autoNotify;
        saveState();
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      }
      return true;
    }

    if (act === "tc-student-autochannel") {
      const s = (st.students || []).find((x) => x.id === id);
      const ch = String(d.ch || "");
      if (s && AUTO_CHANNELS.some((c) => c.id === ch)) {
        s.autoChannels = toggleArrayVal(normalizeChannelList(s.autoChannels), ch, true);
        saveState();
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      }
      return true;
    }

    if (act === "tc-student-remind") {
      const s = (st.students || []).find((x) => x.id === id);
      if (s) {
        s.lastRemindedAt = Date.now();
        saveState();
        const chs = normalizeChannelList(s.autoChannels);
        const primaryCh = chs[0] || "wa";
        const url = studentReminderUrl(st, s, primaryCh);
        if (typeof window !== "undefined" && typeof window.open === "function") {
          try { window.open(url, "_blank", "noopener"); } catch (e) { /* игнор */ }
        }
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
        if (typeof getCtx().notifySide === "function") {
          const chNames = chs.map((cid) => (AUTO_CHANNELS.find((c) => c.id === cid) || {}).name || cid).join(" · ");
          getCtx().notifySide(`Отправили напоминание (${chNames})`, `Написали ученику ${s.name} · ${s.lessonDay || "Воскресенье"} в ${s.lessonTime || "10:00"}`, { inbox: true });
        }
      }
      return true;
    }

    if (act === "tc-autobump-hour") {
      if (AUTO_BUMP_HOURS.includes(d.hour)) {
        st.autoBumpHour = d.hour;
        syncPublishedTutor(st);
        saveState();
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      }
      return true;
    }

    if (act === "tc-stats-period") {
      st.statsPeriod = d.v === "30d" ? "30d" : "7d";
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-payout-scope") {
      st.payoutScope = d.v === "month" ? "month" : "all";
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-payout-rate-toggle") {
      st.payoutRateOpen = !st.payoutRateOpen;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-goal") {
      st.monthlyGoal = Math.max(10000, Math.min(500000, Number(d.v) || 60000));
      st.goalCustomOpen = false;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-goal-custom-toggle") {
      st.goalCustomOpen = !st.goalCustomOpen;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-fee-details-toggle") {
      st.feeDetailsOpen = !st.feeDetailsOpen;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-history-details-toggle") {
      st.historyDetailsOpen = !st.historyDetailsOpen;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-preview-toggle") {
      st.profilePreview = !st.profilePreview;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-exam-toggle") {
      const sp = getEditingSearchProfile(st);
      if (d.v) sp.exams = toggleArrayVal(sp.exams, d.v, true);
      syncProfileMirror(st);
      syncPublishedTutor(st);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-format-toggle") {
      const sp = getEditingSearchProfile(st);
      if (d.v) sp.formats = toggleArrayVal(sp.formats, d.v, true);
      syncProfileMirror(st);
      syncPublishedTutor(st);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-skill-toggle") {
      const sp = getEditingSearchProfile(st);
      if (d.v) sp.skills = toggleArrayVal(sp.skills, d.v, false);
      syncProfileMirror(st);
      syncPublishedTutor(st);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-filter") {
      st.filter = ["pending", "accepted"].includes(d.v) ? d.v : "all";
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-req-tbl-filter") {
      if (d.clearQ === "1") st.reqTblQuery = "";
      st.filter = ["pending", "accepted"].includes(d.v) ? d.v : "all";
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-req-tbl-cols") {
      const c = Number(d.cols);
      st.reqTblCols = [3, 5, 7].includes(c) ? c : 5;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-st-tbl-filter") {
      if (d.clearQ === "1") st.stTblQuery = "";
      st.stTblFilter = ["auto", "off"].includes(d.v) ? d.v : "all";
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-st-tbl-cols") {
      const c = Number(d.cols);
      st.stTblCols = [3, 5, 7].includes(c) ? c : 5;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-leads-tbl-filter") {
      if (d.clearQ === "1") st.leadsTblQuery = "";
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-leads-tbl-cols") {
      const c = Number(d.cols);
      st.leadsTblCols = [3, 5, 7].includes(c) ? c : 5;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-guarantee-set" || act === "tc-trial-mode") {
      const enabled = act === "tc-guarantee-set"
        ? (d.v === "1" || d.v === "true")
        : d.v === "free";
      const sp = getEditingSearchProfile(st);
      sp.firstLessonGuarantee = enabled;
      sp.trialMode = enabled ? "free" : "none";
      sp.trialPrice = enabled ? 0 : null;
      sp.trialFree = enabled;
      syncProfileMirror(st);
      syncPublishedTutor(st);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-rate-step") {
      const which = d.which === "minFair" ? "minFair" : "price";
      const step = Number(d.step) || 0;
      const sp = getEditingSearchProfile(st);
      if (which === "price") {
        sp.price = clampStep(sp.price, step, 0, 99999);
        if (sp.minFair > sp.price) sp.minFair = Math.max(0, sp.price - 50);
      } else {
        sp.minFair = clampStep(sp.minFair, step, 0, sp.price);
      }
      syncProfileMirror(st);
      syncPublishedTutor(st);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-req-step") {
      const step = Number(d.step) || 0;
      const fallbackPrice = (st.profile && Number(st.profile.price) > 0) ? Number(st.profile.price) : 1200;
      updateReq(id, (req) => {
        const cur = Number(req.counterPrice) > 0
          ? Number(req.counterPrice)
          : (Number(req.offerPrice) > 0 ? Number(req.offerPrice) : fallbackPrice);
        req.counterPrice = clampStep(cur, step, 50, 99999);
      });
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-req-accept") {
      const updated = updateReq(id, (req) => {
        const finalPrice = Number(req.counterPrice || req.offerPrice) || st.profile.price;
        req.counterPrice = finalPrice;
        req.offerPrice = finalPrice;
        req.status = "accepted";
      });
      const who = findReq(id);
      const bkServerId = who && (who.serverId || who.mktId || (String(id).startsWith("bk-") ? id : null));
      const ctxStore = getCtx().store;
      if (bkServerId && ctxStore && ctxStore.backend && ctxStore.user && EGE.api && EGE.api.bookings) {
        EGE.api.bookings.accept(bkServerId, { counterPrice: who ? Number(who.offerPrice) : undefined }).then(() => {
          hydrateFromBackend({ force: true });
        }).catch((err) => {
          if (!isDevDemoMode()) {
            if (typeof getCtx().toast === "function") getCtx().toast((err && err.message) || "Не удалось подтвердить заявку");
            hydrateFromBackend({ force: true });
          }
        });
      }
      publishRtUpdate(
        "request.accepted",
        "Урок подтверждён",
        who ? `${who.studentName} · ${who.dayLabel} в ${who.hour}` : "Урок подтверждён",
        { requestId: id }
      );
      syncTutorCalendar(st);
      if (updated && typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().notifySide === "function") {
        getCtx().notifySide(
          "Урок подтверждён",
          who ? `${who.studentName} · ${who.dayLabel} в ${who.hour} за ${who.offerPrice.toLocaleString("ru-RU")} ₽/ч — уведомили ученика` : "Заявка переведена в подтверждённые",
          { inbox: false }
        );
      }
      return true;
    }

    if (act === "tc-req-counter") {
      const updated = updateReq(id, (req) => { req.status = "countered"; });
      if (updated && typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      const who = findReq(id);
      const bkServerId = who && (who.serverId || who.mktId || (String(id).startsWith("bk-") ? id : null));
      const ctxStore = getCtx().store;
      if (bkServerId && who && ctxStore && ctxStore.backend && ctxStore.user && EGE.api && EGE.api.bookings) {
        EGE.api.bookings.counter(bkServerId, Number(who.counterPrice)).then(() => {
          hydrateFromBackend({ force: true });
        }).catch((err) => {
          if (!isDevDemoMode()) {
            if (typeof getCtx().toast === "function") getCtx().toast((err && err.message) || "Не удалось отправить контр-ставку");
            hydrateFromBackend({ force: true });
          }
        });
      }
      if (typeof getCtx().notifySide === "function") {
        getCtx().notifySide(
          "Контр-ставка отправлена",
          who ? `Предложили ${who.counterPrice.toLocaleString("ru-RU")} ₽/ч — уведомили ученика` : "Новая ставка отправлена ученику",
          { inbox: true }
        );
      }
      return true;
    }

    if (act === "tc-req-decline") {
      const who = findReq(id);
      const bkServerId = who && (who.serverId || who.mktId || (String(id).startsWith("bk-") ? id : null));
      const ctxStore = getCtx().store;
      if (bkServerId && ctxStore && ctxStore.backend && ctxStore.user && EGE.api && EGE.api.bookings) {
        EGE.api.bookings.cancel(bkServerId).then(() => {
          hydrateFromBackend({ force: true });
        }).catch((err) => {
          if (!isDevDemoMode()) {
            if (typeof getCtx().toast === "function") getCtx().toast((err && err.message) || "Не удалось отменить заявку");
            hydrateFromBackend({ force: true });
          }
        });
      }
      updateReq(id, (req) => { req.status = "declined"; });
      publishRtUpdate("request.declined", "Заявка снята", `Слот освобождён (${id})`, { requestId: id });
      syncTutorCalendar(st);
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-req-restore") {
      updateReq(id, (req) => { req.status = "pending"; });
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-req-msg") {
      const who = findReq(id);
      if (typeof getCtx().notifySide === "function") {
        getCtx().notifySide("Чат с учеником", who ? `Открыт диалог с ${who.studentName} (${who.dayLabel}, ${who.hour})` : "Сообщение ученику подготовлено", { inbox: true });
      }
      return true;
    }

    if (act === "tc-pay-remind") {
      const who = findReq(id);
      if (!st.lessonPayments || typeof st.lessonPayments !== "object") st.lessonPayments = {};
      const prev = typeof getLessonPaymentState === "function" ? getLessonPaymentState(st, who || { id }) : { paid: false, paidAt: 0, remindedAt: 0, remindCount: 0 };
      if (prev.paid || (typeof payRemindRemainingMs === "function" && payRemindRemainingMs(prev) > 0)) {
        if (typeof ensureCountdownTimer === "function") ensureCountdownTimer();
        return true;
      }
      const now = Date.now();
      st.lessonPayments[id] = {
        paid: prev.paid,
        paidAt: prev.paidAt,
        remindedAt: now,
        remindCount: (prev.remindCount || 0) + 1
      };
      updateReq(id, (r) => {
        r.payRemindedAt = now;
        r.payRemindCount = (Number(r.payRemindCount) || 0) + 1;
      });
      saveState();
      if (typeof markPayRemindAnim === "function") markPayRemindAnim(id);
      if (typeof ensureCountdownTimer === "function") ensureCountdownTimer();
      const amount = Number(who && (who.counterPrice || who.offerPrice)) || st.profile.price || 1200;
      publishRtUpdate(
        "payment.reminder",
        "Уведомление об оплате",
        who ? `${who.studentName} · ${amount.toLocaleString("ru-RU")} ₽` : "Напоминание об оплате",
        { requestId: id, remindedAt: now }
      );
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().notifySide === "function") {
        getCtx().notifySide(
          "Уведомление об оплате отправлено",
          who ? `${who.studentName} получит напоминание оплатить ${amount.toLocaleString("ru-RU")} ₽ (${who.dayLabel} в ${who.hour})` : "Напоминание отправлено ученику",
          { inbox: true }
        );
      }
      return true;
    }

    if (act === "tc-sched-accept") {
      const updated = updateReq(id, (req) => {
        if (!req.schedulePlan) return;
        req.schedulePlan.status = "confirmed";
        req.schedulePlan.updatedAt = Date.now();
        req.dows = tcSortDows(req.schedulePlan.dows);
        req.hour = String(req.schedulePlan.hour || req.hour || "16:00");
        req.dayLabel = tcDaysShort(req.dows);
      });
      if (!updated) return false;
      const who = findReq(id);
      const sp = who && who.schedulePlan;
      st.schedAltId = "";
      const bkServerId = who && (who.serverId || who.mktId || (String(id).startsWith("bk-") ? id : null));
      const ctxStore = getCtx().store;
      if (bkServerId && sp && ctxStore && ctxStore.backend && ctxStore.user && EGE.api && EGE.api.bookings) {
        EGE.api.bookings.updateSchedule(bkServerId, sp).catch(() => {});
      }
      syncTutorCalendar(st);
      saveState();
      publishRtUpdate(
        "schedule.confirmed",
        "График подтверждён",
        sp ? `${who.studentName} · ${tcDaysShort(sp.dows)} в ${sp.hour}` : "График подтверждён",
        { requestId: id, schedulePlan: sp }
      );
      if (typeof getCtx().notifySide === "function") {
        getCtx().notifySide("График подтверждён", sp ? `${tcDaysShort(sp.dows)} · ${sp.hour} — уведомили ученика` : "Расписание закреплено", { inbox: false });
      }
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-sched-alt-open") {
      if (st.schedAltId === id) {
        st.schedAltId = "";
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
        return true;
      }
      st.schedAltId = id;
      const who = findReq(id);
      const drafts = st.schedAltDrafts || (st.schedAltDrafts = {});
      drafts[id] = {
        dows: getReqCurrentDows(who),
        hour: getReqCurrentHour(who)
      };
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-sched-save") {
      const whoBefore = findReq(id);
      if (!whoBefore) return false;
      const dr = ensureReqScheduleDraft(st, whoBefore);
      const dows = tcSortDows(dr && dr.dows);
      if (dows.length < 1) {
        if (typeof getCtx().toast === "function") getCtx().toast("Выберите хотя бы 1 день");
        return true;
      }
      const hour = String((dr && dr.hour) || getReqCurrentHour(whoBefore));
      const td = typeof getTDATA === "function" ? getTDATA() : null;
      const weekDays = td && typeof td.buildWeekDays === "function" ? td.buildWeekDays(0) : [];
      const wkDay = dows.length === 1 ? weekDays.find((wd) => Number(wd.dow) === dows[0]) : null;
      const nextDayLabel = wkDay && wkDay.shortLabel ? wkDay.shortLabel : tcDaysShort(dows);
      const updated = updateReq(id, (req) => {
        req.dow = String(dows[0]);
        req.dows = dows;
        req.hour = hour;
        req.dayLabel = nextDayLabel;
        const prevWeekly = !req.schedulePlan || req.schedulePlan.weekly !== false;
        req.schedulePlan = Object.assign({}, req.schedulePlan || {}, {
          dows,
          hour,
          weekly: prevWeekly,
          status: "confirmed",
          updatedAt: Date.now()
        });
        delete req.schedulePlan.altDows;
        delete req.schedulePlan.altHour;
      });
      if (!updated) return false;
      const who = findReq(id);
      if (who && Array.isArray(st.students)) {
        const dowObj = DAY_LIST.find((x) => x.dow === String(dows[0]));
        const fullDay = dows.length === 1 && dowObj ? dowObj.full : tcDaysShort(dows);
        const reqName = String(who.studentName || "").trim().toLowerCase();
        st.students.forEach((stu) => {
          if ((who.studentId && String(stu.id) === String(who.studentId)) ||
              (reqName && String(stu.name || "").trim().toLowerCase() === reqName)) {
            stu.lessonDay = fullDay;
            stu.lessonTime = hour;
          }
        });
      }
      const bkServerId = who && (who.serverId || who.mktId || (String(id).startsWith("bk-") ? id : null));
      const ctxStore = getCtx().store;
      if (bkServerId && who && who.schedulePlan && ctxStore && ctxStore.backend && ctxStore.user && EGE.api && EGE.api.bookings) {
        EGE.api.bookings.updateSchedule(bkServerId, who.schedulePlan).catch(() => {});
      }
      st.schedAltId = "";
      saveState();
      syncTutorCalendar(st);
      publishRtUpdate(
        "schedule.updated",
        "Расписание обновлено",
        who ? `${who.studentName} · ${nextDayLabel} в ${hour}` : "Расписание обновлено",
        { requestId: id }
      );
      if (typeof getCtx().notifySide === "function") {
        getCtx().notifySide(
          "Расписание обновлено",
          who ? `${who.studentName}: ${nextDayLabel} · ${hour}` : `${nextDayLabel} · ${hour}`,
          { inbox: false }
        );
      }
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-sched-alt-cancel") {
      st.schedAltId = "";
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-sched-alt-day") {
      const drafts = st.schedAltDrafts || (st.schedAltDrafts = {});
      if (!drafts[id]) drafts[id] = { dows: [2, 5], hour: "18:00" };
      const dow = Number(d.dow);
      if (!Number.isInteger(dow) || dow < 0 || dow > 6) return false;
      const cur = Array.isArray(drafts[id].dows) ? drafts[id].dows.slice() : [];
      const idx = cur.indexOf(dow);
      if (idx >= 0) cur.splice(idx, 1);
      else cur.push(dow);
      drafts[id].dows = tcSortDows(cur);
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-sched-alt-hour") {
      const drafts = st.schedAltDrafts || (st.schedAltDrafts = {});
      if (!drafts[id]) drafts[id] = { dows: [2, 5], hour: "18:00" };
      if (d.hour) drafts[id].hour = String(d.hour);
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-sched-alt-send") {
      const drafts = st.schedAltDrafts || {};
      const dr = drafts[id];
      const dows = tcSortDows(dr && dr.dows);
      if (dows.length < 1) {
        if (typeof getCtx().toast === "function") getCtx().toast("Выберите хотя бы 1 день для предложения ученику");
        return true;
      }
      const hour = String((dr && dr.hour) || "18:00");
      const updated = updateReq(id, (req) => {
        if (!req.schedulePlan) req.schedulePlan = { dows: [3, 4], hour: req.hour || "16:00", weekly: true };
        req.schedulePlan.status = "tutor_proposed";
        req.schedulePlan.altDows = dows;
        req.schedulePlan.altHour = hour;
        req.schedulePlan.altBotText = tcBotPhrase(dows, hour, req.schedulePlan.weekly !== false);
        req.schedulePlan.updatedAt = Date.now();
      });
      if (!updated) return false;
      const who = findReq(id);
      const bkServerId = who && (who.serverId || who.mktId || (String(id).startsWith("bk-") ? id : null));
      const ctxStore = getCtx().store;
      if (bkServerId && who && who.schedulePlan && ctxStore && ctxStore.backend && ctxStore.user && EGE.api && EGE.api.bookings) {
        EGE.api.bookings.updateSchedule(bkServerId, who.schedulePlan).catch(() => {});
      }
      st.schedAltId = "";
      saveState();
      publishRtUpdate(
        "schedule.counter",
        "Предложены другие даты",
        `Преподаватель предложил: ${tcDaysShort(dows)} · ${hour}`,
        { requestId: id, altDows: dows, altHour: hour }
      );
      if (typeof getCtx().notifySide === "function") {
        getCtx().notifySide("Другие даты отправлены ученику", `${tcDaysShort(dows)} · ${hour}`, { inbox: true });
      }
      if (EGE.fx && typeof EGE.fx.playBidSentFx === "function") {
        EGE.fx.playBidSentFx({
          title: "Даты предложены",
          subtitle: `${tcDaysShort(dows)} · ${hour}`
        });
      }
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-day") {
      st.activeDow = DAY_LIST.some((x) => x.dow === d.dow) ? d.dow : "6";
      if (d.inspect === "1") {
        st.calInspectorOpen = true;
        st.calSelectedEvent = "";
      }
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-cal-week") {
      const w = Number(d.w);
      st.calWeek = Number.isFinite(w) ? Math.max(-12, Math.min(12, Math.trunc(w))) : 0;
      if (d.today === "1") {
        st.activeDow = String(new Date().getDay());
      }
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-cal-week-step") {
      const delta = Number(d.delta) < 0 ? -1 : 1;
      const cur = Number.isFinite(Number(st.calWeek)) ? Math.trunc(Number(st.calWeek)) : 0;
      st.calWeek = Math.max(-12, Math.min(12, cur + delta));
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-cal-open-add") {
      openCalAddDraft({
        dow: d.dow,
        dayIso: d.iso || "",
        colIdx: d.colIdx != null ? Number(d.colIdx) : -1,
        hour: d.hour || "14:00",
        endHour: d.endHour || "",
        type: d.type || "lesson"
      });
      return true;
    }

    if (act === "tc-cal-close-add") {
      if (st.calAddDraft && st.calAddDraft.editKey && st.calSelectedEvent === st.calAddDraft.editKey) {
        st.calSelectedEvent = "";
      }
      st.calAddOpen = false;
      st.calAddDraft = null;
      if (EGE.views && EGE.views.tutorSchedule && typeof EGE.views.tutorSchedule.resetGcalPopPos === "function") {
        EGE.views.tutorSchedule.resetGcalPopPos();
      }
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-cal-add-type") {
      const nextType = ["lesson", "event", "task"].includes(d.type) ? d.type : "lesson";
      if (!st.calAddDraft || typeof st.calAddDraft !== "object") st.calAddDraft = {};
      st.calAddDraft.type = nextType;
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-cal-add-repeat") {
      if (!st.calAddDraft || typeof st.calAddDraft !== "object") st.calAddDraft = {};
      st.calAddDraft.weekly = !st.calAddDraft.weekly;
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-cal-add-color") {
      const clr = ["blue", "amber", "green", "purple", "rose"].includes(d.color) ? d.color : "blue";
      if (!st.calAddDraft || typeof st.calAddDraft !== "object") st.calAddDraft = {};
      st.calAddDraft.color = clr;
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-cal-add-student-pick") {
      if (!st.calAddDraft || typeof st.calAddDraft !== "object") st.calAddDraft = {};
      st.calAddDraft.title = String(d.name || "").trim();
      st.calAddDraft.studentPickerOpen = false;
      st.calAddDraft.studentPickerQ = "";
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-cal-add-student-more") {
      if (!st.calAddDraft || typeof st.calAddDraft !== "object") st.calAddDraft = {};
      st.calAddDraft.studentPickerOpen = !st.calAddDraft.studentPickerOpen;
      if (!st.calAddDraft.studentPickerOpen) st.calAddDraft.studentPickerQ = "";
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-add-price-step") {
      const delta = Number(d.delta) || 0;
      const inp = typeof document !== "undefined" && typeof document.getElementById === "function"
        ? document.getElementById("tc-add-price")
        : null;
      const cur = inp ? (Number(inp.value) || 0) : (Number(st.profile && st.profile.price) || 1200);
      const next = Math.max(500, Math.min(15000, Math.round(cur + delta)));
      if (inp) inp.value = String(next);
      if (st.calAddDraft && typeof st.calAddDraft === "object") st.calAddDraft.offerPrice = next;
      if (typeof document !== "undefined" && typeof document.getElementById === "function") {
        const noteEl = document.getElementById("tc-add-fee-note");
        if (noteEl) {
          const fee1 = Math.round(next * 0.01);
          const net98 = Math.max(0, next - fee1 - fee1);
          noteEl.innerHTML = `На руки 98%: <b class="num" style="color:var(--confirm)">${net98.toLocaleString("ru-RU")} ₽</b> · сбор 1% + 1% СБП (${(fee1 + fee1).toLocaleString("ru-RU")} ₽)`;
        }
      }
      return true;
    }

    if (act === "tc-cal-add-telemost") {
      if (!st.calAddDraft || typeof st.calAddDraft !== "object") st.calAddDraft = {};
      const savedTm = String(st.savedTelemostUrl || "").trim();
      if (savedTm) {
        st.calAddDraft.videoUrl = savedTm;
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      }
      return true;
    }

    if (act === "tc-cal-add-loc-pick") {
      if (!st.calAddDraft || typeof st.calAddDraft !== "object") st.calAddDraft = {};
      st.calAddDraft.location = String(d.val || "").trim();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-cal-ev-toggle") {
      const evId = String(d.id || "");
      const list = Array.isArray(st.calEvents) ? st.calEvents : [];
      const item = list.find((ev) => ev && String(ev.id) === evId);
      if (item) {
        item.done = !item.done;
        saveState();
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      }
      return true;
    }

    if (act === "tc-cal-ev-del") {
      const evId = String(d.id || "");
      st.calEvents = (Array.isArray(st.calEvents) ? st.calEvents : []).filter((ev) => ev && String(ev.id) !== evId);
      if (st.calSelectedEvent === "ev:" + evId) {
        st.calSelectedEvent = "";
        st.calInspectorOpen = false;
      }
      if (st.calAddDraft && st.calAddDraft.editKey === "ev:" + evId) {
        st.calAddOpen = false;
        st.calAddDraft = null;
        if (EGE.views && EGE.views.tutorSchedule && typeof EGE.views.tutorSchedule.resetGcalPopPos === "function") {
          EGE.views.tutorSchedule.resetGcalPopPos();
        }
      }
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().toast === "function") getCtx().toast("Событие удалено");
      return true;
    }

    if (act === "tc-cal-req-del") {
      const reqId = String(d.id || "");
      const req = findReq(reqId);
      if (req && (req.manualStudent || String(req.id || "").startsWith("tc-man-"))) {
        st.requests = (Array.isArray(st.requests) ? st.requests : []).filter((r) => r && String(r.id) !== reqId);
      } else if (req) {
        updateReq(reqId, (rec) => { rec.status = "cancelled"; });
      }
      if (st.calSelectedEvent === "req:" + reqId) {
        st.calSelectedEvent = "";
        st.calInspectorOpen = false;
      }
      if (st.calAddDraft && st.calAddDraft.editKey === "req:" + reqId) {
        st.calAddOpen = false;
        st.calAddDraft = null;
        if (EGE.views && EGE.views.tutorSchedule && typeof EGE.views.tutorSchedule.resetGcalPopPos === "function") {
          EGE.views.tutorSchedule.resetGcalPopPos();
        }
      }
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().toast === "function") getCtx().toast("Занятие удалено");
      return true;
    }

    if (act === "tc-cal-jump-iso") {
      const m = String(d.iso || "").trim().match(/^(\d{4})-(\d{2})-(\d{2})$/);
      if (m) {
        const target = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), 12, 0, 0, 0);
        const tutorTz = String((st.account && st.account.timezone) || (st.profile && st.profile.timezone) || "UTC+3").trim() || "UTC+3";
        const todayIso = (EGE.gcal && typeof EGE.gcal.todayIsoInTz === "function") ? EGE.gcal.todayIsoInTz(tutorTz) : "";
        const tm = todayIso.match(/^(\d{4})-(\d{2})-(\d{2})$/);
        const now = tm ? new Date(Number(tm[1]), Number(tm[2]) - 1, Number(tm[3]), 12, 0, 0, 0) : new Date();
        now.setHours(12, 0, 0, 0);
        const monDelta = (dt) => (dt.getDay() === 0 ? -6 : 1 - dt.getDay());
        const targetMon = new Date(target.getTime() + monDelta(target) * 86400000);
        const curMon = new Date(now.getTime() + monDelta(now) * 86400000);
        const diffWeeks = Math.round((targetMon.getTime() - curMon.getTime()) / (7 * 86400000));
        st.calWeek = Math.max(-12, Math.min(12, diffWeeks));
        st.activeDow = String(target.getDay());
        st.calSelectedEvent = "";
        saveState();
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      }
      return true;
    }

    if (act === "tc-gcal-select") {
      if (d.dow && DAY_LIST.some((x) => x.dow === d.dow)) st.activeDow = d.dow;
      const evKey = String(d.evKey || "");
      if (evKey.startsWith("req:")) {
        const req = findReq(evKey.slice(4));
        if (req) {
          st.calSelectedEvent = evKey;
          st.calInspectorOpen = false;
          const sp = req.schedulePlan;
          const sHour = (sp && sp.hour) || req.hour || "14:00";
          const startMin = d.startMin != null && Number.isFinite(Number(d.startMin))
            ? Number(d.startMin)
            : parseTimeToMinutes(sHour, 14 * 60);
          const endMin = d.endMin != null && Number.isFinite(Number(d.endMin))
            ? Number(d.endMin)
            : (req.endHour
                ? parseTimeToMinutes(req.endHour, startMin + 60) + (req.endNextDay ? 1440 : 0)
                : startMin + Math.max(15, Number(req.durationMin) || 60));
          openCalAddDraft({
            editKey: evKey,
            type: "lesson",
            dow: d.dow || req.dow || st.activeDow,
            dayIso: d.evIso || req.dayIso || "",
            startMin,
            endMin,
            title: req.studentName || "",
            videoUrl: req.telemostUrl || "",
            location: req.format || "",
            note: req.note || "",
            weekly: Boolean(sp ? sp.weekly !== false : !req.dayIso),
            color: req.color || "blue",
            offerPrice: Number(req.counterPrice || req.offerPrice || (st.profile && st.profile.price) || 1200)
          });
          saveState();
          return true;
        }
      }
      if (evKey.startsWith("ev:")) {
        const ev = (Array.isArray(st.calEvents) ? st.calEvents : []).find((x) => x && ("ev:" + x.id) === evKey);
        if (ev) {
          st.calSelectedEvent = evKey;
          st.calInspectorOpen = false;
          const startMin = d.startMin != null && Number.isFinite(Number(d.startMin))
            ? Number(d.startMin)
            : parseTimeToMinutes(ev.startTime || "14:00", 14 * 60);
          const endMin = d.endMin != null && Number.isFinite(Number(d.endMin))
            ? Number(d.endMin)
            : parseTimeToMinutes(ev.endTime || "15:00", startMin + 60) + (ev.endNextDay ? 1440 : 0);
          openCalAddDraft({
            editKey: evKey,
            type: ev.eventType === "task" ? "task" : "event",
            dow: d.dow || ev.dow || st.activeDow,
            dayIso: d.evIso || ev.dayIso || "",
            startMin,
            endMin,
            title: ev.title || "",
            videoUrl: ev.videoUrl || "",
            location: ev.location || "",
            note: ev.note || "",
            weekly: Boolean(ev.weekly),
            color: ev.color || "blue"
          });
          saveState();
          return true;
        }
      }
      if (evKey.startsWith("uni:")) {
        st.calSelectedEvent = evKey;
        st.calInspectorOpen = false;
        const startMin = d.startMin != null && Number.isFinite(Number(d.startMin))
          ? Number(d.startMin)
          : 14 * 60;
        const endMin = d.endMin != null && Number.isFinite(Number(d.endMin))
          ? Number(d.endMin)
          : startMin + 90;
        const cancelKey = `${evKey.slice(4)}::${d.evIso || ""}`;
        const isCancelled = Boolean(st.uniCancelledMap && st.uniCancelledMap[cancelKey]);
        openCalAddDraft({
          editKey: evKey,
          type: "event",
          dow: d.dow || st.activeDow,
          dayIso: d.evIso || "",
          startMin,
          endMin,
          title: d.evTitle || "Пара",
          location: d.evLoc || "",
          note: d.evNote || "",
          weekly: true,
          color: "amber",
          uniSlotKey: d.slotKey || "",
          uniCancelKey: cancelKey,
          uniCancelled: isCancelled
        });
        saveState();
        return true;
      }
      if (st.calInspectorOpen && evKey && st.calSelectedEvent === evKey) {
        st.calInspectorOpen = false;
        st.calSelectedEvent = "";
      } else {
        st.calSelectedEvent = evKey;
        st.calInspectorOpen = true;
      }
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-gcal-inspector-close") {
      st.calInspectorOpen = false;
      st.calSelectedEvent = "";
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-gcal-aside-toggle") {
      st.calAsideCollapsed = !st.calAsideCollapsed;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-gcal-view") {
      st.calDesktopMode = d.v === "list" ? "list" : "week";
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-gcal-filter") {
      const src = String(d.src || "");
      if (src === "uni" || src === "students" || src === "custom" || src === "gcal") {
        const cur = Object.assign({ uni: true, students: true, custom: true, gcal: true }, st.calSources || {});
        cur[src] = !cur[src];
        st.calSources = cur;
        saveState();
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      }
      return true;
    }

    if (act === "tc-copy-day") {
      const activeDayObj = DAY_LIST.find((x) => x.dow === st.activeDow) || DAY_LIST[5];
      const lessons = syncedRequests().filter((r) => r.status === "accepted" && String(r.dow || dayDowFromLabel(r.dayLabel)) === activeDayObj.dow);
      const summary = lessons.length
        ? lessons.map((r) => `${r.hour} — ${r.studentName} (${r.offerPrice} ₽/ч)`).join("\n")
        : "На выбранный день уроки ещё не назначены.";
      copyStr(`${activeDayObj.full}:\n${summary}`);
      return true;
    }

    if (act === "tc-slot-toggle") {
      const hour = String(d.hour || "").trim();
      if (!hour) return true;
      const dow = st.activeDow || "6";
      const p = getEditingSearchProfile(st);
      p.slots = normalizeSlotsMap(p.slots);
      const list = Array.isArray(p.slots[dow]) ? p.slots[dow].slice() : [];
      const idx = list.indexOf(hour);
      if (idx >= 0) list.splice(idx, 1);
      else list.push(hour);
      list.sort();
      p.slots[dow] = list;
      commitProfileSlots(st, p, `${dow}: ${hour}`);
      return true;
    }

    if (act === "tc-slot-bulk") {
      const mode = String(d.mode || "").trim();
      if (!mode) return true;
      const dow = st.activeDow || "6";
      const p = getEditingSearchProfile(st);
      p.slots = normalizeSlotsMap(p.slots);
      const hours = Array.isArray(HOURS_24) && HOURS_24.length ? HOURS_24 : Array.from({ length: 24 }, (_, h) => `${String(h).padStart(2, "0")}:00`);
      const curList = Array.isArray(p.slots[dow]) ? p.slots[dow].slice() : [];
      const toggleRange = (rangeHrs) => {
        const allOn = rangeHrs.every((h) => curList.includes(h));
        const set = new Set(curList);
        rangeHrs.forEach((h) => {
          if (allOn) set.delete(h);
          else set.add(h);
        });
        return Array.from(set).sort();
      };
      let toastMsg = "";
      if (mode === "day-all") {
        p.slots[dow] = curList.length >= hours.length ? [] : hours.slice();
      } else if (mode === "day-morning") {
        p.slots[dow] = toggleRange(["08:00", "09:00", "10:00", "11:00", "12:00"]);
      } else if (mode === "day-afternoon") {
        p.slots[dow] = toggleRange(["13:00", "14:00", "15:00", "16:00", "17:00"]);
      } else if (mode === "day-evening") {
        p.slots[dow] = toggleRange(["18:00", "19:00", "20:00", "21:00", "22:00"]);
      } else if (mode === "day-clear") {
        p.slots[dow] = [];
      } else if (mode === "copy-all") {
        DAY_LIST.forEach((dayObj) => { p.slots[dayObj.dow] = curList.slice(); });
        toastMsg = "Слоты скопированы на все 7 дней";
      } else if (mode === "copy-weekdays") {
        ["1", "2", "3", "4", "5"].forEach((wdDow) => { p.slots[wdDow] = curList.slice(); });
        toastMsg = "Слоты скопированы на будни (Пн–Пт)";
      } else if (mode === "week-all") {
        const allOpen = countSlots(p.slots) >= hours.length * DAY_LIST.length;
        DAY_LIST.forEach((dayObj) => { p.slots[dayObj.dow] = allOpen ? [] : hours.slice(); });
        toastMsg = allOpen ? "Все окна очищены" : "Открыты все окна на неделю (168 ч)";
      } else if (mode === "week-clear") {
        DAY_LIST.forEach((dayObj) => { p.slots[dayObj.dow] = []; });
        toastMsg = "Все окна очищены";
      } else {
        return true;
      }
      commitProfileSlots(st, p, `bulk:${mode}`, toastMsg);
      return true;
    }

    if (act === "tc-rt-reconnect") {
      if (EGE.realtime) {
        if (typeof EGE.realtime.clearUnread === "function") EGE.realtime.clearUnread();
        if (typeof EGE.realtime.connect === "function") {
          EGE.realtime.connect({ channel: "tutor", tutorSlug: getTutorSlug(st) });
        }
      }
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-cal-sync") {
      syncTutorCalendar(st);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-cal-copy-ics") {
      const cs = st.calendarSync || {};
      const url = d.url || cs.icsUrl || (`/api/calendar/${encodeURIComponent(getTutorSlug(st))}.ics`);
      copyStr(url);
      return true;
    }

    if (act === "tc-cal-import-modal") {
      st.calImportOpen = !st.calImportOpen;
      if (st.calImportOpen) {
        st.waPanelOpen = false;
        st.calAddOpen = false;
        st.calAddDraft = null;
      }
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-cal-import-close") {
      st.calImportOpen = false;
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-cal-import-clear") {
      st.calImportUrl = "";
      st.calImportDraft = "";
      st.calendarSync = Object.assign({}, st.calendarSync || {}, {
        gcalConnected: false,
        busySlots: [],
        conflicts: [],
        lastSyncAt: 0
      });
      if (EGE.realtime && typeof EGE.realtime.getState === "function") {
        const rtCal = EGE.realtime.getState().calendar;
        if (rtCal) {
          rtCal.busySlots = [];
          rtCal.conflicts = [];
        }
      }
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().toast === "function") getCtx().toast("Синхронизация отключена");
      return true;
    }

    if (act === "tc-cal-import-sample") {
      if (EGE.realtime && typeof EGE.realtime.importIcs === "function") {
        const resProm = EGE.realtime.importIcs({
          tutorSlug: getTutorSlug(st),
          tutorName: st.profile.name,
          city: st.profile.city,
          timezone: st.profile.timezone,
          icsText: SAMPLE_GCAL_ICS,
          openSlots: mergeAllProfileSlots(st)
        });
        const rtCal = typeof EGE.realtime.getState === "function" ? EGE.realtime.getState().calendar : null;
        if (rtCal) {
          st.calendarSync = Object.assign({}, st.calendarSync || {}, {
            gcalConnected: true,
            tz: st.profile.timezone || (st.account && st.account.timezone) || "UTC+9",
            icsUrl: rtCal.icsUrl,
            googleSubscribeUrl: rtCal.googleSubscribeUrl,
            googleTemplateUrl: rtCal.googleTemplateUrl,
            busySlots: Array.isArray(rtCal.busySlots) ? rtCal.busySlots : [],
            conflicts: Array.isArray(rtCal.conflicts) ? rtCal.conflicts : [],
            lastSyncAt: Date.now()
          });
        }
        saveState();
        if (resProm && typeof resProm.then === "function") {
          resProm.then((res) => {
            if (res && res.ok) {
              st.calendarSync = Object.assign({}, st.calendarSync || {}, {
                gcalConnected: true,
                busySlots: Array.isArray(res.busySlots) ? res.busySlots : st.calendarSync.busySlots,
                conflicts: Array.isArray(res.conflicts) ? res.conflicts : st.calendarSync.conflicts,
                lastSyncAt: Date.now()
              });
              saveState();
              if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
            }
          }).catch(() => {});
        }
      }
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-subj-toggle") {
      st.subjMenuOpen = !st.subjMenuOpen;
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-subj-pick") {
      const pickedId = String(d.v || "bio");
      const sp = getEditingSearchProfile(st);
      const curList = Array.isArray(sp.subjects) && sp.subjects.length ? sp.subjects : [sp.subject || "bio"];
      if (curList.includes(pickedId) && curList.length <= 1) {
        if (typeof getCtx().toast === "function") getCtx().toast("Должен остаться хотя бы один предмет");
        return true;
      }
      sp.subjects = toggleArrayVal(curList, pickedId, true);
      sp.subject = sp.subjects[0] || "bio";
      syncProfileMirror(st);
      syncPublishedTutor(st);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-badge-preset") {
      const txt = String(d.v || "").trim().slice(0, 36);
      const sp = getEditingSearchProfile(st);
      if (txt) {
        const arr = Array.isArray(sp.customBadges) ? sp.customBadges.slice(0, 2) : ["", ""];
        while (arr.length < 2) arr.push("");
        if (!arr.includes(txt)) {
          const emptyIdx = arr.findIndex((x) => !String(x || "").trim());
          arr[emptyIdx >= 0 ? emptyIdx : 1] = txt;
          sp.customBadges = arr;
          syncProfileMirror(st);
          syncPublishedTutor(st);
          saveState();
          if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
        }
      }
      return true;
    }

    if (act === "tc-badge-clear") {
      const sp = getEditingSearchProfile(st);
      sp.customBadges = ["", ""];
      syncProfileMirror(st);
      syncPublishedTutor(st);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-leads-mine") {
      st.leadsMineOnly = !st.leadsMineOnly;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-leads-mode") {
      st.leadsMineOnly = d.v === "mine";
      st.leadsSubj = "all";
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-leads-subj") {
      st.leadsSubj = String(d.v || "all");
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-chart-style") {
      st.chartStyle = ["sticks", "lollipop", "capsule", "combo", "classic"].includes(d.v) ? d.v : "sticks";
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-lead-step") {
      const step = Number(d.step) || 0;
      const TDATA = getTDATA();
      const leadsAll = TDATA && typeof TDATA.getStudentLeads === "function" ? TDATA.getStudentLeads() : [];
      const lead = leadsAll.find((x) => x.id === id);
      const budget = Number(lead && lead.targetPrice) || st.profile.price;
      const cur = Number((st.leadCounterPrices && st.leadCounterPrices[id]) || (lead && lead.counterPrice) || budget) || budget;
      if (!st.leadCounterPrices || typeof st.leadCounterPrices !== "object") st.leadCounterPrices = {};
      st.leadCounterPrices[id] = clampStep(cur, step, 0, 99999);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-lead-offer") {
      const TDATA = getTDATA();
      const leadsAll = TDATA && typeof TDATA.getStudentLeads === "function" ? TDATA.getStudentLeads() : [];
      const lead = leadsAll.find((x) => x.id === id);
      const budget = Number(lead && lead.targetPrice) || st.profile.price;
      const rawRate = (st.leadCounterPrices && st.leadCounterPrices[id] != null) ? st.leadCounterPrices[id] : ((lead && lead.counterPrice != null) ? lead.counterPrice : budget);
      const counterRate = Math.max(0, Math.min(99999, Math.round(Number(rawRate) || 0)));
      if (!st.leadCounterPrices || typeof st.leadCounterPrices !== "object") st.leadCounterPrices = {};
      st.leadCounterPrices[id] = counterRate;
      const hit = TDATA && typeof TDATA.markStudentLeadResponded === "function" ? TDATA.markStudentLeadResponded(id) : null;
      if (hit) {
        hit.counterPrice = counterRate;
        hit.responded = true;
      }
      if (lead) {
        lead.counterPrice = counterRate;
        lead.responded = true;
      }
      saveState();
      publishRtUpdate(
        "lead.offer.sent",
        "Отклик на заявку ученика",
        `${(hit && hit.studentName) || (lead && lead.studentName) || "Ученик"} · ${counterRate.toLocaleString("ru-RU")} ₽/ч`,
        { leadId: id, counterPrice: counterRate }
      );
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (EGE.fx && typeof EGE.fx.playBidSentFx === "function") {
        EGE.fx.playBidSentFx({
          title: "Отклик отправлен",
          subtitle: `${counterRate.toLocaleString("ru-RU")} ₽/ч · ${(hit && hit.studentName) || (lead && lead.studentName) || "ученику"}`
        });
      }
      if (typeof getCtx().notifySide === "function") {
        getCtx().notifySide("Отклик отправлен ученику", hit ? `${hit.studentName} получил(а) ваше предложение по ставке ${counterRate.toLocaleString("ru-RU")} ₽/ч` : `Предложена ставка ${counterRate.toLocaleString("ru-RU")} ₽/ч`, { inbox: true });
      }
      return true;
    }

    if (act === "tc-stu-view") {
      st.studentsSubView = d.v === "list" ? "list" : "calendar";
      st.confirmDropStudentKey = null;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-stu-scope") {
      st.studentsScope = d.v === "past" ? "past" : "current";
      st.expandedStudentId = "";
      st.confirmDropStudentKey = null;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-stu-detail") {
      st.expandedStudentId = st.expandedStudentId === id ? "" : id;
      st.confirmDropStudentKey = null;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-stu-restore") {
      const targetName = String(d.name || "").trim();
      const normName = targetName.toLowerCase();
      if (!Array.isArray(st.students)) st.students = [];
      let hit = st.students.find((s) => s && ((id && s.id === id) || (normName && String(s.name || "").trim().toLowerCase() === normName)));
      if (!hit) {
        hit = { id: id || ("st-" + Date.now()), name: targetName || "Ученик", exam: "Подготовка", lessonsDone: 0, hw: "", lessonDay: "По расписанию", lessonTime: "", whatsapp: "", telegram: "", autoNotify: false, autoChannels: ["wa", "tg"] };
        st.students.push(hit);
      }
      hit.status = "active";
      hit.manualStatus = "active";
      hit.endedLabel = "";
      st.expandedStudentId = "";
      st.confirmDropStudentKey = null;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().toast === "function") getCtx().toast(targetName ? `${targetName} возвращён(а) в текущие` : "Ученик возвращён в текущие");
      return true;
    }

    if (act === "tc-uni-venue-toggle") {
      st.editingUniTimeId = "";
      st.uniTimeDraft = null;
      if (st.editingUniVenueId === id) {
        st.editingUniVenueId = "";
        st.uniVenueDraft = null;
      } else {
        st.editingUniVenueId = id;
        st.uniVenueDraft = {
          building: String(d.building || "КФЕН").trim() || "КФЕН",
          room: String(d.room || "").trim()
        };
      }
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-uni-venue-bldg") {
      const bldg = String(d.bldg || "КФЕН").trim() || "КФЕН";
      const curRoom = String((st.uniVenueDraft && st.uniVenueDraft.room) || "").trim();
      const nextRoom = (bldg === "Онлайн" && curRoom && !/^https?:\/\//i.test(curRoom)) ? "" : curRoom;
      st.uniVenueDraft = Object.assign({ building: "КФЕН", room: "" }, st.uniVenueDraft || {}, { building: bldg, room: nextRoom });
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-uni-venue-cancel") {
      st.editingUniVenueId = "";
      st.uniVenueDraft = null;
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-uni-time-toggle") {
      st.editingUniVenueId = "";
      st.uniVenueDraft = null;
      if (st.editingUniTimeId === id) {
        st.editingUniTimeId = "";
        st.uniTimeDraft = null;
      } else {
        st.editingUniTimeId = id;
        st.uniTimeDraft = {
          startTime: String(d.start || "14:00").trim() || "14:00",
          endTime: String(d.end || "15:30").trim() || "15:30"
        };
      }
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-uni-time-preset") {
      st.uniTimeDraft = {
        startTime: String(d.start || "").trim(),
        endTime: String(d.end || "").trim()
      };
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-uni-time-cancel") {
      st.editingUniTimeId = "";
      st.uniTimeDraft = null;
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-uni-lesson-cancel") {
      const key = String(d.key || "").trim();
      if (key) {
        if (!st.uniCancelledMap || typeof st.uniCancelledMap !== "object") st.uniCancelledMap = {};
        st.uniCancelledMap[key] = true;
      }
      st.editingUniTimeId = "";
      st.uniTimeDraft = null;
      if (st.calAddDraft && String(st.calAddDraft.editKey || "").startsWith("uni:")) {
        st.calAddOpen = false;
        st.calAddDraft = null;
        st.calSelectedEvent = "";
        if (EGE.views && EGE.views.tutorSchedule && typeof EGE.views.tutorSchedule.resetGcalPopPos === "function") {
          EGE.views.tutorSchedule.resetGcalPopPos();
        }
      }
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().toast === "function") getCtx().toast("Пара отменена");
      return true;
    }

    if (act === "tc-uni-lesson-restore") {
      const key = String(d.key || "").trim();
      if (key && st.uniCancelledMap && typeof st.uniCancelledMap === "object") {
        delete st.uniCancelledMap[key];
      }
      st.editingUniTimeId = "";
      st.uniTimeDraft = null;
      if (st.calAddDraft && String(st.calAddDraft.editKey || "").startsWith("uni:")) {
        st.calAddOpen = false;
        st.calAddDraft = null;
        st.calSelectedEvent = "";
        if (EGE.views && EGE.views.tutorSchedule && typeof EGE.views.tutorSchedule.resetGcalPopPos === "function") {
          EGE.views.tutorSchedule.resetGcalPopPos();
        }
      }
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().toast === "function") getCtx().toast("Пара восстановлена ✓");
      return true;
    }

    if (act === "tc-comm-mode") {
      const validModes = ["support", "all", "students", "groups", "fav", "unread"];
      st.commMode = validModes.includes(d.v) ? d.v : "students";
      const isMob = typeof window !== "undefined" && window.innerWidth > 0 && window.innerWidth <= 899;
      if (isMob && (st.commMode === "support" || st.commMode === "groups" || st.commMode === "all" || st.commMode === "fav")) {
        st.activeGroupKey = "";
        st.allActiveKind = "";
        if ((st.commMode === "support" || st.commMode === "all" || st.commMode === "fav") && EGE.views && EGE.views.messenger && typeof EGE.views.messenger.clearActiveThread === "function") {
          EGE.views.messenger.clearActiveThread();
        }
      }
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-sup-filter") {
      const nextF = ["all", "open", "resolved"].includes(d.v) ? d.v : "all";
      st.supStatusFilter = nextF;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-tg-back") {
      st.activeGroupKey = "";
      st.allActiveKind = "";
      if (EGE.views && EGE.views.messenger && typeof EGE.views.messenger.clearActiveThread === "function") {
        EGE.views.messenger.clearActiveThread();
      }
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-tg-open-thread") {
      const tid = String(d.threadId || "").trim();
      st.allActiveKind = "student";
      st.activeGroupKey = "";
      saveState();
      if (tid && EGE.views && EGE.views.messenger && typeof EGE.views.messenger.openThread === "function") {
        EGE.views.messenger.openThread(tid, { bookingId: String(d.bookingId || "").trim(), inPageOnly: true });
      } else if (typeof getCtx().scheduleRender === "function") {
        getCtx().scheduleRender();
      }
      return true;
    }

    if (act === "tc-thread-fav-toggle") {
      const tid = String(d.threadId || "").trim();
      if (tid) {
        st.favoriteThreads = toggleArrayVal(st.favoriteThreads, tid);
        saveState();
      }
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-group-back") {
      st.activeGroupKey = "";
      if (st.allActiveKind === "group") st.allActiveKind = "";
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-open-group-chat") {
      const targetCourse = String(d.course || "").trim();
      const targetGroup = String(d.group || "").trim();
      const groups = (EGE.views && EGE.views.teacherAgent && typeof EGE.views.teacherAgent.getGroupsCatalog === "function")
        ? EGE.views.teacherAgent.getGroupsCatalog()
        : [];
      const match = groups.find((g) => (
        (!targetCourse || g.courseId === targetCourse) &&
        (!targetGroup || g.groupName === targetGroup || g.displayName === targetGroup)
      )) || groups.find((g) => targetGroup && (g.groupName === targetGroup || g.displayName === targetGroup)) || groups[0];
      st.tab = "comm";
      st.commMode = "groups";
      st.groupSubView = "chat";
      st.allActiveKind = "group";
      if (match) st.activeGroupKey = match.key;
      if (EGE.views && EGE.views.messenger && typeof EGE.views.messenger.clearActiveThread === "function") {
        EGE.views.messenger.clearActiveThread();
      }
      saveState();
      if (typeof getCtx().go === "function") getCtx().go("tutor-comm");
      else if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-group-select") {
      st.activeGroupKey = String(d.key || "");
      st.allActiveKind = "group";
      if (EGE.views && EGE.views.messenger && typeof EGE.views.messenger.clearActiveThread === "function") {
        EGE.views.messenger.clearActiveThread();
      }
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-group-subview") {
      st.groupSubView = d.v === "students" ? "students" : "chat";
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-group-fav-filter") {
      st.groupFavOnly = d.v === "fav";
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-group-fav-toggle") {
      const key = String(d.key || "").trim();
      if (key) {
        st.favoriteGroups = toggleArrayVal(st.favoriteGroups, key);
        saveState();
      }
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-group-stu-fav-filter") {
      st.groupStuFavOnly = d.v === "fav";
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-group-stu-fav-toggle") {
      const sid = String(id || d.id || "").trim();
      if (sid) {
        st.favoriteStudents = toggleArrayVal(st.favoriteStudents, sid);
        saveState();
      }
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-stu-chat") {
      st.tab = "comm";
      st.commMode = "students";
      saveState();
      if (typeof getCtx().go === "function") getCtx().go("tutor-comm");
      else if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (EGE.views && EGE.views.messenger && typeof EGE.views.messenger.openStudentChat === "function") {
        EGE.views.messenger.openStudentChat({
          studentId: id,
          studentName: String(d.name || "").trim(),
          reqId: String(d.reqId || "").trim(),
          subjectName: String(d.exam || "").trim(),
          rate: Number(d.rate || 0),
          inPageOnly: true
        });
      }
      return true;
    }

    if (act === "tc-student-drop-ask") {
      st.confirmDropStudentKey = id || null;
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-student-drop-cancel") {
      st.confirmDropStudentKey = null;
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }

    if (act === "tc-student-drop-confirm") {
      st.confirmDropStudentKey = null;
      st.expandedStudentId = "";
      const dropId = id;
      const reqId = String(d.reqId || "");
      const studentName = String(d.name || "").trim();
      const normName = studentName.toLowerCase();
      const TDATA = getTDATA();
      if (!Array.isArray(st.students)) st.students = [];
      const allStudentReqs = syncedRequests().filter((r) => {
        if (!r || !["accepted", "completed", "cancelled"].includes(r.status)) return false;
        if (reqId && r.id === reqId) return true;
        if (dropId && r.studentId === dropId) return true;
        if (normName && String(r.studentName || "").trim().toLowerCase() === normName) return true;
        return false;
      });
      const matchingReqs = allStudentReqs.filter((r) => r.status === "accepted");
      const paidReqsSum = allStudentReqs.reduce((sum, r) => {
        const pay = typeof getLessonPaymentState === "function" ? getLessonPaymentState(st, r) : { paid: r.paid === true };
        if (r.status !== "completed" && !pay.paid) return sum;
        const rate = Number(r.counterPrice || r.offerPrice || r.tutorPrice || 0);
        const split = typeof calcLessonSplit === "function" ? calcLessonSplit(rate, r, TDATA) : { payout: rate };
        return sum + Number(r.payout > 0 ? r.payout : (split.payout || 0));
      }, 0);
      const sampleReq = matchingReqs[0] || allStudentReqs[0] || findReq(reqId);
      const sampleRate = sampleReq ? Number(sampleReq.counterPrice || sampleReq.offerPrice || sampleReq.tutorPrice || 0) : Number((st.profile && st.profile.price) || 0);
      const netPerLesson = sampleRate > 0 ? (typeof calcLessonSplit === "function" ? calcLessonSplit(sampleRate, sampleReq, TDATA).payout : Math.round(sampleRate * 0.94)) : 0;

      let matchedStudent = false;
      st.students.forEach((s) => {
        if (!s) return;
        const sNorm = String(s.name || "").trim().toLowerCase();
        if ((dropId && s.id === dropId) || (normName && sNorm === normName)) {
          matchedStudent = true;
          s.status = "past";
          s.manualStatus = "past";
          s.endedLabel = "Занятия завершены";
          if (!s.rate && sampleRate > 0) s.rate = sampleRate;
          if (!s.lastReqId && sampleReq && sampleReq.id) s.lastReqId = String(sampleReq.id);
          const curLessons = Number(s.lessonsDone) || 0;
          const prevEarned = Number(s.earnedRub) || 0;
          s.earnedRub = Math.max(prevEarned, paidReqsSum, curLessons > 0 && netPerLesson > 0 ? curLessons * netPerLesson : 0);
        }
      });
      const ctxStore = getCtx().store;
      if (!matchedStudent && studentName) {
        st.students.push({
          id: dropId || (sampleReq && sampleReq.studentId) || ("st-" + Date.now()),
          lastReqId: sampleReq && sampleReq.id ? String(sampleReq.id) : "",
          name: studentName,
          exam: sampleReq ? `${sampleReq.exam || "ЕГЭ"} · ${sampleReq.subjectName || "Подготовка"}` : "Подготовка",
          status: "past",
          manualStatus: "past",
          endedLabel: "Занятия завершены",
          lessonsDone: 0,
          rate: sampleRate,
          earnedRub: paidReqsSum,
          hw: (sampleReq && sampleReq.note) || "",
          manualStudent: true
        });
      }
      let canceledServerAny = false;
      matchingReqs.forEach((r) => {
        const bkServerId = r.serverId || r.mktId || (String(r.id || "").startsWith("bk-") ? r.id : null);
        if (bkServerId && ctxStore && ctxStore.backend && ctxStore.user && EGE.api && EGE.api.bookings) {
          canceledServerAny = true;
          EGE.api.bookings.cancel(bkServerId).then(() => {
            hydrateFromBackend({ force: true });
          }).catch((err) => {
            if (!isDevDemoMode()) {
              if (typeof getCtx().toast === "function") getCtx().toast((err && err.message) || "Не удалось убрать ученика");
              hydrateFromBackend({ force: true });
            }
          });
        }
        updateReq(r.id, (rec) => { rec.status = "cancelled"; });
      });
      if (!canceledServerAny) {
        publishRtUpdate("student.dropped", "Ученик убран", studentName ? `${studentName} убран(а) из расписания` : "Занятия с учеником отменены", { requestId: reqId || dropId });
      } else {
        publishRtUpdate("student.dropped", "Ученик убран", studentName ? `${studentName} убран(а) из расписания` : "Занятия с учеником отменены", { requestId: reqId || dropId });
      }
      syncTutorCalendar(st);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().toast === "function") getCtx().toast(studentName ? `${studentName} убран(а) из расписания` : "Ученик убран из расписания");
      return true;
    }

    if (act === "tc-student-score") {
      const s = (st.students || []).find((x) => x.id === id);
      if (s) {
        s.curScore = Math.min(s.targetScore, (Number(s.curScore) || 0) + (Number(d.delta) || 2));
        saveState();
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      }
      return true;
    }

    if (act === "tc-student-lesson") {
      const s = (st.students || []).find((x) => x.id === id);
      if (s) {
        s.lessonsDone = (Number(s.lessonsDone) || 0) + 1;
        saveState();
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      }
      return true;
    }

    if (act === "tc-copy-tpl") {
      const tpl = QUICK_TEMPLATES.find((t) => t.id === id);
      if (tpl) {
        copyStr(tpl.build(st.profile));
      }
      return true;
    }

    if (act === "tc-refresh-server") {
      hydrateFromBackend({ force: true });
      if (typeof getCtx().toast === "function") getCtx().toast("Данные кабинета обновлены");
      return true;
    }

    return false;
  }

  function handleInput(el) {
    if (!el || !el.dataset) return false;
    const st = tState();
    const act = el.dataset.a || el.id || "";
    if (act === "tc-uni-venue-building" || el.dataset.tc === "uni-venue-building") {
      st.uniVenueDraft = Object.assign({ building: "КФЕН", room: "" }, st.uniVenueDraft || {}, { building: String(el.value || "") });
      return true;
    }
    if (act === "tc-uni-venue-room" || el.dataset.tc === "uni-venue-room") {
      st.uniVenueDraft = Object.assign({ building: "КФЕН", room: "" }, st.uniVenueDraft || {}, { room: String(el.value || "") });
      return true;
    }
    if (act === "tc-uni-time-start" || el.dataset.tc === "uni-time-start") {
      st.uniTimeDraft = Object.assign({ startTime: "14:00", endTime: "15:30" }, st.uniTimeDraft || {}, { startTime: String(el.value || "") });
      return true;
    }
    if (act === "tc-uni-time-end" || el.dataset.tc === "uni-time-end") {
      st.uniTimeDraft = Object.assign({ startTime: "14:00", endTime: "15:30" }, st.uniTimeDraft || {}, { endTime: String(el.value || "") });
      return true;
    }
    if (act === "tc-req-tbl-q") {
      st.reqTblQuery = String(el.value || "");
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }
    if (act === "tc-st-tbl-q") {
      st.stTblQuery = String(el.value || "");
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }
    if (act === "tc-leads-tbl-q") {
      st.leadsTblQuery = String(el.value || "");
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }
    if (act === "tc-add-price") {
      const num = Math.max(0, Math.min(99999, Math.round(Number(el.value) || 0)));
      if (st.calAddDraft && typeof st.calAddDraft === "object") st.calAddDraft.offerPrice = num;
      const fee1 = Math.round(num * 0.01);
      const sbp1 = Math.round(num * 0.01);
      const net98 = Math.max(0, num - fee1 - sbp1);
      if (typeof document !== "undefined" && typeof document.getElementById === "function") {
        const noteEl = document.getElementById("tc-add-fee-note");
        if (noteEl) {
          noteEl.innerHTML = `На руки 98%: <b class="num" style="color:var(--confirm)">${net98.toLocaleString("ru-RU")} ₽</b> · сбор 1% + 1% СБП (${(fee1 + sbp1).toLocaleString("ru-RU")} ₽)`;
        }
      }
      return true;
    }
    if (act === "tc-lead-rate") {
      const leadId = el.dataset.id || "";
      if (!leadId) return false;
      const num = Number(el.value);
      if (!Number.isFinite(num) || num < 0) return true;
      if (!st.leadCounterPrices || typeof st.leadCounterPrices !== "object") st.leadCounterPrices = {};
      const clamped = Math.max(0, Math.min(99999, Math.round(num)));
      if (num >= 0 && num <= 99999) {
        st.leadCounterPrices[leadId] = clamped;
        saveState();
      }
      const isFocused = typeof document !== "undefined" && document.activeElement === el;
      if (isFocused && typeof document.querySelector === "function") {
        const TDATA = getTDATA();
        const leadsAll = TDATA && typeof TDATA.getStudentLeads === "function" ? TDATA.getStudentLeads() : [];
        const lead = leadsAll.find((x) => x.id === leadId);
        const budget = Number(lead && lead.targetPrice) || st.profile.price;
        const rate = clamped;
        const delta = rate - budget;
        const deltaLabel = delta === 0
          ? "= бюджету"
          : (delta > 0 ? `+${delta.toLocaleString("ru-RU")} ₽ к бюджету` : `−${Math.abs(delta).toLocaleString("ru-RU")} ₽`);
        const sp = TDATA && typeof TDATA.commissionSplit === "function" ? TDATA.commissionSplit(rate) : { payout: Math.max(0, rate - Math.round(rate * 0.05) - Math.round(rate * 0.01)) };
        const deltaEl = document.querySelector(`[data-tc-lead-delta="${leadId}"]`);
        const payEl = document.querySelector(`[data-tc-lead-payout="${leadId}"]`);
        const offerBtn = document.querySelector(`[data-a="tc-lead-offer"][data-id="${leadId}"]`);
        if (deltaEl) deltaEl.textContent = deltaLabel;
        if (payEl) payEl.textContent = `${sp.payout.toLocaleString("ru-RU")} ₽`;
        if (offerBtn) offerBtn.textContent = lead && lead.responded ? `✓ Отклик ${rate} ₽` : `Предложить ${rate.toLocaleString("ru-RU")} ₽/ч`;
      } else {
        st.leadCounterPrices[leadId] = clamped;
        saveState();
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      }
      return true;
    }
    if (el.dataset.tcStudent) {
      const s = (st.students || []).find((x) => x.id === el.dataset.id);
      if (!s) return false;
      const sk = el.dataset.tcStudent;
      if (sk === "lessonDay") s.lessonDay = String(el.value || "").slice(0, 24);
      else if (sk === "lessonTime") s.lessonTime = String(el.value || "").slice(0, 12);
      else if (sk === "whatsapp") {
        const masked = formatPhone(el.value);
        if (el.value !== masked) el.value = masked;
        s.whatsapp = masked;
      } else if (sk === "telegram") {
        const tgFormatted = formatTelegram(el.value);
        if (el.value !== tgFormatted) el.value = tgFormatted;
        s.telegram = tgFormatted;
      }
      saveState();
      return true;
    }
    if (el.dataset.tcPayout === "card" || el.id === "tc-payout-card") {
      const masked = formatCardMask(el.value);
      if (el.value !== masked) el.value = masked;
      return false;
    }
    if (el.dataset.tcPayout === "phone" || el.id === "tc-payout-phone") {
      const digits = String(el.value || "").replace(/\D+/g, "");
      if (digits.length >= 10) {
        const maskedPhone = formatPhone(el.value);
        if (maskedPhone && el.value !== maskedPhone) el.value = maskedPhone;
      }
      return false;
    }
    if (!el.dataset.tc) return false;
    const key = el.dataset.tc;
    if (key === "calAddTitle" || key === "calAddVideo" || key === "calAddLocation" || key === "calAddNote") {
      if (!st.calAddDraft || typeof st.calAddDraft !== "object") st.calAddDraft = {};
      const val = String(el.value || "");
      if (key === "calAddTitle") {
        st.calAddDraft.title = val.slice(0, 80);
        if (typeof document !== "undefined" && typeof document.querySelectorAll === "function") {
          document.querySelectorAll("#tc-gcal-draft-ev .tc-gcal-ev-title, #tc-gcal-draft-ev-next .tc-gcal-ev-title").forEach((titleNode) => {
            titleNode.textContent = val.trim() || "(Без названия)";
          });
        }
      } else if (key === "calAddVideo") {
        st.calAddDraft.videoUrl = val.slice(0, 180);
      } else if (key === "calAddLocation") {
        st.calAddDraft.location = val.slice(0, 80);
      } else {
        st.calAddDraft.note = val.slice(0, 500);
        if (EGE.gcal && typeof EGE.gcal.autoResizeGcalNote === "function") EGE.gcal.autoResizeGcalNote(el);
      }
      return true;
    }
    if (key === "calAddStudentQ") {
      if (!st.calAddDraft || typeof st.calAddDraft !== "object") st.calAddDraft = {};
      const rawQ = String(el.value || "").slice(0, 64);
      st.calAddDraft.studentPickerQ = rawQ;
      const q = rawQ.trim().toLowerCase();
      if (typeof document !== "undefined" && typeof document.querySelectorAll === "function") {
        document.querySelectorAll("#tc-gcal-student-picker .tc-gcal-student-opt").forEach((node) => {
          const hay = String((node.dataset && node.dataset.q) || "").toLowerCase();
          node.hidden = Boolean(q && !hay.includes(q));
        });
      }
      return true;
    }
    if (key === "calAddStart" || key === "calAddEnd") {
      const gApi = (EGE.gcal && typeof EGE.gcal === "object") ? EGE.gcal : {};
      const sMin = key === "calAddStart"
        ? snapToQuarter(parseTimeToMinutes(el.value || "14:00", 14 * 60))
        : snapToQuarter(parseTimeToMinutes(st.calAddHour || "14:00", 14 * 60));
      const maxEnd = Math.min(gApi.MAX_END_MIN || 2880, sMin + 24 * 60);
      const parseEndFn = typeof gApi.parseEndTimeToMinutes === "function"
        ? gApi.parseEndTimeToMinutes
        : ((raw, sm, fb) => parseTimeToMinutes(raw, fb));
      let eMin = key === "calAddEnd"
        ? parseEndFn(el.value || "15:00", sMin, sMin + 60, false)
        : parseEndFn(st.calAddEndHour, sMin, Math.min(maxEnd, sMin + 60), false);
      if (key === "calAddStart" && eMin <= sMin) {
        eMin = Math.min(maxEnd, sMin + 60);
      } else if (eMin < sMin + 15) {
        eMin = Math.min(maxEnd, sMin + 15);
      } else {
        eMin = Math.min(maxEnd, eMin);
      }
      st.calAddHour = formatMinutesToHHMM(sMin);
      st.calAddEndHour = typeof gApi.formatEndValue === "function" ? gApi.formatEndValue(eMin) : formatMinutesToHHMM(Math.min(1440, eMin));
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }
    if (key === "grp-search") {
      st.grpSearchQuery = String(el.value || "").slice(0, 64);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }
    if (key === "all-search") {
      st.allSearchQuery = String(el.value || "").slice(0, 64);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }
    if (key === "sup-search") {
      st.supSearchQuery = String(el.value || "").slice(0, 64);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }
    const acc = st.account || (st.account = {});
    const p = getEditingSearchProfile(st);
    const autoGrowWrapField = () => {
      if (el.classList && el.classList.contains("tc-field-wrap") && el.style && el.scrollHeight) {
        el.style.height = "auto";
        el.style.height = Math.max(48, el.scrollHeight) + "px";
      }
    };
    if (key === "name") {
      acc.name = String(el.value || "").slice(0, 48);
      const ctxStore = getCtx().store;
      if (ctxStore && ctxStore.backend && ctxStore.user && acc.name.trim().length >= 2 && typeof setTimeout === "function") {
        if (tcNameSaveTimer && typeof clearTimeout === "function") clearTimeout(tcNameSaveTimer);
        tcNameSaveTimer = setTimeout(() => {
          tcNameSaveTimer = null;
          persistTutorAccountToServer(st, { silent: true });
        }, 700);
      }
    }
    else if (key === "headline") {
      p.headline = String(el.value || "").replace(/[\r\n]+/g, " ").slice(0, 72);
      autoGrowWrapField();
    }
    else if (key === "city") acc.city = CITY_OPTIONS.includes(el.value) ? el.value : "Якутск";
    else if (key === "timezone") {
      acc.timezone = TZ_OPTIONS.some((tz) => tz.id === el.value) ? el.value : "UTC+3";
      if (acc.timezone === "UTC+3") acc.city = "Москва";
      else if (acc.timezone === "UTC+9") acc.city = "Якутск";
      syncProfileMirror(st);
      syncPublishedTutor(st);
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      return true;
    }
    else if (key === "customSkills") {
      p.customSkills = String(el.value || "").replace(/[\r\n]+/g, " ").slice(0, 120);
      autoGrowWrapField();
    }
    else if (key === "waTemplate") {
      if (!st.waSettings) st.waSettings = { enabled: true, lead: "2h", channels: ["wa", "tg", "max"], template: "" };
      st.waSettings.template = String(el.value || "").slice(0, 260);
      saveState();
      return true;
    }
    else if (key === "education") {
      p.education = String(el.value || "").replace(/[\r\n]+/g, " ").slice(0, 90);
      autoGrowWrapField();
    }
    else if (key === "whatsapp") {
      const toDraft = st.msgrLinkOpen === "whatsapp";
      const target = toDraft ? (st.msgrLinkDraft || (st.msgrLinkDraft = {})) : acc;
      const curCountry = target.whatsappCountry || acc.whatsappCountry || "RU";
      const pf = EGE.phoneField;
      if (pf && typeof pf.formatPhoneForCountry === "function") {
        const stPf = typeof pf.getPhoneFieldState === "function" ? pf.getPhoneFieldState("tc-hh-wa", curCountry) : null;
        const parsed = pf.formatPhoneForCountry(el.value, (stPf && stPf.country) || curCountry);
        if (el.value !== parsed.formatted) el.value = parsed.formatted;
        target.whatsapp = parsed.formatted;
        target.whatsappCountry = parsed.country.code;
      } else {
        const masked = formatPhone(el.value);
        if (el.value !== masked) el.value = masked;
        target.whatsapp = masked;
      }
    } else if (key === "google") {
      const val = String(el.value || "").trim().slice(0, 80);
      if (st.msgrLinkOpen === "google") {
        (st.msgrLinkDraft || (st.msgrLinkDraft = {})).google = val;
      } else {
        acc.google = val;
      }
    } else if (key === "github") {
      const val = String(el.value || "").trim().slice(0, 80);
      if (st.msgrLinkOpen === "github") {
        (st.msgrLinkDraft || (st.msgrLinkDraft = {})).github = val;
      } else {
        acc.github = val;
      }
    } else if (key === "telegram") {
      const tgFormatted = formatTelegram(el.value);
      if (el.value !== tgFormatted) el.value = tgFormatted;
      if (st.msgrLinkOpen === "telegram") {
        (st.msgrLinkDraft || (st.msgrLinkDraft = {})).telegram = tgFormatted;
      } else {
        acc.telegram = tgFormatted;
      }
    } else if (key === "maxHandle") {
      const val = String(el.value || "").trim().slice(0, 48);
      if (st.msgrLinkOpen === "maxHandle") {
        (st.msgrLinkDraft || (st.msgrLinkDraft = {})).maxHandle = val;
      } else {
        acc.maxHandle = val;
      }
    } else if (key === "vk") {
      const val = String(el.value || "").trim().slice(0, 64);
      if (st.msgrLinkOpen === "vk") {
        (st.msgrLinkDraft || (st.msgrLinkDraft = {})).vk = val;
      } else {
        acc.vk = val;
      }
    }
    else if (key === "expYears") p.expYears = Math.max(1, Math.min(50, Number(el.value) || 1));
    else if (key === "firstLessonGuarantee" || key === "trialFree") {
      p.firstLessonGuarantee = !!el.checked;
      p.trialFree = p.firstLessonGuarantee;
      p.trialMode = p.firstLessonGuarantee ? "free" : "none";
      p.trialPrice = p.firstLessonGuarantee ? 0 : null;
    }
    else if (key === "badge0" || key === "badge1") {
      if (!Array.isArray(p.customBadges)) p.customBadges = ["", ""];
      p.customBadges[key === "badge0" ? 0 : 1] = String(el.value || "").slice(0, 36);
    } else if (key === "subject") {
      p.subject = String(el.value || "bio");
      if (!Array.isArray(p.subjects) || !p.subjects.includes(p.subject)) p.subjects = [p.subject];
    } else if (key === "verifDocType") {
      if (!st.verifDraft) st.verifDraft = { docType: "diploma", title: "" };
      st.verifDraft.docType = String(el.value || "diploma");
      return true;
    } else if (key === "verifTitle") {
      if (!st.verifDraft) st.verifDraft = { docType: "diploma", title: "" };
      st.verifDraft.title = String(el.value || "").slice(0, 100);
      return true;
    }
    else if (key === "bio") p.bio = String(el.value || "").slice(0, 320);
    syncProfileMirror(st);
    syncPublishedTutor(st);
    saveState();
    return true;
  }

  function handleFileInput(el) {
    if (!el || !el.files || !el.files[0]) return false;
    const file = el.files[0];
    if (el.dataset && el.dataset.tcDiplomaFile) {
      const ctxStore = getCtx().store;
      if (!ctxStore || !ctxStore.backend || !ctxStore.user || !EGE.api || !EGE.api.verifications) {
        if (typeof getCtx().toast === "function") getCtx().toast("Войдите в аккаунт для отправки диплома");
        el.value = "";
        return true;
      }
      const st = tState();
      const draft = st.verifDraft || { docType: "diploma", title: "" };
      EGE.api.verifications.upload(file, {
        docType: draft.docType || "diploma",
        title: draft.title || file.name,
        tutorId: st.profile && st.profile.id ? String(st.profile.id) : ""
      }).then((res) => {
        if (res && res.verification) {
          st.verifications = [res.verification].concat((st.verifications || []).filter((x) => x.id !== res.verification.id));
          st._verifLoaded = true;
          if (st.verifDraft) st.verifDraft.title = "";
        }
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
        if (typeof getCtx().toast === "function") getCtx().toast("Документ отправлен на проверку модератору");
      }).catch((err) => {
        if (typeof getCtx().toast === "function") getCtx().toast((err && err.message) || "Не удалось загрузить документ");
      });
      el.value = "";
      return true;
    }
    if (el.dataset && el.dataset.tcIcsFile) {
      if (typeof FileReader !== "function") return false;
      const reader = new FileReader();
      reader.onload = () => {
        const rawIcs = String(reader.result || "").trim();
        if (!rawIcs) {
          if (typeof getCtx().toast === "function") getCtx().toast("Файл .ics пуст");
          return;
        }
        const st = tState();
        st.calImportDraft = rawIcs;
        if (EGE.realtime && typeof EGE.realtime.importIcs === "function") {
          EGE.realtime.importIcs({
            tutorSlug: getTutorSlug(st),
            tutorName: st.profile.name,
            city: st.profile.city,
            timezone: st.profile.timezone,
            icsText: rawIcs,
            openSlots: mergeAllProfileSlots(st)
          });
          const rtCal = typeof EGE.realtime.getState === "function" ? EGE.realtime.getState().calendar : null;
          if (rtCal) {
            st.calendarSync = Object.assign({}, st.calendarSync || {}, {
              gcalConnected: true,
              tz: st.profile.timezone || (st.account && st.account.timezone) || "UTC+9",
              icsUrl: rtCal.icsUrl,
              googleSubscribeUrl: rtCal.googleSubscribeUrl,
              googleTemplateUrl: rtCal.googleTemplateUrl,
              busySlots: Array.isArray(rtCal.busySlots) ? rtCal.busySlots : [],
              conflicts: Array.isArray(rtCal.conflicts) ? rtCal.conflicts : [],
              lastSyncAt: Date.now()
            });
          }
        }
        st.calImportOpen = false;
        saveState();
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
        if (typeof getCtx().toast === "function") getCtx().toast("Календарь .ics импортирован");
      };
      reader.onerror = () => {
        if (typeof getCtx().toast === "function") getCtx().toast("Не удалось прочитать .ics файл");
      };
      reader.readAsText(file);
      el.value = "";
      return true;
    }
    const ctxStore = getCtx().store;
    if (ctxStore && ctxStore.backend && ctxStore.user && EGE.api && EGE.api.media && typeof EGE.api.media.uploadAvatar === "function") {
      EGE.api.media.uploadAvatar(file, "tutor").then((res) => {
        if (res && res.url) {
          const st = tState();
          if (!st.account || typeof st.account !== "object") st.account = {};
          st.account.photo = res.url;
          st.account.hasPhoto = true;
          if (ctxStore.user) ctxStore.user.avatarUrl = res.url;
          syncProfileMirror(st);
          syncPublishedTutor(st);
          saveState();
          persistTutorAccountToServer(st, { silent: true });
          if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
          if (typeof getCtx().toast === "function") getCtx().toast("Фото загружено в хранилище и обновлено во всех анкетах");
        }
      }).catch((err) => {
        if (typeof getCtx().toast === "function") getCtx().toast((err && err.message) || "Не удалось загрузить фото");
      });
      el.value = "";
      return true;
    }
    if (typeof readResizedPhotoFile !== "function") return false;
    readResizedPhotoFile(
      file,
      { maxDim: 240, quality: 0.84, maxLen: 350000 },
      (url) => {
        const st = tState();
        if (!st.account || typeof st.account !== "object") st.account = {};
        st.account.photo = url;
        st.account.hasPhoto = true;
        syncProfileMirror(st);
        syncPublishedTutor(st);
        saveState();
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
        if (typeof getCtx().toast === "function") getCtx().toast("Фото загружено и обновлено в каталоге");
      },
      () => {
        if (typeof getCtx().toast === "function") getCtx().toast("Выберите файл изображения (JPG, PNG, WebP)");
      }
    );
    el.value = "";
    return true;
  }

  function submitSearchProfileForm(st, form, opts) {
    opts = opts || {};
    const els = (form && form.elements) ? form.elements : {};
    const acc = st.account || (st.account = {});
    const p = getEditingSearchProfile(st);
    if (els.name && String(els.name.value || "").trim()) acc.name = String(els.name.value).trim().slice(0, 48);
    if (els.city && String(els.city.value || "").trim()) acc.city = String(els.city.value || "").trim().slice(0, 48);
    if (els.whatsapp) {
      const ph = formatPhone(String(els.whatsapp.value || "").trim());
      acc.whatsapp = ph && ph.replace(/\D+/g, "").length >= 10 ? ph : "";
    }
    if (els.telegram) acc.telegram = formatTelegram(String(els.telegram.value || "").trim());
    if (els.maxHandle) acc.maxHandle = String(els.maxHandle.value || "").trim().slice(0, 48);
    if (els.vk) acc.vk = String(els.vk.value || "").trim().slice(0, 64);

    if (els.headline) p.headline = String(els.headline.value || "").replace(/[\r\n]+/g, " ").trim().slice(0, 72);
    if (els.education) p.education = String(els.education.value || "").replace(/[\r\n]+/g, " ").trim().slice(0, 90);
    if (els.customSkills) p.customSkills = String(els.customSkills.value || "").replace(/[\r\n]+/g, " ").trim().slice(0, 120);
    if (els.expYears) p.expYears = Math.max(1, Math.min(50, Number(els.expYears.value) || p.expYears));
    if (els.firstLessonGuarantee || els.trialFree) {
      const g = !!(els.firstLessonGuarantee ? els.firstLessonGuarantee.checked : els.trialFree.checked);
      p.firstLessonGuarantee = g;
      p.trialFree = g;
      p.trialMode = g ? "free" : "none";
      p.trialPrice = g ? 0 : null;
    }
    if (els.badge0 || els.badge1) {
      if (!Array.isArray(p.customBadges)) p.customBadges = ["", ""];
      if (els.badge0) p.customBadges[0] = String(els.badge0.value || "").trim().slice(0, 36);
      if (els.badge1) p.customBadges[1] = String(els.badge1.value || "").trim().slice(0, 36);
    }
    if (els.subject) {
      const subVal = String(els.subject.value || "bio");
      p.subject = subVal;
      if (!Array.isArray(p.subjects) || !p.subjects.length) p.subjects = [subVal];
    }
    if (els.bio) p.bio = String(els.bio.value || "").trim().slice(0, 320);

    if (String(acc.name || "").trim().length < 2) {
      if (typeof getCtx().toast === "function") getCtx().toast("Укажите имя и фамилию в блоке «Мой аккаунт» (минимум 2 символа)");
      return true;
    }

    const spList = Array.isArray(st.searchProfiles) ? st.searchProfiles : (st.searchProfiles = []);
    const wasCreating = Boolean(st.creatingSearchProfile || !p.id || !spList.some((item) => item && item.id === p.id));
    if (wasCreating && spList.length >= 10) {
      if (typeof getCtx().toast === "function") getCtx().toast("Можно создать не более 10 профилей для поиска");
      return true;
    }

    p.published = opts.published !== false;
    const ctxStore = getCtx().store;
    const isLoggedBackend = !!(ctxStore && ctxStore.backend && ctxStore.user && EGE.api && EGE.api.tutor);
    let tempLocalId = "";
    if (wasCreating) {
      if (!p.id) {
        p.id = (!isLoggedBackend && spList.length === 0) ? "tc-my-profile" : ("tc-sp-" + Date.now());
      }
      if (isLoggedBackend) tempLocalId = p.id;
      spList.unshift(p);
      st.activeSearchProfileId = p.id;
      st.creatingSearchProfile = false;
      st.spEditorOpen = false;
      st.newProfileDraft = null;
    } else {
      st.activeSearchProfileId = p.id;
      st.spEditorOpen = true;
    }
    st.confirmDeleteProfileId = null;

    syncProfileMirror(st);
    syncPublishedTutor(st);
    saveState();

    if (isLoggedBackend) {
      persistTutorProfileToServer(st, p, {
        createNew: wasCreating || !isServerProfileId(p.id),
        replaceLocalId: tempLocalId,
        silent: false
      });
    }
    if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
    if (typeof getCtx().notifySide === "function") {
      getCtx().notifySide(
        p.published ? "Профиль сохранён и опубликован" : "Профиль сохранён в скрытых",
        `${acc.name} · ${Number(p.price || 1200).toLocaleString("ru-RU")} ₽/ч (торг от ${Number(p.minFair || 900).toLocaleString("ru-RU")} ₽/ч)`
      );
    }
    return true;
  }

  function handleSubmit(form) {
    if (!form || !form.dataset) return false;
    const st = tState();
    const els = form.elements || {};

    if (form.dataset.f === "tc-uni-time-save") {
      const lid = String((form.dataset && form.dataset.id) || st.editingUniTimeId || "").trim();
      const slotKey = String((form.dataset && form.dataset.slotKey) || "").trim();
      const startTime = (els.startTime ? String(els.startTime.value || "") : String((st.uniTimeDraft && st.uniTimeDraft.startTime) || "")).trim().slice(0, 10);
      const endTime = (els.endTime ? String(els.endTime.value || "") : String((st.uniTimeDraft && st.uniTimeDraft.endTime) || "")).trim().slice(0, 10);
      if (startTime && endTime) {
        const effTz = (st.account && st.account.timezone) || st.profile.timezone || "UTC+3";
        if (!st.uniTimeOverrides || typeof st.uniTimeOverrides !== "object") st.uniTimeOverrides = {};
        const prevOv = (lid && st.uniTimeOverrides[lid] && typeof st.uniTimeOverrides[lid] === "object") ? st.uniTimeOverrides[lid] : {};
        if (lid) st.uniTimeOverrides[lid] = Object.assign({}, prevOv, { startTime, endTime, tz: effTz });
        if (slotKey) st.uniTimeOverrides[slotKey] = { startTime, endTime, tz: effTz };
      }
      st.editingUniTimeId = "";
      st.uniTimeDraft = null;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().toast === "function") getCtx().toast("Время пары обновлено ✓");
      return true;
    }

    if (form.dataset.f === "tc-uni-venue-save") {
      const lid = String((form.dataset && form.dataset.id) || st.editingUniVenueId || "").trim();
      const slotKey = String((form.dataset && form.dataset.slotKey) || "").trim();
      const rawBldg = els.building ? String(els.building.value || "") : String((st.uniVenueDraft && st.uniVenueDraft.building) || "");
      const bldg = (rawBldg.trim() || "КФЕН").slice(0, 60);
      const room = (els.room ? String(els.room.value || "") : String((st.uniVenueDraft && st.uniVenueDraft.room) || "")).trim().slice(0, 60);
      if (!st.uniVenueOverrides || typeof st.uniVenueOverrides !== "object") st.uniVenueOverrides = {};
      if (lid) st.uniVenueOverrides[lid] = { building: bldg, room };
      if (slotKey) st.uniVenueOverrides[slotKey] = { building: bldg, room };
      const presetBuildings = ["КФЕН", "ГУК", "УЛК", "КТИ", "КГФ", "МИ", "ФИЯ", "Онлайн"];
      if (!presetBuildings.includes(bldg)) {
        const prev = Array.isArray(st.customUniBuildings) ? st.customUniBuildings.filter((x) => x && x !== bldg) : [];
        st.customUniBuildings = [bldg].concat(prev).slice(0, 8);
      }
      st.editingUniVenueId = "";
      st.uniVenueDraft = null;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().toast === "function") getCtx().toast("Место сохранено до конца сессии ✓");
      return true;
    }

    if (form.dataset.f === "tc-cal-add") {
      const draft = (st.calAddDraft && typeof st.calAddDraft === "object") ? st.calAddDraft : {};
      const draftType = (els.studentName && !els.title && !draft.type)
        ? "lesson"
        : (["lesson", "event", "task"].includes(draft.type) ? draft.type : "lesson");
      const gApi = (EGE.gcal && typeof EGE.gcal === "object") ? EGE.gcal : {};
      const dowObj = DAY_LIST.find((x) => x.dow === st.activeDow) || DAY_LIST[5];
      const rawStart = els.hour ? String(els.hour.value || st.calAddHour || "14:00") : (st.calAddHour || "14:00");
      const startMin = snapToQuarter(parseTimeToMinutes(rawStart, 14 * 60));
      const hour = formatMinutesToHHMM(startMin);
      const rawEnd = els.endHour ? String(els.endHour.value || st.calAddEndHour || "") : (st.calAddEndHour || "");
      const maxEnd = Math.min(gApi.MAX_END_MIN || 2880, startMin + 24 * 60);
      const parseEndFn = typeof gApi.parseEndTimeToMinutes === "function"
        ? gApi.parseEndTimeToMinutes
        : ((raw, sm, fb) => parseTimeToMinutes(raw, fb));
      const snapRangeFn = typeof gApi.snapToQuarterRange === "function"
        ? gApi.snapToQuarterRange
        : snapToQuarter;
      const endMin = Math.min(maxEnd, Math.max(startMin + 15, snapRangeFn(parseEndFn(rawEnd, startMin, Math.min(maxEnd, startMin + 60), false), maxEnd)));
      const endNextDay = endMin > 1440;
      const endHour = formatMinutesToHHMM(endNextDay ? endMin - 1440 : endMin);
      const rangeTxt = typeof gApi.formatRangeLabel === "function" ? gApi.formatRangeLabel(startMin, endMin) : `${hour}–${endHour}`;
      const videoUrl = els.videoUrl ? String(els.videoUrl.value || "").trim().slice(0, 180) : String(draft.videoUrl || "").trim();
      const location = els.location ? String(els.location.value || "").trim().slice(0, 80) : String(draft.location || "").trim();
      const note = els.note ? String(els.note.value || "").trim().slice(0, 500) : String(draft.note || "").trim().slice(0, 500);
      const chosenClr = ["blue", "amber", "green", "purple", "rose"].includes(draft.color) ? draft.color : "blue";
      const effTz = (st.account && st.account.timezone) || (st.profile && st.profile.timezone) || "UTC+3";
      if (/^https:\/\/telemost\.yandex\.(ru|com)\//i.test(videoUrl)) {
        st.savedTelemostUrl = videoUrl;
      }

      const editKey = String(draft.editKey || "").trim();
      if (editKey.startsWith("uni:")) {
        const uniId = editKey.slice(4);
        const slotKey = String(draft.uniSlotKey || "").trim();
        if (!st.uniTimeOverrides || typeof st.uniTimeOverrides !== "object") st.uniTimeOverrides = {};
        const timeOv = { startTime: hour, endTime: endHour, endNextDay, tz: effTz };
        if (uniId) st.uniTimeOverrides[uniId] = timeOv;
        if (slotKey) st.uniTimeOverrides[slotKey] = Object.assign({}, timeOv);
        if (location) {
          if (!st.uniVenueOverrides || typeof st.uniVenueOverrides !== "object") st.uniVenueOverrides = {};
          let bldg = location;
          let room = "";
          if (location.includes("·")) {
            const parts = location.split("·");
            bldg = String(parts[0] || "").trim() || location;
            room = String(parts.slice(1).join("·") || "").trim();
          }
          const venueOv = { building: bldg, room };
          if (uniId) st.uniVenueOverrides[uniId] = venueOv;
          if (slotKey) st.uniVenueOverrides[slotKey] = Object.assign({}, venueOv);
        }
        st.calAddOpen = false;
        st.calAddDraft = null;
        st.calSelectedEvent = "";
        if (EGE.views && EGE.views.tutorSchedule && typeof EGE.views.tutorSchedule.resetGcalPopPos === "function") {
          EGE.views.tutorSchedule.resetGcalPopPos();
        }
        saveState();
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
        if (typeof getCtx().toast === "function") getCtx().toast("Пара обновлена ✓");
        return true;
      }
      if (editKey.startsWith("ev:")) {
        const evId = editKey.slice(3);
        const existingEv = (Array.isArray(st.calEvents) ? st.calEvents : []).find((x) => x && String(x.id) === evId);
        if (existingEv) {
          if (draftType === "lesson") {
            st.calEvents = (Array.isArray(st.calEvents) ? st.calEvents : []).filter((x) => x && String(x.id) !== evId);
            st.calSelectedEvent = "";
          } else {
            const titleRaw = (els.title && String(els.title.value || "")) || (els.studentName && String(els.studentName.value || "")) || String(draft.title || "");
            existingEv.eventType = draftType === "task" ? "task" : "event";
            existingEv.title = titleRaw.trim().slice(0, 80) || "(Без названия)";
            existingEv.dow = dowObj.dow;
            existingEv.dayIso = draft.weekly ? "" : String(st.calAddDayIso || existingEv.dayIso || "");
            existingEv.weekly = Boolean(draft.weekly);
            existingEv.startTime = hour;
            existingEv.endTime = endHour;
            existingEv.endNextDay = endNextDay;
            existingEv.tz = effTz;
            existingEv.videoUrl = videoUrl;
            existingEv.location = location;
            existingEv.note = note;
            existingEv.color = chosenClr;
            st.calAddOpen = false;
            st.calAddDraft = null;
            st.calSelectedEvent = "";
            if (EGE.views && EGE.views.tutorSchedule && typeof EGE.views.tutorSchedule.resetGcalPopPos === "function") {
              EGE.views.tutorSchedule.resetGcalPopPos();
            }
            saveState();
            if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
            if (typeof getCtx().toast === "function") getCtx().toast("Сохранено ✓");
            return true;
          }
        }
      }
      if (editKey.startsWith("req:")) {
        const reqId = editKey.slice(4);
        const existingReq = findReq(reqId);
        if (existingReq) {
          if (draftType === "event" || draftType === "task") {
            if (existingReq.manualStudent || String(existingReq.id || "").startsWith("tc-man-")) {
              st.requests = (Array.isArray(st.requests) ? st.requests : []).filter((r) => r && String(r.id) !== reqId);
            } else {
              updateReq(reqId, (rec) => { rec.status = "cancelled"; });
            }
            st.calSelectedEvent = "";
          } else {
            const sName = els.studentName ? String(els.studentName.value || "").trim().slice(0, 60) : String(draft.title || "").trim().slice(0, 60);
            if (!sName) return true;
            const rateRaw = els.offerPrice != null ? Number(els.offerPrice.value) : NaN;
            const rate = Number.isFinite(rateRaw) ? Math.max(0, Math.min(99999, Math.round(rateRaw))) : Number(existingReq.counterPrice || existingReq.offerPrice || st.profile.price);
            updateReq(reqId, (rec) => {
              rec.studentName = sName;
              rec.dow = dowObj.dow;
              rec.dayIso = draft.weekly ? "" : String(st.calAddDayIso || rec.dayIso || "");
              rec.dayLabel = `${dowObj.wd}, ${hour}`;
              rec.hour = hour;
              rec.endHour = endHour;
              rec.endNextDay = endNextDay;
              rec.durationMin = endMin - startMin;
              rec.tz = effTz;
              rec.format = location || rec.format || (st.profile.formats && st.profile.formats[0]) || "Онлайн";
              rec.telemostUrl = videoUrl;
              rec.note = note;
              rec.color = chosenClr;
              rec.offerPrice = rate;
              rec.counterPrice = rate;
              if (draft.weekly) {
                const prevPlan = rec.schedulePlan && typeof rec.schedulePlan === "object" ? rec.schedulePlan : null;
                const prevDows = prevPlan && Array.isArray(prevPlan.dows) ? prevPlan.dows.map(String) : [];
                const nextDows = prevDows.includes(String(dowObj.dow)) ? prevDows : [dowObj.dow];
                rec.schedulePlan = Object.assign({}, prevPlan || {}, {
                  status: (prevPlan && prevPlan.status) || "confirmed",
                  dows: nextDows,
                  hour,
                  weekly: true
                });
              } else {
                rec.schedulePlan = null;
              }
            });
            st.calAddOpen = false;
            st.calAddDraft = null;
            st.calSelectedEvent = "";
            if (EGE.views && EGE.views.tutorSchedule && typeof EGE.views.tutorSchedule.resetGcalPopPos === "function") {
              EGE.views.tutorSchedule.resetGcalPopPos();
            }
            saveState();
            syncTutorCalendar(st);
            if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
            if (typeof getCtx().toast === "function") getCtx().toast("Занятие обновлено ✓");
            return true;
          }
        }
      }

      if (draftType === "event" || draftType === "task") {
        const titleRaw = (els.title && String(els.title.value || "")) || (els.studentName && String(els.studentName.value || "")) || String(draft.title || "");
        const evTitle = titleRaw.trim().slice(0, 80) || "(Без названия)";
        const evObj = {
          id: "tc-ev-" + Date.now(),
          eventType: draftType,
          title: evTitle,
          dow: dowObj.dow,
          dayIso: draft.weekly ? "" : String(st.calAddDayIso || ""),
          weekly: Boolean(draft.weekly),
          startTime: hour,
          endTime: endHour,
          endNextDay,
          tz: effTz,
          videoUrl,
          location,
          note,
          color: chosenClr,
          done: false
        };
        if (!Array.isArray(st.calEvents)) st.calEvents = [];
        st.calEvents.unshift(evObj);
        st.calAddOpen = false;
        st.calAddDraft = null;
        if (EGE.views && EGE.views.tutorSchedule && typeof EGE.views.tutorSchedule.resetGcalPopPos === "function") {
          EGE.views.tutorSchedule.resetGcalPopPos();
        }
        saveState();
        if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
        if (typeof getCtx().notifySide === "function") {
          getCtx().notifySide(draftType === "task" ? "Задача добавлена" : "Событие добавлено", `${evTitle} · ${dowObj.wd}, ${rangeTxt}`);
        }
        return true;
      }

      const sName = els.studentName ? String(els.studentName.value || "").trim().slice(0, 60) : String(draft.title || "").trim().slice(0, 60);
      if (!sName) return true;
      const rateRaw = els.offerPrice != null ? Number(els.offerPrice.value) : NaN;
      const rate = Number.isFinite(rateRaw) ? Math.max(0, Math.min(99999, Math.round(rateRaw))) : st.profile.price;
      const subjObj = (getTDATA() && getTDATA().SUBJECTS) ? getTDATA().SUBJECTS.find((s) => s.id === st.profile.subject) : null;
      const item = {
        id: "tc-man-" + Date.now(),
        studentName: sName,
        exam: (st.profile.exams && st.profile.exams[0]) || "ЕГЭ",
        subjectName: subjObj ? subjObj.name : "Подготовка",
        format: location || (st.profile.formats && st.profile.formats[0]) || "Онлайн",
        dow: dowObj.dow,
        dayIso: draft.weekly ? "" : String(st.calAddDayIso || ""),
        dayLabel: `${dowObj.wd}, своё окно`,
        hour,
        endHour,
        endNextDay,
        tz: effTz,
        durationMin: endMin - startMin,
        color: chosenClr,
        telemostUrl: videoUrl,
        offerPrice: rate,
        counterPrice: rate,
        tutorPrice: st.profile.price,
        marketPrice: Math.round(rate * 1.25),
        note: note || "Запись добавлена преподавателем вручную",
        manualStudent: true,
        feePct: 1,
        status: "accepted",
        createdLabel: "Календарь · 1%",
        schedulePlan: draft.weekly ? { status: "confirmed", dows: [dowObj.dow], hour, weekly: true } : null
      };
      st.requests.unshift(item);
      if (!st.students.some((s) => s.name === sName)) {
        st.students.unshift({
          id: "st-" + Date.now(),
          name: sName,
          exam: `${item.exam} · ${item.subjectName}`,
          startScore: 60,
          curScore: 60,
          targetScore: 85,
          lessonsDone: 1,
          manualStudent: true,
          feePct: 1,
          offerPrice: rate,
          autoNotify: true,
          autoLeads: ["24h", "1h"],
          hw: note || "Стартовая диагностика по варианту КИМ"
        });
      }
      st.calAddOpen = false;
      st.calAddDraft = null;
      if (EGE.views && EGE.views.tutorSchedule && typeof EGE.views.tutorSchedule.resetGcalPopPos === "function") {
        EGE.views.tutorSchedule.resetGcalPopPos();
      }
      saveState();
      publishRtUpdate("calendar.lesson.created", "Ученик записан в календарь", `${sName} · ${dowObj.wd} в ${hour}–${endHour}`, { studentName: sName, dow: dowObj.dow, hour, endHour });
      syncTutorCalendar(st);
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().notifySide === "function") getCtx().notifySide("Свой ученик записан (комиссия 1%)", `${sName} · ${dowObj.wd} в ${hour}–${endHour} (${rate.toLocaleString("ru-RU")} ₽/ч)`);
      return true;
    }

    if (form.dataset.f === "tc-goal-custom") {
      const rawGoal = els.goal ? Number(els.goal.value) : 0;
      const nextGoal = Math.max(10000, Math.min(500000, Math.round(rawGoal || st.monthlyGoal || 60000)));
      st.monthlyGoal = nextGoal;
      st.goalCustomOpen = false;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().toast === "function") getCtx().toast(`Цель дохода: ${nextGoal.toLocaleString("ru-RU")} ₽`);
      return true;
    }

    if (form.dataset.f === "tc-cal-import") {
      const rawUrl = els.icsUrl ? String(els.icsUrl.value || "").trim() : "";
      const rawIcs = els.icsText ? String(els.icsText.value || "").trim() : "";
      if (!rawUrl && !rawIcs) {
        if (typeof getCtx().toast === "function") getCtx().toast("Загрузите файл .ics или вставьте ссылку на календарь");
        return true;
      }
      const effTz = st.profile.timezone || (st.account && st.account.timezone) || "UTC+9";
      st.calImportUrl = rawUrl;
      st.calImportDraft = rawIcs;
      if (EGE.realtime && typeof EGE.realtime.importIcs === "function") {
        const payload = {
          tutorSlug: getTutorSlug(st),
          tutorName: st.profile.name,
          city: st.profile.city,
          timezone: effTz,
          openSlots: mergeAllProfileSlots(st)
        };
        if (rawUrl) payload.icsUrl = rawUrl;
        if (rawIcs) payload.icsText = rawIcs;
        const resProm = EGE.realtime.importIcs(payload);
        const rtCal = typeof EGE.realtime.getState === "function" ? EGE.realtime.getState().calendar : null;
        if (rtCal) {
          st.calendarSync = Object.assign({}, st.calendarSync || {}, {
            gcalConnected: true,
            tz: st.profile.timezone || (st.account && st.account.timezone) || "UTC+9",
            icsUrl: rtCal.icsUrl,
            googleSubscribeUrl: rtCal.googleSubscribeUrl,
            googleTemplateUrl: rtCal.googleTemplateUrl,
            busySlots: Array.isArray(rtCal.busySlots) ? rtCal.busySlots : [],
            conflicts: Array.isArray(rtCal.conflicts) ? rtCal.conflicts : [],
            lastSyncAt: Date.now()
          });
        }
        if (resProm && typeof resProm.then === "function") {
          resProm.then((res) => {
            if (res && res.ok) {
              st.calendarSync = Object.assign({}, st.calendarSync || {}, {
                gcalConnected: true,
                busySlots: Array.isArray(res.busySlots) ? res.busySlots : st.calendarSync.busySlots,
                conflicts: Array.isArray(res.conflicts) ? res.conflicts : st.calendarSync.conflicts,
                lastSyncAt: Date.now()
              });
              saveState();
              if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
            }
          }).catch(() => {});
        }
      }
      st.calImportOpen = false;
      saveState();
      if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
      if (typeof getCtx().notifySide === "function") getCtx().notifySide("Календарь подключён ✓", `События пересчитаны в ${effTz}`);
      return true;
    }

    if (form.dataset.f !== "tc-profile") return false;
    return submitSearchProfileForm(st, form, { published: true });
  }

  function closeMenus(target) {
    const st = tState();
    let changed = false;
    if (st.subjMenuOpen && (!target || typeof target.closest !== "function" || (!target.closest("#tc-subjects") && !target.closest("#tc-subject")))) {
      st.subjMenuOpen = false;
      changed = true;
    }
    if (st.tzMenuOpen && (!target || typeof target.closest !== "function" || !target.closest("#tc-timezone"))) {
      st.tzMenuOpen = false;
      changed = true;
    }
    return changed;
  }

  if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
    document.addEventListener("input", (e) => {
      const el = e && e.target;
      const d = el && el.dataset;
      const act = (d && d.a) || (el && el.id) || "";
      if (act === "tc-req-tbl-q" || act === "tc-st-tbl-q" || act === "tc-leads-tbl-q") {
        handleInput(el);
      }
    });
    document.addEventListener("keydown", (e) => {
      const el = e && e.target;
      const id = el && el.id;
      const chMap = {
        "tc-hh-google": "google",
        "tc-hh-github": "github",
        "tc-hh-tg": "telegram"
      };
      const ch = id && chMap[id];
      if (!ch) return;
      if (e.key === "Enter") {
        if (typeof e.preventDefault === "function") e.preventDefault();
        handleAction("tc-messenger-link", { dataset: { ch } });
      } else if (e.key === "Escape") {
        if (typeof e.preventDefault === "function") e.preventDefault();
        handleAction("tc-messenger-cancel", {});
      }
    });
  }

  EGE.views = EGE.views || {};
  EGE.views.tutorCabinet = {
    configure,
    setDemoMode,
    hydrateFromBackend,
    resetSession,
    validateInn12,
    tState,
    saveState,
    pendingCount,
    getTab,
    setTab,
    setCommMode(mode) {
      const st = tState();
      const validModes = ["support", "all", "students", "groups", "fav", "unread"];
      st.commMode = validModes.includes(mode) ? mode : "all";
      saveState();
    },
    getStudentsSubView,
    setStudentsSubView,
    closeMenus,
    viewCabinet,
    viewPayouts,
    getWalletSummary,
    recordDeposit,
    rollbackDeposit,
    applyServerSummary,
    sideBalanceWidgetHTML,
    desktopDockHTML,
    mobileTopWidgetHTML,
    payoutModalHTML,
    submitPayout,
    formatCardMask,
    handleAction,
    handleInput,
    handleFileInput,
    handleSubmit
  };
})();
