/* Календарь учеников, трекер баллов «Мои ученики» и встречные заявки «Ученики ищут». */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : window;
  const EGE = (root.EGE = root.EGE || {});
  const { esc, plural, initials } = EGE.utils || { esc: (s) => String(s || ""), plural: (n, a) => a, initials: () => "П" };
  const { icon } = EGE.ui || { icon: () => "" };

  const TC = EGE._tutorCab;
  const {
    TC_LS_KEY, DAY_MS, FOUR_HOURS_MS, DAY_LIST, EXAM_OPTIONS, FORMAT_OPTIONS,
    CITY_OPTIONS, TZ_OPTIONS, WA_LEAD_OPTIONS, AUTO_CHANNELS, AUTO_BUMP_HOURS, HOURS_24,
    GOAL_PRESETS, QUICK_TEMPLATES, DEFAULT_REQUESTS, DEFAULT_STUDENTS,
    SAMPLE_GCAL_ICS, MIN_PAYOUT_RUB, PAYOUT_BANKS,
    isDevDemoMode,
    getCtx, configure, getTDATA, getTutorSlug, syncTutorCalendar, publishRtUpdate,
    formatPhone, formatTelegram, formatCardMask, normalizeChannelList, normalizeLeadList,
    copyStr, formatTimestamp, defaultState, tState, saveState,
    consumeSwitchAnimClass,
    ensureTelemostUrl, resolveLessonContacts, getLessonPaymentState, calcLessonSplit, renderLessonNotifyHTML, renderLessonPaymentHTML,
    checkAutoBumpDue, formatCountdown, autoBumpRemainingMs, manualBumpRemainingMs,
    ensureCountdownTimer, ensureRealtimeConnected, clampStep, profileCompleteness,
    buildMarketTutorPayload, syncPublishedTutor, dayDowFromLabel, syncedRequests,
    findReq, updateReq, pendingCount, renderDataTable, getTab, setTab, toggleArrayVal
  } = TC;

  function lessonMatchesDow(r, dowStr) {
    if (!r) return false;
    const sp = r.schedulePlan;
    if (sp && (sp.status === "confirmed" || sp.status === "sent_to_tutor") && Array.isArray(sp.dows) && sp.dows.length) {
      return sp.dows.map((x) => String(x)).includes(dowStr);
    }
    const rDow = r.dow != null ? String(r.dow) : String(dayDowFromLabel(r.dayLabel));
    return rDow === dowStr;
  }

  function lessonMatchesDay(r, dayObj) {
    if (!r || !dayObj) return false;
    const dowStr = String(dayObj.dow);
    const sp = r.schedulePlan;
    if (sp && (sp.status === "confirmed" || sp.status === "sent_to_tutor") && Array.isArray(sp.dows) && sp.dows.length) {
      return sp.dows.map((x) => String(x)).includes(dowStr);
    }
    if (r.dayIso && dayObj.iso) {
      return String(r.dayIso) === String(dayObj.iso);
    }
    return lessonMatchesDow(r, dowStr);
  }

  const {
    GCAL_MONTHS_NOM, GCAL_MINI_WD, GCAL_COLOR_CHOICES,
    MAX_END_MIN, QUARTER_TIMES_START, QUARTER_TIMES_END, QUARTER_TIMES_END_NEXT,
    parseTimeToMinutes, parseEndTimeToMinutes, formatMinutesToHHMM,
    formatEndValue, formatEndLabel, formatRangeLabel,
    snapToQuarter, snapToQuarterRange,
    capFirstStr, parseUtcOffsetMin, todayIsoInTz, shiftRangeByTz, buildNeighborDay,
    calEventMatchesDay, layoutOverlapEvents, formatWeekMonthHeading, buildMiniMonthModel,
    renderMiniMonthHTML, renderWeekNavHTML, renderDaysStripHTML,
    renderGcalAddPopoverHTML, renderGcalWeekGridHTML
  } = EGE.gcal;

  let _savedGcalScrollTop = null;
  let _gcalScrollTimer = null;
  let _savedPopPos = null;

  function getSavedGcalPopPos() {
    return _savedPopPos ? Object.assign({}, _savedPopPos) : null;
  }

  function resetGcalPopPos() {
    _savedPopPos = null;
  }

  function positionGcalPopover() {
    if (typeof document === "undefined" || typeof window === "undefined") return;
    const pop = document.getElementById("tc-gcal-pop");
    if (!pop) return;
    if (window.innerWidth > 0 && window.innerWidth <= 899) {
      pop.style.left = "";
      pop.style.top = "";
      pop.style.right = "";
      pop.style.position = "";
      return;
    }
    if (pop.dataset && pop.dataset.dragged === "1") {
      if (_savedPopPos && _savedPopPos.dragged) {
        pop.style.position = "fixed";
        pop.style.left = `${_savedPopPos.left}px`;
        pop.style.top = `${_savedPopPos.top}px`;
        pop.style.right = "auto";
      }
      return;
    }
    const anchorEl = document.getElementById("tc-gcal-draft-ev")
      || (typeof document.querySelector === "function" ? document.querySelector(".tc-gcal-ev.is-selected") : null);
    const vw = window.innerWidth || 1280;
    const vh = window.innerHeight || 800;
    const popW = Math.min(404, Math.max(280, pop.offsetWidth || 400));
    const popH = Math.min(vh - 24, pop.offsetHeight || 420);
    let left = Math.round((vw - popW) / 2);
    let top = Math.max(12, Math.round((vh - popH) / 2));
    if (anchorEl && typeof anchorEl.getBoundingClientRect === "function") {
      const dr = anchorEl.getBoundingClientRect();
      if (dr.width > 0 && dr.height > 0) {
        const placeRight = dr.left + dr.width / 2 < vw * 0.56;
        left = placeRight ? (dr.right + 12) : (dr.left - popW - 12);
        top = dr.top - 24;
      }
    }
    left = Math.round(Math.max(12, Math.min(vw - popW - 12, left)));
    top = Math.round(Math.max(12, Math.min(vh - popH - 12, top)));
    pop.style.position = "fixed";
    pop.style.left = `${left}px`;
    pop.style.top = `${top}px`;
    pop.style.right = "auto";
    _savedPopPos = { left, top, dragged: false };
  }

  function scheduleRestoreGcalScroll(hasAddOpen) {
    if (!hasAddOpen) _savedPopPos = null;
    if (typeof setTimeout !== "function" || typeof document === "undefined") return;
    if (_gcalScrollTimer) clearTimeout(_gcalScrollTimer);
    _gcalScrollTimer = setTimeout(() => {
      _gcalScrollTimer = null;
      const sc = document.querySelector(".tc-gcal-scroll");
      if (sc) {
        if (_savedGcalScrollTop !== null) sc.scrollTop = _savedGcalScrollTop;
        else {
          sc.scrollTop = 8 * 60 - 12;
          _savedGcalScrollTop = sc.scrollTop;
        }
      }
      if (hasAddOpen) positionGcalPopover();
    }, 0);
  }

  /* Чистые функции layoutOverlapEvents, formatWeekMonthHeading и buildMiniMonthModel вынесены в EGE.gcal (core/gcal-shared.js). */

  function findStudentForLesson(st, lesson) {
    const list = (st && Array.isArray(st.students)) ? st.students : [];
    if (!lesson || !list.length) return null;
    if (lesson.studentId) {
      const byId = list.find((s) => s && s.id === lesson.studentId);
      if (byId) return byId;
    }
    const targetName = String(lesson.studentName || "").trim().toLowerCase();
    if (!targetName) return null;
    return list.find((s) => s && String(s.name || "").trim().toLowerCase() === targetName) || null;
  }

  function collectTutorStudents(st, allReqs) {
    const TDATA = getTDATA();
    const reqs = Array.isArray(allReqs) ? allReqs : [];
    const reqStatsByKey = new Map();
    const recordReqStat = (key, r) => {
      if (!key) return;
      if (!reqStatsByKey.has(key)) {
        reqStatsByKey.set(key, { activeCnt: 0, completedCnt: 0, pastCnt: 0, earnedRub: 0, latest: r, activeReqId: "" });
      }
      const stat = reqStatsByKey.get(key);
      if (r.status === "accepted") {
        stat.activeCnt += 1;
        if (!stat.activeReqId) stat.activeReqId = r.id;
      } else if (r.status === "completed") {
        stat.completedCnt += 1;
        stat.pastCnt += 1;
      } else if (r.status === "cancelled") {
        stat.pastCnt += 1;
      }
      const pay = typeof getLessonPaymentState === "function" ? getLessonPaymentState(st, r) : { paid: r.paid === true };
      if (r.status === "completed" || pay.paid) {
        const bRate = Number(r.counterPrice || r.offerPrice || r.tutorPrice || 0);
        const bSplit = typeof calcLessonSplit === "function" ? calcLessonSplit(bRate, r, TDATA) : { payout: bRate };
        stat.earnedRub += Number(r.payout > 0 ? r.payout : (bSplit.payout || 0));
      }
      if (String(r.updatedAt || "") >= String((stat.latest && stat.latest.updatedAt) || "")) stat.latest = r;
    };

    reqs.forEach((r) => {
      if (!r || !["accepted", "completed", "cancelled"].includes(r.status)) return;
      const nmKey = String(r.studentName || "").trim().toLowerCase();
      if (r.studentId) recordReqStat("id:" + String(r.studentId), r);
      if (nmKey) recordReqStat("nm:" + nmKey, r);
      if (!r.studentId && !nmKey && r.id) recordReqStat("id:" + String(r.id), r);
    });

    const out = [];
    const seenIds = new Set();
    const seenNames = new Set();

    const pushStudent = (src, fromReq) => {
      const id = String((src && src.id) || "");
      const name = String((src && (src.name || src.studentName)) || "Ученик").trim() || "Ученик";
      const nmLower = name.toLowerCase();
      if (id && seenIds.has(id)) return;
      if (nmLower && seenNames.has(nmLower)) return;
      if (id) seenIds.add(id);
      if (nmLower) seenNames.add(nmLower);

      const stat = (id && reqStatsByKey.get("id:" + id)) || (nmLower && reqStatsByKey.get("nm:" + nmLower)) || null;
      const latestReq = (stat && stat.latest) || fromReq || null;
      const manualStatus = String((src && src.manualStatus) || "");
      const hasAccepted = Boolean(stat && stat.activeCnt > 0);
      const hasPastBookings = Boolean(stat && stat.pastCnt > 0);

      let isPast = false;
      if (manualStatus === "past") isPast = true;
      else if (manualStatus === "active") isPast = false;
      else if (hasAccepted) isPast = false;
      else if (src && src.status === "past") isPast = true;
      else if (hasPastBookings && !(src && src.lessonsDone && src.status !== "past")) isPast = true;
      else if (fromReq && !hasAccepted) isPast = true;

      const sp = latestReq && latestReq.schedulePlan;
      const dowObj = latestReq ? DAY_LIST.find((d) => d.dow === String(latestReq.dow || "")) : null;
      const dayLabel = (src && src.lessonDay) || (dowObj && dowObj.full) || (latestReq && latestReq.dayLabel) || "По расписанию";
      const timeLabel = (src && src.lessonTime) || (sp && sp.hour) || (latestReq && latestReq.hour) || "";
      const scheduleText = timeLabel ? `${dayLabel}, ${timeLabel}` : dayLabel;
      const examText = (src && src.exam) || (latestReq ? `${latestReq.exam || "ЕГЭ"} · ${latestReq.subjectName || "Подготовка"}` : "Подготовка");
      const rate = Number((src && src.rate) || (latestReq && (latestReq.counterPrice || latestReq.offerPrice)) || 0);
      const effRate = rate > 0 ? rate : Number((st && st.profile && st.profile.price) || 0);
      const lessonsDone = Math.max(
        Number((src && src.lessonsDone) || 0),
        stat ? stat.completedCnt || 0 : 0
      );
      const netPerLesson = effRate > 0
        ? (typeof calcLessonSplit === "function" ? calcLessonSplit(effRate, latestReq, TDATA).payout : Math.round(effRate * 0.94))
        : 0;
      const earnedRub = Math.max(
        Number((src && src.earnedRub) || 0),
        stat ? Number(stat.earnedRub || 0) : 0,
        lessonsDone > 0 && netPerLesson > 0 ? lessonsDone * netPerLesson : 0
      );

      out.push({
        id: id || ("stu-" + nmLower),
        name,
        exam: examText,
        isPast,
        scheduleText,
        endedLabel: (src && src.endedLabel) || (latestReq && latestReq.dayLabel ? `Последний слот: ${latestReq.dayLabel}` : "Занятия завершены"),
        lessonsDone,
        rate,
        earnedRub,
        note: String((src && src.hw) || (latestReq && latestReq.note) || "").trim(),
        activeReqId: (stat && stat.activeReqId) || (fromReq && fromReq.id) || "",
        lastReqId: String((src && src.lastReqId) || (latestReq && latestReq.id) || (stat && stat.activeReqId) || ""),
        whatsapp: (src && src.whatsapp) || (latestReq && latestReq.whatsapp) || "",
        telegram: (src && src.telegram) || (latestReq && latestReq.telegram) || "",
        maxHandle: (src && src.maxHandle) || (latestReq && latestReq.maxHandle) || ""
      });
    };

    (Array.isArray(st && st.students) ? st.students : []).forEach((s) => {
      if (s) pushStudent(s, null);
    });
    reqs.forEach((r) => {
      if (!r || !["accepted", "completed", "cancelled"].includes(r.status)) return;
      pushStudent({
        id: String(r.studentId || r.id || ""),
        name: r.studentName || "Ученик",
        exam: `${r.exam || "ЕГЭ"} · ${r.subjectName || "Подготовка"}`,
        status: r.status === "accepted" ? "active" : "past",
        rate: Number(r.counterPrice || r.offerPrice || 0),
        hw: r.note || ""
      }, r);
    });

    return out;
  }

  function renderStudentsDirectory(st, TDATA, allReqs, allStudents) {
    const list = Array.isArray(allStudents) ? allStudents : collectTutorStudents(st, allReqs);
    const currentStudents = list.filter((s) => !s.isPast);
    const pastStudents = list.filter((s) => s.isPast);
    const scope = st.studentsScope === "past" ? "past" : "current";
    const visible = scope === "past" ? pastStudents : currentStudents;
    const expandedId = String(st.expandedStudentId || "");

    const itemsHTML = visible.length
      ? `<div class="tc-stu-list">
          ${visible.map((stu) => {
            const isExpanded = expandedId === stu.id;
            const isConfirmDrop = st.confirmDropStudentKey === stu.id;
            const contacts = typeof resolveLessonContacts === "function"
              ? resolveLessonContacts(st, null, stu)
              : { entity: stu, available: null };
            const msgBar = (EGE.kit && typeof EGE.kit.messengerLinksHTML === "function" && (contacts.entity.whatsapp || contacts.entity.telegram || contacts.entity.maxHandle))
              ? EGE.kit.messengerLinksHTML({
                  entity: contacts.entity,
                  available: contacts.available,
                  message: `Здравствуйте, ${stu.name}! Пишу по занятиям на платформе Вектор.`,
                  primaryTitle: "Написать ученику",
                  iconOnly: true,
                  compact: true
                })
              : "";
            const detailHTML = isExpanded ? `<div class="tc-stu-detail" data-stu-detail="${esc(stu.id)}">
              <div class="tc-stu-meta-grid">
                <div class="tc-stu-meta-kv">
                  <span>Статус</span>
                  <b>${stu.isPast ? "Бывший ученик" : "Текущий ученик"}</b>
                </div>
                <div class="tc-stu-meta-kv">
                  <span>${stu.isPast ? "Период" : "Расписание"}</span>
                  <b>${esc(stu.isPast ? stu.endedLabel : stu.scheduleText)}</b>
                </div>
                <div class="tc-stu-meta-kv">
                  <span>Занятий</span>
                  <b class="num">${stu.lessonsDone} ${plural(stu.lessonsDone, "урок", "урока", "уроков")}</b>
                </div>
                ${stu.rate > 0 ? `<div class="tc-stu-meta-kv">
                  <span>Ставка</span>
                  <b class="num">${stu.rate.toLocaleString("ru-RU")} ₽/ч</b>
                </div>` : ""}
                ${(stu.earnedRub > 0 || stu.isPast) ? `<div class="tc-stu-meta-kv">
                  <span>Заработано</span>
                  <b class="num savings-gold-txt">${(Number(stu.earnedRub) || 0).toLocaleString("ru-RU")} ₽</b>
                </div>` : ""}
              </div>
              ${stu.note ? `<div class="tc-stu-hw">${esc(stu.note)}</div>` : ""}
              ${msgBar}
              <div class="tc-stu-detail-acts">
                <button type="button" class="btn soft sm" data-a="tc-stu-chat" data-id="${esc(stu.id)}" data-req-id="${esc(stu.lastReqId || stu.activeReqId || "")}" data-name="${esc(stu.name)}" data-exam="${esc(stu.exam)}" data-rate="${stu.rate || 0}">${icon("chat")}<span>Написать</span></button>
                ${stu.isPast
                  ? `<button type="button" class="btn ghost sm" data-a="tc-stu-restore" data-id="${esc(stu.id)}" data-name="${esc(stu.name)}">Вернуть в текущие</button>`
                  : (isConfirmDrop
                    ? `<div class="tc-sp-confirm tc-stu-drop-confirm" style="flex:1 1 100%">
                        <span class="tc-sp-confirm-label">Убрать ученика?</span>
                        <div class="tc-sp-confirm-btns">
                          <button type="button" class="btn ghost sm" data-a="tc-student-drop-cancel">Отмена</button>
                          <button type="button" class="btn bad sm" data-a="tc-student-drop-confirm" data-id="${esc(stu.id)}" data-req-id="${esc(stu.activeReqId)}" data-name="${esc(stu.name)}">Убрать</button>
                        </div>
                      </div>`
                    : `<button type="button" class="btn ghost sm tc-stu-drop-btn" data-a="tc-student-drop-ask" data-id="${esc(stu.id)}">Убрать ученика</button>`)}
              </div>
            </div>` : "";
            return `<article class="tc-stu-item${isExpanded ? " is-expanded" : ""}" data-stu-id="${esc(stu.id)}">
              <div class="tc-stu-row">
                <div class="tc-stu-ident">
                  <span class="avatar sm${stu.isPast ? " is-past" : ""}" aria-hidden="true">${esc(initials(stu.name))}</span>
                  <div class="tc-stu-head-txt">
                    <b>${esc(stu.name)}</b>
                    <span class="small muted">${esc(stu.exam)}</span>
                  </div>
                </div>
                <button type="button" class="btn ${isExpanded ? "ghost" : "soft"} sm tc-stu-more-btn" data-a="tc-stu-detail" data-id="${esc(stu.id)}" aria-expanded="${isExpanded}">${isExpanded ? "Свернуть" : "Подробнее"}</button>
              </div>
              ${detailHTML}
            </article>`;
          }).join("")}
        </div>`
      : `<div class="empty">
          <b>${scope === "past" ? "Бывших учеников пока нет" : "Текущих учеников пока нет"}</b>
          <span>${scope === "past" ? "Сюда попадают ученики, которые завершили обучение или были убраны из активного расписания." : "Подтвердите заявку во вкладке «Заявки» или запишите ученика в разделе «Календарь»."}</span>
        </div>`;

    return `<section class="stack tc-stu-dir" id="tc-students-list" aria-label="Список учеников">
      <div class="hh-seg equal tc-stu-scope-seg" role="group" aria-label="Категория учеников">
        <button type="button" data-a="tc-stu-scope" data-v="current" aria-pressed="${scope === "current"}">Текущие (${currentStudents.length})</button>
        <button type="button" data-a="tc-stu-scope" data-v="past" aria-pressed="${scope === "past"}">Бывшие (${pastStudents.length})</button>
      </div>
      ${itemsHTML}
    </section>`;
  }

  function renderCalendarTab(st, TDATA, allReqs) {
    const subView = st.studentsSubView === "list" ? "list" : "calendar";
    const allStudents = collectTutorStudents(st, allReqs);
    const modeSwitchHTML = `<div class="hh-seg equal tc-stu-mode-seg" id="tc-students-mode-seg" role="group" aria-label="Выбор режима раздела Ученики">
      <button type="button" data-a="tc-stu-view" data-v="calendar" aria-pressed="${subView === "calendar"}">${icon("cal")}<span>Календарь</span></button>
      <button type="button" data-a="tc-stu-view" data-v="list" aria-pressed="${subView === "list"}">${icon("users")}<span>Ученики (${allStudents.length})</span></button>
    </div>`;

    if (subView === "list") {
      return `<div class="stack tc-students-tab-wrap">
        ${modeSwitchHTML}
        ${renderStudentsDirectory(st, TDATA, allReqs, allStudents)}
      </div>`;
    }

    const hours = (TDATA && TDATA.HOURS) ? TDATA.HOURS : ["10:00", "11:00", "12:00", "13:00", "14:00", "15:00", "16:00", "17:00", "18:00", "19:00", "20:00"];
    const rawWeek = Number(st.calWeek);
    const weekOffset = Number.isFinite(rawWeek) ? Math.max(-12, Math.min(12, Math.trunc(rawWeek))) : 0;
    const isPastWeek = weekOffset < 0;
    const tutorTz = String((st.account && st.account.timezone) || (st.profile && st.profile.timezone) || "UTC+3").trim() || "UTC+3";
    const tutorOffsetMin = parseUtcOffsetMin(tutorTz);
    const nowInTz = new Date(Date.now() + tutorOffsetMin * 60000);
    const todayIso = `${nowInTz.getUTCFullYear()}-${String(nowInTz.getUTCMonth() + 1).padStart(2, "0")}-${String(nowInTz.getUTCDate()).padStart(2, "0")}`;
    const weekDays = (TDATA && typeof TDATA.buildWeekDays === "function")
      ? TDATA.buildWeekDays(weekOffset, todayIso)
      : DAY_LIST.map((d, i) => ({ dow: Number(d.dow), wd: d.wd, wdLong: d.full.toLowerCase(), num: 14 + i, month: "нояб.", shortLabel: `${d.wd}, ${14 + i} нояб.`, fullLabel: `${d.full.toLowerCase()}, ${14 + i} нояб.`, iso: "" }));
    const firstDay = weekDays[0] || {};
    const lastDay = weekDays[weekDays.length - 1] || firstDay;
    const weekRangeLabel = `${firstDay.num || ""} ${firstDay.month || ""} – ${lastDay.num || ""} ${lastDay.month || ""}`.trim();
    const weekTitle = weekOffset === 0
      ? "Эта неделя"
      : (weekOffset === 1
        ? "Следующая неделя"
        : (weekOffset === -1
          ? "Прошлая неделя"
          : (weekOffset < -1 ? `${Math.abs(weekOffset)} нед. назад` : `Через ${weekOffset} нед.`)));
    const activeDay = weekDays.find((d) => String(d.dow) === String(st.activeDow)) || weekDays[5] || weekDays[0];
    const isActivePast = isPastWeek || Boolean(activeDay && activeDay.iso && activeDay.iso < todayIso);
    const dowStr = String(activeDay.dow);
    const dayKeyByDow = { "1": "mon", "2": "tue", "3": "wed", "4": "thu", "5": "fri", "6": "sat", "0": "sun" };
    const scheduledReqs = allReqs.filter((r) => r.status === "accepted" || r.status === "completed");
    const uniLessonsForDay = (dayObj) => {
      if (!dayObj || !EGE.views || !EGE.views.teacherAgent || typeof EGE.views.teacherAgent.getLessonsForDay !== "function") {
        return [];
      }
      return EGE.views.teacherAgent.getLessonsForDay(dayObj.iso, dayObj.dow, weekOffset) || [];
    };
    const calEventsAll = Array.isArray(st.calEvents) ? st.calEvents.filter(Boolean) : [];
    const rtCal = (EGE.realtime && typeof EGE.realtime.getState === "function") ? EGE.realtime.getState().calendar : null;
    const cs = st.calendarSync || {};
    const busySlots = (Array.isArray(cs.busySlots) && cs.busySlots.length)
      ? cs.busySlots
      : ((rtCal && Array.isArray(rtCal.busySlots)) ? rtCal.busySlots : []);
    const gcalSourceTz = String(cs.tz || tutorTz).trim() || tutorTz;
    const gcalConnected = !!(cs.gcalConnected || busySlots.length > 0);
    const parseUniRawTime = (u) => {
      const slotK = `${String((u && u.courseId) || "")}::${String((u && u.groupName) || "")}::${String((u && u.startTime) || "")}`;
      const tMap = (st.uniTimeOverrides && typeof st.uniTimeOverrides === "object") ? st.uniTimeOverrides : {};
      const ov = tMap[u.id] || tMap[slotK];
      if (ov && typeof ov === "object" && ov.startTime && ov.endTime) {
        return { startTime: String(ov.startTime).trim(), endTime: String(ov.endTime).trim(), endNextDay: Boolean(ov.endNextDay), tz: ov.tz || "UTC+9" };
      }
      return { startTime: String(u.startTime || "14:00"), endTime: String(u.endTime || "15:30"), endNextDay: false, tz: String(u.tz || "UTC+9") };
    };
    const collectShiftedForDay = (dayObj) => {
      if (!dayObj) return { uni: [], students: [], custom: [], gcal: [] };
      const neighbors = [
        { d: buildNeighborDay(dayObj, -1), rel: -1 },
        { d: dayObj, rel: 0 },
        { d: buildNeighborDay(dayObj, 1), rel: 1 }
      ];
      const outUni = [];
      const outStu = [];
      const outCus = [];
      const outGcal = [];
      neighbors.forEach(({ d: nbDay, rel }) => {
        if (!nbDay) return;
        const nbDowStr = String(nbDay.dow);
        const nbIso = String(nbDay.iso || "");
        const nbKey = dayKeyByDow[nbDowStr] || "";
        const pushSplit = (list, base, sh, extraPrimary) => {
          if (sh.dayShift + rel === 0) {
            list.push(Object.assign({}, base, extraPrimary || {}, {
              startMin: sh.startMin,
              endMin: sh.endMin,
              fullStartMin: sh.fullStartMin,
              fullEndMin: sh.fullEndMin,
              spansNext: sh.spansNext,
              isContinuation: false,
              origDow: nbDowStr,
              origIso: nbIso,
              startTime: sh.startTime,
              endTime: sh.endTime,
              timeLabel: sh.timeLabel
            }));
          }
          if (sh.spansNext && sh.overflowEndMin > 0 && sh.dayShift + rel + 1 === 0) {
            list.push(Object.assign({}, base, extraPrimary || {}, {
              startMin: 0,
              endMin: sh.overflowEndMin,
              fullStartMin: sh.fullStartMin,
              fullEndMin: sh.fullEndMin,
              spansNext: false,
              isContinuation: true,
              origDow: nbDowStr,
              origIso: nbIso,
              startTime: "00:00",
              endTime: sh.endTime,
              timeLabel: `00:00–${sh.endTime}`
            }));
          }
        };
        uniLessonsForDay(nbDay).forEach((u) => {
          const rawT = parseUniRawTime(u);
          const sMin = parseTimeToMinutes(rawT.startTime, 14 * 60);
          const eMin = Math.max(sMin + 15, parseEndTimeToMinutes(rawT.endTime, sMin, sMin + 90, rawT.endNextDay));
          const sh = shiftRangeByTz(sMin, eMin, rawT.tz, tutorTz);
          pushSplit(outUni, { u }, sh);
        });
        scheduledReqs.filter((r) => lessonMatchesDay(r, nbDay)).forEach((r) => {
          const sp = r.schedulePlan;
          const lHour = String((sp && sp.hour) || r.hour || "14:00");
          const sMin = parseTimeToMinutes(lHour, 14 * 60);
          const eMin = r.endHour
            ? Math.max(sMin + 15, parseEndTimeToMinutes(r.endHour, sMin, sMin + 60, Boolean(r.endNextDay)))
            : sMin + (Number(r.durationMin) >= 15 ? Number(r.durationMin) : 60);
          const srcTz = r.tz || (/^tc-req-/.test(String(r.id || "")) ? "UTC+9" : tutorTz);
          const sh = shiftRangeByTz(sMin, eMin, srcTz, tutorTz);
          pushSplit(outStu, { r }, sh, { hasExplicitEnd: Boolean(r.endHour) || parseUtcOffsetMin(srcTz) !== parseUtcOffsetMin(tutorTz) });
        });
        calEventsAll.filter((ev) => calEventMatchesDay(ev, nbDay)).forEach((ev) => {
          const sMin = parseTimeToMinutes(ev.startTime, 14 * 60);
          const eMin = Math.max(sMin + 15, parseEndTimeToMinutes(ev.endTime, sMin, sMin + 60, Boolean(ev.endNextDay)));
          const sh = shiftRangeByTz(sMin, eMin, ev.tz || tutorTz, tutorTz);
          pushSplit(outCus, { ev }, sh);
        });
        if (!isPastWeek) {
          busySlots.filter((b) => String(b.day || "") === nbKey || (b.dow !== undefined && b.dow !== null && b.dow !== "" && String(b.dow) === nbDowStr)).forEach((b) => {
            const bHour = String(b.hour || "10:00");
            const sMin = parseTimeToMinutes(bHour, 10 * 60);
            const sh = shiftRangeByTz(sMin, sMin + 60, gcalSourceTz, tutorTz);
            if (sh.dayShift + rel === 0) {
              outGcal.push({ b, startMin: sh.startMin, endMin: sh.endMin, hour: sh.startTime, timeLabel: sh.timeLabel });
            }
          });
        }
      });
      return { uni: outUni, students: outStu, custom: outCus, gcal: outGcal };
    };
    const activeDayBucket = collectShiftedForDay(activeDay);
    const activeUniLessons = activeDayBucket.uni.filter((x) => !x.isContinuation).sort((a, b) => a.startMin - b.startMin);
    const activeLessons = activeDayBucket.students.filter((x) => !x.isContinuation).sort((a, b) => a.startMin - b.startMin);
    const activeCustomEvents = activeDayBucket.custom.filter((x) => !x.isContinuation).sort((a, b) => a.startMin - b.startMin);
    const busyForActiveDay = activeDayBucket.gcal;
    const totalDayLessons = activeLessons.length + activeUniLessons.length + activeCustomEvents.length;
    const dayBucketsByIdx = weekDays.map((d) => collectShiftedForDay(d));
    const countBucketPrimary = (bk) => (
      bk.uni.filter((x) => !x.isContinuation).length +
      bk.students.filter((x) => !x.isContinuation).length +
      bk.custom.filter((x) => !x.isContinuation).length
    );
    const weekCount = dayBucketsByIdx.reduce((sum, bk) => sum + countBucketPrimary(bk), 0);
    const unbookedGcal = busyForActiveDay.filter((gb) => !activeLessons.some((sl) => sl.startTime === gb.hour));

    const desktopMode = st.calDesktopMode === "list" ? "list" : "week";
    const asideCollapsed = Boolean(st.calAsideCollapsed);
    const inspectorOpen = Boolean(st.calInspectorOpen);
    const selectedEvKey = String(st.calSelectedEvent || "");
    const srcRaw = (st.calSources && typeof st.calSources === "object") ? st.calSources : {};
    const srcFilters = { uni: srcRaw.uni !== false, students: srcRaw.students !== false, custom: srcRaw.custom !== false, gcal: srcRaw.gcal !== false };

    const isDemo = isDevDemoMode();
    const ctxStore = getCtx().store;
    const isAuthed = !!(ctxStore && ctxStore.user);
    const students = Array.isArray(st.students) ? st.students : [];
    const waCfg = st.waSettings || { enabled: true, lead: "1h", leads: ["24h", "1h"], channels: ["wa", "tg", "max"], template: "Здравствуйте, {имя}! Скоро будет урок ({предмет}) — {день} в {время}." };
    const cfgChannels = normalizeChannelList(waCfg.channels);
    const cfgLeads = normalizeLeadList(waCfg.leads);
    const sampleStudent = students.find((s) => s && s.whatsapp) || students[0] || (isDemo
      ? { id: "st-alina", name: "Алина С.", exam: "ЕГЭ · Биология", lessonDay: "Воскресенье", lessonTime: "10:00", whatsapp: "+7 (914) 210-05-11", telegram: "@alina_bio" }
      : { id: "", name: "Имя ученика", exam: "ЕГЭ", lessonDay: "Воскресенье", lessonTime: "10:00", whatsapp: "", telegram: "" });
    const samplePreview = formatWaReminderText(st, sampleStudent);
    const sampleWaHref = studentWaHref(st, sampleStudent);

    const daysStripHTML = renderDaysStripHTML({
      isPastWeek,
      swipeKey: "tc",
      ariaLabel: "Дни недели и расписание занятий",
      days: weekDays.map((d, dIdx) => {
        const k = String(d.dow);
        const bk = dayBucketsByIdx[dIdx] || { uni: [], students: [], custom: [] };
        const bookedCnt = countBucketPrimary(bk);
        return {
          wd: d.wd,
          num: d.num,
          count: bookedCnt,
          isOn: k === dowStr,
          isToday: Boolean(d.iso && d.iso === todayIso),
          isPastDay: isPastWeek || Boolean(d.iso && d.iso < todayIso),
          action: "tc-day",
          dataAttrs: `data-dow="${esc(k)}"`
        };
      })
    });

    const UNI_BUILDINGS = ["КФЕН", "ГУК", "УЛК", "КТИ", "КГФ", "МИ", "ФИЯ", "Онлайн"];
    const customBuildings = Array.isArray(st.customUniBuildings) ? st.customUniBuildings : [];
    const allBuildings = UNI_BUILDINGS.concat(customBuildings.filter((b) => b && !UNI_BUILDINGS.includes(b)));
    const uniSlotKey = (u) => `${String((u && u.courseId) || "")}::${String((u && u.groupName) || "")}::${String((u && u.startTime) || "")}`;
    const parseUniVenue = (u) => {
      const ovMap = (st.uniVenueOverrides && typeof st.uniVenueOverrides === "object") ? st.uniVenueOverrides : {};
      const ov = ovMap[u.id] || ovMap[uniSlotKey(u)];
      if (ov && typeof ov === "object") {
        return {
          building: String(ov.building || "КФЕН").trim() || "КФЕН",
          room: String(ov.room || "").trim()
        };
      }
      const cleaned = String(u.room || "").replace(/^(?:аудитория|ауд\.?)\s+/i, "").trim();
      if (!cleaned) return { building: "КФЕН", room: "" };
      const m = cleaned.match(/^(КФЕН|ГУК|УЛК|КТИ|КГФ|МИ|ФИЯ|Онлайн)\b(?:\s*[·,:\-]\s*|\s+)?(.*)$/i);
      if (m) {
        return { building: m[1], room: String(m[2] || "").trim() };
      }
      return { building: "КФЕН", room: cleaned };
    };
    const capFirst = (s) => {
      const t = String(s || "").trim();
      return t ? t.charAt(0).toUpperCase() + t.slice(1) : "";
    };
    const displayUniGroup = (g) => {
      if (EGE.views && EGE.views.teacherAgent && typeof EGE.views.teacherAgent.displayGroupName === "function") {
        return EGE.views.teacherAgent.displayGroupName(g);
      }
      return String(g || "");
    };
    const UNI_TIME_PRESETS = [
      ["08:00", "09:35"],
      ["09:50", "11:25"],
      ["11:40", "13:15"],
      ["14:00", "15:35"],
      ["15:50", "17:25"],
      ["17:40", "19:15"]
    ];
    const parseUniTime = (u, shObj) => {
      const slotK = uniSlotKey(u);
      const tMap = (st.uniTimeOverrides && typeof st.uniTimeOverrides === "object") ? st.uniTimeOverrides : {};
      const ov = tMap[u.id] || tMap[slotK];
      if (shObj) {
        return { startTime: shObj.startTime, endTime: shObj.endTime };
      }
      if (ov && typeof ov === "object" && ov.startTime && ov.endTime) {
        return { startTime: String(ov.startTime).trim(), endTime: String(ov.endTime).trim() };
      }
      return { startTime: String(u.startTime || "14:00"), endTime: String(u.endTime || "15:30") };
    };
    const uniDayCardsHTML = activeUniLessons.map((uniEntry) => {
      const u = uniEntry.u;
      const venue = parseUniVenue(u);
      const effTime = parseUniTime(u, uniEntry);
      const slotKey = uniSlotKey(u);
      const cancelKey = `${u.id}::${activeDay.iso || u.dateIso || ""}`;
      const isCancelled = u.status === "cancelled" || Boolean(st.uniCancelledMap && st.uniCancelledMap[cancelKey]);
      const isCardPast = isCancelled || isActivePast;
      const isEvFocused = selectedEvKey === ("uni:" + u.id);
      const venueLabel = venue.room ? `${venue.building} · ${venue.room}` : venue.building;
      const isEditingVenue = st.editingUniVenueId === u.id;
      const isEditingTime = st.editingUniTimeId === u.id;
      const draftBldg = (isEditingVenue && st.uniVenueDraft && st.uniVenueDraft.building !== undefined) ? st.uniVenueDraft.building : venue.building;
      const draftRoom = (isEditingVenue && st.uniVenueDraft && st.uniVenueDraft.room !== undefined) ? st.uniVenueDraft.room : venue.room;
      const draftStart = (isEditingTime && st.uniTimeDraft && st.uniTimeDraft.startTime !== undefined) ? st.uniTimeDraft.startTime : effTime.startTime;
      const draftEnd = (isEditingTime && st.uniTimeDraft && st.uniTimeDraft.endTime !== undefined) ? st.uniTimeDraft.endTime : effTime.endTime;
      const statusBadge = isCancelled
        ? `<span class="chip">Отменена</span>`
        : (u.status === "rescheduled" ? `<span class="chip">Перенесена</span>` : "");
      const venueEditorHTML = isEditingVenue
        ? `<form class="tc-venue-editor" data-f="tc-uni-venue-save" data-id="${esc(u.id)}" data-slot-key="${esc(slotKey)}">
            <div class="tc-venue-chips" role="group" aria-label="Корпус СВФУ или своё место">
              ${allBuildings.map((b) => `<button type="button" class="chip-btn${draftBldg === b ? " on" : ""}" data-a="tc-uni-venue-bldg" data-bldg="${esc(b)}">${esc(b)}</button>`).join("")}
            </div>
            <div class="row" style="gap:6px;flex-wrap:wrap">
              <input class="input" type="text" name="building" data-tc="uni-venue-building" data-a="tc-uni-venue-building" value="${esc(draftBldg)}" placeholder="Корпус или своё место" style="flex:1 1 150px">
              <input class="input" type="text" name="room" data-tc="uni-venue-room" data-a="tc-uni-venue-room" value="${esc(draftRoom)}" placeholder="${draftBldg === "Онлайн" ? "Ссылка или платформа (необязательно)" : "Аудитория (напр. А-305)"}" style="flex:1 1 140px">
            </div>
            <div class="small muted">Сохранится на все занятия до конца сессии — поменять можно в любой момент.</div>
            <div class="row" style="gap:6px;flex-wrap:wrap">
              <button type="submit" class="btn sm">Сохранить</button>
              <button type="button" class="btn ghost sm" data-a="tc-uni-venue-cancel">Отмена</button>
            </div>
          </form>`
        : "";
      const timeEditorHTML = isEditingTime
        ? `<form class="tc-venue-editor tc-time-editor" data-f="tc-uni-time-save" data-id="${esc(u.id)}" data-slot-key="${esc(slotKey)}">
            <div class="tc-venue-chips" role="group" aria-label="Быстрый выбор времени пары">
              ${UNI_TIME_PRESETS.map(([sT, eT]) => `<button type="button" class="chip-btn${draftStart === sT && draftEnd === eT ? " on" : ""}" data-a="tc-uni-time-preset" data-start="${esc(sT)}" data-end="${esc(eT)}">${esc(sT)}–${esc(eT)}</button>`).join("")}
            </div>
            <div class="row" style="gap:6px;flex-wrap:wrap">
              <input class="input" type="text" name="startTime" data-tc="uni-time-start" data-a="tc-uni-time-start" value="${esc(draftStart)}" placeholder="14:00" style="flex:1 1 110px">
              <input class="input" type="text" name="endTime" data-tc="uni-time-end" data-a="tc-uni-time-end" value="${esc(draftEnd)}" placeholder="15:30" style="flex:1 1 110px">
            </div>
            <div class="row" style="gap:6px;flex-wrap:wrap">
              <button type="submit" class="btn sm">Сохранить</button>
              ${isCancelled
                ? `<button type="button" class="btn soft sm" data-a="tc-uni-lesson-restore" data-key="${esc(cancelKey)}">Восстановить пару</button>`
                : `<button type="button" class="btn danger sm" data-a="tc-uni-lesson-cancel" data-key="${esc(cancelKey)}">Отменить пару</button>`}
              <button type="button" class="btn ghost sm" data-a="tc-uni-time-cancel">Закрыть</button>
            </div>
          </form>`
        : "";
      return `<article class="study-lesson-card${isCardPast ? " is-past" : ""}${isEvFocused ? " is-focused" : ""}" data-uni-lesson="${esc(u.id)}">
        <div class="study-lesson-time-row">
          <button type="button" class="tc-time-btn${isEditingTime ? " is-open" : ""}" data-a="tc-uni-time-toggle" data-id="${esc(u.id)}" data-start="${esc(effTime.startTime)}" data-end="${esc(effTime.endTime)}" title="Изменить время пары или отменить" aria-expanded="${isEditingTime}">
            <b class="num">${esc(effTime.startTime)}–${esc(effTime.endTime)}</b>
          </button>
          <button type="button" class="tc-venue-btn${isEditingVenue ? " is-open" : ""}" data-a="tc-uni-venue-toggle" data-id="${esc(u.id)}" data-building="${esc(venue.building)}" data-room="${esc(venue.room)}" title="Изменить корпус и аудиторию" aria-expanded="${isEditingVenue}">
            <span>${esc(venueLabel)}</span>
          </button>
        </div>
        ${timeEditorHTML}${venueEditorHTML}
        <div class="study-lesson-pills">
          <span class="chip">${esc(displayUniGroup(u.groupName))}</span>
          <span class="chip">${esc(capFirst(u.kind || "практика"))}</span>
          ${statusBadge}
        </div>
        <div class="stack" style="gap:2px">
          <b>${esc(u.courseTitle)}</b>
          ${u.statusNote ? `<span class="small muted">${esc(u.statusNote)}</span>` : ""}
        </div>
        <div class="row" style="gap:6px;flex-wrap:wrap">
          <button type="button" class="btn ${isCardPast ? "ghost tc-past-chat-btn" : "soft"} sm" data-a="tc-open-group-chat" data-course="${esc(u.courseId)}" data-group="${esc(u.groupName)}">Написать группе</button>
        </div>
      </article>`;
    }).join("");

    const customDayCardsHTML = activeCustomEvents.map((cusEntry) => {
      const ev = cusEntry.ev;
      const isEvFocused = selectedEvKey === ("ev:" + ev.id);
      const isTask = ev.eventType === "task";
      const isDone = Boolean(ev.done);
      const isCardPast = isDone || isActivePast;
      return `<article class="study-lesson-card${isCardPast ? " is-past" : ""}${isEvFocused ? " is-focused" : ""}" data-cal-ev="${esc(ev.id)}">
        <div class="study-lesson-time-row">
          <b class="num" style="font-size:15px">${esc(cusEntry.startTime || ev.startTime || "14:00")}–${esc(cusEntry.endTime || ev.endTime || "15:00")}</b>
          <span class="small muted">${esc(activeDay.shortLabel)}${ev.location ? ` · ${esc(ev.location)}` : ""}</span>
        </div>
        <div class="study-lesson-pills">
          <span class="chip ${isTask ? "gold" : "accent"}">${isTask ? (isDone ? "✓ Задача выполнена" : "Задача") : "Событие"}</span>
          ${ev.weekly ? `<span class="chip">Каждую неделю</span>` : ""}
        </div>
        <div class="stack" style="gap:2px">
          <b${isDone ? ' style="text-decoration:line-through;opacity:.7"' : ""}>${esc(ev.title || "(Без названия)")}</b>
          ${ev.note ? `<span class="small muted">${esc(ev.note)}</span>` : ""}
        </div>
        ${ev.videoUrl ? `<a class="btn soft sm bid-telemost-join tc-connect-btn" href="${esc(ev.videoUrl)}" target="_blank" rel="noopener noreferrer" title="Подключиться по видеосвязи">${icon("video")}<span>Подключиться</span></a>` : ""}
        <div class="row" style="gap:6px;flex-wrap:wrap">
          ${isTask ? `<button type="button" class="btn ${isDone ? "ghost" : "confirm"} sm" data-a="tc-cal-ev-toggle" data-id="${esc(ev.id)}">${isDone ? "Вернуть в работу" : "✓ Выполнено"}</button>` : ""}
          <button type="button" class="btn ghost sm study-cancel-btn" data-a="tc-cal-ev-del" data-id="${esc(ev.id)}">Удалить</button>
        </div>
      </article>`;
    }).join("");

    const unbookedGcalHTML = !isPastWeek ? unbookedGcal.map((gcalBusy) => `<div class="tc-cal-slot is-gcal-busy">
      <div class="row" style="gap:10px;min-width:0;flex:1 1 220px;flex-wrap:wrap;align-items:center">
        <span class="tc-cal-time">${esc(gcalBusy.hour)}</span>
        <span class="badge">Занято в GCal</span>
        <span class="small">${esc(gcalBusy.summary || "Событие Google Calendar")}</span>
      </div>
      <span class="small muted">Пересчитано в ${esc(st.profile.timezone || "UTC+9")}</span>
    </div>`).join("") : "";

    const hasDayCards = Boolean(activeLessons.length || activeUniLessons.length || activeCustomEvents.length || (isActivePast ? unbookedGcalHTML : unbookedGcal.length));
    const dayLessonsHTML = (!hasDayCards && !isDemo && !isAuthed)
      ? `<div class="empty" id="tc-cal-auth-empty">
          <b>Войдите в аккаунт преподавателя</b>
          <span>После авторизации в календаре появятся подтверждённые и проведённые занятия с учениками.</span>
          <button type="button" class="btn sm" data-a="auth-modal-open">Войти или зарегистрироваться</button>
        </div>`
      : (isActivePast
        ? ((activeLessons.length || activeUniLessons.length || activeCustomEvents.length || unbookedGcalHTML)
          ? `<div class="study-day-cards">
            ${uniDayCardsHTML}
            ${customDayCardsHTML}
            ${activeLessons.map((stuEntry) => {
              const lesson = stuEntry.r;
              const sp = lesson.schedulePlan;
              const lessonHour = stuEntry.startTime;
              const lessonTimeTxt = stuEntry.hasExplicitEnd ? `${stuEntry.startTime}–${stuEntry.endTime}` : `Урок в ${lessonHour}`;
              const isWeekly = !!(sp && sp.weekly !== false);
              const rate = Number(lesson.counterPrice || lesson.offerPrice) || st.profile.price;
              const lSplit = typeof calcLessonSplit === "function"
                ? calcLessonSplit(rate, lesson, TDATA)
                : { total: rate, fee: Math.round(rate * 0.05), sbpFee: Math.round(rate * 0.01), payout: Math.max(0, rate - Math.round(rate * 0.05) - Math.round(rate * 0.01)), pct: 5, sbpPct: 1, isManual: false };
              const pay = typeof getLessonPaymentState === "function" ? getLessonPaymentState(st, lesson) : { paid: false };
              const isEvFocused = selectedEvKey === ("req:" + lesson.id);
              return `<article class="study-lesson-card is-past${isEvFocused ? " is-focused" : ""}" data-req-id="${esc(lesson.id)}">
                <div class="study-lesson-time-row">
                  <b class="num" style="font-size:15px">${esc(lessonTimeTxt)}</b>
                  <span class="small muted">${esc(activeDay.shortLabel)} · ${esc(lesson.format || "Онлайн")}</span>
                </div>
                <div class="study-lesson-pills">
                  <span class="chip tc-past-chip">✓ Проведён</span>
                  ${lSplit.isManual ? `<span class="chip tc-past-chip">Свой ученик · 1%</span>` : ""}
                  ${isWeekly ? `<span class="chip tc-past-chip">Каждую неделю</span>` : ""}
                </div>
                <div class="tutor-name-line">
                  <span class="tutor-avatar" aria-hidden="true">${esc(initials(lesson.studentName))}</span>
                  <div class="tutor-person-meta">
                    <div class="tutor-title-inline">
                      <b class="tutor-person-name">${esc(lesson.studentName)}</b>
                    </div>
                    <span class="small muted">${esc(lesson.exam || "ЕГЭ")} · ${esc(lesson.subjectName || "")} · ${rate.toLocaleString("ru-RU")} ₽/ч</span>
                  </div>
                </div>
                ${lesson.note ? `<div class="tc-req-quote">${esc(lesson.note)}</div>` : ""}
                <div class="tc-past-pay-line">${pay.paid ? `✓ Оплачено · ${rate.toLocaleString("ru-RU")} ₽` : `Не оплачено · ${rate.toLocaleString("ru-RU")} ₽`}</div>
              </article>`;
            }).join("")}
            ${unbookedGcalHTML}
          </div>`
        : `<div class="empty is-past">
            <b>На ${esc(activeDay.fullLabel)} проведённых уроков не было</b>
            <span>Листайте дни или недели влево и вправо, чтобы посмотреть историю.</span>
          </div>`)
      : ((activeLessons.length || activeUniLessons.length || activeCustomEvents.length || unbookedGcal.length)
      ? `<div class="study-day-cards">
          ${uniDayCardsHTML}
          ${customDayCardsHTML}
          ${activeLessons.map((stuEntry) => {
            const lesson = stuEntry.r;
            const sp = lesson.schedulePlan;
            const lessonHour = stuEntry.startTime;
            const lessonTimeTxt = stuEntry.hasExplicitEnd ? `${stuEntry.startTime}–${stuEntry.endTime}` : `Урок в ${lessonHour}`;
            const isWeekly = !!(sp && sp.weekly !== false);
            const rate = Number(lesson.counterPrice || lesson.offerPrice) || st.profile.price;
            const lSplit = typeof calcLessonSplit === "function"
              ? calcLessonSplit(rate, lesson, TDATA)
              : { total: rate, fee: Math.round(rate * 0.05), sbpFee: Math.round(rate * 0.01), payout: Math.max(0, rate - Math.round(rate * 0.05) - Math.round(rate * 0.01)), pct: 5, sbpPct: 1, isManual: false };
            const gcalBusy = busyForActiveDay.find((b) => b.hour === lessonHour);
            const tmUrl = typeof ensureTelemostUrl === "function" ? ensureTelemostUrl(st, lesson) : String(lesson.telemostUrl || "").trim();
            const stu = findStudentForLesson(st, lesson);
            const stuChannels = stu ? normalizeChannelList(stu.autoChannels) : [];
            const stuChBadge = stuChannels.map((cid) => (AUTO_CHANNELS.find((c) => c.id === cid) || {}).short || cid.toUpperCase()).join(" · ");
            const contacts = typeof resolveLessonContacts === "function"
              ? resolveLessonContacts(st, lesson, stu)
              : { entity: stu || { id: lesson.id, name: lesson.studentName, whatsapp: lesson.whatsapp || "", telegram: lesson.telegram || "", maxHandle: lesson.maxHandle || "" }, available: null };
            const msgBar = (EGE.kit && typeof EGE.kit.messengerLinksHTML === "function")
              ? EGE.kit.messengerLinksHTML({
                  entity: contacts.entity,
                  available: contacts.available,
                  message: `Здравствуйте, ${lesson.studentName}! Напоминаю про занятие (${lesson.subjectName}, ${activeDay.shortLabel} в ${lessonHour}) на платформе Вектор.`,
                  primaryTitle: "Написать ученику · WhatsApp",
                  iconOnly: true,
                  allowHoldAdd: true,
                  compact: true
                })
              : `<button type="button" class="btn soft sm" data-a="tc-req-msg" data-id="${esc(lesson.id)}">${icon("msg")}<span>Написать ученику</span></button>`;

            const dropKey = String((stu && stu.id) || lesson.id);
            const isConfirmDrop = st.confirmDropStudentKey === dropKey;
            const dropStudentHTML = lesson.status === "accepted"
              ? (isConfirmDrop
                ? `<div class="tc-sp-confirm tc-stu-drop-confirm">
                    <span class="tc-sp-confirm-label">Убрать ученика? Занятия будут отменены.</span>
                    <div class="tc-sp-confirm-btns">
                      <button type="button" class="btn ghost sm" data-a="tc-student-drop-cancel">Отмена</button>
                      <button type="button" class="btn bad sm" data-a="tc-student-drop-confirm" data-id="${esc(dropKey)}" data-req-id="${esc(lesson.id)}" data-name="${esc(lesson.studentName)}">Убрать</button>
                    </div>
                  </div>`
                : `<button type="button" class="btn ghost sm study-cancel-btn tc-stu-drop-btn" data-a="tc-student-drop-ask" data-id="${esc(dropKey)}">Убрать ученика</button>`)
              : "";

            const stuFoldHTML = stu ? `<details class="tc-stu-fold">
              <summary>Контакты и автоуведомления</summary>
              <div class="tc-stu-fold-body">
                <div class="row between" style="gap:6px;flex-wrap:wrap;align-items:center">
                  <button type="button" class="btn ${stu.autoNotify ? "gold" : "soft"} sm" data-a="tc-student-autonotify" data-id="${esc(stu.id)}" aria-pressed="${!!stu.autoNotify}">
                    ${icon("bell")}<span>${stu.autoNotify ? `Авто: ${esc(stuChBadge)}` : "Вкл. авто"}</span>
                  </button>
                  <div class="auto-ch-bar" role="group" aria-label="Каналы автоуведомления ученика">
                    ${AUTO_CHANNELS.map((ch) => {
                      const on = stuChannels.includes(ch.id);
                      return `<button type="button" class="auto-ch-pill${on ? " is-on" : ""}" data-a="tc-student-autochannel" data-id="${esc(stu.id)}" data-ch="${ch.id}" aria-pressed="${on}">${on ? "✓ " : ""}${esc(ch.short || ch.name)}</button>`;
                    }).join("")}
                  </div>
                </div>
                <div class="tc-two-col">
                  <fieldset class="stu-notch-field is-compact">
                    <legend><label for="st-wa-${esc(stu.id)}">Телефон (WA / MAX)</label></legend>
                    <input class="stu-notch-input num" id="st-wa-${esc(stu.id)}" data-tc-student="whatsapp" data-id="${esc(stu.id)}" value="${esc(formatPhone(stu.whatsapp || (isDemo ? "79142100511" : "")))}" maxlength="22" placeholder="+7 (914) 000-00-00">
                  </fieldset>
                  <fieldset class="stu-notch-field is-compact">
                    <legend><label for="st-tg-${esc(stu.id)}">Telegram (@ или +7)</label></legend>
                    <input class="stu-notch-input" id="st-tg-${esc(stu.id)}" data-tc-student="telegram" data-id="${esc(stu.id)}" value="${esc(formatTelegram(stu.telegram || ""))}" maxlength="36" placeholder="@login или +7...">
                  </fieldset>
                </div>
                <div class="tc-two-col">
                  <fieldset class="stu-notch-field is-compact">
                    <legend><label for="st-day-${esc(stu.id)}">День напоминания</label></legend>
                    <input class="stu-notch-input" id="st-day-${esc(stu.id)}" data-tc-student="lessonDay" data-id="${esc(stu.id)}" value="${esc(stu.lessonDay || "Воскресенье")}" maxlength="24" placeholder="Воскресенье">
                  </fieldset>
                  <fieldset class="stu-notch-field is-compact">
                    <legend><label for="st-time-${esc(stu.id)}">Время</label></legend>
                    <input class="stu-notch-input num" id="st-time-${esc(stu.id)}" data-tc-student="lessonTime" data-id="${esc(stu.id)}" value="${esc(stu.lessonTime || lessonHour)}" maxlength="12" placeholder="10:00">
                  </fieldset>
                </div>
                <button type="button" class="btn confirm sm tc-stu-remind-btn" data-a="tc-student-remind" data-id="${esc(stu.id)}">${icon("msg")}<span>Напомнить (${esc(stu.lessonDay || activeDay.wd)}, ${esc(stu.lessonTime || lessonHour)})</span></button>
              </div>
            </details>` : "";

            const isEvFocused = selectedEvKey === ("req:" + lesson.id);
            return `<article class="study-lesson-card${isEvFocused ? " is-focused" : ""}" data-req-id="${esc(lesson.id)}">
              <div class="study-lesson-time-row">
                <b class="num" style="font-size:15px">${esc(lessonTimeTxt)}</b>
                <span class="small muted">${esc(activeDay.shortLabel)} · ${esc(lesson.format || "Онлайн")}</span>
              </div>
              <div class="study-lesson-pills">
                ${lSplit.isManual ? `<span class="chip confirm">Свой ученик · 1% + 1% СБП</span>` : ""}
                ${isWeekly ? `<span class="chip accent">Каждую неделю</span>` : ""}
                <span class="bb-tbl-st is-confirmed">${lesson.status === "completed" ? "✓ Проведён" : "✓ Подтверждён"}</span>
                ${gcalBusy ? `<span class="chip bad">Конфликт GCal</span>` : ""}
              </div>
              <div class="tutor-name-line">
                <span class="tutor-avatar" aria-hidden="true">${esc(initials(lesson.studentName))}</span>
                <div class="tutor-person-meta">
                  <div class="tutor-title-inline">
                    <b class="tutor-person-name">${esc(lesson.studentName)}</b>
                  </div>
                  <span class="small muted">${esc(lesson.exam || "ЕГЭ")} · ${esc(lesson.subjectName || "")} · ${rate.toLocaleString("ru-RU")} ₽/ч${lSplit.isManual ? ` · На руки ${lSplit.payout.toLocaleString("ru-RU")} ₽ (сбор 1% + 1% СБП)` : ""}</span>
                </div>
              </div>
              ${lesson.note ? `<div class="tc-req-quote">${esc(lesson.note)}</div>` : ""}
              ${typeof renderLessonPaymentHTML === "function" ? renderLessonPaymentHTML(st, lesson, stu) : ""}
              <div class="tc-connect-row${tmUrl ? "" : " is-no-video"}">
                ${tmUrl ? `<a class="btn soft sm bid-telemost-join tc-connect-btn" href="${esc(tmUrl)}" target="_blank" rel="noopener noreferrer" title="Подключиться к видеоуроку (Яндекс Телемост)">${icon("video")}<span>Подключиться</span></a>` : ""}
                ${msgBar}
              </div>
              <div class="small muted tc-hold-hint">Удерживайте иконку, чтобы изменить контакт</div>
              ${typeof renderLessonNotifyHTML === "function" ? renderLessonNotifyHTML(st, lesson, stu) : ""}
              ${stuFoldHTML}
              ${dropStudentHTML}
            </article>`;
          }).join("")}
          ${unbookedGcalHTML}
        </div>`
      : `<div class="empty">
          <b>На ${esc(activeDay.fullLabel)} записанных учеников нет</b>
          <span>${isDemo ? "Выберите день с цифрой выше или запишите ученика вручную." : "Подтвердите заявки во вкладке «Заявки» или запишите своего ученика вручную."}</span>
          <div class="row" style="gap:8px;flex-wrap:wrap;justify-content:center">
            <button type="button" class="btn soft sm" data-a="tc-cal-open-add" data-hour="${hours[0]}">+ Записать ученика</button>
            ${!isDemo ? `<button type="button" class="btn ghost sm" data-a="tc-tab" data-tab="requests">Перейти к заявкам</button>` : ""}
          </div>
        </div>`));

    const waDrawerHTML = st.waPanelOpen ? `<div class="tc-wa-inline-panel stack" aria-label="Настройка автоуведомлений">
      <div class="tc-drawer-head">
        <div class="stack" style="gap:2px;min-width:0">
          <div class="eyebrow">WhatsApp · Telegram · MAX</div>
          <h3 class="h2">Настройка автоуведомлений</h3>
        </div>
        <button type="button" class="icon-btn sm" data-a="tc-wa-panel-toggle" aria-label="Скрыть автоуведомления">${icon("x")}</button>
      </div>
      <div class="tc-wa-master-row">
        <div class="stack" style="gap:1px;min-width:0">
          <b class="small">Автоотправка ученикам</b>
          <span class="small muted">${waCfg.enabled ? "Активна для выбранных каналов" : "Приостановлена"}</span>
        </div>
        <button type="button" class="tc-switch-pill is-master${waCfg.enabled ? " is-on" : ""}${consumeSwitchAnimClass("wa-global")}" data-a="tc-wa-global-toggle" aria-pressed="${!!waCfg.enabled}"><i class="tc-switch-track" aria-hidden="true"></i><span>${waCfg.enabled ? "Вкл" : "Выкл"}</span></button>
      </div>
      <div class="stack" style="gap:6px">
        <span class="small muted">Каналы автоматической отправки:</span>
        <div class="tc-ch-3grid" role="group" aria-label="Каналы автоуведомлений">
          ${AUTO_CHANNELS.map((ch) => {
            const on = cfgChannels.includes(ch.id);
            return `<button type="button" class="auto-ch-pill${on ? " is-on" : ""}" data-a="tc-wa-channel" data-ch="${ch.id}" aria-pressed="${on}">${on ? "✓ " : ""}${esc(ch.name)}</button>`;
          }).join("")}
        </div>
      </div>
      <div class="stack" style="gap:6px">
        <span class="small muted">Когда автоматически писать ученику:</span>
        <div class="tc-lead-pills" role="group" aria-label="Когда автоматически писать">
          ${WA_LEAD_OPTIONS.map((o) => {
            const on = cfgLeads.includes(o.id);
            return `<button type="button" class="tc-lead-pill${on ? " is-on" : ""}" data-a="tc-wa-lead" data-v="${esc(o.id)}" aria-pressed="${on}">${esc(o.label)}</button>`;
          }).join("")}
        </div>
      </div>
      <div class="stack" style="gap:4px">
        <fieldset class="stu-notch-field is-textarea">
          <legend><label for="tc-wa-tpl">Текст напоминания</label></legend>
          <textarea class="stu-notch-textarea" id="tc-wa-tpl" data-tc="waTemplate" rows="3" maxlength="260">${esc(waCfg.template || "")}</textarea>
        </fieldset>
        <span class="small muted">Переменные: <code>{имя}</code>, <code>{предмет}</code>, <code>{день}</code>, <code>{время}</code></span>
      </div>
      <div class="tc-template-card">
        <div class="stack" style="gap:8px">
          <b class="small">Пример (${esc(sampleStudent.name)} · ${esc(sampleStudent.lessonDay || "Воскресенье")}, ${esc(sampleStudent.lessonTime || "10:00")})</b>
          <div class="tc-template-body">${esc(samplePreview)}</div>
          ${sampleWaHref
            ? `<a class="btn confirm sm" href="${esc(sampleWaHref)}" target="_blank" rel="noopener" style="width:100%;justify-content:center">${icon("send")}<span>Тест в WhatsApp</span></a>`
            : `<span class="small muted">Добавьте ученика с номером телефона, чтобы протестировать отправку в WhatsApp.</span>`}
        </div>
      </div>
      <details class="tc-stu-fold">
        <summary>Быстрые шаблоны ответов</summary>
        <div class="tc-stu-fold-body">
          ${QUICK_TEMPLATES.map((tpl) => {
            const text = tpl.build(st.profile);
            return `<div class="tc-template-card">
              <div class="row between" style="gap:8px;flex-wrap:wrap">
                <b class="small">${esc(tpl.title)}</b>
                <button type="button" class="btn soft sm" data-a="tc-copy-tpl" data-id="${esc(tpl.id)}">Копировать</button>
              </div>
              <div class="tc-template-body">${esc(text)}</div>
            </div>`;
          }).join("")}
        </div>
      </details>
    </div>` : "";

    const busyIsoSet = new Set();
    const gcalCols = weekDays.map((d, dIdx) => {
      const dDowStr = String(d.dow);
      const dIsPast = isPastWeek || Boolean(d.iso && d.iso < todayIso);
      const dIsToday = Boolean(d.iso && d.iso === todayIso);
      const dIsSelected = dDowStr === dowStr;
      const bk = dayBucketsByIdx[dIdx] || { uni: [], students: [], custom: [], gcal: [] };
      const totalCnt = countBucketPrimary(bk);
      if (totalCnt > 0 && d.iso) busyIsoSet.add(String(d.iso));

      const rawEvents = [];
      if (srcFilters.uni) {
        bk.uni.forEach(({ u, startMin, endMin, fullStartMin, fullEndMin, spansNext, isContinuation, origDow, origIso, timeLabel }) => {
          const venue = parseUniVenue(u);
          const venueLabel = venue.room ? `${venue.building} · ${venue.room}` : venue.building;
          const cancelKey = `${u.id}::${origIso || d.iso || u.dateIso || ""}`;
          const isCancelled = u.status === "cancelled" || Boolean(st.uniCancelledMap && st.uniCancelledMap[cancelKey]);
          rawEvents.push({
            kind: "uni",
            key: `uni:${u.id}`,
            slotKey: uniSlotKey(u),
            startMin,
            endMin,
            fullStartMin,
            fullEndMin,
            spansNext: Boolean(spansNext),
            fromPrev: Boolean(isContinuation),
            origDow,
            origIso,
            timeLabel,
            title: u.courseTitle || u.topic || "Занятие",
            meta: [displayUniGroup(u.groupName), venueLabel].filter(Boolean).join(" · "),
            venueLabel,
            uniNote: String(u.statusNote || u.topic || "").trim(),
            isPast: dIsPast,
            isCancelled,
            hasConflict: false
          });
        });
      }
      if (srcFilters.students) {
        bk.students.forEach(({ r, startMin, endMin, fullStartMin, fullEndMin, spansNext, isContinuation, origDow, origIso, startTime, timeLabel }) => {
          const hasConflict = Boolean(!dIsPast && !isContinuation && bk.gcal.some((gb) => gb.hour === startTime));
          rawEvents.push({
            kind: "student",
            key: `req:${r.id}`,
            color: r.color || "blue",
            startMin,
            endMin,
            fullStartMin,
            fullEndMin,
            spansNext: Boolean(spansNext),
            fromPrev: Boolean(isContinuation),
            origDow,
            origIso,
            timeLabel,
            title: r.studentName || "Ученик",
            meta: [r.subjectName || r.exam || "Урок", r.format || ""].filter(Boolean).join(" · "),
            isPast: dIsPast || r.status === "completed",
            isCancelled: false,
            hasConflict
          });
        });
      }
      if (srcFilters.custom) {
        bk.custom.forEach(({ ev, startMin, endMin, fullStartMin, fullEndMin, spansNext, isContinuation, origDow, origIso, timeLabel }) => {
          rawEvents.push({
            kind: "custom",
            key: `ev:${ev.id}`,
            color: ev.color || "blue",
            isTask: ev.eventType === "task",
            isDone: Boolean(ev.done),
            startMin,
            endMin,
            fullStartMin,
            fullEndMin,
            spansNext: Boolean(spansNext),
            fromPrev: Boolean(isContinuation),
            origDow,
            origIso,
            timeLabel,
            title: ev.title || "(Без названия)",
            meta: [ev.location || "", ev.note || ""].filter(Boolean).join(" · "),
            isPast: dIsPast,
            isCancelled: false,
            hasConflict: false
          });
        });
      }
      if (srcFilters.gcal && !isPastWeek) {
        bk.gcal.forEach(({ b, startMin, endMin, hour }) => {
          if (bk.students.some((sl) => sl.startTime === hour)) return;
          rawEvents.push({
            kind: "gcal",
            key: `gcal:${dDowStr}:${hour}`,
            startMin,
            endMin,
            timeLabel: hour,
            title: b.summary || "Занято в GCal",
            meta: "Google Calendar",
            isPast: dIsPast,
            isCancelled: false,
            hasConflict: false
          });
        });
      }

      return {
        day: d,
        dowStr: dDowStr,
        totalCnt,
        isPast: dIsPast,
        isToday: dIsToday,
        isSelected: dIsSelected,
        events: layoutOverlapEvents(rawEvents)
      };
    });

    const draftState = (st.calAddDraft && typeof st.calAddDraft === "object") ? st.calAddDraft : {};
    const draftType = ["lesson", "event", "task"].includes(draftState.type) ? draftState.type : "lesson";
    const draftColor = ["blue", "amber", "green", "purple", "rose"].includes(draftState.color) ? draftState.color : "blue";
    const draftStartMin = snapToQuarter(parseTimeToMinutes(st.calAddHour || "14:00", 14 * 60));
    const draftEndRaw = parseEndTimeToMinutes(st.calAddEndHour, draftStartMin, Math.min(MAX_END_MIN, draftStartMin + 60), false);
    const draftEndMin = Math.min(Math.min(MAX_END_MIN, draftStartMin + 24 * 60), Math.max(draftStartMin + 15, snapToQuarterRange(draftEndRaw, MAX_END_MIN)));

    const startHour = 0;
    const endHour = 24;
    const HOUR_H = 60;
    const gridHours = [];
    for (let hh = startHour; hh < endHour; hh++) {
      gridHours.push(`${String(hh).padStart(2, "0")}:00`);
    }
    const gridTotalH = gridHours.length * HOUR_H;
    const nowMin = nowInTz.getUTCHours() * 60 + nowInTz.getUTCMinutes();
    const showNowLine = nowMin >= 0 && nowMin <= 24 * 60;
    const nowTopPx = Math.round((nowMin / 60) * HOUR_H);
    const draftStartStr = formatMinutesToHHMM(draftStartMin);
    const draftEndStr = formatEndValue(draftEndMin);
    const draftOverflowMin = Math.max(0, draftEndMin - 1440);
    const draftDay1EndMin = Math.min(1440, draftEndMin);
    const draftTopPx = Math.max(0, Math.round((draftStartMin / 60) * HOUR_H));
    const draftHeightPx = Math.max(15, Math.round(((draftDay1EndMin - draftStartMin) / 60) * HOUR_H) - 1);
    const draftNextHeightPx = draftOverflowMin > 0 ? Math.max(15, Math.round((draftOverflowMin / 60) * HOUR_H) - 1) : 0;
    const draftNextDay = buildNeighborDay({ dow: Number(dowStr), iso: st.calAddDayIso || activeDay.iso || "" }, 1);
    const draftNextDowStr = draftNextDay ? String(draftNextDay.dow) : "";
    const draftNextIso = draftNextDay ? String(draftNextDay.iso || "") : "";
    const activeColIdx = Math.max(0, weekDays.findIndex((wd) => String(wd.dow) === dowStr));
    const monthHeading = formatWeekMonthHeading(weekDays);
    const miniAnchorIso = String((weekDays[3] && weekDays[3].iso) || (weekDays[0] && weekDays[0].iso) || todayIso);
    const miniModel = buildMiniMonthModel(miniAnchorIso, weekDays, todayIso, String(activeDay.iso || ""), busyIsoSet);

    const gcalTopbarHTML = `<div class="tc-gcal-topbar" role="toolbar" aria-label="Управление календарём недели">
      <div class="tc-gcal-tb-left">
        <button type="button" class="icon-btn sm tc-gcal-aside-btn" data-a="tc-gcal-aside-toggle" aria-pressed="${!asideCollapsed}" title="${asideCollapsed ? "Показать боковую панель календаря" : "Скрыть боковую панель календаря"}">${icon("cal")}</button>
        <button type="button" class="btn ghost sm tc-gcal-today-btn" data-a="tc-cal-week" data-w="0" data-today="1">Сегодня</button>
        <div class="tc-gcal-nav-pair">
          <button type="button" class="icon-btn sm" data-a="tc-cal-week-step" data-delta="-1" aria-label="Предыдущая неделя" title="Прошлая неделя">‹</button>
          <button type="button" class="icon-btn sm" data-a="tc-cal-week-step" data-delta="1" aria-label="Следующая неделя" title="Следующая неделя">›</button>
        </div>
        <h2 class="tc-gcal-month-title">${esc(monthHeading)}</h2>
        <span class="chip tc-gcal-week-chip">${esc(weekTitle)} · ${weekCount}</span>
      </div>
      <div class="tc-gcal-tb-right">
        <button type="button" class="btn soft sm" data-a="tc-cal-open-add" data-hour="${hours[0]}">+ Записать</button>
        <button type="button" class="btn ${st.waPanelOpen ? "confirm" : "ghost"} sm" data-a="tc-wa-panel-toggle" aria-pressed="${!!st.waPanelOpen}">${icon("bell")}<span>Уведомления</span><i class="tc-status-dot${waCfg.enabled ? " is-on" : ""}" aria-hidden="true"></i></button>
        <button type="button" class="btn ghost sm" data-a="tc-cal-import-modal">${gcalConnected ? "✓ Google / Apple" : "Google / Apple"}</button>
        <div class="hh-seg tc-gcal-view-seg" role="group" aria-label="Вид календаря">
          <button type="button" data-a="tc-gcal-view" data-v="week" aria-pressed="${desktopMode === "week"}">Неделя</button>
          <button type="button" data-a="tc-gcal-view" data-v="list" aria-pressed="${desktopMode === "list"}">Список</button>
        </div>
      </div>
    </div>`;

    const miniMonthHTML = renderMiniMonthHTML({
      miniModel,
      wdLabels: GCAL_MINI_WD,
      stepAction: "tc-cal-week-step",
      jumpAction: "tc-cal-jump-iso"
    });

    const calFiltersHTML = `<div class="tc-gcal-sources" aria-label="Мои календари">
      <div class="tc-gcal-sources-title">Мои календари</div>
      <button type="button" class="tc-gcal-src-btn is-uni${srcFilters.uni ? " is-on" : ""}" data-a="tc-gcal-filter" data-src="uni" aria-pressed="${srcFilters.uni}">
        <span class="tc-gcal-src-box" aria-hidden="true">${srcFilters.uni ? "✓" : ""}</span>
        <span>Пары и курсы</span>
      </button>
      <button type="button" class="tc-gcal-src-btn is-student${srcFilters.students ? " is-on" : ""}" data-a="tc-gcal-filter" data-src="students" aria-pressed="${srcFilters.students}">
        <span class="tc-gcal-src-box" aria-hidden="true">${srcFilters.students ? "✓" : ""}</span>
        <span>Мои ученики</span>
      </button>
      <button type="button" class="tc-gcal-src-btn is-custom${srcFilters.custom ? " is-on" : ""}" data-a="tc-gcal-filter" data-src="custom" aria-pressed="${srcFilters.custom}">
        <span class="tc-gcal-src-box" aria-hidden="true">${srcFilters.custom ? "✓" : ""}</span>
        <span>События и задачи</span>
      </button>
      <button type="button" class="tc-gcal-src-btn is-gcal${srcFilters.gcal ? " is-on" : ""}" data-a="tc-gcal-filter" data-src="gcal" aria-pressed="${srcFilters.gcal}">
        <span class="tc-gcal-src-box" aria-hidden="true">${srcFilters.gcal ? "✓" : ""}</span>
        <span>Google / Apple</span>
      </button>
    </div>`;

    const calAddPopoverHTML = st.calAddOpen ? (() => {
      const editKey = String(draftState.editKey || "").trim();
      const isEditReq = editKey.startsWith("req:");
      const isEditEv = editKey.startsWith("ev:");
      const isEditUni = editKey.startsWith("uni:");
      const popSide = activeColIdx >= 3 ? "left" : "right";
      const calOwnerName = String((st.account && st.account.name) || (st.profile && st.profile.name) || "Мой календарь").trim() || "Мой календарь";
      const activeStudents = allStudents.filter((s) => !s.isPast);
      const pickerPool = activeStudents.length ? activeStudents : allStudents;
      const quickLimit = pickerPool.length > 3 ? 3 : 2;
      let quickStudents = pickerPool.slice(0, quickLimit);
      const curTitleTrim = String(draftState.title || "").trim();
      const matchedInPool = curTitleTrim ? pickerPool.find((s) => s.name === curTitleTrim) : null;
      if (matchedInPool && !quickStudents.some((s) => s.name === matchedInPool.name)) {
        quickStudents = quickStudents.slice(0, Math.max(0, quickLimit - 1)).concat([matchedInPool]);
      }
      const hasMoreStudents = pickerPool.length > quickStudents.length;
      const pickerOpen = Boolean(draftState.studentPickerOpen && hasMoreStudents);
      const pickerQ = String(draftState.studentPickerQ || "").trim().toLowerCase();
      const baseRate = draftState.offerPrice != null && Number.isFinite(Number(draftState.offerPrice))
        ? Math.max(0, Math.round(Number(draftState.offerPrice)))
        : (Number((st.profile && st.profile.price) || 1200) || 1200);
      const feeOne = Math.round(baseRate * 0.01);
      const net98 = Math.max(0, baseRate - feeOne * 2);
      const shouldAnimatePop = Boolean(draftState._entering);
      if (draftState._entering) draftState._entering = false;
      const isDesktopPop = typeof window === "undefined" || !window.innerWidth || window.innerWidth > 899;
      const savedPos = isDesktopPop ? _savedPopPos : null;
      const popStyle = savedPos ? `position:fixed;left:${savedPos.left}px;top:${savedPos.top}px;right:auto` : "";
      const popTabs = [
        { id: "lesson", label: "Занятие", action: "tc-cal-add-type" },
        { id: "event", label: "Событие", action: "tc-cal-add-type" },
        { id: "task", label: "Задача", action: "tc-cal-add-type" }
      ];
      const footerLeftHTML = isEditReq
        ? `<button type="button" class="btn ghost sm tc-gcal-pop-del" data-a="tc-cal-req-del" data-id="${esc(editKey.slice(4))}">${icon("trash")}<span>Удалить</span></button>`
        : (isEditEv
          ? `<button type="button" class="btn ghost sm tc-gcal-pop-del" data-a="tc-cal-ev-del" data-id="${esc(editKey.slice(3))}">${icon("trash")}<span>Удалить</span></button>`
          : (isEditUni
            ? (draftState.uniCancelled
              ? `<button type="button" class="btn ghost sm" data-a="tc-uni-lesson-restore" data-key="${esc(draftState.uniCancelKey || "")}">Восстановить</button>`
              : `<button type="button" class="btn ghost sm tc-gcal-pop-del" data-a="tc-uni-lesson-cancel" data-key="${esc(draftState.uniCancelKey || "")}">${icon("trash")}<span>Отменить пару</span></button>`)
            : ""));
      return renderGcalAddPopoverHTML({
        editKey,
        footerLeftHTML,
        popSide,
        animateOpen: shouldAnimatePop,
        popStyle,
        popDragged: Boolean(savedPos && savedPos.dragged),
        savedTelemostUrl: String(st.savedTelemostUrl || "").trim(),
        closeAction: "tc-cal-close-add",
        formAction: "tc-cal-add",
        inputDataAttr: "data-tc",
        titleName: draftType === "lesson" ? "studentName" : "title",
        titleValue: draftState.title || "",
        titleRequired: draftType === "lesson",
        titleMaxLen: draftType === "lesson" ? 60 : 80,
        titlePlaceholder: draftType === "lesson" ? "Добавьте имя ученика" : (draftType === "task" ? "Добавьте задачу" : "Добавьте название"),
        activeTab: draftType,
        tabs: popTabs,
        dateHTML: `${esc(capFirstStr(activeDay.fullLabel || activeDay.shortLabel))} <span class="sr">(${esc(activeDay.shortLabel)})</span>`,
        startStr: draftStartStr,
        endStr: draftEndStr,
        tzLabel: tutorTz,
        weekly: Boolean(draftState.weekly),
        repeatAction: "tc-cal-add-repeat",
        extraRowsAfterTimeHTML: draftType === "lesson" && pickerPool.length ? `<div class="tc-gcal-pop-row">
              <span class="tc-gcal-pop-ico" aria-hidden="true">${icon("users")}</span>
              <div class="tc-gcal-pop-cell">
                <div class="tc-gcal-pop-chips" aria-label="Быстрый выбор ученика">
                  ${quickStudents.map((qs) => `<button type="button" class="chip-btn${draftState.title === qs.name ? " on" : ""}" data-a="tc-cal-add-student-pick" data-name="${esc(qs.name)}">${esc(qs.name)}</button>`).join("")}
                  ${hasMoreStudents ? `<button type="button" class="chip-btn tc-gcal-student-pick-btn${pickerOpen ? " is-open" : ""}" data-a="tc-cal-add-student-more" aria-expanded="${pickerOpen ? "true" : "false"}">${pickerOpen ? "Скрыть" : "Выбрать"}</button>` : ""}
                </div>
                ${pickerOpen ? `<div class="tc-gcal-student-picker" id="tc-gcal-student-picker" role="listbox" aria-label="Выбор ученика">
                  ${pickerPool.length > 4 ? `<input type="search" class="tc-gcal-student-q" data-tc="calAddStudentQ" value="${esc(draftState.studentPickerQ || "")}" placeholder="Поиск ученика..." autocomplete="off">` : ""}
                  <div class="tc-gcal-student-list">
                    ${pickerPool.map((s) => {
                      const hay = `${s.name} ${s.exam || ""}`.toLowerCase();
                      const isSel = draftState.title === s.name;
                      const isHidden = Boolean(pickerQ && !hay.includes(pickerQ));
                      const metaTxt = [s.exam, s.rate > 0 ? `${Number(s.rate).toLocaleString("ru-RU")} ₽/ч` : ""].filter(Boolean).join(" · ");
                      return `<button type="button" class="tc-gcal-student-opt${isSel ? " is-active" : ""}" data-a="tc-cal-add-student-pick" data-name="${esc(s.name)}" data-q="${esc(hay)}" role="option" aria-selected="${isSel ? "true" : "false"}"${isHidden ? " hidden" : ""}>
                        <span class="tc-gcal-student-av" aria-hidden="true">${esc(initials(s.name))}</span>
                        <span class="tc-gcal-student-copy">
                          <span class="tc-gcal-student-name">${esc(s.name)}</span>
                          ${metaTxt ? `<span class="tc-gcal-student-meta">${esc(metaTxt)}</span>` : ""}
                        </span>
                        ${isSel ? `<span class="tc-gcal-student-chk" aria-hidden="true">✓</span>` : ""}
                      </button>`;
                    }).join("")}
                  </div>
                </div>` : ""}
              </div>
            </div>` : "",
        videoValue: draftState.videoUrl || "",
        telemostAction: "tc-cal-add-telemost",
        locationValue: draftState.location || "",
        locationPlaceholder: "Место или аудитория",
        locationChoices: ["Онлайн", "КФЕН", "ГУК"],
        locationPickAction: "tc-cal-add-loc-pick",
        noteValue: draftState.note || "",
        notePlaceholder: draftType === "lesson" ? "Добавить тему или ДЗ" : "Добавить описание",
        ownerName: calOwnerName,
        color: draftColor,
        colorAction: "tc-cal-add-color",
        ownerFooterHTML: draftType === "lesson" ? `<div class="tc-gcal-price-line">
                  <label class="tc-gcal-pop-sub" for="tc-add-price">Ставка ₽/ч:</label>
                  <span class="tc-gcal-price-wrap">
                    <input class="num tc-gcal-price-inp" id="tc-add-price" name="offerPrice" data-a="tc-add-price" type="number" min="500" max="15000" step="50" value="${baseRate}">
                    <span class="tc-gcal-price-spin">
                      <button type="button" class="tc-gcal-spin-btn" data-a="tc-add-price-step" data-delta="50" aria-label="Увеличить ставку на 50 ₽" title="+50 ₽"><svg viewBox="0 0 12 8" width="9" height="6" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 5.8 6 2.2l3.5 3.6"/></svg></button>
                      <button type="button" class="tc-gcal-spin-btn" data-a="tc-add-price-step" data-delta="-50" aria-label="Уменьшить ставку на 50 ₽" title="−50 ₽"><svg viewBox="0 0 12 8" width="9" height="6" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 2.2 6 5.8l3.5-3.6"/></svg></button>
                    </span>
                  </span>
                  <span class="tc-gcal-pop-sub" id="tc-add-fee-note">На руки 98%: <b class="num" style="color:var(--confirm)">${net98.toLocaleString("ru-RU")} ₽</b> · сбор 1% + 1% СБП (${(feeOne * 2).toLocaleString("ru-RU")} ₽)</span>
                </div>` : `<div class="tc-gcal-pop-sub">Занят · Напоминание за 30 минут</div>`
      });
    })() : "";

    const gcalDesktopHTML = renderGcalWeekGridHTML({
      id: "tc-gcal-week",
      asideHTML: `${miniMonthHTML}\n        ${calFiltersHTML}`,
      cols: gcalCols,
      gridHours,
      gridTotalH,
      hourH: HOUR_H,
      startHour,
      endHour,
      tzOptions: TZ_OPTIONS,
      activeTz: tutorTz,
      tzDataAttr: "data-tc",
      dayHeaderAction: "tc-day",
      dayHeaderAttrsFn: (col) => `data-dow="${esc(col.dowStr)}" data-inspect="1"`,
      cellAction: "tc-cal-open-add",
      showNowLine,
      nowTopPx,
      draft: (st.calAddOpen && !String((draftState && draftState.editKey) || "")) ? {
        title: String(draftState.title || "").trim(),
        startStr: draftStartStr,
        endStr: draftEndStr,
        timeLabel: `${draftStartStr} – ${formatEndLabel(draftEndMin)}`,
        topPx: draftTopPx,
        heightPx: draftHeightPx,
        overflowEndMin: draftOverflowMin,
        nextHeightPx: draftNextHeightPx,
        nextEndStr: formatMinutesToHHMM(draftOverflowMin),
        color: draftColor
      } : null,
      isDraftColFn: (col) => col.dowStr === dowStr && (!st.calAddDayIso || !col.day.iso || String(st.calAddDayIso) === String(col.day.iso)),
      isDraftNextColFn: (col) => Boolean(draftOverflowMin > 0 && draftNextDay && ((draftNextIso && col.day.iso && String(draftNextIso) === String(col.day.iso)) || (!draftNextIso && col.dowStr === draftNextDowStr))),
      selectedEvKey,
      eventAction: "tc-gcal-select",
      eventAttrsFn: (col, ev) => `data-dow="${esc(ev.origDow || col.dowStr)}" data-ev-key="${esc(ev.key)}" data-ev-kind="${esc(ev.kind)}" data-start-min="${ev.fullStartMin != null ? ev.fullStartMin : ev.startMin}" data-end-min="${ev.fullEndMin != null ? ev.fullEndMin : ev.endMin}" data-ev-part="${ev.fromPrev ? "cont" : (ev.spansNext ? "start" : "single")}" data-ev-iso="${esc(ev.origIso || (col.day && col.day.iso) || "")}"${ev.slotKey ? ` data-slot-key="${esc(ev.slotKey)}"` : ""}${ev.kind === "uni" ? ` data-ev-title="${esc(ev.title || "")}" data-ev-loc="${esc(ev.venueLabel || "")}" data-ev-note="${esc(ev.uniNote || "")}"` : ""}`,
      canResizeFn: (ev) => ev.kind !== "gcal"
    });

    if (desktopMode === "week") {
      scheduleRestoreGcalScroll(st.calAddOpen);
    }

    return `<div class="stack tc-students-tab-wrap">
      ${modeSwitchHTML}
      <section class="stack study-cal-card tc-cal-mode-${desktopMode}" id="tc-week-strip">
      ${gcalTopbarHTML}

      <div class="tc-cal-mobile-head">
        <div class="tc-cal-toolbar">
          <button type="button" class="btn soft sm" data-a="tc-cal-open-add" data-hour="${hours[0]}">+ Записать ученика</button>
          <button type="button" class="btn ${st.waPanelOpen ? "confirm" : "ghost"} sm" data-a="tc-wa-panel-toggle" aria-pressed="${!!st.waPanelOpen}">${icon("bell")}<span>Уведомления</span><i class="tc-status-dot${waCfg.enabled ? " is-on" : ""}" aria-hidden="true"></i></button>
          <button type="button" class="btn ghost sm" data-a="tc-cal-import-modal">${gcalConnected ? "✓ Google / Apple" : "Google / Apple"}</button>
        </div>

        ${renderWeekNavHTML({
          isPastWeek,
          ariaLabel: "Неделя календаря",
          stepAction: "tc-cal-week-step",
          resetAction: "tc-cal-week",
          weekTitle,
          weekRange: weekRangeLabel
        })}

        ${daysStripHTML}
      </div>

      ${waDrawerHTML}

      ${st.calImportOpen ? (() => {
        const feedPath = cs.icsUrl || (rtCal && rtCal.icsUrl) || `/api/calendar/${encodeURIComponent(getTutorSlug(st))}.ics`;
        const originHost = (typeof location !== "undefined" && location.origin && location.origin !== "null") ? location.origin : "";
        const fullFeedUrl = /^https?:\/\//i.test(feedPath) ? feedPath : (originHost ? originHost + feedPath : feedPath);
        const googleSubUrl = cs.googleSubscribeUrl || (rtCal && rtCal.googleSubscribeUrl) || ("https://calendar.google.com/calendar/u/0/r?cid=" + encodeURIComponent(fullFeedUrl));
        const appleWebcalUrl = (rtCal && rtCal.webcalUrl) || fullFeedUrl.replace(/^https?:\/\//i, "webcal://");
        return `<form class="card stack tc-sync-card" data-f="tc-cal-import">
          <div class="tc-drawer-head">
            <div class="stack" style="gap:2px;min-width:0">
              <b>Синхронизация календаря</b>
              ${gcalConnected
                ? `<span class="tc-sync-status is-on">✓ Подключён · ${busySlots.length} ${plural(busySlots.length, "слот", "слота", "слотов")} · ${esc(tutorTz)}</span>`
                : `<span class="tc-sync-status">Часовой пояс: ${esc(tutorTz)}</span>`}
            </div>
            <button type="button" class="icon-btn sm" data-a="tc-cal-import-close" aria-label="Закрыть">${icon("x")}</button>
          </div>
          <div class="tc-sync-sec">
            <div class="tc-sync-sec-lbl">Мои уроки → в внешний календарь</div>
            <div class="tc-sync-apps">
              <a class="tc-sync-app-btn is-google" href="${esc(googleSubUrl)}" target="_blank" rel="noopener noreferrer">${icon("cal")}<span>Google</span></a>
              <a class="tc-sync-app-btn is-apple" href="${esc(appleWebcalUrl)}">${icon("cal")}<span>Apple</span></a>
              <button type="button" class="tc-sync-app-btn" data-a="tc-cal-copy-ics" data-url="${esc(fullFeedUrl)}">${icon("link")}<span>Ссылка .ics</span></button>
            </div>
          </div>
          <div class="tc-sync-sec">
            <div class="tc-sync-sec-lbl">Занятые часы → сюда (скрыть слоты)</div>
            <input class="input tc-sync-url-inp" id="tc-ics-url" name="icsUrl" type="url" value="${esc(st.calImportUrl || "")}" placeholder="Ссылка .ics из Google, Apple или Яндекса" autocomplete="off">
            <div class="tc-sync-actions-row">
              <label class="btn soft sm" for="tc-ics-file" style="cursor:pointer;justify-content:center">${icon("upload")}<span>Файл .ics</span></label>
              <input type="file" id="tc-ics-file" accept=".ics,text/calendar" data-tc-ics-file="1" class="sr">
              <button type="submit" class="btn primary sm" style="justify-content:center">${icon("check")}<span>Подключить</span></button>
            </div>
            <details class="tc-sync-manual">
              <summary>Вставить код .ics вручную</summary>
              <textarea class="textarea mono tc-ics-area" id="tc-ics-text" name="icsText" rows="3" placeholder="BEGIN:VCALENDAR...">${esc(st.calImportDraft || "")}</textarea>
            </details>
          </div>
          ${(isDemo || gcalConnected) ? `<div class="tc-sync-foot-links">
            ${isDemo ? `<button type="button" class="tc-gcal-link-btn" data-a="tc-cal-import-sample">Попробовать демо GCal</button>` : `<span></span>`}
            ${gcalConnected ? `<button type="button" class="tc-gcal-link-btn is-bad" data-a="tc-cal-import-clear">Отключить синхронизацию</button>` : ""}
          </div>` : ""}
        </form>`;
      })() : ""}

      ${calAddPopoverHTML}

      ${(() => {
        const gcalApi = EGE.gcal;
        if (gcalApi && typeof gcalApi.bindGcalInspectorResizer === "function") gcalApi.bindGcalInspectorResizer();
        const inspectorW = (gcalApi && typeof gcalApi.readInspectorWidth === "function") ? gcalApi.readInspectorWidth() : 340;
        const resizerHTML = (gcalApi && typeof gcalApi.renderGcalResizerHTML === "function") ? gcalApi.renderGcalResizerHTML("tc-gcal-inspector-close") : "";
        return `<div class="tc-gcal-shell is-mode-${desktopMode}${inspectorOpen ? " has-inspector" : ""}${asideCollapsed ? " is-aside-collapsed" : ""}" style="--gcal-inspector-w:${inspectorW}px">
        ${gcalDesktopHTML}
        ${resizerHTML}
        <div class="tc-gcal-inspector-wrap">`;
      })()}
          <div class="study-day-panel${isActivePast ? " is-past-week" : ""}">
            <div class="row between" style="gap:8px;flex-wrap:wrap;align-items:center">
              <b>${esc(activeDay.fullLabel)}</b>
              <div class="row" style="gap:6px;align-items:center">
                ${isActivePast ? `<span class="chip tc-past-chip">${isPastWeek ? "Прошедшая неделя" : "Прошедший день"}</span>` : ""}
                <span class="chip num">${totalDayLessons} ${plural(totalDayLessons, "урок", "урока", "уроков")}</span>
                <button type="button" class="icon-btn sm tc-gcal-inspector-close" data-a="tc-gcal-inspector-close" aria-label="Закрыть панель дня">${icon("x")}</button>
              </div>
            </div>
            ${dayLessonsHTML}
          </div>
        </div>
      </div>
    </section>
    </div>`;
  }

  function formatWaReminderText(st, student) {
    const tpl = (st && st.waSettings && st.waSettings.template) ||
      "Здравствуйте, {имя}! Напоминаю, что скоро будет урок ({предмет}) — {день} в {время}. Ссылку отправлю перед началом.";
    return String(tpl)
      .replace(/\{имя\}/gi, student.name || "ученик")
      .replace(/\{предмет\}/gi, student.exam || "ЕГЭ")
      .replace(/\{день\}/gi, student.lessonDay || "Воскресенье")
      .replace(/\{время\}/gi, student.lessonTime || "10:00");
  }

  function studentWaHref(st, student) {
    const raw = String((student && student.whatsapp) || (isDevDemoMode() ? "79142100511" : "")).replace(/\D+/g, "");
    if (!raw) return "";
    return `https://wa.me/${raw}?text=${encodeURIComponent(formatWaReminderText(st, student))}`;
  }

  function studentReminderUrl(st, student, chId) {
    const TDATA = getTDATA();
    const msg = formatWaReminderText(st, student);
    if (TDATA && typeof TDATA.messengerUrls === "function") {
      const urls = TDATA.messengerUrls(student, msg);
      if (chId === "tg") return urls.telegram;
      if (chId === "max") return urls.max;
      return urls.whatsapp;
    }
    return studentWaHref(st, student);
  }


  function renderStudentsTab(st) {
    const p = st.profile;
    const isDemo = isDevDemoMode();
    const students = Array.isArray(st.students) ? st.students : [];
    const waCfg = st.waSettings || { enabled: true, lead: "1h", leads: ["24h", "1h"], channels: ["wa", "tg", "max"], template: "Здравствуйте, {имя}! Скоро будет урок ({предмет}) — {день} в {время}." };
    const cfgChannels = normalizeChannelList(waCfg.channels);
    const cfgLeads = normalizeLeadList(waCfg.leads);
    const sampleStudent = students.find((s) => s && s.whatsapp) || students[0] || (isDemo
      ? { id: "st-alina", name: "Алина С.", exam: "ЕГЭ · Биология", lessonDay: "Воскресенье", lessonTime: "10:00", whatsapp: "+7 (914) 210-05-11", telegram: "@alina_bio" }
      : { id: "", name: "Имя ученика", exam: "ЕГЭ", lessonDay: "Воскресенье", lessonTime: "10:00", whatsapp: "", telegram: "" });
    const samplePreview = formatWaReminderText(st, sampleStudent);
    const sampleWaHref = studentWaHref(st, sampleStudent);
    const stFilter = ["all", "auto", "off"].includes(st.stTblFilter) ? st.stTblFilter : "all";

    const studentColumns = [
      {
        key: "student",
        label: "Ученик и ЕГЭ",
        render: (s) => {
          const gain = (Number(s.curScore) || 0) - (Number(s.startScore) || 0);
          return `<div style="display:grid;gap:5px;min-width:155px">
            <div class="row" style="gap:8px;align-items:center;flex-wrap:nowrap">
              <span class="tutor-avatar" aria-hidden="true">${esc(initials(s.name))}</span>
              <b>${esc(s.name)}</b>
              <span class="chip confirm num">+${gain} б.</span>
            </div>
            <span class="small muted">${esc(s.exam)} · ${s.lessonsDone} ${plural(s.lessonsDone, "урок", "урока", "уроков")} проведено</span>
          </div>`;
        }
      },
      {
        key: "progress",
        label: "Прогресс баллов",
        render: (s) => {
          const pct = Math.max(8, Math.min(100, Math.round((s.curScore / Math.max(1, s.targetScore)) * 100)));
          return `<div style="display:grid;gap:6px;min-width:165px;max-width:225px">
            <div class="row between small">
              <span class="muted">Старт: <b class="num">${s.startScore}</b> → <b class="num savings-gold-txt">${s.curScore}</b></span>
              <span class="muted">Цель: <b class="num">${s.targetScore}</b></span>
            </div>
            <div class="tc-score-track"><div class="tc-score-fill" style="width:${pct}%"></div></div>
            ${s.hw ? `<div class="small muted" style="line-height:1.4">${esc(s.hw)}</div>` : ""}
            <div class="row" style="gap:6px;flex-wrap:wrap">
              <button type="button" class="btn soft sm" data-a="tc-student-score" data-id="${esc(s.id)}" data-delta="2">+2 б.</button>
              <button type="button" class="btn ghost sm" data-a="tc-student-lesson" data-id="${esc(s.id)}">+1 урок</button>
            </div>
          </div>`;
        }
      },
      {
        key: "slot",
        label: "Урок",
        render: (s) => {
          const day = s.lessonDay || "Воскресенье";
          const time = s.lessonTime || "10:00";
          return `<div style="display:grid;gap:6px;width:136px">
            <fieldset class="stu-notch-field is-compact">
              <legend><label for="st-day-${esc(s.id)}">День</label></legend>
              <input class="stu-notch-input" id="st-day-${esc(s.id)}" data-tc-student="lessonDay" data-id="${esc(s.id)}" value="${esc(day)}" maxlength="24" placeholder="Воскресенье">
            </fieldset>
            <fieldset class="stu-notch-field is-compact">
              <legend><label for="st-time-${esc(s.id)}">Время</label></legend>
              <input class="stu-notch-input num" id="st-time-${esc(s.id)}" data-tc-student="lessonTime" data-id="${esc(s.id)}" value="${esc(time)}" maxlength="12" placeholder="10:00">
            </fieldset>
          </div>`;
        }
      },
      {
        key: "contacts",
        label: "Контакты",
        render: (s) => `<div style="display:grid;gap:6px;width:176px">
          <fieldset class="stu-notch-field is-compact">
            <legend><label for="st-wa-${esc(s.id)}">Телефон (WA / MAX)</label></legend>
            <input class="stu-notch-input num" id="st-wa-${esc(s.id)}" data-tc-student="whatsapp" data-id="${esc(s.id)}" value="${esc(formatPhone(s.whatsapp || (isDemo ? "79142100511" : "")))}" maxlength="22" placeholder="+7 (914) 000-00-00">
          </fieldset>
          <fieldset class="stu-notch-field is-compact">
            <legend><label for="st-tg-${esc(s.id)}">Telegram (@ или +7)</label></legend>
            <input class="stu-notch-input" id="st-tg-${esc(s.id)}" data-tc-student="telegram" data-id="${esc(s.id)}" value="${esc(formatTelegram(s.telegram || ""))}" maxlength="36" placeholder="@login или +7...">
          </fieldset>
        </div>`
      },
      {
        key: "notifyActions",
        label: "Автоуведомления и связь",
        isActions: true,
        render: (s) => {
          const day = s.lessonDay || "Воскресенье";
          const time = s.lessonTime || "10:00";
          const stChannels = normalizeChannelList(s.autoChannels);
          const chBadgeTxt = stChannels.map((cid) => (AUTO_CHANNELS.find((c) => c.id === cid) || {}).short || cid.toUpperCase()).join(" · ");
          const waHref = studentWaHref(st, s);
          return `<div style="display:grid;gap:7px;justify-items:start;min-width:225px">
            <div class="row" style="gap:5px;flex-wrap:wrap;align-items:center">
              <button type="button" class="btn ${s.autoNotify ? "gold" : "soft"} sm" data-a="tc-student-autonotify" data-id="${esc(s.id)}" aria-pressed="${!!s.autoNotify}" style="min-height:26px;padding:0 9px;font-size:11.5px">
                ${icon("bell")}<span>${s.autoNotify ? `Авто: ${esc(chBadgeTxt)}` : "Вкл. авто"}</span>
              </button>
              <div class="auto-ch-bar" role="group" aria-label="Каналы автоуведомления ученика">
                ${AUTO_CHANNELS.map((ch) => {
                  const on = stChannels.includes(ch.id);
                  return `<button type="button" class="auto-ch-pill${on ? " is-on" : ""}" data-a="tc-student-autochannel" data-id="${esc(s.id)}" data-ch="${ch.id}" aria-pressed="${on}">${on ? "✓ " : ""}${esc(ch.short || ch.name)}</button>`;
                }).join("")}
              </div>
            </div>
            <button type="button" class="btn confirm sm" data-a="tc-student-remind" data-id="${esc(s.id)}" style="white-space:nowrap">${icon("msg")}<span>Напомнить (${esc(day)}, ${esc(time)})</span></button>
            ${EGE.kit && typeof EGE.kit.messengerLinksHTML === "function"
              ? EGE.kit.messengerLinksHTML({
                  entity: s,
                  message: `Здравствуйте, ${s.name}! Напоминаю про занятие (${s.exam || "ЕГЭ"}, ${day} в ${time}) через Вектор.`,
                  primaryLabel: "WhatsApp",
                  compact: true
                })
              : `<a class="btn ghost sm" href="${esc(waHref)}" target="_blank" rel="noopener">Открыть WhatsApp →</a>`}
          </div>`;
        }
      }
    ];

    const studentsTableHtml = renderDataTable({
      id: "tc-students-table",
      cardWrap: false,
      showPresetSwitch: false,
      showColsSwitch: false,
      eyebrow: "Трекер баллов и связь (WhatsApp · Telegram · MAX)",
      title: "Мои ученики и автоуведомления",
      filter: stFilter,
      query: st.stTblQuery || "",
      filterAction: "tc-st-tbl-filter",
      searchAction: "tc-st-tbl-q",
      searchId: "tc-st-tbl-q",
      searchPlaceholder: "Поиск: ученик, экзамен, +7, @telegram…",
      filters: [
        { id: "all", label: `Все (${students.length})`, match: () => true },
        { id: "auto", label: `Авто-уведомления (${students.filter((s) => !!s.autoNotify).length})`, match: (s) => !!s.autoNotify },
        { id: "off", label: `Без авто (${students.filter((s) => !s.autoNotify).length})`, match: (s) => !s.autoNotify }
      ],
      columns: studentColumns,
      rows: students,
      searchFields: (s) => [s.name, s.exam, s.hw, s.lessonDay, s.lessonTime, s.whatsapp, s.telegram, String(s.curScore || "")].join(" "),
      emptyText: isDemo ? "По выбранному фильтру учеников нет." : "Учеников пока нет. Они появятся после подтверждения заявок."
    });

    return `<div class="stack" style="gap:16px">
      <section class="card stack" style="gap:12px" aria-label="Мои ученики и автонапоминания">
        ${studentsTableHtml}
      </section>

      <div class="tc-two-col" aria-label="Автоуведомления WhatsApp, Telegram и MAX">
        <div class="card stack" style="gap:10px">
          <div class="row between" style="gap:8px;flex-wrap:wrap">
            <div>
              <div class="eyebrow">WhatsApp · Telegram · MAX</div>
              <h2 class="h2">Настройка автоуведомлений</h2>
            </div>
            <button type="button" class="btn ${waCfg.enabled ? "confirm" : "soft"} sm" data-a="tc-wa-global-toggle" aria-pressed="${!!waCfg.enabled}">
              ${waCfg.enabled ? "✓ Система включена" : "Включить систему"}
            </button>
          </div>
          <div class="stack" style="gap:6px">
            <span class="small muted">Каналы автоматической отправки:</span>
            <div class="auto-ch-bar" role="group" aria-label="Каналы автоуведомлений">
              ${AUTO_CHANNELS.map((ch) => {
                const on = cfgChannels.includes(ch.id);
                return `<button type="button" class="auto-ch-pill${on ? " is-on" : ""}" data-a="tc-wa-channel" data-ch="${ch.id}" aria-pressed="${on}">${on ? "✓ " : ""}${esc(ch.name)}</button>`;
              }).join("")}
            </div>
          </div>
          <div class="stack" style="gap:6px">
            <span class="small muted">Когда автоматически писать ученику:</span>
            <div class="chip-rail">
              ${WA_LEAD_OPTIONS.map((o) => `<button type="button" class="chip-btn${waCfg.lead === o.id ? " on" : ""}" data-a="tc-wa-lead" data-v="${esc(o.id)}">${esc(o.label)}</button>`).join("")}
            </div>
          </div>
          <div class="stack" style="gap:4px">
            <fieldset class="stu-notch-field is-textarea">
              <legend><label for="tc-wa-tpl">Текст напоминания</label></legend>
              <textarea class="stu-notch-textarea" id="tc-wa-tpl" data-tc="waTemplate" rows="3" maxlength="260">${esc(waCfg.template || "")}</textarea>
            </fieldset>
            <span class="small muted">Переменные: <code>{имя}</code>, <code>{предмет}</code>, <code>{день}</code>, <code>{время}</code></span>
          </div>
          <div class="tc-template-card">
            <div class="row between" style="gap:8px;flex-wrap:wrap">
              <b class="small">Пример сообщения (${esc(sampleStudent.name)} · ${esc(sampleStudent.lessonDay || "Воскресенье")}, ${esc(sampleStudent.lessonTime || "10:00")})</b>
              ${sampleWaHref
                ? (EGE.kit && typeof EGE.kit.messengerLinksHTML === "function"
                  ? EGE.kit.messengerLinksHTML({
                      entity: sampleStudent,
                      message: samplePreview,
                      primaryLabel: "Тест в WhatsApp",
                      compact: true
                    })
                  : `<a class="btn confirm sm" href="${esc(sampleWaHref)}" target="_blank" rel="noopener">${icon("send")}<span>Тест в WhatsApp</span></a>`)
                : `<span class="small muted">Нет номера телефона</span>`}
            </div>
            <div class="tc-template-body">${esc(samplePreview)}</div>
          </div>
        </div>

        <div class="card stack" style="gap:10px">
          <div>
            <div class="eyebrow">Экономия времени</div>
            <h2 class="h2">Быстрые шаблоны ответов</h2>
          </div>
          ${QUICK_TEMPLATES.map((tpl) => {
            const text = tpl.build(p);
            return `<div class="tc-template-card">
              <div class="row between" style="gap:8px;flex-wrap:wrap">
                <b class="small">${esc(tpl.title)}</b>
                <button type="button" class="btn soft sm" data-a="tc-copy-tpl" data-id="${esc(tpl.id)}">Копировать</button>
              </div>
              <div class="tc-template-body">${esc(text)}</div>
            </div>`;
          }).join("")}
        </div>
      </div>
    </div>`;
  }

  function renderLeadsTab(st, TDATA) {
    const leadsAll = TDATA && typeof TDATA.getStudentLeads === "function" ? TDATA.getStudentLeads() : [];
    const tutorSubjs = Array.isArray(st.profile.subjects) && st.profile.subjects.length ? st.profile.subjects : [st.profile.subject || "bio"];
    const tutorSubjSet = new Set(tutorSubjs);
    const mineOnly = !!st.leadsMineOnly;
    const filtered = mineOnly
      ? leadsAll.filter((lead) => {
          const sArr = Array.isArray(lead.subjects) ? lead.subjects : [];
          return sArr.some((id) => tutorSubjSet.has(id));
        })
      : leadsAll;
    const tutorSubjLabels = TDATA && typeof TDATA.subjectNamesForIds === "function" ? TDATA.subjectNamesForIds(tutorSubjs).join(", ") : "вашим предметам";
    const leadCounterMap = (st.leadCounterPrices && typeof st.leadCounterPrices === "object") ? st.leadCounterPrices : {};
    const getLeadCounterRate = (lead) => {
      const budget = Number(lead.targetPrice) || st.profile.price;
      const raw = leadCounterMap[lead.id] || lead.counterPrice || budget;
      return Math.max(500, Math.min(5000, Math.round(Number(raw) || budget)));
    };

    const leadColumns = [
      {
        key: "studentSubjects",
        label: "Ученик и предметы",
        render: (lead) => {
          const subjIds = Array.isArray(lead.subjects) ? lead.subjects : [];
          const subjNames = TDATA && typeof TDATA.subjectNamesForIds === "function" ? TDATA.subjectNamesForIds(subjIds) : subjIds;
          return `<div style="display:grid;gap:6px;min-width:165px">
            <div class="row" style="gap:8px;align-items:center;flex-wrap:nowrap">
              <span class="tutor-avatar" aria-hidden="true">${esc(initials(lead.studentName))}</span>
              <div style="display:grid;gap:2px;min-width:0">
                <b>${esc(lead.studentName)}</b>
                <span class="small muted">${esc(lead.exam)} · ${esc(lead.format)}</span>
              </div>
            </div>
            <div class="row" style="gap:4px;flex-wrap:wrap">
              ${subjNames.map((nm, idx) => `<span class="chip ${tutorSubjSet.has(subjIds[idx]) ? "accent" : ""}">${esc(nm)}</span>`).join("")}
              ${lead.mine ? '<span class="chip gold">Свежая из кабинета ученика</span>' : ""}
            </div>
          </div>`;
        }
      },
      {
        key: "comment",
        label: "Запрос ученика",
        render: (lead) => `<div class="small ink2" style="min-width:170px;max-width:260px;line-height:1.45">${esc(lead.comment || "—")}</div>`
      },
      {
        key: "scheduleAndBudget",
        label: "График и бюджет",
        render: (lead) => {
          const budget = Number(lead.targetPrice) || st.profile.price;
          return `<div style="display:grid;gap:4px;min-width:125px">
            <b class="small" style="white-space:nowrap">${esc(lead.scheduleNote || "Гибкий график")}</b>
            <span class="small muted">${esc(lead.createdAt || "Сегодня")}</span>
            <span class="small muted num" style="white-space:nowrap">Бюджет: <b style="color:var(--ink)">${budget.toLocaleString("ru-RU")} ₽/ч</b></span>
          </div>`;
        }
      },
      {
        key: "counterPrice",
        label: "Ваша контр-цена ±50 ₽",
        num: true,
        align: "left",
        render: (lead) => {
          const budget = Number(lead.targetPrice) || st.profile.price;
          const counterRate = getLeadCounterRate(lead);
          const delta = counterRate - budget;
          const deltaLabel = delta === 0
            ? "= бюджету"
            : (delta > 0 ? `+${delta.toLocaleString("ru-RU")} ₽ к бюджету` : `−${Math.abs(delta).toLocaleString("ru-RU")} ₽`);
          const sp = TDATA && typeof TDATA.commissionSplit === "function" ? TDATA.commissionSplit(counterRate) : { payout: Math.max(0, counterRate - Math.round(counterRate * 0.05) - Math.round(counterRate * 0.01)) };
          return `<div style="display:grid;gap:6px;justify-items:start;min-width:210px">
            <div class="hh-price-stepper compact">
              <button type="button" class="hh-step-btn" data-a="tc-lead-step" data-id="${esc(lead.id)}" data-step="-50">−50 ₽</button>
              <div class="hh-step-readout" style="gap:3px">
                <input class="num" type="number" step="50" min="500" max="5000" data-a="tc-lead-rate" data-id="${esc(lead.id)}" value="${counterRate}" aria-label="Ваша контр-цена для ${esc(lead.studentName)}" style="width:52px;border:0;background:transparent;text-align:right;font:inherit;font-weight:700;color:var(--ink);padding:0;outline:none">
                <span class="small muted">₽/ч</span>
              </div>
              <button type="button" class="hh-step-btn" data-a="tc-lead-step" data-id="${esc(lead.id)}" data-step="50">+50 ₽</button>
            </div>
            <span class="small muted num" style="white-space:nowrap"><span data-tc-lead-delta="${esc(lead.id)}">${deltaLabel}</span> · На руки 94%: <b class="savings-gold-txt" data-tc-lead-payout="${esc(lead.id)}">${sp.payout.toLocaleString("ru-RU")} ₽</b></span>
          </div>`;
        }
      },
      {
        key: "actions",
        label: "Отклик и связь",
        isActions: true,
        render: (lead) => {
          const counterRate = getLeadCounterRate(lead);
          const waHref = TDATA && typeof TDATA.studentLeadWhatsappUrl === "function"
            ? TDATA.studentLeadWhatsappUrl(lead, `Здравствуйте, ${lead.studentName}! Я преподаватель ${st.profile.name} (${tutorSubjLabels}). Готов(а) провести урок по вашей заявке (${counterRate} ₽/ч).`)
            : "";
          return `<div style="display:grid;gap:7px;justify-items:start;min-width:205px">
            ${lead.responded ? '<span class="bb-tbl-st is-confirmed">✓ Вы написали ученику</span>' : '<span class="bb-tbl-st is-pending">Ищет преподавателя</span>'}
            <button type="button" class="btn ${lead.responded ? "soft" : ""} sm" data-a="tc-lead-offer" data-id="${esc(lead.id)}">${lead.responded ? `✓ Отклик ${counterRate} ₽` : `Предложить ${counterRate.toLocaleString("ru-RU")} ₽/ч`}</button>
            ${waHref ? (EGE.kit && typeof EGE.kit.messengerLinksHTML === "function"
              ? EGE.kit.messengerLinksHTML({
                  entity: { id: lead.id, name: lead.studentName, whatsapp: lead.whatsapp || (isDevDemoMode() ? "79142100511" : "") },
                  message: `Здравствуйте, ${lead.studentName}! Вижу ваш запрос по предмету ${lead.subjectName || "ЕГЭ"}. Готов(а) провести урок по ставке ${counterRate} ₽/ч.`,
                  primaryLabel: "Написать ученику · WA",
                  compact: true
                })
              : `<a class="btn confirm sm" href="${esc(waHref)}" target="_blank" rel="noopener">${icon("msg")}<span>Написать ученику</span></a>`) : ""}
          </div>`;
        }
      }
    ];

    const leadsModeSwitchHtml = `<div class="hh-seg" role="group" aria-label="Фильтр заявок учеников">
      <button type="button" data-a="tc-leads-mode" data-v="all" aria-pressed="${!mineOnly}">Все заявки (${leadsAll.length})</button>
      <button type="button" data-a="tc-leads-mode" data-v="mine" aria-pressed="${mineOnly}">По моим предметам</button>
    </div>`;

    const leadsTableHtml = filtered.length
      ? renderDataTable({
          id: "tc-leads-table",
          cardWrap: false,
          showPresetSwitch: false,
          showColsSwitch: false,
          eyebrow: "Встречный поток из кабинета ученика",
          title: `Заявки учеников, которые ищут преподавателя (${filtered.length})`,
          toolbarExtraHTML: leadsModeSwitchHtml,
          query: st.leadsTblQuery || "",
          filterAction: "tc-leads-tbl-filter",
          searchAction: "tc-leads-tbl-q",
          searchId: "tc-leads-tbl-q",
          searchPlaceholder: "Поиск: имя, предмет, запрос, бюджет…",
          filters: [],
          columns: leadColumns,
          rows: filtered,
          searchFields: (lead) => {
            const subjIds = Array.isArray(lead.subjects) ? lead.subjects : [];
            const subjNames = TDATA && typeof TDATA.subjectNamesForIds === "function" ? TDATA.subjectNamesForIds(subjIds) : subjIds;
            return [lead.studentName, lead.exam, lead.format, lead.comment, lead.scheduleNote, String(lead.targetPrice || ""), subjNames.join(" ")].join(" ");
          },
          emptyText: "По поисковому запросу заявок учеников не найдено."
        })
      : `<div class="row between" style="gap:10px;flex-wrap:wrap;align-items:center">
          <div>
            <div class="eyebrow">Встречный поток из кабинета ученика</div>
            <h2 class="h2">Заявки учеников, которые ищут преподавателя (0)</h2>
          </div>
          ${leadsModeSwitchHtml}
        </div>
        <div class="empty"><b>По выбранному предмету заявок учеников пока нет</b><span>Отключите фильтр или дождитесь новых запросов из кабинета ученика.</span></div>`;

    return `<section class="card stack" style="gap:12px" aria-label="Таблица заявок учеников">
      ${leadsTableHtml}
      <div class="small muted">Ваши предметы из «Профиля»: <b>${esc(tutorSubjLabels)}</b>.</div>
    </section>`;
  }


  function openCalAddDraft(opts) {
    opts = opts || {};
    const st = tState();
    if (opts.dow && DAY_LIST.some((x) => x.dow === String(opts.dow))) {
      st.activeDow = String(opts.dow);
    }
    st.calAddDayIso = String(opts.dayIso || "");
    const rawStart = opts.startMin != null ? Number(opts.startMin) : parseTimeToMinutes(opts.hour || "14:00", 14 * 60);
    const startMin = Math.max(0, Math.min(23 * 60 + 45, snapToQuarter(rawStart)));
    const fallbackEnd = Math.min(MAX_END_MIN, startMin + 60);
    const rawEnd = opts.endMin != null
      ? Number(opts.endMin)
      : parseEndTimeToMinutes(opts.endHour, startMin, fallbackEnd, Boolean(opts.endNextDay));
    const maxAllowedEnd = Math.min(MAX_END_MIN, startMin + 24 * 60);
    const endMin = Math.min(maxAllowedEnd, Math.max(startMin + 15, snapToQuarterRange(rawEnd, MAX_END_MIN)));
    st.calAddHour = formatMinutesToHHMM(startMin);
    st.calAddEndHour = formatEndValue(endMin);
    st.calAddOpen = true;
    st.waPanelOpen = false;
    st.calImportOpen = false;
    const prev = (opts.keepDraft && st.calAddDraft && typeof st.calAddDraft === "object") ? st.calAddDraft : null;
    if (!opts.keepDraft) _savedPopPos = null;
    st.calAddDraft = Object.assign({
      editKey: String(opts.editKey || ""),
      type: (opts.type && ["lesson", "event", "task"].includes(opts.type)) ? opts.type : "lesson",
      title: opts.title != null ? String(opts.title) : "",
      videoUrl: opts.videoUrl != null ? String(opts.videoUrl) : "",
      location: opts.location != null ? String(opts.location) : "",
      note: opts.note != null ? String(opts.note) : "",
      weekly: Boolean(opts.weekly),
      color: (opts.color && ["blue", "amber", "green", "purple", "rose"].includes(opts.color)) ? opts.color : "blue",
      offerPrice: opts.offerPrice != null && Number.isFinite(Number(opts.offerPrice)) ? Number(opts.offerPrice) : null,
      uniSlotKey: String(opts.uniSlotKey || ""),
      uniCancelKey: String(opts.uniCancelKey || ""),
      uniCancelled: Boolean(opts.uniCancelled),
      colIdx: Number.isInteger(Number(opts.colIdx)) ? Number(opts.colIdx) : -1,
      _entering: !opts.keepDraft
    }, prev || {});
    if (opts.type && ["lesson", "event", "task"].includes(opts.type)) st.calAddDraft.type = opts.type;
    if (typeof document !== "undefined") {
      const sc = document.querySelector(".tc-gcal-scroll");
      if (sc) {
        const curTop = sc.scrollTop;
        const viewH = sc.clientHeight || 520;
        const evTop = Math.max(0, startMin - 45);
        if (evTop < curTop || evTop > curTop + viewH - 120) {
          _savedGcalScrollTop = Math.max(0, evTop);
        } else {
          _savedGcalScrollTop = curTop;
        }
      }
    }
    if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
    if (typeof setTimeout === "function" && typeof document !== "undefined" && typeof document.getElementById === "function") {
      setTimeout(() => {
        positionGcalPopover();
        if (typeof EGE !== "undefined" && EGE.gcal && typeof EGE.gcal.autoResizeGcalNote === "function") {
          EGE.gcal.autoResizeGcalNote(document.getElementById("tc-add-note"));
        }
        if (!opts.editKey) {
          const inp = document.getElementById("tc-add-name");
          if (inp && typeof inp.focus === "function") inp.focus();
        }
      }, 20);
    }
  }

  function updateGcalEventSchedule(opts) {
    opts = opts || {};
    const st = tState();
    const evKey = String(opts.evKey || "");
    if (!evKey || evKey.indexOf("gcal:") === 0) return false;
    const rawS = Number(opts.startMin);
    const rawE = Number(opts.endMin);
    if (!Number.isFinite(rawS) || !Number.isFinite(rawE)) return false;
    const sMin = Math.max(0, Math.min(23 * 60 + 45, snapToQuarter(rawS)));
    const eMin = Math.min(Math.min(MAX_END_MIN, sMin + 24 * 60), Math.max(sMin + 15, snapToQuarterRange(rawE, MAX_END_MIN)));
    const endNextDay = eMin > 1440;
    const startTime = formatMinutesToHHMM(sMin);
    const endTime = formatMinutesToHHMM(endNextDay ? eMin - 1440 : eMin);
    const durationMin = Math.max(15, eMin - sMin);
    const rangeTxt = formatRangeLabel(sMin, eMin);
    const tutorTz = String((st.account && st.account.timezone) || (st.profile && st.profile.timezone) || "UTC+3").trim() || "UTC+3";
    const isMove = opts.mode === "move";
    const targetDow = (opts.dow !== undefined && opts.dow !== null && String(opts.dow) !== "")
      ? String(opts.dow)
      : String(opts.fromDow != null ? opts.fromDow : (st.activeDow || "6"));
    const targetIso = String(opts.dayIso || opts.fromIso || "").trim();
    const TDATA = getTDATA();
    let dayShortLabel = "";
    if (TDATA && typeof TDATA.buildWeekDays === "function") {
      const rawWeek = Number(st.calWeek);
      const weekOff = Number.isFinite(rawWeek) ? Math.max(-12, Math.min(12, Math.trunc(rawWeek))) : 0;
      const wDays = TDATA.buildWeekDays(weekOff, todayIsoInTz(tutorTz)) || [];
      const foundD = wDays.find((wd) => (targetIso && wd.iso === targetIso) || String(wd.dow) === targetDow);
      if (foundD && foundD.shortLabel) dayShortLabel = String(foundD.shortLabel);
    }
    if (!dayShortLabel) {
      const dl = DAY_LIST.find((x) => x.dow === targetDow);
      if (dl) dayShortLabel = dl.wd;
    }

    let updated = false;
    if (evKey.indexOf("uni:") === 0) {
      const lid = evKey.slice(4);
      if (lid) {
        if (!st.uniTimeOverrides || typeof st.uniTimeOverrides !== "object") st.uniTimeOverrides = {};
        const prevOv = (st.uniTimeOverrides[lid] && typeof st.uniTimeOverrides[lid] === "object") ? st.uniTimeOverrides[lid] : {};
        const nextOv = Object.assign({}, prevOv, { startTime, endTime, endNextDay, tz: tutorTz });
        if (isMove) {
          nextOv.dow = targetDow;
          if (targetIso) nextOv.dayIso = targetIso;
        }
        st.uniTimeOverrides[lid] = nextOv;
        updated = true;
      }
    } else if (evKey.indexOf("req:") === 0) {
      const rid = evKey.slice(4);
      const reqRes = updateReq(rid, (r) => {
        r.hour = startTime;
        r.endHour = endTime;
        r.endNextDay = endNextDay;
        r.durationMin = durationMin;
        r.tz = tutorTz;
        if (r.schedulePlan && typeof r.schedulePlan === "object") {
          r.schedulePlan.hour = startTime;
          if (isMove && Array.isArray(r.schedulePlan.dows) && r.schedulePlan.dows.length) {
            const fromNum = Number(opts.fromDow);
            const toNum = Number(targetDow);
            if (Number.isFinite(fromNum) && Number.isFinite(toNum) && fromNum !== toNum) {
              const nextDows = r.schedulePlan.dows.map((dVal) => (Number(dVal) === fromNum ? toNum : Number(dVal)));
              r.schedulePlan.dows = Array.from(new Set(nextDows.filter((n) => Number.isFinite(n))));
            }
          }
        }
        if (isMove) {
          r.dow = targetDow;
          if (targetIso) r.dayIso = targetIso;
          if (dayShortLabel) r.dayLabel = dayShortLabel;
        }
      });
      updated = Boolean(reqRes);
    } else if (evKey.indexOf("ev:") === 0) {
      const eid = evKey.slice(3);
      const ev = (Array.isArray(st.calEvents) ? st.calEvents : []).find((x) => x && String(x.id) === eid);
      if (ev) {
        ev.startTime = startTime;
        ev.endTime = endTime;
        ev.endNextDay = endNextDay;
        ev.tz = tutorTz;
        if (isMove) {
          ev.dow = targetDow;
          if (targetIso) ev.dayIso = targetIso;
        }
        updated = true;
      }
    }

    if (!updated) return false;
    if (DAY_LIST.some((x) => x.dow === targetDow)) st.activeDow = targetDow;
    st.calSelectedEvent = evKey;
    if (typeof document !== "undefined" && typeof document.querySelector === "function") {
      const sc = document.querySelector("#tc-week-strip .tc-gcal-scroll");
      if (sc) _savedGcalScrollTop = sc.scrollTop;
    }
    saveState();
    if (typeof getCtx().toast === "function") {
      getCtx().toast(isMove
        ? `Перенесено: ${dayShortLabel ? dayShortLabel + ", " : ""}${rangeTxt}`
        : `Длительность: ${rangeTxt} (${durationMin} мин)`);
    }
    if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
    return true;
  }

  let _gcalBound = false;
  let _gcalSupprClickUntil = 0;

  function bindGcalGridInteractions() {
    if (_gcalBound || typeof document === "undefined" || typeof document.addEventListener !== "function") return;
    _gcalBound = true;
    let gridDrag = null;
    let resizeDrag = null;
    let evResizeDrag = null;
    let evMoveDrag = null;
    let popDrag = null;

    const hideAllHoverSlots = () => {
      if (typeof document.querySelectorAll !== "function") return;
      document.querySelectorAll(".tc-gcal-hover-slot.is-visible").forEach((el) => el.classList.remove("is-visible"));
    };

    const clearDropTargets = () => {
      if (typeof document.querySelectorAll !== "function") return;
      document.querySelectorAll(".tc-gcal-col.is-drop-target").forEach((el) => el.classList.remove("is-drop-target"));
    };

    const restoreEvCardDom = (card, origCol, styles) => {
      if (!card) return;
      if (origCol && card.parentNode !== origCol && typeof origCol.appendChild === "function") {
        origCol.appendChild(card);
      }
      if (styles) {
        if (styles.top !== undefined) card.style.top = styles.top;
        if (styles.left !== undefined) card.style.left = styles.left;
        if (styles.width !== undefined) card.style.width = styles.width;
        if (styles.height !== undefined) card.style.height = styles.height;
        if (styles.zIndex !== undefined) card.style.zIndex = styles.zIndex;
        if (styles.compact !== undefined) card.classList.toggle("is-compact", styles.compact);
        const timeEl = typeof card.querySelector === "function" ? card.querySelector(".tc-gcal-ev-time") : null;
        if (timeEl && styles.timeText !== undefined) timeEl.textContent = styles.timeText;
      }
    };

    const autoScrollGcal = (scrollEl, clientY) => {
      if (!scrollEl || typeof scrollEl.getBoundingClientRect !== "function") return;
      const sr = scrollEl.getBoundingClientRect();
      if (clientY < sr.top + 36) scrollEl.scrollTop = Math.max(0, scrollEl.scrollTop - 12);
      else if (clientY > sr.bottom - 36) scrollEl.scrollTop += 12;
    };

    const syncLiveNextGhost = (gridBody, nextColIdx, overflowMin, hourH, titleText, clrClass, existingEl, isDraft) => {
      const nextCol = (gridBody && Number.isFinite(nextColIdx) && nextColIdx >= 0 && typeof gridBody.querySelector === "function")
        ? gridBody.querySelector(`.tc-gcal-col[data-col-idx="${nextColIdx}"]`)
        : null;
      if (!nextCol || overflowMin <= 0) {
        if (existingEl && existingEl.parentNode) existingEl.parentNode.removeChild(existingEl);
        return null;
      }
      const ghost = existingEl || document.createElement("div");
      const hPx = Math.max(15, Math.round((overflowMin / 60) * hourH) - (isDraft ? 1 : 2));
      const baseCls = isDraft ? "tc-gcal-draft-ev" : "tc-gcal-ev";
      ghost.className = `${baseCls} is-cont-from-prev ${clrClass || "is-clr-blue"} is-live-drag${hPx < 42 ? " is-compact" : ""}`;
      ghost.style.top = "0px";
      ghost.style.height = `${hPx}px`;
      if (!isDraft) {
        ghost.style.left = "2px";
        ghost.style.width = "calc(100% - 4px)";
        ghost.style.zIndex = "120";
      }
      const endTxt = formatMinutesToHHMM(Math.min(1440, overflowMin));
      let tNode = ghost.querySelector(".tc-gcal-ev-title");
      let timeNode = ghost.querySelector(".tc-gcal-ev-time");
      if (!tNode || !timeNode) {
        ghost.innerHTML = `<span class="tc-gcal-ev-title"></span><span class="tc-gcal-ev-time num"></span>`;
        tNode = ghost.querySelector(".tc-gcal-ev-title");
        timeNode = ghost.querySelector(".tc-gcal-ev-time");
      }
      if (tNode) tNode.textContent = titleText || "(Без названия)";
      if (timeNode) timeNode.textContent = `00:00 – ${endTxt}`;
      if (ghost.parentNode !== nextCol) nextCol.appendChild(ghost);
      return ghost;
    };

    const clearEdgeHold = (dragObj) => {
      if (!dragObj) return;
      if (dragObj.edgeTimer && typeof clearInterval === "function") {
        clearInterval(dragObj.edgeTimer);
        dragObj.edgeTimer = null;
      }
      dragObj.edgeExtraMin = 0;
    };

    const findTargetColumnAtX = (gridBody, clientX) => {
      if (!gridBody || typeof gridBody.querySelectorAll !== "function") return null;
      const cols = Array.from(gridBody.querySelectorAll(".tc-gcal-col[data-col-dow]"));
      if (!cols.length) return null;
      for (let i = 0; i < cols.length; i++) {
        const r = typeof cols[i].getBoundingClientRect === "function" ? cols[i].getBoundingClientRect() : null;
        if (r && clientX >= r.left && clientX <= r.right) return cols[i];
      }
      const firstR = typeof cols[0].getBoundingClientRect === "function" ? cols[0].getBoundingClientRect() : null;
      if (firstR && clientX < firstR.left) return cols[0];
      return cols[cols.length - 1];
    };

    const applyGridDragSpan = (gd, rawRelY, stepPx) => {
      const minClamp = gd.startHour * 60;
      const dayMax = gd.endHour * 60;
      const maxTotalEnd = Math.min(MAX_END_MIN, gd.anchorMin + 24 * 60);
      let sMin;
      let eMin;
      if (rawRelY >= gd.anchorRelY) {
        sMin = gd.anchorMin;
        if (rawRelY <= gd.colRectH) {
          clearEdgeHold(gd);
          eMin = Math.min(dayMax, Math.max(sMin + 15, minClamp + Math.ceil(rawRelY / stepPx) * 15));
        } else {
          const overByY = Math.max(15, Math.ceil((rawRelY - gd.colRectH) / stepPx) * 15);
          eMin = Math.min(maxTotalEnd, dayMax + Math.max(overByY, gd.edgeExtraMin || 0));
        }
      } else {
        clearEdgeHold(gd);
        const clampedRelY = Math.max(0, rawRelY);
        sMin = Math.max(minClamp, minClamp + Math.floor(clampedRelY / stepPx) * 15);
        eMin = Math.min(dayMax, Math.max(sMin + 15, gd.anchorMin + 15));
      }
      gd.startMin = sMin;
      gd.endMin = eMin;
      const day1End = Math.min(dayMax, eMin);
      const overflowMin = Math.max(0, eMin - dayMax);
      const topPx = Math.round(((sMin - minClamp) / 60) * gd.hourH);
      const hPx = Math.max(15, Math.round(((day1End - sMin) / 60) * gd.hourH) - 1);
      gd.draftEl.style.top = `${topPx}px`;
      gd.draftEl.style.height = `${hPx}px`;
      gd.draftEl.classList.toggle("is-compact", hPx < 42);
      gd.draftEl.classList.toggle("is-spans-next", overflowMin > 0);
      const timeEl = gd.draftEl.querySelector(".tc-gcal-ev-time");
      if (timeEl) timeEl.textContent = formatRangeLabel(sMin, eMin);
      gd.nextDraftEl = syncLiveNextGhost(gd.gridBody, gd.colIdx + 1, overflowMin, gd.hourH, "(Без названия)", "is-clr-blue", gd.nextDraftEl, true);
    };

    const applyResizeDragSpan = (rd, nextEndRaw) => {
      const dayMax = rd.endHour * 60;
      const maxTotalEnd = Math.min(MAX_END_MIN, rd.startMin + 24 * 60);
      const nextEnd = Math.min(maxTotalEnd, Math.max(rd.startMin + 15, nextEndRaw));
      if (nextEnd === rd.curEndMin) return;
      rd.curEndMin = nextEnd;
      const day1End = Math.min(dayMax, nextEnd);
      const overflowMin = Math.max(0, nextEnd - dayMax);
      if (rd.primaryDraftEl) {
        const hPx = Math.max(15, Math.round(((day1End - rd.startMin) / 60) * rd.hourH) - 1);
        rd.primaryDraftEl.style.height = `${hPx}px`;
        rd.primaryDraftEl.classList.toggle("is-compact", hPx < 42);
        rd.primaryDraftEl.classList.toggle("is-spans-next", overflowMin > 0);
        const timeEl = rd.primaryDraftEl.querySelector(".tc-gcal-ev-time");
        if (timeEl) timeEl.textContent = formatRangeLabel(rd.startMin, nextEnd);
      }
      if (overflowMin > 0) {
        const titleTxt = rd.primaryDraftEl && rd.primaryDraftEl.querySelector(".tc-gcal-ev-title")
          ? rd.primaryDraftEl.querySelector(".tc-gcal-ev-title").textContent
          : "(Без названия)";
        rd.nextDraftEl = syncLiveNextGhost(rd.gridBody, rd.primaryColIdx + 1, overflowMin, rd.hourH, titleTxt, rd.clrClass, rd.nextDraftEl, true);
        if (rd.nextDraftEl && !rd.hadNextAtStart) rd.tempNextDraftEl = rd.nextDraftEl;
      } else {
        if (rd.tempNextDraftEl && rd.tempNextDraftEl.parentNode) rd.tempNextDraftEl.parentNode.removeChild(rd.tempNextDraftEl);
        if (rd.nextDraftEl && rd.hadNextAtStart) rd.nextDraftEl.style.display = "none";
        rd.tempNextDraftEl = null;
      }
      if (rd.nextDraftEl && overflowMin > 0 && rd.hadNextAtStart) rd.nextDraftEl.style.display = "";
      const endSel = document.getElementById("tc-add-end-hour");
      if (endSel) endSel.value = formatEndValue(nextEnd);
    };

    const maybeTickEdgeHold = (dragObj, clientY, onTick) => {
      if (!dragObj.scrollEl || typeof dragObj.scrollEl.getBoundingClientRect !== "function") return;
      const sr = dragObj.scrollEl.getBoundingClientRect();
      const atScrollBottom = dragObj.scrollEl.scrollTop + dragObj.scrollEl.clientHeight >= dragObj.scrollEl.scrollHeight - 2;
      if (atScrollBottom && clientY >= sr.bottom - 6) {
        if (!dragObj.edgeTimer && typeof setInterval === "function") {
          dragObj.edgeTimer = setInterval(() => {
            const curExtra = dragObj.edgeExtraMin || 0;
            if (curExtra < 12 * 60) {
              dragObj.edgeExtraMin = curExtra + 15;
              onTick();
            }
          }, 260);
        }
      } else if (dragObj.edgeTimer) {
        if (typeof clearInterval === "function") clearInterval(dragObj.edgeTimer);
        dragObj.edgeTimer = null;
      }
    };

    document.addEventListener("pointermove", (e) => {
      if (evResizeDrag) {
        autoScrollGcal(evResizeDrag.scrollEl, e.clientY);
        const colRect = evResizeDrag.col.getBoundingClientRect();
        const relY = e.clientY - colRect.top;
        const stepPx = evResizeDrag.hourH / 4;
        const dayMax = evResizeDrag.endHour * 60;
        const maxTotalEnd = Math.min(MAX_END_MIN, evResizeDrag.startMin + 24 * 60);
        const computeEvEnd = () => {
          if (evResizeDrag.part === "cont") {
            if (relY <= 0) return Math.max(evResizeDrag.startMin + 15, dayMax);
            const overMin = Math.max(15, Math.round(relY / stepPx) * 15);
            return Math.min(maxTotalEnd, dayMax + overMin);
          }
          if (relY <= colRect.height) {
            clearEdgeHold(evResizeDrag);
            const absMin = evResizeDrag.startHour * 60 + Math.round(relY / stepPx) * 15;
            return Math.min(dayMax, Math.max(evResizeDrag.startMin + 15, absMin));
          }
          const overByY = Math.max(15, Math.round((relY - colRect.height) / stepPx) * 15);
          return Math.min(maxTotalEnd, dayMax + Math.max(overByY, evResizeDrag.edgeExtraMin || 0));
        };
        const paintEvResize = (nextEnd) => {
          if (nextEnd === evResizeDrag.curEndMin) return;
          evResizeDrag.curEndMin = nextEnd;
          const day1End = Math.min(dayMax, nextEnd);
          const overflowMin = Math.max(0, nextEnd - dayMax);
          if (evResizeDrag.part === "cont") {
            const hPx = Math.max(15, Math.round((Math.max(15, overflowMin) / 60) * evResizeDrag.hourH) - 2);
            evResizeDrag.card.style.height = `${hPx}px`;
            evResizeDrag.card.classList.toggle("is-compact", hPx < 42);
            const timeEl = evResizeDrag.card.querySelector(".tc-gcal-ev-time");
            if (timeEl) timeEl.textContent = overflowMin > 0 ? `00:00–${formatMinutesToHHMM(overflowMin)}` : `${formatMinutesToHHMM(evResizeDrag.startMin)}–24:00`;
          } else {
            const hPx = Math.max(15, Math.round(((day1End - evResizeDrag.startMin) / 60) * evResizeDrag.hourH) - 2);
            evResizeDrag.card.style.height = `${hPx}px`;
            evResizeDrag.card.classList.toggle("is-compact", hPx < 42);
            evResizeDrag.card.classList.toggle("is-spans-next", overflowMin > 0);
            const timeEl = evResizeDrag.card.querySelector(".tc-gcal-ev-time");
            if (timeEl) timeEl.textContent = formatRangeLabel(evResizeDrag.startMin, nextEnd);
            evResizeDrag.nextGhostEl = syncLiveNextGhost(evResizeDrag.gridBody, evResizeDrag.colIdx + 1, overflowMin, evResizeDrag.hourH, evResizeDrag.titleText, evResizeDrag.clrClass, evResizeDrag.nextGhostEl, false);
          }
        };
        paintEvResize(computeEvEnd());
        if (evResizeDrag.part !== "cont" && relY > colRect.height) {
          maybeTickEdgeHold(evResizeDrag, e.clientY, () => {
            paintEvResize(Math.min(maxTotalEnd, dayMax + Math.max(15, evResizeDrag.edgeExtraMin || 0)));
          });
        }
        return;
      }
      if (evMoveDrag) {
        const dx = e.clientX - evMoveDrag.startClientX;
        const dy = e.clientY - evMoveDrag.startClientY;
        const dist = Math.hypot(dx, dy);
        if (!evMoveDrag.active) {
          const threshold = evMoveDrag.holdReady ? 4 : 6;
          if (dist < threshold) return;
          if (evMoveDrag.holdTimer && typeof clearTimeout === "function") {
            clearTimeout(evMoveDrag.holdTimer);
            evMoveDrag.holdTimer = null;
          }
          evMoveDrag.active = true;
          evMoveDrag.card.classList.remove("is-drag-ready");
          evMoveDrag.card.classList.add("is-dragging");
          evMoveDrag.card.style.left = "2px";
          evMoveDrag.card.style.width = "calc(100% - 4px)";
          evMoveDrag.card.style.zIndex = "120";
          if (document.body) document.body.classList.add("tc-gcal-is-moving");
          hideAllHoverSlots();
        }
        if (typeof e.preventDefault === "function") e.preventDefault();
        autoScrollGcal(evMoveDrag.scrollEl, e.clientY);
        const targetCol = findTargetColumnAtX(evMoveDrag.gridBody, e.clientX);
        if (targetCol && targetCol !== evMoveDrag.curCol) {
          if (evMoveDrag.curCol) evMoveDrag.curCol.classList.remove("is-drop-target");
          targetCol.classList.add("is-drop-target");
          targetCol.appendChild(evMoveDrag.card);
          evMoveDrag.curCol = targetCol;
          evMoveDrag.curColIdx = Number(targetCol.dataset.colIdx) || 0;
          evMoveDrag.curDow = targetCol.dataset.colDow || evMoveDrag.curDow;
          evMoveDrag.curIso = targetCol.dataset.colIso || "";
        } else if (targetCol) {
          targetCol.classList.add("is-drop-target");
        }
        const colRect = evMoveDrag.curCol.getBoundingClientRect();
        const rawTopY = (e.clientY - colRect.top) - evMoveDrag.grabOffsetY;
        const stepPx = evMoveDrag.hourH / 4;
        const dayMax = evMoveDrag.endHour * 60;
        const rawMin = evMoveDrag.startHour * 60 + Math.round(rawTopY / stepPx) * 15;
        const maxStart = dayMax - 15;
        const nextStart = Math.max(evMoveDrag.startHour * 60, Math.min(maxStart, rawMin));
        const nextEnd = Math.min(MAX_END_MIN, nextStart + Math.min(24 * 60, evMoveDrag.durationMin));
        evMoveDrag.curStartMin = nextStart;
        evMoveDrag.curEndMin = nextEnd;
        const day1End = Math.min(dayMax, nextEnd);
        const overflowMin = Math.max(0, nextEnd - dayMax);
        const topPx = Math.max(1, Math.round(((nextStart - evMoveDrag.startHour * 60) / 60) * evMoveDrag.hourH) + 1);
        const hPx = Math.max(15, Math.round(((day1End - nextStart) / 60) * evMoveDrag.hourH) - 2);
        evMoveDrag.card.style.top = `${topPx}px`;
        evMoveDrag.card.style.height = `${hPx}px`;
        evMoveDrag.card.classList.toggle("is-compact", hPx < 42);
        evMoveDrag.card.classList.toggle("is-spans-next", overflowMin > 0);
        const timeEl = evMoveDrag.card.querySelector(".tc-gcal-ev-time");
        if (timeEl) timeEl.textContent = formatRangeLabel(nextStart, nextEnd);
        evMoveDrag.nextGhostEl = syncLiveNextGhost(evMoveDrag.gridBody, evMoveDrag.curColIdx + 1, overflowMin, evMoveDrag.hourH, evMoveDrag.titleText, evMoveDrag.clrClass, evMoveDrag.nextGhostEl, false);
        return;
      }
      if (resizeDrag) {
        autoScrollGcal(resizeDrag.scrollEl, e.clientY);
        const colRect = resizeDrag.col.getBoundingClientRect();
        const relY = e.clientY - colRect.top;
        const stepPx = resizeDrag.hourH / 4;
        const dayMax = resizeDrag.endHour * 60;
        const maxTotalEnd = Math.min(MAX_END_MIN, resizeDrag.startMin + 24 * 60);
        let nextEndRaw;
        if (resizeDrag.part === "next") {
          clearEdgeHold(resizeDrag);
          nextEndRaw = relY > 0 ? Math.min(maxTotalEnd, dayMax + Math.max(15, Math.ceil(relY / stepPx) * 15)) : dayMax;
        } else if (relY <= colRect.height) {
          clearEdgeHold(resizeDrag);
          const absMin = resizeDrag.startHour * 60 + Math.ceil(relY / stepPx) * 15;
          nextEndRaw = Math.min(dayMax, Math.max(resizeDrag.startMin + 15, absMin));
        } else {
          const overByY = Math.max(15, Math.ceil((relY - colRect.height) / stepPx) * 15);
          nextEndRaw = Math.min(maxTotalEnd, dayMax + Math.max(overByY, resizeDrag.edgeExtraMin || 0));
          maybeTickEdgeHold(resizeDrag, e.clientY, () => {
            applyResizeDragSpan(resizeDrag, Math.min(maxTotalEnd, dayMax + Math.max(15, resizeDrag.edgeExtraMin || 0)));
          });
        }
        applyResizeDragSpan(resizeDrag, nextEndRaw);
        return;
      }
      if (popDrag) {
        const dx = e.clientX - popDrag.startX;
        const dy = e.clientY - popDrag.startY;
        const maxLeft = Math.max(12, (typeof window !== "undefined" ? window.innerWidth : 1200) - popDrag.width - 12);
        const maxTop = Math.max(12, (typeof window !== "undefined" ? window.innerHeight : 800) - popDrag.height - 12);
        const left = Math.round(Math.max(12, Math.min(maxLeft, popDrag.origLeft + dx)));
        const top = Math.round(Math.max(12, Math.min(maxTop, popDrag.origTop + dy)));
        popDrag.pop.style.position = "fixed";
        popDrag.pop.style.left = `${left}px`;
        popDrag.pop.style.top = `${top}px`;
        popDrag.pop.style.right = "auto";
        popDrag.pop.dataset.dragged = "1";
        _savedPopPos = { left, top, dragged: true };
        return;
      }
      if (gridDrag) {
        autoScrollGcal(gridDrag.scrollEl, e.clientY);
        const colRect = gridDrag.col.getBoundingClientRect();
        gridDrag.colRectH = colRect.height;
        const rawRelY = e.clientY - colRect.top;
        if (Math.abs(e.clientY - gridDrag.startClientY) >= 5) gridDrag.moved = true;
        const stepPx = gridDrag.hourH / 4;
        applyGridDragSpan(gridDrag, rawRelY, stepPx);
        if (rawRelY > colRect.height) {
          maybeTickEdgeHold(gridDrag, e.clientY, () => {
            const curRect = gridDrag.col.getBoundingClientRect();
            applyGridDragSpan(gridDrag, curRect.height + 1, stepPx);
          });
        }
        return;
      }
      const target = e.target;
      if (!target || typeof target.closest !== "function") return;
      const col = target.closest(".tc-gcal-col[data-col-dow]");
      if (!col || target.closest(".tc-gcal-ev") || target.closest(".tc-gcal-draft-ev") || target.closest(".tc-gcal-pop")) {
        hideAllHoverSlots();
        return;
      }
      const hoverEl = col.querySelector(".tc-gcal-hover-slot");
      if (!hoverEl || typeof col.getBoundingClientRect !== "function") return;
      const rect = col.getBoundingClientRect();
      const hourH = Number(col.dataset.hourH) || 60;
      const startHour = col.dataset.startHour !== undefined ? Number(col.dataset.startHour) : 0;
      const endHour = col.dataset.endHour !== undefined ? Number(col.dataset.endHour) : 24;
      const stepPx = hourH / 4;
      const relY = Math.max(0, Math.min(rect.height - stepPx, e.clientY - rect.top));
      const qIdx = Math.floor(relY / stepPx);
      const qMin = Math.min(endHour * 60 - 15, startHour * 60 + qIdx * 15);
      hideAllHoverSlots();
      hoverEl.style.top = `${Math.round(qIdx * stepPx)}px`;
      hoverEl.style.height = `${Math.round(stepPx)}px`;
      hoverEl.textContent = `+ ${formatMinutesToHHMM(qMin)}`;
      hoverEl.classList.add("is-visible");
    });

    document.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || !e.target || typeof e.target.closest !== "function") return;
      const evResizeHandle = e.target.closest("[data-gcal-ev-resize='1']");
      if (evResizeHandle) {
        const card = evResizeHandle.closest(".tc-gcal-ev.is-selected");
        const col = card && card.closest(".tc-gcal-col[data-col-dow]");
        if (card && !card.classList.contains("is-gcal") && col && typeof col.getBoundingClientRect === "function") {
          e.preventDefault();
          e.stopPropagation();
          const startMin = Number(card.dataset.startMin);
          const endMin = Number(card.dataset.endMin);
          if (!Number.isFinite(startMin) || !Number.isFinite(endMin)) return;
          const timeEl = card.querySelector(".tc-gcal-ev-time");
          const titleEl = card.querySelector(".tc-gcal-ev-title");
          const clrClass = Array.from(card.classList || []).find((c) => c.indexOf("is-clr-") === 0) || "is-clr-blue";
          evResizeDrag = {
            card,
            col,
            gridBody: col.closest(".tc-gcal-body"),
            scrollEl: col.closest(".tc-gcal-scroll"),
            colIdx: Number(col.dataset.colIdx) || 0,
            part: card.dataset.evPart || "single",
            titleText: titleEl ? titleEl.textContent : "",
            clrClass,
            isStudent: Boolean(col.closest("#study-week-strip")),
            evKey: card.dataset.evKey || "",
            origDow: card.dataset.dow || col.dataset.colDow || "",
            origIso: card.dataset.evIso || col.dataset.colIso || "",
            hourH: Number(col.dataset.hourH) || 60,
            startHour: col.dataset.startHour !== undefined ? Number(col.dataset.startHour) : 0,
            endHour: col.dataset.endHour !== undefined ? Number(col.dataset.endHour) : 24,
            startMin,
            origEndMin: endMin,
            curEndMin: endMin,
            nextGhostEl: null,
            edgeTimer: null,
            edgeExtraMin: 0,
            origStyles: {
              height: card.style.height,
              compact: card.classList.contains("is-compact"),
              timeText: timeEl ? timeEl.textContent : ""
            }
          };
          card.classList.add("is-resizing");
          hideAllHoverSlots();
          if (document.body) document.body.classList.add("tc-gcal-is-dragging");
        }
        return;
      }
      const resizeHandle = e.target.closest("[data-gcal-resize='1']");
      if (resizeHandle) {
        const draftEl = resizeHandle.closest(".tc-gcal-draft-ev");
        const col = draftEl && draftEl.closest(".tc-gcal-col[data-col-dow]");
        if (draftEl && col && typeof col.getBoundingClientRect === "function") {
          e.preventDefault();
          const isStudent = Boolean(col.closest("#study-week-strip"));
          const part = resizeHandle.dataset.gcalResizePart || (draftEl.id === "tc-gcal-draft-ev-next" ? "next" : "start");
          const gridBody = col.closest(".tc-gcal-body");
          const colIdx = Number(col.dataset.colIdx) || 0;
          const primaryColIdx = part === "next" ? Math.max(0, colIdx - 1) : colIdx;
          const primaryDraftEl = document.getElementById("tc-gcal-draft-ev");
          const nextDraftEl = document.getElementById("tc-gcal-draft-ev-next");
          const clrClass = Array.from(draftEl.classList || []).find((c) => c.indexOf("is-clr-") === 0) || "is-clr-blue";
          const hourH = Number(col.dataset.hourH) || 60;
          const startHour = col.dataset.startHour !== undefined ? Number(col.dataset.startHour) : 0;
          const endHour = col.dataset.endHour !== undefined ? Number(col.dataset.endHour) : 24;
          let startMin = 14 * 60;
          let curEndMin = 15 * 60;
          if (isStudent && EGE.views && EGE.views.marketplace && typeof EGE.views.marketplace.getStudyCalDraftTimes === "function") {
            const stuTimes = EGE.views.marketplace.getStudyCalDraftTimes();
            startMin = stuTimes.startMin;
            curEndMin = stuTimes.endMin;
          } else {
            const st = tState();
            startMin = parseTimeToMinutes(st.calAddHour || "14:00", 14 * 60);
            curEndMin = parseEndTimeToMinutes(st.calAddEndHour, startMin, Math.min(MAX_END_MIN, startMin + 60), false);
          }
          resizeDrag = {
            col,
            gridBody,
            scrollEl: col.closest(".tc-gcal-scroll"),
            part,
            primaryColIdx,
            draftEl,
            primaryDraftEl,
            nextDraftEl,
            tempNextDraftEl: null,
            hadNextAtStart: Boolean(nextDraftEl),
            clrClass,
            isStudent,
            hourH,
            startHour,
            endHour,
            startMin,
            curEndMin,
            edgeTimer: null,
            edgeExtraMin: 0
          };
          if (document.body) document.body.classList.add("tc-gcal-is-dragging");
        }
        return;
      }
      const dragBar = e.target.closest("[data-gcal-pop-drag='1']");
      if (dragBar) {
        const pop = dragBar.closest(".tc-gcal-pop");
        if (pop && typeof pop.getBoundingClientRect === "function") {
          e.preventDefault();
          const r = pop.getBoundingClientRect();
          popDrag = { pop, startX: e.clientX, startY: e.clientY, origLeft: r.left, origTop: r.top, width: r.width, height: r.height };
        }
        return;
      }
      const evCard = e.target.closest(".tc-gcal-ev");
      if (evCard) {
        if (evCard.classList.contains("is-gcal") || evCard.dataset.evKind === "gcal") return;
        const col = evCard.closest(".tc-gcal-col[data-col-dow]");
        if (!col || typeof col.getBoundingClientRect !== "function" || typeof evCard.getBoundingClientRect !== "function") return;
        const origStartMin = Number(evCard.dataset.startMin);
        const origEndMin = Number(evCard.dataset.endMin);
        if (!Number.isFinite(origStartMin) || !Number.isFinite(origEndMin)) return;
        const cardRect = evCard.getBoundingClientRect();
        const grabOffsetY = Math.max(0, Math.min(cardRect.height, e.clientY - cardRect.top));
        const timeEl = evCard.querySelector(".tc-gcal-ev-time");
        const titleEl = evCard.querySelector(".tc-gcal-ev-title");
        const clrClass = Array.from(evCard.classList || []).find((c) => c.indexOf("is-clr-") === 0) || "is-clr-blue";
        const moveRef = {
          card: evCard,
          origCol: col,
          curCol: col,
          curColIdx: Number(col.dataset.colIdx) || 0,
          titleText: titleEl ? titleEl.textContent : "",
          clrClass,
          nextGhostEl: null,
          isStudent: Boolean(col.closest("#study-week-strip")),
          gridBody: col.closest(".tc-gcal-body"),
          scrollEl: col.closest(".tc-gcal-scroll"),
          evKey: evCard.dataset.evKey || "",
          origDow: evCard.dataset.dow || col.dataset.colDow || "",
          origIso: evCard.dataset.evIso || col.dataset.colIso || "",
          curDow: evCard.dataset.dow || col.dataset.colDow || "",
          curIso: evCard.dataset.evIso || col.dataset.colIso || "",
          hourH: Number(col.dataset.hourH) || 60,
          startHour: col.dataset.startHour !== undefined ? Number(col.dataset.startHour) : 0,
          endHour: col.dataset.endHour !== undefined ? Number(col.dataset.endHour) : 24,
          startClientX: e.clientX,
          startClientY: e.clientY,
          grabOffsetY,
          origStartMin,
          origEndMin,
          durationMin: Math.max(15, origEndMin - origStartMin),
          curStartMin: origStartMin,
          curEndMin: origEndMin,
          active: false,
          holdReady: false,
          holdTimer: null,
          origStyles: {
            top: evCard.style.top,
            left: evCard.style.left,
            width: evCard.style.width,
            height: evCard.style.height,
            zIndex: evCard.style.zIndex,
            timeText: timeEl ? timeEl.textContent : ""
          }
        };
        if (typeof setTimeout === "function") {
          moveRef.holdTimer = setTimeout(() => {
            if (evMoveDrag === moveRef && !moveRef.active) {
              moveRef.holdReady = true;
              evCard.classList.add("is-drag-ready");
            }
          }, 180);
        }
        evMoveDrag = moveRef;
        return;
      }
      const col = e.target.closest(".tc-gcal-col[data-col-dow]");
      if (!col || e.target.closest(".tc-gcal-draft-ev") || e.target.closest(".tc-gcal-pop")) return;
      const existingPop = document.getElementById("tc-gcal-pop");
      if (existingPop && !existingPop.contains(e.target)) return;
      if (typeof col.getBoundingClientRect !== "function") return;
      const rect = col.getBoundingClientRect();
      const hourH = Number(col.dataset.hourH) || 60;
      const startHour = col.dataset.startHour !== undefined ? Number(col.dataset.startHour) : 0;
      const endHour = col.dataset.endHour !== undefined ? Number(col.dataset.endHour) : 24;
      const stepPx = hourH / 4;
      const relY = Math.max(0, Math.min(rect.height - stepPx, e.clientY - rect.top));
      const anchorMin = Math.min(endHour * 60 - 15, startHour * 60 + Math.floor(relY / stepPx) * 15);
      const draftEl = document.createElement("div");
      draftEl.className = "tc-gcal-draft-ev is-clr-blue is-live-drag";
      draftEl.style.top = `${Math.round(((anchorMin - startHour * 60) / 60) * hourH)}px`;
      draftEl.style.height = `${Math.round(hourH - 1)}px`;
      draftEl.innerHTML = `<span class="tc-gcal-ev-title">(Без названия)</span><span class="tc-gcal-ev-time num">${esc(formatRangeLabel(anchorMin, Math.min(MAX_END_MIN, anchorMin + 60)))}</span>`;
      col.appendChild(draftEl);
      gridDrag = {
        col,
        gridBody: col.closest(".tc-gcal-body"),
        scrollEl: col.closest(".tc-gcal-scroll"),
        draftEl,
        nextDraftEl: null,
        colRectH: rect.height,
        isStudent: Boolean(col.closest("#study-week-strip")),
        dow: col.dataset.colDow || "6",
        dayIso: col.dataset.colIso || "",
        colIdx: Number(col.dataset.colIdx) || 0,
        hourH,
        startHour,
        endHour,
        startClientY: e.clientY,
        anchorRelY: relY,
        anchorMin,
        startMin: anchorMin,
        endMin: Math.min(MAX_END_MIN, anchorMin + 60),
        moved: false,
        edgeTimer: null,
        edgeExtraMin: 0
      };
      hideAllHoverSlots();
      if (document.body) document.body.classList.add("tc-gcal-is-dragging");
    });

    const finishPointerOps = (e) => {
      const isCancel = Boolean(e && e.type === "pointercancel");
      if (document.body) {
        document.body.classList.remove("tc-gcal-is-dragging");
        document.body.classList.remove("tc-gcal-is-moving");
      }
      if (evResizeDrag) {
        const er = evResizeDrag;
        evResizeDrag = null;
        clearEdgeHold(er);
        if (er.nextGhostEl && er.nextGhostEl.parentNode) er.nextGhostEl.parentNode.removeChild(er.nextGhostEl);
        er.card.classList.remove("is-resizing", "is-spans-next");
        _gcalSupprClickUntil = Date.now() + 350;
        if (isCancel || er.curEndMin === er.origEndMin) {
          restoreEvCardDom(er.card, null, er.origStyles);
          return;
        }
        const payload = {
          evKey: er.evKey,
          fromDow: er.origDow,
          fromIso: er.origIso,
          dow: er.origDow,
          dayIso: er.origIso,
          startMin: er.startMin,
          endMin: er.curEndMin,
          mode: "resize"
        };
        if (er.isStudent && EGE.views && EGE.views.marketplace && typeof EGE.views.marketplace.updateStudyCalEventSchedule === "function") {
          EGE.views.marketplace.updateStudyCalEventSchedule(payload);
        } else {
          updateGcalEventSchedule(payload);
        }
        return;
      }
      if (evMoveDrag) {
        const em = evMoveDrag;
        evMoveDrag = null;
        if (em.holdTimer && typeof clearTimeout === "function") clearTimeout(em.holdTimer);
        if (em.nextGhostEl && em.nextGhostEl.parentNode) em.nextGhostEl.parentNode.removeChild(em.nextGhostEl);
        em.card.classList.remove("is-drag-ready", "is-dragging");
        clearDropTargets();
        if (!em.active) return;
        _gcalSupprClickUntil = Date.now() + 350;
        const changed = em.curStartMin !== em.origStartMin || String(em.curDow) !== String(em.origDow) || (em.curIso && em.origIso && em.curIso !== em.origIso);
        if (isCancel || !changed) {
          restoreEvCardDom(em.card, em.origCol, em.origStyles);
          return;
        }
        const payload = {
          evKey: em.evKey,
          fromDow: em.origDow,
          fromIso: em.origIso,
          dow: em.curDow,
          dayIso: em.curIso,
          startMin: em.curStartMin,
          endMin: em.curEndMin,
          mode: "move"
        };
        if (em.isStudent && EGE.views && EGE.views.marketplace && typeof EGE.views.marketplace.updateStudyCalEventSchedule === "function") {
          EGE.views.marketplace.updateStudyCalEventSchedule(payload);
        } else {
          updateGcalEventSchedule(payload);
        }
        return;
      }
      if (resizeDrag) {
        const rd = resizeDrag;
        resizeDrag = null;
        clearEdgeHold(rd);
        if (rd.tempNextDraftEl && rd.tempNextDraftEl.parentNode) rd.tempNextDraftEl.parentNode.removeChild(rd.tempNextDraftEl);
        const wasStudent = Boolean(rd.isStudent);
        const endStr = formatEndValue(rd.curEndMin);
        if (wasStudent && EGE.views && EGE.views.marketplace && typeof EGE.views.marketplace.setStudyCalDraftEnd === "function") {
          EGE.views.marketplace.setStudyCalDraftEnd(endStr);
        } else {
          const st = tState();
          st.calAddEndHour = endStr;
          if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
        }
        return;
      }
      if (popDrag) {
        popDrag = null;
        return;
      }
      if (gridDrag) {
        const gd = gridDrag;
        gridDrag = null;
        clearEdgeHold(gd);
        if (gd.draftEl && gd.draftEl.parentNode) gd.draftEl.parentNode.removeChild(gd.draftEl);
        if (gd.nextDraftEl && gd.nextDraftEl.parentNode) gd.nextDraftEl.parentNode.removeChild(gd.nextDraftEl);
        _gcalSupprClickUntil = Date.now() + 260;
        const sMin = gd.startMin;
        const eMin = gd.moved ? gd.endMin : Math.min(MAX_END_MIN, gd.anchorMin + 60);
        if (gd.isStudent && EGE.views && EGE.views.marketplace && typeof EGE.views.marketplace.openStudyCalAddDraft === "function") {
          EGE.views.marketplace.openStudyCalAddDraft({ dow: gd.dow, dayIso: gd.dayIso, colIdx: gd.colIdx, startMin: sMin, endMin: eMin });
        } else {
          openCalAddDraft({ dow: gd.dow, dayIso: gd.dayIso, colIdx: gd.colIdx, startMin: sMin, endMin: eMin });
        }
      }
    };
    document.addEventListener("pointerup", finishPointerOps);
    document.addEventListener("pointercancel", finishPointerOps);
    document.addEventListener("scroll", (e) => {
      const tgt = e && e.target;
      if (!tgt || !tgt.classList || !tgt.classList.contains("tc-gcal-scroll")) return;
      _savedGcalScrollTop = tgt.scrollTop;
      const pop = document.getElementById("tc-gcal-pop");
      if (pop && (!pop.dataset || pop.dataset.dragged !== "1")) {
        positionGcalPopover();
      }
    }, true);
    document.addEventListener("click", (e) => {
      if (Date.now() < _gcalSupprClickUntil && e.target && typeof e.target.closest === "function" && (e.target.closest(".tc-gcal-cell") || e.target.closest(".tc-gcal-ev"))) {
        e.preventDefault();
        e.stopPropagation();
      }
    }, true);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (evResizeDrag || evMoveDrag) {
          if (document.body) {
            document.body.classList.remove("tc-gcal-is-dragging");
            document.body.classList.remove("tc-gcal-is-moving");
          }
          if (evResizeDrag) {
            const er = evResizeDrag;
            evResizeDrag = null;
            clearEdgeHold(er);
            if (er.nextGhostEl && er.nextGhostEl.parentNode) er.nextGhostEl.parentNode.removeChild(er.nextGhostEl);
            er.card.classList.remove("is-resizing", "is-spans-next");
            restoreEvCardDom(er.card, null, er.origStyles);
          }
          if (evMoveDrag) {
            const em = evMoveDrag;
            evMoveDrag = null;
            if (em.holdTimer && typeof clearTimeout === "function") clearTimeout(em.holdTimer);
            if (em.nextGhostEl && em.nextGhostEl.parentNode) em.nextGhostEl.parentNode.removeChild(em.nextGhostEl);
            em.card.classList.remove("is-drag-ready", "is-dragging");
            clearDropTargets();
            restoreEvCardDom(em.card, em.origCol, em.origStyles);
          }
          return;
        }
        const st = tState();
        if (st && (st.calAddOpen || st.waPanelOpen || st.calImportOpen)) {
          st.calAddOpen = false;
          st.calAddDraft = null;
          st.waPanelOpen = false;
          st.calImportOpen = false;
          if (typeof getCtx().scheduleRender === "function") getCtx().scheduleRender();
        }
        if (EGE.views && EGE.views.marketplace && typeof EGE.views.marketplace.closeStudyCalPopovers === "function") {
          EGE.views.marketplace.closeStudyCalPopovers();
        }
      }
    });
  }
  bindGcalGridInteractions();

  Object.assign(TC, {
    GCAL_MINI_WD,
    TZ_OPTIONS,
    capFirstStr,
    parseUtcOffsetMin,
    shiftRangeByTz,
    parseTimeToMinutes,
    parseEndTimeToMinutes,
    formatMinutesToHHMM,
    formatEndValue,
    formatRangeLabel,
    snapToQuarter,
    layoutOverlapEvents,
    formatWeekMonthHeading,
    buildMiniMonthModel,
    positionGcalPopover,
    getSavedGcalPopPos,
    resetGcalPopPos,
    scheduleRestoreGcalScroll,
    setSavedGcalScrollTop: (v) => { _savedGcalScrollTop = v; },
    QUARTER_TIMES_START,
    QUARTER_TIMES_END,
    openCalAddDraft,
    updateGcalEventSchedule,
    collectTutorStudents,
    renderCalendarTab,
    formatWaReminderText,
    studentWaHref,
    studentReminderUrl,
    renderStudentsTab,
    renderLeadsTab
  });
})();
