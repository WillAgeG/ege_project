/* UX/UI модуль серверных cron-расписаний и фоновых задач ИИ-помощника. */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : window;
  const EGE = (root.EGE = root.EGE || {});
  const TA = (EGE._ta = EGE._ta || {});

  const { esc, uiIcon, apiCall, notify, renderApp, refreshState, switchMainMode } = TA;
  const state = TA.state;

  const DEFAULT_PRESETS = [
    { id: "weekdays_0830", label: "Будни в 08:30", kind: "cron", cronExpr: "30 8 * * 1-5", tzName: "Asia/Yakutsk" },
    { id: "monday_0900", label: "Пн в 09:00", kind: "cron", cronExpr: "0 9 * * 1", tzName: "Asia/Yakutsk" },
    { id: "daily_1900", label: "Ежедневно в 19:00", kind: "cron", cronExpr: "0 19 * * *", tzName: "Asia/Yakutsk" },
    { id: "hourly", label: "Каждый час", kind: "cron", cronExpr: "0 * * * *", tzName: "Asia/Yakutsk" },
    { id: "once_15m", label: "Через 15 мин", kind: "once", delayMinutes: 15, tzName: "Asia/Yakutsk" },
    { id: "once_60m", label: "Через 1 час", kind: "once", delayMinutes: 60, tzName: "Asia/Yakutsk" }
  ];

  const DEFAULT_TEMPLATES = [
    {
      id: "tpl-morning-digest",
      title: "Утренняя сводка пар и ДЗ",
      description: "По будням перед началом занятий собирает пары дня, дедлайны и задачи.",
      kind: "cron",
      cronExpr: "30 8 * * 1-5",
      tzName: "Asia/Yakutsk",
      prompt: "Собери короткую утреннюю сводку на сегодня: какие пары по расписанию, какие задания и черновики требуют внимания, и выдели 3 главных шага на день."
    },
    {
      id: "tpl-weekly-report",
      title: "Еженедельный отчёт по курсам",
      description: "Каждый понедельник формирует обзор тем недели и план работы с группами.",
      kind: "cron",
      cronExpr: "0 9 * * 1",
      tzName: "Asia/Yakutsk",
      prompt: "Подготовь еженедельный обзор на ближайшую неделю по расписанию и материалам курсов: список ключевых тем, групп и рекомендации по дедлайнам."
    }
  ];

  const DEFAULT_TIMEZONES = [
    { id: "Asia/Yakutsk", label: "Якутск (UTC+9)" },
    { id: "Europe/Moscow", label: "Москва (UTC+3)" },
    { id: "Asia/Vladivostok", label: "Владивосток (UTC+10)" },
    { id: "Asia/Yekaterinburg", label: "Екатеринбург (UTC+5)" },
    { id: "Asia/Novosibirsk", label: "Новосибирск (UTC+7)" },
    { id: "UTC", label: "UTC+0" }
  ];

  function defaultAutoForm() {
    return {
      title: "",
      prompt: "",
      kind: "cron",
      cronExpr: "30 8 * * 1-5",
      delayMinutes: "15",
      tzName: "Asia/Yakutsk",
      projectId: ""
    };
  }

  function defaultAutoJobForm() {
    return {
      title: "",
      prompt: "",
      projectId: ""
    };
  }

  function defaultAutomationsData() {
    return {
      schedules: [],
      jobs: [],
      summary: { activeSchedules: 0, totalSchedules: 0, runningJobs: 0, completedJobs: 0, failedJobs: 0, totalJobs: 0 },
      presets: DEFAULT_PRESETS,
      starterTemplates: DEFAULT_TEMPLATES,
      timezones: DEFAULT_TIMEZONES
    };
  }

  function ensureAutoState() {
    if (typeof state.autoModalOpen !== "boolean") state.autoModalOpen = false;
    if (state.autoTab !== "jobs" && state.autoTab !== "schedules") state.autoTab = "schedules";
    if (typeof state.autoLoading !== "boolean") state.autoLoading = false;
    if (typeof state.autoError !== "string") state.autoError = "";
    if (typeof state.autoBusyId !== "string") state.autoBusyId = "";
    if (typeof state.autoFormOpen !== "boolean") state.autoFormOpen = false;
    if (typeof state.autoEditId !== "string") state.autoEditId = "";
    if (!state.autoForm || typeof state.autoForm !== "object") state.autoForm = defaultAutoForm();
    if (!state.autoJobForm || typeof state.autoJobForm !== "object") state.autoJobForm = defaultAutoJobForm();
    if (typeof state.autoExpandedJobId !== "string") state.autoExpandedJobId = "";
    if (!state.automations || typeof state.automations !== "object") {
      state.automations = defaultAutomationsData();
    }
    if (!state.automations.summary) {
      state.automations.summary = defaultAutomationsData().summary;
    }
  }

  ensureAutoState();

  let _pollTimer = null;

  function stopAutoPolling() {
    if (_pollTimer) {
      clearInterval(_pollTimer);
      _pollTimer = null;
    }
  }

  function syncAutoPolling() {
    ensureAutoState();
    const running = Number((state.automations.summary && state.automations.summary.runningJobs) || 0)
      || (state.automations.jobs || []).some((j) => j && (j.status === "running" || j.status === "queued"));
    if (running && (state.autoModalOpen || state.mainMode === "work")) {
      if (!_pollTimer && typeof setInterval === "function") {
        _pollTimer = setInterval(() => {
          refreshAutomations(true);
        }, 2500);
      }
    } else {
      stopAutoPolling();
    }
  }

  async function refreshAutomations(silent) {
    ensureAutoState();
    if (!silent) {
      state.autoLoading = true;
      state.autoError = "";
      renderApp();
    }
    try {
      const res = await apiCall("/api/teacher-agent/automations");
      if (res && res.ok) {
        state.automations = {
          schedules: Array.isArray(res.schedules) ? res.schedules : [],
          jobs: Array.isArray(res.jobs) ? res.jobs : [],
          summary: res.summary || defaultAutomationsData().summary,
          presets: Array.isArray(res.presets) && res.presets.length ? res.presets : DEFAULT_PRESETS,
          starterTemplates: Array.isArray(res.starterTemplates) && res.starterTemplates.length ? res.starterTemplates : DEFAULT_TEMPLATES,
          timezones: Array.isArray(res.timezones) && res.timezones.length ? res.timezones : DEFAULT_TIMEZONES
        };
        state.autoError = "";
      }
    } catch (err) {
      if (!silent) state.autoError = (err && err.message) || "Не удалось загрузить автоматизации.";
    } finally {
      state.autoLoading = false;
      syncAutoPolling();
      renderApp();
    }
  }

  function describeCronRuClient(expr) {
    const clean = String(expr || "").trim().replace(/\s+/g, " ");
    if (!clean) return "Укажите 5 полей cron: мин час день мес дн_нед";
    const parts = clean.split(" ");
    if (parts.length !== 5) return "Ожидается 5 полей: мин час день мес дн_нед";
    const [mm, hh, dom, mon, dow] = parts;
    if (clean === "* * * * *") return "Каждую минуту";
    if (/^\*\/\d+$/.test(mm) && hh === "*" && dom === "*" && mon === "*" && dow === "*") {
      return `Каждые ${mm.slice(2)} мин`;
    }
    if (/^\d{1,2}$/.test(mm) && hh === "*" && dom === "*" && mon === "*" && dow === "*") {
      return Number(mm) === 0 ? "Каждый час" : `Каждый час в :${String(Number(mm)).padStart(2, "0")}`;
    }
    if (/^\d{1,2}$/.test(mm) && /^\d{1,2}$/.test(hh) && dom === "*" && mon === "*") {
      const hhmm = `${String(Number(hh)).padStart(2, "0")}:${String(Number(mm)).padStart(2, "0")}`;
      if (dow === "*") return `Ежедневно в ${hhmm}`;
      if (dow === "1-5") return `По будням в ${hhmm}`;
      if (dow === "0,6" || dow === "6,0" || dow === "6-7") return `По выходным в ${hhmm}`;
      const dayNames = { "0": "воскресеньям", "7": "воскресеньям", "1": "понедельникам", "2": "вторникам", "3": "средам", "4": "четвергам", "5": "пятницам", "6": "субботам" };
      if (dayNames[dow]) return `По ${dayNames[dow]} в ${hhmm}`;
      return `Дни (${dow}) в ${hhmm}`;
    }
    return `Cron: ${clean}`;
  }

  function formatAutoTime(iso) {
    if (!iso) return "—";
    try {
      const dt = new Date(iso);
      if (Number.isNaN(dt.getTime())) return String(iso);
      return dt.toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
    } catch (e) {
      return String(iso);
    }
  }

  function formatAutoDuration(ms) {
    const val = Math.max(0, Number(ms) || 0);
    if (!val) return "";
    if (val < 1000) return `${val} мс`;
    const sec = Math.round(val / 1000);
    if (sec < 60) return `${sec} с`;
    const min = Math.floor(sec / 60);
    const rem = sec % 60;
    return rem ? `${min} м ${rem} с` : `${min} м`;
  }

  function svgClockBolt() {
    return '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>';
  }

  function renderAutoTriggerBtnHTML() {
    ensureAutoState();
    if (state.mainMode !== "work") return "";
    const s = state.automations.summary || {};
    const running = Number(s.runningJobs || 0);
    const active = Number(s.activeSchedules || 0);
    const totalShown = running > 0 ? running : active;
    const cls = `ta-auto-toggle-btn${state.autoModalOpen ? " is-open" : ""}${running > 0 ? " is-running" : ""}`;
    const badgeHTML = totalShown > 0
      ? `<span class="ta-auto-nav-badge${running > 0 ? " is-running" : ""}">${running > 0 ? '<span class="ta-auto-dot is-pulse"></span>' : ""}${totalShown}</span>`
      : "";
    return `<button type="button" class="${cls}" id="ta-auto-toggle" data-a="ta-auto-open" aria-expanded="${state.autoModalOpen}" title="Cron-расписания и фоновые задачи сервера">
      ${svgClockBolt()}
      <span class="ta-auto-toggle-lbl">Автоматизация</span>
      ${badgeHTML}
    </button>`;
  }

  function renderAutoChatCtaHTML(msg) {
    if (state.mainMode !== "work" || !msg || !msg.automationsChanged) return "";
    return `<div class="ta-auto-chat-cta-wrap">
      <button type="button" class="ta-auto-chat-cta" data-a="ta-auto-open">
        ${svgClockBolt()}
        <span>Открыть расписания и фоновые задачи</span>
      </button>
    </div>`;
  }

  function renderSchedulesTabHTML() {
    const schedules = state.automations.schedules || [];
    const presets = state.automations.presets || DEFAULT_PRESETS;
    const templates = state.automations.starterTemplates || DEFAULT_TEMPLATES;
    const timezones = state.automations.timezones || DEFAULT_TIMEZONES;
    const projects = (state.data && state.data.workProjects) || [];
    const f = state.autoForm || defaultAutoForm();

    const previewTxt = f.kind === "once"
      ? `Запустится один раз через ${Math.max(1, Number(f.delayMinutes) || 15)} мин`
      : describeCronRuClient(f.cronExpr);

    const formHTML = state.autoFormOpen
      ? `<form class="ta-auto-form-card" id="ta-auto-sched-form" data-f="ta-auto-sched-form">
          <div class="ta-auto-form-head">
            <b>${state.autoEditId ? "Редактирование расписания" : "Новое серверное расписание"}</b>
            <button type="button" class="ta-auto-btn" data-a="ta-auto-new-toggle">Свернуть</button>
          </div>
          <div class="ta-auto-presets" role="group" aria-label="Быстрые пресеты">
            ${presets.map((pr) => {
              const active = (f.kind === "once" && pr.kind === "once" && String(f.delayMinutes) === String(pr.delayMinutes))
                || (f.kind === "cron" && pr.kind === "cron" && String(f.cronExpr).trim() === String(pr.cronExpr).trim());
              return `<button type="button" class="ta-auto-preset-chip${active ? " is-active" : ""}" data-a="ta-auto-preset" data-preset="${esc(pr.id)}">${esc(pr.label)}</button>`;
            }).join("")}
          </div>
          <div class="ta-auto-form-grid">
            <div class="ta-auto-field">
              <label for="ta-auto-title-inp">Название</label>
              <input class="ta-auto-input" id="ta-auto-title-inp" name="title" data-ta-input="autoTitle" value="${esc(f.title)}" placeholder="Например: Утренняя сводка по ИС-21" required maxlength="140">
            </div>
            <div class="ta-auto-field">
              <label>Режим запуска</label>
              <div class="hh-seg equal" role="group" aria-label="Режим расписания">
                <button type="button" data-a="ta-auto-form-kind" data-kind="cron" aria-pressed="${f.kind !== "once"}">Регулярно (Cron)</button>
                <button type="button" data-a="ta-auto-form-kind" data-kind="once" aria-pressed="${f.kind === "once"}">Отложенно</button>
              </div>
            </div>
          </div>
          ${f.kind === "once"
            ? `<div class="ta-auto-form-grid">
                <div class="ta-auto-field">
                  <label for="ta-auto-delay-inp">Запустить через (минут)</label>
                  <input type="number" min="1" max="525600" class="ta-auto-input" id="ta-auto-delay-inp" name="delayMinutes" data-ta-input="autoDelayMinutes" value="${esc(f.delayMinutes || "15")}" required>
                </div>
                <div class="ta-auto-field">
                  <label for="ta-auto-proj-sel">Проект «Работы»</label>
                  <select class="ta-auto-select" id="ta-auto-proj-sel" name="projectId" data-ta-input="autoProjectId">
                    <option value="">Без привязки к проекту</option>
                    ${projects.map((p) => `<option value="${esc(p.id)}"${f.projectId === p.id ? " selected" : ""}>${esc(p.title)}</option>`).join("")}
                  </select>
                </div>
              </div>`
            : `<div class="ta-auto-form-grid">
                <div class="ta-auto-field">
                  <label for="ta-auto-cron-inp">Cron (мин час день мес дн_нед)</label>
                  <input class="ta-auto-input ta-auto-cron-input" id="ta-auto-cron-inp" name="cronExpr" data-ta-input="autoCronExpr" value="${esc(f.cronExpr)}" placeholder="30 8 * * 1-5" required>
                </div>
                <div class="ta-auto-field">
                  <label for="ta-auto-tz-sel">Часовой пояс</label>
                  <select class="ta-auto-select" id="ta-auto-tz-sel" name="tzName" data-ta-input="autoTzName">
                    ${timezones.map((tz) => `<option value="${esc(tz.id)}"${f.tzName === tz.id ? " selected" : ""}>${esc(tz.label)}</option>`).join("")}
                  </select>
                </div>
              </div>
              ${projects.length
                ? `<div class="ta-auto-field">
                    <label for="ta-auto-proj-sel">Проект «Работы»</label>
                    <select class="ta-auto-select" id="ta-auto-proj-sel" name="projectId" data-ta-input="autoProjectId">
                      <option value="">Без привязки к проекту</option>
                      ${projects.map((p) => `<option value="${esc(p.id)}"${f.projectId === p.id ? " selected" : ""}>${esc(p.title)}</option>`).join("")}
                    </select>
                  </div>`
                : ""}`}
          <div class="ta-auto-cron-preview">
            <span>Понятное расписание:</span>
            <strong id="ta-auto-cron-preview-txt">${esc(previewTxt)}</strong>
          </div>
          <div class="ta-auto-field">
            <label for="ta-auto-prompt-inp">Инструкция для ИИ-агента</label>
            <textarea class="ta-auto-textarea" id="ta-auto-prompt-inp" name="prompt" data-ta-input="autoPrompt" placeholder="Что агент должен делать при срабатывании расписания…" required>${esc(f.prompt)}</textarea>
          </div>
          <div class="ta-auto-form-foot">
            <button type="button" class="ta-auto-btn" data-a="ta-auto-new-toggle">Отмена</button>
            <button type="submit" class="ta-auto-primary-btn" id="ta-auto-sched-submit">${state.autoEditId ? "Сохранить изменения" : "Создать расписание"}</button>
          </div>
        </form>`
      : "";

    if (!schedules.length) {
      return `${formHTML}
        <div class="ta-auto-empty">
          <div class="ta-auto-empty-copy">
            <b>Пока нет серверных расписаний</b>
            <span>Расписания работают в бэкенде и не пропадают при перезапуске песочницы. Выберите готовый шаблон или создайте своё.</span>
          </div>
          <div class="ta-auto-tpl-grid">
            ${templates.map((tpl) => `<article class="ta-auto-tpl-card">
              <div>
                <b>${esc(tpl.title)}</b>
                <p>${esc(tpl.description)}</p>
              </div>
              <div class="ta-auto-tpl-foot">
                <span class="ta-auto-chip is-mono">${esc(tpl.cronExpr)}</span>
                <button type="button" class="ta-auto-btn is-accent" data-a="ta-auto-use-template" data-tpl="${esc(tpl.id)}">Подключить</button>
              </div>
            </article>`).join("")}
          </div>
        </div>`;
    }

    return `${formHTML}
      <div class="ta-auto-list">
        ${schedules.map((s) => {
          const isBusy = state.autoBusyId === s.id;
          const stCls = s.active ? "is-active" : "is-paused";
          const stLbl = s.active ? "Активно" : "На паузе";
          return `<article class="ta-auto-card${s.active ? "" : " is-paused"}" data-sched-id="${esc(s.id)}">
            <div class="ta-auto-card-top">
              <div class="ta-auto-card-title-wrap">
                <div class="ta-auto-card-title-row">
                  <span class="ta-auto-status-pill ${stCls}">
                    <span class="ta-auto-dot"></span>
                    <span>${stLbl}</span>
                  </span>
                  <span class="ta-auto-card-title">${esc(s.title)}</span>
                </div>
                <div class="ta-auto-meta-chips">
                  <span class="ta-auto-chip">${esc(s.cronHuman || "По расписанию")}</span>
                  ${s.cronExpr ? `<span class="ta-auto-chip is-mono">${esc(s.cronExpr)}</span>` : ""}
                  <span class="ta-auto-chip">${esc(s.tzName)}</span>
                  ${s.runCount > 0 ? `<span class="ta-auto-chip">Запусков: ${s.runCount}</span>` : ""}
                </div>
              </div>
            </div>
            <p class="ta-auto-prompt-txt">${esc(s.prompt)}</p>
            <div class="ta-auto-card-foot">
              <div class="ta-auto-times">
                <span>След. запуск: <strong>${esc(s.nextRunAt ? formatAutoTime(s.nextRunAt) : "—")}</strong></span>
                ${s.lastRunAt ? `<span>Посл. запуск: ${esc(formatAutoTime(s.lastRunAt))}</span>` : ""}
              </div>
              <div class="ta-auto-actions">
                <button type="button" class="ta-auto-btn is-accent" data-a="ta-auto-sched-run" data-id="${esc(s.id)}"${isBusy ? " disabled" : ""}>Запустить</button>
                <button type="button" class="ta-auto-btn" data-a="ta-auto-sched-toggle" data-id="${esc(s.id)}" data-active="${s.active ? "1" : "0"}"${isBusy ? " disabled" : ""}>${s.active ? "Пауза" : "Включить"}</button>
                <button type="button" class="ta-auto-btn" data-a="ta-auto-edit-schedule" data-id="${esc(s.id)}"${isBusy ? " disabled" : ""}>Изм.</button>
                <button type="button" class="ta-auto-btn is-danger" data-a="ta-auto-sched-delete" data-id="${esc(s.id)}"${isBusy ? " disabled" : ""}>Удалить</button>
              </div>
            </div>
          </article>`;
        }).join("")}
      </div>`;
  }

  function jobStatusLabel(st) {
    if (st === "queued") return "В очереди";
    if (st === "running") return "Выполняется";
    if (st === "completed") return "Готово";
    if (st === "failed") return "Ошибка";
    if (st === "cancelled") return "Отменено";
    return st || "В очереди";
  }

  function renderJobsTabHTML() {
    const jobs = state.automations.jobs || [];
    const projects = (state.data && state.data.workProjects) || [];
    const jf = state.autoJobForm || defaultAutoJobForm();

    const quickLaunchHTML = `<form class="ta-auto-form-card" id="ta-auto-job-form" data-f="ta-auto-job-form">
      <div class="ta-auto-form-head">
        <b>Запустить фоновую задачу</b>
        <span class="small muted">Не блокирует текущий чат</span>
      </div>
      <div class="ta-auto-form-grid">
        <div class="ta-auto-field">
          <label for="ta-auto-job-title-inp">Короткое название (опционально)</label>
          <input class="ta-auto-input" id="ta-auto-job-title-inp" name="title" data-ta-input="autoJobTitle" value="${esc(jf.title)}" placeholder="Например: Проверка 15 работ ИС-21" maxlength="140">
        </div>
        <div class="ta-auto-field">
          <label for="ta-auto-job-proj-sel">Проект «Работы»</label>
          <select class="ta-auto-select" id="ta-auto-job-proj-sel" name="projectId" data-ta-input="autoJobProjectId">
            <option value="">Без привязки к проекту</option>
            ${projects.map((p) => `<option value="${esc(p.id)}"${jf.projectId === p.id ? " selected" : ""}>${esc(p.title)}</option>`).join("")}
          </select>
        </div>
      </div>
      <div class="ta-auto-field">
        <label for="ta-auto-job-prompt-inp">Задание для автономного выполнения</label>
        <textarea class="ta-auto-textarea" id="ta-auto-job-prompt-inp" name="prompt" data-ta-input="autoJobPrompt" placeholder="Опишите длительную задачу — она выполнится в отдельном фоне и сохранит отчёт в рабочей сессии…" required>${esc(jf.prompt)}</textarea>
      </div>
      <div class="ta-auto-form-foot">
        <button type="submit" class="ta-auto-primary-btn" id="ta-auto-job-submit">Запустить в фоне</button>
      </div>
    </form>`;

    if (!jobs.length) {
      return `${quickLaunchHTML}
        <div class="ta-auto-empty">
          <div class="ta-auto-empty-copy">
            <b>Фоновых задач пока нет</b>
            <span>Запустите задачу формой выше, из любого cron-расписания кнопкой «Запустить» или попросите агента в чате выполнить задачу в фоне.</span>
          </div>
        </div>`;
    }

    return `${quickLaunchHTML}
      <div class="ta-auto-list">
        ${jobs.map((j) => {
          const isLive = j.status === "running" || j.status === "queued";
          const isExp = state.autoExpandedJobId === j.id;
          const isBusy = state.autoBusyId === j.id;
          const dur = formatAutoDuration(j.durationMs);
          const originLbl = j.kind === "scheduled" ? "По расписанию" : (j.kind === "agent" ? "Запущено агентом" : "Ручной запуск");
          const outText = j.status === "failed" ? (j.errorText || j.outputPreview) : (isExp ? (j.resultText || j.outputPreview) : j.outputPreview);
          return `<article class="ta-auto-job-card" data-job-id="${esc(j.id)}">
            <div class="ta-auto-card-top">
              <div class="ta-auto-card-title-wrap">
                <div class="ta-auto-card-title-row">
                  <span class="ta-auto-status-pill is-${esc(j.status)}">
                    ${isLive ? '<span class="ta-auto-spin" aria-hidden="true"></span>' : '<span class="ta-auto-dot"></span>'}
                    <span>${esc(jobStatusLabel(j.status))}</span>
                  </span>
                  <span class="ta-auto-card-title">${esc(j.title)}</span>
                </div>
                <div class="ta-auto-meta-chips">
                  <span class="ta-auto-chip">${esc(originLbl)}</span>
                  ${j.progressLabel && isLive ? `<span class="ta-auto-chip">${esc(j.progressLabel)}</span>` : ""}
                  ${dur ? `<span class="ta-auto-chip">${esc(dur)}</span>` : ""}
                </div>
              </div>
            </div>
            ${outText
              ? `<div class="ta-auto-job-output${j.status === "failed" ? " is-error" : ""}">${esc(outText)}</div>`
              : `<p class="ta-auto-prompt-txt">${esc(j.prompt)}</p>`}
            <div class="ta-auto-card-foot">
              <div class="ta-auto-times">
                <span>Создано: ${esc(formatAutoTime(j.createdAt))}</span>
                ${j.finishedAt ? `<span>Завершено: ${esc(formatAutoTime(j.finishedAt))}</span>` : ""}
              </div>
              <div class="ta-auto-actions">
                ${j.sessionId ? `<button type="button" class="ta-auto-btn is-accent" data-a="ta-auto-job-open-session" data-sid="${esc(j.sessionId)}">Открыть в чате</button>` : ""}
                ${j.resultText && j.resultText.length > 180 ? `<button type="button" class="ta-auto-btn" data-a="ta-auto-job-toggle-expand" data-id="${esc(j.id)}">${isExp ? "Свернуть" : "Полный ответ"}</button>` : ""}
                ${isLive
                  ? `<button type="button" class="ta-auto-btn is-danger" data-a="ta-auto-job-cancel" data-id="${esc(j.id)}"${isBusy ? " disabled" : ""}>Остановить</button>`
                  : `<button type="button" class="ta-auto-btn" data-a="ta-auto-job-retry" data-id="${esc(j.id)}"${isBusy ? " disabled" : ""}>Повторить</button>
                     <button type="button" class="ta-auto-btn is-danger" data-a="ta-auto-job-delete" data-id="${esc(j.id)}"${isBusy ? " disabled" : ""}>Удалить</button>`}
              </div>
            </div>
          </article>`;
        }).join("")}
      </div>`;
  }

  function renderAutoModalHTML() {
    ensureAutoState();
    if (state.mainMode !== "work" || !state.autoModalOpen) return "";
    const s = state.automations.summary || {};
    const schedCnt = (state.automations.schedules || []).length || Number(s.totalSchedules || 0);
    const jobsCnt = (state.automations.jobs || []).length || Number(s.totalJobs || 0);
    const runningCnt = Number(s.runningJobs || 0);
    const closeSvg = (typeof uiIcon === "function" && uiIcon("close")) || "✕";
    const refreshSvg = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/></svg>';

    return `<div class="ta-auto-backdrop" id="ta-auto-backdrop">
      <div class="ta-auto-backdrop-scrim" id="ta-auto-backdrop-scrim" data-a="ta-auto-close" aria-hidden="true"></div>
      <div class="ta-auto-modal" id="ta-auto-modal" role="dialog" aria-modal="true" aria-labelledby="ta-auto-modal-title">
        <div class="ta-auto-head">
          <div class="ta-auto-head-left">
            <span class="ta-auto-head-ico" aria-hidden="true">${svgClockBolt()}</span>
            <div class="ta-auto-head-copy">
              <h2 id="ta-auto-modal-title">Фоновые задачи и расписания</h2>
              <p>Серверные cron-сценарии и асинхронная очередь задач — работают независимо от песочницы.</p>
            </div>
          </div>
          <div class="ta-auto-head-acts">
            <button type="button" class="ta-auto-icon-btn" data-a="ta-auto-refresh" title="Обновить" aria-label="Обновить список"${state.autoLoading ? " disabled" : ""}>${refreshSvg}</button>
            <button type="button" class="ta-auto-icon-btn" id="ta-auto-close-btn" data-a="ta-auto-close" title="Закрыть" aria-label="Закрыть окно">${closeSvg}</button>
          </div>
        </div>
        <div class="ta-auto-top-bar">
          <div class="ta-auto-kpis">
            <div class="ta-auto-kpi">
              <span class="ta-auto-kpi-lbl">Активных расписаний</span>
              <span class="ta-auto-kpi-val">${Number(s.activeSchedules || 0)}</span>
            </div>
            <div class="ta-auto-kpi${runningCnt > 0 ? " is-running" : ""}">
              <span class="ta-auto-kpi-lbl">Выполняется сейчас</span>
              <span class="ta-auto-kpi-val">${runningCnt}</span>
            </div>
            <div class="ta-auto-kpi${Number(s.completedJobs || 0) > 0 ? " is-done" : ""}">
              <span class="ta-auto-kpi-lbl">Завершено задач</span>
              <span class="ta-auto-kpi-val">${Number(s.completedJobs || 0)}</span>
            </div>
          </div>
          <div class="ta-auto-controls-row">
            <div class="hh-seg equal ta-auto-tabs" role="tablist" aria-label="Разделы автоматизации">
              <button type="button" role="tab" id="ta-auto-tab-schedules" data-a="ta-auto-tab" data-tab="schedules" aria-pressed="${state.autoTab === "schedules"}" aria-selected="${state.autoTab === "schedules"}">
                <span>Расписания (Cron)</span>
                <span class="ta-auto-tab-cnt">${schedCnt}</span>
              </button>
              <button type="button" role="tab" id="ta-auto-tab-jobs" data-a="ta-auto-tab" data-tab="jobs" aria-pressed="${state.autoTab === "jobs"}" aria-selected="${state.autoTab === "jobs"}">
                <span>Фоновые задачи</span>
                <span class="ta-auto-tab-cnt">${runningCnt > 0 ? runningCnt : jobsCnt}</span>
              </button>
            </div>
            ${state.autoTab === "schedules"
              ? `<button type="button" class="ta-auto-primary-btn" id="ta-auto-new-btn" data-a="ta-auto-new-toggle">${state.autoFormOpen ? "Скрыть форму" : "+ Новое расписание"}</button>`
              : ""}
          </div>
        </div>
        <div class="ta-auto-body">
          ${state.autoError ? `<div class="ta-auto-banner-err" role="alert">${esc(state.autoError)}</div>` : ""}
          ${state.autoTab === "jobs" ? renderJobsTabHTML() : renderSchedulesTabHTML()}
        </div>
      </div>
    </div>`;
  }

  function handleAutoInput(key, val) {
    ensureAutoState();
    const k = String(key || "");
    if (!k.startsWith("auto")) return false;
    const f = state.autoForm;
    const jf = state.autoJobForm;
    if (k === "autoTitle") { f.title = val; return true; }
    if (k === "autoPrompt") { f.prompt = val; return true; }
    if (k === "autoDelayMinutes") {
      f.delayMinutes = val;
      const pv = typeof document !== "undefined" && document.getElementById("ta-auto-cron-preview-txt");
      if (pv) pv.textContent = `Запустится один раз через ${Math.max(1, Number(val) || 15)} мин`;
      return true;
    }
    if (k === "autoCronExpr") {
      f.cronExpr = val;
      const pv = typeof document !== "undefined" && document.getElementById("ta-auto-cron-preview-txt");
      if (pv) pv.textContent = describeCronRuClient(val);
      return true;
    }
    if (k === "autoTzName") { f.tzName = val; return true; }
    if (k === "autoProjectId") { f.projectId = val; return true; }
    if (k === "autoJobTitle") { jf.title = val; return true; }
    if (k === "autoJobPrompt") { jf.prompt = val; return true; }
    if (k === "autoJobProjectId") { jf.projectId = val; return true; }
    return false;
  }

  function registerAutoActions(ACTIONS, FORMS) {
    ensureAutoState();
    if (ACTIONS) {
      ACTIONS["ta-auto-open"] = () => {
        ensureAutoState();
        if (state.mainMode !== "work") return;
        state.autoModalOpen = true;
        renderApp();
        refreshAutomations(false);
      };
      ACTIONS["ta-auto-close"] = (el, e) => {
        if (el && el.id === "ta-auto-backdrop" && e && e.target && e.target !== el) return;
        ensureAutoState();
        state.autoModalOpen = false;
        syncAutoPolling();
        renderApp();
      };
      ACTIONS["ta-auto-refresh"] = () => refreshAutomations(false);
      ACTIONS["ta-auto-tab"] = (el) => {
        ensureAutoState();
        const t = el && el.dataset ? el.dataset.tab : "schedules";
        state.autoTab = t === "jobs" ? "jobs" : "schedules";
        renderApp();
      };
      ACTIONS["ta-auto-new-toggle"] = () => {
        ensureAutoState();
        state.autoFormOpen = !state.autoFormOpen;
        if (!state.autoFormOpen) {
          state.autoEditId = "";
          state.autoForm = defaultAutoForm();
        }
        renderApp();
      };
      ACTIONS["ta-auto-form-kind"] = (el) => {
        ensureAutoState();
        state.autoForm.kind = (el && el.dataset && el.dataset.kind === "once") ? "once" : "cron";
        renderApp();
      };
      ACTIONS["ta-auto-preset"] = (el) => {
        ensureAutoState();
        const pid = (el && el.dataset && el.dataset.preset) || "";
        const list = state.automations.presets || DEFAULT_PRESETS;
        const found = list.find((p) => p && p.id === pid);
        if (!found) return;
        state.autoForm.kind = found.kind === "once" ? "once" : "cron";
        if (found.cronExpr) state.autoForm.cronExpr = found.cronExpr;
        if (found.delayMinutes) state.autoForm.delayMinutes = String(found.delayMinutes);
        if (found.tzName) state.autoForm.tzName = found.tzName;
        renderApp();
      };
      ACTIONS["ta-auto-use-template"] = (el) => {
        ensureAutoState();
        const tid = (el && el.dataset && el.dataset.tpl) || "";
        const tpls = state.automations.starterTemplates || DEFAULT_TEMPLATES;
        const tpl = tpls.find((t) => t && t.id === tid);
        if (!tpl) return;
        state.autoEditId = "";
        state.autoForm = {
          title: tpl.title,
          prompt: tpl.prompt,
          kind: tpl.kind || "cron",
          cronExpr: tpl.cronExpr || "30 8 * * 1-5",
          delayMinutes: "15",
          tzName: tpl.tzName || "Asia/Yakutsk",
          projectId: state.activeProjectId || ""
        };
        state.autoFormOpen = true;
        renderApp();
      };
      ACTIONS["ta-auto-edit-schedule"] = (el) => {
        ensureAutoState();
        const sid = (el && el.dataset && el.dataset.id) || "";
        const s = (state.automations.schedules || []).find((x) => x && x.id === sid);
        if (!s) return;
        state.autoEditId = s.id;
        state.autoForm = {
          title: s.title || "",
          prompt: s.prompt || "",
          kind: s.scheduleKind === "once" ? "once" : "cron",
          cronExpr: s.cronExpr || "30 8 * * 1-5",
          delayMinutes: "15",
          tzName: s.tzName || "Asia/Yakutsk",
          projectId: s.projectId || ""
        };
        state.autoFormOpen = true;
        renderApp();
      };
      ACTIONS["ta-auto-sched-toggle"] = async (el) => {
        const sid = (el && el.dataset && el.dataset.id) || "";
        const isActive = (el && el.dataset && el.dataset.active) === "1";
        if (!sid) return;
        state.autoBusyId = sid;
        renderApp();
        try {
          await apiCall(`/api/teacher-agent/automations/schedules/${encodeURIComponent(sid)}`, {
            method: "PATCH",
            body: JSON.stringify({ action: isActive ? "pause" : "resume" })
          });
          await refreshAutomations(true);
        } catch (err) {
          notify((err && err.message) || "Не удалось обновить статус расписания.");
        } finally {
          state.autoBusyId = "";
          renderApp();
        }
      };
      ACTIONS["ta-auto-sched-run"] = async (el) => {
        const sid = (el && el.dataset && el.dataset.id) || "";
        if (!sid) return;
        state.autoBusyId = sid;
        renderApp();
        try {
          await apiCall(`/api/teacher-agent/automations/schedules/${encodeURIComponent(sid)}/run-now`, {
            method: "POST",
            body: JSON.stringify({})
          });
          state.autoTab = "jobs";
          await refreshAutomations(true);
        } catch (err) {
          notify((err && err.message) || "Не удалось запустить расписание.");
        } finally {
          state.autoBusyId = "";
          renderApp();
        }
      };
      ACTIONS["ta-auto-sched-delete"] = async (el) => {
        const sid = (el && el.dataset && el.dataset.id) || "";
        if (!sid) return;
        state.autoBusyId = sid;
        renderApp();
        try {
          await apiCall(`/api/teacher-agent/automations/schedules/${encodeURIComponent(sid)}`, { method: "DELETE" });
          await refreshAutomations(true);
        } catch (err) {
          notify((err && err.message) || "Не удалось удалить расписание.");
        } finally {
          state.autoBusyId = "";
          renderApp();
        }
      };
      ACTIONS["ta-auto-job-toggle-expand"] = (el) => {
        const jid = (el && el.dataset && el.dataset.id) || "";
        state.autoExpandedJobId = state.autoExpandedJobId === jid ? "" : jid;
        renderApp();
      };
      ACTIONS["ta-auto-job-cancel"] = async (el) => {
        const jid = (el && el.dataset && el.dataset.id) || "";
        if (!jid) return;
        state.autoBusyId = jid;
        renderApp();
        try {
          await apiCall(`/api/teacher-agent/automations/jobs/${encodeURIComponent(jid)}/cancel`, { method: "POST" });
          await refreshAutomations(true);
        } catch (err) {
          notify((err && err.message) || "Не удалось остановить задачу.");
        } finally {
          state.autoBusyId = "";
          renderApp();
        }
      };
      ACTIONS["ta-auto-job-delete"] = async (el) => {
        const jid = (el && el.dataset && el.dataset.id) || "";
        if (!jid) return;
        state.autoBusyId = jid;
        renderApp();
        try {
          await apiCall(`/api/teacher-agent/automations/jobs/${encodeURIComponent(jid)}`, { method: "DELETE" });
          await refreshAutomations(true);
        } catch (err) {
          notify((err && err.message) || "Не удалось удалить задачу.");
        } finally {
          state.autoBusyId = "";
          renderApp();
        }
      };
      ACTIONS["ta-auto-job-retry"] = async (el) => {
        const jid = (el && el.dataset && el.dataset.id) || "";
        const j = (state.automations.jobs || []).find((x) => x && x.id === jid);
        if (!j) return;
        state.autoBusyId = jid;
        renderApp();
        try {
          await apiCall("/api/teacher-agent/automations/jobs", {
            method: "POST",
            body: JSON.stringify({
              title: j.title,
              prompt: j.prompt,
              projectId: j.projectId || null,
              modelId: j.modelId || null
            })
          });
          await refreshAutomations(true);
        } catch (err) {
          notify((err && err.message) || "Не удалось перезапустить задачу.");
        } finally {
          state.autoBusyId = "";
          renderApp();
        }
      };
      ACTIONS["ta-auto-job-open-session"] = async (el) => {
        const sid = (el && el.dataset && el.dataset.sid) || "";
        if (!sid) return;
        state.autoModalOpen = false;
        stopAutoPolling();
        if (typeof switchMainMode === "function") switchMainMode("work");
        state.workNewBlank = false;
        state.activeWorkSessionId = sid;
        renderApp();
        try {
          await refreshState();
          const res = await apiCall(`/api/teacher-agent/work-sessions/${encodeURIComponent(sid)}`);
          if (res && res.session) {
            state.workMessages = Array.isArray(res.messages) && typeof TA.mapServerMsgToUi === "function"
              ? res.messages.map(TA.mapServerMsgToUi)
              : [];
            state.messages = state.workMessages;
            state.pendingChatScroll = "bottom";
          }
        } catch (err) {
          notify((err && err.message) || "Не удалось открыть рабочую сессию.");
        }
        renderApp();
      };
    }

    if (FORMS) {
      FORMS["ta-auto-sched-form"] = async (form) => {
        ensureAutoState();
        const q = (sel) => (form && typeof form.querySelector === "function" ? form.querySelector(sel) : null);
        const f = state.autoForm || defaultAutoForm();
        const title = String((q("#ta-auto-title-inp") || {}).value ?? f.title).trim();
        const prompt = String((q("#ta-auto-prompt-inp") || {}).value ?? f.prompt).trim();
        const kind = f.kind === "once" ? "once" : "cron";
        const body = {
          title,
          prompt,
          tzName: String((q("#ta-auto-tz-sel") || {}).value ?? f.tzName) || "Asia/Yakutsk",
          projectId: (String((q("#ta-auto-proj-sel") || {}).value ?? f.projectId) || "").trim() || null
        };
        if (kind === "once") {
          body.delayMinutes = Math.max(1, Number((q("#ta-auto-delay-inp") || {}).value ?? f.delayMinutes) || 15);
        } else {
          body.cronExpr = String((q("#ta-auto-cron-inp") || {}).value ?? f.cronExpr).trim();
        }
        state.autoError = "";
        try {
          if (state.autoEditId) {
            body.action = "update";
            body.clearProject = !body.projectId;
            await apiCall(`/api/teacher-agent/automations/schedules/${encodeURIComponent(state.autoEditId)}`, {
              method: "PATCH",
              body: JSON.stringify(body)
            });
          } else {
            await apiCall("/api/teacher-agent/automations/schedules", {
              method: "POST",
              body: JSON.stringify(body)
            });
          }
          state.autoFormOpen = false;
          state.autoEditId = "";
          state.autoForm = defaultAutoForm();
          await refreshAutomations(true);
        } catch (err) {
          state.autoError = (err && err.message) || "Проверьте параметры расписания.";
          renderApp();
        }
      };

      FORMS["ta-auto-job-form"] = async (form) => {
        ensureAutoState();
        const q = (sel) => (form && typeof form.querySelector === "function" ? form.querySelector(sel) : null);
        const jf = state.autoJobForm || defaultAutoJobForm();
        const title = String((q("#ta-auto-job-title-inp") || {}).value ?? jf.title).trim();
        const prompt = String((q("#ta-auto-job-prompt-inp") || {}).value ?? jf.prompt).trim();
        const projectId = String((q("#ta-auto-job-proj-sel") || {}).value ?? jf.projectId).trim() || null;
        if (!prompt) {
          state.autoError = "Укажите задание для фонового запуска.";
          renderApp();
          return;
        }
        state.autoError = "";
        try {
          await apiCall("/api/teacher-agent/automations/jobs", {
            method: "POST",
            body: JSON.stringify({
              title,
              prompt,
              projectId,
              modelId: state.selectedModel || null
            })
          });
          state.autoJobForm = defaultAutoJobForm();
          await refreshAutomations(true);
        } catch (err) {
          state.autoError = (err && err.message) || "Не удалось запустить фоновую задачу.";
          renderApp();
        }
      };
    }
  }

  function closeAutoModal() {
    ensureAutoState();
    if (!state.autoModalOpen) return false;
    state.autoModalOpen = false;
    syncAutoPolling();
    renderApp();
    return true;
  }

  TA.describeCronRuClient = describeCronRuClient;
  TA.syncAutoPolling = syncAutoPolling;
  TA.stopAutoPolling = stopAutoPolling;
  TA.refreshAutomations = refreshAutomations;
  TA.closeAutoModal = closeAutoModal;
  TA.renderAutoTriggerBtnHTML = renderAutoTriggerBtnHTML;
  TA.renderAutoModalHTML = renderAutoModalHTML;
  TA.renderAutoChatCtaHTML = renderAutoChatCtaHTML;
  TA.handleAutoInput = handleAutoInput;
  TA.registerAutoActions = registerAutoActions;
})();
