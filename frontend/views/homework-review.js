/* Раздел «Проверка» для преподавателя: 7 оценок (без баллов), фильтры по группе/предмету/заданию и просмотр файлов. */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : window;
  const EGE = (root.EGE = root.EGE || {});

  const GRADES = [
    { id: "excellent", label: "Отлично", shortLabel: "Отлично", status: "checked", tone: "is-good", group: "classic" },
    { id: "good", label: "Хорошо", shortLabel: "Хорошо", status: "checked", tone: "is-accent", group: "classic" },
    { id: "satisfactory", label: "Удовлетворительно", shortLabel: "Удовл.", status: "checked", tone: "is-warn", group: "classic" },
    { id: "unsatisfactory", label: "Неудовлетворительно", shortLabel: "Неуд.", status: "checked", tone: "is-bad", group: "classic" },
    { id: "passed", label: "Сдано", shortLabel: "Сдано", status: "checked", tone: "is-good", group: "credit" },
    { id: "failed", label: "Не сдано", shortLabel: "Не сдано", status: "checked", tone: "is-bad", group: "credit" },
    { id: "revision", label: "На доработку", shortLabel: "Доработка", status: "needs_revision", tone: "is-warn", group: "revision" }
  ];

  const QUEUE_COLLAPSED_LS_KEY = "vektor-ege:hw-queue-collapsed";
  const SIDEBAR_PANEL_SVG = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3.2" stroke="currentColor" stroke-width="2"/><path d="M6.2 4H9.5V20H6.2C4.43 20 3 18.57 3 16.8V7.2C3 5.43 4.43 4 6.2 4Z" fill="currentColor"/></svg>';
  const REFRESH_SVG = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 12a9 9 0 0 1 15.36-6.36L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-15.36 6.36L3 16"/><path d="M8 16H3v5"/></svg>';
  const SELECT_CHEV_SVG = '<svg class="hw-select-chev" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4.25 6.25 8 10l3.75-3.75"/></svg>';

  function readQueueCollapsed() {
    try {
      if (typeof localStorage === "undefined") return false;
      return localStorage.getItem(QUEUE_COLLAPSED_LS_KEY) === "1";
    } catch (_) {
      return false;
    }
  }

  function writeQueueCollapsed(flag) {
    try {
      if (typeof localStorage === "undefined") return;
      localStorage.setItem(QUEUE_COLLAPSED_LS_KEY, flag ? "1" : "0");
    } catch (_) {}
  }

  const GRADE_MAP = {};
  for (const g of GRADES) GRADE_MAP[g.id] = g;

  const LOCAL_FALLBACK_SUBMISSIONS = [
    {
      id: "hw-demo-prac-1",
      courseId: "prac",
      courseTitle: "Производственная практика",
      subject: "Производственная практика",
      assignmentTitle: "Отчёт по учебной практике",
      assignmentPrompt: "Подготовьте отчёт в формате DOCX: краткая характеристика организации, таблица выполненных работ и выводы.",
      deliverableFormat: "DOCX и комментарий",
      deadline: "2026-12-06 18:00",
      studentName: "Айсен Николаев",
      groupName: "ИС-21",
      submissionText: "Здравствуйте! Прикрепляю итоговый отчёт по учебной практике в ГАУ «Технопарк Якутия».",
      files: [{ name: "otchet_praktika_nikolaev.docx", ext: "DOCX", sizeLabel: "3 КБ", sizeBytes: 3100 }],
      status: "pending",
      grade: "",
      teacherComment: "",
      submittedAt: "2026-12-02T07:45:00+09:00"
    },
    {
      id: "hw-demo-hist-2",
      courseId: "hist",
      courseTitle: "История России",
      subject: "История России",
      assignmentTitle: "Конспект: Великие реформы 1860–1870 гг.",
      assignmentPrompt: "Составьте письменный конспект в тетради по ключевым реформам Александра II.",
      deliverableFormat: "Фото тетради (PNG/JPG)",
      deadline: "2026-12-05 20:00",
      studentName: "Сардана Иванова",
      groupName: "ГМУ-23",
      submissionText: "",
      files: [
        { name: "tetrad_str1.png", ext: "PNG", sizeLabel: "84 КБ", sizeBytes: 86000 },
        { name: "tetrad_str2.png", ext: "PNG", sizeLabel: "81 КБ", sizeBytes: 83000 }
      ],
      status: "pending",
      grade: "",
      teacherComment: "",
      submittedAt: "2026-12-02T07:20:00+09:00"
    }
  ];

  let appCtx = {
    store: null,
    toast: () => {},
    scheduleRender: () => {}
  };

  const state = {
    loaded: false,
    loading: false,
    error: "",
    submissions: [],
    stats: { total: 0, pending: 0, needsRevision: 0, checked: 0 },
    selectedId: "",
    filterStatus: "all",
    filterGroup: "all",
    filterSubject: "all",
    filterAssignment: "all",
    openFilterMenu: "",
    searchQ: "",
    savingId: "",
    mobileDetailOpen: false,
    queueCollapsed: readQueueCollapsed(),
    viewerFit: "page",
    promptOpen: false,
    addOpen: false,
    uploadingFile: false,
    openAddCombo: "",
    dirLoaded: false,
    dirLoading: false,
    directory: { students: [], groups: [], subjects: [], assignments: [] },
    activeTabBySub: {},
    imgRotateByUrl: {},
    viewerZoom: 100,
    lightboxZoom: 100,
    openZoomMenu: "",
    lightboxUrl: "",
    lightboxName: "",
    docPreviews: {},
    draftGrades: {},
    newWork: {
      studentName: "",
      groupName: "",
      subject: "",
      assignmentTitle: "",
      submissionText: "",
      files: []
    },
    lastScopeKey: ""
  };

  const WORK_SUBJECT_PRESETS = [
    "Производственная практика",
    "Учебная практика",
    "Преддипломная практика",
    "Курсовая работа",
    "ВКР / Дипломная работа",
    "Проектная работа",
    "Лабораторная работа"
  ];

  const WORK_ASSIGNMENT_PRESETS = [
    { title: "Отчёт по учебной практике", subject: "Учебная практика" },
    { title: "Отчёт по производственной практике", subject: "Производственная практика" },
    { title: "Дневник практики", subject: "Производственная практика" },
    { title: "Курсовая работа", subject: "Курсовая работа" },
    { title: "Лабораторная работа", subject: "Лабораторная работа" },
    { title: "Реферат / Эссе", subject: "" },
    { title: "Конспект", subject: "" }
  ];

  function esc(v) {
    if (EGE.utils && typeof EGE.utils.esc === "function") return EGE.utils.esc(v);
    return String(v == null ? "" : v)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function icon(name) {
    if (EGE.ui && typeof EGE.ui.icon === "function") return EGE.ui.icon(name);
    return "";
  }

  function toast(msg) {
    if (appCtx && typeof appCtx.toast === "function") appCtx.toast(msg);
  }

  function render() {
    if (appCtx && typeof appCtx.scheduleRender === "function") appCtx.scheduleRender();
  }

  function currentScopeHeaders() {
    const st = appCtx.store;
    if (st && st.backend && !st.user) {
      return { "x-teacher-agent-scope": "demo" };
    }
    return {};
  }

  function currentScopeKey() {
    const st = appCtx.store;
    if (!st || !st.backend) return "local";
    return st.user ? ("user:" + String(st.user.id || st.user.username || "1")) : "demo";
  }

  function getSubject(sub) {
    return String((sub && (sub.subject || sub.courseTitle)) || "Без предмета").trim() || "Без предмета";
  }

  function gradeMeta(sub) {
    const gId = String((sub && sub.grade) || "").trim().toLowerCase();
    if (gId && GRADE_MAP[gId]) {
      const g = GRADE_MAP[gId];
      return { id: g.id, label: g.label, shortLabel: g.shortLabel, cls: g.tone };
    }
    const st = String((sub && sub.status) || "pending");
    if (st === "needs_revision") {
      return { id: "revision", label: "На доработку", shortLabel: "Доработка", cls: "is-warn" };
    }
    if (st === "checked") {
      return { id: "passed", label: "Сдано", shortLabel: "Сдано", cls: "is-good" };
    }
    return { id: "", label: "Ждёт проверки", shortLabel: "Ждёт", cls: "is-pending" };
  }

  function ensureDraftForSub(sub) {
    if (!sub) return null;
    if (!state.draftGrades[sub.id]) {
      const gm = gradeMeta(sub);
      state.draftGrades[sub.id] = {
        grade: gm.id || "",
        teacherComment: String(sub.teacherComment || "")
      };
    }
    return state.draftGrades[sub.id];
  }

  function computeLocalStats(items) {
    return {
      total: items.length,
      pending: items.filter((x) => x.status === "pending").length,
      needsRevision: items.filter((x) => x.status === "needs_revision").length,
      checked: items.filter((x) => x.status === "checked").length
    };
  }

  function formatDateRu(iso) {
    const raw = String(iso || "").trim();
    if (!raw) return "";
    const m = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}:\d{2}))?/.exec(raw);
    if (!m) return raw;
    return `${m[3]}.${m[2]}.${m[1]}${m[4] ? " · " + m[4] : ""}`;
  }

  function formatSizeRu(bytes) {
    const n = Number(bytes) || 0;
    if (!n) return "";
    if (n < 1024) return `${n} Б`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1).replace(/\.0$/, "")} КБ`;
    return `${(n / (1024 * 1024)).toFixed(1).replace(/\.0$/, "")} МБ`;
  }

  function fileExtLower(f) {
    if (!f) return "";
    if (f.ext) return String(f.ext).trim().toLowerCase().replace(/^\./, "");
    const name = String(f.name || f.originalName || f.url || "");
    const parts = name.split(".");
    return parts.length > 1 ? String(parts.pop() || "").toLowerCase() : "";
  }

  function fileCategory(f) {
    const ext = fileExtLower(f);
    if (ext === "png" || ext === "jpg" || ext === "jpeg" || ext === "webp" || ext === "gif") return "image";
    if (ext === "pdf") return "pdf";
    if (ext === "docx") return "docx";
    if (ext === "txt" || ext === "md" || ext === "csv" || ext === "log") return "text";
    return "other";
  }

  function buildFileDownloadUrl(rawUrl, fileName) {
    const u = String(rawUrl || "").trim();
    if (!u) return "";
    const sep = u.indexOf("?") === -1 ? "?" : "&";
    return u + sep + "name=" + encodeURIComponent(String(fileName || "file"));
  }

  function initials(name) {
    if (EGE.utils && typeof EGE.utils.initials === "function") return EGE.utils.initials(name);
    const parts = String(name || "У").trim().split(/\s+/).filter(Boolean);
    if (!parts.length) return "У";
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }

  function summarizeFilesPill(sub) {
    const files = Array.isArray(sub.files) ? sub.files : [];
    if (!files.length) return "Текст";
    const firstExt = (fileExtLower(files[0]) || "ФАЙЛ").toUpperCase();
    return files.length > 1 ? `${firstExt} ×${files.length}` : firstExt;
  }

  async function loadSubmissions(force) {
    const scopeKey = currentScopeKey();
    if (state.loading) return;
    if (!force && state.loaded && state.lastScopeKey === scopeKey) return;
    state.lastScopeKey = scopeKey;

    const st = appCtx.store;
    if (!st || !st.backend || typeof fetch !== "function") {
      if (!state.submissions.length) {
        state.submissions = LOCAL_FALLBACK_SUBMISSIONS.map((x) => Object.assign({}, x));
      }
      state.stats = computeLocalStats(state.submissions);
      if (!state.selectedId && state.submissions[0]) state.selectedId = state.submissions[0].id;
      state.loaded = true;
      return;
    }

    state.loading = true;
    state.error = "";
    try {
      const res = await fetch("/api/teacher-agent/homework/submissions", {
        method: "GET",
        credentials: "same-origin",
        headers: currentScopeHeaders()
      });
      const data = typeof res.json === "function" ? await res.json().catch(() => null) : null;
      if (res.ok && data && Array.isArray(data.submissions)) {
        state.submissions = data.submissions;
        state.stats = data.stats || computeLocalStats(state.submissions);
        if (data.directory && typeof data.directory === "object") {
          state.directory = {
            students: Array.isArray(data.directory.students) ? data.directory.students : [],
            groups: Array.isArray(data.directory.groups) ? data.directory.groups : [],
            subjects: Array.isArray(data.directory.subjects) ? data.directory.subjects : [],
            assignments: Array.isArray(data.directory.assignments) ? data.directory.assignments : []
          };
          state.dirLoaded = true;
        }
        if (!state.submissions.some((x) => x.id === state.selectedId)) {
          state.selectedId = state.submissions[0] ? state.submissions[0].id : "";
        }
      } else {
        state.error = (data && data.detail) || "Не удалось загрузить работы учеников.";
      }
    } catch (e) {
      state.error = "Ошибка сети при загрузке работ.";
    } finally {
      state.loaded = true;
      state.loading = false;
      render();
    }
  }

  let _dirSearchTimer = null;

  async function loadDirectory(query) {
    const st = appCtx.store;
    if (!st || !st.backend || typeof fetch !== "function") {
      state.dirLoaded = true;
      return;
    }
    state.dirLoading = true;
    try {
      const qVal = String(query || "").trim();
      const url = qVal
        ? `/api/teacher-agent/homework/directory?q=${encodeURIComponent(qVal)}`
        : "/api/teacher-agent/homework/directory";
      const res = await fetch(url, {
        method: "GET",
        credentials: "same-origin",
        headers: currentScopeHeaders()
      });
      const data = typeof res.json === "function" ? await res.json().catch(() => null) : null;
      if (res.ok && data && data.ok) {
        if (!qVal || !state.dirLoaded) {
          state.directory = {
            students: Array.isArray(data.students) ? data.students : [],
            groups: Array.isArray(data.groups) ? data.groups : [],
            subjects: Array.isArray(data.subjects) ? data.subjects : [],
            assignments: Array.isArray(data.assignments) ? data.assignments : []
          };
        } else {
          // Сливаем серверные результаты поиска с уже загруженным справочником без потери полноты.
          const mergeArr = (prev, next, keyField) => {
            const map = new Map();
            (prev || []).concat(next || []).forEach((item) => {
              if (!item || !item[keyField]) return;
              const k = String(item[keyField]).trim().toLowerCase();
              if (!map.has(k)) map.set(k, item);
            });
            return Array.from(map.values());
          };
          state.directory = {
            students: mergeArr(state.directory.students, data.students, "name"),
            groups: mergeArr(state.directory.groups, data.groups, "name"),
            subjects: mergeArr(state.directory.subjects, data.subjects, "name"),
            assignments: mergeArr(state.directory.assignments, data.assignments, "title")
          };
        }
        state.dirLoaded = true;
      }
    } catch (_) { /* игнор */ }
    finally {
      state.dirLoading = false;
      render();
    }
  }

  function scheduleDirectorySearch(query) {
    const st = appCtx.store;
    if (!st || !st.backend || typeof fetch !== "function" || typeof setTimeout !== "function") return;
    if (_dirSearchTimer && typeof clearTimeout === "function") clearTimeout(_dirSearchTimer);
    _dirSearchTimer = setTimeout(() => {
      _dirSearchTimer = null;
      loadDirectory(query);
    }, 180);
  }

  function ensureDirectoryLoaded() {
    if (!state.dirLoaded && !state.dirLoading) {
      loadDirectory("");
    }
  }

  function ensureLoaded() {
    const scopeKey = currentScopeKey();
    if (state.lastScopeKey !== scopeKey) {
      state.loaded = false;
      state.dirLoaded = false;
    }
    if (!state.loaded && !state.loading) {
      loadSubmissions(false);
    }
  }

  function pendingCount() {
    if (!state.loaded) {
      const taCount = EGE._ta && EGE._ta._state && Number(EGE._ta._state.pendingHomeworkCount);
      return Number.isFinite(taCount) ? taCount : 0;
    }
    return Number((state.stats && state.stats.pending) || 0) + Number((state.stats && state.stats.needsRevision) || 0);
  }

  function uniqueOptions() {
    const groups = [];
    const groupSet = new Set();
    const subjects = [];
    const subjectSet = new Set();
    const assignments = [];
    const asgSet = new Set();

    for (const item of state.submissions) {
      const grp = String(item.groupName || "").trim();
      if (grp && !groupSet.has(grp)) {
        groupSet.add(grp);
        groups.push(grp);
      }
      const subj = getSubject(item);
      if (subj && !subjectSet.has(subj)) {
        subjectSet.add(subj);
        subjects.push(subj);
      }
    }
    for (const item of state.submissions) {
      if (state.filterGroup !== "all" && String(item.groupName || "").trim() !== state.filterGroup) continue;
      if (state.filterSubject !== "all" && getSubject(item) !== state.filterSubject) continue;
      const asg = String(item.assignmentTitle || "").trim();
      if (asg && !asgSet.has(asg)) {
        asgSet.add(asg);
        assignments.push(asg);
      }
    }
    groups.sort((a, b) => a.localeCompare(b, "ru"));
    subjects.sort((a, b) => a.localeCompare(b, "ru"));
    assignments.sort((a, b) => a.localeCompare(b, "ru"));
    if (state.filterAssignment !== "all" && !asgSet.has(state.filterAssignment)) {
      state.filterAssignment = "all";
    }
    return { groups, subjects, assignments };
  }

  function filteredSubmissions() {
    const q = String(state.searchQ || "").trim().toLowerCase();
    return state.submissions.filter((sub) => {
      if (state.filterStatus !== "all") {
        if (state.filterStatus === "failed") {
          if (String(sub.grade || "") !== "failed") return false;
        } else if (sub.status !== state.filterStatus) {
          return false;
        }
      }
      if (state.filterGroup !== "all" && String(sub.groupName || "").trim() !== state.filterGroup) return false;
      if (state.filterSubject !== "all" && getSubject(sub) !== state.filterSubject) return false;
      if (state.filterAssignment !== "all" && String(sub.assignmentTitle || "").trim() !== state.filterAssignment) return false;
      if (q) {
        const filesHay = (Array.isArray(sub.files) ? sub.files : []).map((f) => String(f.name || "")).join(" ");
        const hay = [sub.studentName, sub.groupName, getSubject(sub), sub.assignmentTitle, filesHay].join(" ").toLowerCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });
  }

  function activeSubmission(filteredList) {
    const list = filteredList || filteredSubmissions();
    if (!list.length) return null;
    const hit = list.find((s) => s.id === state.selectedId);
    if (hit) return hit;
    state.selectedId = list[0].id;
    return list[0];
  }

  function ensureDocPreview(rawUrl) {
    const u = String(rawUrl || "").trim();
    if (!u || typeof fetch !== "function") return;
    if (state.docPreviews[u]) return;
    state.docPreviews[u] = { loading: true, kind: "docx", blocks: [], pages: [], text: "", error: "" };
    fetch(u.split("?")[0] + "/preview", {
      method: "GET",
      credentials: "same-origin",
      headers: currentScopeHeaders()
    })
      .then((res) => (res && typeof res.json === "function" ? res.json().catch(() => null) : null))
      .then((data) => {
        if (data && data.ok) {
          state.docPreviews[u] = {
            loading: false,
            kind: data.kind || "docx",
            blocks: Array.isArray(data.blocks) ? data.blocks : [],
            pages: Array.isArray(data.pages) ? data.pages : [],
            text: String(data.text || ""),
            error: String(data.error || "")
          };
        } else {
          state.docPreviews[u] = { loading: false, kind: "docx", blocks: [], pages: [], text: "", error: "Предпросмотр недоступен — откройте или скачайте файл." };
        }
        render();
      })
      .catch(() => {
        state.docPreviews[u] = { loading: false, kind: "docx", blocks: [], pages: [], text: "", error: "Не удалось загрузить предпросмотр документа." };
        render();
      });
  }

  async function saveGrade(subId, advanceNext) {
    const sub = state.submissions.find((x) => x.id === subId);
    if (!sub || state.savingId) return;
    const draft = ensureDraftForSub(sub);
    const chosenGrade = String(draft.grade || "").trim().toLowerCase();
    if (!chosenGrade || !GRADE_MAP[chosenGrade]) {
      toast("Сначала выберите одну из 7 оценок.");
      return;
    }
    const targetGrade = GRADE_MAP[chosenGrade];
    const comment = String(draft.teacherComment || "").trim();

    const listBefore = filteredSubmissions();
    const curIdx = listBefore.findIndex((x) => x.id === subId);
    const nextFallbackId = (curIdx >= 0 && curIdx < listBefore.length - 1) ? listBefore[curIdx + 1].id : "";

    const st = appCtx.store;
    if (!st || !st.backend || typeof fetch !== "function") {
      sub.grade = targetGrade.id;
      sub.status = targetGrade.status;
      sub.teacherComment = comment;
      state.stats = computeLocalStats(state.submissions);
      if (advanceNext && nextFallbackId) {
        state.selectedId = nextFallbackId;
        state.promptOpen = false;
      }
      toast(`Оценка «${targetGrade.label}» сохранена ✓`);
      render();
      return;
    }

    state.savingId = subId;
    render();
    try {
      const headers = Object.assign({ "Content-Type": "application/json" }, currentScopeHeaders());
      const res = await fetch(`/api/teacher-agent/homework/submissions/${encodeURIComponent(subId)}/grade`, {
        method: "PATCH",
        credentials: "same-origin",
        headers,
        body: JSON.stringify({
          grade: targetGrade.id,
          status: targetGrade.status,
          teacherComment: comment
        })
      });
      const data = typeof res.json === "function" ? await res.json().catch(() => null) : null;
      if (res.ok && data && data.submission) {
        const idx = state.submissions.findIndex((x) => x.id === subId);
        if (idx >= 0) state.submissions[idx] = data.submission;
        state.draftGrades[subId] = {
          grade: String(data.submission.grade || targetGrade.id),
          teacherComment: String(data.submission.teacherComment || "")
        };
        if (data.stats) state.stats = data.stats;
        if (EGE._ta && EGE._ta._state) {
          EGE._ta._state.pendingHomeworkCount = pendingCount();
        }
        if (advanceNext) {
          const afterList = filteredSubmissions();
          const nextItem = afterList.find((x) => x.id === nextFallbackId) || afterList.find((x) => x.id !== subId);
          if (nextItem) {
            state.selectedId = nextItem.id;
            state.promptOpen = false;
          }
        }
        toast(`Оценка «${targetGrade.label}» сохранена ✓`);
      } else {
        toast((data && data.detail) || "Не удалось сохранить оценку.");
      }
    } catch (e) {
      toast("Сетевая ошибка при сохранении оценки.");
    } finally {
      state.savingId = "";
      render();
    }
  }

  async function deleteSubmission(subId) {
    const st = appCtx.store;
    if (!st || !st.backend || typeof fetch !== "function") {
      state.submissions = state.submissions.filter((x) => x.id !== subId);
      state.stats = computeLocalStats(state.submissions);
      if (state.selectedId === subId) state.selectedId = state.submissions[0] ? state.submissions[0].id : "";
      toast("Работа удалена");
      render();
      return;
    }
    try {
      const res = await fetch(`/api/teacher-agent/homework/submissions/${encodeURIComponent(subId)}`, {
        method: "DELETE",
        credentials: "same-origin",
        headers: currentScopeHeaders()
      });
      const data = typeof res.json === "function" ? await res.json().catch(() => null) : null;
      if (res.ok) {
        state.submissions = state.submissions.filter((x) => x.id !== subId);
        if (data && data.stats) state.stats = data.stats;
        if (state.selectedId === subId) {
          const list = filteredSubmissions();
          state.selectedId = list[0] ? list[0].id : "";
        }
        state.mobileDetailOpen = false;
        toast("Работа удалена");
      } else {
        toast((data && data.detail) || "Не удалось удалить работу.");
      }
    } catch (e) {
      toast("Ошибка сети при удалении.");
    }
    render();
  }

  async function handleNewWorkFiles(files) {
    const list = Array.from(files || []);
    if (!list.length) return;
    const st = appCtx.store;
    if (!st || !st.backend || typeof fetch !== "function" || typeof FormData === "undefined") {
      for (const f of list.slice(0, 6)) {
        state.newWork.files.push({
          name: String(f.name || "file.bin"),
          ext: String(f.name || "").split(".").pop().toUpperCase(),
          sizeBytes: Number(f.size) || 0,
          sizeLabel: formatSizeRu(f.size)
        });
      }
      render();
      return;
    }

    state.uploadingFile = true;
    render();
    try {
      for (const f of list.slice(0, 6)) {
        if ((Number(f.size) || 0) <= 0) {
          toast(`Пустой файл «${f.name || ""}» загрузить нельзя.`);
          continue;
        }
        const fd = new FormData();
        fd.append("file", f, f.name || "homework.bin");
        const res = await fetch("/api/teacher-agent/files?scope=homework", {
          method: "POST",
          credentials: "same-origin",
          headers: currentScopeHeaders(),
          body: fd
        });
        const data = typeof res.json === "function" ? await res.json().catch(() => null) : null;
        if (res.ok && data && data.url) {
          state.newWork.files.push({
            url: data.url,
            filename: data.filename,
            name: data.originalName || f.name,
            ext: String(data.ext || "").toUpperCase(),
            sizeBytes: Number(data.sizeBytes || f.size || 0),
            sizeLabel: formatSizeRu(data.sizeBytes || f.size || 0)
          });
        } else {
          toast((data && data.detail) || `Не удалось загрузить файл ${f.name || ""}`);
        }
      }
    } finally {
      state.uploadingFile = false;
      render();
    }
  }

  async function submitNewWork() {
    const nw = state.newWork;
    const sName = String(nw.studentName || "").trim();
    const aTitle = String(nw.assignmentTitle || "").trim();
    const subj = String(nw.subject || "").trim() || "Без предмета";
    if (!sName || !aTitle) {
      toast("Укажите имя ученика и название задания.");
      return;
    }
    const st = appCtx.store;
    if (!st || !st.backend || typeof fetch !== "function") {
      const created = {
        id: "hwsub-" + Date.now(),
        courseId: "",
        courseTitle: subj,
        subject: subj,
        assignmentTitle: aTitle,
        assignmentPrompt: "",
        deliverableFormat: "Любой файл",
        studentName: sName,
        groupName: String(nw.groupName || "").trim(),
        submissionText: String(nw.submissionText || "").trim(),
        files: nw.files.slice(),
        status: "pending",
        grade: "",
        teacherComment: "",
        submittedAt: new Date().toISOString()
      };
      state.submissions.unshift(created);
      state.selectedId = created.id;
      state.stats = computeLocalStats(state.submissions);
      state.addOpen = false;
      state.openAddCombo = "";
      state.dirLoaded = false;
      state.newWork = { studentName: "", groupName: "", subject: "", assignmentTitle: "", submissionText: "", files: [] };
      toast("Работа добавлена в очередь ✓");
      render();
      return;
    }

    try {
      const headers = Object.assign({ "Content-Type": "application/json" }, currentScopeHeaders());
      const res = await fetch("/api/teacher-agent/homework/submissions", {
        method: "POST",
        credentials: "same-origin",
        headers,
        body: JSON.stringify({
          courseTitle: subj,
          subject: subj,
          assignmentTitle: aTitle,
          studentName: sName,
          groupName: String(nw.groupName || "").trim(),
          submissionText: String(nw.submissionText || "").trim(),
          files: nw.files.slice()
        })
      });
      const data = typeof res.json === "function" ? await res.json().catch(() => null) : null;
      if (res.ok && data && data.submission) {
        state.submissions.unshift(data.submission);
        state.selectedId = data.submission.id;
        state.stats = data.stats || computeLocalStats(state.submissions);
        state.addOpen = false;
        state.newWork = { studentName: "", groupName: "", subject: "", assignmentTitle: "", submissionText: "", files: [] };
        state.mobileDetailOpen = true;
        toast("Работа добавлена на проверку ✓");
      } else {
        toast((data && data.detail) || "Не удалось добавить работу.");
      }
    } catch (e) {
      toast("Сетевая ошибка при создании работы.");
    }
    render();
  }

  function getMergedDirectory() {
    const studentsMap = new Map();
    const groupsMap = new Map();
    const subjectsMap = new Map();
    const assignmentsMap = new Map();

    const addStudent = (name, group, subject, source) => {
      const clean = String(name || "").trim();
      if (!clean) return;
      const k = clean.toLowerCase();
      const prev = studentsMap.get(k);
      if (!prev) {
        studentsMap.set(k, {
          name: clean,
          group: String(group || "").trim(),
          subject: String(subject || "").trim(),
          source: source || "db"
        });
      } else {
        if (group && !prev.group) prev.group = String(group).trim();
        if (subject && !prev.subject) prev.subject = String(subject).trim();
      }
    };

    const addGroup = (name, courseTitle, subject) => {
      const clean = String(name || "").trim();
      if (!clean) return;
      const k = clean.toLowerCase();
      const prev = groupsMap.get(k);
      if (!prev) {
        groupsMap.set(k, {
          name: clean,
          courseTitle: String(courseTitle || "").trim(),
          subject: String(subject || "").trim()
        });
      } else {
        if (courseTitle && !prev.courseTitle) prev.courseTitle = String(courseTitle).trim();
        if (subject && !prev.subject) prev.subject = String(subject).trim();
      }
    };

    const addSubject = (name, kind, courseId) => {
      const clean = String(name || "").trim();
      if (!clean || clean.toLowerCase() === "без предмета") return;
      const k = clean.toLowerCase();
      const prev = subjectsMap.get(k);
      if (!prev) {
        subjectsMap.set(k, { name: clean, kind: kind || "subject", courseId: String(courseId || "").trim() });
      } else if (courseId && !prev.courseId) {
        prev.courseId = String(courseId).trim();
      }
    };

    const addAssignment = (title, subject, courseId) => {
      const clean = String(title || "").trim();
      if (!clean) return;
      const k = clean.toLowerCase();
      const prev = assignmentsMap.get(k);
      if (!prev) {
        assignmentsMap.set(k, { title: clean, subject: String(subject || "").trim(), courseId: String(courseId || "").trim() });
      } else if (subject && !prev.subject) {
        prev.subject = String(subject).trim();
      }
    };

    const d = state.directory || {};
    (d.students || []).forEach((s) => addStudent(s && s.name, s && s.group, s && s.subject, (s && s.source) || "db"));
    (d.groups || []).forEach((g) => addGroup(g && g.name, g && g.courseTitle, g && g.subject));
    (d.subjects || []).forEach((s) => addSubject(s && s.name, s && s.kind, s && s.courseId));
    (d.assignments || []).forEach((a) => addAssignment(a && a.title, a && a.subject, a && a.courseId));

    (state.submissions || []).forEach((sub) => {
      if (!sub) return;
      const subj = getSubject(sub);
      addStudent(sub.studentName, sub.groupName, subj, "db");
      addGroup(sub.groupName, sub.courseTitle, subj);
      addSubject(subj, "subject", sub.courseId);
      addAssignment(sub.assignmentTitle, subj, sub.courseId);
    });

    try {
      const tc = EGE._tutorCab;
      if (tc && typeof tc.collectTutorStudents === "function" && typeof tc.tState === "function") {
        (tc.collectTutorStudents(tc.tState()) || []).forEach((stu) => {
          const examTxt = String((stu && stu.exam) || "");
          const subjPart = examTxt.includes("·") ? examTxt.split("·").pop().trim() : examTxt.trim();
          addStudent(stu && stu.name, "", subjPart, "student");
        });
      }
    } catch (_) {}

    try {
      const ta = EGE.views && EGE.views.teacherAgent;
      if (ta && typeof ta.getGroupsCatalog === "function") {
        (ta.getGroupsCatalog() || []).forEach((g) => {
          if (!g) return;
          const gName = g.displayName || g.groupName || "";
          const cTitle = g.courseTitle || "";
          addGroup(gName, cTitle, cTitle);
          addSubject(cTitle, "course", g.courseId);
          (g.students || []).forEach((stu) => addStudent(stu && stu.name, gName, cTitle, "group"));
        });
      }
    } catch (_) {}

    WORK_SUBJECT_PRESETS.forEach((wt) => addSubject(wt, "work_type", ""));
    WORK_ASSIGNMENT_PRESETS.forEach((ap) => addAssignment(ap.title, ap.subject, ""));

    return {
      students: Array.from(studentsMap.values()),
      groups: Array.from(groupsMap.values()),
      subjects: Array.from(subjectsMap.values()),
      assignments: Array.from(assignmentsMap.values())
    };
  }

  function renderComboMenuHTML(kind, dir) {
    if (state.openAddCombo !== kind) return "";
    const nw = state.newWork;
    const grpCtx = String(nw.groupName || "").trim().toLowerCase();
    const subjCtx = String(nw.subject || "").trim().toLowerCase();
    let optsHtml = "";
    let rawVal = "";

    if (kind === "student") {
      rawVal = String(nw.studentName || "").trim();
      const q = rawVal.toLowerCase();
      let list = dir.students.filter((s) => !q || s.name.toLowerCase().includes(q) || (s.group && s.group.toLowerCase().includes(q)) || (s.subject && s.subject.toLowerCase().includes(q)));
      if (grpCtx) {
        list = list.slice().sort((a, b) => Number((b.group || "").toLowerCase() === grpCtx) - Number((a.group || "").toLowerCase() === grpCtx));
      }
      list = list.slice(0, 8);
      optsHtml = list.map((s) => `<button type="button" class="hw-combo-opt" data-a="hw-add-pick-student" data-name="${esc(s.name)}" data-group="${esc(s.group || "")}" data-subject="${esc(s.subject || "")}">
          <span class="hw-combo-lbl">${esc(s.name)}</span>
          ${(s.group || s.subject) ? `<span class="hw-combo-meta">${esc(s.group || s.subject)}</span>` : ""}
        </button>`).join("");
    } else if (kind === "group") {
      rawVal = String(nw.groupName || "").trim();
      const q = rawVal.toLowerCase();
      const list = dir.groups.filter((g) => !q || g.name.toLowerCase().includes(q) || (g.subject && g.subject.toLowerCase().includes(q)) || (g.courseTitle && g.courseTitle.toLowerCase().includes(q))).slice(0, 8);
      optsHtml = list.map((g) => `<button type="button" class="hw-combo-opt" data-a="hw-add-pick-group" data-val="${esc(g.name)}">
          <span class="hw-combo-lbl">${esc(g.name)}</span>
          ${(g.subject || g.courseTitle) ? `<span class="hw-combo-meta">${esc(g.subject || g.courseTitle)}</span>` : ""}
        </button>`).join("");
    } else if (kind === "subject") {
      rawVal = String(nw.subject || "").trim();
      const q = rawVal.toLowerCase();
      const list = dir.subjects.filter((s) => !q || s.name.toLowerCase().includes(q)).slice(0, 8);
      const kindLbl = { course: "Курс", work_type: "Вид работы", subject: "В базе" };
      optsHtml = list.map((s) => `<button type="button" class="hw-combo-opt" data-a="hw-add-pick-subject" data-val="${esc(s.name)}">
          <span class="hw-combo-lbl">${esc(s.name)}</span>
          <span class="hw-combo-meta">${esc(kindLbl[s.kind] || "В базе")}</span>
        </button>`).join("");
    } else if (kind === "title") {
      rawVal = String(nw.assignmentTitle || "").trim();
      const q = rawVal.toLowerCase();
      let list = dir.assignments.filter((a) => !q || a.title.toLowerCase().includes(q) || (a.subject && a.subject.toLowerCase().includes(q)));
      if (subjCtx) {
        list = list.slice().sort((a, b) => Number((b.subject || "").toLowerCase() === subjCtx) - Number((a.subject || "").toLowerCase() === subjCtx));
      }
      list = list.slice(0, 8);
      optsHtml = list.map((a) => `<button type="button" class="hw-combo-opt" data-a="hw-add-pick-title" data-val="${esc(a.title)}" data-subject="${esc(a.subject || "")}">
          <span class="hw-combo-lbl">${esc(a.title)}</span>
          ${a.subject ? `<span class="hw-combo-meta">${esc(a.subject)}</span>` : ""}
        </button>`).join("");
    }

    if (!optsHtml) {
      optsHtml = rawVal
        ? `<div class="hw-combo-empty">Нет в базе — сохранится «${esc(rawVal)}»</div>`
        : `<div class="hw-combo-empty">${state.dirLoading ? "Загружаем базу…" : "Начните вводить название…"}</div>`;
    }
    return `<div class="hw-combo-menu" role="listbox">${optsHtml}</div>`;
  }

  function renderAddPanelHTML() {
    if (!state.addOpen) return "";
    const nw = state.newWork;
    const dir = getMergedDirectory();
    const filesHtml = nw.files.length
      ? `<div class="hw-file-chips">${nw.files.map((f, idx) => `<span class="hw-file-chip">${icon("file")}<span>${esc(f.name)}</span>${f.sizeLabel ? `<span class="small muted">${esc(f.sizeLabel)}</span>` : ""}<button type="button" class="hw-chip-del" data-a="hw-add-file-del" data-idx="${idx}" aria-label="Удалить файл">&times;</button></span>`).join("")}</div>`
      : "";
    return `<section class="hw-add-panel" aria-label="Добавить работу на проверку">
      <div class="hw-add-row-top">
        <div class="hw-add-grid">
          <fieldset class="stu-notch-field is-combo hw-combo">
            <legend><label for="hw-new-student">Ученик *</label></legend>
            <input class="stu-notch-input" id="hw-new-student" type="text" autocomplete="off" placeholder="Поиск ученика в базе…" value="${esc(nw.studentName)}" data-hw-input="newStudent" data-hw-combo="student">
            ${renderComboMenuHTML("student", dir)}
          </fieldset>
          <fieldset class="stu-notch-field is-combo hw-combo">
            <legend><label for="hw-new-group">Группа</label></legend>
            <input class="stu-notch-input" id="hw-new-group" type="text" autocomplete="off" placeholder="Группа из базы…" value="${esc(nw.groupName)}" data-hw-input="newGroup" data-hw-combo="group">
            ${renderComboMenuHTML("group", dir)}
          </fieldset>
          <fieldset class="stu-notch-field is-combo hw-combo">
            <legend><label for="hw-new-subject">Предмет / вид работы</label></legend>
            <input class="stu-notch-input" id="hw-new-subject" type="text" autocomplete="off" placeholder="Предмет, практика, курс…" value="${esc(nw.subject)}" data-hw-input="newSubject" data-hw-combo="subject">
            ${renderComboMenuHTML("subject", dir)}
          </fieldset>
          <fieldset class="stu-notch-field is-combo hw-combo">
            <legend><label for="hw-new-title">Задание / работа *</label></legend>
            <input class="stu-notch-input" id="hw-new-title" type="text" autocomplete="off" placeholder="Отчёт по практике, лаб. №3…" value="${esc(nw.assignmentTitle)}" data-hw-input="newTitle" data-hw-combo="title">
            ${renderComboMenuHTML("title", dir)}
          </fieldset>
        </div>
        <button type="button" class="icon-btn sm hw-add-close" data-a="hw-add-toggle" aria-label="Закрыть форму добавления" title="Закрыть">${icon("close")}</button>
      </div>
      <div class="hw-add-row-bot">
        <fieldset class="stu-notch-field is-textarea hw-add-note-field">
          <legend><label for="hw-new-text">Текст ответа или комментарий</label></legend>
          <textarea class="stu-notch-textarea hw-add-note-inp" id="hw-new-text" rows="1" placeholder="Необязательно…" data-hw-input="newText">${esc(nw.submissionText)}</textarea>
        </fieldset>
        <input type="file" multiple id="hw-add-file-input" data-hw-upload="1" hidden>
        <button type="button" class="btn ghost sm hw-add-attach" data-a="hw-add-file-pick"${state.uploadingFile ? " disabled" : ""}>${icon("upload")}<span>${state.uploadingFile ? "Загрузка…" : (nw.files.length ? `Файлы (${nw.files.length})` : "Файл")}</span></button>
        <button type="button" class="btn sm hw-add-submit" data-a="hw-add-submit">${icon("check")}<span>Создать</span></button>
      </div>
      ${filesHtml}
    </section>`;
  }

  const ZOOM_LEVELS = [75, 80, 90, 100, 110, 125, 150, 175, 200, 250, 300, 400, 500];
  const DEFAULT_ZOOM = 100;

  function normalizeZoom(value) {
    const n = Math.round(Number(value) || DEFAULT_ZOOM);
    return Math.min(ZOOM_LEVELS[ZOOM_LEVELS.length - 1], Math.max(ZOOM_LEVELS[0], n));
  }

  function stepZoom(current, dir) {
    const z = normalizeZoom(current);
    if (dir > 0) {
      for (let i = 0; i < ZOOM_LEVELS.length; i++) {
        if (ZOOM_LEVELS[i] > z) return ZOOM_LEVELS[i];
      }
      return ZOOM_LEVELS[ZOOM_LEVELS.length - 1];
    }
    for (let i = ZOOM_LEVELS.length - 1; i >= 0; i--) {
      if (ZOOM_LEVELS[i] < z) return ZOOM_LEVELS[i];
    }
    return ZOOM_LEVELS[0];
  }

  function renderZoomControlHTML(zoomValue, target, dark = false) {
    const z = normalizeZoom(zoomValue);
    const minZoom = ZOOM_LEVELS[0];
    const maxZoom = ZOOM_LEVELS[ZOOM_LEVELS.length - 1];
    const isOpen = state.openZoomMenu === target;
    return `<div class="hw-zoom-ctrl${dark ? " is-dark" : ""}${isOpen ? " is-open" : ""}" data-zoom-target="${esc(target)}">
      <button type="button" class="hw-zoom-btn" data-a="hw-zoom-out" data-target="${esc(target)}" title="Уменьшить масштаб (−)" aria-label="Уменьшить масштаб"${z <= minZoom ? " disabled" : ""}>−</button>
      <div class="hw-zoom-menu-wrap">
        <button type="button" class="hw-zoom-val tabular-nums" data-a="hw-zoom-menu-toggle" data-target="${esc(target)}" aria-haspopup="listbox" aria-expanded="${isOpen ? "true" : "false"}" title="Выбрать масштаб">${z}%</button>
        ${isOpen ? `<div class="hw-zoom-menu" role="listbox" aria-label="Масштаб просмотра">
          ${ZOOM_LEVELS.map((lvl) => `<button type="button" class="hw-zoom-opt tabular-nums${lvl === z ? " is-active" : ""}" role="option" aria-selected="${lvl === z ? "true" : "false"}" data-a="hw-zoom-set" data-target="${esc(target)}" data-zoom="${lvl}">${lvl}%</button>`).join("")}
        </div>` : ""}
      </div>
      <button type="button" class="hw-zoom-btn" data-a="hw-zoom-in" data-target="${esc(target)}" title="Увеличить масштаб (+)" aria-label="Увеличить масштаб"${z >= maxZoom ? " disabled" : ""}>+</button>
    </div>`;
  }

  function renderProseHTML(text) {
    const clean = String(text || "").trim();
    if (!clean) return `<p class="hw-prose-empty muted">Текст ответа не приложен.</p>`;
    const paras = clean.split(/\n{2,}/).map((p) => p.trim()).filter(Boolean);
    return `<div class="hw-doc-paper">${paras.map((p) => `<p class="hw-doc-p">${esc(p).replace(/\n/g, "<br>")}</p>`).join("")}</div>`;
  }

  function renderDocxPreviewHTML(file, rawUrl) {
    const fname = String((file && (file.name || file.originalName)) || "document.docx");
    const dlUrl = buildFileDownloadUrl(rawUrl, fname);
    if (!rawUrl) {
      return `<div class="hw-doc-fallback"><b>${esc(fname)}</b><span class="small muted">Файл готов к скачиванию</span></div>`;
    }
    ensureDocPreview(rawUrl);
    const pv = state.docPreviews[rawUrl];
    if (!pv || pv.loading) {
      return `<div class="hw-doc-paper hw-doc-loading">Загружаем содержимое документа Word…</div>`;
    }
    if (pv.error || !Array.isArray(pv.blocks) || !pv.blocks.length) {
      return `<div class="hw-doc-fallback">
        <b>${esc(fname)}</b>
        <span class="small muted">${esc(pv.error || "В документе не найдено текстовых блоков для предпросмотра.")}</span>
        <a class="btn sm" href="${esc(dlUrl)}" target="_blank" rel="noopener" download="${esc(fname)}">${icon("download")}<span>Скачать DOCX</span></a>
      </div>`;
    }
    const inner = pv.blocks.map((b) => {
      if (b.type === "heading") {
        return `<h3 class="hw-doc-h">${esc(b.text || "")}</h3>`;
      }
      if (b.type === "table" && Array.isArray(b.rows)) {
        const rowsHtml = b.rows.map((row, rIdx) => {
          const tag = rIdx === 0 ? "th" : "td";
          const cells = (Array.isArray(row) ? row : []).map((c) => `<${tag}>${esc(c || "")}</${tag}>`).join("");
          return `<tr>${cells}</tr>`;
        }).join("");
        return `<div class="hw-doc-table-wrap"><table class="hw-doc-table"><tbody>${rowsHtml}</tbody></table></div>`;
      }
      return `<p class="hw-doc-p">${esc(b.text || "")}</p>`;
    }).join("");
    return `<article class="hw-doc-paper">${inner}</article>`;
  }

  function buildViewerParts(sub) {
    const files = Array.isArray(sub.files) ? sub.files : [];
    const text = String(sub.submissionText || "").trim();
    const defaultTab = files.length ? "file:0" : "text";
    let activeTab = state.activeTabBySub[sub.id] || defaultTab;
    if (activeTab.indexOf("file:") === 0) {
      const idx = Number(activeTab.slice(5));
      if (!Number.isInteger(idx) || idx < 0 || idx >= files.length) activeTab = defaultTab;
    } else if (activeTab === "text" && !text && files.length) {
      activeTab = "file:0";
    }

    const showTextAsTab = files.length > 0 && text.length > 420;
    const tabsHtml = (files.length > 1 || showTextAsTab)
      ? `<div class="hw-doc-tabs" role="tablist" aria-label="Вложения работы">
          ${files.map((f, idx) => {
            const tabKey = `file:${idx}`;
            const on = activeTab === tabKey;
            const ext = (fileExtLower(f) || "ФАЙЛ").toUpperCase();
            return `<button type="button" class="hw-doc-tab${on ? " is-on" : ""}" data-a="hw-file-tab" data-sub="${esc(sub.id)}" data-tab="${esc(tabKey)}" aria-selected="${on}">
              <span class="hw-ext-mini">${esc(ext)}</span>
              <span>${esc(String(f.name || f.originalName || `Файл ${idx + 1}`))}</span>
            </button>`;
          }).join("")}
          ${showTextAsTab ? `<button type="button" class="hw-doc-tab${activeTab === "text" ? " is-on" : ""}" data-a="hw-file-tab" data-sub="${esc(sub.id)}" data-tab="text" aria-selected="${activeTab === "text"}">Текст ответа</button>` : ""}
        </div>`
      : "";

    let activeFile = null;
    if (activeTab.indexOf("file:") === 0) {
      const idx = Number(activeTab.slice(5));
      activeFile = files[idx] || null;
    }

    let toolbarHtml = "";
    let stageHtml = "";
    let scrollClass = "";

    if (activeFile) {
      const fname = String(activeFile.name || activeFile.originalName || "файл");
      const rawUrl = String(activeFile.url || "").trim();
      const dlUrl = buildFileDownloadUrl(rawUrl, fname);
      const sizeTag = activeFile.sizeLabel || formatSizeRu(activeFile.sizeBytes);
      const cat = fileCategory(activeFile);
      const extLabel = (fileExtLower(activeFile) || "ФАЙЛ").toUpperCase();
      const rot = rawUrl ? (Number(state.imgRotateByUrl[rawUrl]) || 0) : 0;
      const isFitPage = state.viewerFit !== "width";
      const viewerZoom = normalizeZoom(state.viewerZoom);
      const canOpenInTab = Boolean(rawUrl && (cat === "image" || cat === "pdf"));

      let pv = null;
      if (cat === "pdf" && rawUrl) {
        ensureDocPreview(rawUrl);
        pv = state.docPreviews[rawUrl];
      }
      const hasPdfPages = Boolean(pv && !pv.loading && pv.kind === "pdf_pages" && Array.isArray(pv.pages) && pv.pages.length);
      if (cat === "image" || cat === "pdf") {
        scrollClass = `${isFitPage ? "is-fit-page" : "is-fit-width"}${viewerZoom !== DEFAULT_ZOOM ? " is-zoomed" : ""}`;
      }

      toolbarHtml = `<div class="hw-viewer-bar">
        <div class="hw-viewer-filemeta">
          <span class="hw-ext-pill">${esc(extLabel)}</span>
          <span class="hw-viewer-fname">${esc(fname)}</span>
          ${sizeTag ? `<span class="small muted tabular-nums">${esc(sizeTag)}</span>` : ""}
        </div>
        <div class="hw-viewer-tools">
          ${(cat === "image" || cat === "pdf") ? renderZoomControlHTML(viewerZoom, "viewer", false) : ""}
          ${(cat === "image" || cat === "pdf") ? `<button type="button" class="btn ghost sm" data-a="hw-viewer-fit-toggle" title="${isFitPage ? "Растянуть по ширине для крупного чтения" : "Уместить всю страницу целиком"}">${isFitPage ? "По ширине" : "Вся страница"}</button>` : ""}
          ${cat === "image" && rawUrl ? `<button type="button" class="btn ghost sm" data-a="hw-img-rotate" data-url="${esc(rawUrl)}" title="Повернуть скан на 90°">${icon("repeat")}<span>Повернуть</span></button>` : ""}
          ${cat === "image" && rawUrl ? `<button type="button" class="btn ghost sm" data-a="hw-img-lightbox" data-url="${esc(rawUrl)}" data-name="${esc(fname)}" title="Открыть крупнее">${icon("eye")}<span>Крупнее</span></button>` : ""}
          ${hasPdfPages ? `<button type="button" class="btn ghost sm" data-a="hw-img-lightbox" data-url="${esc(pv.pages[0])}" data-name="${esc(fname)}" title="Открыть крупнее">${icon("eye")}<span>Крупнее</span></button>` : ""}
          ${canOpenInTab ? `<a class="btn ghost sm" href="${esc(rawUrl)}" target="_blank" rel="noopener">Открыть</a>` : ""}
          ${dlUrl ? `<a class="btn ghost sm" href="${esc(dlUrl)}" download="${esc(fname)}">${icon("download")}<span>Скачать</span></a>` : ""}
        </div>
      </div>`;

      if (cat === "image" && rawUrl) {
        const rotatedSideways = rot === 90 || rot === 270;
        stageHtml = `<div class="hw-img-stage${rotatedSideways ? " is-sideways" : ""}"${viewerZoom !== DEFAULT_ZOOM ? ` style="width: ${viewerZoom}%;"` : ""}>
          <img class="hw-scan-img" src="${esc(rawUrl)}" alt="${esc(fname)}" style="transform: rotate(${rot}deg);" data-a="hw-img-lightbox" data-url="${esc(rawUrl)}" data-name="${esc(fname)}">
        </div>`;
      } else if (cat === "pdf" && rawUrl) {
        if (!pv || pv.loading) {
          stageHtml = `<div class="hw-doc-paper hw-doc-loading">Готовим предпросмотр PDF…</div>`;
        } else if (hasPdfPages) {
          stageHtml = `<div class="hw-pdf-pages">
            ${pv.pages.map((pgUrl, idx) => `<div class="hw-pdf-page-card"${viewerZoom !== DEFAULT_ZOOM ? ` style="width: ${viewerZoom}%;"` : ""}>
              ${pv.pages.length > 1 ? `<div class="hw-pdf-page-num tabular-nums">Стр. ${idx + 1} / ${pv.pages.length}</div>` : ""}
              <img class="hw-pdf-page-img" src="${esc(pgUrl)}" alt="${esc(fname)} — страница ${idx + 1}" data-a="hw-img-lightbox" data-url="${esc(pgUrl)}" data-name="${esc(fname)} · стр. ${idx + 1}">
            </div>`).join("")}
          </div>`;
        } else {
          stageHtml = `<div class="hw-doc-fallback">
            <span class="hw-ext-pill is-lg">PDF</span>
            <b>${esc(fname)}</b>
            ${sizeTag ? `<span class="small muted">${esc(sizeTag)}</span>` : ""}
            <div class="hw-viewer-tools">
              <a class="btn sm" href="${esc(rawUrl)}" target="_blank" rel="noopener">Открыть PDF</a>
              ${dlUrl ? `<a class="btn ghost sm" href="${esc(dlUrl)}" download="${esc(fname)}">${icon("download")}<span>Скачать</span></a>` : ""}
            </div>
          </div>`;
        }
      } else if (cat === "docx") {
        stageHtml = renderDocxPreviewHTML(activeFile, rawUrl);
      } else if (cat === "text" && rawUrl) {
        ensureDocPreview(rawUrl);
        const textPv = state.docPreviews[rawUrl];
        if (!textPv || textPv.loading) {
          stageHtml = `<div class="hw-doc-paper hw-doc-loading">Загружаем текст файла…</div>`;
        } else if (textPv.text) {
          stageHtml = renderProseHTML(textPv.text);
        } else {
          stageHtml = `<div class="hw-doc-fallback"><b>${esc(fname)}</b><span class="small muted">Файл готов к скачиванию</span></div>`;
        }
      } else {
        stageHtml = `<div class="hw-doc-fallback">
          <span class="hw-ext-pill is-lg">${esc(extLabel)}</span>
          <b>${esc(fname)}</b>
          ${sizeTag ? `<span class="small muted">${esc(sizeTag)}</span>` : ""}
          ${dlUrl ? `<a class="btn sm" href="${esc(dlUrl)}" download="${esc(fname)}">${icon("download")}<span>Скачать файл</span></a>` : ""}
        </div>`;
      }
    } else {
      stageHtml = renderProseHTML(text);
    }

    const noteBannerHtml = (activeFile && text && !showTextAsTab)
      ? `<div class="hw-student-note"><span class="hw-note-lbl">Комментарий ученика:</span> ${esc(text)}</div>`
      : "";

    const pinnedInner = `${noteBannerHtml}${tabsHtml}${toolbarHtml}`;
    const pinnedTopHtml = pinnedInner ? `<div class="hw-viewer-top">${pinnedInner}</div>` : "";
    return { pinnedTopHtml, stageHtml, scrollClass };
  }

  function viewHomeworkReview() {
    ensureLoaded();
    const all = state.submissions;
    const stats = state.stats || computeLocalStats(all);
    const opts = uniqueOptions();
    const items = filteredSubmissions();
    const sub = activeSubmission(items);
    const pendingTotal = Number(stats.pending || 0) + Number(stats.needsRevision || 0);

    const hasDropdownOrSearchFilter = (
      state.filterGroup !== "all" ||
      state.filterSubject !== "all" ||
      state.filterAssignment !== "all" ||
      String(state.searchQ || "").trim() !== ""
    );
    const hasAnyFilter = state.filterStatus !== "all" || hasDropdownOrSearchFilter;

    const topbarHtml = `<header class="hw-topbar">
      <div class="hw-top-left">
        <h1 class="h1 hw-h1">Проверка</h1>
        <span class="hw-pending-badge ${pendingTotal > 0 ? "is-warn" : "is-ok"} tabular-nums">${pendingTotal > 0 ? `${esc(String(pendingTotal))} ждут` : "Все проверены"}</span>
      </div>
      <div class="hw-top-btns">
        <button type="button" class="icon-btn hw-refresh-btn" data-a="hw-refresh" title="Обновить список" aria-label="Обновить список">${REFRESH_SVG}</button>
        <button type="button" class="btn sm hw-add-btn" data-a="hw-add-toggle">${icon("plus")}<span class="hw-add-lbl-full">Добавить работу</span><span class="hw-add-lbl-short">Добавить</span></button>
      </div>
    </header>`;

    const statusTabs = [
      { id: "all", label: "Все", count: all.length },
      { id: "pending", label: "Ждут", count: Number(stats.pending || 0) },
      { id: "needs_revision", label: "Доработка", count: Number(stats.needsRevision || 0) },
      { id: "checked", label: "Проверено", count: Number(stats.checked || 0) }
    ];

    const renderFilterSelectHTML = ({ key, id, ariaLabel, allLabel, value, items, align }) => {
      const isFiltered = value !== "all";
      const isOpen = state.openFilterMenu === key;
      const curLabel = isFiltered ? value : allLabel;
      const allOpts = [{ val: "all", label: allLabel }].concat(items.map((x) => ({ val: x, label: x })));
      const okIcon = icon("check");
      return `<div class="hw-select-wrap${isFiltered ? " is-filtered" : ""}${isOpen ? " is-open" : ""}${align ? ` is-align-${align}` : ""}">
        <button type="button" id="${esc(id)}" class="hw-ctrl hw-select-btn${isFiltered ? " is-filtered" : ""}" data-a="hw-select-toggle" data-menu="${esc(key)}" aria-haspopup="listbox" aria-expanded="${isOpen}" aria-label="${esc(ariaLabel)}">
          <span class="hw-select-lbl">${esc(curLabel)}</span>
          ${SELECT_CHEV_SVG}
        </button>
        ${isOpen ? `<div class="hh-select-menu hw-select-menu" role="listbox" aria-label="${esc(ariaLabel)}">
          ${allOpts.map((o) => {
            const on = o.val === value;
            return `<button type="button" class="hh-select-item${on ? " on" : ""}" role="option" aria-selected="${on}" data-a="hw-select-pick" data-menu="${esc(key)}" data-val="${esc(o.val)}">
              <span class="hw-select-opt-lbl">${esc(o.label)}</span>
              ${on ? `<span class="hw-select-opt-ok" aria-hidden="true">${okIcon}</span>` : ""}
            </button>`;
          }).join("")}
        </div>` : ""}
      </div>`;
    };

    const filterBarHtml = `<div class="hw-filter-bar" aria-label="Поиск и фильтры">
      <div class="hw-search-box">
        <span class="hw-search-ico" aria-hidden="true">${icon("search")}</span>
        <input id="hw-search-q" class="input hw-ctrl" type="search" autocomplete="off" placeholder="Поиск: ученик, задание, файл..." value="${esc(state.searchQ)}" data-hw-input="search">
      </div>
      <div class="hw-select-row">
        ${renderFilterSelectHTML({ key: "group", id: "hw-filter-group", ariaLabel: "Группа", allLabel: "Все группы", value: state.filterGroup, items: opts.groups, align: "left" })}
        ${renderFilterSelectHTML({ key: "subject", id: "hw-filter-subject", ariaLabel: "Предмет", allLabel: "Все предметы", value: state.filterSubject, items: opts.subjects, align: "center" })}
        ${renderFilterSelectHTML({ key: "assignment", id: "hw-filter-assignment", ariaLabel: "Задание", allLabel: "Все задания", value: state.filterAssignment, items: opts.assignments, align: "right" })}
      </div>
      <div class="hw-seg" role="tablist" aria-label="Статус проверки">
        ${statusTabs.map((t) => `<button type="button" class="hw-seg-btn${state.filterStatus === t.id ? " is-on" : ""}" data-a="hw-filter-status" data-status="${esc(t.id)}" aria-pressed="${state.filterStatus === t.id}"><span>${esc(t.label)}</span><span class="hw-seg-cnt tabular-nums">${esc(String(t.count))}</span></button>`).join("")}
      </div>
      ${hasDropdownOrSearchFilter ? `<button type="button" class="btn ghost sm hw-reset-btn" data-a="hw-filters-reset" title="Сбросить фильтры">Сбросить</button>` : ""}
    </div>`;

    const listPaneHtml = `<aside class="hw-list-pane${state.mobileDetailOpen ? " is-mobile-hidden" : ""}" aria-label="Очередь работ">
      <div class="hw-rows">
        ${state.loading && !all.length ? `<div class="hw-empty-state">Загружаем работы…</div>` : ""}
        ${!state.loading && !items.length ? `<div class="hw-empty-state"><b>Работ по фильтру нет</b><span class="small muted">Измените параметры поиска или сбросьте фильтры.</span></div>` : ""}
        ${items.map((item) => {
          const isCur = sub && item.id === sub.id;
          const gm = gradeMeta(item);
          return `<button type="button" class="hw-row${isCur ? " is-cur" : ""}" data-a="hw-sub-pick" data-id="${esc(item.id)}" aria-current="${isCur ? "true" : "false"}">
            <div class="hw-row-top">
              <span class="hw-dot ${gm.cls}" aria-hidden="true"></span>
              <span class="hw-row-name">${esc(item.studentName)}</span>
              ${item.groupName ? `<span class="hw-group-tag">${esc(item.groupName)}</span>` : ""}
            </div>
            <div class="hw-row-task">${esc(item.assignmentTitle)}</div>
            <div class="hw-row-foot">
              <span class="hw-row-subj">${esc(getSubject(item))}</span>
              <span class="hw-row-pills">
                <span class="hw-file-kind">${esc(summarizeFilesPill(item))}</span>
                ${gm.id ? `<span class="hw-mini-grade ${gm.cls}">${esc(gm.shortLabel)}</span>` : `<span class="hw-row-date tabular-nums">${esc(formatDateRu(item.submittedAt))}</span>`}
              </span>
            </div>
          </button>`;
        }).join("")}
      </div>
    </aside>`;

    const queueToggleBtn = state.queueCollapsed
      ? `<button type="button" class="btn ghost sm hw-queue-toggle is-collapsed" data-a="hw-queue-toggle" aria-pressed="true" aria-label="Показать список учеников" title="Показать список учеников">${SIDEBAR_PANEL_SVG}<span>Список (${items.length})</span></button>`
      : `<button type="button" class="icon-btn hw-queue-toggle" data-a="hw-queue-toggle" aria-pressed="false" aria-label="Свернуть список учеников" title="Свернуть список учеников">${SIDEBAR_PANEL_SVG}</button>`;

    let canvasPaneHtml = "";
    if (!sub) {
      canvasPaneHtml = `<section class="hw-canvas-pane hw-empty-canvas${state.mobileDetailOpen ? " is-mobile-open" : ""}">
        <div class="hw-empty-inner">
          ${state.queueCollapsed ? queueToggleBtn : ""}
          <b>Нет выбранной работы</b>
          <span class="small muted">${hasAnyFilter ? "Сбросьте фильтры, чтобы увидеть очередь." : "Нажмите «+ Добавить работу», чтобы загрузить работу вручную."}</span>
        </div>
      </section>`;
    } else {
      const draft = ensureDraftForSub(sub);
      const gm = gradeMeta(sub);
      const curIdx = items.findIndex((x) => x.id === sub.id);
      const hasNext = curIdx >= 0 && curIdx < items.length - 1;
      const viewer = buildViewerParts(sub);
      const promptHtml = (state.promptOpen && sub.assignmentPrompt)
        ? `<div class="hw-prompt-box" role="region" aria-label="Условие задания">
            <div class="hw-prompt-meta">Формат: ${esc(sub.deliverableFormat || "Любой файл")}${sub.deadline ? " · Срок: " + esc(formatDateRu(sub.deadline)) : ""}</div>
            <div class="hw-prompt-text">${esc(sub.assignmentPrompt)}</div>
          </div>`
        : "";

      canvasPaneHtml = `<section class="hw-canvas-pane${state.mobileDetailOpen ? " is-mobile-open" : ""}" aria-label="Карточка проверки">
        <div class="hw-canvas-head">
          <div class="hw-canvas-who">
            <button type="button" class="icon-btn hw-mobile-back" data-a="hw-mobile-back" aria-label="К списку работ">${icon("back")}</button>
            ${queueToggleBtn}
            <span class="hw-avatar">${esc(initials(sub.studentName))}</span>
            <div class="hw-canvas-meta">
              <div class="hw-canvas-name-row">
                <b class="hw-canvas-student">${esc(sub.studentName)}</b>
                ${sub.groupName ? `<span class="hw-group-tag">${esc(sub.groupName)}</span>` : ""}
                <span class="hw-status-badge ${gm.cls}">${esc(gm.label)}</span>
              </div>
              <div class="hw-canvas-subline">${esc(getSubject(sub))} · ${esc(sub.assignmentTitle)} · Сдано ${esc(formatDateRu(sub.submittedAt))}</div>
            </div>
          </div>
          ${sub.assignmentPrompt ? `<div class="hw-canvas-actions">
            <button type="button" class="btn ghost sm hw-prompt-btn${state.promptOpen ? " is-on" : ""}" data-a="hw-prompt-toggle" aria-expanded="${state.promptOpen ? "true" : "false"}">${icon("book")}<span>Условие</span></button>
          </div>` : ""}
        </div>

        ${promptHtml}
        ${viewer.pinnedTopHtml}

        <div class="hw-viewer-scroll${viewer.scrollClass ? " " + viewer.scrollClass : ""}">
          <div class="hw-viewer-stage">${viewer.stageHtml}</div>
        </div>

        <div class="hw-grade-dock" aria-label="Оценка преподавателя">
          <div class="hw-grade-pills" role="group" aria-label="Оценка работы">
            ${GRADES.map((g, idx) => {
              const selected = draft.grade === g.id;
              const prevGroup = idx > 0 ? GRADES[idx - 1].group : g.group;
              const sep = idx > 0 && prevGroup !== g.group ? `<span class="hw-grade-sep" aria-hidden="true"></span>` : "";
              return `${sep}<button type="button" class="hw-grade-pill ${g.tone}${selected ? " is-selected" : ""}" data-a="hw-grade-pick" data-id="${esc(sub.id)}" data-grade="${esc(g.id)}" aria-pressed="${selected}">${esc(g.label)}</button>`;
            }).join("")}
          </div>
          <div class="hw-grade-submit-row">
            <input id="hw-teacher-comment" class="input hw-comment-inp" type="text" placeholder="Комментарий ученику (необязательно)..." value="${esc(draft.teacherComment)}" data-hw-input="comment">
            <div class="hw-save-btns">
              <button type="button" class="btn sm" data-a="hw-grade-save" data-id="${esc(sub.id)}"${state.savingId === sub.id ? " disabled" : ""}>${icon("check")}<span>Сохранить</span></button>
              ${hasNext ? `<button type="button" class="btn ghost sm" data-a="hw-grade-save-next" data-id="${esc(sub.id)}"${state.savingId === sub.id ? " disabled" : ""}><span>Сохранить и далее →</span></button>` : ""}
            </div>
          </div>
        </div>
      </section>`;
    }

    const lightboxHtml = state.lightboxUrl
      ? (() => {
          const rot = Number(state.imgRotateByUrl[state.lightboxUrl]) || 0;
          const lbZoom = normalizeZoom(state.lightboxZoom);
          return `<div class="hw-lightbox" role="dialog" aria-modal="true" aria-label="Просмотр скана">
            <div class="hw-lightbox-top">
              <span class="hw-lightbox-title"><b>${esc(state.lightboxName || "Скан работы")}</b></span>
              <div class="hw-lightbox-zoom-slot">
                ${renderZoomControlHTML(lbZoom, "lightbox", true)}
              </div>
              <div class="hw-lightbox-tools">
                <button type="button" class="btn ghost sm" data-a="hw-img-rotate" data-url="${esc(state.lightboxUrl)}">${icon("repeat")}<span>Повернуть</span></button>
                <a class="btn ghost sm" href="${esc(buildFileDownloadUrl(state.lightboxUrl, state.lightboxName || "scan.png"))}" download="${esc(state.lightboxName || "scan.png")}">${icon("download")}<span>Скачать</span></a>
                <button type="button" class="icon-btn hw-lightbox-close" data-a="hw-lightbox-close" aria-label="Закрыть">${icon("close")}</button>
              </div>
            </div>
            <div class="hw-lightbox-body" data-a="hw-lightbox-close">
              <div class="hw-lightbox-canvas" data-a="hw-lightbox-noop">
                <img class="hw-lightbox-img" src="${esc(state.lightboxUrl)}" alt="${esc(state.lightboxName || "Скан")}" style="--hw-lb-zoom: ${lbZoom / 100}; transform: rotate(${rot}deg);">
              </div>
            </div>
          </div>`;
        })()
      : "";

    return `<section class="hw-root" id="hw-review-root" aria-label="Проверка работ">
      ${topbarHtml}
      ${filterBarHtml}
      ${state.error ? `<div class="hw-error-banner">${esc(state.error)}</div>` : ""}
      ${renderAddPanelHTML()}
      <div class="hw-sheet${state.queueCollapsed ? " is-queue-collapsed" : ""}">
        ${listPaneHtml}
        ${canvasPaneHtml}
      </div>
      ${lightboxHtml}
    </section>`;
  }

  function handleInput(el) {
    if (!el || !el.dataset || !el.dataset.hwInput) return false;
    const key = el.dataset.hwInput;
    const val = el.value;
    if (key === "search") { state.searchQ = val; render(); return true; }
    if (key === "filterGroup") { state.filterGroup = val || "all"; render(); return true; }
    if (key === "filterSubject") { state.filterSubject = val || "all"; state.filterAssignment = "all"; render(); return true; }
    if (key === "filterAssignment") { state.filterAssignment = val || "all"; render(); return true; }
    if (key === "newStudent") {
      state.newWork.studentName = val;
      state.openAddCombo = "student";
      scheduleDirectorySearch(val);
      render();
      return true;
    }
    if (key === "newGroup") {
      state.newWork.groupName = val;
      state.openAddCombo = "group";
      scheduleDirectorySearch(val);
      render();
      return true;
    }
    if (key === "newSubject") {
      state.newWork.subject = val;
      state.openAddCombo = "subject";
      scheduleDirectorySearch(val);
      render();
      return true;
    }
    if (key === "newTitle") {
      state.newWork.assignmentTitle = val;
      state.openAddCombo = "title";
      scheduleDirectorySearch(val);
      render();
      return true;
    }
    if (key === "newText") { state.newWork.submissionText = val; return true; }

    const sub = activeSubmission();
    if (!sub) return false;
    const draft = ensureDraftForSub(sub);
    if (key === "comment") {
      draft.teacherComment = val;
      return true;
    }
    return false;
  }

  function handleFileInput(el) {
    if (!el || !el.dataset || el.dataset.hwUpload !== "1") return false;
    const files = Array.from(el.files || []);
    try { el.value = ""; } catch (e) { /* игнор */ }
    if (files.length) handleNewWorkFiles(files);
    return true;
  }

  let lightboxKeyBound = false;

  function registerActions(ACTIONS) {
    if (!lightboxKeyBound && typeof document !== "undefined" && typeof document.addEventListener === "function") {
      lightboxKeyBound = true;
      document.addEventListener("keydown", (e) => {
        if (!e) return;
        const tgt = e.target;
        const inInput = Boolean(tgt && typeof tgt.closest === "function" && tgt.closest("input, textarea, select, [contenteditable='true']"));
        if (e.key === "Escape") {
          if (state.openZoomMenu) {
            state.openZoomMenu = "";
            render();
          } else if (state.lightboxUrl) {
            state.lightboxUrl = "";
            state.lightboxName = "";
            state.lightboxZoom = DEFAULT_ZOOM;
            state.openZoomMenu = "";
            render();
          } else if (state.openAddCombo) {
            state.openAddCombo = "";
            render();
          } else if (state.openFilterMenu) {
            state.openFilterMenu = "";
            render();
          }
          return;
        }
        if (state.lightboxUrl && !inInput && !e.ctrlKey && !e.metaKey && !e.altKey) {
          if (e.key === "+" || e.key === "=") {
            if (typeof e.preventDefault === "function") e.preventDefault();
            state.lightboxZoom = stepZoom(state.lightboxZoom, 1);
            state.openZoomMenu = "";
            render();
          } else if (e.key === "-" || e.key === "_") {
            if (typeof e.preventDefault === "function") e.preventDefault();
            state.lightboxZoom = stepZoom(state.lightboxZoom, -1);
            state.openZoomMenu = "";
            render();
          } else if (e.key === "0") {
            if (typeof e.preventDefault === "function") e.preventDefault();
            state.lightboxZoom = DEFAULT_ZOOM;
            state.openZoomMenu = "";
            render();
          }
        }
      });
      document.addEventListener("focusin", (e) => {
        const tgt = e && e.target;
        const comboKind = tgt && tgt.dataset && tgt.dataset.hwCombo;
        if (comboKind) {
          ensureDirectoryLoaded();
          if (state.openAddCombo !== comboKind) {
            state.openAddCombo = comboKind;
            render();
          }
        }
      });
      document.addEventListener("click", (e) => {
        const tgt = e && e.target;
        let dirty = false;
        if (state.openAddCombo) {
          if (!tgt || typeof tgt.closest !== "function" || !tgt.closest(".hw-combo")) {
            state.openAddCombo = "";
            dirty = true;
          }
        }
        if (state.openZoomMenu) {
          let keepZoom = false;
          if (tgt && typeof tgt.closest === "function") {
            if (tgt.closest(".hw-zoom-ctrl")) keepZoom = true;
            const actEl = tgt.closest("[data-a]");
            if (actEl && actEl.dataset && (actEl.dataset.a === "hw-zoom-menu-toggle" || actEl.dataset.a === "hw-zoom-set")) {
              keepZoom = true;
            }
          }
          if (!keepZoom) {
            state.openZoomMenu = "";
            dirty = true;
          }
        }
        if (state.openFilterMenu) {
          let keepFilter = false;
          if (tgt && typeof tgt.closest === "function") {
            if (tgt.closest(".hw-select-wrap")) keepFilter = true;
            const actEl = tgt.closest("[data-a]");
            if (actEl && actEl.dataset && (actEl.dataset.a === "hw-select-toggle" || actEl.dataset.a === "hw-select-pick")) {
              keepFilter = true;
            }
          }
          if (!keepFilter) {
            state.openFilterMenu = "";
            dirty = true;
          }
        }
        if (dirty) render();
      });
    }
    ACTIONS["hw-refresh"] = () => {
      state.docPreviews = {};
      state.dirLoaded = false;
      loadSubmissions(true);
    };
    ACTIONS["hw-add-toggle"] = () => {
      state.addOpen = !state.addOpen;
      state.openAddCombo = "";
      if (state.addOpen) ensureDirectoryLoaded();
      render();
    };
    ACTIONS["hw-add-pick-student"] = (el) => {
      const d = (el && el.dataset) || {};
      if (d.name) state.newWork.studentName = d.name;
      if (d.group && !String(state.newWork.groupName || "").trim()) state.newWork.groupName = d.group;
      if (d.subject && !String(state.newWork.subject || "").trim()) state.newWork.subject = d.subject;
      state.openAddCombo = "";
      render();
    };
    ACTIONS["hw-add-pick-group"] = (el) => {
      const val = String((el && el.dataset && el.dataset.val) || "");
      if (val) state.newWork.groupName = val;
      state.openAddCombo = "";
      render();
    };
    ACTIONS["hw-add-pick-subject"] = (el) => {
      const val = String((el && el.dataset && el.dataset.val) || "");
      if (val) state.newWork.subject = val;
      state.openAddCombo = "";
      render();
    };
    ACTIONS["hw-add-pick-title"] = (el) => {
      const d = (el && el.dataset) || {};
      if (d.val) state.newWork.assignmentTitle = d.val;
      if (d.subject && !String(state.newWork.subject || "").trim()) state.newWork.subject = d.subject;
      state.openAddCombo = "";
      render();
    };
    ACTIONS["hw-add-file-pick"] = () => {
      if (typeof document === "undefined" || typeof document.getElementById !== "function") return;
      const inp = document.getElementById("hw-add-file-input");
      if (inp && typeof inp.click === "function") inp.click();
    };
    ACTIONS["hw-add-file-del"] = (el) => {
      const idx = Number(el && el.dataset && el.dataset.idx);
      if (Number.isInteger(idx) && idx >= 0 && idx < state.newWork.files.length) {
        state.newWork.files.splice(idx, 1);
        render();
      }
    };
    ACTIONS["hw-add-submit"] = () => submitNewWork();
    ACTIONS["hw-select-toggle"] = (el) => {
      const m = String((el && el.dataset && el.dataset.menu) || "");
      state.openFilterMenu = state.openFilterMenu === m ? "" : m;
      render();
    };
    ACTIONS["hw-select-pick"] = (el) => {
      const m = String((el && el.dataset && el.dataset.menu) || "");
      const v = String((el && el.dataset && el.dataset.val) || "all");
      if (m === "group") state.filterGroup = v || "all";
      else if (m === "subject") { state.filterSubject = v || "all"; state.filterAssignment = "all"; }
      else if (m === "assignment") state.filterAssignment = v || "all";
      state.openFilterMenu = "";
      render();
    };
    ACTIONS["hw-filter-status"] = (el) => {
      state.filterStatus = (el && el.dataset && el.dataset.status) || "all";
      state.openFilterMenu = "";
      render();
    };
    ACTIONS["hw-filters-reset"] = () => {
      state.filterStatus = "all";
      state.filterGroup = "all";
      state.filterSubject = "all";
      state.filterAssignment = "all";
      state.openFilterMenu = "";
      state.searchQ = "";
      render();
    };
    ACTIONS["hw-sub-pick"] = (el) => {
      const id = String((el && el.dataset && el.dataset.id) || "");
      if (!id) return;
      state.selectedId = id;
      state.promptOpen = false;
      state.mobileDetailOpen = true;
      state.viewerZoom = DEFAULT_ZOOM;
      state.openZoomMenu = "";
      render();
    };
    ACTIONS["hw-mobile-back"] = () => {
      state.mobileDetailOpen = false;
      render();
    };
    ACTIONS["hw-queue-toggle"] = () => {
      state.queueCollapsed = !state.queueCollapsed;
      writeQueueCollapsed(state.queueCollapsed);
      render();
    };
    ACTIONS["hw-viewer-fit-toggle"] = () => {
      state.viewerFit = state.viewerFit === "width" ? "page" : "width";
      state.viewerZoom = DEFAULT_ZOOM;
      state.openZoomMenu = "";
      render();
    };
    ACTIONS["hw-nav-prev"] = () => {
      const items = filteredSubmissions();
      const idx = items.findIndex((x) => x.id === state.selectedId);
      if (idx > 0) {
        state.selectedId = items[idx - 1].id;
        state.promptOpen = false;
        state.viewerZoom = DEFAULT_ZOOM;
        state.openZoomMenu = "";
        render();
      }
    };
    ACTIONS["hw-nav-next"] = () => {
      const items = filteredSubmissions();
      const idx = items.findIndex((x) => x.id === state.selectedId);
      if (idx >= 0 && idx < items.length - 1) {
        state.selectedId = items[idx + 1].id;
        state.promptOpen = false;
        state.viewerZoom = DEFAULT_ZOOM;
        state.openZoomMenu = "";
        render();
      }
    };
    ACTIONS["hw-prompt-toggle"] = () => {
      state.promptOpen = !state.promptOpen;
      render();
    };
    ACTIONS["hw-file-tab"] = (el) => {
      const sid = String((el && el.dataset && el.dataset.sub) || state.selectedId || "");
      const tab = String((el && el.dataset && el.dataset.tab) || "file:0");
      if (!sid) return;
      state.activeTabBySub[sid] = tab;
      state.viewerZoom = DEFAULT_ZOOM;
      state.openZoomMenu = "";
      render();
    };
    ACTIONS["hw-img-rotate"] = (el) => {
      const u = String((el && el.dataset && el.dataset.url) || "").trim();
      if (!u) return;
      const cur = Number(state.imgRotateByUrl[u]) || 0;
      state.imgRotateByUrl[u] = (cur + 90) % 360;
      render();
    };
    ACTIONS["hw-img-lightbox"] = (el) => {
      const u = String((el && el.dataset && el.dataset.url) || "").trim();
      if (!u) return;
      state.lightboxUrl = u;
      state.lightboxName = String((el && el.dataset && el.dataset.name) || "Скан работы");
      state.lightboxZoom = DEFAULT_ZOOM;
      state.openZoomMenu = "";
      render();
    };
    ACTIONS["hw-lightbox-close"] = () => {
      state.lightboxUrl = "";
      state.lightboxName = "";
      state.lightboxZoom = DEFAULT_ZOOM;
      state.openZoomMenu = "";
      render();
    };
    ACTIONS["hw-lightbox-noop"] = () => {
      if (state.openZoomMenu) {
        state.openZoomMenu = "";
        render();
      }
    };
    function setTargetZoom(target, nextZoom) {
      const z = normalizeZoom(nextZoom);
      if (target === "lightbox") {
        state.lightboxZoom = z;
      } else {
        state.viewerZoom = z;
        if (z !== DEFAULT_ZOOM) state.viewerFit = "width";
      }
    }
    ACTIONS["hw-zoom-in"] = (el) => {
      const target = (el && el.dataset && el.dataset.target) || "viewer";
      const cur = target === "lightbox" ? state.lightboxZoom : state.viewerZoom;
      setTargetZoom(target, stepZoom(cur, 1));
      state.openZoomMenu = "";
      render();
    };
    ACTIONS["hw-zoom-out"] = (el) => {
      const target = (el && el.dataset && el.dataset.target) || "viewer";
      const cur = target === "lightbox" ? state.lightboxZoom : state.viewerZoom;
      setTargetZoom(target, stepZoom(cur, -1));
      state.openZoomMenu = "";
      render();
    };
    ACTIONS["hw-zoom-menu-toggle"] = (el) => {
      const target = (el && el.dataset && el.dataset.target) || "viewer";
      state.openZoomMenu = state.openZoomMenu === target ? "" : target;
      render();
    };
    ACTIONS["hw-zoom-set"] = (el) => {
      const target = (el && el.dataset && el.dataset.target) || "viewer";
      const z = Number(el && el.dataset && el.dataset.zoom);
      setTargetZoom(target, z);
      state.openZoomMenu = "";
      render();
    };
    ACTIONS["hw-grade-pick"] = (el) => {
      const id = String((el && el.dataset && el.dataset.id) || state.selectedId || "");
      const gId = String((el && el.dataset && el.dataset.grade) || "").trim().toLowerCase();
      const sub = state.submissions.find((x) => x.id === id);
      if (!sub || !GRADE_MAP[gId]) return;
      const draft = ensureDraftForSub(sub);
      draft.grade = gId;
      render();
    };
    ACTIONS["hw-grade-save"] = (el) => {
      const id = String((el && el.dataset && el.dataset.id) || state.selectedId || "");
      if (id) saveGrade(id, false);
    };
    ACTIONS["hw-grade-save-next"] = (el) => {
      const id = String((el && el.dataset && el.dataset.id) || state.selectedId || "");
      if (id) saveGrade(id, true);
    };
    ACTIONS["hw-sub-delete"] = (el) => {
      const id = String((el && el.dataset && el.dataset.id) || state.selectedId || "");
      if (id) deleteSubmission(id);
    };
  }

  function configure(ctx) {
    appCtx = Object.assign(appCtx, ctx || {});
  }

  EGE.views = EGE.views || {};
  EGE.views.homeworkReview = {
    configure,
    registerActions,
    viewHomeworkReview,
    handleInput,
    handleFileInput,
    pendingCount,
    ensureLoaded,
    loadSubmissions,
    GRADES,
    _state: state
  };
})();
