/* Локальный детерминированный движок ответов и поиска для teacher-agent (демо/фоллбэк). */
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
          const uList = TA.getLessonsForDay(d.iso, d.dow, weekOff) || [];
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



  TA.buildScheduleReply = buildScheduleReply;
  TA.ragStemRu = ragStemRu;
  TA.ragTokenize = ragTokenize;
  TA.extractQueryGroupLocal = extractQueryGroupLocal;
  TA.extractQueryTopicLocal = extractQueryTopicLocal;
  TA.groupMatchesCourseLocal = groupMatchesCourseLocal;
  TA.extractLocalRequirements = extractLocalRequirements;
  TA.rankOwnCoursesLocal = rankOwnCoursesLocal;
  TA.buildTaskProposalLocal = buildTaskProposalLocal;
  TA.ragCleanSnippet = ragCleanSnippet;
  TA.buildSearchReply = buildSearchReply;
  TA.buildTaskCreatedReply = buildTaskCreatedReply;
})();
