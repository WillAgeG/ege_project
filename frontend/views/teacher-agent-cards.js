/* Рендер интерактивных карточек, таблиц инспектора, предпросмотра документов и трассировки. */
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

  function renderDraftTabHTML() {
    const drafts = state.data.drafts || [];
    const cur = currentDraft();
    const presList = state.data.presentations || [];
    const latestPres = presList[0] || null;
    const prev = state.activePreview;
    const kindLabels = {
      homework: "Домашнее задание",
      practice: "Практическое занятие",
      review: "Отзыв на работу"
    };

    const presCard = latestPres
      ? `<div class="ta-card">
          <div class="ta-row-between">
            <b>Презентация PPTX: ${esc(latestPres.topic)} (${esc(latestPres.groupName)})</b>
            <span class="ta-pill is-accent">${esc(String((latestPres.slides || []).length || 5))} слайдов</span>
          </div>
          <div class="ta-btn-row">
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
      ? `<div class="ta-btn-row is-tight">${drafts.map((d) => `<button type="button" class="chip-btn${d.id === cur.id ? " on" : ""}" data-a="ta-select-draft" data-id="${esc(d.id)}">${esc(d.title.slice(0, 34))} · v${d.version}</button>`).join("")}</div>`
      : "";

    const previewBox = prev && prev.draftId === cur.id
      ? `<div class="ta-card is-preview" id="ta-preview-box">
          <div class="ta-row-between">
            <b>Предпросмотр публикации (версия v${prev.version})</b>
            <span class="ta-pill is-warn">Ожидает подтверждения</span>
          </div>
          <div class="small"><b>Курс:</b> ${esc(prev.courseTitle)} · <b>Группа:</b> ${esc(prev.groupName)} · <b>Срок:</b> ${esc(prev.deadline || "без срока")}</div>
          <div class="small ta-preview-body">${esc(prev.contentMd)}</div>
          <div class="ta-btn-row">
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

    const staleBox = (state.stalePreview && state.stalePreview.draftId === cur.id && cur.status !== "published")
      ? `<div class="ta-pub-stale-row">
          <button type="button" class="btn ghost sm" data-a="ta-draft-publish-stale" data-id="${esc(cur.id)}">Отправить прежнее подтверждение (v${esc(String(state.stalePreview.version))})</button>
        </div>`
      : "";

    const kindHuman = kindLabels[String(cur.kind || "").toLowerCase()] || cur.kind;

    return `${switcher}
      ${previewBox}
      ${staleBox}
      <div class="ta-card">
        <div class="ta-row-between">
          <b>${esc(kindHuman)} · v${cur.version}</b>
          <span class="ta-pill">${esc(cur.status === "published" ? "Опубликован" : (cur.status === "previewed" ? "Предпросмотр" : "Черновик"))}</span>
        </div>
        <div class="ta-form-grid">
          <label class="ta-field-wrap"><span class="ta-field-lbl">Заголовок</span><input class="ta-input" id="ta-draft-title" data-ta-input="draftTitle" value="${esc(state.draftEdits.title || "")}" placeholder="Заголовок"></label>
          <div class="ta-two-cols">
            <label class="ta-field-wrap"><span class="ta-field-lbl">Группа</span><input class="ta-input" id="ta-draft-group" data-ta-input="draftGroup" value="${esc(state.draftEdits.groupName || "")}" placeholder="Группа (ИС-21)"></label>
            <label class="ta-field-wrap"><span class="ta-field-lbl">Срок сдачи</span><input class="ta-input" id="ta-draft-deadline" data-ta-input="draftDeadline" value="${esc(state.draftEdits.deadline || "")}" placeholder="06.12.2026 18:00"></label>
          </div>
          <label class="ta-field-wrap"><span class="ta-field-lbl">Текст задания</span><textarea class="ta-textarea" id="ta-draft-content" data-ta-input="draftContent" rows="8">${esc(state.draftEdits.contentMd || "")}</textarea></label>
        </div>
        ${planHTML}
        <div class="ta-btn-row">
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
          <div class="ta-btn-row">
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
            <div class="ta-btn-row is-tight"><button type="submit" class="btn sm">Сохранить перенос</button><button type="button" class="btn ghost sm" data-a="ta-lesson-reschedule-open" data-id="">Закрыть</button></div>
          </form>`
        : "";
      const cancelBox = isCancel
        ? `<form class="ta-form-grid" data-f="ta-cancel-form" data-id="${esc(l.id)}">
            <fieldset class="stu-notch-field is-compact"><legend>Причина отмены</legend><input class="stu-notch-input" data-ta-input="cnNote" value="${esc(state.cancelForm.note)}" placeholder="Причина отмены"></fieldset>
            <div class="ta-btn-row is-tight"><button type="submit" class="btn danger sm">Подтвердить отмену</button><button type="button" class="btn ghost sm" data-a="ta-lesson-cancel-open" data-id="">Назад</button></div>
          </form>`
        : "";
      return `<div class="ta-card${l.status === "cancelled" ? " is-cancelled" : ""}">
        <div class="ta-row-between">
          <b class="ta-num">${esc(l.dateIso)} · ${esc(l.startTime)}–${esc(l.endTime)} · ${esc(l.groupName)}</b>
          ${lessonStatusLabel(l.status)}
        </div>
        <div class="small">${esc(l.courseTitle)} · ${esc(l.kind)} «${esc(l.topic)}» · ${esc(l.room)}</div>
        ${l.statusNote ? `<div class="small muted">Примечание: ${esc(l.statusNote)}</div>` : ""}
        <div class="ta-btn-row is-tight">
          <button type="button" class="btn soft sm" data-a="ta-open-lesson" data-id="${esc(l.id)}">Подготовить с ИИ</button>
          <button type="button" class="btn ghost sm" data-a="ta-lesson-reschedule-open" data-id="${esc(l.id)}">Перенести</button>
          ${l.status !== "cancelled" ? `<button type="button" class="btn ghost sm" data-a="ta-lesson-cancel-open" data-id="${esc(l.id)}">Отменить</button>` : ""}
        </div>
        ${reschedBox}${cancelBox}
      </div>`;
    }).join("");

    return `<div class="ta-row-between">
        <b class="small">Пары преподавателя (${lessons.length})</b>
        <div class="ta-btn-row is-tight">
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

    return `<div class="ta-btn-row is-tight">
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

  function pluralRu(n, one, few, many) {
    const nAbs = Math.abs(Number(n) || 0);
    const n100 = nAbs % 100;
    const n10 = nAbs % 10;
    if (n100 >= 11 && n100 <= 14) return many;
    if (n10 === 1) return one;
    if (n10 >= 2 && n10 <= 4) return few;
    return many;
  }

  const cardSvgs = {
    checkCircle: `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="8" cy="8" r="6.5"/><path d="M5.4 8.2 7.2 10l3.6-4"/></svg>`,
    alertCircle: `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="8" cy="8" r="6.5"/><path d="M8 4.8v3.6M8 10.9h.01"/></svg>`,
    bulb: `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 12.2h4M6.6 14h2.8M5.4 9.7C4.5 8.8 4 7.7 4 6.5a4 4 0 1 1 8 0c0 1.2-.5 2.3-1.4 3.2-.4.4-.6 1-.6 1.5H6c0-.5-.2-1.1-.6-1.5Z"/></svg>`,
    star: `<svg viewBox="0 0 16 16" width="12" height="12" fill="currentColor" aria-hidden="true"><path d="m8 1.5 1.9 3.9 4.3.6-3.1 3 .7 4.3L8 11.3l-3.8 2 .7-4.3-3.1-3 4.3-.6L8 1.5Z"/></svg>`,
    arrowRight: `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.5 8h9M8.8 4.5 12.5 8l-3.7 3.5"/></svg>`,
    calendar: `<svg viewBox="0 0 16 16" width="13.5" height="13.5" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="3" width="12" height="11" rx="2"/><path d="M5.5 1.8v2.4M10.5 1.8v2.4M2 6.5h12"/></svg>`,
    book: `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 3.5A1.5 1.5 0 0 1 4 2h3.5v11.5H4a1.5 1.5 0 0 0-1.5 1.5V3.5ZM13.5 3.5A1.5 1.5 0 0 0 12 2H8.5v11.5H12a1.5 1.5 0 0 1 1.5 1.5V3.5Z"/></svg>`,
    file: `<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 1.8H4.2A1.2 1.2 0 0 0 3 3v10a1.2 1.2 0 0 0 1.2 1.2h7.6A1.2 1.2 0 0 0 13 13V5.8L9 1.8Z"/><path d="M9 1.8v4h4"/></svg>`,
    globe: `<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="8" cy="8" r="6"/><path d="M2 8h12M8 2a9.2 9.2 0 0 1 0 12M8 2a9.2 9.2 0 0 0 0 12"/></svg>`,
    clipboardCheck: `<svg viewBox="0 0 16 16" width="12.5" height="12.5" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="2.8" width="10" height="11.4" rx="1.6"/><path d="M5.8 1.8h4.4v1.8H5.8zM5.6 8.8l1.6 1.6 3.2-3.4"/></svg>`
  };

  function renderCourseProposalCardHTML(proposal, msgIdx) {
    if (!proposal || typeof proposal !== "object") return "";
    const ui = ensureProposalUiState(proposal);
    if (!ui) return "";
    if (ui.dismissed) return "";
    if (ui.appliedResult) {
      const ar = ui.appliedResult;
      return `<div class="ta-prop-done">
        <div class="ta-prop-done-head">
          <span class="ta-prop-done-ico" aria-hidden="true">${cardSvgs.checkCircle}</span>
          <div class="ta-prop-done-text">${esc(ar.summary || "Изменения применены к курсу.")}</div>
        </div>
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

    const dcAll = proposal.draftContent || {};
    const tpAll = Array.isArray(dcAll.topicsPlan) ? dcAll.topicsPlan : [];
    const planTopicsList = tpAll.filter((t) => t && !t.isHomeworkDraft);
    const hasAdaptivePlan = tpAll.length > 0;
    const hasHwDraft = Boolean(dcAll.hasHomeworkDraftTopic || tpAll.some((t) => t && t.isHomeworkDraft));
    const rawSumMin = planTopicsList.reduce((acc, t) => acc + Math.max(0, Number(t.minutes || 0)), 0);
    const bundleTotalMin = Number(dcAll.totalPlanMinutes != null ? dcAll.totalPlanMinutes : rawSumMin) || 0;
    const bundlePlanCnt = Number(dcAll.planTopicsCount != null ? dcAll.planTopicsCount : planTopicsList.length) || 0;

    let bodyHTML = "";
    if (ui.action === "create_new_course") {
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
        ${hasAdaptivePlan ? "" : `<fieldset class="stu-notch-field is-compact">
          <legend>Тема и практическое задание</legend>
          <input type="text" class="stu-notch-input" data-ta-input="propTopicTitle" data-msg-idx="${msgIdx}" value="${esc(ui.topicTitle || "")}" placeholder="SQL JOIN на практике">
        </fieldset>`}
      </div>`;
    } else if (!hasOwn) {
      bodyHTML = `<div class="small muted">У вас пока нет собственных курсов для дополнения. Выберите «Создать новый курс» выше.</div>`;
    } else {
      const planBtnMeta = bundleTotalMin > 0
        ? `${bundleTotalMin} мин`
        : `${bundlePlanCnt} ${pluralRu(bundlePlanCnt, "тема", "темы", "тем")}`;
      const newTopicBtnLabel = hasAdaptivePlan
        ? `Добавить план (${planBtnMeta}${hasHwDraft ? " + ДЗ" : ""})`
        : "Добавить новую тему";

      const modeButtons = [
        `<button type="button" class="chip-btn${ui.placementMode === "new_topic" ? " on" : ""}" data-a="ta-prop-mode" data-msg-idx="${msgIdx}" data-mode="new_topic">${esc(newTopicBtnLabel)}</button>`,
        `<button type="button" class="chip-btn${ui.placementMode === "extend_topic" ? " on" : ""}" data-a="ta-prop-mode" data-msg-idx="${msgIdx}" data-mode="extend_topic"${!topics.length ? " disabled" : ""}>Расширить существующую тему</button>`
      ];
      if (allowMaterials) {
        modeButtons.push(
          `<button type="button" class="chip-btn${ui.placementMode === "materials_only" ? " on" : ""}" data-a="ta-prop-mode" data-msg-idx="${msgIdx}" data-mode="materials_only">Только в «Материалы»</button>`
        );
      }

      let targetDetailHTML = "";
      if (ui.placementMode === "new_topic") {
        targetDetailHTML = hasAdaptivePlan
          ? ""
          : `<fieldset class="stu-notch-field is-compact">
              <legend>Название новой темы в модуле «${esc((selMod && selMod.title) || "Модуль 1")}»</legend>
              <input type="text" class="stu-notch-input" data-ta-input="propTopicTitle" data-msg-idx="${msgIdx}" value="${esc(ui.topicTitle || "")}" placeholder="Новая тема">
            </fieldset>`;
      } else if (ui.placementMode === "extend_topic") {
        targetDetailHTML = `<div class="ta-prop-block">
          <div class="ta-prop-label">Какую тему расширить:</div>
          ${topics.length
            ? `<div class="ta-prop-chips">${topics.map((t) => `<button type="button" class="chip-btn${t.id === ui.topicId ? " on" : ""}" data-a="ta-prop-topic" data-msg-idx="${msgIdx}" data-topic-id="${esc(t.id)}"><span>${esc(t.number)}. ${esc(t.title)}</span>${t.id === (selCourse && selCourse.recommendedTopicId) ? `<span class="ta-star-ico" title="Рекомендуемая тема" aria-hidden="true">${cardSvgs.star}</span>` : ""}</button>`).join("")}</div>`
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
          <div class="ta-prop-chips">${mods.map((m) => `<button type="button" class="chip-btn${m.id === (selMod && selMod.id) ? " on" : ""}" data-a="ta-prop-module" data-msg-idx="${msgIdx}" data-module-id="${esc(m.id)}"><span>Модуль ${esc(String(m.number))} · ${esc(m.title)}</span>${m.id === (selCourse && selCourse.recommendedModuleId) ? `<span class="ta-star-ico" title="Рекомендуемый модуль" aria-hidden="true">${cardSvgs.star}</span>` : ""}</button>`).join("")}</div>
        </div>` : ""}
        <div class="ta-prop-block">
          <div class="ta-prop-label">Что именно сделать:</div>
          <div class="ta-prop-chips">${modeButtons.join("")}</div>
        </div>
        ${targetDetailHTML}`;
    }

    const hasMultiBundle = hasAdaptivePlan && (ui.action === "create_new_course" || ui.placementMode === "new_topic");
    let stageNum = 0;
    const planPreviewHTML = hasMultiBundle
      ? `<div class="ta-prop-plan-preview">
          <div class="ta-prop-plan-head">
            <span class="ta-scope-pill is-own ta-num">План занятия${bundleTotalMin > 0 ? ` · ${esc(String(bundleTotalMin))} мин` : ""} (${esc(String(bundlePlanCnt))} ${pluralRu(bundlePlanCnt, "тема", "темы", "тем")})</span>
            ${hasHwDraft ? `<span class="ta-scope-pill">+ 1 черновик ДЗ с критериями</span>` : ""}
          </div>
          <div class="ta-prop-plan-list">
            ${tpAll.map((t) => {
              const isHw = !!t.isHomeworkDraft;
              if (!isHw) stageNum += 1;
              const mins = Math.max(0, Number(t.minutes || 0));
              const stepsCnt = Array.isArray(t.steps) ? t.steps.length : Number(t.stepsCount || 0);
              const metaParts = [];
              if (mins > 0) metaParts.push(`${mins} мин`);
              if (stepsCnt > 1) metaParts.push(`${stepsCnt} ${pluralRu(stepsCnt, "шаг", "шага", "шагов")}`);
              const rightLabel = isHw
                ? (t.hidden === false ? "ДЗ" : "Черновик ДЗ · скрыто")
                : (metaParts.length ? metaParts.join(" · ") : "Этап");
              const idxBadge = isHw
                ? `<span class="ta-prop-plan-idx is-hw" aria-hidden="true">${cardSvgs.clipboardCheck}</span>`
                : `<span class="ta-prop-plan-idx ta-num">${stageNum}</span>`;
              return `<div class="ta-prop-plan-row${isHw ? " is-hw" : ""}">
                <div class="ta-prop-plan-row-top">
                  <span class="ta-prop-plan-title-wrap">${idxBadge}<span class="ta-prop-plan-title">${esc(t.title || "")}</span></span>
                  <span class="ta-prop-plan-min ta-num">${esc(rightLabel)}</span>
                </div>
                ${!isHw && t.summary ? `<div class="ta-prop-plan-rubric">${esc(t.summary)}</div>` : ""}
                ${isHw && (t.rubricText || t.deliverableFormat) ? `<div class="ta-prop-plan-rubric">${t.rubricText ? `<b>Критерии:</b> ${esc(t.rubricText)}` : ""}${t.deliverableFormat ? `${t.rubricText ? " · " : ""}<b>Формат:</b> ${esc(t.deliverableFormat)}` : ""}</div>` : ""}
              </div>`;
            }).join("")}
          </div>
        </div>`
      : "";

    const createMeta = bundleTotalMin > 0
      ? `${bundleTotalMin} мин`
      : `${bundlePlanCnt} ${pluralRu(bundlePlanCnt, "тема", "темы", "тем")}`;
    const applyLabel = ui.applying
      ? "Применяю…"
      : (ui.action === "create_new_course"
        ? (hasMultiBundle ? `Создать курс (${createMeta}${hasHwDraft ? " + ДЗ" : ""})` : "Создать курс с практикой")
        : (ui.placementMode === "materials_only"
          ? "Добавить в материалы"
          : (hasMultiBundle ? `Добавить ${tpAll.length} ${pluralRu(tpAll.length, "тему", "темы", "тем")} в курс` : "Применить к курсу")));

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
        ${selCourse && selCourse.recommendationReason && ui.action === "supplement_existing" ? `<div class="ta-prop-why"><span class="ta-prop-why-ico" aria-hidden="true">${cardSvgs.bulb}</span><span>${esc(selCourse.recommendationReason)}</span></div>` : ""}
        ${actionTabsHTML}
        ${bodyHTML}
        ${planPreviewHTML}
        ${ui.error ? `<div class="ta-prop-err"><span class="ta-prop-err-ico" aria-hidden="true">${cardSvgs.alertCircle}</span><span>${esc(ui.error)}</span></div>` : ""}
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
        deadline: String((pp.memoryTarget && pp.memoryTarget.deadline) || pp.deadline || ""),
        contentMd: String((pp.memoryTarget && pp.memoryTarget.contentMd) || ""),
        previewKey: String(pp.previewKey || ""),
        previewToken: String(pp.previewToken || ""),
        version: Number(pp.version || 1),
        editing: false,
        cancelled: pp.previewStatus === "cancelled",
        stalePreview: null,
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

  function renderReviewCardHTML(rc) {
    if (!rc || typeof rc !== "object") return "";
    const criteria = Array.isArray(rc.criteriaBreakdown) ? rc.criteriaBreakdown : [];
    const sources = Array.isArray(rc.sources) ? rc.sources : [];
    const srcText = sources.map((s) => `${s.docTitle || "Материалы курса"}${s.section ? ` — раздел «${s.section}»` : ""}`).filter(Boolean).join("; ");
    const sug = Number(rc.suggestedScore || 0);
    const maxS = Number(rc.maxScore || 0);
    const pct = maxS > 0 ? Math.max(0, Math.min(100, Math.round((sug / maxS) * 100))) : 0;
    const scoreTone = pct >= 80 ? "is-ok" : (pct >= 40 ? "is-warn" : "is-bad");
    return `<section class="ta-review-card" data-card-kind="review_submission">
      <div class="ta-review-head">
        <div class="ta-review-title-wrap">
          <b>${esc(rc.title || "Черновик отзыва")}</b>
          ${rc.groupName ? `<span class="small muted">Группа: ${esc(rc.groupName)}</span>` : ""}
        </div>
        <div class="ta-review-badges">
          <span class="ta-pill is-warn">${esc(rc.status === "published" ? "Опубликован" : "Черновик · не опубликовано")}</span>
          <span class="ta-pill ${scoreTone} ta-num">${esc(String(sug))} / ${esc(String(maxS))} б.</span>
        </div>
      </div>
      ${maxS > 0 ? `<div class="ta-review-meter" aria-hidden="true"><span class="ta-review-meter-fill ${scoreTone}" style="width:${pct}%"></span></div>` : ""}
      ${criteria.length ? `<ul class="ta-review-criteria">${criteria.map((c) => {
        const cPts = Number(c.suggestedPoints || 0);
        const cMax = Number(c.maxPoints || 0);
        const cState = (cMax > 0 && cPts >= cMax) ? "is-full" : ((cMax > 0 && cPts <= 0) ? "is-miss" : "is-partial");
        const cPillCls = cState === "is-full" ? "is-ok" : (cState === "is-miss" ? "is-bad" : "is-warn");
        const cIco = cState === "is-full" ? cardSvgs.checkCircle : cardSvgs.alertCircle;
        return `<li class="ta-review-crit ${cState}">
          <div class="ta-review-crit-row">
            <span class="ta-review-crit-name"><span class="ta-review-crit-ico" aria-hidden="true">${cIco}</span><b>${esc(c.criterion || "Критерий")}</b></span>
            <span class="ta-pill ${cPillCls} ta-num">${esc(String(cPts))}/${esc(String(cMax))}</span>
          </div>
          ${c.evidence ? `<div class="ta-review-evidence">${esc(c.evidence)}</div>` : ""}
          ${c.advice ? `<div class="ta-review-advice"><span class="ta-review-advice-ico" aria-hidden="true">${cardSvgs.bulb}</span><span><b>Совет:</b> ${esc(c.advice)}</span></div>` : ""}
        </li>`;
      }).join("")}</ul>` : ""}
      ${srcText ? `<div class="ta-review-src"><span class="ta-review-src-ico" aria-hidden="true">${cardSvgs.file}</span><span>Критерии: ${esc(srcText)}</span></div>` : ""}
    </section>`;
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
    if (ui.dismissed) return "";
    if (ui.publishedResult) {
      const pr = ui.publishedResult;
      const pubIdBadge = pr.publicationId ? `<span class="ta-scope-pill is-own ta-num">ID: ${esc(pr.publicationId)}</span>` : "";
      const linkHtml = pr.courseUrl ? `<span class="ta-pub-link-pill">${esc(pr.courseUrl)}</span>` : "";
      const idempBadge = (pr.alreadyPublished || pr.duplicate)
        ? `<span class="ta-pill is-ok">Без дубля · 1 запись</span>`
        : "";
      return `<div class="ta-prop-done">
        <div class="ta-prop-done-head">
          <span class="ta-prop-done-ico" aria-hidden="true">${cardSvgs.checkCircle}</span>
          <div class="ta-prop-done-text">${esc(pr.summary || "Задание открыто для участников курса.")}</div>
        </div>
        ${(pubIdBadge || linkHtml || idempBadge) ? `<div class="ta-pub-done-meta">${pubIdBadge}${idempBadge}${linkHtml}</div>` : ""}
        <div class="ta-msg-actions">
          <button type="button" class="btn sm" data-a="ta-rag-open-course" data-course-id="${esc(pr.courseId || "")}" data-topic-id="${esc(pr.topicId || "")}" data-tab="program">Открыть в «Курсах»</button>
          ${ui.previewKey ? `<button type="button" class="btn ghost sm" data-a="ta-pub-apply-repeat" data-msg-idx="${msgIdx}"${ui.applying ? " disabled" : ""}>Подтвердить повторно</button>` : ""}
        </div>
      </div>`;
    }

    const grp = String(pp.groupName || "").trim();
    const grpSfx = grp ? ` для ${grp}` : "";

    if (ui.viewMode === "memory" && pp.memoryTarget) {
      const mt = pp.memoryTarget;
      const statusPill = ui.cancelled
        ? `<span class="ta-pill is-warn">Предпросмотр отменён · записей: 0</span>`
        : (mt.effectiveHidden
          ? `<span class="ta-pub-hidden-pill">${uiIcon("eyeOff")}<span>${mt.moduleHidden ? "Модуль скрыт" : "Тема скрыта"}</span></span>`
          : `<span class="ta-scope-pill is-own">${mt.alreadyVisible ? "Уже открыто" : "Доступно"}</span>`);
      const verPill = ui.previewKey ? `<span class="ta-pill ta-num">v${esc(String(ui.version || 1))}</span>` : "";
      const actionLbl = ui.applying
        ? "Публикую…"
        : (mt.effectiveHidden ? `Раскрыть и опубликовать${grpSfx}` : `Опубликовать${grpSfx}`);
      return `<section class="ta-proposal-card${ui.cancelled ? " is-cancelled" : ""}" data-prop-kind="publish_assignment">
        <div class="ta-prop-head">
          <div class="ta-prop-title-wrap">
            <b>${esc(pp.title || "Публикация задания")}</b>
            ${pp.subtitle ? `<span class="ta-prop-sub">${esc(pp.subtitle)}</span>` : ""}
          </div>
          <span class="ta-scope-pill is-own">Память чата</span>
        </div>
        ${ui.cancelled ? `<div class="ta-pub-cancel-banner">
          <span class="ta-pub-cancel-ico" aria-hidden="true">${cardSvgs.alertCircle}</span>
          <span>Предпросмотр отменён — опубликованных записей: <b>0</b>. Измените текст ниже, чтобы подготовить актуальную версию.</span>
        </div>` : ""}
        <div class="ta-pub-mem-box">
          <div class="ta-pub-mem-row">
            <b>${esc(mt.topicTitle || mt.stepTitle || "Задание")}</b>
            <span class="ta-row-wrap">${verPill}${statusPill}</span>
          </div>
          <div class="ta-pub-kv-grid">
            <div class="ta-pub-kv"><span class="ta-pub-k">Курс</span><span class="ta-pub-v">${esc(mt.courseTitle || "—")}</span></div>
            <div class="ta-pub-kv"><span class="ta-pub-k">Модуль</span><span class="ta-pub-v ta-num">Модуль ${esc(String(mt.moduleNumber || 1))}: ${esc(mt.moduleTitle || "—")}</span></div>
            ${grp ? `<div class="ta-pub-kv"><span class="ta-pub-k">Группа</span><span class="ta-pub-v">${esc(grp)}</span></div>` : ""}
            ${mt.deliverableFormat ? `<div class="ta-pub-kv"><span class="ta-pub-k">Формат</span><span class="ta-pub-v">${esc(mt.deliverableFormat)}</span></div>` : ""}
          </div>
          ${mt.rubricText ? `<div class="ta-pub-rubric-line"><b>Критерии:</b> ${esc(mt.rubricText)}</div>` : ""}
          <label class="ta-pub-dl-row"><span class="ta-pub-k">Срок сдачи</span><input type="text" class="ta-input sm ta-num" data-ta-input="pubDeadline" data-msg-idx="${msgIdx}" value="${esc(ui.deadline || "")}" placeholder="Например: 06.12.2026 18:00"></label>
          ${ui.editing
            ? `<div class="ta-pub-edit-box">
                <textarea class="ta-textarea ta-pub-edit-ta" data-ta-input="pubContentMd" data-msg-idx="${msgIdx}" rows="4" placeholder="Текст задания">${esc(ui.contentMd || "")}</textarea>
                <div class="ta-row-wrap">
                  <button type="button" class="btn sm" data-a="ta-pub-revise" data-msg-idx="${msgIdx}"${ui.applying ? " disabled" : ""}>Сохранить новую версию</button>
                  <button type="button" class="btn ghost sm" data-a="ta-pub-edit-toggle" data-msg-idx="${msgIdx}">Скрыть редактор</button>
                </div>
              </div>`
            : `<div class="ta-pub-text-preview">
                ${ui.contentMd ? `<div class="small ta-preview-body">${esc(ui.contentMd)}</div>` : ""}
                <div><button type="button" class="btn ghost sm" data-a="ta-pub-edit-toggle" data-msg-idx="${msgIdx}">${ui.cancelled ? "Изменить текст и обновить предпросмотр" : "Изменить текст"}</button></div>
              </div>`}
        </div>
        ${ui.stalePreview ? `<div class="ta-pub-stale-row">
          <span class="ta-pub-stale-note">Проверка устаревшего токена:</span>
          <button type="button" class="btn ghost sm ta-num" data-a="ta-pub-apply-stale" data-msg-idx="${msgIdx}"${ui.applying ? " disabled" : ""}>Отправить прежнее подтверждение (v${esc(String(ui.stalePreview.version))})</button>
        </div>` : ""}
        ${ui.error ? `<div class="ta-prop-err"><span class="ta-prop-err-ico" aria-hidden="true">${cardSvgs.alertCircle}</span><span>${esc(ui.error)}</span></div>` : ""}
        <div class="ta-pub-foot-split">
          <div class="ta-row-wrap">
            <button type="button" class="btn ghost sm" data-a="ta-pub-switch-select" data-msg-idx="${msgIdx}">Выбрать другой курс или скрытую тему</button>
            ${(!ui.cancelled && ui.previewKey) ? `<button type="button" class="btn ghost sm" data-a="ta-pub-cancel" data-msg-idx="${msgIdx}"${ui.applying ? " disabled" : ""}>Отменить</button>` : ""}
          </div>
          ${!ui.cancelled ? `<button type="button" class="btn primary sm" data-a="ta-pub-apply" data-msg-idx="${msgIdx}"${ui.applying ? " disabled" : ""}>${esc(actionLbl)}</button>` : ""}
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


  function _withScopeUrl(rawUrl) {
    const u = String(rawUrl || "").trim();
    if (!u) return "";
    return u.includes("?") ? u : `${u}${scopeQuery()}`;
  }

  function _extractDocPreviewMeta(kind, obj, rawDownloadUrl) {
    const rec = obj && typeof obj === "object" ? obj : {};
    const dl = String(rawDownloadUrl || rec.downloadUrl || "");
    let itemId = "";
    if (kind === "presentation") {
      itemId = String(rec.presentationId || rec.id || "").trim();
      if (!itemId) {
        const m = dl.match(/\/presentations\/([^/?]+)/);
        if (m) itemId = decodeURIComponent(m[1]);
      }
      if (!itemId) return null;
      return {
        kind,
        itemId,
        key: `presentation:${itemId}`,
        manifestUrl: `/api/teacher-agent/presentations/${encodeURIComponent(itemId)}/preview`
      };
    }
    if (kind === "pdf") {
      itemId = String(rec.id || rec.pdfId || "").trim();
      if (!itemId) {
        const m = dl.match(/\/pdfs\/([^/?]+)/);
        if (m) itemId = decodeURIComponent(m[1]);
      }
      if (!itemId) return null;
      return {
        kind,
        itemId,
        key: `pdf:${itemId}`,
        manifestUrl: `/api/teacher-agent/pdfs/${encodeURIComponent(itemId)}/preview`
      };
    }
    itemId = String(rec.id || rec.fileId || "").trim();
    if (!itemId) {
      const m = dl.match(/\/files\/([^/?]+)/);
      if (m) itemId = decodeURIComponent(m[1]);
    }
    if (!itemId) return null;
    return {
      kind: "file",
      itemId,
      key: `file:${itemId}`,
      manifestUrl: `/api/teacher-agent/generated-files/${encodeURIComponent(itemId)}/preview`
    };
  }

  function ensureDocPreviewLoaded(key, manifestUrl, forceReload) {
    if (!key || !manifestUrl || typeof fetch !== "function") return;
    if (!state.docPreviews || typeof state.docPreviews !== "object") state.docPreviews = {};
    const cur = state.docPreviews[key];
    if (!forceReload && cur && (cur.status === "loading" || cur.status === "ready" || cur.status === "error")) {
      return;
    }
    const prevPage = (cur && Number(cur.page)) || 1;
    const prevCollapsed = Boolean(cur && cur.collapsed);
    state.docPreviews[key] = {
      status: "loading",
      manifestUrl,
      pages: [],
      totalPages: 0,
      page: prevPage,
      collapsed: prevCollapsed,
      error: "",
      backend: ""
    };
    apiCall(manifestUrl, { method: "GET" })
      .then((res) => {
        const latest = state.docPreviews && state.docPreviews[key];
        const pages = (res && Array.isArray(res.pages)) ? res.pages : [];
        const total = Number((res && (res.pageCount || res.totalPages)) || pages.length) || 0;
        const keepPage = Math.max(1, Math.min(Math.max(1, pages.length), Number((latest && latest.page) || prevPage) || 1));
        state.docPreviews[key] = {
          status: pages.length ? "ready" : "error",
          manifestUrl,
          pages,
          totalPages: total,
          page: keepPage,
          collapsed: latest ? Boolean(latest.collapsed) : prevCollapsed,
          error: pages.length ? "" : "Страницы документа не найдены.",
          backend: String((res && res.backend) || "")
        };
        renderApp();
      })
      .catch((err) => {
        const latest = state.docPreviews && state.docPreviews[key];
        state.docPreviews[key] = {
          status: "error",
          manifestUrl,
          pages: [],
          totalPages: 0,
          page: (latest && latest.page) || prevPage,
          collapsed: latest ? Boolean(latest.collapsed) : prevCollapsed,
          error: String((err && err.message) || "Не удалось отрендерить предпросмотр."),
          backend: ""
        };
        renderApp();
      });
  }

  const DOC_ZOOM_MIN = 0.5;
  const DOC_ZOOM_MAX = 2.5;
  const DOC_ZOOM_STEP = 0.25;

  function stepDocPreviewPage(key, delta) {
    if (!key || !state.docPreviews || !state.docPreviews[key]) return false;
    const entry = state.docPreviews[key];
    const pages = Array.isArray(entry.pages) ? entry.pages : [];
    if (!pages.length) return false;
    const cur = Number(entry.page) || 1;
    const next = Math.max(1, Math.min(pages.length, cur + delta));
    if (next === cur) return false;
    entry.page = next;
    return true;
  }

  function isDocPagePortrait(meta, unitLabel) {
    const w = Number(meta && meta.width);
    const h = Number(meta && meta.height);
    if (w > 0 && h > 0) return h > w;
    return unitLabel !== "slide";
  }

  function getActiveDocLightboxMeta() {
    const lb = state.docLightbox;
    if (!lb || !lb.key) return null;
    const entry = state.docPreviews && state.docPreviews[lb.key];
    const pages = (entry && Array.isArray(entry.pages)) ? entry.pages : [];
    if (!pages.length) return null;
    const activePage = Math.max(1, Math.min(pages.length, Number(entry.page) || 1));
    const activeMeta = pages[activePage - 1];
    if (!activeMeta) return null;
    return {
      lb,
      entry,
      pages,
      activePage,
      activeMeta,
      isPortrait: isDocPagePortrait(activeMeta, lb.unitLabel)
    };
  }

  function stepDocLightboxZoom(delta) {
    const lb = state.docLightbox;
    if (!lb) return false;
    if (lb.zoomMode === "fit") {
      const info = getActiveDocLightboxMeta();
      const isPortrait = info ? info.isPortrait : lb.unitLabel !== "slide";
      lb.zoomMode = "zoom";
      lb.zoom = delta > 0 ? (isPortrait ? 1 : 1.25) : 0.75;
      return true;
    }
    const cur = Number(lb.zoom) || 1;
    const next = Math.round(Math.max(DOC_ZOOM_MIN, Math.min(DOC_ZOOM_MAX, cur + delta)) * 100) / 100;
    if (next === cur) return false;
    lb.zoom = next;
    return true;
  }

  function setDocLightboxZoomMode(mode) {
    const lb = state.docLightbox;
    if (!lb) return false;
    if (mode === "fit") {
      lb.zoomMode = "fit";
      lb.zoom = 1;
      return true;
    }
    if (mode === "reset") {
      lb.zoomMode = "zoom";
      lb.zoom = 1;
      return true;
    }
    if (mode === "toggle-fit") {
      if (lb.zoomMode === "fit") {
        lb.zoomMode = "zoom";
        lb.zoom = 1;
      } else {
        lb.zoomMode = "fit";
        lb.zoom = 1;
      }
      return true;
    }
    if (mode === "toggle-click") {
      const info = getActiveDocLightboxMeta();
      const isPortrait = info ? info.isPortrait : lb.unitLabel !== "slide";
      if (lb.zoomMode === "fit" || (Number(lb.zoom) || 1) < 1.35) {
        lb.zoomMode = "zoom";
        lb.zoom = 1.5;
      } else {
        lb.zoomMode = isPortrait ? "zoom" : "fit";
        lb.zoom = 1;
      }
      return true;
    }
    return false;
  }

  function handleDocLightboxKey(e) {
    if (!state.docLightbox || !e || e.defaultPrevented) return false;
    if (e.key === "Escape") {
      if (typeof e.preventDefault === "function") e.preventDefault();
      state.docLightbox = null;
      renderApp();
      return true;
    }
    const tgt = e.target;
    const tag = String((tgt && tgt.tagName) || "").toUpperCase();
    if (tag === "INPUT" || tag === "TEXTAREA" || (tgt && tgt.isContentEditable)) return false;
    if (e.key === "ArrowLeft") {
      if (typeof e.preventDefault === "function") e.preventDefault();
      if (stepDocPreviewPage(state.docLightbox.key, -1)) renderApp();
      return true;
    }
    if (e.key === "ArrowRight") {
      if (typeof e.preventDefault === "function") e.preventDefault();
      if (stepDocPreviewPage(state.docLightbox.key, 1)) renderApp();
      return true;
    }
    if (e.key === "+" || e.key === "=") {
      if (typeof e.preventDefault === "function") e.preventDefault();
      if (stepDocLightboxZoom(DOC_ZOOM_STEP)) renderApp();
      return true;
    }
    if (e.key === "-" || e.key === "_") {
      if (typeof e.preventDefault === "function") e.preventDefault();
      if (stepDocLightboxZoom(-DOC_ZOOM_STEP)) renderApp();
      return true;
    }
    if (e.key === "0") {
      if (typeof e.preventDefault === "function") e.preventDefault();
      if (setDocLightboxZoomMode("reset")) renderApp();
      return true;
    }
    return false;
  }

  function renderDocPreviewStageHTML(opts) {
    const o = opts || {};
    const key = String(o.key || "");
    const manifestUrl = String(o.manifestUrl || "");
    if (!key || !manifestUrl) return "";
    ensureDocPreviewLoaded(key, manifestUrl, false);
    const entry = (state.docPreviews && state.docPreviews[key]) || { status: "idle", page: 1, collapsed: false, pages: [] };
    const isCollapsed = Boolean(entry.collapsed);
    const unitLabel = o.unitLabel === "slide" ? "slide" : "page";
    const unitWord = unitLabel === "slide" ? "Слайд" : "Стр.";
    const badgeWord = unitLabel === "slide" ? "Предпросмотр слайдов" : "Предпросмотр страниц";
    const pages = Array.isArray(entry.pages) ? entry.pages : [];
    const totalHint = Number(o.totalHint) || 0;
    const totalKnown = pages.length || totalHint;
    const activePage = Math.max(1, Math.min(Math.max(1, pages.length || totalKnown || 1), Number(entry.page) || 1));
    const activeMeta = pages[activePage - 1] || null;
    const isPortrait = isDocPagePortrait(activeMeta, unitLabel);
    const orientCls = isPortrait ? "is-page" : "is-slide";
    const title = String(o.title || o.filename || "Документ");
    const dlUrl = String(o.downloadUrl || "");
    const fname = String(o.filename || "");

    const counterText = entry.status === "ready" && pages.length
      ? `${unitWord} ${activePage} / ${pages.length}`
      : (entry.status === "error"
        ? "Ошибка рендера"
        : (totalKnown ? `Рендер (${totalKnown})…` : "Рендер…"));

    const prevChevSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="15 18 9 12 15 6"/></svg>`;
    const nextChevSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 18 15 12 9 6"/></svg>`;
    const zoomInSvg = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/><line x1="11" y1="8" x2="11" y2="14"/><line x1="8" y1="11" x2="14" y2="11"/></svg>`;

    const navDisabled = entry.status !== "ready" || pages.length <= 1;
    const prevDisabled = navDisabled || activePage <= 1;
    const nextDisabled = navDisabled || activePage >= pages.length;

    let bodyHTML = "";
    if (!isCollapsed) {
      if (entry.status === "error") {
        bodyHTML = `<div class="ta-doc-stage-error">
          <span>${esc(entry.error || "Не удалось подготовить предпросмотр.")}</span>
          <button type="button" class="ta-file-pill" data-a="ta-doc-preview-retry" data-key="${esc(key)}" data-url="${esc(manifestUrl)}">Повторить</button>
        </div>`;
      } else if (entry.status === "ready" && activeMeta) {
        const thumbsHTML = pages.length > 1
          ? `<div class="ta-doc-thumbs" role="tablist" aria-label="Миниатюры">${pages.map((p) => {
              const pNum = Number(p.page) || 1;
              const isAct = pNum === activePage;
              return `<button type="button" class="ta-doc-thumb${isAct ? " is-active" : ""}" role="tab" aria-selected="${isAct ? "true" : "false"}" data-a="ta-doc-page-pick" data-key="${esc(key)}" data-page="${pNum}" title="${esc(`${unitWord} ${pNum}`)}"><img src="${esc(_withScopeUrl(p.url))}" alt="${esc(`${unitWord} ${pNum}`)}" loading="lazy"><span class="ta-doc-thumb-num">${pNum}</span></button>`;
            }).join("")}</div>`
          : "";
        if (isPortrait) {
          bodyHTML = `<div class="ta-doc-stage-viewport is-page">
            <img class="ta-doc-stage-img" src="${esc(_withScopeUrl(activeMeta.url))}" alt="${esc(`${title} — ${unitWord} ${activePage}`)}" loading="lazy" data-a="ta-doc-lightbox-open" data-key="${esc(key)}" data-title="${esc(title)}" data-unit="${esc(unitLabel)}" data-dl="${esc(dlUrl)}" data-fname="${esc(fname)}" role="button" tabindex="0" aria-label="Увеличить страницу">
          </div>
          ${thumbsHTML}`;
        } else {
          bodyHTML = `<button type="button" class="ta-doc-stage-viewport is-slide" data-a="ta-doc-lightbox-open" data-key="${esc(key)}" data-title="${esc(title)}" data-unit="${esc(unitLabel)}" data-dl="${esc(dlUrl)}" data-fname="${esc(fname)}" aria-label="Увеличить">
            <img class="ta-doc-stage-img" src="${esc(_withScopeUrl(activeMeta.url))}" alt="${esc(`${title} — ${unitWord} ${activePage}`)}" loading="lazy">
          </button>
          ${thumbsHTML}`;
        }
      } else {
        bodyHTML = `<div class="ta-doc-stage-viewport is-loading" aria-busy="true">
          <div class="ta-doc-skeleton">
            <div class="ta-doc-skeleton-bar"></div>
            <div class="ta-doc-skeleton-bar is-short"></div>
            <span>Подготовка предпросмотра…</span>
          </div>
        </div>`;
      }
    }

    return `<div class="ta-doc-preview-wrap">
      <div class="ta-doc-stage ${orientCls}${isCollapsed ? " is-collapsed" : ""}" data-doc-key="${esc(key)}">
        <div class="ta-doc-stage-bar">
          <div class="ta-doc-stage-bar-left">
            <span class="ta-doc-stage-badge">${esc(badgeWord)}</span>
            <span class="ta-doc-stage-counter">${esc(counterText)}</span>
          </div>
          <div class="ta-doc-stage-bar-acts">
            ${!isCollapsed && pages.length > 1 ? `<div class="ta-doc-stage-nav">
              <button type="button" class="ta-doc-nav-btn" data-a="ta-doc-page-prev" data-key="${esc(key)}" aria-label="Предыдущая страница" title="Назад"${prevDisabled ? " disabled" : ""}>${prevChevSvg}</button>
              <button type="button" class="ta-doc-nav-btn" data-a="ta-doc-page-next" data-key="${esc(key)}" aria-label="Следующая страница" title="Вперёд"${nextDisabled ? " disabled" : ""}>${nextChevSvg}</button>
            </div>` : ""}
            ${!isCollapsed && entry.status === "ready" && activeMeta ? `<button type="button" class="ta-doc-toggle-btn is-zoom" data-a="ta-doc-lightbox-open" data-key="${esc(key)}" data-title="${esc(title)}" data-unit="${esc(unitLabel)}" data-dl="${esc(dlUrl)}" data-fname="${esc(fname)}" aria-label="Увеличить документ">${zoomInSvg}<span>Увеличить</span></button>` : ""}
            <button type="button" class="ta-doc-toggle-btn" data-a="ta-doc-preview-toggle" data-key="${esc(key)}">${isCollapsed ? "Показать" : "Свернуть"}</button>
          </div>
        </div>
        ${bodyHTML}
      </div>
    </div>`;
  }

  function renderDocLightboxHTML() {
    const info = getActiveDocLightboxMeta();
    if (!info) return "";
    const { lb, pages, activePage, activeMeta } = info;
    const unitWord = lb.unitLabel === "slide" ? "Слайд" : "Стр.";
    const prevDisabled = activePage <= 1;
    const nextDisabled = activePage >= pages.length;
    const zoomMode = lb.zoomMode === "fit" ? "fit" : "zoom";
    const zoom = Math.max(DOC_ZOOM_MIN, Math.min(DOC_ZOOM_MAX, Number(lb.zoom) || 1));
    const zoomPct = Math.round(zoom * 100);
    const isFit = zoomMode === "fit";
    const isZoomedIn = !isFit && zoom >= 1.35;
    const zoomOutDisabled = !isFit && zoom <= DOC_ZOOM_MIN;
    const zoomInDisabled = !isFit && zoom >= DOC_ZOOM_MAX;
    const prevSvg = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="15 18 9 12 15 6"/></svg>`;
    const nextSvg = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 18 15 12 9 6"/></svg>`;
    const minusSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="5" y1="12" x2="19" y2="12"/></svg>`;
    const plusSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>`;
    const fitSvg = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="15 3 21 3 21 9"/><polyline points="9 21 3 21 3 15"/><line x1="21" y1="3" x2="14" y2="10"/><line x1="3" y1="21" x2="10" y2="14"/></svg>`;
    const closeSvg = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>`;
    return `<div class="ta-doc-lightbox-backdrop" id="ta-doc-lightbox" data-a="ta-doc-lightbox-close">
      <div class="ta-doc-lightbox" role="dialog" aria-modal="true" aria-label="${esc(lb.title || "Предпросмотр документа")}" data-a="ta-doc-lightbox-stay">
        <div class="ta-doc-lightbox-head">
          <div class="ta-doc-lightbox-title-wrap">
            <span class="ta-doc-lightbox-title">${esc(lb.title || "Документ")}</span>
            <span class="ta-doc-stage-counter">${esc(`${unitWord} ${activePage} / ${pages.length}`)}</span>
          </div>
          <div class="ta-doc-lightbox-acts">
            ${pages.length > 1 ? `<div class="ta-doc-stage-nav">
              <button type="button" class="ta-doc-nav-btn" data-a="ta-doc-page-prev" data-key="${esc(lb.key)}" aria-label="Предыдущая страница" title="Предыдущая (←)"${prevDisabled ? " disabled" : ""}>${prevSvg}</button>
              <button type="button" class="ta-doc-nav-btn" data-a="ta-doc-page-next" data-key="${esc(lb.key)}" aria-label="Следующая страница" title="Следующая (→)"${nextDisabled ? " disabled" : ""}>${nextSvg}</button>
            </div>` : ""}
            <div class="ta-doc-zoom-group" role="group" aria-label="Масштаб документа">
              <button type="button" class="ta-doc-nav-btn" data-a="ta-doc-zoom-out" aria-label="Уменьшить" title="Уменьшить (−)"${zoomOutDisabled ? " disabled" : ""}>${minusSvg}</button>
              <button type="button" class="ta-doc-zoom-val" data-a="ta-doc-zoom-reset" aria-label="Сбросить масштаб до 100%" title="Сбросить до 100% (0)">${isFit ? "Авто" : `${zoomPct}%`}</button>
              <button type="button" class="ta-doc-nav-btn" data-a="ta-doc-zoom-in" aria-label="Увеличить" title="Увеличить (+)"${zoomInDisabled ? " disabled" : ""}>${plusSvg}</button>
              <button type="button" class="ta-doc-toggle-btn ta-doc-zoom-fit-btn${isFit ? " is-active" : ""}" data-a="ta-doc-zoom-fit" aria-pressed="${isFit ? "true" : "false"}" title="${isFit ? "Открыть по ширине (100%)" : "Вписать страницу целиком"}">${fitSvg}<span>${isFit ? "100%" : "Вписать"}</span></button>
            </div>
            ${lb.downloadUrl ? `<a class="ta-file-pill is-accent" href="${esc(lb.downloadUrl)}" download="${esc(lb.filename || "document")}">Скачать</a>` : ""}
            <button type="button" class="ta-sub-close-btn" data-a="ta-doc-lightbox-close" aria-label="Закрыть предпросмотр" title="Закрыть (Esc)">${closeSvg}</button>
          </div>
        </div>
        <div class="ta-doc-lightbox-stage ${isFit ? "is-fit" : "is-zoom"}" style="--ta-doc-zoom:${zoom}">
          <img class="ta-doc-lightbox-img${isZoomedIn ? " is-zoomed-in" : ""}" data-a="ta-doc-zoom-toggle" src="${esc(_withScopeUrl(activeMeta.url))}" alt="${esc(`${lb.title || "Документ"} — ${unitWord} ${activePage}`)}" title="${isZoomedIn ? "Уменьшить" : "Приблизить"}">
        </div>
        ${pages.length > 1 ? `<div class="ta-doc-thumbs is-lightbox" role="tablist" aria-label="Страницы документа">${pages.map((p) => {
          const pNum = Number(p.page) || 1;
          const isAct = pNum === activePage;
          return `<button type="button" class="ta-doc-thumb${isAct ? " is-active" : ""}" role="tab" aria-selected="${isAct ? "true" : "false"}" data-a="ta-doc-page-pick" data-key="${esc(lb.key)}" data-page="${pNum}" title="${esc(`${unitWord} ${pNum}`)}"><img src="${esc(_withScopeUrl(p.url))}" alt="${esc(`${unitWord} ${pNum}`)}"><span class="ta-doc-thumb-num">${pNum}</span></button>`;
        }).join("")}</div>` : ""}
      </div>
    </div>`;
  }

  let _taDocLightboxKeyBound = false;
  function ensureDocLightboxKeyListeners() {
    if (_taDocLightboxKeyBound || typeof document === "undefined" || typeof document.addEventListener !== "function") return;
    _taDocLightboxKeyBound = true;
    document.addEventListener("keydown", (e) => {
      handleDocLightboxKey(e);
    });
  }


  function formatElapsedDuration(ms) {
    const totalSec = Math.max(0, Math.floor((Number(ms) || 0) / 1000));
    if (totalSec < 60) return `${totalSec}с`;
    const mins = Math.floor(totalSec / 60);
    const secs = totalSec % 60;
    return secs > 0 ? `${mins}м ${secs < 10 ? "0" : ""}${secs}с` : `${mins}м`;
  }

  function fileAttachBadgeMeta(filename) {
    const clean = String(filename || "").trim() || "file";
    const m = /\.([a-z0-9]{1,8})$/i.exec(clean);
    const ext = m ? m[1].toLowerCase() : "";
    const stem = ext ? clean.slice(0, -ext.length - 1).trim() : clean;
    const baseName = stem || clean;
    const extLabel = ext ? ext.toUpperCase().slice(0, 5) : "FILE";
    let cls = "is-plain";
    if (/^(doc|docx|rtf|odt|pages)$/.test(ext)) cls = "is-doc";
    else if (/^(xls|xlsx|ods|numbers|csv|tsv)$/.test(ext)) cls = "is-xls";
    else if (/^(ppt|pptx|odp|key)$/.test(ext)) cls = "is-ppt";
    else if (ext === "pdf") cls = "is-pdf";
    else if (/^(sql|db|sqlite)$/.test(ext)) cls = "is-code";
    else if (/^(py|js|mjs|ts|tsx|jsx|java|c|cpp|h|go|rs|php|rb|swift|kt|sh|bash|html|css|scss|json|xml|yaml|yml|toml|ipynb)$/.test(ext)) cls = "is-dev";
    else if (/^(zip|rar|7z|tar|gz|bz2)$/.test(ext)) cls = "is-zip";
    else if (/^(mp3|wav|ogg|m4a|flac|mp4|mov|webm|mkv|avi)$/.test(ext)) cls = "is-media";
    return { extLabel, baseName, cls };
  }

  function formatGeneratedFileTitle(filename, preferredTitle) {
    const fname = String(filename || "").trim() || "file";
    const pref = String(preferredTitle || "").trim();
    if (pref && pref !== fname) return pref;
    const m = /\.([a-z0-9]{1,8})$/i.exec(fname);
    const stem = m ? fname.slice(0, -m[1].length - 1).trim() : fname;
    const readable = (stem || fname).replace(/_+/g, " ").replace(/\s+/g, " ").trim();
    return readable || fname;
  }

  function fileCardIconSVG(cls, extLow) {
    if (cls === "is-xls") {
      return `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="3"/><path d="M3 9h18M9 9v12M15 9v12M3 15h18"/></svg>`;
    }
    if (cls === "is-doc") {
      return `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/></svg>`;
    }
    if (cls === "is-pdf") {
      return `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="14" y2="17"/></svg>`;
    }
    if (cls === "is-ppt") {
      return `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="3" width="20" height="14" rx="2.5"/><path d="M8 21h8M12 17v4M7 9h5M7 13h3"/><circle cx="16.5" cy="11" r="2"/></svg>`;
    }
    if (cls === "is-img") {
      return `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="9" cy="9" r="1.5"/><path d="m21 15-5-5L5 21"/></svg>`;
    }
    if (cls === "is-media") {
      if (/^(mp3|wav|ogg|m4a|flac)$/i.test(String(extLow || ""))) {
        return `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 11v2"/></svg>`;
      }
      return `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2.5" y="4" width="19" height="16" rx="3"/><polygon points="10 8.5 16 12 10 15.5" fill="currentColor" stroke="none"/></svg>`;
    }
    if (cls === "is-zip") {
      return `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M3 9h18M12 9v11M10 12.5h4"/></svg>`;
    }
    if (cls === "is-code" || cls === "is-dev") {
      return `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="8 8 3 12 8 16"/><polyline points="16 8 21 12 16 16"/><line x1="14" y1="5" x2="10" y2="19"/></svg>`;
    }
    return `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>`;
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
      return `<span class="ta-tr-chk-ico is-done" aria-hidden="true"><svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="8" cy="8" r="6.25"/><path d="M5.4 8.2l1.7 1.7 3.5-3.6"/></svg></span>`;
    }
    if (status === "in_progress") {
      return `<span class="ta-tr-chk-ico is-busy" aria-hidden="true"><i></i><i></i><i></i><i></i></span>`;
    }
    if (status === "error") {
      return `<span class="ta-tr-chk-ico is-err" aria-hidden="true"><svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><circle cx="8" cy="8" r="6.25"/><path d="M8 5v3.5M8 11h.01"/></svg></span>`;
    }
    return `<span class="ta-tr-chk-ico is-pend" aria-hidden="true"><svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="8" cy="8" r="6.25"/></svg></span>`;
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
      ${stepsHTML}
      ${checklistHTML}
    </div>`;
  }

  function renderStreamApprovalsHTML(sm) {
    const list = (sm && Array.isArray(sm.approvals)) ? sm.approvals.filter(Boolean) : [];
    if (!list.length) return "";
    const busyMap = (state.approvalBusyIds && typeof state.approvalBusyIds === "object") ? state.approvalBusyIds : {};
    const shieldIco = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>`;
    const okIco = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>`;
    const noIco = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>`;
    return `<div class="ta-approval-list" aria-live="polite">${list.map((ap) => {
      const aid = String(ap.approvalId || "");
      const status = String(ap.status || "pending");
      const tool = String(ap.toolName || "bash");
      const cmd = String(ap.command || "").trim();
      const fpath = String(ap.filePath || "").trim();
      const desc = String(ap.description || "").trim();
      const reason = String(ap.reason || "").trim();
      const snippet = cmd || (fpath ? `Файл: ${fpath}` : "");
      if (status !== "pending") {
        const isAllow = status === "allowed-once";
        const statusCls = isAllow ? "is-allowed" : "is-rejected";
        const statusText = isAllow ? "Разрешено" : (status === "rejected" ? "Отклонено" : "Отменено");
        return `<div class="ta-approval-card is-resolved ${statusCls}" data-approval-id="${esc(aid)}" data-status="${esc(status)}">
          <div class="ta-approval-head">
            <span class="ta-approval-status">${isAllow ? okIco : noIco}<span>${esc(statusText)}</span></span>
            <span class="ta-approval-tool">${esc(tool)}</span>
            ${snippet ? `<code class="ta-approval-inline-cmd">${esc(snippet.slice(0, 120))}</code>` : ""}
          </div>
        </div>`;
      }
      const busyDec = String(busyMap[aid] || "");
      const isBusy = Boolean(busyDec);
      return `<div class="ta-approval-card is-pending" data-approval-id="${esc(aid)}" data-status="pending">
        <div class="ta-approval-head">
          <span class="ta-approval-title">${shieldIco}<span>Подтверждение команды · Ревью</span></span>
          <span class="ta-approval-tool">${esc(tool)}</span>
        </div>
        ${(reason || desc) ? `<div class="ta-approval-reason">${esc(reason || desc)}</div>` : ""}
        ${snippet ? `<pre class="ta-approval-cmd"><code>${esc(snippet)}</code></pre>` : ""}
        <div class="ta-approval-acts">
          <button type="button" class="ta-approval-btn is-allow" data-a="ta-approval-decide" data-id="${esc(aid)}" data-decision="allowed-once"${isBusy ? " disabled" : ""}>${busyDec === "allowed-once" ? "Разрешаем…" : "Разрешить один раз"}</button>
          <button type="button" class="ta-approval-btn is-reject" data-a="ta-approval-decide" data-id="${esc(aid)}" data-decision="rejected"${isBusy ? " disabled" : ""}>${busyDec === "rejected" ? "Отклоняем…" : "Отклонить"}</button>
        </div>
      </div>`;
    }).join("")}</div>`;
  }

  function renderStreamQuestionsHTML(sm) {
    const list = (sm && Array.isArray(sm.questions)) ? sm.questions.filter(Boolean) : [];
    if (!list.length) return "";
    const drafts = (state.questionDrafts && typeof state.questionDrafts === "object") ? state.questionDrafts : {};
    const busyMap = (state.questionBusyIds && typeof state.questionBusyIds === "object") ? state.questionBusyIds : {};
    const askIco = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>`;
    const okIco = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>`;
    return `<div class="ta-question-list" aria-live="polite">${list.map((qBatch) => {
      const qid = String(qBatch.questionId || "");
      const status = String(qBatch.status || "pending");
      const items = Array.isArray(qBatch.questions) ? qBatch.questions : [];
      if (status !== "pending") {
        const isAns = status === "answered";
        const answersArr = Array.isArray(qBatch.answers) ? qBatch.answers : [];
        const summaryTxt = isAns
          ? answersArr.map((a) => {
              const sel = Array.isArray(a.selected) ? a.selected.join(", ") : "";
              const cus = String(a.custom || "").trim();
              return [sel, cus].filter(Boolean).join(" / ");
            }).filter(Boolean).join("; ")
          : "";
        return `<div class="ta-question-card is-resolved${isAns ? " is-answered" : " is-cancelled"}" data-question-id="${esc(qid)}" data-status="${esc(status)}">
          <div class="ta-question-head">
            <span class="ta-question-status">${isAns ? okIco : ""}<span>${isAns ? "Ответ отправлен" : "Уточнение пропущено"}</span></span>
            ${summaryTxt ? `<span class="ta-question-summary">${esc(summaryTxt.slice(0, 140))}</span>` : ""}
          </div>
        </div>`;
      }

      const draftBatch = (drafts[qid] && typeof drafts[qid] === "object") ? drafts[qid] : {};
      const isBusy = Boolean(busyMap[qid]);
      const bodyItemsHTML = items.map((item, idx) => {
        const itemId = String(item.id || `q-${idx + 1}`);
        const itemDraft = (draftBatch[itemId] && typeof draftBatch[itemId] === "object") ? draftBatch[itemId] : { selected: [], custom: "" };
        const selectedArr = Array.isArray(itemDraft.selected) ? itemDraft.selected : [];
        const customVal = String(itemDraft.custom || "");
        const multi = Boolean(item.multiSelect);
        const opts = Array.isArray(item.options) ? item.options : [];
        return `<div class="ta-question-item" data-item-id="${esc(itemId)}">
          ${item.header ? `<div class="ta-question-item-head">${esc(item.header)}</div>` : ""}
          <div class="ta-question-item-prompt">${esc(item.question || "Уточните параметры")}</div>
          ${opts.length ? `<div class="ta-question-opts" role="${multi ? "group" : "radiogroup"}">${opts.map((opt) => {
            const lbl = String(opt.label || "");
            const isSel = selectedArr.includes(lbl);
            return `<button type="button" class="ta-question-opt${isSel ? " is-selected" : ""}" data-a="ta-question-pick" data-qid="${esc(qid)}" data-item-id="${esc(itemId)}" data-label="${esc(lbl)}" data-multi="${multi ? "1" : "0"}" aria-pressed="${isSel ? "true" : "false"}"${isBusy ? " disabled" : ""}>
              <span class="ta-question-opt-lbl">${esc(lbl)}</span>
              ${opt.description ? `<span class="ta-question-opt-desc">${esc(opt.description)}</span>` : ""}
            </button>`;
          }).join("")}</div>` : ""}
          <input type="text" class="ta-question-custom-inp" data-ta-input="questionCustom" data-qid="${esc(qid)}" data-item-id="${esc(itemId)}" value="${esc(customVal)}" placeholder="Или напишите свой вариант…" aria-label="Свой вариант ответа"${isBusy ? " disabled" : ""}>
        </div>`;
      }).join("");

      return `<div class="ta-question-card is-pending" data-question-id="${esc(qid)}" data-status="pending">
        <div class="ta-question-head">
          <span class="ta-question-title">${askIco}<span>Уточнение агента</span></span>
        </div>
        <div class="ta-question-items">${bodyItemsHTML}</div>
        <div class="ta-question-acts">
          <button type="button" class="ta-question-btn is-primary" data-a="ta-question-submit" data-qid="${esc(qid)}"${isBusy ? " disabled" : ""}>${isBusy ? "Отправляю…" : "Ответить"}</button>
          <button type="button" class="ta-question-btn is-ghost" data-a="ta-question-cancel" data-qid="${esc(qid)}"${isBusy ? " disabled" : ""}>Пропустить</button>
        </div>
      </div>`;
    }).join("")}</div>`;
  }

  function renderStreamMetaHTML(sm) {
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
    const approvalsHTML = renderStreamApprovalsHTML(sm);
    const questionsHTML = renderStreamQuestionsHTML(sm);
    return `${panelHTML}${approvalsHTML}${questionsHTML}`;
  }

  function renderStreamAnswerHTML(sm) {
    if (!sm) return "";
    const text = String(sm.content || "");
    if (!text) return "";
    return `${TA.renderAssistantMarkdownHTML(text)}<span class="ta-stream-caret" aria-hidden="true"></span>`;
  }

  function renderStreamBubbleInnerHTML(sm) {
    if (!sm) return "";
    const metaHTML = renderStreamMetaHTML(sm);
    const ansHTML = renderStreamAnswerHTML(sm);
    return `<div class="ta-stream-meta" id="ta-stream-meta">${metaHTML}</div><div class="ta-tr-stream-answer" id="ta-stream-answer"${ansHTML ? "" : " hidden"}>${ansHTML}</div>`;
  }



  TA.renderDraftTabHTML = renderDraftTabHTML;
  TA.renderScheduleTabHTML = renderScheduleTabHTML;
  TA.renderGroupChatTabHTML = renderGroupChatTabHTML;
  TA.renderJournalTabHTML = renderJournalTabHTML;
  TA.ensureProposalUiState = ensureProposalUiState;
  TA.renderProposalCoursesListHTML = renderProposalCoursesListHTML;
  TA.pluralRu = pluralRu;
  TA.cardSvgs = cardSvgs;
  TA.renderCourseProposalCardHTML = renderCourseProposalCardHTML;
  TA.ensurePublishProposalUiState = ensurePublishProposalUiState;
  TA.renderReviewCardHTML = renderReviewCardHTML;
  TA.renderPublishCoursesListHTML = renderPublishCoursesListHTML;
  TA.renderPublishProposalCardHTML = renderPublishProposalCardHTML;
  TA.composeAnnouncementText = composeAnnouncementText;
  TA.ensureAnnouncementUiState = ensureAnnouncementUiState;
  TA.renderAnnouncementCardHTML = renderAnnouncementCardHTML;
  TA._extractDocPreviewMeta = _extractDocPreviewMeta;
  TA.ensureDocPreviewLoaded = ensureDocPreviewLoaded;
  TA.stepDocPreviewPage = stepDocPreviewPage;
  TA.isDocPagePortrait = isDocPagePortrait;
  TA.stepDocLightboxZoom = stepDocLightboxZoom;
  TA.setDocLightboxZoomMode = setDocLightboxZoomMode;
  TA.handleDocLightboxKey = handleDocLightboxKey;
  TA.renderDocPreviewStageHTML = renderDocPreviewStageHTML;
  TA.renderDocLightboxHTML = renderDocLightboxHTML;
  TA.ensureDocLightboxKeyListeners = ensureDocLightboxKeyListeners;
  TA.formatElapsedDuration = formatElapsedDuration;
  TA.fileAttachBadgeMeta = fileAttachBadgeMeta;
  TA.formatGeneratedFileTitle = formatGeneratedFileTitle;
  TA.fileCardIconSVG = fileCardIconSVG;
  TA.traceFileBadgeHTML = traceFileBadgeHTML;
  TA.traceCheckIconHTML = traceCheckIconHTML;
  TA.renderActivityTraceHTML = renderActivityTraceHTML;
  TA.renderStreamApprovalsHTML = renderStreamApprovalsHTML;
  TA.renderStreamQuestionsHTML = renderStreamQuestionsHTML;
  TA.renderStreamMetaHTML = renderStreamMetaHTML;
  TA.renderStreamAnswerHTML = renderStreamAnswerHTML;
  TA.renderStreamBubbleInnerHTML = renderStreamBubbleInnerHTML;
})();
