/* Маркетплейс репетиторов: каталог, фильтры (вкл. Якутск/Москва), минимальная подписка от 5к, модалка записи и вкладка «Учёба». */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : window;
  const EGE = (root.EGE = root.EGE || {});
  const {
    esc, plural, initials,
    WEEK_DAYS_RU: WEEK_DAYS_UI, SCHED_HOURS_RU: SCHED_HOURS,
    sortDows, formatDaysShort, formatWeeklyBotPhrase
  } = EGE.utils;
  const { icon, brandLockupHTML } = EGE.ui;
  const { isValidHHMM, bidBtnLabelHTML, sakhaBidInnerHTML, priceHeadlineHTML, priceDiffTagsHTML, hhSelectHTML, hhMultiSelectHTML, tutorAvatarHTML } = EGE.hh;
  const MIN_ACTION_BALANCE = 490;
  const STU_CAL_LS_KEY = "vektor-ege:student-cal";
  const GCAL_MINI_WD_FALLBACK = ["П", "В", "С", "Ч", "П", "С", "В"];
  const TZ_FALLBACK = [
    { id: "UTC+3", label: "Москва (UTC+3)" },
    { id: "UTC+5", label: "Екатеринбург (UTC+5)" },
    { id: "UTC+7", label: "Новосибирск (UTC+7)" },
    { id: "UTC+9", label: "Якутск (UTC+9)" }
  ];

  function getGcalMod() {
    return (EGE.gcal && typeof EGE.gcal === "object") ? EGE.gcal : {};
  }

  function getTcCal() {
    return (EGE._tutorCab && typeof EGE._tutorCab === "object") ? EGE._tutorCab : {};
  }

  function studyTodayIso(csObj) {
    const stuTz = String((csObj && csObj.timezone) || "UTC+3");
    const g = getGcalMod();
    if (g && typeof g.todayIsoInTz === "function") return g.todayIsoInTz(stuTz);
    const tc = getTcCal();
    const tzOffsetMin = typeof tc.parseUtcOffsetMin === "function" ? tc.parseUtcOffsetMin(stuTz) : 180;
    const nowInTz = new Date(Date.now() + tzOffsetMin * 60000);
    return `${nowInTz.getUTCFullYear()}-${String(nowInTz.getUTCMonth() + 1).padStart(2, "0")}-${String(nowInTz.getUTCDate()).padStart(2, "0")}`;
  }

  function parseMinSafe(raw, fallbackMin) {
    const g = getGcalMod();
    if (typeof g.parseTimeToMinutes === "function") return g.parseTimeToMinutes(raw, fallbackMin);
    const tc = getTcCal();
    if (typeof tc.parseTimeToMinutes === "function") return tc.parseTimeToMinutes(raw, fallbackMin);
    const m = String(raw || "").trim().match(/^(\d{1,2}):(\d{2})$/);
    if (!m) return fallbackMin;
    const hh = Number(m[1]);
    const mm = Number(m[2]);
    return (Number.isFinite(hh) && Number.isFinite(mm)) ? Math.max(0, Math.min(1440, hh * 60 + mm)) : fallbackMin;
  }

  function fmtMinSafe(mins) {
    const g = getGcalMod();
    if (typeof g.formatMinutesToHHMM === "function") return g.formatMinutesToHHMM(mins);
    const tc = getTcCal();
    if (typeof tc.formatMinutesToHHMM === "function") return tc.formatMinutesToHHMM(mins);
    const clamped = Math.max(0, Math.min(1440, Math.round(mins)));
    return `${String(Math.floor(clamped / 60)).padStart(2, "0")}:${String(clamped % 60).padStart(2, "0")}`;
  }

  function snapQuarterSafe(mins, maxMin) {
    const g = getGcalMod();
    if (maxMin > 1440 && typeof g.snapToQuarterRange === "function") return g.snapToQuarterRange(mins, maxMin);
    if (typeof g.snapToQuarter === "function" && (!maxMin || maxMin <= 1440)) return g.snapToQuarter(mins);
    const tc = getTcCal();
    if (typeof tc.snapToQuarter === "function" && (!maxMin || maxMin <= 1440)) return tc.snapToQuarter(mins);
    const cap = maxMin > 0 ? maxMin : 1440;
    return Math.max(0, Math.min(cap, Math.round((Number(mins) || 0) / 15) * 15));
  }

  function parseEndSafe(raw, startMin, fallbackMin, explicitNextDay) {
    const g = getGcalMod();
    if (typeof g.parseEndTimeToMinutes === "function") return g.parseEndTimeToMinutes(raw, startMin, fallbackMin, explicitNextDay);
    const base = parseMinSafe(String(raw || "").replace(/\+1$/, ""), fallbackMin);
    return (/\+1$/.test(String(raw || "")) || explicitNextDay) ? Math.max(1440, 1440 + base) : base;
  }

  function fmtEndValSafe(endMin) {
    const g = getGcalMod();
    if (typeof g.formatEndValue === "function") return g.formatEndValue(endMin);
    return endMin > 1440 ? `${fmtMinSafe(endMin - 1440)}+1` : fmtMinSafe(endMin);
  }

  function fmtRangeSafe(startMin, endMin) {
    const g = getGcalMod();
    if (typeof g.formatRangeLabel === "function") return g.formatRangeLabel(startMin, endMin);
    return `${fmtMinSafe(startMin)}–${endMin > 1440 ? `${fmtMinSafe(endMin - 1440)} (+1 д.)` : fmtMinSafe(endMin)}`;
  }

  function defaultStudentCalState() {
    let defaultTz = "UTC+3";
    try {
      const p = typeof _ctx.profile === "function" ? _ctx.profile() : null;
      if (p && p.tz && /^UTC[+-]\d{1,2}$/i.test(String(p.tz).trim())) defaultTz = String(p.tz).trim();
    } catch (_) {}
    return {
      timezone: defaultTz,
      desktopMode: "week",
      asideCollapsed: false,
      inspectorOpen: false,
      selectedEvKey: "",
      filters: { lessons: true, custom: true },
      customEvents: []
    };
  }

  let _stuCalCache = null;

  function sCalState() {
    if (_stuCalCache) return _stuCalCache;
    const def = defaultStudentCalState();
    let saved = null;
    try {
      if (typeof localStorage !== "undefined") {
        const raw = localStorage.getItem(STU_CAL_LS_KEY);
        if (raw) {
          const parsed = JSON.parse(raw);
          if (parsed && typeof parsed === "object") saved = parsed;
        }
      }
    } catch (_) {}
    _stuCalCache = Object.assign({}, def, saved || {}, {
      filters: Object.assign({}, def.filters, (saved && saved.filters) || {}),
      customEvents: (saved && Array.isArray(saved.customEvents)) ? saved.customEvents.filter((x) => x && typeof x === "object") : []
    });
    return _stuCalCache;
  }

  function saveStudentCal() {
    try {
      if (typeof localStorage === "undefined") return;
      const cs = sCalState();
      localStorage.setItem(STU_CAL_LS_KEY, JSON.stringify({
        timezone: cs.timezone,
        desktopMode: cs.desktopMode,
        asideCollapsed: Boolean(cs.asideCollapsed),
        inspectorOpen: Boolean(cs.inspectorOpen),
        selectedEvKey: String(cs.selectedEvKey || ""),
        filters: cs.filters || { lessons: true, custom: true },
        customEvents: Array.isArray(cs.customEvents) ? cs.customEvents : []
      }));
    } catch (_) {}
  }

  function stuDraftState() {
    const ui = getUi();
    if (!ui.stuCal || typeof ui.stuCal !== "object") {
      ui.stuCal = {
        calAddOpen: false,
        calAddDayIso: "",
        calAddDow: "",
        calAddHour: "14:00",
        calAddEndHour: "15:00",
        calAddDraft: null
      };
    }
    return ui.stuCal;
  }

  function openStudyCalAddDraft(opts) {
    opts = opts || {};
    const ui = getUi();
    const sd = stuDraftState();
    if (opts.dayIso) ui.studySelectedIso = String(opts.dayIso);
    if (opts.dow != null && opts.dow !== "") sd.calAddDow = String(opts.dow);
    sd.calAddDayIso = String(opts.dayIso || ui.studySelectedIso || "");
    const rawStart = opts.startMin != null ? Number(opts.startMin) : parseMinSafe(opts.hour || "14:00", 14 * 60);
    const startMin = Math.max(0, Math.min(23 * 60 + 45, snapQuarterSafe(rawStart)));
    const fallbackEnd = Math.min(2880, startMin + 60);
    const rawEnd = opts.endMin != null ? Number(opts.endMin) : parseEndSafe(opts.endHour, startMin, fallbackEnd, Boolean(opts.endNextDay));
    const maxEnd = Math.min(2880, startMin + 24 * 60);
    const endMin = Math.min(maxEnd, Math.max(startMin + 15, snapQuarterSafe(rawEnd, maxEnd)));
    sd.calAddHour = fmtMinSafe(startMin);
    sd.calAddEndHour = fmtEndValSafe(endMin);
    sd.calAddOpen = true;
    const prev = (opts.keepDraft && sd.calAddDraft && typeof sd.calAddDraft === "object") ? sd.calAddDraft : null;
    const tc = getTcCal();
    if (!opts.keepDraft && typeof tc.resetGcalPopPos === "function") tc.resetGcalPopPos();
    sd.calAddDraft = Object.assign({
      editKey: String(opts.editKey || ""),
      type: (opts.type && ["event", "task"].includes(opts.type)) ? opts.type : "event",
      title: opts.title != null ? String(opts.title) : "",
      videoUrl: opts.videoUrl != null ? String(opts.videoUrl) : "",
      location: opts.location != null ? String(opts.location) : "",
      note: opts.note != null ? String(opts.note) : "",
      weekly: Boolean(opts.weekly),
      color: (opts.color && ["blue", "amber", "green", "purple", "rose"].includes(opts.color)) ? opts.color : "blue",
      colIdx: Number.isInteger(Number(opts.colIdx)) ? Number(opts.colIdx) : -1,
      _entering: !opts.keepDraft
    }, prev || {});
    if (opts.type && ["event", "task"].includes(opts.type)) sd.calAddDraft.type = opts.type;
    if (typeof document !== "undefined" && typeof tc.setSavedGcalScrollTop === "function") {
      const sc = document.querySelector("#study-week-strip .tc-gcal-scroll");
      if (sc) {
        const curTop = sc.scrollTop;
        const viewH = sc.clientHeight || 520;
        const evTop = Math.max(0, startMin - 45);
        tc.setSavedGcalScrollTop((evTop < curTop || evTop > curTop + viewH - 120) ? evTop : curTop);
      }
    }
    if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
    if (typeof setTimeout === "function" && typeof document !== "undefined" && typeof document.getElementById === "function") {
      setTimeout(() => {
        if (typeof tc.positionGcalPopover === "function") tc.positionGcalPopover();
        const gMod = getGcalMod();
        if (typeof gMod.autoResizeGcalNote === "function") gMod.autoResizeGcalNote(document.getElementById("tc-add-note"));
        if (!opts.editKey) {
          const inp = document.getElementById("tc-add-name");
          if (inp && typeof inp.focus === "function") inp.focus();
        }
      }, 20);
    }
  }

  function getStudyCalDraftTimes() {
    const sd = stuDraftState();
    const startMin = parseMinSafe(sd.calAddHour || "14:00", 14 * 60);
    const maxEnd = Math.min(2880, startMin + 24 * 60);
    const endMin = Math.min(maxEnd, Math.max(startMin + 15, parseEndSafe(sd.calAddEndHour, startMin, Math.min(maxEnd, startMin + 60), false)));
    return { startMin, endMin };
  }

  function setStudyCalDraftEnd(endHHMM) {
    const sd = stuDraftState();
    sd.calAddEndHour = String(endHHMM || "15:00");
    if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
  }

  function closeStudyCalPopovers() {
    const sd = stuDraftState();
    if (!sd.calAddOpen) return;
    const cs = sCalState();
    if (sd.calAddDraft && sd.calAddDraft.editKey && cs.selectedEvKey === sd.calAddDraft.editKey) {
      cs.selectedEvKey = "";
    }
    sd.calAddOpen = false;
    sd.calAddDraft = null;
    const tc = getTcCal();
    if (typeof tc.resetGcalPopPos === "function") tc.resetGcalPopPos();
    if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
  }

  function updateStudyCalEventSchedule(opts) {
    opts = opts || {};
    const evKey = String(opts.evKey || "");
    if (!evKey) return false;
    const rawS = Number(opts.startMin);
    const rawE = Number(opts.endMin);
    if (!Number.isFinite(rawS) || !Number.isFinite(rawE)) return false;
    const sMin = Math.max(0, Math.min(23 * 60 + 45, snapQuarterSafe(rawS)));
    const maxEnd = Math.min(2880, sMin + 24 * 60);
    const eMin = Math.min(maxEnd, Math.max(sMin + 15, snapQuarterSafe(rawE, maxEnd)));
    const endNextDay = eMin > 1440;
    const startTime = fmtMinSafe(sMin);
    const endTime = fmtMinSafe(endNextDay ? eMin - 1440 : eMin);
    const rangeTxt = fmtRangeSafe(sMin, eMin);
    const durationMin = Math.max(15, eMin - sMin);
    const ui = getUi();
    const cs = sCalState();
    const TDATA = getTDATA();
    const isMove = opts.mode === "move";
    const targetIso = String(opts.dayIso || opts.fromIso || ui.studySelectedIso || "").trim();
    let targetDow = (opts.dow !== undefined && opts.dow !== null && String(opts.dow) !== "")
      ? String(opts.dow)
      : String(opts.fromDow != null ? opts.fromDow : "");
    if (!targetDow && targetIso) {
      const m = targetIso.match(/^(\d{4})-(\d{2})-(\d{2})$/);
      if (m) {
        const dt = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
        targetDow = String(dt.getUTCDay());
      }
    }
    let dayShortLabel = "";
    if (TDATA && typeof TDATA.buildWeekDays === "function") {
      const rawWeek = Number(ui.studyWeekOffset);
      const weekOff = Number.isFinite(rawWeek) ? Math.max(-12, Math.min(12, Math.trunc(rawWeek))) : 0;
      const wDays = TDATA.buildWeekDays(weekOff, studyTodayIso(cs)) || [];
      const foundD = wDays.find((wd) => (targetIso && wd.iso === targetIso) || (targetDow && String(wd.dow) === targetDow));
      if (foundD && foundD.shortLabel) dayShortLabel = String(foundD.shortLabel);
    }

    let updated = false;
    if (evKey.indexOf("ev:") === 0) {
      const eid = evKey.slice(3);
      const ev = (Array.isArray(cs.customEvents) ? cs.customEvents : []).find((x) => x && String(x.id) === eid);
      if (ev) {
        ev.startTime = startTime;
        ev.endTime = endTime;
        ev.endNextDay = endNextDay;
        if (isMove) {
          if (targetDow) ev.dow = targetDow;
          if (targetIso) ev.dayIso = targetIso;
        }
        updated = true;
      }
    } else if (evKey.indexOf("bk:") === 0) {
      const bid = evKey.slice(3);
      const st = getMkt();
      const bk = (Array.isArray(st.bookings) ? st.bookings : []).find((b) => b && String(b.id) === bid);
      if (bk) {
        bk.hour = startTime;
        bk.endHour = endTime;
        bk.endNextDay = endNextDay;
        bk.durationMin = durationMin;
        if (bk.schedulePlan && typeof bk.schedulePlan === "object") {
          bk.schedulePlan.hour = startTime;
          if (isMove && Array.isArray(bk.schedulePlan.dows) && bk.schedulePlan.dows.length) {
            const fromNum = Number(opts.fromDow);
            const toNum = Number(targetDow);
            if (Number.isFinite(fromNum) && Number.isFinite(toNum) && fromNum !== toNum) {
              const nextDows = bk.schedulePlan.dows.map((dVal) => (Number(dVal) === fromNum ? toNum : Number(dVal)));
              bk.schedulePlan.dows = Array.from(new Set(nextDows.filter((n) => Number.isFinite(n))));
            }
          }
        }
        if (isMove) {
          if (targetDow !== "") bk.dow = Number(targetDow);
          if (targetIso) bk.dayIso = targetIso;
          if (dayShortLabel) bk.dayLabel = dayShortLabel;
        }
        if (typeof _ctx.saveMkt === "function") _ctx.saveMkt();
        updated = true;
      }
    }

    if (!updated) return false;
    if (targetIso) ui.studySelectedIso = targetIso;
    cs.selectedEvKey = evKey;
    const tc = getTcCal();
    if (typeof document !== "undefined" && typeof tc.setSavedGcalScrollTop === "function") {
      const sc = document.querySelector("#study-week-strip .tc-gcal-scroll");
      if (sc) tc.setSavedGcalScrollTop(sc.scrollTop);
    }
    saveStudentCal();
    if (typeof _ctx.toast === "function") {
      _ctx.toast(isMove
        ? `Перенесено: ${dayShortLabel ? dayShortLabel + ", " : ""}${rangeTxt}`
        : `Длительность: ${rangeTxt} (${durationMin} мин)`);
    }
    if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
    return true;
  }

  function submitStudyCalAdd(form) {
    if (!form) return false;
    const ui = getUi();
    const cs = sCalState();
    const sd = stuDraftState();
    const draft = (sd.calAddDraft && typeof sd.calAddDraft === "object") ? sd.calAddDraft : {};
    const fd = typeof FormData === "function" ? new FormData(form) : null;
    const pick = (name, defVal) => {
      if (fd && typeof fd.get === "function") {
        const v = fd.get(name);
        if (v !== null && v !== undefined) return String(v).trim();
      }
      if (form.elements && form.elements[name] && form.elements[name].value !== undefined) {
        return String(form.elements[name].value || "").trim();
      }
      return defVal || "";
    };
    const evType = draft.type === "task" ? "task" : "event";
    const startTime = pick("hour", sd.calAddHour || "14:00") || "14:00";
    const sMin = snapQuarterSafe(parseMinSafe(startTime, 14 * 60));
    const maxEnd = Math.min(2880, sMin + 24 * 60);
    const rawEnd = pick("endHour", sd.calAddEndHour || fmtEndValSafe(Math.min(maxEnd, sMin + 60)));
    const eMin = Math.min(maxEnd, Math.max(sMin + 15, snapQuarterSafe(parseEndSafe(rawEnd, sMin, Math.min(maxEnd, sMin + 60), false), maxEnd)));
    const endNextDay = eMin > 1440;
    const endTime = fmtMinSafe(endNextDay ? eMin - 1440 : eMin);
    const title = pick("title", draft.title || "") || (evType === "task" ? "Новая задача" : "Личное событие");
    const location = pick("location", draft.location || "");
    const note = pick("note", draft.note || "");
    const rawVideo = pick("videoUrl", draft.videoUrl || "");
    let videoUrl = "";
    if (rawVideo) {
      const norm = normalizeTelemostUrl(rawVideo);
      if (!norm.ok) {
        if (typeof _ctx.toast === "function") _ctx.toast(norm.error || "Укажите корректную https-ссылку");
        return true;
      }
      videoUrl = norm.url;
      if (/^https:\/\/telemost\.yandex\.(ru|com)\//i.test(videoUrl)) {
        cs.savedTelemostUrl = videoUrl;
      }
    }
    const dayIso = String(sd.calAddDayIso || ui.studySelectedIso || "");
    let dow = sd.calAddDow !== "" ? String(sd.calAddDow) : "";
    if (!dow && dayIso) {
      const m = dayIso.match(/^(\d{4})-(\d{2})-(\d{2})$/);
      if (m) {
        const dt = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
        dow = String(dt.getUTCDay());
      }
    }
    if (!dow) dow = String(new Date().getDay());
    const editKey = String(draft.editKey || "").trim();
    const chosenColor = ["blue", "amber", "green", "purple", "rose"].includes(draft.color) ? draft.color : "blue";
    if (editKey.startsWith("ev:")) {
      const evId = editKey.slice(3);
      const existingEv = (Array.isArray(cs.customEvents) ? cs.customEvents : []).find((x) => x && String(x.id) === evId);
      if (existingEv) {
        existingEv.eventType = evType;
        existingEv.title = title.slice(0, 80);
        existingEv.dow = dow;
        existingEv.dayIso = draft.weekly ? "" : dayIso;
        existingEv.startTime = startTime;
        existingEv.endTime = endTime;
        existingEv.endNextDay = endNextDay;
        existingEv.weekly = Boolean(draft.weekly);
        existingEv.color = chosenColor;
        existingEv.videoUrl = videoUrl;
        existingEv.location = location.slice(0, 80);
        existingEv.note = note.slice(0, 500);
        sd.calAddOpen = false;
        sd.calAddDraft = null;
        cs.selectedEvKey = "";
        const tcClose = getTcCal();
        if (typeof tcClose.resetGcalPopPos === "function") tcClose.resetGcalPopPos();
        saveStudentCal();
        if (typeof _ctx.toast === "function") _ctx.toast("Сохранено ✓");
        if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
        return true;
      }
    }
    if (editKey.startsWith("bk:")) {
      const bkId = editKey.slice(3);
      const mktSt = getMkt();
      const existingBk = (Array.isArray(mktSt.bookings) ? mktSt.bookings : []).find((b) => b && String(b.id) === bkId);
      if (existingBk) {
        existingBk.hour = startTime;
        existingBk.endHour = endTime;
        existingBk.endNextDay = endNextDay;
        existingBk.durationMin = eMin - sMin;
        existingBk.telemostUrl = videoUrl;
        existingBk.format = location.slice(0, 80) || existingBk.format || "Онлайн";
        existingBk.note = note.slice(0, 500);
        sd.calAddOpen = false;
        sd.calAddDraft = null;
        cs.selectedEvKey = "";
        const tcClose = getTcCal();
        if (typeof tcClose.resetGcalPopPos === "function") tcClose.resetGcalPopPos();
        if (typeof _ctx.saveMkt === "function") _ctx.saveMkt();
        saveStudentCal();
        if (typeof _ctx.toast === "function") _ctx.toast("Занятие обновлено ✓");
        if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
        return true;
      }
    }
    const evId = "stu-ev-" + Date.now() + "-" + Math.random().toString(36).slice(2, 6);
    cs.customEvents = Array.isArray(cs.customEvents) ? cs.customEvents : [];
    cs.customEvents.push({
      id: evId,
      eventType: evType,
      title: title.slice(0, 80),
      dow,
      dayIso: draft.weekly ? "" : dayIso,
      startTime,
      endTime,
      endNextDay,
      weekly: Boolean(draft.weekly),
      color: chosenColor,
      videoUrl,
      location: location.slice(0, 80),
      note: note.slice(0, 500),
      done: false
    });
    if (dayIso) ui.studySelectedIso = dayIso;
    cs.inspectorOpen = true;
    cs.selectedEvKey = "ev:" + evId;
    sd.calAddOpen = false;
    sd.calAddDraft = null;
    const tcClose = getTcCal();
    if (typeof tcClose.resetGcalPopPos === "function") tcClose.resetGcalPopPos();
    saveStudentCal();
    if (typeof _ctx.toast === "function") {
      _ctx.toast(evType === "task" ? "Задача добавлена в календарь" : "Событие добавлено в календарь");
    }
    if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
    return true;
  }

  function hasMinBalance(st) {
    return (Number(st && st.balance) || 0) >= MIN_ACTION_BALANCE;
  }

  function ratingBtnHTML(tutor, labelText) {
    if (!tutor) return "";
    const tid = String(tutor.id || "");
    const score = Number(tutor.rating || 5).toFixed(1);
    const cnt = Math.max(0, Number(tutor.reviews) || 0);
    const label = labelText || `★ ${score} (${cnt})`;
    if (!tid) return `<span class="small muted">${esc(label)}</span>`;
    return `<button type="button" class="tutor-rating-btn" data-a="reviews-open" data-id="${esc(tid)}" title="Открыть отзывы преподавателя">${esc(label)}</button>`;
  }

  function findBookingDispute(st, bk) {
    if (!bk) return null;
    const disputes = Array.isArray(st && st.disputes) ? st.disputes : [];
    const hit = disputes.find((d) => d && String(d.bookingId || "") === String(bk.id));
    return hit || bk.dispute || null;
  }

  function findMyBookingReview(TDATA, bk) {
    if (!bk || !TDATA || typeof TDATA.getTutorReviews !== "function") return null;
    const list = TDATA.getTutorReviews(bk.tutorId) || [];
    return list.find((r) => r && r.bookingId && String(r.bookingId) === String(bk.id) && r.mine) || null;
  }

  function bookingTrustActionsHTML(bk, tutor, st) {
    if (!bk) return "";
    const TDATA = getTDATA();
    const acceptedOrDone = bk.status === "accepted" || bk.status === "completed";
    const dispute = findBookingDispute(st, bk);
    const myReview = bk.myReviewRating ? { rating: bk.myReviewRating } : findMyBookingReview(TDATA, bk);
    const gInfo = tutor ? resolveTutorGuarantee(tutor) : { enabled: bk.firstLessonGuarantee !== false };

    const parts = [];
    if (myReview) {
      parts.push(`<button type="button" class="chip-btn on bk-reviewed-btn" data-a="reviews-open" data-id="${esc(bk.tutorId)}" title="Посмотреть ваш отзыв">★ Ваша оценка ${Number(myReview.rating || 5)}</button>`);
    } else if (acceptedOrDone) {
      parts.push(`<button type="button" class="btn soft sm bk-review-btn" data-a="review-open" data-id="${esc(bk.id)}">★ Оценить урок</button>`);
    }

    if (dispute) {
      const dst = String(dispute.status || "open");
      const amount = Number(dispute.refundAmountRub || bk.reserved || bk.offerPrice || 0);
      if (dst === "refunded") {
        parts.push(`<span class="chip confirm">Возврат ${amount > 0 ? amount.toLocaleString("ru-RU") + " ₽" : "проведён"}</span>`);
      } else if (dst === "rejected") {
        parts.push(`<span class="chip muted">Спор закрыт</span>`);
      } else {
        parts.push(`<span class="chip notif">Спор на проверке</span>`);
      }
    } else if (acceptedOrDone) {
      parts.push(`<button type="button" class="btn ghost sm bk-dispute-btn" data-a="dispute-open" data-id="${esc(bk.id)}">${gInfo.enabled ? "Спор / возврат" : "Открыть спор"}</button>`);
    }

    return parts.length ? `<div class="bk-trust-actions">${parts.join("")}</div>` : "";
  }

  let _ctx = {};
  const _localUi = {};

  function configure(ctx) {
    _ctx = ctx || {};
  }

  function getTDATA() {
    return _ctx.TDATA || EGE.tutors || null;
  }

  function getMkt() {
    return typeof _ctx.mkt === "function" ? _ctx.mkt() : { bookings: [], favs: [], balance: 0, initialPaid: false, planId: "trial5k", maxPrice: 2000, day: "all", hour: "all", exam: "all", format: "all", subject: "all", city: "all", sort: "actual" };
  }

  function getUi() {
    return (_ctx && _ctx.ui) ? _ctx.ui : _localUi;
  }

  function isDevDemoMode() {
    return false;
  }

  function renderDataTable(opts) {
    if (EGE.charts && typeof EGE.charts.dataTableHTML === "function") {
      return EGE.charts.dataTableHTML(Object.assign({}, opts, { showColsSwitch: false, showPresetSwitch: false }));
    }
    return "";
  }

  function plansSectionHTML() {
    const TDATA = getTDATA();
    if (!TDATA) return "";
    const st = getMkt();
    const rate = st.calcRate || 800;
    const rates = [800, 1000, 1250, 1500];
    const cards = TDATA.PLANS.map((p) => {
      const picked = st.planId === p.id;
      const lessons = p.balance > 0 ? Math.max(1, Math.floor(p.balance / rate)) : 0;
      const note = p.kind === "ai"
        ? "Безлимит тренажёра ЕГЭ и ИИ-сочинений К1–К12"
        : (p.id === "trial990"
          ? "Полноценный урок 60 мин за 490 ₽ + 100% гарантия замены"
          : (p.id === "minigroup"
            ? "4 урока в группе 3–5 чел. (~548 ₽/урок) + ИИ"
            : (p.balance > 0
              ? `≈ ${lessons} ${plural(lessons, "урок", "урока", "уроков")} по ${rate} ₽/ч с баланса`
              : "Тесты, конспекты и огромная база репетиторов")));
      return `<article class="card pad-lg plan-card${p.featured ? " featured" : ""}${p.super ? " super" : ""}${picked ? " picked" : ""}">
        <div class="plan-card-head">
          <div class="row between" style="gap:8px;flex-wrap:wrap;align-items:center">
            <span class="chip ${p.super || p.featured ? "accent" : (p.kind === "ai" ? "pro" : (p.balance ? "leaf" : ""))}">${esc(p.badge)}</span>
            ${picked ? '<span class="chip good">Выбран сейчас</span>' : ""}
          </div>
          <h3 class="h2 plan-title">${esc(p.name)}</h3>
          <p class="small ink2 plan-tagline">${esc(p.tagline)}</p>
        </div>
        <div class="plan-price-wrap">
          <div class="plan-price num">${esc(p.priceLabel)}</div>
          <div class="small muted">${esc(p.period)} · ${esc(note)}</div>
        </div>
        <div class="plan-cta-wrap">
          <button type="button" class="btn plan-cta-pill${p.super || p.featured ? " is-gemini-grad" : " soft"}${picked && hasMinBalance(st) ? " is-confirmed" : ""}" data-a="mkt-plan" data-id="${p.id}"${picked && hasMinBalance(st) ? ' aria-current="true"' : ""}>${picked && hasMinBalance(st) ? "✓ СБП-баланс активен · " + st.balance.toLocaleString("ru-RU") + " ₽" : esc(p.cta)}</button>
          ${p.balance > 0 ? `<button type="button" class="link-btn small muted" data-a="go" data-v="fees" style="justify-self:center">Как работает СБП-эскроу →</button>` : ""}
        </div>
        <div class="plan-sep" aria-hidden="true"></div>
        <div class="plan-feats-wrap">
          <div class="plan-feats-head">Что входит:</div>
          <ul class="plan-feats">${p.features.map((f) => `<li><span>${esc(f)}</span></li>`).join("")}</ul>
        </div>
      </article>`;
    }).join("");

    const sbpSteps = [
      ["01", "Оплата только через СБП", "QR-код или кнопка вашего банка (АЭБ, Сбер, Т-Банк, ВТБ) за 5 секунд — без привязки карт и карточных наценок."],
      ["02", "Поурочный эскроу-холд", "Деньги не уходят репетитору авансом за месяц: резервируется только сумма ближайшего урока до его завершения."],
      ["03", "Шлюз контактов (WA · TG · MAX)", "Сразу после бронирования урока (от 490 ₽ или на бесплатном пробном) в «Общении» и «Календаре» открываются прямые чаты в мессенджерах."],
      ["04", "100% гарантия замены или возврат", "Если на пробном за 490 ₽ не совпал темп или занятие отменено за ≥ 4 ч — бесплатная замена репетитора либо возврат 100%."]
    ];

    return `<section class="land-sec" id="land-plans" aria-label="Тарифы и СБП-баланс">
      <div class="land-sec-head is-gemini-center">
        <div class="eyebrow">Только СБП · Поурочный эскроу · Прозрачные тарифы</div>
        <h2 class="h2 gemini-plans-h2">Больше возможностей с <span class="gemini-grad-word">Вектор</span></h2>
        <p class="small muted gemini-plans-sub">Гибкая линейка без карточных наценок по СБП: пробный урок <b>490 ₽</b> (или бесплатно у преподавателя), далее любые пополнения от <b>100 ₽</b>. <a href="/fees" data-a="go" data-v="fees" style="color:var(--accent)">Подробнее о платёжке и правилах →</a></p>
        <div class="gemini-rate-tabs" role="group" aria-label="Ставка для расчёта уроков">
          <span class="small muted" style="padding:0 8px">Ставка:</span>
          ${rates.map((r) => `<button type="button" class="chip-btn${rate === r ? " on" : ""}" data-a="mkt-calc" data-rate="${r}">${r} ₽/ч</button>`).join("")}
        </div>
      </div>
      <div class="plan-grid">${cards}</div>
      <div class="card pad-lg stack sbp-explainer-box" id="sbp-escrow-explainer" aria-label="Как работает СБП-платёжка и эскроу">
        <div class="row between" style="gap:10px;flex-wrap:wrap;align-items:center">
          <div class="stack" style="gap:2px">
            <div class="eyebrow">Прозрачная платёжка · СБП-эскроу</div>
            <h3 class="h3">Как проходят оплата по СБП и защита депозита</h3>
          </div>
          <div class="sbp-bank-pills">
            <span class="chip confirm">Только СБП QR</span>
            <span class="chip">АЭБ · Сбер · Т-Банк · ВТБ</span>
            <button type="button" class="btn soft sm" data-a="go" data-v="fees">Полная схема расчётов →</button>
          </div>
        </div>
        <div class="sbp-step-grid">
          ${sbpSteps.map(([num, title, desc]) => `<div class="sbp-step-card">
            <span class="how-num">${num}</span>
            <b>${esc(title)}</b>
            <p class="small ink2">${esc(desc)}</p>
          </div>`).join("")}
        </div>
      </div>
    </section>`;
  }

  function resolveTutorGuarantee(t) {
    const enabled = !!(t && t.firstLessonGuarantee);
    return {
      enabled,
      free: enabled,
      price: enabled ? 0 : null,
      badgeLabel: enabled ? "Возврат за 1-й урок" : "Без бесплатного 1-го",
      label: enabled ? "✓ Возврат за 1-й урок" : "Без бесплатного 1-го",
      modalNote: enabled
        ? "Если первый урок не понравится — вернём 100% оплаты из резерва СБП на баланс сразу после обращения."
        : "Преподаватель не хочет проводить первый урок бесплатно — занятие бронируется по обычной часовой ставке."
    };
  }

  function resolveTutorTrial(t) {
    return resolveTutorGuarantee(t);
  }

  function plainBidLabel(alreadyBooked, price) {
    const p = Math.max(0, Math.round(Number(price) || 0)).toLocaleString("ru-RU");
    return alreadyBooked ? `✓ Предложено ${p} ₽` : `Предложить ${p} ₽`;
  }

  function priceFilterLabel(st) {
    const minP = Number(st && st.minPrice) || 0;
    const maxP = Number(st && st.maxPrice) || 0;
    if (minP > 0 && maxP > 0) return `от ${minP.toLocaleString("ru-RU")} до ${maxP.toLocaleString("ru-RU")} ₽/ч`;
    if (minP > 0) return `от ${minP.toLocaleString("ru-RU")} ₽/ч`;
    if (maxP > 0) return `до ${maxP.toLocaleString("ru-RU")} ₽/ч`;
    return "Любая";
  }

  function resolveTutorWithContacts(t) {
    if (!t) return t;
    const st = getMkt();
    const ov = st && st.tutorContacts && typeof st.tutorContacts === "object" ? st.tutorContacts[t.id] : null;
    if (!ov || typeof ov !== "object") return t;
    const hasWa = Boolean(ov.whatsapp && String(ov.whatsapp).trim());
    const hasTg = Boolean(ov.telegram && String(ov.telegram).trim());
    const hasMax = Boolean(ov.maxHandle && String(ov.maxHandle).trim());
    const baseAvail = (t.availableChannels && typeof t.availableChannels === "object")
      ? t.availableChannels
      : { wa: Boolean(t.whatsapp || !t.telegram), tg: Boolean(t.telegram), max: Boolean(t.maxHandle) };
    return Object.assign({}, t, {
      whatsapp: hasWa ? String(ov.whatsapp).trim() : (t.whatsapp || ""),
      telegram: hasTg ? String(ov.telegram).trim() : (t.telegram || ""),
      maxHandle: hasMax ? String(ov.maxHandle).trim() : (t.maxHandle || ""),
      availableChannels: {
        wa: !!baseAvail.wa || hasWa,
        tg: !!baseAvail.tg || hasTg,
        max: !!baseAvail.max || hasMax
      }
    });
  }

  function tutorChannels(t) {
    const resolved = resolveTutorWithContacts(t);
    if (resolved && resolved.availableChannels && typeof resolved.availableChannels === "object") {
      return {
        wa: !!resolved.availableChannels.wa,
        tg: !!resolved.availableChannels.tg,
        max: !!resolved.availableChannels.max
      };
    }
    return {
      wa: Boolean(!resolved || resolved.whatsapp || !resolved.telegram),
      tg: Boolean(resolved && resolved.telegram && String(resolved.telegram).trim()),
      max: Boolean(resolved && resolved.maxHandle && String(resolved.maxHandle).trim())
    };
  }

  function tutorChannelNote(t) {
    const ch = tutorChannels(t);
    const active = [];
    if (ch.wa) active.push("WhatsApp");
    if (ch.tg) active.push("Telegram");
    if (ch.max) active.push("MAX");
    if (!active.length || (active.length === 1 && active[0] === "WhatsApp")) {
      return "Отправим преподавателю в WhatsApp";
    }
    if (active.length === 2) return `Отправим преподавателю в ${active[0]} и ${active[1]}`;
    return `Отправим преподавателю в ${active.slice(0, -1).join(", ")} и ${active[active.length - 1]}`;
  }

  function suggestTwoDows(bk, tutor) {
    const base = bk && bk.dow != null && Number.isInteger(Number(bk.dow)) ? Number(bk.dow) : 3;
    const openDows = tutor && tutor.slots
      ? sortDows(Object.keys(tutor.slots).map((k) => Number(k)).filter((k) => (tutor.slots[k] || []).length))
      : [];
    const secondCandidate = openDows.find((d) => d !== base) ?? (base === 3 ? 4 : (base === 4 ? 3 : 4));
    const pair = sortDows([base, secondCandidate]);
    return pair.length >= 2 ? pair.slice(0, 2) : [3, 4];
  }

  function suggestAltSchedule(dows, hour, tutor) {
    const cur = sortDows(dows);
    const openDows = tutor && tutor.slots
      ? sortDows(Object.keys(tutor.slots).map((k) => Number(k)).filter((k) => (tutor.slots[k] || []).length))
      : [];
    const pool = openDows.length >= 2 ? openDows : [1, 2, 3, 4, 5, 6];
    const diffDays = pool.filter((d) => !cur.includes(d));
    const picked = diffDays.length >= 2
      ? diffDays.slice(0, 2)
      : sortDows([diffDays[0] ?? (cur[0] === 2 ? 5 : 2), diffDays[1] ?? (cur[1] === 5 ? 6 : 5)]).slice(0, 2);
    const finalDays = picked.length === 2 ? picked : (cur[0] === 1 && cur[1] === 5 ? [2, 4] : [1, 5]);
    const altHour = String(hour || "16:00") === "18:00" ? "17:00" : "18:00";
    return { dows: sortDows(finalDays), hour: altHour };
  }

  function getSchedDraft(bk, tutor) {
    const ui = getUi();
    const map = ui.schedDrafts || (ui.schedDrafts = {});
    if (!map[bk.id]) {
      const plan = bk.schedulePlan || {};
      const dows = Array.isArray(plan.dows) && plan.dows.length
        ? sortDows(plan.dows)
        : suggestTwoDows(bk, tutor);
      map[bk.id] = {
        dows,
        hour: String(plan.hour || bk.hour || "16:00"),
        weekly: plan.weekly !== false
      };
    }
    return map[bk.id];
  }

  function renderHomeScheduleBoxHTML(bk, tutor) {
    const ui = getUi();
    const isJustAccepted = !!(ui.justAcceptedBookingId && ui.justAcceptedBookingId === bk.id);
    const isJustConfirmed = !!(ui.justConfirmedSchedId && ui.justConfirmedSchedId === bk.id);
    const plan = bk.schedulePlan || { status: "needs_pick", dows: suggestTwoDows(bk, tutor), hour: bk.hour || "16:00", weekly: true };
    const status = plan.status || "needs_pick";
    const isEditing = ui.schedEditId === bk.id || status === "needs_pick";

    if (isEditing) {
      const draft = getSchedDraft(bk, tutor);
      const dows = sortDows(draft.dows);
      const hour = String(draft.hour || "16:00");
      const weekly = draft.weekly !== false;
      const phrase = formatWeeklyBotPhrase(dows, hour, weekly);
      const ready = dows.length >= 1;
      const countBadge = dows.length === 7
        ? "Все 7 дней"
        : (dows.length ? `${dows.length} ${plural(dows.length, "день", "дня", "дней")}` : "0 дней");
      return `<div class="bid-sched-card${isJustAccepted ? " is-just-revealed" : ""}" data-sched-box="${esc(bk.id)}">
        <div class="bid-sched-head">
          <div>
            <b>Выберите дни и время</b>
            <span class="small muted">От 1 до 7 дней · 10:00–23:00</span>
          </div>
          <span class="chip ${ready ? "accent" : ""} num">${esc(countBadge)}</span>
        </div>
        <div class="bid-sched-days" role="group" aria-label="Дни занятий (от 1 до 7)">
          ${WEEK_DAYS_UI.map((d) => {
            const on = dows.includes(d.dow);
            return `<button type="button" class="bid-sched-day-btn${on ? " on" : ""}" data-a="bid-sched-day" data-id="${esc(bk.id)}" data-dow="${d.dow}" aria-pressed="${on}">${d.short}</button>`;
          }).join("")}
        </div>
        <div class="bid-sched-hours" role="group" aria-label="Время начала урока с 10:00 до 23:00">
          ${SCHED_HOURS.map((h) => `<button type="button" class="bid-sched-hour-btn${hour === h ? " on" : ""}" data-a="bid-sched-hour" data-id="${esc(bk.id)}" data-hour="${h}" aria-pressed="${hour === h}">${h}</button>`).join("")}
        </div>
        <div class="row between" style="gap:8px;flex-wrap:wrap">
          <button type="button" class="chip-btn${weekly ? " on" : ""}" data-a="bid-sched-weekly" data-id="${esc(bk.id)}" aria-pressed="${weekly}">${icon("cal")}<span>Каждую неделю</span></button>
          <span class="small muted num">${esc(formatDaysShort(dows))} · ${esc(hour)}</span>
        </div>
        <div class="bid-sched-bot">
          <b>Бот напишет преподавателю на платформе:</b>
          <span>«Ученик хочет заниматься ${esc(phrase)}. График сразу закрепится в «Календаре» — при необходимости можно выбрать другие даты, и мы сразу предложим их ученику.»</span>
        </div>
        <button type="button" class="btn sm bid-sched-submit" data-a="bid-sched-send" data-id="${esc(bk.id)}"${ready ? "" : " disabled"}>
          ${ready ? "Закрепить график" : "Выберите хотя бы 1 день"}
        </button>
      </div>`;
    }

    if (status === "sent_to_tutor") {
      return `<div class="bid-sched-card is-sent" data-sched-box="${esc(bk.id)}">
        <div class="bid-sched-head">
          <div>
            <b>Бот отправил график преподавателю</b>
            <span class="small muted">${esc(formatDaysShort(plan.dows))} · ${esc(plan.hour || bk.hour)}${plan.weekly !== false ? " · каждую неделю" : ""}</span>
          </div>
          <span class="chip accent">Ждём ответ</span>
        </div>
        <div class="bid-sched-bot">
          <span>«Ученик хочет заниматься ${esc(plan.botText || formatWeeklyBotPhrase(plan.dows, plan.hour, plan.weekly))}. Преподаватель может подтвердить или предложить другие даты.»</span>
        </div>
        <button type="button" class="btn ghost sm bid-sched-full-btn" data-a="bid-sched-edit" data-id="${esc(bk.id)}">Изменить даты и время</button>
        <div class="bid-sched-actions">
          <button type="button" class="btn confirm sm" data-a="bid-sched-confirm" data-id="${esc(bk.id)}">Принять график</button>
          <button type="button" class="btn soft sm" data-a="bid-sched-alt-sim" data-id="${esc(bk.id)}">Другие даты</button>
        </div>
      </div>`;
    }

    if (status === "tutor_proposed") {
      return `<div class="bid-sched-card is-proposed" data-sched-box="${esc(bk.id)}">
        <div class="bid-sched-head">
          <div>
            <b>Преподаватель предложил другие даты</b>
            <span class="small muted">Вместо ${esc(formatDaysShort(plan.dows))} · ${esc(plan.hour || bk.hour)}</span>
          </div>
          <span class="chip notif">Новое время</span>
        </div>
        <div class="bid-sched-bot">
          <b>Предложение преподавателя:</b>
          <span>${esc(formatDaysShort(plan.altDows))} · ${esc(plan.altHour || "17:00")}${plan.weekly !== false ? " · каждую неделю" : ""} (${esc(plan.altBotText || formatWeeklyBotPhrase(plan.altDows, plan.altHour, plan.weekly))})</span>
        </div>
        <div class="bid-sched-actions">
          <button type="button" class="btn confirm sm" data-a="bid-sched-accept-alt" data-id="${esc(bk.id)}">Подходит, закрепить</button>
          <button type="button" class="btn ghost sm" data-a="bid-sched-edit" data-id="${esc(bk.id)}">Выбрать другие дни</button>
        </div>
      </div>`;
    }

    return `<div class="bid-sched-confirmed${isJustConfirmed ? " is-just-confirmed" : ""}" data-sched-box="${esc(bk.id)}">
      <div style="min-width:0">
        <b>График закреплён${plan.weekly !== false ? " · каждую неделю" : ""}</b>
        <span class="small muted num">${esc(formatDaysShort(plan.dows))} · ${esc(plan.hour || bk.hour)}</span>
        <span class="small muted">Бот уведомил преподавателя — при необходимости он предложит другие даты</span>
      </div>
      <button type="button" class="btn ghost sm" data-a="bid-sched-edit" data-id="${esc(bk.id)}">Изменить</button>
    </div>`;
  }

  function cardDiffTagsHTML(t, offerPrice) {
    const marketP = Number(t.marketPrice) || Number(t.price) || 1200;
    const customBadges = Array.isArray(t.customBadges)
      ? t.customBadges.map((b) => String(b || "").trim()).filter(Boolean).slice(0, 2)
      : [];
    const tags = [];
    const diffBelow = Math.max(0, marketP - offerPrice);
    const diffAbove = Math.max(0, offerPrice - marketP);
    if (diffBelow > 0) {
      const pct = Math.max(1, Math.round((diffBelow / Math.max(1, marketP)) * 100));
      tags.push(`<span class="diff-tag save-cool num">на ${diffBelow.toLocaleString("ru-RU")} ₽ ниже рынка</span>`);
      tags.push(`<span class="diff-tag save-cyan num">−${pct}%</span>`);
    } else if (diffAbove > 0) {
      const pct = Math.max(1, Math.round((diffAbove / Math.max(1, marketP)) * 100));
      const qual = customBadges[0] || t.qualBadge || "Высокая квалификация";
      tags.push(`<span class="diff-tag pro">${esc(qual)}</span>`);
      tags.push(`<span class="diff-tag pro num">выше рынка +${pct}%</span>`);
    } else if (customBadges.length) {
      customBadges.slice(0, 2).forEach((b) => tags.push(`<span class="diff-tag pro">${esc(b)}</span>`));
    } else {
      tags.push(`<span class="diff-tag rate">${esc(t.qualBadge || "Ставка по рынку")}</span>`);
    }
    return tags.slice(0, 2).join("");
  }

  /** Лаконичная карточка преподавателя одинакового размера без лишнего шума. */
  function tutorCardHTML(t) {
    const TDATA = getTDATA();
    const ui = getUi();
    const st = getMkt();
    const isFav = Array.isArray(st.favs) && st.favs.includes(t.id);
    const cardOffers = ui.cardOffers || (ui.cardOffers = {});
    const hasDraft = cardOffers[t.id] != null && Number.isFinite(Number(cardOffers[t.id]));
    const cardPrice = hasDraft ? Math.max(0, Math.min(99999, Math.round(Number(cardOffers[t.id])))) : Math.max(0, Number(t.price) || 1200);
    const aboveRub = Math.max(0, cardPrice - (Number(t.marketPrice) || cardPrice));
    const expandedMap = ui.expandedBios || {};
    const isBioOpen = !!expandedMap[t.id];
    const guaranteeInfo = resolveTutorGuarantee(t);
    const alreadyBooked = Array.isArray(st.bookings) && st.bookings.some((bk) => bk.tutorId === t.id);

    return `<article class="card tutor-card" data-tutor-id="${esc(t.id)}">
      <div class="tutor-card-top">
        <div class="tutor-head">
          <div style="min-width:0">
            <h3 class="h3" style="font-size:17px">${esc(t.subjectName)}</h3>
            <div class="hh-price-row" style="margin-top:4px" data-card-price-row="${esc(t.id)}">
              ${aboveRub > 0
                ? `<b class="hh-price-now num">${cardPrice.toLocaleString("ru-RU")} ₽/ч</b><span class="small muted num">рынок ${(t.marketPrice || cardPrice).toLocaleString("ru-RU")} ₽</span>`
                : `${t.marketPrice && cardPrice < t.marketPrice ? `<s class="hh-price-old num">${t.marketPrice.toLocaleString("ru-RU")} ₽</s>` : ""}<div class="tutor-rate num">${cardPrice.toLocaleString("ru-RU")} ₽/ч</div>`}
            </div>
          </div>
          <button type="button" class="fav-btn" data-a="mkt-fav" data-id="${esc(t.id)}" aria-pressed="${isFav}" aria-label="В избранное">${icon(isFav ? "heartFill" : "heart")}</button>
        </div>
        <div class="hh-diff-strip" data-card-diff="${esc(t.id)}">
          ${cardDiffTagsHTML(t, cardPrice)}
        </div>

        <div class="tutor-name-line">
          ${tutorAvatarHTML(t)}
          <div class="tutor-person-meta">
            <div class="tutor-title-inline">
              <b class="tutor-person-name">${esc(t.name)}</b>
              ${t.verified ? `<span class="verified-badge" title="Преподаватель лично ведёт кабинет на платформе">${icon("check")}</span>` : ""}
            </div>
            <span class="small muted">${esc(t.city)} · ${esc(t.exp)} · ${ratingBtnHTML(t)}</span>
          </div>
        </div>

        <div class="tutor-bio-wrap${isBioOpen ? " is-open" : ""}">
          <p class="tutor-bio">${esc(t.bio)}</p>
          <button type="button" class="tutor-bio-more" data-a="tutor-bio-toggle" data-id="${esc(t.id)}" aria-expanded="${isBioOpen ? "true" : "false"}" title="${isBioOpen ? "Свернуть описание" : "Развернуть описание"}">
            <span>${isBioOpen ? "Свернуть" : "Развернуть"}</span>
            ${icon("chevDown")}
          </button>
        </div>
      </div>

      <div class="tutor-card-foot">
        <div class="hh-price-stepper compact tutor-card-stepper">
          <button type="button" class="hh-step-btn" data-a="card-offer-step" data-id="${esc(t.id)}" data-step="-50" aria-label="Снизить цену на 50 рублей">−50 ₽</button>
          <div class="hh-step-readout"><b class="num" data-card-val="${esc(t.id)}">${cardPrice.toLocaleString("ru-RU")} ₽/ч</b></div>
          <button type="button" class="hh-step-btn" data-a="card-offer-step" data-id="${esc(t.id)}" data-step="50" aria-label="Повысить цену на 50 рублей">+50 ₽</button>
        </div>
        <button type="button" class="btn tutor-bid-btn${alreadyBooked ? " is-confirmed" : ""}" data-a="card-bid" data-id="${esc(t.id)}" data-offer="${cardPrice}"><span>${esc(plainBidLabel(alreadyBooked, cardPrice))}</span></button>
        <span class="small muted card-messenger-note">${esc(tutorChannelNote(t))}</span>
        <div class="tutor-sub-actions">
          ${guaranteeInfo.enabled
            ? `<button type="button" class="btn soft sm trial-guar-btn is-active" data-a="trial-open" data-id="${esc(t.id)}">${icon("check")}<span>Возврат за 1-й урок</span></button>`
            : `<button type="button" class="btn ghost sm trial-guar-btn is-grey" data-a="book-open" data-id="${esc(t.id)}" data-offer="${cardPrice}"><span>Без бесплатного 1-го</span></button>`}
          <button type="button" class="btn ghost sm" data-a="book-open" data-id="${esc(t.id)}" data-offer="${cardPrice}">Подробнее</button>
        </div>
      </div>
    </article>`;
  }

  function bookingsStripHTML(st) {
    const TDATA = getTDATA();
    if (!TDATA || !st.bookings.length) return "";
    const ui = getUi();
    const bkCols = [3, 5, 7].includes(Number(ui.mktBkCols)) ? Number(ui.mktBkCols) : 5;
    const bkFilter = ["all", "pending", "accepted"].includes(ui.mktBkFilter) ? ui.mktBkFilter : "all";
    const pendingCnt = st.bookings.filter((b) => b.status !== "accepted").length;
    const acceptedCnt = st.bookings.filter((b) => b.status === "accepted").length;
    const trialDefault = (TDATA && TDATA.TRIAL_PRICE != null) ? Number(TDATA.TRIAL_PRICE) : 490;

    const bkColumns = [
      {
        key: "tutor",
        label: "Преподаватель и предмет",
        render: (bk, h) => {
          const isTrial = !!bk.isTrial;
          const trialRub = bk.offerPrice != null && Number.isFinite(Number(bk.offerPrice)) ? Number(bk.offerPrice) : trialDefault;
          return `<div class="stack" style="gap:4px;min-width:0">
            <b>${esc(bk.tutorName)}</b>
            <div class="row" style="gap:6px;flex-wrap:wrap">
              <span class="chip">${esc(bk.exam)} · ${esc(bk.subjectName)}</span>
              ${isTrial ? `<span class="chip gold">${trialRub === 0 ? "Пробный · Бесплатно" : `Пробный · ${trialRub.toLocaleString("ru-RU")} ₽`}</span>` : ""}
            </div>
            ${h.cols === 3 ? `<span class="small muted">${esc(bk.dayLabel)} · ${esc(bk.hour)}</span>` : ""}
          </div>`;
        }
      },
      {
        key: "slot",
        label: "Детали",
        minCols: 5,
        render: (bk) => `<div class="stack" style="gap:2px">
          <b class="num">${esc(bk.dayLabel)} · ${esc(bk.hour)}</b>
          <span class="small muted">${esc(bk.subjectName)}</span>
        </div>`
      },
      {
        key: "offerPrice",
        label: "Ваша ставка",
        num: true,
        render: (bk) => {
          const isTrial = !!bk.isTrial;
          const trialRub = bk.offerPrice != null && Number.isFinite(Number(bk.offerPrice)) ? Number(bk.offerPrice) : trialDefault;
          const offerNum = Number(bk.offerPrice);
          const tutorNum = Number(bk.tutorPrice);
          const showOldPrice = Number.isFinite(tutorNum) && tutorNum > 0 && Number.isFinite(offerNum) && offerNum !== tutorNum;
          return isTrial
            ? `<b class="num">${trialRub === 0 ? "Пробный · Бесплатно" : `Пробный ${trialRub.toLocaleString("ru-RU")} ₽`}</b>`
            : `<div class="stack" style="gap:2px"><b class="num">${offerNum.toLocaleString("ru-RU")} ₽/ч</b>${showOldPrice ? `<span class="small muted num">вместо ${tutorNum.toLocaleString("ru-RU")} ₽</span>` : ""}</div>`;
        }
      },
      {
        key: "status",
        label: "Статус",
        minCols: 5,
        render: (bk) => {
          const accepted = bk.status === "accepted";
          return `<span class="bb-tbl-st ${accepted ? "is-confirmed" : "is-pending"}">${accepted ? "Преподаватель подтвердил" : "На рассмотрении · уведомим"}</span>`;
        }
      },
      {
        key: "note",
        label: "Пожелание",
        minCols: 5,
        render: (bk) => `<span class="small ink2">${esc(bk.note || "Без комментария")}</span>`
      },
      {
        key: "format",
        label: "Формат",
        minCols: 7,
        render: (bk) => `<span class="small">${esc(bk.format || "Онлайн")}</span>`
      },
      {
        key: "actions",
        label: "Действия",
        isActions: true,
        render: (bk, h) => {
          const accepted = bk.status === "accepted";
          const tutor = TDATA.LIST.find((x) => x.id === bk.tutorId);
          const isTrial = !!bk.isTrial || Number(bk.offerPrice) === 0;
          const msgTxt = `Здравствуйте, ${bk.tutorName}! Напоминаю про занятие (${bk.subjectName}, ${bk.dayLabel} в ${bk.hour}, ${isTrial ? "пробный урок 0 ₽" : "ставка " + bk.offerPrice + " ₽/ч"}).`;
          const waHref = accepted
            ? TDATA.whatsappUrl(tutor || { name: bk.tutorName, subjectName: bk.subjectName, whatsapp: "79142100101" }, msgTxt)
            : "";
          const resolvedTutor = resolveTutorWithContacts(tutor || { id: bk.tutorId, name: bk.tutorName, subjectName: bk.subjectName, whatsapp: "79142100101" });
          const msgHtml = accepted
            ? (EGE.kit && typeof EGE.kit.messengerLinksHTML === "function"
                ? EGE.kit.messengerLinksHTML({
                    entity: resolvedTutor,
                    available: tutorChannels(resolvedTutor),
                    allowHoldAdd: true,
                    message: msgTxt,
                    primaryLabel: "WhatsApp",
                    compact: true
                  })
                : `<a class="btn confirm sm" href="${esc(waHref)}" target="_blank" rel="noopener">${icon("msg")}<span>WhatsApp</span></a>`)
            : "";
          return `<div class="stack bk-tbl-actions-stack" style="gap:8px">
            ${h.cols === 3 ? `<span class="bb-tbl-st ${accepted ? "is-confirmed" : "is-pending"}">${accepted ? "Преподаватель подтвердил" : "На рассмотрении · уведомим"}</span>` : ""}
            ${accepted
              ? `${msgHtml}<button type="button" class="btn ghost sm bk-tbl-secondary-btn" data-a="mkt-cancel-book" data-id="${esc(bk.id)}">Сменить репетитора</button>`
              : `<div class="bk-tbl-pending-btns">${isDevDemoMode() ? `<button type="button" class="btn confirm sm" data-a="mkt-sim-accept" data-id="${esc(bk.id)}">${icon("check")}<span>Подтвердить</span></button>` : ""}<button type="button" class="btn ghost sm" data-a="mkt-cancel-book" data-id="${esc(bk.id)}">Отменить</button></div>`}
          </div>`;
        }
      }
    ];

    const tableHtml = renderDataTable({
      id: "student-bookings-table",
      cardWrap: false,
      showPresetSwitch: false,
      eyebrow: `Мои заявки · доступно ${Number(st.balance || 0).toLocaleString("ru-RU")} ₽`,
      title: "Отправленные отклики и ставки ±50 ₽",
      cols: bkCols,
      filter: bkFilter,
      query: ui.mktBkQuery || "",
      filterAction: "mkt-bk-filter",
      colsAction: "mkt-bk-cols",
      searchAction: "mkt-bk-q",
      searchId: "mkt-bk-q",
      searchPlaceholder: "Поиск: преподаватель, предмет, слот…",
      confirmAction: isDevDemoMode() ? "mkt-sim-accept" : "",
      filters: [
        { id: "all", label: `Все (${st.bookings.length})`, match: () => true },
        { id: "pending", label: `Ждут ответа (${pendingCnt})`, match: (r) => r.status !== "accepted" },
        { id: "accepted", label: `Подтверждены (${acceptedCnt})`, match: (r) => r.status === "accepted" }
      ],
      columns: bkColumns,
      rows: st.bookings,
      searchFields: (bk) => [bk.tutorName, bk.exam, bk.subjectName, bk.dayLabel, bk.hour, bk.format, bk.note, String(bk.offerPrice || "")].join(" "),
      emptyText: "По выбранному фильтру откликов нет."
    });

    return `<section class="card pad-lg stack reqs-strip" style="gap:10px" aria-label="Мои заявки">${tableHtml}</section>`;
  }

  function generateTelemostUrl() {
    const code = String(Date.now()).slice(-8) + String(Math.floor(100000 + Math.random() * 900000));
    return `https://telemost.yandex.ru/j/${code}`;
  }

  function normalizeTelemostUrl(raw) {
    let val = String(raw == null ? "" : raw).trim();
    if (!val) return { ok: true, url: "" };
    if (val.length > 512 || /[\s<>"']/.test(val)) {
      return { ok: false, error: "Укажите ссылку Яндекс Телемост или другую https-ссылку (Zoom, Google Meet, VK Звонки и др.)." };
    }
    if (/^(javascript|data|vbscript|file|http):/i.test(val)) {
      return { ok: false, error: "Укажите ссылку Яндекс Телемост или другую https-ссылку (Zoom, Google Meet, VK Звонки и др.)." };
    }
    if (val.indexOf("://") === -1) {
      const firstSeg = val.split("/", 1)[0];
      if (firstSeg.indexOf(":") === -1 && /^[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?:[/?#].*)?$/.test(val)) {
        val = "https://" + val;
      }
    }
    const m = /^https:\/\/([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)(?::\d{1,5})?(?:[/?#][^\s<>"']*)?$/i.exec(val);
    if (!m) {
      return { ok: false, error: "Укажите ссылку Яндекс Телемост или другую https-ссылку (Zoom, Google Meet, VK Звонки и др.)." };
    }
    const host = String(m[1] || "").toLowerCase();
    const authority = val.slice(8).split(/[/?#]/, 1)[0];
    const tld = host.split(".").pop() || "";
    if (
      !host ||
      host === "localhost" ||
      /\.(local|internal|localhost)$/.test(host) ||
      /^\d+(?:\.\d+){3}$/.test(host) ||
      authority.indexOf("@") !== -1 ||
      !/^[a-z]{2,24}$/.test(tld)
    ) {
      return { ok: false, error: "Укажите ссылку Яндекс Телемост или другую https-ссылку (Zoom, Google Meet, VK Звонки и др.)." };
    }
    return { ok: true, url: val };
  }

  function extractVideoHost(rawUrl) {
    const val = String(rawUrl || "").trim();
    const m = /^https?:\/\/([^/:?#]+)/i.exec(val);
    return m ? String(m[1] || "").toLowerCase().replace(/^www\./, "") : "";
  }

  function videoLinkLabel(rawUrl, opts) {
    opts = opts || {};
    const host = extractVideoHost(rawUrl);
    let short = "Видеозвонок";
    if (!host || /(?:^|\.)telemost\.yandex\.(ru|com)$/i.test(host) || host === "telemost.360.yandex.ru") {
      short = "Телемост";
    } else if (/(?:^|\.)zoom\.(us|com)$/i.test(host)) {
      short = "Zoom";
    } else if (host === "meet.google.com") {
      short = "Google Meet";
    } else if (/(?:^|\.)vk\.(com|ru)$/i.test(host) || host === "vkvideo.ru") {
      short = "VK Звонки";
    } else if (/(?:^|\.)ktalk\.ru$/i.test(host)) {
      short = "Контур.Толк";
    } else if (host === "jazz.sber.ru" || /(?:^|\.)salutejazz\.ru$/i.test(host)) {
      short = "SaluteJazz";
    } else if (/(?:^|\.)(mts-link|webinar)\.ru$/i.test(host)) {
      short = "МТС Линк";
    } else if (host === "jit.si" || host === "meet.jit.si") {
      short = "Jitsi";
    } else if (/(?:^|\.)discord\.(gg|com)$/i.test(host)) {
      short = "Discord";
    } else if (/^teams\.(microsoft|live)\.com$/i.test(host)) {
      short = "Teams";
    } else if (host === "t.me") {
      short = "Telegram";
    } else if (/(?:^|\.)max\.ru$/i.test(host)) {
      short = "MAX";
    }
    if (!opts.long) return short;
    if (short === "Телемост") return opts.telemostLabel || "Яндекс Телемост · Подключиться";
    return short + " · Подключиться";
  }

  /** Возвращает единую постоянную ссылку Телемост ученика, автоматически создавая и синхронизируя её при необходимости. */
  function ensureUnifiedTelemostUrl(st) {
    if (!st) return "";
    let changed = false;
    let url = "";
    const topParsed = st.telemostUrl ? normalizeTelemostUrl(st.telemostUrl) : { ok: false, url: "" };
    if (topParsed.ok && topParsed.url) {
      url = topParsed.url;
    } else if (Array.isArray(st.bookings)) {
      for (let i = 0; i < st.bookings.length; i++) {
        const b = st.bookings[i];
        const parsed = b && b.telemostUrl ? normalizeTelemostUrl(b.telemostUrl) : { ok: false, url: "" };
        if (parsed.ok && parsed.url) {
          url = parsed.url;
          break;
        }
      }
    }
    if (!url) {
      url = generateTelemostUrl();
      changed = true;
    }
    if (st.telemostUrl !== url) {
      st.telemostUrl = url;
      changed = true;
    }
    if (Array.isArray(st.bookings)) {
      st.bookings.forEach((b) => {
        if (b && !String(b.telemostUrl || "").trim()) {
          b.telemostUrl = url;
          changed = true;
        }
      });
    }
    if (changed && typeof _ctx.saveMkt === "function") _ctx.saveMkt();
    return url;
  }

  function telemostBlockHTML(bk, telemostUrl, isEditingTm, ui, joinLabel) {
    if (isEditingTm) {
      return `<form class="bid-telemost-form" data-f="bid-telemost" data-id="${esc(bk.id)}">
        <fieldset class="stu-notch-field">
          <legend><label for="tm-inp-${esc(bk.id)}">Ссылка на видеозвонок (Телемост, Zoom, Meet, VK…)</label></legend>
          <input class="stu-notch-input bid-telemost-inp" id="tm-inp-${esc(bk.id)}" name="url" type="url" placeholder="https://telemost.yandex.ru/j/... или https://zoom.us/j/..." value="${esc(telemostUrl)}">
        </fieldset>
        <span class="small muted">Передаётся преподавателю сама через WhatsApp или Telegram-бот.</span>
        ${ui.telemostError ? `<div class="small" style="color:var(--bad);font-weight:600">${esc(ui.telemostError)}</div>` : ""}
        <div class="bid-telemost-form-actions">
          <button type="submit" class="btn sm">Сохранить</button>
          <button type="button" class="btn soft sm" data-a="bid-telemost-gen" data-id="${esc(bk.id)}">Создать новую</button>
          <button type="button" class="btn ghost sm" data-a="bid-telemost-cancel">Отмена</button>
        </div>
      </form>`;
    }
    const labelText = videoLinkLabel(telemostUrl, { long: true, telemostLabel: joinLabel || "Яндекс Телемост · Подключиться" });
    return `<div class="bid-telemost-saved">
      <a class="btn soft sm bid-telemost-join" href="${esc(telemostUrl)}" target="_blank" rel="noopener noreferrer">${icon("video")}<span>${esc(labelText)}</span></a>
      <div class="bid-telemost-auto-note">Единая постоянная ссылка · будет передана преподавателю сама (WhatsApp или Telegram-бот)</div>
      <button type="button" class="btn ghost sm bid-telemost-edit" data-a="bid-telemost-edit" data-id="${esc(bk.id)}">Изменить ссылку</button>
    </div>`;
  }

  function saveTelemostForBooking(bookingId, rawUrl) {
    const ui = getUi();
    const st = getMkt();
    const bk = (st.bookings || []).find((x) => x.id === bookingId);
    if (!bk) return { ok: false, error: "Заявка не найдена." };
    const parsed = normalizeTelemostUrl(rawUrl);
    if (!parsed.ok || !parsed.url) {
      ui.telemostError = (parsed.ok && !parsed.url)
        ? "Укажите ссылку Яндекс Телемост или другую https-ссылку (Zoom, Google Meet, VK) — либо нажмите «Создать новую»."
        : (parsed.error || "Укажите ссылку Яндекс Телемост или другую https-ссылку (Zoom, Google Meet, VK) — либо нажмите «Создать новую».");
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return { ok: false, error: ui.telemostError };
    }
    st.telemostUrl = parsed.url;
    (st.bookings || []).forEach((b) => { if (b) b.telemostUrl = parsed.url; });
    if (EGE.views && EGE.views.messenger && typeof EGE.views.messenger.syncTelemostUrl === "function") {
      EGE.views.messenger.syncTelemostUrl(parsed.url);
    }
    ui.telemostEditId = "";
    ui.telemostError = "";
    if (typeof _ctx.saveMkt === "function") _ctx.saveMkt();
    if (_ctx.store && _ctx.store.backend && _ctx.store.user && EGE.api && EGE.api.bookings && bk.serverSynced) {
      EGE.api.bookings.updateTelemost(bk.id, parsed.url, "student").catch(() => {});
    }
    if (typeof _ctx.notifySide === "function") {
      const shortLbl = videoLinkLabel(parsed.url, { long: false });
      _ctx.notifySide(
        shortLbl,
        "Ссылка встречи обновлена — уведомление со ссылкой отправлено преподавателю",
        {
          inbox: true,
          kind: "telemost",
          bookingId: bk.id,
          threadId: bk.serverSynced ? ("booking:" + bk.id) : "",
          actionUrl: parsed.url,
          actionLabel: "Войти в " + shortLbl,
          duration: 5600
        }
      );
    }
    if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
    return { ok: true, url: parsed.url };
  }

  function studentHomeBidsHTML() {
    const TDATA = getTDATA();
    if (!TDATA) return "";
    const st = getMkt();
    const ui = getUi();
    const all = Array.isArray(st.bookings) ? st.bookings : [];
    const vc = st.verifiedContact && st.verifiedContact.value ? String(st.verifiedContact.value) : "";
    const mApi = EGE.views && EGE.views.messenger;
    if (mApi && typeof mApi.bindCommSidebarResizer === "function") mApi.bindCommSidebarResizer();
    const gAttrs = (mApi && typeof mApi.commGridAttrs === "function")
      ? mApi.commGridAttrs()
      : { styleAttr: "", compactCls: "" };
    const resizerHTML = (mApi && typeof mApi.renderCommResizerHTML === "function")
      ? mApi.renderCommResizerHTML()
      : "";
    const isMob = typeof window !== "undefined" && window.innerWidth > 0 && window.innerWidth <= 899;

    const unifiedTelemost = all.length ? ensureUnifiedTelemostUrl(st) : "";
    const rows = all;
    const expandedMap = ui.expandedBios || {};
    const hlBidId = String(ui.highlightBidId || "");
    const hlTutorId = String(ui.highlightBidTutorId || "");
    const trialDefault = TDATA.TRIAL_PRICE != null ? Number(TDATA.TRIAL_PRICE) : 490;

    const resolveBidView = (bk) => {
      const accepted = bk.status === "accepted";
      const tutor = TDATA.LIST.find((x) => x.id === bk.tutorId) || {
        id: bk.tutorId,
        name: bk.tutorName,
        subjectName: bk.subjectName,
        city: bk.city || bk.format || "Онлайн",
        exp: "Опытный преподаватель",
        rating: 5.0,
        reviews: 12,
        bio: "Индивидуальные занятия по вашим целям и уровню подготовки.",
        price: bk.tutorPrice || bk.offerPrice || 1200,
        marketPrice: Math.round(((bk.tutorPrice || bk.offerPrice || 1200) * 1.25) / 50) * 50,
        verified: true,
        whatsapp: "79142100101"
      };
      const isTrial = !!bk.isTrial;
      const trialRub = bk.offerPrice != null && Number.isFinite(Number(bk.offerPrice)) ? Number(bk.offerPrice) : trialDefault;
      const offerNum = isTrial ? trialRub : Math.max(0, Number(bk.offerPrice || tutor.price || 1200));
      const rateShort = isTrial
        ? (trialRub === 0 ? "Пробный · 0 ₽" : `Пробный · ${trialRub.toLocaleString("ru-RU")} ₽`)
        : `${offerNum.toLocaleString("ru-RU")} ₽/ч`;
      return { accepted, tutor, isTrial, trialRub, offerNum, rateShort };
    };

    let activeBk = null;
    if (rows.length) {
      if (hlBidId) activeBk = rows.find((b) => b && String(b.id) === hlBidId) || null;
      if (!activeBk && hlTutorId) activeBk = rows.find((b) => b && String(b.tutorId || "") === hlTutorId) || null;
      if (!activeBk && ui.activeBidId) activeBk = rows.find((b) => b && String(b.id) === String(ui.activeBidId)) || null;
      if (!activeBk && !isMob) {
        const prefId = String(ui.justAcceptedBookingId || ui.lastSentBookingId || "");
        if (prefId) activeBk = rows.find((b) => b && String(b.id) === prefId) || null;
        if (!activeBk) activeBk = rows[0] || null;
      }
    }
    const hasActive = Boolean(activeBk);

    const listItemsHTML = rows.length
      ? `<div class="mc-thread-list is-full bids-thread-list">${rows.map((bk) => {
          const v = resolveBidView(bk);
          const isAct = Boolean(activeBk && String(activeBk.id) === String(bk.id));
          const slotShort = [bk.dayLabel, bk.hour].filter(Boolean).join(", ");
          const subjLine = [bk.subjectName || v.tutor.subjectName, slotShort].filter(Boolean).join(" · ");
          const stWord = v.accepted ? "Ответил" : "Ожидает";
          return `<button type="button" class="mc-thread-item bids-thread-item${isAct ? " is-active" : ""}" data-a="home-bid-select" data-booking-id="${esc(bk.id)}" data-tutor-id="${esc(v.tutor.id)}">
            <span class="mc-avatar-wrap">
              <span class="avatar" aria-hidden="true">${esc(initials(v.tutor.name || bk.tutorName || "П"))}</span>
              <span class="bids-status-dot ${v.accepted ? "is-accepted" : "is-pending"}" aria-hidden="true"></span>
            </span>
            <span class="mc-thread-copy">
              <span class="mc-thread-top">
                <b class="mc-thread-name">${esc(v.tutor.name || bk.tutorName || "Преподаватель")}</b>
                <span class="mc-thread-time num">${esc(v.rateShort)}</span>
              </span>
              <span class="mc-thread-bottom">
                <span class="mc-thread-prev">${esc(subjLine)}</span>
                <span class="bids-mini-pill ${v.accepted ? "is-accepted" : "is-pending"}">${esc(stWord)}</span>
              </span>
            </span>
          </button>`;
        }).join("")}</div>`
      : `<div class="empty"><b>Откликов пока нет</b><span>Выберите преподавателя в разделе «Поиск» и отправьте заявку.</span><button type="button" class="btn sm" data-a="go" data-v="market">Найти преподавателя</button></div>`;

    const sidebarHTML = `<div class="comm-chat-sidebar bids-sidebar">
      <div class="bids-side-head">
        <h2 class="bids-side-title">Отклики</h2>
        <button type="button" class="btn soft sm bids-find-btn" data-a="go" data-v="market">${all.length ? "Найти ещё" : "Поиск"}</button>
      </div>
      ${listItemsHTML}
    </div>`;

    let paneHTML = "";
    if (!activeBk) {
      paneHTML = all.length
        ? `<div class="comm-chat-pane is-empty bids-detail-pane">
            <div class="empty home-bid-empty"><b>Выберите отклик</b><span>Нажмите на карточку слева, чтобы открыть детали отклика и ссылку на занятие.</span></div>
          </div>`
        : `<div class="comm-chat-pane is-empty bids-detail-pane">
            <div class="empty home-bid-empty">
              <b>Откликов пока нет</b>
              <span>Найдите преподавателя в разделе «Поиск» и предложите свою цену — здесь появится карточка отклика, ссылка на Яндекс Телемост и статус ответа.</span>
              <div class="row" style="gap:8px;flex-wrap:wrap;justify-content:center">
                <button type="button" class="btn sm" data-a="go" data-v="market">Найти преподавателя</button>
                <button type="button" class="btn soft sm" data-a="go-student-lead">Оставить заявку</button>
              </div>
            </div>
          </div>`;
    } else {
      const bk = activeBk;
      const { accepted, tutor, isTrial, trialRub, offerNum } = resolveBidView(bk);
      let isBidHighlighted = false;
      if (hlBidId && String(bk.id) === hlBidId) {
        isBidHighlighted = true;
      } else if (!hlBidId && hlTutorId && String(bk.tutorId || "") === hlTutorId) {
        isBidHighlighted = true;
      }
      const isFav = Array.isArray(st.favs) && st.favs.includes(tutor.id);
      const isBioOpen = !!expandedMap["bid:" + bk.id];
      const priceBlockHTML = isTrial
        ? `<div class="tutor-rate num">${trialRub === 0 ? "Пробный · 0 ₽" : `Пробный · ${trialRub.toLocaleString("ru-RU")} ₽`}</div>`
        : `${tutor.marketPrice && offerNum < tutor.marketPrice ? `<s class="hh-price-old num">${tutor.marketPrice.toLocaleString("ru-RU")} ₽</s>` : ""}<div class="tutor-rate num">${offerNum.toLocaleString("ru-RU")} ₽/ч</div>`;
      const telemostUrl = String(bk.telemostUrl || unifiedTelemost || "").trim();
      const isEditingTm = ui.telemostEditId === bk.id;
      const tmJoinLabel = videoLinkLabel(telemostUrl, { long: true, telemostLabel: "Яндекс Телемост · Подключиться" });
      const resolvedTutor = resolveTutorWithContacts(tutor);
      const msgTxt = `Здравствуйте, ${bk.tutorName}! Напоминаю про занятие (${bk.subjectName}, ${bk.dayLabel} в ${bk.hour}, ${isTrial ? "пробный урок" : "ставка " + bk.offerPrice + " ₽/ч"}).${telemostUrl ? " Ссылка на Яндекс Телемост: " + telemostUrl : ""}`;
      const waHref = TDATA.whatsappUrl(resolvedTutor, msgTxt);
      const chAvail = tutorChannels(resolvedTutor);
      const isJustSent = !!(ui.lastSentBookingId && ui.lastSentBookingId === bk.id);
      const isJustAccepted = !!(ui.justAcceptedBookingId && ui.justAcceptedBookingId === bk.id);
      const schedStatus = bk.schedulePlan && bk.schedulePlan.status;
      const acceptedHint = schedStatus === "confirmed"
        ? `Написали вам в СМС${vc ? ` (${esc(vc)})` : ""} · график закреплён в «Календаре»`
        : schedStatus === "tutor_proposed"
          ? "Преподаватель предложил другие даты · посмотрите ниже"
          : `Написали вам в СМС${vc ? ` (${esc(vc)})` : ""} · выберите дни ниже`;

      const tmEditorHTML = isEditingTm
        ? `<form class="mc-tm-editor bid-telemost-form" data-f="bid-telemost" data-id="${esc(bk.id)}">
            <label class="mc-tm-editor-lbl small muted" for="tm-inp-${esc(bk.id)}">Если Телемост не работает — вставьте Zoom, Google Meet, VK или любую https-ссылку</label>
            <div class="mc-tm-editor-row">
              <input class="input mc-tm-inp bid-telemost-inp" id="tm-inp-${esc(bk.id)}" name="url" type="url" autocomplete="off" placeholder="https://telemost.yandex.ru/j/... или https://zoom.us/j/..." value="${esc(telemostUrl)}">
              <button type="submit" class="btn sm mc-tm-save-btn">Сохранить</button>
            </div>
            ${ui.telemostError ? `<div class="mc-tm-err" role="alert">${esc(ui.telemostError)}</div>` : ""}
            <div class="mc-tm-editor-foot">
              <button type="button" class="btn soft sm" data-a="bid-telemost-gen" data-id="${esc(bk.id)}">Создать новую</button>
              <button type="button" class="btn ghost sm" data-a="bid-telemost-cancel">Отмена</button>
            </div>
          </form>`
        : "";

      const slotInfo = `${esc(bk.exam || "ЕГЭ")} · ${esc(bk.dayLabel)}, ${esc(bk.hour)} · ${esc(bk.format || "Онлайн")}`;
      const paneSub = `${bk.subjectName || tutor.subjectName || "Занятие"}${bk.dayLabel ? ` · ${bk.dayLabel}` : ""}${bk.hour ? ` · ${bk.hour}` : ""}`;

      paneHTML = `<div class="comm-chat-pane bids-detail-pane">
        <div class="comm-pane-head">
          <div class="comm-pane-person">
            <button type="button" class="icon-btn sm comm-mobile-back" data-a="home-bid-back" aria-label="К списку откликов">${icon("back")}</button>
            ${tutorAvatarHTML(tutor)}
            <div class="stack" style="gap:1px;min-width:0">
              <div class="bids-head-name-row">
                <b class="mc-head-title">${esc(tutor.name || bk.tutorName || "Преподаватель")}</b>
                ${tutor.verified !== false ? `<span class="verified-badge" title="Преподаватель лично ведёт кабинет на платформе">${icon("check")}</span>` : ""}
              </div>
              <span class="mc-head-sub">${esc(paneSub)}</span>
            </div>
          </div>
          <div class="tc-pane-head-actions">
            <span class="chip${accepted ? " ok" : ""}" style="flex:none">${accepted ? "Подтверждён" : "На рассмотрении"}</span>
            <button type="button" class="fav-btn bids-head-fav" data-a="mkt-fav" data-id="${esc(tutor.id)}" aria-pressed="${isFav}" aria-label="В избранное">${icon(isFav ? "heartFill" : "heart")}</button>
          </div>
        </div>
        <div class="mc-messages bids-detail-body">
          <article class="bids-detail-card tutor-card is-home-bid${isJustSent ? " is-just-sent" : ""}${isJustAccepted ? " is-just-accepted" : ""}${isBidHighlighted ? " is-bid-highlighted" : ""}" data-tutor-id="${esc(tutor.id)}" data-booking-id="${esc(bk.id)}">
            <section class="bids-tutor-info" aria-label="О преподавателе">
              <div class="bids-tutor-top">
                <div class="tutor-name-line">
                  ${tutorAvatarHTML(tutor)}
                  <div class="tutor-person-meta">
                    <div class="tutor-title-inline">
                      <b class="tutor-person-name">${esc(tutor.name || bk.tutorName)}</b>
                      ${tutor.verified !== false ? `<span class="verified-badge" title="Преподаватель лично ведёт кабинет на платформе">${icon("check")}</span>` : ""}
                    </div>
                    <span class="small muted">${esc(tutor.city || "Онлайн")} · ${esc(tutor.exp || "Репетитор")} · ${ratingBtnHTML(tutor)}</span>
                  </div>
                </div>
                <div class="bids-price-meta">
                  <div class="hh-price-row">${priceBlockHTML}</div>
                  <div class="hh-diff-strip">${cardDiffTagsHTML(tutor, offerNum)}</div>
                </div>
              </div>
              ${tutor.bio ? `<div class="tutor-bio-wrap${isBioOpen ? " is-open" : ""}">
                <p class="tutor-bio">${esc(tutor.bio)}</p>
                <button type="button" class="tutor-bio-more" data-a="tutor-bio-toggle" data-id="bid:${esc(bk.id)}" aria-expanded="${isBioOpen ? "true" : "false"}" title="${isBioOpen ? "Свернуть описание" : "Развернуть описание"}">
                  <span>${isBioOpen ? "Свернуть" : "Развернуть"}</span>
                  ${icon("chevDown")}
                </button>
              </div>` : ""}
            </section>
            ${accepted
              ? `<div class="home-bid-status is-accepted${isJustAccepted ? " is-just-accepted" : ""}">
                  <span class="home-bid-status-ico" aria-hidden="true">${icon("check")}</span>
                  <div class="home-bid-status-copy">
                    <b>Преподаватель ответил · подтверждено</b>
                    <span>${acceptedHint}</span>
                  </div>
                </div>`
              : `<div class="home-bid-status is-pending">
                  <b>Ожидаем ответ преподавателя</b>
                  <span>Придёт СМС${vc ? ` на ${esc(vc)}` : ""} · затем выберите дни</span>
                </div>`}
            <div class="bids-lesson-box">
              <div class="bids-lesson-box-top">
                <span class="mc-lesson-when">${icon("cal")}<span>Слот: <b class="num">${slotInfo}</b></span></span>
                <span class="mc-pay-pill is-paid">${esc(isTrial ? (trialRub === 0 ? "Пробный · 0 ₽" : `Пробный · ${trialRub.toLocaleString("ru-RU")} ₽`) : `${offerNum.toLocaleString("ru-RU")} ₽/ч`)}</span>
              </div>
              <div class="bids-lesson-box-sub small muted">${esc(bk.subjectName || tutor.subjectName)}${bk.note ? ` · «${esc(bk.note)}»` : ""}</div>
              <div class="bids-lesson-box-acts">
                <a class="btn soft sm mc-tm-btn" href="${esc(telemostUrl)}" target="_blank" rel="noopener noreferrer">${icon("video")}<span>${esc(tmJoinLabel)}</span></a>
                <button type="button" class="btn ghost sm mc-tm-edit-btn${isEditingTm ? " is-active" : ""}" data-a="bid-telemost-edit" data-id="${esc(bk.id)}" aria-expanded="${isEditingTm ? "true" : "false"}">${icon("repeat")}<span>Изменить ссылку</span></button>
              </div>
              ${tmEditorHTML}
              <div class="bids-tm-note small muted">Единая постоянная ссылка · будет передана преподавателю сама (WhatsApp или Telegram-бот)</div>
            </div>
            ${accepted ? renderHomeScheduleBoxHTML(bk, tutor) : ""}
            ${accepted ? ((EGE.kit && typeof EGE.kit.messengerLinksHTML === "function")
              ? `<div class="bids-contacts-box">${EGE.kit.messengerLinksHTML({ entity: resolvedTutor, available: chAvail, allowHoldAdd: true, message: msgTxt, primaryLabel: "WhatsApp", compact: true })}<span class="study-hold-hint">Удерживайте WhatsApp, Telegram или MAX, чтобы указать или изменить контакт</span></div>`
              : `<a class="btn confirm sm" href="${esc(waHref)}" target="_blank" rel="noopener">${icon("msg")}<span>WhatsApp</span></a>`) : ""}
            ${bookingTrustActionsHTML(bk, tutor, st)}
          </article>
        </div>
        <div class="bids-bottom-bar">
          <button type="button" class="btn sm bids-chat-cta" data-a="mc-open-thread" data-mc-mode="page" data-booking-id="${esc(bk.id)}" data-tutor-id="${esc(tutor.id)}">${icon("chat")}<span>Написать в чат</span></button>
          <div class="bids-bottom-right">
            ${accepted
              ? `<button type="button" class="btn soft sm" data-a="go" data-v="study">Открыть «Календарь»</button><button type="button" class="btn ghost sm" data-a="mkt-cancel-book" data-id="${esc(bk.id)}">Отменить</button>`
              : `${isDevDemoMode() ? `<button type="button" class="btn confirm sm" data-a="mkt-sim-accept" data-id="${esc(bk.id)}">${icon("check")}<span>Подтвердить</span></button>` : ""}<button type="button" class="btn ghost sm" data-a="mkt-cancel-book" data-id="${esc(bk.id)}">Отменить</button>`}
          </div>
        </div>
      </div>`;
    }

    return `<section class="card comm-chat-grid home-bids-grid${gAttrs.compactCls}${hasActive ? " has-active-thread" : ""}" id="home-bids-section"${gAttrs.styleAttr} aria-label="Мои отклики преподавателям">${sidebarHTML}${resizerHTML}${paneHTML}</section>`;
  }

  function activeFilterCount(st) {
    st = st || getMkt();
    let n = 0;
    if (st.exam && st.exam !== "all") n++;
    if (st.format && st.format !== "all") n++;
    if (st.city && st.city !== "all") n++;
    if (st.subject && st.subject !== "all") n++;
    if (Number(st.minPrice) > 0 || Number(st.maxPrice) > 0) n++;
    if (st.onlyBumped) n++;
    if (st.q && String(st.q).trim()) n++;
    return n;
  }

  function bookingModalHTML() {
    const ui = getUi();
    const TDATA = getTDATA();
    if (!ui.booking || !TDATA) return "";
    const b = ui.booking, tutor = TDATA.LIST.find((x) => x.id === b.tutorId);
    if (!tutor) return "";
    const gInfo = resolveTutorGuarantee(tutor);
    const offerPrice = Math.max(0, Math.min(99999, b.offerPrice != null ? Math.round(Number(b.offerPrice)) : (Number(tutor.price) || 1200)));
    const sig = TDATA.offerSignal(tutor.price, offerPrice);

    return `<div class="modal-back is-sheet-back" role="dialog" aria-modal="true" aria-labelledby="book-modal-title">
      <div class="modal-card sheet-modal is-booking-sheet" data-sheet-kind="booking">
        <div class="sheet-grabber-zone" data-sheet-drag="1" role="button" tabindex="0" data-a="book-close" aria-label="Свернуть окно">
          <span class="sheet-grabber"></span>
        </div>
        <div class="sheet-head is-booking-head">
          <div class="tutor-modal-head">
            ${tutorAvatarHTML(tutor)}
            <div class="stack" style="gap:2px;min-width:0">
              <div class="tutor-title-inline">
                <b id="book-modal-title">${esc(tutor.name)}</b>
                ${tutor.verified ? `<span class="verified-badge" title="Преподаватель лично ведёт кабинет на платформе">${icon("check")}</span>` : ""}
              </div>
              <span class="small muted">${esc(tutor.subjectName)} · ${esc(tutor.city)} · ${ratingBtnHTML(tutor)}</span>
            </div>
          </div>
          <button type="button" class="icon-btn sm sheet-close-btn" data-a="book-close" aria-label="Закрыть окно">${icon("x")}</button>
        </div>

        <div class="sheet-body">
          <p class="small ink2" style="margin:0;line-height:1.5">${esc(tutor.bio)}</p>

          <div class="trial-guar-box ${gInfo.enabled ? "is-active" : "is-grey"}" id="bid-guarantee-box">
            ${gInfo.enabled ? icon("check") : ""}
            <div class="stack" style="gap:2px;min-width:0">
              <b>${esc(gInfo.badgeLabel)}</b>
              <span class="small">${esc(gInfo.modalNote)}</span>
            </div>
          </div>

          <div class="field">
            <label for="bid-price">Твоя цена за урок (0 – 99 999 ₽/ч)</label>
            <div class="hh-price-row" id="bid-price-row" style="margin-bottom:4px">
              ${priceHeadlineHTML(tutor.marketPrice, offerPrice, false)}
            </div>
            <div class="hh-diff-strip" id="bid-diff-strip" style="margin-bottom:4px">
              ${cardDiffTagsHTML(tutor, offerPrice)}
            </div>
            <div class="hh-price-stepper">
              <button type="button" class="hh-step-btn" data-a="bid-step" data-step="-50">−50 ₽</button>
              <div class="hh-step-readout is-inline">
                <input class="input bid-input num" id="bid-price" type="text" inputmode="numeric" pattern="[0-9]*" maxlength="5" autocomplete="off" value="${offerPrice}">
                <span class="hh-step-unit">₽/ч</span>
              </div>
              <button type="button" class="hh-step-btn" data-a="bid-step" data-step="50">+50 ₽</button>
            </div>
            <div id="bid-signal" class="small"><span class="chip ${sig.tone}">${esc(sig.label)}</span></div>
          </div>

          <fieldset class="stu-notch-field is-textarea">
            <legend><label for="bid-note">Твоя цель и почему хочешь заниматься у этого преподавателя</label></legend>
            <textarea class="stu-notch-textarea" id="bid-note" rows="3" maxlength="240" placeholder="Например: цель 85+ баллов, нужно подтянуть сложные темы и разбирать варианты раз в неделю">${esc(b.note || "")}</textarea>
          </fieldset>
        </div>

        <div class="sheet-foot is-centered is-stacked">
          <button type="button" class="btn bid-submit-main" id="bid-submit-btn" data-a="book-submit"><span data-bid-lbl="1">${esc(plainBidLabel(false, offerPrice))}</span></button>
          <span class="small muted bid-messenger-note">Отправим заявку преподавателю и напишем вам уведомление в WhatsApp, Telegram или MAX</span>
        </div>
      </div>
    </div>`;
  }

  function updateBookingModalLive() {
    const ui = getUi();
    const TDATA = getTDATA();
    if (!ui.booking || !TDATA) return;
    const b = ui.booking, tutor = TDATA.LIST.find((x) => x.id === b.tutorId);
    if (!tutor) return;
    const offerPrice = Math.max(0, Math.min(99999, b.offerPrice != null ? Math.round(Number(b.offerPrice)) : (Number(tutor.price) || 1200)));

    const priceEl = document.getElementById("bid-price");
    if (priceEl) {
      if (document.activeElement !== priceEl) priceEl.value = String(offerPrice);
      if (typeof priceEl.setAttribute === "function") priceEl.setAttribute("value", String(offerPrice));
    }
    const priceRowEl = document.getElementById("bid-price-row");
    if (priceRowEl) {
      priceRowEl.innerHTML = priceHeadlineHTML(tutor.marketPrice, offerPrice, false);
    }
    const diffEl = document.getElementById("bid-diff-strip");
    if (diffEl) {
      diffEl.innerHTML = cardDiffTagsHTML(tutor, offerPrice);
    }
    const subBtn = document.getElementById("bid-submit-btn");
    if (subBtn) {
      const subLbl = subBtn.querySelector && (subBtn.querySelector("[data-bid-lbl]") || subBtn.querySelector("span"));
      const txt = plainBidLabel(false, offerPrice);
      if (subLbl) subLbl.textContent = txt;
      else subBtn.innerHTML = `<span data-bid-lbl="1">${esc(txt)}</span>`;
    }
    const sigEl = document.getElementById("bid-signal");
    if (sigEl) {
      const sig = TDATA.offerSignal(tutor.price, offerPrice);
      sigEl.innerHTML = `<span class="chip ${sig.tone}">${esc(sig.label)}</span>`;
    }
  }

  function activeBookedTutorIds(st) {
    const ids = new Set();
    ((st && st.bookings) || []).forEach((bk) => {
      if (!bk || !bk.tutorId) return;
      const s = String(bk.status || "").toLowerCase();
      if (s === "cancelled" || s === "declined" || s === "refunded") return;
      ids.add(String(bk.tutorId));
    });
    return ids;
  }

  function filterAvailableTutors(st, days, TDATA) {
    if (!TDATA || typeof TDATA.filterTutors !== "function") return [];
    const raw = TDATA.filterTutors(st, days);
    const bookedIds = activeBookedTutorIds(st);
    if (!bookedIds.size) return raw;
    return raw.filter((t) => t && !bookedIds.has(String(t.id)));
  }

  function renderDirectionChipHTML(sb, isOn, opts) {
    if (!sb) return "";
    const isOrch = !!(sb.autoAdded || sb.source === "orchestrator");
    const prefix = opts && opts.plus ? "+ " : "";
    const cls = "chip-btn" + (isOn ? " on" : "") + (isOrch ? " is-orch" : "");
    const titleAttr = isOrch ? ' title="Добавлено системой (оркестратор)"' : "";
    const dot = isOrch ? '<span class="orch-dot" aria-hidden="true"></span>' : "";
    return `<button type="button" class="${cls}" data-a="mkt-subj" data-v="${esc(sb.id)}"${titleAttr}>${dot}<span>${prefix}${esc(sb.short)}</span></button>`;
  }

  function filterSubjPreviewSubjects(visibleSubjects, st, TDATA) {
    const baseList = Array.isArray(visibleSubjects) ? visibleSubjects : [];
    const byId = new Map();
    baseList.forEach((s) => { if (s && s.id) byId.set(s.id, s); });
    const out = [];
    const seen = new Set();
    const pushItem = (s) => {
      if (!s || !s.id || seen.has(s.id)) return;
      seen.add(s.id);
      out.push(s);
    };
    const previewIds = (TDATA && Array.isArray(TDATA.PREVIEW_SUBJECT_IDS)) ? TDATA.PREVIEW_SUBJECT_IDS : [];
    previewIds.forEach((id) => pushItem(byId.get(id)));
    if (st && st.subject && st.subject !== "all") pushItem(byId.get(st.subject));
    const orch = baseList.filter((s) => s && (s.autoAdded || s.source === "orchestrator"));
    orch.slice(-2).forEach(pushItem);
    baseList.forEach((s) => {
      if (out.length < 12) pushItem(s);
    });
    return out;
  }

  function filterSubjListHTML() {
    const ui = getUi();
    const TDATA = getTDATA();
    if (!TDATA) return "";
    const st = getMkt();
    const query = String(ui.filterSubjQ || "");
    const searchRes = typeof TDATA.searchDirections === "function"
      ? TDATA.searchDirections(query, st.exam)
      : { items: TDATA.SUBJECTS || [], exactMatch: null, normalizedQuery: query.trim().toLowerCase(), rawQuery: query.trim() };
    const matched = searchRes.items || [];
    const qNorm = searchRes.normalizedQuery || "";
    const qRaw = searchRes.rawQuery || "";
    const allChip = `<button type="button" class="chip-btn${st.subject === "all" ? " on" : ""}" data-a="mkt-subj" data-v="all">Все</button>`;

    let bodyHTML = "";
    if (!qNorm && st.exam === "all" && Array.isArray(TDATA.DIRECTION_CATEGORIES)) {
      const catOrder = TDATA.DIRECTION_CATEGORIES.slice();
      const grouped = new Map();
      catOrder.forEach((c) => grouped.set(c, []));
      matched.forEach((sb) => {
        const cat = sb.category || (sb.autoAdded ? "Добавлено оркестратором" : "Школа и экзамены");
        if (!grouped.has(cat)) {
          grouped.set(cat, []);
          catOrder.push(cat);
        }
        grouped.get(cat).push(sb);
      });
      bodyHTML = `<div class="mkt-subj-groups">
        <div class="chip-rail">${allChip}</div>
        ${catOrder.map((cat) => {
          const items = grouped.get(cat) || [];
          if (!items.length) return "";
          return `<div class="mkt-subj-cat">
            <div class="mkt-subj-cat-title">${esc(cat)} · <span class="num">${items.length}</span></div>
            <div class="chip-rail">${items.map((sb) => renderDirectionChipHTML(sb, st.subject === sb.id)).join("")}</div>
          </div>`;
        }).join("")}
      </div>`;
    } else if (matched.length) {
      bodyHTML = `<div class="chip-rail">
        ${!qNorm ? allChip : ""}
        ${matched.map((sb) => renderDirectionChipHTML(sb, st.subject === sb.id)).join("")}
      </div>`;
    } else {
      bodyHTML = `<div class="small muted">В каталоге пока нет совпадений для «${esc(qRaw)}».</div>`;
    }

    const canOfferAdaptiveAdd = qNorm.length >= 2 && !searchRes.exactMatch && st.exam === "all";
    const addHTML = canOfferAdaptiveAdd
      ? `<div class="mkt-subj-add-card">
          <div class="stack" style="gap:3px">
            <b>Не нашли «${esc(qRaw)}» в списке?</b>
            <span class="small muted">Добавим направление в каталог — ИИ-оркестратор начнёт находить преподавателей и адаптировать подборку.</span>
          </div>
          <button type="button" class="btn sm" data-a="mkt-subj-add">+ Выбрать и добавить «${esc(qRaw)}»</button>
        </div>`
      : "";

    return bodyHTML + addHTML;
  }

  function filterModalHTML() {
    const ui = getUi();
    const TDATA = getTDATA();
    if (!ui.filterModal || !TDATA) return "";
    const st = getMkt();
    const days = TDATA.buildCalendarDays(7);
    const list = filterAvailableTutors(st, days, TDATA);
    const totalWord = plural(list.length, "репетитора", "репетиторов", "репетиторов");
    const visibleSubjects = typeof TDATA.subjectsForExam === "function" ? TDATA.subjectsForExam(st.exam) : TDATA.SUBJECTS;
    const canExpandSubj = st.exam === "all" && visibleSubjects.length > 12;
    const isSubjExpanded = canExpandSubj && !!ui.filterSubjExpanded;
    const previewSubjects = canExpandSubj ? filterSubjPreviewSubjects(visibleSubjects, st, TDATA) : visibleSubjects;
    const hiddenSubjCount = Math.max(0, visibleSubjects.length - previewSubjects.length);
    const subjTitle = (st.exam === "ЕГЭ" || st.exam === "ОГЭ") ? `Предметы (${esc(st.exam)})` : "Предмет и направление";
    const subjSectionHTML = isSubjExpanded
      ? `<div class="stack" style="gap:10px">
          <div class="row between mkt-subj-head">
            <span class="small muted">${subjTitle} · <b class="num">${visibleSubjects.length}</b></span>
            <button type="button" class="link-btn small" data-a="mkt-subj-more">Свернуть</button>
          </div>
          <div class="hh-search-box mkt-subj-finder">
            <span class="hh-search-ico">${icon("search")}</span>
            <input class="hh-search-input" id="mkt-subj-q" type="search" autocomplete="off" spellcheck="false" value="${esc(ui.filterSubjQ || "")}" placeholder="Найти предмет или направление…">
            <button type="button" class="search-clear" id="mkt-subj-q-clear" data-a="mkt-subj-q-clear" aria-label="Очистить поиск направления"${ui.filterSubjQ ? "" : ' hidden aria-hidden="true"'}>${icon("x")}</button>
          </div>
          <div id="mkt-subj-picker-list">${filterSubjListHTML()}</div>
        </div>`
      : `<div class="stack" style="gap:8px">
          <div class="row between mkt-subj-head">
            <span class="small muted">${subjTitle}</span>
            ${canExpandSubj ? `<span class="small muted num">${visibleSubjects.length} направлений</span>` : ""}
          </div>
          <div class="chip-rail">
            <button type="button" class="chip-btn${st.subject === "all" ? " on" : ""}" data-a="mkt-subj" data-v="all">Все</button>
            ${previewSubjects.map((sb) => renderDirectionChipHTML(sb, st.subject === sb.id)).join("")}
            ${canExpandSubj && hiddenSubjCount > 0 ? `<button type="button" class="chip-btn mkt-subj-more-btn" data-a="mkt-subj-more">Подробнее (+${hiddenSubjCount})</button>` : ""}
          </div>
        </div>`;
    const pricePresets = [
      [0, "Любая"],
      [800, "до 800 ₽"],
      [1000, "до 1 000 ₽"],
      [1200, "до 1 200 ₽"],
      [1500, "до 1 500 ₽"],
      [2000, "до 2 000 ₽"],
      [3000, "до 3 000 ₽"]
    ];
    const minP = Number(st.minPrice) || 0;
    const maxP = Number(st.maxPrice) || 0;
    const isPresetMax = minP === 0 && pricePresets.some(([v]) => v === maxP);
    const isCustomPrice = !!(st.priceCustom || !isPresetMax);
    const priceReadout = priceFilterLabel(st);

    return `<div class="modal-back is-sheet-back is-filter-back" role="dialog" aria-modal="true" aria-labelledby="filter-modal-title">
      <div class="modal-card sheet-modal is-fullscreen-sheet is-filter-drawer" data-sheet-kind="filter">
        <div class="sheet-grabber-zone" data-sheet-drag="1" role="button" tabindex="0" data-a="filter-close" aria-label="Свернуть фильтры">
          <span class="sheet-grabber"></span>
        </div>
        <div class="sheet-head is-filter-head">
          <b id="filter-modal-title">Фильтры</b>
          <button type="button" class="icon-btn sm filter-close-btn" data-a="filter-close" aria-label="Закрыть фильтры">${icon("x")}</button>
        </div>
        <div class="sheet-body">
          <div class="hh-search-box">
            <span class="hh-search-ico">${icon("search")}</span>
            <input class="hh-search-input" id="mkt-q-modal" type="search" autocomplete="off" spellcheck="false" value="${esc(st.q || "")}" placeholder="Предмет, тема или имя репетитора">
          </div>
          <div class="stack" style="gap:8px">
            <div class="small muted">Экзамен</div>
            <div class="chip-rail">
              ${[["all", "Все"], ["ЕГЭ", "ЕГЭ"], ["ОГЭ", "ОГЭ"]].map(([v, l]) => `<button type="button" class="chip-btn${st.exam === v ? " on" : ""}" data-a="mkt-exam" data-v="${v}">${l}</button>`).join("")}
            </div>
          </div>
          <div class="stack" style="gap:8px">
            <div class="small muted">Актуальность анкеты</div>
            <div class="chip-rail">
              <button type="button" class="chip-btn${!st.onlyBumped ? " on" : ""}" data-a="mkt-bumped-set" data-v="0">За всё время</button>
              <button type="button" class="chip-btn${st.onlyBumped ? " on" : ""}" data-a="mkt-bumped-set" data-v="1">Подняты за последнюю неделю</button>
            </div>
          </div>
          ${subjSectionHTML}
          <div class="stack" style="gap:8px">
            <div class="small muted">Формат</div>
            <div class="chip-rail">
              ${[["all", "Любой"], ["Онлайн", "Онлайн"], ["Очно", "Очно"]].map(([v, l]) => `<button type="button" class="chip-btn${st.format === v ? " on" : ""}" data-a="mkt-format" data-v="${v}">${l}</button>`).join("")}
            </div>
          </div>
          <div class="stack" style="gap:8px">
            <div class="small muted">Город</div>
            <div class="chip-rail">
              ${[["all", "Все"]].concat(((TDATA && TDATA.CITIES) || ["Якутск", "Москва"]).map((c) => [c, c])).map(([v, l]) => `<button type="button" class="chip-btn${(st.city || "all") === v ? " on" : ""}" data-a="mkt-city" data-v="${esc(v)}">${esc(l)}</button>`).join("")}
            </div>
          </div>
          <div class="stack" style="gap:8px">
            <div class="row between"><span class="small muted">Ставка за урок (₽/ч)</span><b class="num" id="filter-price-readout">${esc(priceReadout)}</b></div>
            <div class="chip-rail">
              ${pricePresets.map(([pr, lbl]) => `<button type="button" class="chip-btn${(!isCustomPrice && maxP === pr && minP === 0) ? " on" : ""}" data-a="mkt-price" data-v="${pr}">${lbl}</button>`).join("")}
              <button type="button" class="chip-btn${isCustomPrice ? " on" : ""}" data-a="mkt-price-custom">Своя</button>
            </div>
            ${isCustomPrice ? `<div class="filter-price-inputs">
              <label class="filter-num-box" for="mkt-price-min">
                <span class="small muted">От</span>
                <input class="input filter-num-inp num" id="mkt-price-min" type="text" inputmode="numeric" pattern="[0-9]*" maxlength="5" autocomplete="off" placeholder="0" value="${minP > 0 ? minP : ""}">
                <span class="small muted">₽</span>
              </label>
              <label class="filter-num-box" for="mkt-price-max">
                <span class="small muted">До</span>
                <input class="input filter-num-inp num" id="mkt-price-max" type="text" inputmode="numeric" pattern="[0-9]*" maxlength="5" autocomplete="off" placeholder="99999" value="${maxP > 0 ? maxP : ""}">
                <span class="small muted">₽</span>
              </label>
            </div>` : ""}
          </div>
        </div>
        <div class="sheet-foot filter-sheet-foot">
          <button type="button" class="btn ghost filter-reset-btn" data-a="mkt-reset">Сбросить</button>
          <button type="button" class="btn filter-apply-btn" id="filter-submit-btn" data-a="filter-close">Показать ${list.length} ${totalWord}</button>
        </div>
      </div>
    </div>`;
  }

  function marketSectionHTML(opts) {
    const TDATA = getTDATA();
    if (!TDATA) return "";
    const isLanding = !!(opts && opts.landing);
    const ui = getUi();
    const st = getMkt();
    const days = TDATA.buildCalendarDays(7);
    const rawList = TDATA.filterTutors(st, days);
    const bookedIds = activeBookedTutorIds(st);
    const baseList = bookedIds.size ? rawList.filter((t) => t && !bookedIds.has(String(t.id))) : rawList;
    const favIds = Array.isArray(st.favs) ? st.favs.map(String) : [];
    const list = favIds.length
      ? baseList.slice().sort((a, b) => {
          const ai = favIds.indexOf(String(a && a.id));
          const bi = favIds.indexOf(String(b && b.id));
          const af = ai >= 0 ? 1 : 0;
          const bf = bi >= 0 ? 1 : 0;
          if (af !== bf) return bf - af;
          if (af && bf) return bi - ai;
          return 0;
        })
      : baseList;
    const allMatchedBooked = !list.length && rawList.length > 0;
    const fCount = activeFilterCount(st);
    const pageSize = 8;
    const visibleLimit = isLanding ? Math.max(pageSize, Number(ui.mktVisibleCount) || pageSize) : list.length;
    const visibleList = isLanding ? list.slice(0, visibleLimit) : list;
    const hasMore = isLanding && visibleList.length < list.length;
    const demo = isDevDemoMode();
    const totalCatalog = demo ? (Number(TDATA.CATALOG_TOTAL) || 2480) : (Array.isArray(TDATA.LIST) ? TDATA.LIST.length : 0);
    const visibleSubjects = typeof TDATA.subjectsForExam === "function" ? TDATA.subjectsForExam(st.exam) : TDATA.SUBJECTS;

    const activeChips = [];
    if (st.exam && st.exam !== "all") activeChips.push(`<button type="button" class="chip-btn on" data-a="mkt-reset-chip" data-k="exam">${esc(st.exam)} ×</button>`);
    if (st.subject !== "all") {
      const sb = TDATA.SUBJECTS.find((x) => x.id === st.subject);
      if (sb) activeChips.push(`<button type="button" class="chip-btn on" data-a="mkt-reset-chip" data-k="subject">${esc(sb.short)} ×</button>`);
    }
    if (st.format !== "all") activeChips.push(`<button type="button" class="chip-btn on" data-a="mkt-reset-chip" data-k="format">${esc(st.format)} ×</button>`);
    if (st.city && st.city !== "all") activeChips.push(`<button type="button" class="chip-btn on" data-a="mkt-reset-chip" data-k="city">${esc(st.city)} ×</button>`);
    if (Number(st.minPrice) > 0 || Number(st.maxPrice) > 0) {
      activeChips.push(`<button type="button" class="chip-btn on" data-a="mkt-reset-chip" data-k="price">${esc(priceFilterLabel(st))} ×</button>`);
    }
    if (st.onlyBumped) activeChips.push(`<button type="button" class="chip-btn on" data-a="mkt-reset-chip" data-k="onlyBumped">Подняты за неделю ×</button>`);

    const feedTailHTML = (list.length && isLanding && hasMore)
      ? `<div class="mkt-scroll-sentinel" id="mkt-scroll-sentinel" data-has-more="1">
          <button type="button" class="btn ghost sm" data-a="mkt-load-more">Показать ещё (${visibleList.length} из ${list.length})</button>
        </div>`
      : "";
    const cardsHTML = list.length
      ? `<div class="tutor-grid" id="mkt-tutor-grid">${visibleList.map((t) => tutorCardHTML(t)).join("")}</div>${feedTailHTML}`
      : allMatchedBooked
        ? `<div class="empty">
            <b>Всем подходящим преподавателям вы уже отправили предложение</b>
            <span>Следите за статусами откликов на «Главной» или расширьте параметры поиска.</span>
            <div class="row" style="gap:8px;flex-wrap:wrap;justify-content:center">
              <button type="button" class="btn sm" data-a="go" data-v="home">Открыть «Главную»</button>
              <button type="button" class="btn soft sm" data-a="mkt-reset">Сбросить фильтры</button>
            </div>
          </div>`
        : (!demo && TDATA.serverLoading && !TDATA.serverLoaded)
          ? `<div class="empty" id="mkt-prod-loading">
              <b>Загружаем анкеты преподавателей…</b>
              <span>Получаем актуальный список из каталога Вектор.</span>
            </div>`
          : (!demo && (!Array.isArray(TDATA.LIST) || TDATA.LIST.length === 0))
            ? `<div class="empty" id="mkt-prod-empty">
                <b>Анкет преподавателей пока нет</b>
                <span>Оставьте заявку «Ищу преподавателя» — мы подберём специалиста под ваш бюджет, или подайте анкету репетитора.</span>
                <div class="row" style="gap:8px;flex-wrap:wrap;justify-content:center">
                  <button type="button" class="btn sm" data-a="go-student-lead">Оставить заявку «Ищу преподавателя»</button>
                  <button type="button" class="btn soft sm" data-a="go" data-v="landing">Стать репетитором</button>
                </div>
              </div>`
            : (() => {
                const activeSubjObj = st.subject && st.subject !== "all"
                  ? (TDATA.SUBJECTS || []).find((x) => x.id === st.subject)
                  : null;
                if (activeSubjObj) {
                  return `<div class="empty">
                    <b>По направлению «${esc(activeSubjObj.short)}» оркестратор ещё подбирает преподавателей</b>
                    <span>Оставьте заявку — система найдёт специалиста в базах и пришлёт вам отклики с вашей ценой.</span>
                    <div class="row" style="gap:8px;flex-wrap:wrap;justify-content:center">
                      <button type="button" class="btn sm" data-a="mkt-lead-for-subj" data-v="${esc(activeSubjObj.id)}">Оставить заявку «Ищу преподавателя»</button>
                      <button type="button" class="btn soft sm" data-a="mkt-reset">Сбросить фильтры</button>
                    </div>
                  </div>`;
                }
                return `<div class="empty">
                  <b>По выбранным фильтрам пока никого нет.</b>
                  <span>Попробуй расширить бюджет или сбросить фильтры.</span>
                  <button type="button" class="btn soft sm" data-a="mkt-reset">Сбросить фильтры</button>
                </div>`;
              })();
    const bottomBalanceBar = (!isLanding && !st.bookings.length && Number(st.balance) > 0)
      ? `<div class="row between small muted mkt-foot-bal" style="padding:10px 14px;border-radius:12px;border:1px solid var(--line);background:var(--surface)">
          <span>Доступно на балансе СБП: <b class="num" style="color:var(--ink)">${Number(st.balance).toLocaleString("ru-RU")} ₽</b></span>
          <div class="row" style="gap:6px;flex-wrap:wrap">
            <button type="button" class="btn soft sm" data-a="bal-open">${icon("wallet")}<span>Пополнить</span></button>
            <button type="button" class="btn ghost sm" data-a="go-student-lead">${icon("plus")}<span>Ищу преподавателя</span></button>
          </div>
        </div>`
      : "";

    const eyebrowHTML = demo
      ? `Огромная база · <span class="num" data-countup="${totalCatalog}">${totalCatalog.toLocaleString("ru-RU")}</span>+ анкет`
      : `Реальная база преподавателей · <span class="num">${totalCatalog.toLocaleString("ru-RU")}</span> ${plural(totalCatalog, "анкета", "анкеты", "анкет")}`;

    return `<section class="land-sec" id="land-market" aria-label="Маркетплейс репетиторов">
      ${isLanding ? `<div class="land-sec-head">
        <div>
          <div class="eyebrow">${eyebrowHTML}</div>
          <h2 class="h2">Ищи репетиторов ниже рынка для любой задачи</h2>
        </div>
      </div>` : ""}
      <div class="hh-search-box">
        <span class="hh-search-ico">${icon("search")}</span>
        <input class="hh-search-input" id="mkt-q" type="search" autocomplete="off" spellcheck="false" value="${esc(st.q || "")}" placeholder="ЕГЭ, Python, UX/UI, вокал, дзюдо, физика или имя репетитора">
        ${st.q ? `<button type="button" class="search-clear" data-a="mkt-clear-q" aria-label="Очистить">${icon("x")}</button>` : ""}
      </div>

      <div class="chip-rail swipe is-single-row" id="mkt-quick-rail" role="group" aria-label="Быстрые фильтры">
        <button type="button" class="chip-btn mkt-filter-trigger${fCount ? " on" : ""}" data-a="filter-open">${icon("sliders")}<span>Фильтры</span>${fCount ? `<span class="mkt-flt-badge num">${fCount}</span>` : ""}</button>
        ${activeChips.join("")}
        ${activeChips.length >= 2 ? `<button type="button" class="chip-btn mkt-reset-inline" data-a="mkt-reset">Сбросить</button>` : ""}
        ${st.format !== "Онлайн" ? `<button type="button" class="chip-btn" data-a="mkt-format" data-v="Онлайн">Онлайн</button>` : ""}
        ${!(Number(st.maxPrice) > 0 || Number(st.minPrice) > 0) ? `<button type="button" class="chip-btn" data-a="mkt-price" data-v="1200">До 1 200 ₽</button>` : ""}
        ${!st.onlyBumped ? `<button type="button" class="chip-btn" data-a="mkt-bumped" title="Подняты за последнюю неделю">За неделю</button>` : ""}
      </div>

      <div class="hh-sort-row">
        <span class="small muted">${list.length} ${plural(list.length, "репетитор", "репетитора", "репетиторов")}</span>
        <div class="hh-seg hh-sort-seg" role="group" aria-label="Сортировка анкет">
          <button type="button" data-a="mkt-sort" data-v="actual" aria-pressed="${(st.sort || "actual") === "actual"}">По соответствию</button>
          <button type="button" data-a="mkt-sort" data-v="price_asc" aria-pressed="${st.sort === "price_asc"}">Дешевле</button>
          <button type="button" data-a="mkt-sort" data-v="rating_desc" aria-pressed="${st.sort === "rating_desc"}">По рейтингу</button>
        </div>
      </div>

      ${cardsHTML}
      ${isLanding ? "" : bottomBalanceBar}
    </section>`;
  }

  function viewMarket(opts) {
    opts = opts || {};
    if (opts.inside === false) {
      const dark = opts.dark != null
        ? !!opts.dark
        : (typeof _ctx.effectiveDark === "function" ? !!_ctx.effectiveDark() : false);
      const lockup = typeof brandLockupHTML === "function" ? brandLockupHTML({}) : "<b>Вектор</b>";
      return `<div class="land-page is-market-page" id="market-page" data-inside="0">
        <header class="land-top is-scrolled-light">
          <a href="/" class="brand-home-link" data-a="go" data-v="landing" aria-label="Вектор — на главную">${lockup}</a>
          <nav class="land-links" aria-label="Разделы сайта">
            <a href="/market" data-a="go" data-v="market" aria-current="page">Репетиторы</a>
            <a href="/student?auth=register" data-a="auth-register-open" data-role="student">Для ученика</a>
            <a href="/tutor?auth=register" data-a="auth-register-open" data-role="tutor">Для преподавателя</a>
            <a href="/fees" data-a="go" data-v="fees">Условия оплаты</a>
          </nav>
          <div class="land-top-actions">
            <button type="button" class="icon-btn sm" data-a="theme-toggle" aria-label="Сменить тему">${icon(dark ? "sun" : "moon")}</button>
            <button type="button" class="btn sm" data-a="auth-modal-open">Войти</button>
          </div>
        </header>

        ${marketSectionHTML({ landing: true })}

        <hr class="land-plain-line" aria-hidden="true">

        <footer class="land-footer is-minimal small muted">
          <div class="land-footer-links is-plain">
            <button type="button" class="land-foot-plain" data-a="bug-site">Сообщить о баге</button>
            <button type="button" class="land-foot-plain" data-a="coop-open">Сотрудничество</button>
            <a href="/fees" class="land-foot-plain" data-a="go" data-v="fees">Условия оплаты</a>
            <a href="/terms" class="land-foot-plain">Публичная оферта</a>
            <a href="/refunds" class="land-foot-plain">Возврат и эскроу</a>
            <a href="/privacy" class="land-foot-plain">Политика конфиденциальности</a>
            <button type="button" class="land-foot-plain" data-a="cookie-settings">Настройки cookies</button>
          </div>
        </footer>
      </div>`;
    }
    return marketSectionHTML();
  }

  function studentLeadCardHTML(TDATA, ui) {
    const ld = ui.leadDraft || (ui.leadDraft = {
      subjects: ["chem"],
      subjMenuOpen: false,
      exam: "ЕГЭ",
      format: "Онлайн",
      targetPrice: 1000,
      scheduleNote: "",
      whatsapp: "",
      comment: ""
    });
    const leads = typeof TDATA.getStudentLeads === "function" ? TDATA.getStudentLeads() : [];
    const myLeads = leads.filter((l) => l.mine);
    const subjOptions = (TDATA.SUBJECTS || []).map((sb) => ({ id: sb.id, label: sb.name, short: sb.short }));
    const subjValues = Array.isArray(ld.subjects) && ld.subjects.length ? ld.subjects : ["chem"];

    const myLeadsHTML = myLeads.length
      ? `<div class="stack" style="gap:8px;margin-top:4px">
          <div class="small muted">Ваши открытые запросы в каталоге преподавателей (${myLeads.length}):</div>
          ${renderDataTable({
            id: "student-leads-table",
            cardWrap: false,
            showPresetSwitch: false,
            showSearch: false,
            showColsSwitch: false,
            eyebrow: "",
            title: "",
            filters: [],
            columns: [
              {
                key: "request",
                label: "Запрос и предметы",
                render: (item) => {
                  const subjLabels = typeof TDATA.subjectNamesForIds === "function"
                    ? TDATA.subjectNamesForIds(item.subjects)
                    : item.subjects;
                  return `<div class="stack" style="gap:4px">
                    <b>${esc(item.exam)} · ${esc(item.format)}</b>
                    <div class="row" style="gap:4px;flex-wrap:wrap">
                      ${subjLabels.map((lbl) => `<span class="chip accent">${esc(lbl)}</span>`).join("")}
                    </div>
                  </div>`;
                }
              },
              {
                key: "comment",
                label: "Комментарий",
                render: (item) => `<span class="small ink2">${esc(item.comment || "—")}</span>`
              },
              {
                key: "budget",
                label: "Бюджет",
                num: true,
                render: (item) => `<b class="num">${Number(item.targetPrice).toLocaleString("ru-RU")} ₽/ч</b>`
              },
              {
                key: "status",
                label: "Статус",
                render: (item) => `<span class="bb-tbl-st ${item.responded ? "is-confirmed" : "is-trial"}">${item.responded ? "Преподаватель откликнулся" : "Опубликовано для преподавателей"}</span>`
              },
              {
                key: "actions",
                label: "Действие",
                isActions: true,
                render: (item) => `<button type="button" class="btn ghost sm" data-a="lead-remove" data-id="${esc(item.id)}">Снять</button>`
              }
            ],
            rows: myLeads
          })}
        </div>`
      : "";

    return `<section class="card pad-lg stack" id="study-lead-card" style="gap:14px">
      <div class="row between" style="gap:10px;flex-wrap:wrap">
        <div>
          <div class="eyebrow">Обратный отклик преподавателей</div>
          <h2 class="h2">Ищу преподавателя по предметам</h2>
          <p class="small muted">Опубликуйте запрос с мультивыбором предметов (например, Химия и Биология) — она сразу появится в каталоге преподавателей, чтобы репетиторы написали вам сами.</p>
        </div>
        <span class="chip accent">Попасть в каталог для преподавателей</span>
      </div>
      <form class="stack" style="gap:10px" data-f="student-lead">
        <fieldset class="stu-notch-field is-select">
          <legend>Предметы (можно выбрать несколько)</legend>
          ${typeof hhMultiSelectHTML === "function"
            ? hhMultiSelectHTML({
                id: "lead-subjects",
                options: subjOptions,
                values: subjValues,
                placeholder: "Выберите нужные предметы",
                open: !!ld.subjMenuOpen,
                toggleAction: "lead-subj-toggle",
                pickAction: "lead-subj-pick",
                ariaLabel: "Предметы поиска преподавателя"
              })
            : ""}
        </fieldset>
        <div class="fields">
          <div class="field">
            <span class="label">Экзамен</span>
            <div class="switch" role="group" aria-label="Экзамен заявки">
              ${["ЕГЭ", "ОГЭ", "ДВИ / Олимпиады"].map((ex) => `<button type="button" data-a="lead-exam" data-v="${esc(ex)}" aria-pressed="${(ld.exam || "ЕГЭ") === ex}">${esc(ex)}</button>`).join("")}
            </div>
          </div>
          <div class="field">
            <span class="label">Формат</span>
            <div class="switch" role="group" aria-label="Формат заявки">
              ${["Онлайн", "Очно"].map((fm) => `<button type="button" data-a="lead-format" data-v="${esc(fm)}" aria-pressed="${(ld.format || "Онлайн") === fm}">${esc(fm)}</button>`).join("")}
            </div>
          </div>
        </div>
        <div class="fields">
          <fieldset class="stu-notch-field">
            <legend><label for="lead-price">Желаемая ставка (₽/ч)</label></legend>
            <input class="stu-notch-input num" id="lead-price" name="targetPrice" type="number" min="0" max="99999" step="50" value="${Number(ld.targetPrice) || 1000}">
          </fieldset>
          ${(EGE.phoneField && typeof EGE.phoneField.phoneFieldHTML === "function")
            ? EGE.phoneField.phoneFieldHTML({ scope: "lead-wa", id: "lead-wa", name: "whatsapp", label: "Телефон (WhatsApp / MAX)", value: ld.whatsapp || "", country: ld.whatsappCountry || "RU", compact: true })
            : `<fieldset class="stu-notch-field">
                <legend><label for="lead-wa">Телефон (WhatsApp / MAX)</label></legend>
                <input class="stu-notch-input num" id="lead-wa" name="whatsapp" type="text" maxlength="22" placeholder="+7 (914) 000-00-00" value="${esc(ld.whatsapp && typeof TDATA.formatPhoneMask === "function" ? TDATA.formatPhoneMask(ld.whatsapp) : (ld.whatsapp || "+7 "))}">
              </fieldset>`}
        </div>
        <fieldset class="stu-notch-field">
          <legend><label for="lead-comment">Что важно в подготовке (время, цель баллов, тема)</label></legend>
          <input class="stu-notch-input" id="lead-comment" name="comment" maxlength="160" placeholder="Например: ищу преподавателя по химии и биологии, цель 85+, удобно Пн/Ср в 17:00" value="${esc(ld.comment || "")}">
        </fieldset>
        <div class="row" style="gap:8px;flex-wrap:wrap">
          <button type="submit" class="btn lead-submit-btn">${icon("spark")}<span>Опубликовать заявку для преподавателей</span></button>
        </div>
      </form>
      ${myLeadsHTML}
    </section>`;
  }

  /**
   * Считает стоимость уроков выбранной недели, учёт замороженного резерва (escrow)
   * и сумму пополнения баланса, чтобы хватило на все занятия недели.
   */
  function computeStudyWeekBilling(st, weekRows, weekOffset) {
    const rows = Array.isArray(weekRows) ? weekRows : [];
    const balance = Math.max(0, Math.round(Number(st && st.balance) || 0));
    const reserveLeftByBooking = {};
    const seenBk = new Set();
    rows.forEach((row) => {
      const bk = row && row.booking;
      if (!bk || !bk.id || seenBk.has(bk.id)) return;
      seenBk.add(bk.id);
      const sp = bk.schedulePlan;
      const hasPlanDows = !!(sp && (sp.status === "confirmed" || sp.status === "sent_to_tutor") && Array.isArray(sp.dows) && sp.dows.length);
      const recursEveryWeek = hasPlanDows || bk.dow != null;
      // Резерв по заявке покрывает первый урок текущей недели (или единственную разовую дату, если она на следующей неделе).
      const reserveAppliesHere = weekOffset === 0 || !recursEveryWeek;
      reserveLeftByBooking[bk.id] = reserveAppliesHere ? Math.max(0, Math.round(Number(bk.reserved) || 0)) : 0;
    });

    let totalCost = 0;
    let coveredByReserve = 0;
    let neededFromBalance = 0;
    const items = rows.map((row) => {
      const price = Math.max(0, Math.round(Number(row.offerPrice) || 0));
      const bkId = row.booking && row.booking.id ? String(row.booking.id) : "";
      const availReserve = bkId ? (reserveLeftByBooking[bkId] || 0) : 0;
      const fromReserve = Math.min(price, availReserve);
      if (bkId) reserveLeftByBooking[bkId] = Math.max(0, availReserve - fromReserve);
      const fromBalance = Math.max(0, price - fromReserve);
      totalCost += price;
      coveredByReserve += fromReserve;
      neededFromBalance += fromBalance;
      return {
        id: row.id,
        dayShort: row.dayShort,
        hour: row.hour,
        tutorName: row.tutorName,
        subjectName: row.subjectName,
        price,
        fromReserve,
        fromBalance,
        isTrial: !!row.isTrial
      };
    });

    const deficit = Math.max(0, neededFromBalance - balance);
    return {
      lessonCount: items.length,
      totalCost,
      coveredByReserve,
      neededFromBalance,
      balance,
      deficit,
      items
    };
  }

  /** Верхний баннер уведомления о балансе на выбранную неделю во вкладке «Учёба». */
  function studyBillingNoticeHTML(b, ui, weekOffset) {
    if (!b || !b.lessonCount) return "";
    const fmt = (n) => Math.max(0, Math.round(Number(n) || 0)).toLocaleString("ru-RU");
    const weekWord = weekOffset === 0 ? "На этой неделе" : "На следующей неделе";
    const lessonsTxt = `${b.lessonCount} ${plural(b.lessonCount, "урок", "урока", "уроков")}`;
    const isDue = b.deficit > 0;
    const isOpen = !!(ui && ui.studyBillingOpen);
    const reasonTxt = `${weekWord} у вас ${lessonsTxt} на ${fmt(b.totalCost)} ₽. Не хватает ${fmt(b.deficit)} ₽.`;
    const plannedVerb = plural(b.lessonCount, "запланирован", "запланировано", "запланировано");
    const title = isDue ? `Нужно пополнить счёт на ${fmt(b.deficit)} ₽` : "Баланса хватает на все уроки";
    const sub = isDue
      ? `${weekWord} у вас ${lessonsTxt} на ${fmt(b.totalCost)} ₽${b.coveredByReserve > 0 ? ` (${fmt(b.coveredByReserve)} ₽ уже в резерве)` : ""}`
      : `${weekWord} ${plannedVerb} ${lessonsTxt} на ${fmt(b.totalCost)} ₽`;

    const noteTxt = b.coveredByReserve > 0
      ? `Почему такая сумма: за ${lessonsTxt} (${fmt(b.totalCost)} ₽) первый урок (${fmt(b.coveredByReserve)} ₽) уже заморожен в резерве при записи, а для оставшихся уроков (${fmt(b.neededFromBalance)} ₽) используются средства с баланса (${fmt(b.balance)} ₽).`
      : `Почему такая сумма: за ${lessonsTxt} нужно ${fmt(b.totalCost)} ₽, сейчас на балансе ${fmt(b.balance)} ₽.`;

    const rowsHtml = b.items.map((it) => {
      const tag = it.price === 0
        ? `<span class="study-bill-tag is-ok">Бесплатно</span>`
        : it.fromBalance === 0
          ? `<span class="study-bill-tag is-ok">В резерве</span>`
          : it.fromReserve > 0
            ? `<span class="study-bill-tag is-warn">Частично с баланса</span>`
            : `<span class="study-bill-tag is-warn">С баланса</span>`;
      const meta = [it.tutorName, it.subjectName].filter(Boolean).join(" · ");
      return `<div class="study-bill-row">
        <div class="study-bill-row-info">
          <b>${esc(it.dayShort)} · ${esc(it.hour)}</b>
          <span class="small muted">${esc(meta)}</span>
        </div>
        <div class="study-bill-row-right">
          ${tag}
          <b class="num">${it.price > 0 ? `${fmt(it.price)} ₽` : "0 ₽"}</b>
        </div>
      </div>`;
    }).join("");

    const summaryHtml = `<div class="study-bill-summary">
      <div class="study-bill-sum-line"><span>Всего за ${esc(lessonsTxt)}</span><b class="num">${fmt(b.totalCost)} ₽</b></div>
      ${b.coveredByReserve > 0 ? `<div class="study-bill-sum-line"><span>Уже в резерве по заявке</span><b class="num">−${fmt(b.coveredByReserve)} ₽</b></div>` : ""}
      <div class="study-bill-sum-line"><span>На балансе сейчас</span><b class="num">${fmt(b.balance)} ₽</b></div>
      <div class="study-bill-sum-line is-total">
        <span>${isDue ? "Нужно пополнить" : "Останется после уроков"}</span>
        <b class="num">${fmt(isDue ? b.deficit : Math.max(0, b.balance - b.neededFromBalance))} ₽</b>
      </div>
    </div>`;

    return `<section class="card study-bill-banner ${isDue ? "is-due" : "is-ok"}" id="study-billing-notice" aria-live="polite">
      <div class="study-bill-head">
        <div class="study-bill-copy">
          <div class="study-bill-title-row">
            <span class="study-bill-ico" aria-hidden="true">${icon(isDue ? "wallet" : "check")}</span>
            <b class="study-bill-title">${esc(title)}</b>
          </div>
          <span class="small ink2">${esc(sub)}</span>
        </div>
        <div class="study-bill-actions">
          ${isDue ? `<button type="button" class="btn sm" data-a="bal-open" data-amount="${b.deficit}" data-reason="${esc(reasonTxt)}">${icon("wallet")}<span>Пополнить ${fmt(b.deficit)} ₽</span></button>` : ""}
          <button type="button" class="btn ${isDue ? "ghost" : "soft"} sm" data-a="study-billing-toggle" aria-expanded="${isOpen ? "true" : "false"}">${isOpen ? "Скрыть" : "Подробнее"}</button>
        </div>
      </div>
      ${isOpen ? `<div class="study-bill-details" id="study-billing-details">
        <div class="study-bill-note small">${esc(noteTxt)}</div>
        <div class="study-bill-list">${rowsHtml}</div>
        ${summaryHtml}
      </div>` : ""}
    </section>`;
  }

  /** Вкладка «Учёба»: только записанные репетиторы, переписка WhatsApp, поиск преподавателя и план ЕГЭ. */
  function viewStudy() {
    const TDATA = getTDATA();
    if (!TDATA) return "";
    const ui = getUi();
    const isAiMode = Boolean(ui && ui.workspaceMode === "ai");
    const st = getMkt();
    const tab = isAiMode ? "week" : (ui.studyTab || "week");
    const rawWeek = Number(ui.studyWeekOffset);
    const weekOffset = Number.isFinite(rawWeek) ? Math.max(-12, Math.min(12, Math.trunc(rawWeek))) : 0;
    const isPastWeek = weekOffset < 0;
    const cs = sCalState();
    const weekDays = TDATA.buildWeekDays(weekOffset, studyTodayIso(cs));
    const subjFilter = ui.studySubj || "all";

    const bookedList = [];
    const seenTutors = new Set();
    st.bookings.forEach((bk) => {
      if (seenTutors.has(bk.tutorId)) return;
      seenTutors.add(bk.tutorId);
      const t = TDATA.LIST.find((x) => x.id === bk.tutorId) || {
        id: bk.tutorId,
        name: bk.tutorName,
        subject: "bio",
        subjects: ["bio"],
        subjectName: bk.subjectName || "Подготовка",
        price: bk.tutorPrice || bk.offerPrice || 1000,
        verified: true,
        whatsapp: "79142100101"
      };
      bookedList.push({ tutor: t, booking: bk });
    });

    const header = "";

    if (tab === "tests") {
      return `${header}<div class="row" style="margin-bottom:8px"><button type="button" class="btn ghost sm" data-a="study-tab" data-tab="week">← Расписание</button></div>${typeof _ctx.viewTests === "function" ? _ctx.viewTests({ embedded: true }) : ""}`;
    }

    if (tab === "plan") {
      return `${header}<div class="row" style="margin-bottom:8px"><button type="button" class="btn ghost sm" data-a="study-tab" data-tab="week">← Расписание</button></div>${typeof _ctx.viewPlan === "function" ? _ctx.viewPlan() : ""}`;
    }

    if (tab === "stats") {
      return `${header}<div class="row" style="margin-bottom:8px"><button type="button" class="btn ghost sm" data-a="study-tab" data-tab="week">← Расписание</button></div>${typeof _ctx.viewStats === "function" ? _ctx.viewStats({ embedded: true }) : ""}`;
    }

    if (tab === "chats") {
      if (!bookedList.length) {
        return `${header}
          <div class="empty">
            <b>Пока нет преподавателей, к которым вы записаны</b>
            <span>Выберите преподавателя во вкладке «Поиск» — после записи здесь появятся прямые чаты WhatsApp, Telegram и MAX.</span>
            <button type="button" class="btn sm" data-a="go" data-v="market">Перейти в «Поиск»</button>
          </div>
          ${studentLeadCardHTML(TDATA, ui)}`;
      }
      const sorted = bookedList.slice().sort((a, b) => (b.booking.status === "accepted" ? 1 : 0) - (a.booking.status === "accepted" ? 1 : 0));
      const chatRows = sorted.map(({ tutor: t, booking: bk }) => {
        const trialDefault = (TDATA && TDATA.TRIAL_PRICE != null) ? Number(TDATA.TRIAL_PRICE) : 490;
        const isTrial = !!bk.isTrial;
        const trialRub = bk.offerPrice != null && Number.isFinite(Number(bk.offerPrice)) ? Number(bk.offerPrice) : trialDefault;
        const slot = `${bk.dayLabel}, ${bk.hour}`;
        const msgTxt = `Здравствуйте, ${t.name}! Пишу по поводу занятия ${bk.dayLabel} в ${bk.hour} (${bk.subjectName}, ${isTrial ? (trialRub === 0 ? "бесплатный пробный урок" : `пробный урок 60 мин (${trialRub} ₽)`) : "ставка " + bk.offerPrice + " ₽/ч"}).`;
        const statusTxt = bk.status === "accepted"
          ? "Подтверждён · выберите мессенджер"
          : (isTrial ? (trialRub === 0 ? "Запрос на пробный · Бесплатно" : `Запрос на пробный · ${trialRub} ₽`) : `Отклик ${bk.offerPrice} ₽/ч`);
        return {
          id: "chat-" + String(t.id || bk.id),
          tutor: t,
          booking: bk,
          isTrial,
          slot,
          msgTxt,
          statusTxt,
          tutorName: t.name,
          subjectName: bk.subjectName || t.subjectName
        };
      });
      const chatsCols = [3, 5, 7].includes(Number(ui.studyChatsCols)) ? Number(ui.studyChatsCols) : 5;
      const chatsTableHtml = renderDataTable({
        id: "study-chats-table",
        cardWrap: false,
        showPresetSwitch: false,
        eyebrow: "",
        title: "",
        cols: chatsCols,
        query: ui.studyChatsQuery || "",
        colsAction: "study-chats-cols",
        filterAction: "study-chats-filter",
        searchAction: "study-chats-q",
        searchId: "study-chats-q",
        searchPlaceholder: "Поиск: преподаватель, предмет, слот…",
        filters: [],
        columns: [
          {
            key: "tutor",
            label: "Преподаватель",
            render: (row, h) => `<div class="row" style="gap:10px;align-items:center;min-width:0">
              ${tutorAvatarHTML(row.tutor)}
              <div class="stack" style="gap:2px;min-width:0">
                <div class="row" style="gap:6px;flex-wrap:wrap">
                  <b>${esc(row.tutor.name)}</b>
                  ${row.tutor.verified ? `<span class="verified-badge">${icon("check")}</span>` : ""}
                </div>
                ${h.cols === 3 ? `<span class="small muted">${esc(row.subjectName)} · ${esc(row.slot)}</span>` : ""}
              </div>
            </div>`
          },
          {
            key: "subjectRate",
            label: "Предмет и ставка",
            minCols: 5,
            render: (row) => `<div class="stack" style="gap:2px">
              <span>${esc(row.subjectName)}</span>
              <span class="small muted num">${row.isTrial ? ((row.booking && row.booking.offerPrice != null && Number(row.booking.offerPrice) === 0) ? "пробный · Бесплатно" : `пробный · ${(row.booking && row.booking.offerPrice != null ? Number(row.booking.offerPrice) : 490).toLocaleString("ru-RU")} ₽`) : `от ${row.tutor.price} ₽/ч`}</span>
            </div>`
          },
          {
            key: "status",
            label: "Статус",
            minCols: 5,
            render: (row) => `<span class="bb-tbl-st ${row.booking.status === "accepted" ? "is-confirmed" : "is-info"}">${esc(row.statusTxt)}</span>`
          },
          {
            key: "slot",
            label: "Ближайший слот",
            num: true,
            render: (row) => `<span class="small num">${esc(row.slot)}</span>`
          },
          {
            key: "format",
            label: "Формат",
            minCols: 7,
            render: (row) => `<span class="small">${esc(row.booking.format || "Онлайн")}</span>`
          },
          {
            key: "messengers",
            label: "Мессенджеры",
            isActions: true,
            render: (row) => {
              const tm = String((row.booking && row.booking.telemostUrl) || ensureUnifiedTelemostUrl(st) || "");
              const resolvedTutor = resolveTutorWithContacts(row.tutor);
              const waHref = TDATA.whatsappUrl(resolvedTutor, row.msgTxt);
              const linksHtml = (EGE.kit && typeof EGE.kit.messengerLinksHTML === "function")
                ? EGE.kit.messengerLinksHTML({ entity: resolvedTutor, available: tutorChannels(resolvedTutor), allowHoldAdd: true, message: row.msgTxt, primaryLabel: "WhatsApp", compact: true })
                : `<a class="btn confirm sm" href="${esc(waHref)}" target="_blank" rel="noopener">${icon("msg")}<span>WhatsApp</span></a>`;
              return tm
                ? `<div class="row" style="gap:6px;flex-wrap:wrap"><a class="btn soft sm" href="${esc(tm)}" target="_blank" rel="noopener noreferrer">${icon("video")}<span>Телемост</span></a>${linksHtml}</div>`
                : linksHtml;
            }
          }
        ],
        rows: chatRows,
        searchFields: (row) => [row.tutorName, row.subjectName, row.slot, row.statusTxt, row.booking.format].join(" "),
        emptyText: "По поисковому запросу чатов не найдено."
      });
      return `${header}
        <div class="hh-notice-card">
          <b>Чаты только с вашими преподавателями</b>
          <span class="small ink2">Здесь собраны преподаватели, к которым вы записались. Нажмите на активный канал или удерживайте серый Telegram / MAX, чтобы указать контакт.</span>
        </div>
        <div class="hh-chat-list" style="padding:14px">${chatsTableHtml}</div>`;
    }

    const weekRange = `${weekDays[0].num} ${weekDays[0].month} — ${weekDays[6].num} ${weekDays[6].month}`;
    const sd = stuDraftState();
    const tc = getTcCal();
    const stuTz = String(cs.timezone || "UTC+3");
    const tzOffsetMin = typeof tc.parseUtcOffsetMin === "function" ? tc.parseUtcOffsetMin(stuTz) : 180;
    const nowInTz = new Date(Date.now() + tzOffsetMin * 60000);
    const todayIso = `${nowInTz.getUTCFullYear()}-${String(nowInTz.getUTCMonth() + 1).padStart(2, "0")}-${String(nowInTz.getUTCDate()).padStart(2, "0")}`;

    const activeStudyBookings = isAiMode
      ? []
      : (st.bookings || []).filter((bk) => {
          if (!bk) return false;
          const stLower = String(bk.status || "").toLowerCase();
          return stLower !== "cancelled" && stLower !== "declined" && stLower !== "refunded";
        });
    const customEventsAll = Array.isArray(cs.customEvents) ? cs.customEvents : [];

    const weekTitle = weekOffset === 0
      ? "Эта неделя"
      : (weekOffset === 1
        ? "Следующая неделя"
        : (weekOffset === -1
          ? "Прошлая неделя"
          : (weekOffset < -1 ? `${Math.abs(weekOffset)} нед. назад` : `Через ${weekOffset} нед.`)));

    const gcalMod = getGcalMod();
    const neighborDayFn = typeof gcalMod.buildNeighborDay === "function"
      ? gcalMod.buildNeighborDay
      : ((dayObj, delta) => {
          const dow = ((Number(dayObj && dayObj.dow) || 0) + delta + 7) % 7;
          let iso = "";
          const m = String((dayObj && dayObj.iso) || "").match(/^(\d{4})-(\d{2})-(\d{2})$/);
          if (m) {
            const dt = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]) + delta));
            iso = `${dt.getUTCFullYear()}-${String(dt.getUTCMonth() + 1).padStart(2, "0")}-${String(dt.getUTCDate()).padStart(2, "0")}`;
          }
          return { dow, iso };
        });
    const matchesBkDay = (bk, dObj) => {
      if (!bk || !dObj) return false;
      const sp = bk.schedulePlan;
      if (sp && (sp.status === "confirmed" || sp.status === "sent_to_tutor") && Array.isArray(sp.dows) && sp.dows.length) {
        return sp.dows.map(Number).includes(Number(dObj.dow));
      }
      return bk.dayIso === dObj.iso || (bk.dow != null && Number(bk.dow) === dObj.dow);
    };
    const matchesCustomDay = (ev, dObj) => {
      if (!ev || !dObj) return false;
      if (ev.weekly) return String(ev.dow) === String(dObj.dow);
      if (ev.dayIso && dObj.iso) return String(ev.dayIso) === String(dObj.iso);
      return String(ev.dow) === String(dObj.dow);
    };
    const buildLessonRow = (bk, dObj) => {
      const rawTutor = TDATA.LIST.find((x) => x.id === bk.tutorId) || { id: bk.tutorId, name: bk.tutorName, subjectName: bk.subjectName, whatsapp: "79142100101", verified: true };
      const tutor = resolveTutorWithContacts(rawTutor);
      const isTrial = !!bk.isTrial;
      const sp = bk.schedulePlan;
      const usePlanHour = sp && (sp.status === "confirmed" || sp.status === "sent_to_tutor") && sp.hour;
      const lessonHour = usePlanHour ? sp.hour : (bk.hour || "14:00");
      const sMin = parseMinSafe(lessonHour, 14 * 60);
      const maxEnd = Math.min(2880, sMin + 24 * 60);
      const eMin = bk.endHour
        ? Math.min(maxEnd, Math.max(sMin + 15, parseEndSafe(bk.endHour, sMin, sMin + 60, Boolean(bk.endNextDay))))
        : Math.min(maxEnd, sMin + (Number(bk.durationMin) >= 15 ? Number(bk.durationMin) : 60));
      return {
        id: `${bk.id}-${dObj.iso}`,
        dayLabel: dObj.fullLabel,
        dayShort: dObj.shortLabel,
        origDow: String(dObj.dow),
        origIso: String(dObj.iso || ""),
        hour: lessonHour,
        startMin: sMin,
        endMin: Math.min(1440, eMin),
        fullStartMin: sMin,
        fullEndMin: eMin,
        spansNext: eMin > 1440,
        overflowEndMin: eMin > 1440 ? eMin - 1440 : 0,
        timeLabel: fmtRangeSafe(sMin, eMin),
        format: bk.format || "Онлайн",
        tutorName: bk.tutorName,
        subjectName: bk.subjectName,
        offerPrice: bk.offerPrice != null && Number.isFinite(Number(bk.offerPrice)) ? Number(bk.offerPrice) : (isTrial ? 490 : 0),
        isTrial,
        status: bk.status || "pending",
        tutor,
        booking: bk
      };
    };
    const buildCustomRow = (ev, dObj) => {
      const sMin = parseMinSafe(ev.startTime, 14 * 60);
      const maxEnd = Math.min(2880, sMin + 24 * 60);
      const eMin = Math.min(maxEnd, Math.max(sMin + 15, parseEndSafe(ev.endTime, sMin, sMin + 60, Boolean(ev.endNextDay))));
      return {
        ev,
        origDow: String(dObj.dow),
        origIso: String(dObj.iso || ""),
        startMin: sMin,
        endMin: Math.min(1440, eMin),
        fullStartMin: sMin,
        fullEndMin: eMin,
        spansNext: eMin > 1440,
        overflowEndMin: eMin > 1440 ? eMin - 1440 : 0,
        startTime: fmtMinSafe(sMin),
        endTime: fmtMinSafe(eMin > 1440 ? eMin - 1440 : eMin),
        timeLabel: fmtRangeSafe(sMin, eMin)
      };
    };

    const dayGroups = [];
    const weekRows = [];
    weekDays.forEach((d) => {
      const prevD = neighborDayFn(d, -1);
      const dayLessons = activeStudyBookings.filter((bk) => matchesBkDay(bk, d)).map((bk) => buildLessonRow(bk, d)).sort((a, b) => a.startMin - b.startMin);
      const dayCustom = customEventsAll.filter((ev) => matchesCustomDay(ev, d)).map((ev) => buildCustomRow(ev, d)).sort((a, b) => a.startMin - b.startMin);
      const contLessons = prevD
        ? activeStudyBookings.filter((bk) => matchesBkDay(bk, prevD)).map((bk) => buildLessonRow(bk, prevD)).filter((row) => row.spansNext && row.overflowEndMin > 0)
            .map((row) => Object.assign({}, row, { startMin: 0, endMin: row.overflowEndMin, spansNext: false, fromPrev: true, timeLabel: `00:00–${fmtMinSafe(row.overflowEndMin)}` }))
        : [];
      const contCustom = prevD
        ? customEventsAll.filter((ev) => matchesCustomDay(ev, prevD)).map((ev) => buildCustomRow(ev, prevD)).filter((row) => row.spansNext && row.overflowEndMin > 0)
            .map((row) => Object.assign({}, row, { startMin: 0, endMin: row.overflowEndMin, spansNext: false, fromPrev: true, startTime: "00:00", timeLabel: `00:00–${fmtMinSafe(row.overflowEndMin)}` }))
        : [];

      weekRows.push(...dayLessons);
      dayGroups.push({ day: d, lessons: dayLessons, custom: dayCustom, contLessons, contCustom });
    });

    const selectedGroup =
      (ui.studySelectedIso && dayGroups.find((g) => g.day.iso === ui.studySelectedIso)) ||
      dayGroups.find((g) => g.day.iso === todayIso && (g.lessons.length + g.custom.length) > 0) ||
      dayGroups.find((g) => g.day.iso >= todayIso && (g.lessons.length + g.custom.length) > 0) ||
      dayGroups.find((g) => (g.lessons.length + g.custom.length) > 0) ||
      dayGroups.find((g) => g.day.iso === todayIso) ||
      dayGroups[0];
    const activeDay = selectedGroup ? selectedGroup.day : weekDays[0];
    const selectedIso = activeDay ? activeDay.iso : "";
    const activeDowStr = activeDay ? String(activeDay.dow) : String(new Date().getDay());
    const activeLessons = selectedGroup ? selectedGroup.lessons : [];
    const activeCustom = selectedGroup ? selectedGroup.custom : [];
    const totalDayCount = activeLessons.length + activeCustom.length;
    const isActivePast = isPastWeek || Boolean(selectedIso && selectedIso < todayIso);

    const desktopMode = cs.desktopMode === "list" ? "list" : "week";
    const asideCollapsed = Boolean(cs.asideCollapsed);
    const inspectorOpen = Boolean(cs.inspectorOpen);
    const selectedEvKey = String(cs.selectedEvKey || "");
    const srcRaw = (cs.filters && typeof cs.filters === "object") ? cs.filters : {};
    const srcFilters = { lessons: srcRaw.lessons !== false, custom: srcRaw.custom !== false };

    const layoutFn = typeof tc.layoutOverlapEvents === "function"
      ? tc.layoutOverlapEvents
      : ((evs) => evs.map((ev) => Object.assign({}, ev, { leftPct: 0, widthPct: 100, zIndex: 3, isOverlapFront: false })));

    const busyIsoSet = new Set();
    let weekTotalCnt = 0;
    const gcalCols = dayGroups.map((g) => {
      const d = g.day;
      const dDowStr = String(d.dow);
      const dIsPast = isPastWeek || Boolean(d.iso && d.iso < todayIso);
      const dIsToday = Boolean(d.iso && d.iso === todayIso);
      const dIsSelected = Boolean(selectedIso && d.iso === selectedIso);
      const dayCnt = g.lessons.length + g.custom.length;
      weekTotalCnt += dayCnt;
      if (dayCnt > 0 && d.iso) busyIsoSet.add(String(d.iso));

      const rawEvents = [];
      if (srcFilters.lessons) {
        g.lessons.concat(g.contLessons || []).forEach((row) => {
          const bk = row.booking;
          const accepted = bk.status === "accepted";
          rawEvents.push({
            kind: "student",
            key: `bk:${bk.id}`,
            color: accepted ? "blue" : "amber",
            startMin: row.startMin,
            endMin: row.endMin,
            fullStartMin: row.fullStartMin,
            fullEndMin: row.fullEndMin,
            spansNext: Boolean(row.spansNext),
            fromPrev: Boolean(row.fromPrev),
            origDow: row.origDow,
            origIso: row.origIso,
            timeLabel: row.timeLabel,
            title: row.tutorName || "Репетитор",
            meta: [row.subjectName || "", row.format || "Онлайн"].filter(Boolean).join(" · "),
            isPast: dIsPast || bk.status === "completed",
            isCancelled: false,
            hasConflict: false
          });
        });
      }
      if (srcFilters.custom) {
        g.custom.concat(g.contCustom || []).forEach((row) => {
          const ev = row.ev;
          rawEvents.push({
            kind: "custom",
            key: `ev:${ev.id}`,
            color: ev.color || "blue",
            isTask: ev.eventType === "task",
            isDone: Boolean(ev.done),
            startMin: row.startMin,
            endMin: row.endMin,
            fullStartMin: row.fullStartMin,
            fullEndMin: row.fullEndMin,
            spansNext: Boolean(row.spansNext),
            fromPrev: Boolean(row.fromPrev),
            origDow: row.origDow,
            origIso: row.origIso,
            timeLabel: row.timeLabel,
            title: ev.title || "(Без названия)",
            meta: [ev.location || "", ev.note || ""].filter(Boolean).join(" · "),
            isPast: dIsPast,
            isCancelled: false,
            hasConflict: false
          });
        });
      }
      return {
        day: d,
        dowStr: dDowStr,
        totalCnt: dayCnt,
        isPast: dIsPast,
        isToday: dIsToday,
        isSelected: dIsSelected,
        events: layoutFn(rawEvents)
      };
    });

    const weekPicker = gcalMod.renderWeekNavHTML({
      isPastWeek,
      ariaLabel: "Выбор недели",
      stepAction: "study-week-step",
      resetAction: "study-week",
      resetExtraAttrs: 'data-today="1"',
      weekTitle,
      weekRange
    });

    const daysStripHTML = gcalMod.renderDaysStripHTML({
      isPastWeek,
      swipeKey: "study",
      ariaLabel: isAiMode ? "Дни недели и события" : "Дни недели и количество уроков",
      days: dayGroups.map((g) => ({
        wd: g.day.wd,
        num: g.day.num,
        count: g.lessons.length + g.custom.length,
        isOn: g.day.iso === selectedIso,
        isToday: Boolean(g.day.iso && g.day.iso === todayIso),
        isPastDay: isPastWeek || Boolean(g.day.iso && g.day.iso < todayIso),
        action: "study-day-pick",
        dataAttrs: `data-iso="${esc(g.day.iso)}"`
      }))
    });

    const lessonCardsHTML = activeLessons.map((row) => {
      const bk = row.booking;
      const isEvFocused = selectedEvKey === ("bk:" + bk.id);
      const isWeekly = bk.schedulePlan && bk.schedulePlan.weekly !== false;
      if (isPastWeek) {
        return `<article class="study-lesson-card is-past${isEvFocused ? " is-focused" : ""}" data-booking-id="${esc(bk.id)}">
          <div class="study-lesson-time-row">
            <b class="num" style="font-size:15px">Урок в ${esc(row.hour)}${(row.endMin - row.startMin) !== 60 ? ` · ${row.endMin - row.startMin} мин` : ""}</b>
            <span class="small muted">${esc(row.dayShort)} · ${esc(row.format)}</span>
          </div>
          <div class="study-lesson-pills">
            <span class="chip tc-past-chip">✓ Проведён</span>
            ${isWeekly ? `<span class="chip tc-past-chip">Каждую неделю</span>` : ""}
          </div>
          <div class="tutor-name-line">
            ${tutorAvatarHTML(row.tutor)}
            <div class="tutor-person-meta">
              <div class="tutor-title-inline">
                <button type="button" class="tutor-profile-jump-btn" data-a="mc-open-bid-profile" data-booking-id="${esc(bk.id)}" data-tutor-id="${esc(bk.tutorId || "")}" title="Открыть в «Откликах»"><b class="tutor-person-name">${esc(row.tutorName)}</b></button>
              </div>
              <span class="small muted">${esc(bk.exam || "ЕГЭ")} · ${esc(row.subjectName)} · ${row.isTrial ? `Пробный ${row.offerPrice.toLocaleString("ru-RU")} ₽` : `${row.offerPrice.toLocaleString("ru-RU")} ₽/ч`}</span>
            </div>
          </div>
        </article>`;
      }
      const accepted = bk.status === "accepted";
      const ch = tutorChannels(row.tutor);
      const telemostUrl = String(bk.telemostUrl || ensureUnifiedTelemostUrl(st) || "").trim();
      const isEditingTm = ui.telemostEditId === bk.id;
      const tmBlock = telemostBlockHTML(bk, telemostUrl, isEditingTm, ui, "Зайти в Яндекс Телемост");
      const msgTxt = `Здравствуйте, ${row.tutorName}! Пишу по уроку ${row.dayShort} в ${row.hour} (${row.subjectName}).${telemostUrl ? " Ссылка на Яндекс Телемост: " + telemostUrl : ""}`;
      const waHref = TDATA.whatsappUrl(row.tutor, msgTxt);
      const msgBar = (EGE.kit && typeof EGE.kit.messengerLinksHTML === "function")
        ? EGE.kit.messengerLinksHTML({ entity: row.tutor, available: ch, allowHoldAdd: true, message: msgTxt, primaryLabel: "WhatsApp", compact: true })
        : `<a class="btn confirm sm" href="${esc(waHref)}" target="_blank" rel="noopener">${icon("msg")}<span>WhatsApp</span></a>`;
      return `<article class="study-lesson-card${isEvFocused ? " is-focused" : ""}" data-booking-id="${esc(bk.id)}">
        <div class="study-lesson-time-row">
          <b class="num" style="font-size:15px">Урок в ${esc(row.hour)}${(row.endMin - row.startMin) !== 60 ? ` · ${row.endMin - row.startMin} мин` : ""}</b>
          <span class="small muted">${esc(row.dayShort)} · ${esc(row.format)}</span>
        </div>
        <div class="study-lesson-pills">
          ${isWeekly ? `<span class="chip accent">Каждую неделю</span>` : ""}
          <span class="bb-tbl-st ${accepted ? "is-confirmed" : "is-pending"}">${accepted ? "Подтверждён" : "На рассмотрении"}</span>
        </div>
        <div class="tutor-name-line">
          ${tutorAvatarHTML(row.tutor)}
          <div class="tutor-person-meta">
            <div class="tutor-title-inline">
              <button type="button" class="tutor-profile-jump-btn" data-a="mc-open-bid-profile" data-booking-id="${esc(bk.id)}" data-tutor-id="${esc(bk.tutorId || "")}" title="Открыть в «Откликах»"><b class="tutor-person-name">${esc(row.tutorName)}</b></button>
              ${row.tutor.verified !== false ? `<span class="verified-badge">${icon("check")}</span>` : ""}
            </div>
            <span class="small muted">${esc(bk.exam || "ЕГЭ")} · ${esc(row.subjectName)} · ${row.isTrial ? `Пробный ${row.offerPrice.toLocaleString("ru-RU")} ₽` : `${row.offerPrice.toLocaleString("ru-RU")} ₽/ч`}${row.tutor && row.tutor.id ? ` · ${ratingBtnHTML(row.tutor)}` : ""}</span>
          </div>
        </div>
        <div class="bid-telemost-box">${tmBlock}</div>
        ${msgBar}
        <span class="study-hold-hint">Удерживайте WhatsApp, Telegram или MAX, чтобы указать или изменить контакт</span>
        ${bookingTrustActionsHTML(bk, row.tutor, st)}
        <button type="button" class="btn ghost sm study-cancel-btn" data-a="mkt-cancel-book" data-id="${esc(bk.id)}">Отменить занятие</button>
      </article>`;
    }).join("");

    const customDayCardsHTML = activeCustom.map((cus) => {
      const ev = cus.ev;
      const isEvFocused = selectedEvKey === ("ev:" + ev.id);
      const isTask = ev.eventType === "task";
      const isDone = Boolean(ev.done);
      const isCardPast = isDone || isActivePast;
      return `<article class="study-lesson-card${isCardPast ? " is-past" : ""}${isEvFocused ? " is-focused" : ""}" data-cal-ev="${esc(ev.id)}">
        <div class="study-lesson-time-row">
          <b class="num" style="font-size:15px">${esc(cus.startTime || "14:00")}–${esc(cus.endTime || "15:00")}</b>
          <span class="small muted">${esc(activeDay ? activeDay.shortLabel : "")}${ev.location ? ` · ${esc(ev.location)}` : ""}</span>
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
          ${isTask ? `<button type="button" class="btn ${isDone ? "ghost" : "confirm"} sm" data-a="study-cal-ev-toggle" data-id="${esc(ev.id)}">${isDone ? "Вернуть в работу" : "✓ Выполнено"}</button>` : ""}
          <button type="button" class="btn ghost sm study-cancel-btn" data-a="study-cal-ev-del" data-id="${esc(ev.id)}">Удалить</button>
        </div>
      </article>`;
    }).join("");

    const dayLessonsHTML = (lessonCardsHTML || customDayCardsHTML)
      ? `<div class="study-day-cards">${lessonCardsHTML}${customDayCardsHTML}</div>`
      : (isActivePast
        ? `<div class="empty is-past"><b>На ${esc(activeDay ? activeDay.fullLabel : "этот день")} прошедших ${isAiMode ? "событий" : "занятий"} нет</b><span>Листайте дни или недели влево и вправо, чтобы посмотреть историю.</span></div>`
        : (isAiMode
          ? `<div class="empty"><b>На ${esc(activeDay ? activeDay.fullLabel : "этот день")} событий нет</b><span>Нажмите «+ Добавить», чтобы запланировать событие или задачу.</span></div>`
          : `<div class="empty"><b>${!bookedList.length ? "Вы пока не записаны ни к одному преподавателю" : `На ${esc(activeDay ? activeDay.fullLabel : "этот день")} событий нет`}</b><span>Нажмите «+ Добавить», чтобы запланировать задачу, или найдите преподавателя в «Поиске».</span></div>`));

    const capFn = typeof gcalMod.capFirstStr === "function" ? gcalMod.capFirstStr : ((s) => String(s || ""));
    const monthHeading = typeof gcalMod.formatWeekMonthHeading === "function" ? gcalMod.formatWeekMonthHeading(weekDays) : weekRange;
    const miniAnchorIso = String((weekDays[3] && weekDays[3].iso) || (weekDays[0] && weekDays[0].iso) || todayIso);
    const miniModel = typeof gcalMod.buildMiniMonthModel === "function"
      ? gcalMod.buildMiniMonthModel(miniAnchorIso, weekDays, todayIso, String(selectedIso || ""), busyIsoSet)
      : { monthLabel: monthHeading, cells: [] };
    const miniWdLabels = Array.isArray(gcalMod.GCAL_MINI_WD) ? gcalMod.GCAL_MINI_WD : GCAL_MINI_WD_FALLBACK;
    const tzOptions = Array.isArray(tc.TZ_OPTIONS) ? tc.TZ_OPTIONS : TZ_FALLBACK;

    const draftState = (sd.calAddDraft && typeof sd.calAddDraft === "object") ? sd.calAddDraft : {};
    const draftType = draftState.type === "task" ? "task" : "event";
    const draftColor = ["blue", "amber", "green", "purple", "rose"].includes(draftState.color) ? draftState.color : "blue";
    const draftStartMin = snapQuarterSafe(parseMinSafe(sd.calAddHour || "14:00", 14 * 60));
    const draftMaxEnd = Math.min(2880, draftStartMin + 24 * 60);
    const draftEndRaw = parseEndSafe(sd.calAddEndHour, draftStartMin, Math.min(draftMaxEnd, draftStartMin + 60), false);
    const draftEndMin = Math.min(draftMaxEnd, Math.max(draftStartMin + 15, snapQuarterSafe(draftEndRaw, draftMaxEnd)));
    const draftStartStr = fmtMinSafe(draftStartMin);
    const draftEndStr = fmtEndValSafe(draftEndMin);
    const HOUR_H = 60;
    const draftOverflowMin = Math.max(0, draftEndMin - 1440);
    const draftDay1EndMin = Math.min(1440, draftEndMin);
    const draftTopPx = Math.max(0, Math.round((draftStartMin / 60) * HOUR_H));
    const draftHeightPx = Math.max(15, Math.round(((draftDay1EndMin - draftStartMin) / 60) * HOUR_H) - 1);
    const draftNextHeightPx = draftOverflowMin > 0 ? Math.max(15, Math.round((draftOverflowMin / 60) * HOUR_H) - 1) : 0;
    const draftAnchorIso = String(sd.calAddDayIso || (activeDay && activeDay.iso) || "");
    const draftAnchorDow = Number(activeDowStr);
    const draftNextDay = neighborDayFn({ dow: draftAnchorDow, iso: draftAnchorIso }, 1);
    const draftNextDowStr = draftNextDay ? String(draftNextDay.dow) : "";
    const draftNextIso = draftNextDay ? String(draftNextDay.iso || "") : "";
    const gridHours = Array.from({ length: 24 }, (_, hh) => `${String(hh).padStart(2, "0")}:00`);
    const gridTotalH = gridHours.length * HOUR_H;
    const nowMin = nowInTz.getUTCHours() * 60 + nowInTz.getUTCMinutes();
    const nowTopPx = Math.round((nowMin / 60) * HOUR_H);
    const activeColIdx = Math.max(0, weekDays.findIndex((wd) => String(wd.iso) === String(selectedIso)));

    const gcalTopbarHTML = `<div class="tc-gcal-topbar" role="toolbar" aria-label="Управление календарём недели">
      <div class="tc-gcal-tb-left">
        <button type="button" class="icon-btn sm tc-gcal-aside-btn" data-a="study-gcal-aside-toggle" aria-pressed="${!asideCollapsed}" title="${asideCollapsed ? "Показать боковую панель календаря" : "Скрыть боковую панель календаря"}">${icon("cal")}</button>
        <button type="button" class="btn ghost sm tc-gcal-today-btn" data-a="study-week" data-w="0" data-today="1">Сегодня</button>
        <div class="tc-gcal-nav-pair">
          <button type="button" class="icon-btn sm" data-a="study-week-step" data-delta="-1" aria-label="Предыдущая неделя" title="Прошлая неделя">‹</button>
          <button type="button" class="icon-btn sm" data-a="study-week-step" data-delta="1" aria-label="Следующая неделя" title="Следующая неделя">›</button>
        </div>
        <h2 class="tc-gcal-month-title">${esc(monthHeading)}</h2>
        <span class="chip tc-gcal-week-chip">${esc(weekTitle)} · ${weekTotalCnt}</span>
      </div>
      <div class="tc-gcal-tb-right">
        <button type="button" class="btn soft sm" data-a="study-cal-open-add" data-hour="14:00">+ Добавить</button>
        <div class="hh-seg tc-gcal-view-seg" role="group" aria-label="Вид календаря">
          <button type="button" data-a="study-gcal-view" data-v="week" aria-pressed="${desktopMode === "week"}">Неделя</button>
          <button type="button" data-a="study-gcal-view" data-v="list" aria-pressed="${desktopMode === "list"}">Список</button>
        </div>
      </div>
    </div>`;

    const miniMonthHTML = gcalMod.renderMiniMonthHTML({
      miniModel,
      wdLabels: miniWdLabels,
      stepAction: "study-week-step",
      jumpAction: "study-cal-jump-iso"
    });

    const calFiltersHTML = `<div class="tc-gcal-sources" aria-label="Мои календари">
      <div class="tc-gcal-sources-title">Мои календари</div>
      ${isAiMode ? "" : `<button type="button" class="tc-gcal-src-btn is-student${srcFilters.lessons ? " is-on" : ""}" data-a="study-gcal-filter" data-src="lessons" aria-pressed="${srcFilters.lessons}">
        <span class="tc-gcal-src-box" aria-hidden="true">${srcFilters.lessons ? "✓" : ""}</span>
        <span>Мои уроки</span>
      </button>`}
      <button type="button" class="tc-gcal-src-btn is-custom${srcFilters.custom ? " is-on" : ""}" data-a="study-gcal-filter" data-src="custom" aria-pressed="${srcFilters.custom}">
        <span class="tc-gcal-src-box" aria-hidden="true">${srcFilters.custom ? "✓" : ""}</span>
        <span>События и задачи</span>
      </button>
    </div>`;

    const draftStateCheck = (sd.calAddDraft && typeof sd.calAddDraft === "object") ? sd.calAddDraft : null;
    if (sd.calAddOpen && draftStateCheck && String(draftStateCheck.editKey || "").startsWith("bk:")) {
      const checkBkId = String(draftStateCheck.editKey).slice(3);
      if (isAiMode || !(st.bookings || []).some((b) => b && String(b.id) === checkBkId)) {
        sd.calAddOpen = false;
        sd.calAddDraft = null;
        if (cs.selectedEvKey === "bk:" + checkBkId) cs.selectedEvKey = "";
      }
    }
    const calAddPopoverHTML = sd.calAddOpen ? (() => {
      const editKey = String(draftState.editKey || "").trim();
      const popSide = activeColIdx >= 3 ? "left" : "right";
      let calOwnerName = "Мой календарь";
      try {
        const pf = typeof _ctx.profile === "function" ? _ctx.profile() : null;
        if (pf && pf.name) calOwnerName = String(pf.name);
      } catch (_) {}
      const shouldAnimatePop = Boolean(draftState._entering);
      if (draftState._entering) draftState._entering = false;
      const isDesktopPop = typeof window === "undefined" || !window.innerWidth || window.innerWidth > 899;
      const savedPos = (isDesktopPop && typeof tc.getSavedGcalPopPos === "function") ? tc.getSavedGcalPopPos() : null;
      const popStyle = savedPos ? `position:fixed;left:${savedPos.left}px;top:${savedPos.top}px;right:auto` : "";
      const footerLeftHTML = editKey.startsWith("ev:")
        ? `<button type="button" class="btn ghost sm tc-gcal-pop-del" data-a="study-cal-ev-del" data-id="${esc(editKey.slice(3))}">${icon("trash")}<span>Удалить</span></button>`
        : (editKey.startsWith("bk:")
          ? `<button type="button" class="btn ghost sm tc-gcal-pop-del" data-a="mkt-cancel-book" data-id="${esc(editKey.slice(3))}">${icon("trash")}<span>Отменить</span></button>`
          : "");
      return gcalMod.renderGcalAddPopoverHTML({
        editKey,
        footerLeftHTML,
        popSide,
        animateOpen: shouldAnimatePop,
        popStyle,
        popDragged: Boolean(savedPos && savedPos.dragged),
        savedTelemostUrl: String((cs && cs.savedTelemostUrl) || "").trim(),
        closeAction: "study-cal-close-add",
        formAction: "study-cal-add",
        inputDataAttr: "data-study-cal",
        titleName: "title",
        titleValue: draftState.title || "",
        titleRequired: false,
        titleMaxLen: 80,
        titlePlaceholder: draftType === "task" ? (isAiMode ? "Добавьте задачу" : "Добавьте задачу или ДЗ") : "Добавьте название",
        activeTab: draftType,
        tabs: [
          { id: "event", label: "Событие", action: "study-cal-add-type" },
          { id: "task", label: "Задача", action: "study-cal-add-type" }
        ],
        dateHTML: esc(capFn(activeDay ? (activeDay.fullLabel || activeDay.shortLabel) : "")),
        startStr: draftStartStr,
        endStr: draftEndStr,
        tzLabel: stuTz,
        weekly: Boolean(draftState.weekly),
        repeatAction: "study-cal-add-repeat",
        videoValue: draftState.videoUrl || "",
        telemostAction: "study-cal-add-telemost",
        locationValue: draftState.location || "",
        locationPlaceholder: isAiMode ? "Место (Онлайн / Офис / Дом)" : "Место (Онлайн / Школа / Дом)",
        locationChoices: isAiMode ? ["Онлайн", "Офис", "Дом"] : ["Онлайн", "Школа", "Дом"],
        locationPickAction: "study-cal-add-loc-pick",
        noteValue: draftState.note || "",
        notePlaceholder: "Добавить заметку или тему",
        ownerName: calOwnerName,
        color: draftColor,
        colorAction: "study-cal-add-color"
      });
    })() : "";

    const gcalDesktopHTML = gcalMod.renderGcalWeekGridHTML({
      id: "study-gcal-week",
      asideHTML: `${miniMonthHTML}\n        ${calFiltersHTML}`,
      cols: gcalCols,
      gridHours,
      gridTotalH,
      hourH: HOUR_H,
      startHour: 0,
      endHour: 24,
      tzOptions,
      activeTz: stuTz,
      tzDataAttr: "data-study-cal",
      dayHeaderAction: "study-gcal-day",
      dayHeaderAttrsFn: (col) => `data-iso="${esc((col.day && col.day.iso) || "")}" data-dow="${esc(col.dowStr)}" data-inspect="1"`,
      cellAction: "study-cal-open-add",
      showNowLine: true,
      nowTopPx,
      draft: (sd.calAddOpen && !String((draftState && draftState.editKey) || "")) ? {
        title: String(draftState.title || "").trim(),
        startStr: draftStartStr,
        endStr: draftEndStr,
        timeLabel: `${draftStartStr} – ${typeof gcalMod.formatEndLabel === "function" ? gcalMod.formatEndLabel(draftEndMin) : (draftEndMin > 1440 ? `${fmtMinSafe(draftEndMin - 1440)} (+1 д.)` : draftEndStr)}`,
        topPx: draftTopPx,
        heightPx: draftHeightPx,
        overflowEndMin: draftOverflowMin,
        nextHeightPx: draftNextHeightPx,
        nextEndStr: fmtMinSafe(draftOverflowMin),
        color: draftColor
      } : null,
      isDraftColFn: (col) => Boolean((sd.calAddDayIso && col.day && col.day.iso && String(sd.calAddDayIso) === String(col.day.iso)) || (!sd.calAddDayIso && col.dowStr === activeDowStr)),
      isDraftNextColFn: (col) => Boolean(draftOverflowMin > 0 && draftNextDay && ((draftNextIso && col.day && col.day.iso && String(draftNextIso) === String(col.day.iso)) || (!draftNextIso && col.dowStr === draftNextDowStr))),
      selectedEvKey,
      eventAction: "study-gcal-select",
      eventAttrsFn: (col, ev) => `data-iso="${esc(ev.origIso || (col.day && col.day.iso) || "")}" data-dow="${esc(ev.origDow || col.dowStr)}" data-ev-key="${esc(ev.key)}" data-ev-kind="${esc(ev.kind)}" data-start-min="${ev.fullStartMin != null ? ev.fullStartMin : ev.startMin}" data-end-min="${ev.fullEndMin != null ? ev.fullEndMin : ev.endMin}" data-ev-part="${ev.fromPrev ? "cont" : (ev.spansNext ? "start" : "single")}" data-ev-iso="${esc(ev.origIso || (col.day && col.day.iso) || "")}"`
    });

    if (desktopMode === "week" && typeof tc.scheduleRestoreGcalScroll === "function") {
      tc.scheduleRestoreGcalScroll(sd.calAddOpen);
    }

    const billing = computeStudyWeekBilling(st, weekRows, weekOffset);
    const billingBannerHTML = (isAiMode || !activeStudyBookings.length || isPastWeek) ? "" : studyBillingNoticeHTML(billing, ui, weekOffset);

    const enrolledSection = `${billingBannerHTML}
      <section class="stack study-cal-card tc-cal-mode-${desktopMode}" id="study-week-strip">
        ${gcalTopbarHTML}
        <div class="tc-cal-mobile-head">
          <div class="tc-cal-toolbar">
            <button type="button" class="btn soft sm" data-a="study-cal-open-add" data-hour="14:00">+ Добавить</button>
          </div>
          ${weekPicker}
          ${daysStripHTML}
        </div>
        ${calAddPopoverHTML}
        ${(() => {
          const gcalApi = EGE.gcal;
          if (gcalApi && typeof gcalApi.bindGcalInspectorResizer === "function") gcalApi.bindGcalInspectorResizer();
          const inspectorW = (gcalApi && typeof gcalApi.readInspectorWidth === "function") ? gcalApi.readInspectorWidth() : 340;
          const resizerHTML = (gcalApi && typeof gcalApi.renderGcalResizerHTML === "function") ? gcalApi.renderGcalResizerHTML("study-gcal-inspector-close") : "";
          return `<div class="tc-gcal-shell is-mode-${desktopMode}${inspectorOpen ? " has-inspector" : ""}${asideCollapsed ? " is-aside-collapsed" : ""}" style="--gcal-inspector-w:${inspectorW}px">
          ${gcalDesktopHTML}
          ${resizerHTML}
          <div class="tc-gcal-inspector-wrap">`;
        })()}
            <div class="study-day-panel${isActivePast ? " is-past-week" : ""}">
              <div class="row between" style="gap:8px;flex-wrap:wrap;align-items:center">
                <b>${esc(activeDay ? activeDay.fullLabel : "")}</b>
                <div class="row" style="gap:6px;align-items:center">
                  ${isActivePast ? `<span class="chip tc-past-chip">${isPastWeek ? "Прошедшая неделя" : "Прошедший день"}</span>` : ""}
                  <span class="chip num">${totalDayCount} ${isAiMode ? plural(totalDayCount, "событие", "события", "событий") : plural(totalDayCount, "урок", "урока", "уроков")}</span>
                  <button type="button" class="icon-btn sm tc-gcal-inspector-close" data-a="study-gcal-inspector-close" aria-label="Закрыть панель дня">${icon("x")}</button>
                </div>
              </div>
              ${dayLessonsHTML}
            </div>
          </div>
        </div>
      </section>`;

    return `${header}
      ${enrolledSection}
      ${isAiMode ? "" : studentLeadCardHTML(TDATA, ui)}`;
  }

  function publishStudentBid(booking, tutor) {
    if (!booking || !EGE.realtime || typeof EGE.realtime.publish !== "function") return null;
    const isTrial = !!booking.isTrial || Number(booking.offerPrice) === 0;
    const rate = Number(booking.offerPrice || 0);
    const tName = (tutor && tutor.name) || booking.tutorName || "Репетитор";
    const tSlug = String((tutor && (tutor.slug || tutor.id)) || booking.tutorId || "tutor");
    return EGE.realtime.publish({
      channel: "tutor",
      eventType: "market.bid.created",
      title: isTrial ? "Новая заявка на пробный урок (0 ₽)" : "Новая ставка от ученика",
      message: `${tName} · ${booking.dayLabel || "Слот"}, ${booking.hour || "14:00"} · ${isTrial ? "Пробный 0 ₽" : (rate.toLocaleString("ru-RU") + " ₽/ч")}`,
      tutorSlug: tSlug,
      payload: Object.assign({
        bookingId: booking.id,
        tutorId: booking.tutorId || tSlug,
        tutorName: tName,
        studentName: booking.studentName || "Заявка ученика (из /market)"
      }, booking)
    });
  }

  function markJustConfirmedSched(bkId) {
    const ui = getUi();
    const idStr = String(bkId || "");
    if (!idStr) return;
    ui.justConfirmedSchedId = idStr;
    const seq = (ui.justConfirmedSchedSeq || 0) + 1;
    ui.justConfirmedSchedSeq = seq;
    if (typeof setTimeout === "function") {
      setTimeout(() => {
        if (ui.justConfirmedSchedSeq !== seq) return;
        ui.justConfirmedSchedId = "";
        if (typeof document === "undefined" || typeof document.querySelectorAll !== "function") return;
        try {
          document.querySelectorAll("#home-bids-section .bid-sched-confirmed.is-just-confirmed").forEach((node) => {
            if (node && node.classList) node.classList.remove("is-just-confirmed");
          });
        } catch (e) { /* игнор */ }
      }, 2000);
    }
  }

  function handleAction(act, el) {
    const ui = getUi();
    const d = (el && el.dataset) || {};
    const TDATA = getTDATA();
    if (act === "home-bid-filter") {
      ui.homeBidFilter = "all";
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "bid-telemost-edit") {
      ui.telemostEditId = d.id || "";
      ui.telemostError = "";
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "bid-telemost-cancel") {
      ui.telemostEditId = "";
      ui.telemostError = "";
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "bid-telemost-gen") {
      const st = getMkt();
      const bk = (st.bookings || []).find((x) => x.id === d.id);
      if (!bk) return false;
      const nextUrl = generateTelemostUrl();
      st.telemostUrl = nextUrl;
      (st.bookings || []).forEach((b) => { if (b) b.telemostUrl = nextUrl; });
      if (EGE.views && EGE.views.messenger && typeof EGE.views.messenger.syncTelemostUrl === "function") {
        EGE.views.messenger.syncTelemostUrl(nextUrl);
      }
      ui.telemostEditId = "";
      ui.telemostError = "";
      if (typeof _ctx.saveMkt === "function") _ctx.saveMkt();
      if (_ctx.store && _ctx.store.backend && _ctx.store.user && EGE.api && EGE.api.bookings && bk.serverSynced) {
        EGE.api.bookings.updateTelemost(bk.id, nextUrl, "student").catch(() => {});
      }
      if (typeof _ctx.notifySide === "function") {
        _ctx.notifySide(
          "Яндекс Телемост",
          "Создана новая ссылка встречи — уведомление со ссылкой отправлено преподавателю",
          {
            inbox: true,
            kind: "telemost",
            bookingId: bk.id,
            threadId: bk.serverSynced ? ("booking:" + bk.id) : "",
            actionUrl: nextUrl,
            actionLabel: "Войти в Телемост",
            duration: 5600
          }
        );
      }
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "bid-sched-day") {
      const st = getMkt();
      const bk = (st.bookings || []).find((x) => x.id === d.id);
      if (!bk) return false;
      const tutor = TDATA && TDATA.LIST ? TDATA.LIST.find((x) => x.id === bk.tutorId) : null;
      const draft = getSchedDraft(bk, tutor);
      const dow = Number(d.dow);
      if (!Number.isInteger(dow) || dow < 0 || dow > 6) return false;
      const cur = Array.isArray(draft.dows) ? draft.dows.slice() : [];
      const idx = cur.indexOf(dow);
      if (idx >= 0) cur.splice(idx, 1);
      else cur.push(dow);
      draft.dows = sortDows(cur);
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "bid-sched-hour") {
      const st = getMkt();
      const bk = (st.bookings || []).find((x) => x.id === d.id);
      if (!bk) return false;
      const tutor = TDATA && TDATA.LIST ? TDATA.LIST.find((x) => x.id === bk.tutorId) : null;
      const draft = getSchedDraft(bk, tutor);
      if (d.hour) draft.hour = String(d.hour);
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "bid-sched-weekly") {
      const st = getMkt();
      const bk = (st.bookings || []).find((x) => x.id === d.id);
      if (!bk) return false;
      const tutor = TDATA && TDATA.LIST ? TDATA.LIST.find((x) => x.id === bk.tutorId) : null;
      const draft = getSchedDraft(bk, tutor);
      draft.weekly = draft.weekly === false;
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "bid-sched-edit") {
      const st = getMkt();
      const bk = (st.bookings || []).find((x) => x.id === d.id);
      if (!bk) return false;
      const tutor = TDATA && TDATA.LIST ? TDATA.LIST.find((x) => x.id === bk.tutorId) : null;
      const sp = bk.schedulePlan || {};
      const map = ui.schedDrafts || (ui.schedDrafts = {});
      map[bk.id] = {
        dows: Array.isArray(sp.dows) && sp.dows.length ? sortDows(sp.dows) : suggestTwoDows(bk, tutor),
        hour: String(sp.hour || bk.hour || "16:00"),
        weekly: sp.weekly !== false
      };
      ui.schedEditId = bk.id;
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "bid-sched-send") {
      const st = getMkt();
      const bk = (st.bookings || []).find((x) => x.id === d.id);
      if (!bk) return false;
      const tutor = TDATA && TDATA.LIST ? TDATA.LIST.find((x) => x.id === bk.tutorId) : null;
      const draft = getSchedDraft(bk, tutor);
      const dows = sortDows(draft.dows);
      if (dows.length < 1) {
        if (typeof _ctx.toast === "function") _ctx.toast("Выберите хотя бы 1 день недели");
        return true;
      }
      const hour = String(draft.hour || bk.hour || "16:00");
      const weekly = draft.weekly !== false;
      const botText = formatWeeklyBotPhrase(dows, hour, weekly);
      bk.schedulePlan = {
        status: "confirmed",
        autoConfirmed: true,
        dows,
        hour,
        weekly,
        botText,
        updatedAt: Date.now()
      };
      bk.dows = dows.slice();
      bk.hour = hour;
      bk.dayLabel = formatDaysShort(dows);
      if (ui.schedEditId === bk.id) ui.schedEditId = "";
      if (typeof _ctx.saveMkt === "function") _ctx.saveMkt();
      if (_ctx.store && _ctx.store.backend && _ctx.store.user && EGE.api && EGE.api.bookings && bk.serverSynced) {
        EGE.api.bookings.updateSchedule(bk.id, bk.schedulePlan).catch(() => {});
      }
      if (EGE.realtime && typeof EGE.realtime.publish === "function") {
        EGE.realtime.publish({
          channel: "tutor",
          eventType: "market.schedule.proposed",
          title: "Бот: график занятий закреплён",
          message: `Ученик занимается ${botText} (${bk.subjectName})`,
          tutorSlug: String((tutor && (tutor.slug || tutor.id)) || bk.tutorId || "tutor"),
          payload: { bookingId: bk.id, schedulePlan: bk.schedulePlan }
        });
      }
      markJustConfirmedSched(bk.id);
      if (typeof _ctx.toast === "function") {
        _ctx.toast(`График закреплён в «Календаре» · ${bk.dayLabel}, ${hour}`);
      }
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "bid-sched-confirm") {
      const st = getMkt();
      const bk = (st.bookings || []).find((x) => x.id === d.id);
      if (!bk || !bk.schedulePlan) return false;
      bk.schedulePlan.status = "confirmed";
      bk.schedulePlan.updatedAt = Date.now();
      bk.dows = sortDows(bk.schedulePlan.dows);
      bk.hour = String(bk.schedulePlan.hour || bk.hour || "16:00");
      bk.dayLabel = formatDaysShort(bk.dows);
      if (typeof _ctx.saveMkt === "function") _ctx.saveMkt();
      if (_ctx.store && _ctx.store.backend && _ctx.store.user && EGE.api && EGE.api.bookings && bk.serverSynced) {
        EGE.api.bookings.updateSchedule(bk.id, bk.schedulePlan).catch(() => {});
      }
      markJustConfirmedSched(bk.id);
      if (typeof _ctx.toast === "function") _ctx.toast(`График закреплён в «Календаре» · ${bk.dayLabel}, ${bk.hour}`);
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "bid-sched-alt-sim") {
      const st = getMkt();
      const bk = (st.bookings || []).find((x) => x.id === d.id);
      if (!bk) return false;
      const tutor = TDATA && TDATA.LIST ? TDATA.LIST.find((x) => x.id === bk.tutorId) : null;
      const plan = bk.schedulePlan || { dows: suggestTwoDows(bk, tutor), hour: bk.hour || "16:00", weekly: true };
      const alt = suggestAltSchedule(plan.dows, plan.hour, tutor);
      plan.status = "tutor_proposed";
      plan.altDows = alt.dows;
      plan.altHour = alt.hour;
      plan.altBotText = formatWeeklyBotPhrase(alt.dows, alt.hour, plan.weekly !== false);
      plan.updatedAt = Date.now();
      bk.schedulePlan = plan;
      if (typeof _ctx.saveMkt === "function") _ctx.saveMkt();
      if (typeof _ctx.notifySide === "function") {
        _ctx.notifySide("Преподаватель предложил другие даты", `${formatDaysShort(alt.dows)} · ${alt.hour}`, { inbox: false });
      }
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "bid-sched-accept-alt") {
      const st = getMkt();
      const bk = (st.bookings || []).find((x) => x.id === d.id);
      if (!bk || !bk.schedulePlan || !Array.isArray(bk.schedulePlan.altDows)) return false;
      const sp = bk.schedulePlan;
      sp.dows = sortDows(sp.altDows);
      sp.hour = String(sp.altHour || sp.hour || "17:00");
      sp.botText = formatWeeklyBotPhrase(sp.dows, sp.hour, sp.weekly !== false);
      sp.status = "confirmed";
      sp.updatedAt = Date.now();
      bk.dows = sp.dows.slice();
      bk.hour = sp.hour;
      bk.dayLabel = formatDaysShort(sp.dows);
      if (typeof _ctx.saveMkt === "function") _ctx.saveMkt();
      if (_ctx.store && _ctx.store.backend && _ctx.store.user && EGE.api && EGE.api.bookings && bk.serverSynced) {
        EGE.api.bookings.updateSchedule(bk.id, bk.schedulePlan).catch(() => {});
      }
      markJustConfirmedSched(bk.id);
      if (typeof _ctx.toast === "function") _ctx.toast(`Новые даты закреплены в «Календаре» · ${bk.dayLabel}, ${bk.hour}`);
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "mkt-bk-filter") {
      if (d.clearQ === "1") ui.mktBkQuery = "";
      ui.mktBkFilter = ["pending", "accepted"].includes(d.v) ? d.v : "all";
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "mkt-bk-cols") {
      const c = Number(d.cols);
      ui.mktBkCols = [3, 5, 7].includes(c) ? c : 5;
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "study-billing-toggle") {
      ui.studyBillingOpen = !ui.studyBillingOpen;
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "study-chats-cols") {
      const c = Number(d.cols);
      ui.studyChatsCols = [3, 5, 7].includes(c) ? c : 5;
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "study-chats-filter") {
      if (d.clearQ === "1") ui.studyChatsQuery = "";
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "study-day-pick") {
      ui.studySelectedIso = String(d.iso || "");
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "study-gcal-aside-toggle") {
      const cs = sCalState();
      cs.asideCollapsed = !cs.asideCollapsed;
      saveStudentCal();
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "study-gcal-view") {
      const cs = sCalState();
      cs.desktopMode = d.v === "list" ? "list" : "week";
      saveStudentCal();
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "study-gcal-filter") {
      const cs = sCalState();
      const src = String(d.src || "");
      if (src === "lessons" || src === "custom") {
        cs.filters = cs.filters || { lessons: true, custom: true };
        cs.filters[src] = cs.filters[src] === false;
        saveStudentCal();
        if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      }
      return true;
    }
    if (act === "study-gcal-day") {
      const cs = sCalState();
      if (d.iso) ui.studySelectedIso = String(d.iso);
      cs.selectedEvKey = "";
      if (d.inspect === "1") cs.inspectorOpen = true;
      saveStudentCal();
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "study-gcal-select") {
      const cs = sCalState();
      if (d.iso) ui.studySelectedIso = String(d.iso);
      const evKey = String(d.evKey || "");
      if (evKey.startsWith("ev:")) {
        const ev = (Array.isArray(cs.customEvents) ? cs.customEvents : []).find((x) => x && ("ev:" + x.id) === evKey);
        if (ev) {
          cs.selectedEvKey = evKey;
          cs.inspectorOpen = false;
          const startMin = d.startMin != null && Number.isFinite(Number(d.startMin))
            ? Number(d.startMin)
            : parseMinSafe(ev.startTime || "14:00", 14 * 60);
          const endMin = d.endMin != null && Number.isFinite(Number(d.endMin))
            ? Number(d.endMin)
            : parseMinSafe(ev.endTime || "15:00", startMin + 60) + (ev.endNextDay ? 1440 : 0);
          openStudyCalAddDraft({
            editKey: evKey,
            type: ev.eventType === "task" ? "task" : "event",
            dayIso: d.iso || ev.dayIso || ui.studySelectedIso || "",
            dow: d.dow || ev.dow || "",
            startMin,
            endMin,
            title: ev.title || "",
            videoUrl: ev.videoUrl || "",
            location: ev.location || "",
            note: ev.note || "",
            weekly: Boolean(ev.weekly),
            color: ev.color || "blue"
          });
          saveStudentCal();
          return true;
        }
      }
      if (evKey.startsWith("bk:")) {
        const mktSt = getMkt();
        const bk = (Array.isArray(mktSt.bookings) ? mktSt.bookings : []).find((b) => b && ("bk:" + b.id) === evKey);
        if (bk) {
          cs.selectedEvKey = evKey;
          cs.inspectorOpen = false;
          const sp = bk.schedulePlan;
          const sHour = (sp && sp.hour) || bk.hour || "14:00";
          const startMin = d.startMin != null && Number.isFinite(Number(d.startMin))
            ? Number(d.startMin)
            : parseMinSafe(sHour, 14 * 60);
          const endMin = d.endMin != null && Number.isFinite(Number(d.endMin))
            ? Number(d.endMin)
            : (bk.endHour
                ? parseMinSafe(bk.endHour, startMin + 60) + (bk.endNextDay ? 1440 : 0)
                : startMin + Math.max(15, Number(bk.durationMin) || 60));
          const TDATA = getTDATA();
          const tutor = TDATA && TDATA.BY_ID && TDATA.BY_ID[bk.tutorId] ? TDATA.BY_ID[bk.tutorId] : null;
          const tutorName = (tutor && tutor.name) || bk.tutorName || "Занятие";
          openStudyCalAddDraft({
            editKey: evKey,
            type: "event",
            dayIso: d.iso || bk.dayIso || ui.studySelectedIso || "",
            dow: d.dow || bk.dow || "",
            startMin,
            endMin,
            title: tutorName,
            videoUrl: bk.telemostUrl || "",
            location: bk.format || "Онлайн",
            note: bk.note || "",
            weekly: Boolean(sp ? sp.weekly !== false : !bk.dayIso),
            color: bk.status === "accepted" ? "blue" : "amber"
          });
          saveStudentCal();
          return true;
        }
      }
      cs.selectedEvKey = evKey;
      cs.inspectorOpen = true;
      saveStudentCal();
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "study-gcal-inspector-close") {
      const cs = sCalState();
      cs.inspectorOpen = false;
      cs.selectedEvKey = "";
      saveStudentCal();
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "study-cal-jump-iso") {
      const targetIso = String(d.iso || "");
      const m = targetIso.match(/^(\d{4})-(\d{2})-(\d{2})$/);
      const TDATA = getTDATA();
      if (m && TDATA && typeof TDATA.buildWeekDays === "function") {
        const curWeekDays = TDATA.buildWeekDays(0, studyTodayIso(sCalState()));
        const curMon = curWeekDays[0] && curWeekDays[0].iso ? curWeekDays[0].iso.match(/^(\d{4})-(\d{2})-(\d{2})$/) : null;
        if (curMon) {
          const tMs = Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
          const cMs = Date.UTC(Number(curMon[1]), Number(curMon[2]) - 1, Number(curMon[3]));
          const diffDays = Math.round((tMs - cMs) / 86400000);
          ui.studyWeekOffset = Math.max(-12, Math.min(12, Math.floor(diffDays / 7)));
        }
        ui.studySelectedIso = targetIso;
        sCalState().selectedEvKey = "";
        saveStudentCal();
        if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      }
      return true;
    }
    if (act === "study-cal-open-add") {
      openStudyCalAddDraft({
        dayIso: d.iso || ui.studySelectedIso || "",
        dow: d.dow || "",
        colIdx: d.colIdx != null ? Number(d.colIdx) : -1,
        hour: d.hour || "14:00"
      });
      return true;
    }
    if (act === "study-cal-close-add") {
      closeStudyCalPopovers();
      return true;
    }
    if (act === "study-cal-add-type") {
      const sd = stuDraftState();
      if (sd.calAddDraft) {
        sd.calAddDraft.type = d.type === "task" ? "task" : "event";
        if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      }
      return true;
    }
    if (act === "study-cal-add-repeat") {
      const sd = stuDraftState();
      if (sd.calAddDraft) {
        sd.calAddDraft.weekly = !sd.calAddDraft.weekly;
        if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      }
      return true;
    }
    if (act === "study-cal-add-telemost") {
      const sd = stuDraftState();
      const cs = sCalState();
      if (sd.calAddDraft) {
        const savedTm = String((cs && cs.savedTelemostUrl) || "").trim();
        if (savedTm) {
          sd.calAddDraft.videoUrl = savedTm;
          if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
        }
      }
      return true;
    }
    if (act === "study-cal-add-loc-pick") {
      const sd = stuDraftState();
      if (sd.calAddDraft) {
        const val = String(d.val || "");
        sd.calAddDraft.location = sd.calAddDraft.location === val ? "" : val;
        if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      }
      return true;
    }
    if (act === "study-cal-add-color") {
      const sd = stuDraftState();
      if (sd.calAddDraft && ["blue", "amber", "green", "purple", "rose"].includes(String(d.color || ""))) {
        sd.calAddDraft.color = String(d.color);
        if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      }
      return true;
    }
    if (act === "study-cal-ev-toggle") {
      const cs = sCalState();
      const id = String(d.id || "");
      const ev = (cs.customEvents || []).find((x) => x && x.id === id);
      if (ev) {
        ev.done = !ev.done;
        saveStudentCal();
        if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      }
      return true;
    }
    if (act === "study-cal-ev-del") {
      const cs = sCalState();
      const sd = stuDraftState();
      const id = String(d.id || "");
      cs.customEvents = (cs.customEvents || []).filter((x) => !x || x.id !== id);
      if (cs.selectedEvKey === ("ev:" + id)) cs.selectedEvKey = "";
      if (sd.calAddDraft && sd.calAddDraft.editKey === ("ev:" + id)) {
        sd.calAddOpen = false;
        sd.calAddDraft = null;
        const tcClose = getTcCal();
        if (typeof tcClose.resetGcalPopPos === "function") tcClose.resetGcalPopPos();
      }
      saveStudentCal();
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    return false;
  }

  function handleSubmit(form) {
    const fname = form && form.dataset && form.dataset.f;
    if (fname === "study-cal-add") return submitStudyCalAdd(form);
    return false;
  }

  function handleInput(el) {
    if (!el || !el.dataset) return false;
    const ui = getUi();
    const act = el.dataset.a || el.id || "";
    const scKey = el.dataset.studyCal || "";
    if (scKey) {
      if (scKey === "timezone") {
        const cs = sCalState();
        cs.timezone = String(el.value || "UTC+3");
        saveStudentCal();
        if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
        return true;
      }
      const sd = stuDraftState();
      if (scKey === "calAddStart") {
        sd.calAddHour = String(el.value || "14:00");
        const sMin = snapQuarterSafe(parseMinSafe(sd.calAddHour, 14 * 60));
        const maxEnd = Math.min(2880, sMin + 24 * 60);
        const eMin = parseEndSafe(sd.calAddEndHour, sMin, Math.min(maxEnd, sMin + 60), false);
        if (eMin <= sMin) sd.calAddEndHour = fmtEndValSafe(Math.min(maxEnd, sMin + 60));
        else sd.calAddEndHour = fmtEndValSafe(Math.min(maxEnd, eMin));
        if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
        return true;
      }
      if (scKey === "calAddEnd") {
        const sMin = snapQuarterSafe(parseMinSafe(sd.calAddHour || "14:00", 14 * 60));
        const maxEnd = Math.min(2880, sMin + 24 * 60);
        const eMin = Math.min(maxEnd, Math.max(sMin + 15, parseEndSafe(el.value || "15:00", sMin, sMin + 60, false)));
        sd.calAddEndHour = fmtEndValSafe(eMin);
        if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
        return true;
      }
      if (sd.calAddDraft) {
        if (scKey === "calAddTitle") {
          sd.calAddDraft.title = String(el.value || "");
          if (typeof document !== "undefined" && typeof document.querySelectorAll === "function") {
            document.querySelectorAll("#tc-gcal-draft-ev .tc-gcal-ev-title, #tc-gcal-draft-ev-next .tc-gcal-ev-title").forEach((n) => {
              n.textContent = String(el.value || "").trim() || "(Без названия)";
            });
          }
        }
        else if (scKey === "calAddVideo") sd.calAddDraft.videoUrl = String(el.value || "");
        else if (scKey === "calAddLocation") sd.calAddDraft.location = String(el.value || "");
        else if (scKey === "calAddNote") {
          sd.calAddDraft.note = String(el.value || "").slice(0, 500);
          if (EGE.gcal && typeof EGE.gcal.autoResizeGcalNote === "function") EGE.gcal.autoResizeGcalNote(el);
        }
        return true;
      }
    }
    if (act === "mkt-bk-q") {
      ui.mktBkQuery = String(el.value || "");
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    if (act === "study-chats-q") {
      ui.studyChatsQuery = String(el.value || "");
      if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender();
      return true;
    }
    return false;
  }

  if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
    document.addEventListener("click", (e) => {
      const target = e && e.target;
      const el = target && typeof target.closest === "function" ? target.closest("[data-a]") : null;
      if (!el || el.disabled) return;
      const act = (el.dataset && el.dataset.a) || "";
      if (act === "home-bid-filter" || act === "study-day-pick" || act === "mkt-bk-filter" || act === "mkt-bk-cols" || act === "study-chats-cols" || act === "study-chats-filter") {
        if (handleAction(act, el) && typeof e.preventDefault === "function") e.preventDefault();
      }
    });
    document.addEventListener("input", (e) => {
      const el = e && e.target;
      const d = el && el.dataset;
      const act = (d && d.a) || (el && el.id) || "";
      if (act === "mkt-bk-q" || act === "study-chats-q" || (d && d.studyCal)) {
        handleInput(el);
      }
    });
    document.addEventListener("change", (e) => {
      const el = e && e.target;
      if (el && el.dataset && el.dataset.studyCal) {
        handleInput(el);
      }
    });
    document.addEventListener("submit", (e) => {
      const f = e && e.target && typeof e.target.closest === "function" ? e.target.closest("form[data-f]") : null;
      if (!f || !f.dataset || f.dataset.f !== "study-cal-add") return;
      if (typeof e.preventDefault === "function") e.preventDefault();
      handleSubmit(f);
    });
  }

  function reviewsModalHTML() {
    const ui = getUi();
    const TDATA = getTDATA();
    if (!ui.reviewsModal || !ui.reviewsModal.tutorId || !TDATA) return "";
    const tutor = TDATA.LIST.find((x) => x.id === ui.reviewsModal.tutorId);
    if (!tutor) return "";
    const st = getMkt();
    const reviews = typeof TDATA.getTutorReviews === "function" ? TDATA.getTutorReviews(tutor.id) : [];
    const totalShown = Math.max(1, reviews.length);
    const counts = { 5: 0, 4: 0, 3: 0, 2: 0, 1: 0 };
    reviews.forEach((r) => {
      const k = Math.max(1, Math.min(5, Math.round(Number(r.rating) || 5)));
      counts[k] = (counts[k] || 0) + 1;
    });
    const totalReviewsNum = Math.max(reviews.length, Number(tutor.reviews) || 0);
    const eligibleBk = (st.bookings || []).find((b) =>
      b && String(b.tutorId) === String(tutor.id)
      && (b.status === "accepted" || b.status === "completed")
      && !b.myReviewRating
      && !findMyBookingReview(TDATA, b)
    );
    const barsHTML = [5, 4, 3, 2, 1].map((star) => {
      const c = counts[star] || 0;
      const pct = Math.round((c / totalShown) * 100);
      return `<div class="rev-bar-row">
        <span class="small num muted">${star} ★</span>
        <span class="rev-bar-track"><span class="rev-bar-fill" style="width:${pct}%"></span></span>
        <span class="small num muted">${c}</span>
      </div>`;
    }).join("");

    const cardsHTML = reviews.length
      ? reviews.map((r) => `<article class="rev-card${r.mine ? " is-mine" : ""}">
          <div class="row between" style="gap:8px;align-items:center">
            <div class="row" style="gap:8px;align-items:center;min-width:0">
              <b>${esc(r.studentName || "Ученик")}</b>
              ${r.mine ? `<span class="chip accent">Ваш отзыв</span>` : ""}
            </div>
            <div class="row" style="gap:6px;align-items:center;flex:none">
              <span class="rev-stars-pill num">★ ${Number(r.rating || 5)}</span>
              <span class="small muted">${esc(r.createdAt || "")}</span>
            </div>
          </div>
          ${Array.isArray(r.tags) && r.tags.length ? `<div class="rev-card-tags">${r.tags.map((tg) => `<span class="chip">${esc(tg)}</span>`).join("")}</div>` : ""}
          ${r.comment ? `<p class="small ink2" style="margin:0;line-height:1.45">${esc(r.comment)}</p>` : ""}
        </article>`).join("")
      : `<div class="empty"><b>Отзывов пока нет</b><span>Станьте первым учеником, кто оценит урок с преподавателем.</span></div>`;

    return `<div class="modal-back is-sheet-back" role="dialog" aria-modal="true" aria-labelledby="reviews-modal-title">
      <div class="modal-card sheet-modal" data-sheet-kind="reviews">
        <div class="sheet-grabber-zone" data-sheet-drag="1" role="button" tabindex="0" data-a="reviews-close" aria-label="Свернуть окно отзывов">
          <span class="sheet-grabber"></span>
        </div>
        <div class="sheet-head is-booking-head">
          <div class="row between" style="gap:10px;width:100%;align-items:center">
            <b id="reviews-modal-title">Отзывы · ${esc(tutor.name)}</b>
            <button type="button" class="icon-btn" data-a="reviews-close" aria-label="Закрыть">${icon("x")}</button>
          </div>
        </div>
        <div class="sheet-body">
          <div class="tutor-name-line">
            ${tutorAvatarHTML(tutor)}
            <div class="tutor-person-meta">
              <div class="tutor-title-inline">
                <b class="tutor-person-name">${esc(tutor.name)}</b>
                ${tutor.verified !== false ? `<span class="verified-badge">${icon("check")}</span>` : ""}
              </div>
              <span class="small muted">${esc(tutor.subjectName)} · ${esc(tutor.city)} · ${esc(tutor.exp || "")}</span>
            </div>
          </div>
          <div class="rev-summary-head">
            <div class="rev-summary-left">
              <b class="rev-score num">${Number(tutor.rating || 5).toFixed(1)}</b>
              <span class="rev-score-stars" aria-hidden="true">★★★★★</span>
              <span class="small muted">${totalReviewsNum} ${plural(totalReviewsNum, "отзыв", "отзыва", "отзывов")}</span>
            </div>
            <div class="rev-bars">${barsHTML}</div>
          </div>
          ${ui.reviewsModal.loading ? `<div class="small muted">Загружаем актуальные отзывы…</div>` : ""}
          <div class="rev-list">${cardsHTML}</div>
        </div>
        <div class="sheet-foot is-centered" style="gap:8px;flex-wrap:wrap">
          ${eligibleBk
            ? `<button type="button" class="btn" data-a="review-open" data-id="${esc(eligibleBk.id)}">★ Оставить отзыв</button>`
            : `<button type="button" class="btn" data-a="book-open" data-id="${esc(tutor.id)}">Выбрать время · ${Number(tutor.price || 1200).toLocaleString("ru-RU")} ₽/ч</button>`}
        </div>
      </div>
    </div>`;
  }

  function reviewModalHTML() {
    const ui = getUi();
    const TDATA = getTDATA();
    if (!ui.reviewModal || !TDATA) return "";
    const rm = ui.reviewModal;
    const st = getMkt();
    const bk = (st.bookings || []).find((x) => x && String(x.id) === String(rm.bookingId || "")) || null;
    const tutorId = (bk && bk.tutorId) || rm.tutorId || "";
    const tutor = TDATA.LIST.find((x) => x.id === tutorId) || {
      id: tutorId,
      name: (bk && bk.tutorName) || "Преподаватель",
      subjectName: (bk && bk.subjectName) || "Занятие",
      verified: true
    };
    const rating = Math.max(1, Math.min(5, Math.round(Number(rm.rating) || 5)));
    const ratingLabels = {
      1: "1 ★ — Не подошло",
      2: "2 ★ — Были сложности",
      3: "3 ★ — Нормально",
      4: "4 ★ — Хороший урок",
      5: "5 ★ — Отлично!"
    };
    const pickedTags = Array.isArray(rm.tags) ? rm.tags : [];
    const tags = Array.isArray(TDATA.REVIEW_TAGS) ? TDATA.REVIEW_TAGS : [];

    return `<div class="modal-back is-sheet-back" role="dialog" aria-modal="true" aria-labelledby="review-modal-title">
      <div class="modal-card sheet-modal" data-sheet-kind="review">
        <div class="sheet-grabber-zone" data-sheet-drag="1" role="button" tabindex="0" data-a="review-close" aria-label="Свернуть форму оценки">
          <span class="sheet-grabber"></span>
        </div>
        <div class="sheet-head is-booking-head">
          <div class="row between" style="gap:10px;width:100%;align-items:center">
            <b id="review-modal-title">Оценить урок</b>
            <button type="button" class="icon-btn" data-a="review-close" aria-label="Закрыть">${icon("x")}</button>
          </div>
        </div>
        <div class="sheet-body">
          <div class="tutor-name-line">
            ${tutorAvatarHTML(tutor)}
            <div class="tutor-person-meta">
              <div class="tutor-title-inline">
                <b class="tutor-person-name">${esc(tutor.name)}</b>
                ${tutor.verified !== false ? `<span class="verified-badge">${icon("check")}</span>` : ""}
              </div>
              <span class="small muted">${esc(tutor.subjectName || "")}${bk ? ` · ${esc(bk.dayLabel || "")} в ${esc(bk.hour || "")}` : ""}</span>
            </div>
          </div>

          <div class="field">
            <label>Ваша оценка</label>
            <div class="rev-stars-pick" role="group" aria-label="Оценка от 1 до 5 звёзд">
              ${[1, 2, 3, 4, 5].map((s) => `<button type="button" class="rev-star-btn${s <= rating ? " on" : ""}" data-a="review-star" data-star="${s}" aria-pressed="${s <= rating ? "true" : "false"}" aria-label="${s} звёзд">★</button>`).join("")}
            </div>
            <span class="small muted" id="review-star-caption">${esc(ratingLabels[rating] || "")}</span>
          </div>

          <div class="field">
            <label>Что отметить</label>
            <div class="chip-rail">
              ${tags.map((tg) => `<button type="button" class="chip-btn${pickedTags.includes(tg) ? " on" : ""}" data-a="review-tag" data-tag="${esc(tg)}" aria-pressed="${pickedTags.includes(tg) ? "true" : "false"}">${esc(tg)}</button>`).join("")}
            </div>
          </div>

          <fieldset class="stu-notch-field is-textarea">
            <legend><label for="review-comment">Отзыв о преподавателе</label></legend>
            <textarea class="stu-notch-textarea" id="review-comment" rows="3" maxlength="600" placeholder="Расскажите, как прошёл урок, насколько понятна подача и помог ли разбор…">${esc(rm.comment || "")}</textarea>
          </fieldset>
          ${rm.error ? `<div class="auth-err" role="alert">${esc(rm.error)}</div>` : ""}
        </div>
        <div class="sheet-foot is-centered" style="gap:8px;flex-wrap:wrap">
          <button type="button" class="btn ghost" data-a="review-close">Отмена</button>
          <button type="button" class="btn" data-a="review-submit" ${rm.busy ? "disabled" : ""}>${rm.busy ? "Сохраняем…" : "Опубликовать отзыв"}</button>
        </div>
      </div>
    </div>`;
  }

  function disputeModalHTML() {
    const ui = getUi();
    const TDATA = getTDATA();
    if (!ui.disputeModal || !TDATA) return "";
    const dm = ui.disputeModal;
    const st = getMkt();
    const bk = (st.bookings || []).find((x) => x && String(x.id) === String(dm.bookingId || "")) || null;
    if (!bk) return "";
    const tutor = TDATA.LIST.find((x) => x.id === bk.tutorId) || {
      id: bk.tutorId,
      name: bk.tutorName || "Преподаватель",
      subjectName: bk.subjectName || "Занятие",
      firstLessonGuarantee: bk.firstLessonGuarantee !== false
    };
    const gInfo = resolveTutorGuarantee(tutor);
    const amountRub = Math.max(0, Number(bk.reserved || bk.offerPrice || 0));
    const reasons = Array.isArray(TDATA.DISPUTE_REASONS) ? TDATA.DISPUTE_REASONS : [];
    const pickedReason = String(dm.reason || (gInfo.enabled ? "first_lesson_guarantee" : "quality"));

    return `<div class="modal-back is-sheet-back" role="dialog" aria-modal="true" aria-labelledby="dispute-modal-title">
      <div class="modal-card sheet-modal" data-sheet-kind="dispute">
        <div class="sheet-grabber-zone" data-sheet-drag="1" role="button" tabindex="0" data-a="dispute-close" aria-label="Свернуть окно спора">
          <span class="sheet-grabber"></span>
        </div>
        <div class="sheet-head is-booking-head">
          <div class="row between" style="gap:10px;width:100%;align-items:center">
            <b id="dispute-modal-title">Открыть спор и вернуть оплату</b>
            <button type="button" class="icon-btn" data-a="dispute-close" aria-label="Закрыть">${icon("x")}</button>
          </div>
        </div>
        <div class="sheet-body">
          <div class="dsp-guar-banner ${gInfo.enabled ? "is-guar" : ""}">
            ${icon("shield")}
            <div class="stack" style="gap:2px;min-width:0">
              <b>${gInfo.enabled ? "Гарантия первого урока · защита эскроу" : "Защита оплаты на эскроу"} · ${amountRub.toLocaleString("ru-RU")} ₽</b>
              <span class="small">${gInfo.enabled
                ? "Средства заморожены платформой. Если первый урок не подошёл или не состоялся, вернём 100% на ваш баланс после проверки."
                : "Модератор разберёт обращение по уроку и при подтверждении вернёт оплату на баланс."}</span>
              <a href="/refunds" target="_blank" rel="noopener" class="small" style="width:fit-content">Полные правила возврата и эскроу →</a>
            </div>
          </div>

          <div class="field">
            <label>Причина обращения</label>
            <div class="dsp-reasons">
              ${reasons.map((r) => `<button type="button" class="dsp-reason-btn${pickedReason === r.id ? " on" : ""}" data-a="dispute-reason" data-reason="${esc(r.id)}" aria-pressed="${pickedReason === r.id ? "true" : "false"}">${esc(r.label)}</button>`).join("")}
            </div>
          </div>

          <fieldset class="stu-notch-field is-textarea">
            <legend><label for="dispute-comment">Подробности для модератора</label></legend>
            <textarea class="stu-notch-textarea" id="dispute-comment" rows="3" maxlength="600" placeholder="Опишите ситуацию: например, репетитор не подключился или методика не подошла (минимум 4 символа)…">${esc(dm.comment || "")}</textarea>
          </fieldset>
          ${dm.error ? `<div class="auth-err" role="alert">${esc(dm.error)}</div>` : ""}
        </div>
        <div class="sheet-foot is-centered" style="gap:8px;flex-wrap:wrap">
          <button type="button" class="btn ghost" data-a="dispute-close">Отмена</button>
          <button type="button" class="btn" data-a="dispute-submit" ${dm.busy ? "disabled" : ""}>${dm.busy ? "Отправляем…" : (amountRub > 0 ? `Вернуть ${amountRub.toLocaleString("ru-RU")} ₽ по спору` : "Отправить спор")}</button>
        </div>
      </div>
    </div>`;
  }

  EGE.views = EGE.views || {};
  EGE.views.marketplace = {
    configure,
    hasMinBalance,
    resolveTutorGuarantee,
    resolveTutorTrial,
    plainBidLabel,
    priceFilterLabel,
    resolveTutorWithContacts,
    tutorChannels,
    tutorChannelNote,
    suggestTwoDows,
    formatWeeklyBotPhrase,
    cardDiffTagsHTML,
    bookingModalHTML,
    reviewsModalHTML,
    reviewModalHTML,
    disputeModalHTML,
    activeFilterCount,
    filterAvailableTutors,
    filterSubjListHTML,
    filterModalHTML,
    plansSectionHTML,
    tutorCardHTML,
    bookingsStripHTML,
    studentHomeBidsHTML,
    computeStudyWeekBilling,
    studyBillingNoticeHTML,
    generateTelemostUrl,
    normalizeTelemostUrl,
    videoLinkLabel,
    ensureUnifiedTelemostUrl,
    saveTelemostForBooking,
    marketSectionHTML,
    viewMarket,
    viewStudy,
    updateBookingModalLive,
    publishStudentBid,
    sCalState,
    openStudyCalAddDraft,
    getStudyCalDraftTimes,
    setStudyCalDraftEnd,
    closeStudyCalPopovers,
    updateStudyCalEventSchedule,
    handleAction,
    handleSubmit,
    handleInput
  };
})();
