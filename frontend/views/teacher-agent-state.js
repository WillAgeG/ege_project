/* Общее состояние, константы, каталоги и API-слой для ИИ-помощника и Конструктора курсов (/teacher-agent и /tutor). */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : window;
  const EGE = (root.EGE = root.EGE || {});
  const { esc } = EGE.utils || { esc: (s) => String(s || "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])) };

  const TA = (EGE._ta = EGE._ta || {});

  function ruPlur(n, one, few, many) {
    const m100 = Math.abs(Number(n) || 0) % 100;
    const m10 = m100 % 10;
    if (m100 >= 11 && m100 <= 14) return many;
    if (m10 === 1) return one;
    if (m10 >= 2 && m10 <= 4) return few;
    return many;
  }

  let _ctx = {};
  let _loadPromise = null;
  let _isStandalone = false;

  const TA_RAIL_WIDTH_LS = "vektor-ta:rail-width";
  const TA_RAIL_WIDTH_DEFAULT = 272;
  const TA_RAIL_WIDTH_MIN = 216;
  const TA_RAIL_WIDTH_MAX = 460;
  function readRailWidth() {
    try {
      if (typeof localStorage === "undefined") return TA_RAIL_WIDTH_DEFAULT;
      const raw = localStorage.getItem(TA_RAIL_WIDTH_LS);
      const n = raw ? Number(raw) : NaN;
      if (!Number.isFinite(n)) return TA_RAIL_WIDTH_DEFAULT;
      return Math.max(TA_RAIL_WIDTH_MIN, Math.min(TA_RAIL_WIDTH_MAX, Math.round(n)));
    } catch (e) {
      return TA_RAIL_WIDTH_DEFAULT;
    }
  }

  const TA_MODEL_LS = "vektor-ta:selected-model";
  function readStoredModel() {
    try {
      if (typeof localStorage === "undefined" || typeof localStorage.getItem !== "function") return "";
      return String(localStorage.getItem(TA_MODEL_LS) || "").trim();
    } catch (e) {
      return "";
    }
  }
  function saveStoredModel(modelId) {
    try {
      if (typeof localStorage === "undefined" || typeof localStorage.setItem !== "function") return;
      const clean = String(modelId || "").trim();
      if (clean) localStorage.setItem(TA_MODEL_LS, clean);
    } catch (e) { /* игнор */ }
  }

  const TA_LIMITS_NOTICE_LS = "vektor-ta:limits-notice-dismissed";
  function readLimitsNoticeDismissed() {
    try {
      if (typeof localStorage === "undefined" || typeof localStorage.getItem !== "function") return false;
      return localStorage.getItem(TA_LIMITS_NOTICE_LS) === "1";
    } catch (e) {
      return false;
    }
  }
  function saveLimitsNoticeDismissed(flag) {
    try {
      if (typeof localStorage === "undefined" || typeof localStorage.setItem !== "function") return;
      if (flag) localStorage.setItem(TA_LIMITS_NOTICE_LS, "1");
      else if (typeof localStorage.removeItem === "function") localStorage.removeItem(TA_LIMITS_NOTICE_LS);
    } catch (e) { /* игнор */ }
  }

  const TA_EFFORT_LS = "vektor-ta:model-efforts";
  function readModelEfforts() {
    try {
      if (typeof localStorage === "undefined" || typeof localStorage.getItem !== "function") return {};
      const raw = localStorage.getItem(TA_EFFORT_LS);
      const parsed = raw ? JSON.parse(raw) : null;
      return (parsed && typeof parsed === "object" && !Array.isArray(parsed)) ? parsed : {};
    } catch (e) {
      return {};
    }
  }
  function saveModelEfforts(map) {
    try {
      if (typeof localStorage === "undefined" || typeof localStorage.setItem !== "function") return;
      localStorage.setItem(TA_EFFORT_LS, JSON.stringify(map || {}));
    } catch (e) { /* игнор */ }
  }

  const TA_DISMISSED_PROPOSALS_LS = "vektor-ta:dismissed-proposals";
  function readDismissedProposals() {
    try {
      if (typeof localStorage === "undefined" || typeof localStorage.getItem !== "function") return [];
      const raw = localStorage.getItem(TA_DISMISSED_PROPOSALS_LS);
      const parsed = raw ? JSON.parse(raw) : null;
      return Array.isArray(parsed) ? parsed.filter((x) => typeof x === "string" && x) : [];
    } catch (e) {
      return [];
    }
  }
  function proposalDismissKey(msgId, kind) {
    const id = String(msgId || "").trim();
    if (!id) return "";
    return `${kind === "publish" ? "publish" : "course"}:${id}`;
  }
  function isProposalDismissed(msgId, kind) {
    const key = proposalDismissKey(msgId, kind);
    if (!key) return false;
    return readDismissedProposals().includes(key);
  }
  function markProposalDismissed(msgId, kind) {
    const key = proposalDismissKey(msgId, kind);
    if (!key) return;
    try {
      if (typeof localStorage === "undefined" || typeof localStorage.setItem !== "function") return;
      const prev = readDismissedProposals().filter((x) => x !== key);
      prev.push(key);
      const next = prev.length > 200 ? prev.slice(prev.length - 200) : prev;
      localStorage.setItem(TA_DISMISSED_PROPOSALS_LS, JSON.stringify(next));
    } catch (e) { /* игнор */ }
  }

  const TA_UNREAD_SESSIONS_LS = "vektor-ta:unread-sessions";
  function readUnreadSessions() {
    try {
      if (typeof localStorage === "undefined" || typeof localStorage.getItem !== "function") return {};
      const raw = localStorage.getItem(TA_UNREAD_SESSIONS_LS);
      const parsed = raw ? JSON.parse(raw) : null;
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
      const clean = {};
      Object.keys(parsed).forEach((k) => {
        if (k && parsed[k]) clean[k] = true;
      });
      return clean;
    } catch (e) {
      return {};
    }
  }
  function saveUnreadSessions(map) {
    try {
      if (typeof localStorage === "undefined" || typeof localStorage.setItem !== "function") return;
      localStorage.setItem(TA_UNREAD_SESSIONS_LS, JSON.stringify(map || {}));
    } catch (e) { /* игнор */ }
  }
  function markSessionUnread(sid) {
    const cleanId = String(sid || "").trim();
    if (!cleanId || cleanId === "new") return;
    if (!state.unreadSessions || typeof state.unreadSessions !== "object") state.unreadSessions = {};
    if (state.unreadSessions[cleanId]) return;
    state.unreadSessions[cleanId] = true;
    saveUnreadSessions(state.unreadSessions);
  }
  function clearSessionUnread(sid) {
    const cleanId = String(sid || "").trim();
    if (!cleanId || !state.unreadSessions || typeof state.unreadSessions !== "object") return;
    if (!state.unreadSessions[cleanId]) return;
    delete state.unreadSessions[cleanId];
    saveUnreadSessions(state.unreadSessions);
  }

  function sdoYears(maxYears) {
    const n = Math.max(1, Number(maxYears) || 4);
    return Array.from({ length: n }, (_, i) => ({ name: `${i + 1} курс` }));
  }

  const SVFU_SDO_DEFAULT_PATHS = {
    db: "Педагогический институт / Бакалавриат / 4 курс",
    da: "Институт математики и информатики / Бакалавриат / 4 курс",
    "rus-ege": "ЕГЭ и ОГЭ / Русский язык",
    "math-ege": "ЕГЭ и ОГЭ / Математика",
    "bio-ege": "ЕГЭ и ОГЭ / Биология",
    "chem-ege": "ЕГЭ и ОГЭ / Химия"
  };

  const SVFU_SDO_TREE = [
    {
      name: "ЕГЭ и ОГЭ",
      children: [
        { name: "Русский язык" },
        { name: "Математика" },
        { name: "Биология" },
        { name: "Химия" }
      ]
    },
    {
      name: "ИОТ СВФУ 2026",
      children: [
        { name: "Базовый модуль" },
        { name: "Профильные элективы" },
        { name: "Цифровые компетенции" }
      ]
    },
    {
      name: "Общие дисциплины",
      children: [
        { name: "Иностранные языки" },
        { name: "История и философия" },
        { name: "Безопасность жизнедеятельности" },
        { name: "Физическая культура" }
      ]
    },
    {
      name: "Цифровая кафедра СВФУ",
      children: [
        { name: "Анализ данных и Python" },
        { name: "Веб-разработка" },
        { name: "Системы управления базами данных" }
      ]
    },
    {
      name: "Горный институт",
      children: [
        { name: "Специалитет", children: sdoYears(5) },
        { name: "Магистратура", children: sdoYears(2) }
      ]
    },
    {
      name: "Инженерно-технический институт",
      children: [
        { name: "Бакалавриат", children: sdoYears(4) },
        { name: "Магистратура", children: sdoYears(2) }
      ]
    },
    {
      name: "Институт естественных наук",
      children: [
        { name: "Бакалавриат", children: sdoYears(4) },
        { name: "Магистратура", children: sdoYears(2) }
      ]
    },
    {
      name: "Институт зарубежной филологии и регионоведения",
      children: [
        { name: "Бакалавриат", children: sdoYears(4) },
        { name: "Магистратура", children: sdoYears(2) }
      ]
    },
    {
      name: "Институт математики и информатики",
      children: [
        { name: "Бакалавриат", children: sdoYears(4) },
        { name: "Магистратура", children: sdoYears(2) }
      ]
    },
    {
      name: "Институт психологии",
      children: [
        { name: "Бакалавриат", children: sdoYears(4) },
        { name: "Магистратура", children: sdoYears(2) }
      ]
    },
    {
      name: "Институт физической культуры и спорта",
      children: [
        { name: "Бакалавриат", children: sdoYears(4) }
      ]
    },
    {
      name: "Институт языков и культуры народов СВ РФ",
      children: [
        { name: "Бакалавриат", children: sdoYears(4) }
      ]
    },
    {
      name: "Педагогический институт",
      children: [
        { name: "Бакалавриат", children: sdoYears(4) },
        { name: "Магистратура", children: sdoYears(2) }
      ]
    },
    {
      name: "Медицинский институт",
      children: [
        { name: "Специалитет", children: sdoYears(6) }
      ]
    },
    {
      name: "Финансово-экономический институт",
      children: [
        { name: "Бакалавриат", children: sdoYears(4) },
        { name: "Магистратура", children: sdoYears(2) }
      ]
    },
    {
      name: "Физико-технический институт",
      children: [
        { name: "Бакалавриат", children: sdoYears(4) }
      ]
    },
    {
      name: "Юридический факультет",
      children: [
        { name: "Бакалавриат", children: sdoYears(4) }
      ]
    }
  ];

  const DEFAULT_DATA = {
    standState: {},
    config: {
      model: "ai-sage/GigaChat3-10B-A1.8B",
      baseUrl: "https://contest.ctai.dev/v1",
      gigachatEnabled: false,
      tzName: "Asia/Yakutsk"
    },
    catalogCourses: [],
    courses: [
      {
        id: "db",
        code: "VK-DEMO01",
        title: "Базы данных",
        subject: "Информатика и БД",
        categoryPath: SVFU_SDO_DEFAULT_PATHS.db,
        inviteCode: "VK-DEMO01",
        isPublished: true,
        description: "Реляционные базы данных, SQL JOIN и агрегация.",
        groups: ["ИС-21"],
        templateSteps: [
          {
            id: "db-join-theory",
            kind: "theory",
            moduleId: "db-m1",
            module: "Основы SQL и объединения",
            moduleSubtitle: "Запросы SELECT, JOIN и агрегация",
            topicId: "db-t-join",
            topicCode: "№1",
            topicTitle: "SQL JOIN: INNER и LEFT JOIN",
            badge: "Теория · Блок 1",
            title: "Как работают INNER JOIN и LEFT JOIN",
            blocks: [
              { type: "p", text: "В реляционных базах данных **JOIN** связывает строки из двух таблиц по совпадающему ключу (обычно `PRIMARY KEY` = `FOREIGN KEY`)." },
              {
                type: "list",
                items: [
                  "**INNER JOIN** оставляет только те строки, для которых нашлась пара в обеих таблицах.",
                  "**LEFT JOIN** сохраняет **все строки левой таблицы**, а при отсутствии пары справа подставляет `NULL`.",
                  "Условие фильтрации правой таблицы в `LEFT JOIN` лучше писать в `ON`, иначе `WHERE` превратит его в `INNER JOIN`."
                ]
              },
              { type: "callout", tone: "accent", title: "Запомните сразу", text: "**INNER = только совпадения** · **LEFT = вся левая таблица + NULL справа** — проверяйте `IS NULL` в `WHERE`, чтобы найти «висячие» записи без пары." }
            ],
            contentMd: "В реляционных базах данных **JOIN** связывает строки из двух таблиц по совпадающему ключу (обычно `PRIMARY KEY` = `FOREIGN KEY`)."
          },
          {
            id: "db-join-check",
            kind: "practice",
            qtype: "single",
            moduleId: "db-m1",
            module: "Основы SQL и объединения",
            moduleSubtitle: "Запросы SELECT, JOIN и агрегация",
            topicId: "db-t-join",
            topicCode: "№1",
            topicTitle: "SQL JOIN: INNER и LEFT JOIN",
            badge: "Мини-практика 1",
            title: "Различие INNER JOIN и LEFT JOIN",
            prompt: "Какой тип JOIN сохраняет строки левой таблицы без совпадений в правой?",
            options: ["INNER JOIN", "LEFT JOIN", "CROSS JOIN"],
            answer: 1,
            explain: "LEFT JOIN возвращает все строки левой таблицы и NULL для отсутствующих совпадений справа."
          },
          {
            id: "db-join-test",
            kind: "test",
            qtype: "multi",
            moduleId: "db-m1",
            module: "Основы SQL и объединения",
            moduleSubtitle: "Запросы SELECT, JOIN и агрегация",
            topicId: "db-t-join",
            topicCode: "№1",
            topicTitle: "SQL JOIN: INNER и LEFT JOIN",
            badge: "Тест 1",
            title: "Контрольный тест по объединениям",
            prompt: "Отметьте ВСЕ верные утверждения про объединение таблиц в SQL:",
            options: [
              "INNER JOIN отбрасывает строки без совпадения",
              "LEFT JOIN удаляет строки без пары в правой таблице",
              "В результате LEFT JOIN отсутствующие поля справа заполняются NULL",
              "Декартово произведение таблиц создаёт CROSS JOIN"
            ],
            answer: [0, 2, 3],
            explain: "LEFT JOIN никогда не удаляет строки левой таблицы: вместо отсутствующих полей правой таблицы подставляется NULL."
          },
          {
            id: "db-agg-theory",
            kind: "theory",
            moduleId: "db-m1",
            module: "Основы SQL и объединения",
            moduleSubtitle: "Запросы SELECT, JOIN и агрегация",
            topicId: "db-t-agg",
            topicCode: "№2",
            topicTitle: "Группировка GROUP BY и HAVING",
            badge: "Теория · Блок 1",
            title: "WHERE vs HAVING при агрегации",
            blocks: [
              { type: "p", text: "Агрегатные функции (`COUNT`, `SUM`, `AVG`, `MIN`, `MAX`) сворачивают группы строк, заданные через `GROUP BY`." },
              {
                type: "list",
                items: [
                  "**WHERE** фильтрует исходные строки **до** группировки.",
                  "**HAVING** фильтрует уже готовые группы **после** вычисления агрегатов."
                ]
              },
              { type: "callout", tone: "warn", title: "Частая ошибка", text: "Нельзя использовать `COUNT(*)` или `SUM(...)` внутри `WHERE` — для условий по агрегатам всегда нужен `HAVING`." }
            ],
            contentMd: "Агрегатные функции (`COUNT`, `SUM`, `AVG`, `MIN`, `MAX`) сворачивают группы строк, заданные через `GROUP BY`."
          },
          {
            id: "db-agg-test",
            kind: "test",
            qtype: "single",
            moduleId: "db-m1",
            module: "Основы SQL и объединения",
            moduleSubtitle: "Запросы SELECT, JOIN и агрегация",
            topicId: "db-t-agg",
            topicCode: "№2",
            topicTitle: "Группировка GROUP BY и HAVING",
            badge: "Тест 1",
            title: "Фильтрация сгруппированных данных",
            prompt: "Какое ключевое слово нужно использовать, чтобы оставить только группы с `COUNT(*) >= 3`?",
            options: ["WHERE COUNT(*) >= 3", "HAVING COUNT(*) >= 3", "ORDER BY COUNT(*) >= 3"],
            answer: 1,
            explain: "HAVING выполняется после GROUP BY, поэтому именно в нём допустимы агрегатные функции."
          },
          {
            id: "db-keys-theory",
            kind: "theory",
            moduleId: "db-m2",
            module: "Проектирование и индексы",
            moduleSubtitle: "Ключи, связи и скорость выборки",
            topicId: "db-t-keys",
            topicCode: "№3",
            topicTitle: "Первичные ключи и индексы таблиц",
            badge: "Теория · Блок 1",
            title: "Зачем нужны PRIMARY KEY и B-Tree индексы",
            blocks: [
              { type: "p", text: "`PRIMARY KEY` однозначно идентифицирует каждую строку таблицы и автоматически создаёт уникальный индекс для быстрого поиска." },
              { type: "callout", tone: "accent", title: "Запомните сразу", text: "Индекс ускоряет `SELECT` и `JOIN`, но слегка замедляет `INSERT`/`UPDATE` — индексируйте столбцы из `WHERE` и внешних ключей." }
            ],
            contentMd: "`PRIMARY KEY` однозначно идентифицирует каждую строку таблицы и автоматически создаёт уникальный индекс для быстрого поиска."
          }
        ]
      },
      {
        id: "da",
        code: "VK-DEMO02",
        title: "Анализ данных",
        subject: "Анализ данных",
        categoryPath: SVFU_SDO_DEFAULT_PATHS.da,
        inviteCode: "VK-DEMO02",
        isPublished: true,
        description: "Аналитические витрины, SQL JOIN и экспорт CSV.",
        groups: ["ПИ-22"],
        templateSteps: [
          {
            id: "da-join-theory",
            kind: "theory",
            moduleId: "da-m1",
            module: "Витрины и подготовка данных",
            moduleSubtitle: "Сборка источников и экспорт",
            topicId: "da-t-csv",
            topicCode: "№1",
            topicTitle: "SQL JOIN и выгрузка витрины в CSV",
            badge: "Теория · Блок 1",
            title: "Сборка витрины и контроль дублей",
            blocks: [
              { type: "p", text: "Для сдачи по курсу «Анализ данных» выгружается **CSV**-файл с объединённой витриной и кратким выводом." },
              { type: "callout", tone: "accent", title: "Запомните сразу", text: "После каждого `JOIN` проверяйте итоговое число строк (`COUNT(*)`), чтобы случайное соединение «многие-ко-многим» не задублировало суммы." }
            ],
            contentMd: "Для сдачи по курсу «Анализ данных» выгружается **CSV**-файл с объединённой витриной и кратким выводом."
          },
          {
            id: "da-join-test",
            kind: "test",
            qtype: "single",
            moduleId: "da-m1",
            module: "Витрины и подготовка данных",
            moduleSubtitle: "Сборка источников и экспорт",
            topicId: "da-t-csv",
            topicCode: "№1",
            topicTitle: "SQL JOIN и выгрузка витрины в CSV",
            badge: "Тест 1",
            title: "Проверка качества витрины перед экспортом",
            prompt: "Что нужно проверить сразу после объединения двух таблиц перед выгрузкой CSV?",
            options: [
              "Только размер шрифта в редакторе",
              "Количество строк и отсутствие случайных дублей",
              "Порядок объявления комментариев"
            ],
            answer: 1,
            explain: "Контроль числа строк до и после JOIN сразу выявляет дублирование метрик."
          }
        ]
      }
    ],
    schedule: [
      { id: "les-db-join", courseId: "db", courseTitle: "Базы данных", groupName: "ИС-21", dateIso: "2026-12-02", startTime: "09:00", endTime: "10:30", durationMin: 90, kind: "практика", topic: "SQL JOIN", room: "аудитория А-305", status: "scheduled", statusNote: "" },
      { id: "les-da-join", courseId: "da", courseTitle: "Анализ данных", groupName: "ПИ-22", dateIso: "2026-12-02", startTime: "11:00", endTime: "12:30", durationMin: 90, kind: "практика", topic: "SQL JOIN", room: "аудитория Б-204", status: "scheduled", statusNote: "" },
      { id: "les-db-agg", courseId: "db", courseTitle: "Базы данных", groupName: "ИС-21", dateIso: "2026-12-04", startTime: "14:00", endTime: "15:30", durationMin: 90, kind: "практика", topic: "Агрегация", room: "аудитория А-305", status: "scheduled", statusNote: "" }
    ],
    materials: [
      { id: "db-prac-4", courseId: "db", docTitle: "Методические указания по курсу «Базы данных»", section: "Практика 4", title: "SQL JOIN (INNER и LEFT JOIN)", deliverableFormat: "SQL-файл (.sql) и пояснение", deadline: null },
      { id: "da-topic-4", courseId: "da", docTitle: "Рабочая тетрадь по курсу «Анализ данных»", section: "Тема 4", title: "SQL JOIN и витрина CSV", deliverableFormat: "CSV-файл и вывод", deadline: null }
    ],
    drafts: [],
    publications: [],
    presentations: [],
    artifactsCount: 0,
    artifactsRetentionDays: 30,
    groupMessages: [
      { id: "m1", courseId: "db", groupName: "ИС-21", senderRole: "student", senderName: "Староста ИС-21 (демо)", body: "Здравствуйте! Подскажите требования и срок сдачи Практики 4 по SQL JOIN.", createdAt: "2026-12-02T07:50:00Z" },
      { id: "m2", courseId: "da", groupName: "ПИ-22", senderRole: "student", senderName: "Староста ПИ-22 (демо)", body: "Добрый день! По Теме 4 сдаём таблицу в CSV?", createdAt: "2026-12-02T07:55:00Z" }
    ],
    traces: [],
    chatSessions: [],
    workSessions: [],
    workProjects: [],
    remoteConnections: {},
    remoteOauth: { google: false, github: false },
    activeChatSessionId: null,
    activeChatMessages: [],
    activeWorkSessionId: null,
    activeWorkMessages: []
  };

  const PROJECT_COLORS = [
    { id: "blue", label: "Синий" },
    { id: "green", label: "Зелёный" },
    { id: "amber", label: "Янтарный" },
    { id: "purple", label: "Фиолетовый" },
    { id: "rose", label: "Розовый" },
    { id: "slate", label: "Графит" }
  ];

  const GROUP_DISPLAY_MAP = {
    "ИС-21": "З-Б-ИВТ-23",
    "ПИ-22": "Б-ПИ-22"
  };

  const GROUP_ROSTERS = {
    "ИС-21": [
      { id: "stu-ivt-1", name: "Айаал Семёнов" },
      { id: "stu-ivt-2", name: "Сардана Иванова" },
      { id: "stu-ivt-3", name: "Дьулустан Петров" },
      { id: "stu-ivt-4", name: "Туяра Васильева" },
      { id: "stu-ivt-5", name: "Эрчим Николаев" },
      { id: "stu-ivt-6", name: "Нарыйа Алексеева" }
    ],
    "З-Б-ИВТ-23": [
      { id: "stu-ivt-1", name: "Айаал Семёнов" },
      { id: "stu-ivt-2", name: "Сардана Иванова" },
      { id: "stu-ivt-3", name: "Дьулустан Петров" },
      { id: "stu-ivt-4", name: "Туяра Васильева" },
      { id: "stu-ivt-5", name: "Эрчим Николаев" },
      { id: "stu-ivt-6", name: "Нарыйа Алексеева" }
    ],
    "ПИ-22": [
      { id: "stu-pi-1", name: "Алёна Егорова" },
      { id: "stu-pi-2", name: "Максим Фёдоров" },
      { id: "stu-pi-3", name: "Кюннэй Захарова" },
      { id: "stu-pi-4", name: "Иван Попов" },
      { id: "stu-pi-5", name: "Диана Степанова" }
    ],
    "Б-ПИ-22": [
      { id: "stu-pi-1", name: "Алёна Егорова" },
      { id: "stu-pi-2", name: "Максим Фёдоров" },
      { id: "stu-pi-3", name: "Кюннэй Захарова" },
      { id: "stu-pi-4", name: "Иван Попов" },
      { id: "stu-pi-5", name: "Диана Степанова" }
    ]
  };

  const AI_MODELS = [
    { id: "gigachat3", name: "GigaChat 3", sub: "10B-A1.8B", badge: "Бесплатно", tone: "emerald", hasThinking: false, thinkingLevels: [], contextWindow: 128000 },
    { id: "gigachat3-pro", name: "GigaChat 3 Pro", sub: "Сбер", badge: "Бесплатно", tone: "emerald", hasThinking: false, thinkingLevels: [], contextWindow: 128000 },
    { id: "gigachat3.5-432b", name: "GigaChat 3.5", sub: "432B-A28B", badge: "Бесплатно", tone: "emerald", hasThinking: false, thinkingLevels: [], contextWindow: 128000 },
    { id: "gigachat4-37b", name: "GigaChat 4", sub: "37B-A3", badge: "Бесплатно", tone: "emerald", hasThinking: false, thinkingLevels: [], contextWindow: 128000 },
    { id: "gemini4-neon", name: "Gemini 4 Neon", sub: "", badge: "New", hasThinking: true, thinkingLevels: ["Low", "Medium", "High", "Extra High"], contextWindow: 1000000 },
    { id: "orchestrator", name: "Orchestrator", sub: "Gemini 4 Neon High", badge: "New", hasThinking: true, thinkingLevels: ["Low", "Medium", "High", "Extra High"], contextWindow: 1000000 },
    { id: "deepseek-harness", name: "DeepSeek Harness", sub: "Sandbox", badge: "Worker", hasThinking: false, thinkingLevels: [], contextWindow: 128000 }
  ];

  const THINKING_LEVELS = ["Low", "Medium", "High", "Extra High"];

  const PERM_MODES = [
    { id: "review", name: "Request Review", desc: "Ревью: подтверждать команды и запись файлов в песочнице." },
    { id: "default", name: "Default", desc: "Спрашивать перед важными действиями." },
    { id: "auto", name: "Auto", desc: "Сам решает, какие инструменты запускать." },
    { id: "turbo", name: "Turbo", badge: "Default", desc: "Выполнять все инструменты без ограничений." }
  ];

  const MENTION_COMMANDS = [
    { id: "schedule", token: "@расписание", label: "Расписание", desc: "Пары вуза и уроки репетиторства кратко" },
    { id: "search", token: "@поиск", label: "Поиск", desc: "Требования и материалы по своим курсам и кафедре + предложение дополнить курс" },
    { id: "task", token: "@задание", label: "Задание", desc: "Подготовить практику: создать новый курс или дополнить свой курс" }
  ];

  const QUICK_PROMPTS = [
    { label: "Что сегодня?", text: "Что у меня сегодня?" },
    { label: "Что сдавать по JOIN?", text: "Что сдавать по JOIN?" },
    { label: "План и ДЗ по JOIN (ИС-21)", text: "Подготовь план и задание по JOIN для ИС-21" },
    { label: "Срок Практики 4?", text: "Какой дедлайн практики по JOIN для ИС-21?" },
    { label: "Задать срок и предпросмотр", text: "Задай срок 06.12.2026 в 18:00 и опубликуй" },
    { label: "Слайды PPTX", text: "Сделай слайды по JOIN для ИС-21" }
  ];

  const TONE_LS_KEY = "vektor_cb_tones_v1";
  function loadStoredTones() {
    try {
      if (typeof localStorage !== "undefined" && typeof localStorage.getItem === "function") {
        const raw = localStorage.getItem(TONE_LS_KEY);
        const parsed = raw ? JSON.parse(raw) : null;
        return (parsed && typeof parsed === "object" && !Array.isArray(parsed)) ? parsed : {};
      }
    } catch (e) { /* игнор */ }
    return {};
  }
  function saveStoredTones(map) {
    try {
      if (typeof localStorage !== "undefined" && typeof localStorage.setItem === "function") {
        localStorage.setItem(TONE_LS_KEY, JSON.stringify(map || {}));
      }
    } catch (e) { /* игнор */ }
  }

  const PREVIEW_DONE_LS_PREFIX = "vektor_cb_preview_done_v1:";
  function previewDoneLsKey(uid) {
    return PREVIEW_DONE_LS_PREFIX + (uid ? String(uid) : "guest");
  }
  function loadStoredPreviewDone(uid) {
    try {
      if (typeof localStorage !== "undefined" && typeof localStorage.getItem === "function") {
        const raw = localStorage.getItem(previewDoneLsKey(uid));
        const parsed = raw ? JSON.parse(raw) : null;
        return (parsed && typeof parsed === "object" && !Array.isArray(parsed)) ? parsed : {};
      }
    } catch (e) { /* игнор */ }
    return {};
  }
  function saveStoredPreviewDone(map, uid) {
    try {
      if (typeof localStorage !== "undefined" && typeof localStorage.setItem === "function") {
        const key = previewDoneLsKey(uid !== undefined ? uid : state.lastUserId);
        localStorage.setItem(key, JSON.stringify(map || {}));
      }
    } catch (e) { /* игнор */ }
  }

  const MD_COLORS = [
    { id: "red", label: "Красный" },
    { id: "orange", label: "Оранжевый" },
    { id: "green", label: "Зелёный" },
    { id: "blue", label: "Синий" },
    { id: "violet", label: "Фиолетовый" },
    { id: "muted", label: "Серый" }
  ];

  const MD_BGS = [
    { id: "yellow", label: "Жёлтый" },
    { id: "green", label: "Зелёный" },
    { id: "blue", label: "Голубой" },
    { id: "pink", label: "Розовый" },
    { id: "violet", label: "Фиолетовый" }
  ];

  const MD_ELIGIBLE_INPUTS = new Set(["nsBody", "nsPrompt", "nsCalloutText", "nsBullet", "nsExplain"]);

  const COURSE_SUBJECT_CHIPS = [
    "IT и программирование",
    "Математика",
    "Иностранные языки",
    "Естественные науки",
    "Анализ данных",
    "Дизайн и творчество",
    "Гуманитарные науки",
    "Бизнес и финансы"
  ];

  const COURSE_TONES = [
    { id: "blue", label: "Синий", cls: "cb-tone-blue" },
    { id: "green", label: "Зелёный", cls: "cb-tone-green" },
    { id: "violet", label: "Фиолетовый", cls: "cb-tone-violet" },
    { id: "cyan", label: "Бирюзовый", cls: "cb-tone-cyan" },
    { id: "amber", label: "Янтарный", cls: "cb-tone-amber" }
  ];

  const COURSE_PRESETS = [
    { id: "module", title: "Базовый модуль", desc: "Конспект темы, мини-тест и домашнее задание", stepsCount: 3 },
    { id: "intensive", title: "Практический интенсив", desc: "Теория, тест, соответствие и итоговое задание", stepsCount: 4 },
    { id: "empty", title: "С чистого листа", desc: "Пустая структура — сами добавите нужные уроки", stepsCount: 0 }
  ];

  const QUIZ_FORMATS = [
    { id: "single", label: "Выбор ответа" },
    { id: "multi", label: "Несколько ответов" },
    { id: "input", label: "Ввод ответа" },
    { id: "match", label: "Соответствие" },
    { id: "order", label: "Порядок" },
    { id: "classify", label: "Распределение" },
    { id: "gaps", label: "Пропуски в тексте" },
    { id: "punct", label: "Расстановка знаков" }
  ];

  const CODE_LANGS = [
    { id: "python", label: "Python", file: "main.py", runnable: true, indent: 4 },
    { id: "sql", label: "SQL", file: "query.sql", runnable: false, indent: 2 },
    { id: "javascript", label: "JavaScript", file: "main.js", runnable: false, indent: 2 },
    { id: "cpp", label: "C++", file: "main.cpp", runnable: false, indent: 4 },
    { id: "other", label: "Другой", file: "solution.txt", runnable: false, indent: 4 }
  ];

  const CODE_LANG_TEMPLATES = {
    python: {
      starter: "# Считайте входные данные и выведите результат\nn = int(input())\nprint(n)\n",
      sampleIn: "5",
      sampleOut: "5"
    },
    sql: {
      starter: "SELECT id, name\nFROM items\nWHERE active = 1\nORDER BY id;\n",
      sampleIn: "",
      sampleOut: ""
    },
    javascript: {
      starter: "const fs = require('fs');\nconst input = fs.readFileSync(0, 'utf8').trim();\nconsole.log(input);\n",
      sampleIn: "hello",
      sampleOut: "hello"
    },
    cpp: {
      starter: "#include <iostream>\nusing namespace std;\n\nint main() {\n    int n;\n    if (cin >> n) {\n        cout << n << \"\\n\";\n    }\n    return 0;\n}\n",
      sampleIn: "5",
      sampleOut: "5"
    },
    other: {
      starter: "// Напишите решение задачи\n",
      sampleIn: "",
      sampleOut: ""
    }
  };

  const DELIVERABLE_CHIPS = [
    "Любой формат",
    "Любой файл",
    "Исходный код",
    "Ссылка / презентация",
    "Текстовый ответ"
  ];

  const TRANSLIT_MAP = {
    а: "A", б: "B", в: "V", г: "G", д: "D", е: "E", ё: "E", ж: "ZH", з: "Z", и: "I", й: "I",
    к: "K", л: "L", м: "M", н: "N", о: "O", п: "P", р: "R", с: "S", т: "T", у: "U", ф: "F",
    х: "H", ц: "C", ч: "CH", ш: "SH", щ: "SH", ы: "Y", э: "E", ю: "U", я: "YA"
  };

  const DEFAULT_UI_ICONS = {
    book: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/></svg>',
    spark: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 3 1.9 5.6L19.5 10l-5.6 1.9L12 17.5l-1.9-5.6L4.5 10l5.6-1.4Z"/></svg>',
    list: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>',
    hint: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 18h6"/><path d="M10 22h4"/><path d="M12 2a7 7 0 0 0-4 12.7c.7.6 1.2 1.4 1.3 2.3h5.4c.1-.9.6-1.7 1.3-2.3A7 7 0 0 0 12 2Z"/></svg>',
    alert: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10.3 3.6 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.6a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>',
    check: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>',
    arrow: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14"/><path d="m12 5 7 7-7 7"/></svg>',
    back: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M19 12H5"/><path d="m12 19-7-7 7-7"/></svg>',
    chevDown: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>',
    search: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
    repeat: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/></svg>',
    eye: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6z"/><circle cx="12" cy="12" r="2.5"/></svg>',
    code: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m8 6-6 6 6 6"/><path d="m16 6 6 6-6 6"/><path d="m14 4-4 16"/></svg>',
    doc: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M8 13h8M8 17h5"/></svg>',
    pencil: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>',
    trash: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/></svg>',
    plus: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 5v14"/><path d="M5 12h14"/></svg>',
    grip4: '<svg viewBox="0 0 12 16" width="10" height="14" fill="currentColor" aria-hidden="true"><circle cx="3.5" cy="5.2" r="1.35"/><circle cx="8.5" cy="5.2" r="1.35"/><circle cx="3.5" cy="10.8" r="1.35"/><circle cx="8.5" cy="10.8" r="1.35"/></svg>',
    close: '<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>',
    table: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18"/><path d="M3 15h18"/><path d="M12 4v16"/></svg>',
    quote: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 11H6a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v6c0 2.5-1.2 4.3-3.5 5"/><path d="M19 11h-4a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v6c0 2.5-1.2 4.3-3.5 5"/></svg>',
    ul: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6h11"/><path d="M9 12h11"/><path d="M9 18h11"/><circle cx="4.5" cy="6" r="1"/><circle cx="4.5" cy="12" r="1"/><circle cx="4.5" cy="18" r="1"/></svg>',
    link: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/></svg>',
    highlighter: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 11-6 6v3h9l3-3"/><path d="m22 12-4.6 4.6a2 2 0 0 1-2.8 0l-5.2-5.2a2 2 0 0 1 0-2.8L14 4"/></svg>',
    play: '<svg viewBox="0 0 24 24" width="13" height="13" fill="currentColor" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>',
    copy: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
    eyeOff: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M17.9 17.9A10.1 10.1 0 0 1 12 20c-7 0-10-8-10-8a18.5 18.5 0 0 1 5.1-5.9"/><path d="M9.9 4.2A9.1 9.1 0 0 1 12 4c7 0 10 8 10 8a18.5 18.5 0 0 1-2.2 3.2"/><path d="M14.1 14.1a2.5 2.5 0 0 1-3.5-3.5"/><path d="m2 2 20 20"/></svg>',
    image: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="m21 16-5-5-6 6-2-2-5 5"/></svg>',
    paperclip: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48"/></svg>',
    download: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>',
    slides: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 3h20"/><path d="M4 3v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V3"/><path d="M12 16v5"/><path d="M8 21h8"/><path d="M8 11V9"/><path d="M12 11V7"/><path d="M16 11v-3"/></svg>',
    radio: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3.5" fill="currentColor" stroke="none"/></svg>',
    inputBox: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="6" width="18" height="12" rx="3"/><path d="M8 10v4"/><path d="M11.5 14h5"/></svg>',
    match: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m17 3 4 4-4 4"/><path d="M3 7h18"/><path d="m7 21-4-4 4-4"/><path d="M21 17H3"/></svg>',
    order: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m3 8 3-3 3 3"/><path d="M6 5v14"/><path d="m9 16-3 3-3-3"/><path d="M13 7h8"/><path d="M13 12h8"/><path d="M13 17h6"/></svg>',
    columns: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="7.5" height="16" rx="2"/><rect x="13.5" y="4" width="7.5" height="16" rx="2"/></svg>',
    gapSlot: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 12h3"/><rect x="8.5" y="7" width="7" height="10" rx="2" stroke-dasharray="2.5 2"/><path d="M18 12h3"/></svg>',
    comma: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 5C6 7 6 17 8 19"/><path d="M16 5c2 2 2 12 0 14"/><circle cx="12" cy="11.5" r="1.4" fill="currentColor" stroke="none"/><path d="M12.6 12.6c0 1.8-.8 3-2 3.6"/></svg>'
  };

  function uiIcon(name) {
    if (DEFAULT_UI_ICONS[name]) return DEFAULT_UI_ICONS[name];
    if (EGE.ui && typeof EGE.ui.icon === "function") {
      return EGE.ui.icon(name) || "";
    }
    return "";
  }

  function getCodeLangObj(langId) {
    return CODE_LANGS.find((l) => l.id === langId) || CODE_LANGS[0];
  }

  function defaultNewCourse() {
    return {
      code: "", codeTouched: false, title: "", subject: "", categoryPath: "", tone: "blue",
      accessMode: "invite", groups: [], groupDraft: "", description: "",
      isPublished: true, preset: "module",
      steps: typeof TA.buildPresetSteps === "function" ? TA.buildPresetSteps("module", "") : []
    };
  }

  function defaultNewStep() {
    return {
      editingId: "", kind: "theory", qtype: "single",
      moduleId: "", module: "", moduleSubtitle: "", moduleHidden: false,
      topicId: "", topicCode: "", topicTitle: "", topicHidden: false,
      badge: "", title: "", body: "", bullets: [""],
      bulletsEnabled: false, calloutEnabled: false, calloutTone: "accent", calloutTitle: "Запомните сразу", calloutText: "",
      videoEnabled: false, videoUrl: "", deadline: "", deliverableFormat: "Любой файл", rubricText: "",
      checkMode: "manual", hwFiles: [], hwUploading: false, hwUploadName: "", hwUploadPct: 0, hwUploadStats: "",
      prompt: "",
      options: ["", "", ""], correctIndices: [0], answer: "", explain: "", explainEnabled: false,
      pairs: [{ l: "", r: "" }, { l: "", r: "" }],
      orderItems: ["", "", ""],
      classifyCats: ["Верно", "Неверно"],
      classifyRows: [{ text: "", answer: 0 }, { text: "", answer: 1 }],
      gapsText: "",
      gapsDistractors: "",
      punctText: "",
      punctAnswer: [],
      lang: "python",
      starterCode: "",
      solutionCode: "",
      solutionEnabled: false,
      tests: [{ stdin: "", expected: "", hidden: false }],
      extraBlocks: [],
      presetStep: null
    };
  }

  function defaultNewMat() {
    return {
      docTitle: "Материалы курса",
      section: "",
      title: "",
      contentMd: "",
      deliverableFormat: "",
      files: [],
      uploading: false,
      uploadPaused: false,
      uploadPct: 0,
      uploadName: "",
      uploadStats: "",
      uploadStateLabel: ""
    };
  }

  const state = {
    loaded: false,
    busy: false,
    pptxExportBusyKey: "",
    pdfExportBusyKey: "",
    forceLocal: false,
    standOpen: false,
    mainMode: "chat",
    selectedModel: readStoredModel() || "gigachat3",
    thinkingEffort: "Medium",
    modelEfforts: readModelEfforts(),
    modelMenuOpen: false,
    modelSubmenu: "",
    modelSlideDir: "",
    modelFilterProvider: "all",
    modelSearchQuery: "",
    modelsLastFetchedAt: 0,
    effortFlyoutModelId: "",
    effortFlyoutPinned: false,
    limitsNoticeDismissed: readLimitsNoticeDismissed(),
    subModalOpen: false,
    subHighlightPlan: "pro",
    subBusyPlanId: "",
    subPayMethod: "sbp",
    subPaymentsUnavailable: false,
    subError: "",
    subQr: null,
    subscription: null,
    subscriptionPlans: [],
    mentionMenuOpen: false,
    mentionQuery: "",
    mentionIdx: 0,
    activeMentionHint: "",
    dismissedMentionHint: "",
    permMode: "turbo",
    permMenuOpen: false,
    workToolOpen: "",
    listening: false,
    voiceBusy: false,
    voiceSec: 0,
    voiceAutoSpeak: false,
    voiceSpeakingKey: "",
    voiceInterim: "",
    copiedMsgKey: "",
    scope: "auto",
    resolvedScope: "demo",
    authenticated: false,
    user: null,
    lastUserId: "",
    rightTab: "draft",
    usage: null,
    chatInput: "",
    chatDraftInput: "",
    workDraftInput: "",
    selectedCourse: "",
    pendingFile: null,
    pendingFiles: [],
    activeChatSessionId: "",
    activeWorkSessionId: "",
    chatMessages: [],
    workMessages: [],
    sessionMsgCache: {},
    sessionLoadingId: "",
    chatNewBlank: false,
    workNewBlank: false,
    unreadSessions: readUnreadSessions(),
    sourcePreview: null,
    pendingChatScroll: "",
    streamMsg: null,
    activeTurns: {},
    queuedBySession: {},
    queueCollapsed: false,
    traceOpenMap: {},
    traceDiffOpenMap: {},
    sessionMenuOpen: false,
    railCollapsed: false,
    railWidth: readRailWidth(),
    mobileRailOpen: false,
    mobileComposerExpanded: false,
    chatSearch: "",
    renamingChatId: "",
    renamingChatTitle: "",
    activeProjectId: "",
    projectSearch: "",
    projectSearchOpen: false,
    projectFormOpen: false,
    editingProjectId: "",
    projectForm: { title: "", description: "", instructions: "", courseId: "", color: "blue", sourceMode: "courses", files: [] },
    collapsedProjects: {},
    openProjMenuId: "",
    openWorkMenuId: "",
    ctxEnvMenuOpen: false,
    ctxProjMenuOpen: false,
    ctxFilesMenuOpen: false,
    ctxProjSearch: "",
    workEnvMode: "courses",
    activeWorkWorkspaceFiles: [],
    renamingWorkId: "",
    renamingWorkTitle: "",
    messages: [],
    activeDraftId: "",
    draftEdits: {},
    activePreview: null,
    stalePreview: null,
    lastSentAttachment: null,
    docPreviews: {},
    docLightbox: null,
    approvalBusyIds: {},
    workTools: { codeMode: true, subagent: true, subagentFork: true, agentTeam: true, workflow: true, skills: true, web: true, askUser: true, mcpResources: true },
    questionDrafts: {},
    questionBusyIds: {},
    activeCourseId: "db",
    courseOpenId: "",
    courseTopicId: "",
    courseStepIdx: 0,
    courseTopicMode: "edit",
    courseTopicDrawerOpen: false,
    courseTopicSearch: "",
    collapsedMods: {},
    editingModId: "",
    modEditDraft: { title: "", subtitle: "" },
    editingTopicId: "",
    topicEditDraft: { code: "", title: "" },
    topicTitleDraft: "",
    topicCodeDraft: "",
    stepAddMenuOpen: false,
    stepKindMenuIdx: -1,
    justAddedStepId: "",
    justAddedModId: "",
    justAddedTopicId: "",
    stepSaveStatus: "idle",
    mdPopover: "",
    mdSourceMode: false,
    courseFilter: "all",
    courseFilterOpen: false,
    courseCategory: "all",
    courseDirection: "all",
    courseGroup: "all",
    courseDirExpanded: false,
    courseDirQ: "",
    courseDetailTab: "program",
    courseSearch: "",
    sdoPath: "",
    sdoExpanded: {},
    sdoInfoOpenId: "",
    sdoMenuOpen: false,
    sdoMenuBrowsePath: "",
    sdoSlideDir: "",
    sdoFormMenuOpen: false,
    sdoFormBrowsePath: "",
    sdoFormSlideDir: "",
    groupPickerOpen: "",
    courseMobileOpen: false,
    coursePreviewMode: false,
    previewLessonIdx: 0,
    courseCreatorStep: 1,
    courseTones: loadStoredTones(),
    editingStepIdx: -1,
    courseFormOpen: false,
    editCourseOpen: false,
    deleteConfirmCourseId: "",
    previewStepIdx: -1,
    previewAttempts: {},
    previewDoneMap: loadStoredPreviewDone(""),
    codeEditorRun: null,
    stepFormOpen: false,
    matFormOpen: false,
    lessonFormOpen: false,
    rescheduleLessonId: "",
    cancelLessonId: "",
    chatGroupKey: "db::ИС-21",
    groupMsgText: "",
    ownerId: "",
    newCourse: { code: "", codeTouched: false, title: "", subject: "", tone: "blue", accessMode: "invite", groups: [], groupDraft: "", description: "", isPublished: true, preset: "module", steps: [] },
    editCourse: { code: "", title: "", subject: "", tone: "blue", groups: [], groupDraft: "", description: "", isPublished: true },
    newStep: defaultNewStep(),
    newMat: defaultNewMat(),
    newLesson: { courseId: "db", groupName: "ИС-21", dateIso: "2026-12-03", startTime: "10:00", endTime: "11:30", topic: "", kind: "практика", room: "А-305" },
    reschedForm: { dateIso: "2026-12-03", startTime: "12:00", endTime: "13:30", room: "", note: "", createAnnouncementDraft: true },
    cancelForm: { note: "Занятие отменено", createAnnouncementDraft: true },
    data: JSON.parse(JSON.stringify(DEFAULT_DATA))
  };

  function displayGroupName(groupName) {
    const raw = String(groupName || "").trim();
    return GROUP_DISPLAY_MAP[raw] || raw;
  }

  function rosterForGroup(groupName) {
    const raw = String(groupName || "").trim();
    const disp = displayGroupName(raw);
    const list = GROUP_ROSTERS[raw] || GROUP_ROSTERS[disp];
    if (Array.isArray(list)) return list.map((s) => Object.assign({}, s));
    return [
      { id: `stu-${raw}-1`, name: "Студент 1" },
      { id: `stu-${raw}-2`, name: "Студент 2" }
    ];
  }

  function getGroupsCatalog() {
    syncUserSession();
    ensureLoaded(false);
    const out = [];
    const seen = new Set();
    for (const c of (state.data.courses || [])) {
      for (const g of (c.groups || [])) {
        const dispName = displayGroupName(g);
        const canonKey = `${c.id}::${dispName}`;
        if (seen.has(canonKey)) continue;
        seen.add(canonKey);
        const key = `${c.id}::${g}`;
        const msgs = (state.data.groupMessages || []).filter((m) => m.courseId === c.id && displayGroupName(m.groupName) === dispName);
        out.push({
          key,
          courseId: c.id,
          courseTitle: c.title,
          groupName: g,
          displayName: dispName,
          messages: msgs,
          students: rosterForGroup(g)
        });
      }
    }
    return out;
  }

  function configure(ctx) {
    _ctx = ctx || {};
    if (typeof TA.ensureStepDragListeners === "function") TA.ensureStepDragListeners();
  }

  function renderApp() {
    if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender(false);
  }

  function notify(msg) {
    if (typeof _ctx.toast === "function") _ctx.toast(msg);
  }

  const SUB_EXP_NOTICE_LS = "vektor-ege:ta-sub-exp-notified";
  const ONE_DAY_MS = 24 * 60 * 60 * 1000;

  function formatSubExpiresDate(isoStr) {
    const raw = String(isoStr || "").trim();
    if (!raw) return "";
    const ms = Date.parse(raw);
    if (!Number.isFinite(ms)) return "";
    const d = new Date(ms);
    const dd = String(d.getUTCDate()).padStart(2, "0");
    const mm = String(d.getUTCMonth() + 1).padStart(2, "0");
    const yyyy = d.getUTCFullYear();
    return `${dd}.${mm}.${yyyy}`;
  }

  function isSubExpiringSoon(sub, nowMs, leadHours) {
    if (!sub || typeof sub !== "object") return false;
    const pid = String(sub.planId || "free").toLowerCase();
    if (!pid || pid === "free" || !sub.expiresAt) return false;
    const expMs = Date.parse(String(sub.expiresAt));
    if (!Number.isFinite(expMs)) return false;
    const now = Number.isFinite(Number(nowMs)) ? Number(nowMs) : Date.now();
    const diff = expMs - now;
    const hrs = Number.isFinite(Number(leadHours)) && Number(leadHours) > 0 ? Number(leadHours) : 24;
    const windowMs = hrs * 3600 * 1000;
    return diff > 0 && diff <= windowMs;
  }

  function applyNoticePlaceholders(tpl, vars) {
    let out = String(tpl || "");
    const map = vars && typeof vars === "object" ? vars : {};
    Object.keys(map).forEach((k) => {
      out = out.split("{" + k + "}").join(String(map[k] != null ? map[k] : ""));
    });
    return out;
  }

  function checkSubscriptionExpiryNotice(sub, nowMs, noticeCfg) {
    const cfg = (noticeCfg && typeof noticeCfg === "object")
      ? noticeCfg
      : (state.data && state.data.config && state.data.config.expiryNotice && typeof state.data.config.expiryNotice === "object"
          ? state.data.config.expiryNotice
          : null);
    if (cfg && cfg.enabled === false) return false;
    const leadHours = cfg && Number.isFinite(Number(cfg.leadHours)) ? Number(cfg.leadHours) : 24;
    if (!isSubExpiringSoon(sub, nowMs, leadHours)) return false;
    const dateStr = formatSubExpiresDate(sub.expiresAt);
    if (!dateStr) return false;
    const owner = String(sub.ownerId || "default");
    const pid = String(sub.planId || "start");
    const sig = `${owner}:${pid}:${dateStr}:${leadHours}`;
    try {
      if (typeof localStorage !== "undefined" && localStorage.getItem(SUB_EXP_NOTICE_LS) === sig) {
        return false;
      }
      if (typeof localStorage !== "undefined") localStorage.setItem(SUB_EXP_NOTICE_LS, sig);
    } catch (e) { /* игнор */ }
    const planName = String(sub.planName || pid);
    const priceLabel = sub.priceFormatted || (Number(sub.priceRub || 0) > 0 ? `${Number(sub.priceRub).toLocaleString("ru-RU")} ₽` : "");
    const tplVars = { plan: planName, price: priceLabel, expiresAt: dateStr };
    const titleTpl = cfg && String(cfg.titleTemplate || "").trim() ? cfg.titleTemplate : "Пора продлить подписку";
    const bodyTpl = cfg && String(cfg.bodyTemplate || "").trim()
      ? cfg.bodyTemplate
      : "Тариф «{plan}» действует до {expiresAt} (остался 1 день). Продлите подписку, чтобы сохранить доступ к моделям.";
    const title = applyNoticePlaceholders(titleTpl, tplVars);
    const msg = applyNoticePlaceholders(bodyTpl, tplVars);
    if (typeof _ctx.notifySide === "function") {
      _ctx.notifySide(title, msg, { inbox: true });
    } else if (typeof _ctx.pushNotification === "function") {
      _ctx.pushNotification(title, msg, { kind: "sub-expiry" });
    }
    return true;
  }

  function syncActiveDraftEdits(draft) {
    if (!draft) return;
    state.activeDraftId = draft.id;
    state.draftEdits = {
      title: draft.title || "",
      groupName: draft.groupName || "",
      deadline: draft.deadline || "",
      contentMd: draft.contentMd || ""
    };
  }

  function currentCtxUser() {
    return (_ctx.store && _ctx.store.user) ? _ctx.store.user : null;
  }

  function activeScope(opts) {
    del_unused(opts);
    return "workspace";
  }

  function del_unused() {}

  function scopeQuery() {
    return "";
  }

  function resetTransientStepUiState() {
    state.stepKindMenuIdx = -1;
    state.justAddedStepId = "";
    state.justAddedModId = "";
    state.justAddedTopicId = "";
    state.stepSaveStatus = "idle";
    state.mdPopover = "";
    state.codeEditorRun = null;
    delete state.previewAttempts.__live__;
  }

  function activeSessionMode() {
    return state.mainMode === "work" ? "work" : "chat";
  }

  function getActiveMessages() {
    const list = activeSessionMode() === "work" ? state.workMessages : state.chatMessages;
    state.messages = list;
    return list;
  }

  function mapServerMsgToUi(m) {
    if (!m || typeof m !== "object") return { role: "assistant", content: "" };
    const meta = (m.meta && typeof m.meta === "object") ? m.meta : {};
    const toolsCalled = (Array.isArray(m.toolsCalled) && m.toolsCalled.length)
      ? m.toolsCalled
      : (Array.isArray(meta.toolsCalled) ? meta.toolsCalled : []);
    let courseProposal = meta.courseProposal || null;
    if (courseProposal && typeof courseProposal === "object") {
      if (meta.appliedPractice && typeof meta.appliedPractice === "object") {
        courseProposal = Object.assign({}, courseProposal, {
          uiState: Object.assign({}, courseProposal.uiState || {}, {
            appliedResult: meta.appliedPractice,
            expanded: true
          })
        });
      } else if (m.id && isProposalDismissed(m.id, "course")) {
        courseProposal = Object.assign({}, courseProposal, {
          uiState: Object.assign({}, courseProposal.uiState || {}, {
            dismissed: true
          })
        });
      }
    }
    let publishProposal = meta.publishProposal || null;
    if (publishProposal && typeof publishProposal === "object") {
      if (meta.publishedAssignment && typeof meta.publishedAssignment === "object") {
        publishProposal = Object.assign({}, publishProposal, {
          uiState: Object.assign({}, publishProposal.uiState || {}, {
            publishedResult: meta.publishedAssignment
          })
        });
      } else if (m.id && isProposalDismissed(m.id, "publish")) {
        publishProposal = Object.assign({}, publishProposal, {
          uiState: Object.assign({}, publishProposal.uiState || {}, {
            dismissed: true
          })
        });
      }
    }
    let announcementProposal = meta.announcementProposal || null;
    if (announcementProposal && typeof announcementProposal === "object" && meta.sentAnnouncement && typeof meta.sentAnnouncement === "object") {
      announcementProposal = Object.assign({}, announcementProposal, {
        uiState: Object.assign({}, announcementProposal.uiState || {}, {
          sentResult: meta.sentAnnouncement
        })
      });
    }
    return {
      id: m.id || "",
      role: m.role || "assistant",
      content: m.content || "",
      modelLabel: m.modelLabel || "",
      toolsCalled,
      sources: (Array.isArray(m.sources) && m.sources.length)
        ? m.sources
        : (Array.isArray(meta.sources) ? meta.sources : []),
      uiBlocks: Array.isArray(meta.uiBlocks) ? meta.uiBlocks : [],
      attachments: Array.isArray(meta.attachments) ? meta.attachments : (Array.isArray(m.attachments) ? m.attachments : []),
      scheduleCard: meta.scheduleCard || null,
      searchCard: meta.searchCard || null,
      taskPrompt: meta.taskPrompt || null,
      courseProposal,
      appliedPractice: meta.appliedPractice || null,
      publishProposal,
      publishedAssignment: meta.publishedAssignment || null,
      announcementProposal,
      sentAnnouncement: meta.sentAnnouncement || null,
      reviewCard: meta.reviewCard || null,
      requirementsCard: Array.isArray(meta.requirementsCard) ? meta.requirementsCard : null,
      triggeredCommand: meta.triggeredCommand || "",
      triggeredAuto: !!meta.triggeredAuto,
      toolRouter: meta.toolRouter || "",
      canGoCourses: !!meta.canGoCourses,
      courseChoices: Array.isArray(meta.courseChoices) ? meta.courseChoices : [],
      presentation: meta.presentation || null,
      pdfDocument: meta.pdfDocument || null,
      generatedFiles: Array.isArray(meta.generatedFiles) ? meta.generatedFiles : [],
      hasDraft: !!meta.hasDraft,
      traceId: meta.traceId || "",
      origQuery: meta.origQuery || "",
      createdAt: m.createdAt || m.created_at || "",
      canRetryLocal: !!meta.canRetryLocal,
      readOnlyBlocked: !!meta.readOnlyBlocked,
      suggestedMode: meta.suggestedMode || null,
      automationsChanged: !!meta.automationsChanged,
      dshWorker: meta.dshWorker || null,
      activityTrace: (meta.activityTrace && typeof meta.activityTrace === "object") ? meta.activityTrace : null
    };
  }

  function switchMainMode(nextMode) {
    const target = nextMode === "work" ? "work" : "chat";
    if (state.mainMode === "work") state.workDraftInput = state.chatInput;
    else state.chatDraftInput = state.chatInput;
    state.mainMode = target;
    state.chatInput = target === "work" ? (state.workDraftInput || "") : (state.chatDraftInput || "");
    state.messages = target === "work" ? state.workMessages : state.chatMessages;
    if (target === "work" && !state.workNewBlank && state.activeWorkSessionId) {
      clearSessionUnread(state.activeWorkSessionId);
    } else if (target === "chat" && !state.chatNewBlank && state.activeChatSessionId) {
      clearSessionUnread(state.activeChatSessionId);
    }
    state.modelMenuOpen = false;
    state.modelSubmenu = "";
    state.modelSlideDir = "";
    state.modelFilterProvider = "all";
    state.modelSearchQuery = "";
    state.modelsLastFetchedAt = 0;
    state.effortFlyoutModelId = "";
    state.effortFlyoutPinned = false;
    state.mentionMenuOpen = false;
    state.mentionQuery = "";
    state.permMenuOpen = false;
    state.sessionMenuOpen = false;
    state.mobileRailOpen = false;
    state.renamingChatId = "";
    state.renamingChatTitle = "";
    state.renamingWorkId = "";
    state.renamingWorkTitle = "";
    state.projectFormOpen = false;
    state.editingProjectId = "";
    state.openProjMenuId = "";
    state.openWorkMenuId = "";
    state.ctxEnvMenuOpen = false;
    state.ctxProjMenuOpen = false;
    state.ctxFilesMenuOpen = false;
    state.ctxProjSearch = "";
    if (target !== "work") {
      state.autoModalOpen = false;
      state.resModalOpen = false;
      if (typeof TA.syncAutoPolling === "function") TA.syncAutoPolling();
    }
  }

  function resetClientState(nextUid) {
    _loadPromise = null;
    state.loaded = false;
    state.busy = false;
    state.forceLocal = false;
    state.standOpen = false;
    state.mainMode = "chat";
    state.selectedModel = readStoredModel() || "gigachat3";
    state.thinkingEffort = "Medium";
    state.modelEfforts = readModelEfforts();
    state.modelMenuOpen = false;
    state.modelSubmenu = "";
    state.modelSlideDir = "";
    state.modelFilterProvider = "all";
    state.modelSearchQuery = "";
    state.modelsLastFetchedAt = 0;
    state.effortFlyoutModelId = "";
    state.effortFlyoutPinned = false;
    state.limitsNoticeDismissed = readLimitsNoticeDismissed();
    state.subModalOpen = false;
    state.subHighlightPlan = "pro";
    state.subBusyPlanId = "";
    state.subPaymentsUnavailable = false;
    state.subQr = null;
    if (typeof TA.stopSubQrPoll === "function") TA.stopSubQrPoll();
    state.subscription = null;
    state.subscriptionPlans = [];
    state.mentionMenuOpen = false;
    state.mentionQuery = "";
    state.mentionIdx = 0;
    state.activeMentionHint = "";
    state.dismissedMentionHint = "";
    state.permMode = "turbo";
    state.permMenuOpen = false;
    state.workToolOpen = "";
    state.listening = false;
    state.voiceBusy = false;
    state.voiceSec = 0;
    state.voiceAutoSpeak = false;
    state.voiceSpeakingKey = "";
    state.voiceInterim = "";
    state.copiedMsgKey = "";
    state.scope = "auto";
    state.resolvedScope = "demo";
    state.authenticated = false;
    state.user = null;
    state.lastUserId = nextUid || "";
    state.usage = null;
    state.chatInput = "";
    state.chatDraftInput = "";
    state.workDraftInput = "";
    state.selectedCourse = "";
    state.pendingFile = null;
    state.pendingFiles = [];
    state.activeChatSessionId = "";
    state.activeWorkSessionId = "";
    state.chatMessages = [];
    state.workMessages = [];
    state.chatNewBlank = false;
    state.workNewBlank = false;
    state.pendingChatScroll = "";
    state.queuedBySession = {};
    state.queueCollapsed = false;
    if (state.activeTurns && typeof state.activeTurns === "object") {
      Object.values(state.activeTurns).forEach((t) => {
        if (t && t.abortCtrl && typeof t.abortCtrl.abort === "function") {
          try {
            t.abortReason = "reset";
            t.abortCtrl.abort();
          } catch (_e) { /* игнор */ }
        }
      });
    }
    state.activeTurns = {};
    state.streamMsg = null;
    state.sessionMsgCache = {};
    state.sessionLoadingId = "";
    state.traceOpenMap = {};
    state.traceDiffOpenMap = {};
    state.sessionMenuOpen = false;
    state.railCollapsed = false;
    state.railWidth = readRailWidth();
    state.mobileRailOpen = false;
    state.mobileComposerExpanded = false;
    state.chatSearch = "";
    state.renamingChatId = "";
    state.renamingChatTitle = "";
    state.activeProjectId = "";
    state.projectSearch = "";
    state.projectSearchOpen = false;
    state.projectFormOpen = false;
    state.editingProjectId = "";
    state.projectForm = { title: "", description: "", instructions: "", courseId: "", color: "blue", sourceMode: "courses", files: [] };
    state.collapsedProjects = {};
    state.openProjMenuId = "";
    state.openWorkMenuId = "";
    state.ctxEnvMenuOpen = false;
    state.ctxProjMenuOpen = false;
    state.ctxFilesMenuOpen = false;
    state.ctxProjSearch = "";
    state.workEnvMode = "courses";
    state.activeWorkWorkspaceFiles = [];
    state.renamingWorkId = "";
    state.renamingWorkTitle = "";
    state.messages = state.chatMessages;
    state.activeDraftId = "";
    state.draftEdits = {};
    state.activePreview = null;
    state.stalePreview = null;
    state.lastSentAttachment = null;
    state.docPreviews = {};
    state.docLightbox = null;
    state.approvalBusyIds = {};
    state.workTools = { codeMode: true, subagent: true, subagentFork: true, agentTeam: true, workflow: true, skills: true, web: true, askUser: true, mcpResources: true };
    state.questionDrafts = {};
    state.questionBusyIds = {};
    state.activeCourseId = "db";
    state.courseOpenId = "";
    state.courseTopicId = "";
    state.courseStepIdx = 0;
    state.courseTopicMode = "edit";
    state.courseTopicDrawerOpen = false;
    state.courseTopicSearch = "";
    state.collapsedMods = {};
    state.editingModId = "";
    state.modEditDraft = { title: "", subtitle: "" };
    state.editingTopicId = "";
    state.topicEditDraft = { code: "", title: "" };
    state.topicTitleDraft = "";
    state.topicCodeDraft = "";
    state.stepAddMenuOpen = false;
    state.stepKindMenuIdx = -1;
    state.justAddedStepId = "";
    state.justAddedModId = "";
    state.justAddedTopicId = "";
    state.stepSaveStatus = "idle";
    state.mdPopover = "";
    state.mdSourceMode = false;
    state.courseFilter = "all";
    state.courseFilterOpen = false;
    state.courseCategory = "all";
    state.courseDirection = "all";
    state.courseGroup = "all";
    state.courseDirExpanded = false;
    state.courseDirQ = "";
    state.courseDetailTab = "program";
    state.courseSearch = "";
    state.sdoPath = "";
    state.sdoExpanded = {};
    state.sdoInfoOpenId = "";
    state.sdoMenuOpen = false;
    state.sdoMenuBrowsePath = "";
    state.sdoSlideDir = "";
    state.sdoFormMenuOpen = false;
    state.sdoFormBrowsePath = "";
    state.sdoFormSlideDir = "";
    state.groupPickerOpen = "";
    state.courseMobileOpen = false;
    state.coursePreviewMode = false;
    state.previewLessonIdx = 0;
    state.courseCreatorStep = 1;
    state.editingStepIdx = -1;
    state.courseFormOpen = false;
    state.editCourseOpen = false;
    state.deleteConfirmCourseId = "";
    state.previewStepIdx = -1;
    state.previewAttempts = {};
    state.previewDoneMap = loadStoredPreviewDone(nextUid || "");
    state.codeEditorRun = null;
    state.stepFormOpen = false;
    state.matFormOpen = false;
    state.newMat = defaultNewMat();
    state.chatGroupKey = "db::ИС-21";
    state.autoModalOpen = false;
    state.resModalOpen = false;
    state.sourcePreview = null;
    _knownSessionMsgCounts = null;
    if (typeof TA.stopAutoPolling === "function") TA.stopAutoPolling();
    state.data = JSON.parse(JSON.stringify(DEFAULT_DATA));
  }

  function syncUserSession() {
    const u = currentCtxUser();
    const uid = u ? String(u.id || u.email || u.name || "") : "";
    if (uid !== state.lastUserId) {
      resetClientState(uid);
    }
  }

  let _knownSessionMsgCounts = null;

  function applyServerState(payload) {
    if (!payload || typeof payload !== "object") return;
    state.loaded = true;
    state.resolvedScope = payload.scope || activeScope();
    state.authenticated = !!payload.authenticated;
    state.user = payload.user || null;
    state.ownerId = payload.ownerId || "";
    const rawCourses = Array.isArray(payload.courses) ? payload.courses : DEFAULT_DATA.courses;
    const upgradedCourses = rawCourses.map((c) => {
      if (!c || state.resolvedScope !== "demo") return c;
      const stp = Array.isArray(c.templateSteps) ? c.templateSteps : [];
      if (c.id === "db" && stp.length === 2 && stp[0] && stp[0].id === "db-join-theory" && !stp[0].moduleId) {
        return Object.assign({}, c, { templateSteps: JSON.parse(JSON.stringify(DEFAULT_DATA.courses[0].templateSteps)) });
      }
      if (c.id === "da" && stp.length === 1 && stp[0] && stp[0].id === "da-join-theory" && !stp[0].moduleId) {
        return Object.assign({}, c, { templateSteps: JSON.parse(JSON.stringify(DEFAULT_DATA.courses[1].templateSteps)) });
      }
      return c;
    });
    state.data = {
      standState: payload.standState || DEFAULT_DATA.standState,
      adminStand: (payload.adminStand && typeof payload.adminStand === "object") ? payload.adminStand : null,
      memorySummary: (payload.memorySummary && typeof payload.memorySummary === "object") ? payload.memorySummary : null,
      config: payload.config || DEFAULT_DATA.config,
      catalogCourses: Array.isArray(payload.catalogCourses) ? payload.catalogCourses : [],
      courses: upgradedCourses,
      schedule: Array.isArray(payload.schedule) ? payload.schedule : DEFAULT_DATA.schedule,
      materials: Array.isArray(payload.materials) ? payload.materials : DEFAULT_DATA.materials,
      drafts: Array.isArray(payload.drafts) ? payload.drafts : [],
      publications: Array.isArray(payload.publications) ? payload.publications : [],
      presentations: Array.isArray(payload.presentations) ? payload.presentations : [],
      artifactsCount: Number(payload.artifactsCount || 0) || 0,
      artifactsRetentionDays: Number(payload.artifactsRetentionDays || 30) || 30,
      groupMessages: Array.isArray(payload.groupMessages) ? payload.groupMessages : [],
      traces: Array.isArray(payload.traces) ? payload.traces : [],
      chatSessions: Array.isArray(payload.chatSessions) ? payload.chatSessions : [],
      workSessions: Array.isArray(payload.workSessions) ? payload.workSessions : [],
      workProjects: Array.isArray(payload.workProjects) ? payload.workProjects : [],
      remoteConnections: (payload.remoteConnections && typeof payload.remoteConnections === "object") ? payload.remoteConnections : {},
      remoteOauth: (payload.remoteOauth && typeof payload.remoteOauth === "object") ? payload.remoteOauth : { google: false, github: false }
    };
    state.subscription = payload.subscription || state.subscription || null;
    if (payload.subscription && payload.subscription.quota && typeof payload.subscription.quota === "object") {
      state.usage = Object.assign({}, state.usage || {}, { quota: payload.subscription.quota });
    }
    if (payload.automationsSummary && typeof payload.automationsSummary === "object") {
      if (!state.automations || typeof state.automations !== "object") {
        state.automations = { schedules: [], jobs: [], summary: {} };
      }
      state.automations.summary = Object.assign(
        { activeSchedules: 0, totalSchedules: 0, runningJobs: 0, completedJobs: 0, failedJobs: 0, totalJobs: 0 },
        state.automations.summary || {},
        payload.automationsSummary
      );
      if (typeof TA.syncAutoPolling === "function") TA.syncAutoPolling();
    }
    checkSubscriptionExpiryNotice(state.subscription);
    if (Array.isArray(payload.subscriptionPlans)) {
      state.subscriptionPlans = payload.subscriptionPlans;
    }
    reconcileSelectedModel({ notifyOnFallback: false });
    const pList = state.data.workProjects;
    if (state.activeProjectId && !pList.some((p) => p.id === state.activeProjectId)) {
      state.activeProjectId = "";
    }
    const cList = state.data.chatSessions;
    if (state.activeChatSessionId && !cList.some((s) => s.id === state.activeChatSessionId)) {
      state.activeChatSessionId = "";
      state.chatMessages = [];
    }
    if (!state.chatNewBlank && Array.isArray(payload.activeChatMessages)) {
      if (!state.activeChatSessionId && payload.activeChatSessionId && !state.chatMessages.length && !(state.activeTurns && state.activeTurns["chat:new"])) {
        state.activeChatSessionId = payload.activeChatSessionId;
        state.chatMessages = payload.activeChatMessages.map(mapServerMsgToUi);
        if (state.chatMessages.length) state.pendingChatScroll = "bottom";
      } else if (state.activeChatSessionId && state.activeChatSessionId === payload.activeChatSessionId && !state.chatMessages.length) {
        state.chatMessages = payload.activeChatMessages.map(mapServerMsgToUi);
        if (state.chatMessages.length) state.pendingChatScroll = "bottom";
      }
    }
    const wList = state.data.workSessions;
    if (state.activeWorkSessionId && !wList.some((s) => s.id === state.activeWorkSessionId)) {
      state.activeWorkSessionId = "";
      state.workMessages = [];
    }
    if (!state.workNewBlank && Array.isArray(payload.activeWorkMessages)) {
      if (!state.activeWorkSessionId && payload.activeWorkSessionId && !state.workMessages.length && !(state.activeTurns && state.activeTurns["work:new"])) {
        state.activeWorkSessionId = payload.activeWorkSessionId;
        state.workMessages = payload.activeWorkMessages.map(mapServerMsgToUi);
        if (state.workMessages.length) state.pendingChatScroll = "bottom";
        const wObj = wList.find((s) => s.id === state.activeWorkSessionId);
        if (wObj && wObj.permMode) state.permMode = wObj.permMode;
        if (wObj && wObj.projectId && !state.activeProjectId) state.activeProjectId = wObj.projectId;
        if (wObj && Array.isArray(wObj.workspaceFiles)) state.activeWorkWorkspaceFiles = wObj.workspaceFiles;
      } else if (state.activeWorkSessionId && state.activeWorkSessionId === payload.activeWorkSessionId && !state.workMessages.length) {
        state.workMessages = payload.activeWorkMessages.map(mapServerMsgToUi);
        if (state.workMessages.length) state.pendingChatScroll = "bottom";
        const wObj = wList.find((s) => s.id === state.activeWorkSessionId);
        if (wObj && wObj.projectId && !state.activeProjectId) state.activeProjectId = wObj.projectId;
        if (wObj && Array.isArray(wObj.workspaceFiles)) state.activeWorkWorkspaceFiles = wObj.workspaceFiles;
      }
    }
    if (state.activeProjectId) {
      const pCur = pList.find((p) => p && p.id === state.activeProjectId);
      if (pCur && pCur.sourceMode) state.workEnvMode = pCur.sourceMode;
    }
    state.messages = state.mainMode === "work" ? state.workMessages : state.chatMessages;
    const validIds = new Set();
    cList.forEach((s) => { if (s && s.id) validIds.add(s.id); });
    wList.forEach((s) => { if (s && s.id) validIds.add(s.id); });
    if (state.unreadSessions && typeof state.unreadSessions === "object") {
      let pruned = false;
      Object.keys(state.unreadSessions).forEach((id) => {
        if (!validIds.has(id)) {
          delete state.unreadSessions[id];
          pruned = true;
        }
      });
      if (pruned) saveUnreadSessions(state.unreadSessions);
    }
    const curMode = activeSessionMode();
    if (_knownSessionMsgCounts !== null) {
      const lists = [
        ["chat", cList, state.activeChatSessionId, state.chatNewBlank],
        ["work", wList, state.activeWorkSessionId, state.workNewBlank]
      ];
      lists.forEach(([mode, list, activeSid, isBlank]) => {
        list.forEach((s) => {
          if (!s || !s.id) return;
          const prevCount = _knownSessionMsgCounts[s.id];
          const curCount = Number(s.messageCount || 0);
          const isViewed = (curMode === mode) && (activeSid === s.id) && !isBlank;
          if (!isViewed && ((prevCount != null && curCount > prevCount) || (prevCount == null && curCount >= 2))) {
            markSessionUnread(s.id);
          }
        });
      });
    }
    if (curMode === "work" && !state.workNewBlank && state.activeWorkSessionId) {
      clearSessionUnread(state.activeWorkSessionId);
    } else if (curMode === "chat" && !state.chatNewBlank && state.activeChatSessionId) {
      clearSessionUnread(state.activeChatSessionId);
    }
    const nextCounts = {};
    cList.forEach((s) => { if (s && s.id) nextCounts[s.id] = Number(s.messageCount || 0); });
    wList.forEach((s) => { if (s && s.id) nextCounts[s.id] = Number(s.messageCount || 0); });
    _knownSessionMsgCounts = nextCounts;
    if (!state.activeDraftId && state.data.drafts.length) {
      syncActiveDraftEdits(state.data.drafts[0]);
    } else if (state.activeDraftId) {
      const found = state.data.drafts.find((d) => d.id === state.activeDraftId);
      if (found) syncActiveDraftEdits(found);
      else if (state.data.drafts.length) syncActiveDraftEdits(state.data.drafts[0]);
      else { state.activeDraftId = ""; state.draftEdits = {}; }
    }
    const hasCatalogCourse = (id) => (
      state.data.courses.some((c) => c.id === id)
      || (Array.isArray(state.data.catalogCourses) && state.data.catalogCourses.some((c) => c.id === id))
      || (Array.isArray(EGE.courses) && EGE.courses.some((c) => c.id === id))
    );
    if (state.courseOpenId && !hasCatalogCourse(state.courseOpenId)) {
      state.courseOpenId = "";
      state.coursePreviewMode = false;
    }
    if (state.courseOpenId) {
      state.activeCourseId = state.courseOpenId;
    } else if (state.data.courses.length && !state.data.courses.some((c) => c.id === state.activeCourseId)) {
      state.activeCourseId = state.data.courses[0].id;
    } else if (!state.data.courses.length) {
      state.activeCourseId = "";
    }
  }

  async function apiCall(path, opts) {
    if (typeof fetch !== "function") return null;
    const reqOpts = Object.assign({ headers: {} }, opts || {});
    reqOpts.headers["X-Teacher-Agent-Scope"] = activeScope();
    const isForm = typeof FormData !== "undefined" && reqOpts.body instanceof FormData;
    if (!isForm && reqOpts.body && !reqOpts.headers["Content-Type"]) {
      reqOpts.headers["Content-Type"] = "application/json";
    }
    const resp = await fetch(path, reqOpts);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const detail = data && data.detail;
      const msg = (detail && typeof detail === "object" ? detail.message : detail) || data.error || ("HTTP " + resp.status);
      const err = new Error(msg);
      err.status = resp.status;
      err.detail = detail;
      throw err;
    }
    return data;
  }

  let _subOrderReturnChecked = false;
  function checkSubOrderReturnOnLoad() {
    if (_subOrderReturnChecked || typeof URLSearchParams !== "function" || !root.location || !root.location.search) return;
    const sp = new URLSearchParams(root.location.search);
    const subOrderId = String(sp.get("sub_order") || "").trim();
    const subRenew = String(sp.get("sub_renew") || "").trim().toLowerCase();
    if (!subOrderId && !subRenew) return;
    _subOrderReturnChecked = true;
    const payStatus = String(sp.get("pay_status") || "").trim().toLowerCase();
    sp.delete("sub_order");
    sp.delete("pay_status");
    sp.delete("sub_renew");
    const q = sp.toString();
    try {
      if (root.history && typeof root.history.replaceState === "function") {
        root.history.replaceState(null, "", (root.location.pathname || "/") + (q ? "?" + q : "") + (root.location.hash || ""));
      }
    } catch (e) { /* игнор */ }
    if (subOrderId) {
      if (payStatus === "fail") {
        notify("Оплата подписки отменена.");
        return;
      }
      if (typeof TA.checkSubQrOrder === "function") {
        TA.checkSubQrOrder(subOrderId);
      }
      return;
    }
    if (subRenew) {
      state.subModalOpen = true;
      state.subError = "";
      state.subQr = null;
      if (subRenew === "start" || subRenew === "pro" || subRenew === "ultra") {
        state.subHighlightPlan = subRenew;
      }
      renderApp();
    }
  }

  function ensureLoaded(force) {
    if ((state.loaded && !force) || _loadPromise) return _loadPromise;
    if (typeof fetch !== "function") return null;
    _loadPromise = apiCall("/api/teacher-agent/state")
      .then((res) => { applyServerState(res); renderApp(); checkSubOrderReturnOnLoad(); return res; })
      .catch(() => null)
      .finally(() => { _loadPromise = null; });
    return _loadPromise;
  }

  function cacheSessionMessages(mode, sid, msgs) {
    const cleanSid = String(sid || "").trim();
    if (!cleanSid || cleanSid === "new" || !Array.isArray(msgs)) return;
    if (!state.sessionMsgCache || typeof state.sessionMsgCache !== "object") {
      state.sessionMsgCache = {};
    }
    const key = `${mode === "work" ? "work" : "chat"}:${cleanSid}`;
    delete state.sessionMsgCache[key];
    state.sessionMsgCache[key] = msgs.slice();
    const keys = Object.keys(state.sessionMsgCache);
    while (keys.length > 30) {
      const oldest = keys.shift();
      if (oldest) delete state.sessionMsgCache[oldest];
    }
  }

  function getCachedSessionMessages(mode, sid) {
    const cleanSid = String(sid || "").trim();
    if (!cleanSid || cleanSid === "new" || !state.sessionMsgCache || typeof state.sessionMsgCache !== "object") {
      return null;
    }
    const key = `${mode === "work" ? "work" : "chat"}:${cleanSid}`;
    const list = state.sessionMsgCache[key];
    return Array.isArray(list) ? list.slice() : null;
  }

  function isTeacherAgentMounted() {
    if (typeof document === "undefined" || typeof document.getElementById !== "function") return true;
    if (document.getElementById("ta-workspace")) return true;
    if (typeof Node !== "undefined" && typeof document.createElement === "function") return false;
    const mainEl = document.getElementById("main");
    return Boolean(mainEl && typeof mainEl.innerHTML === "string" && mainEl.innerHTML.includes('id="ta-workspace"'));
  }

  async function refreshState(opts) {
    try {
      const res = await apiCall("/api/teacher-agent/state");
      applyServerState(res);
    } catch (e) { /* игнор при офлайн-смоке */ }
    if (opts && opts.ifMounted && !isTeacherAgentMounted()) {
      return;
    }
    renderApp();
  }

  function currentDraft() {
    return (state.data.drafts || []).find((d) => d.id === state.activeDraftId) || null;
  }

  function lessonStatusLabel(st) {
    if (st === "cancelled") return `<span class="ta-pill is-bad">Отменена</span>`;
    if (st === "rescheduled") return `<span class="ta-pill is-warn">Перенесена</span>`;
    return `<span class="ta-pill is-ok">По расписанию</span>`;
  }

  const TA_PROVIDER_META = {
    anthropic: { label: "Claude", tone: "gold" },
    gemini: { label: "Gemini", tone: "indigo" },
    openai: { label: "ChatGPT", tone: "accent" },
    deepseek: { label: "DeepSeek", tone: "sky" },
    gigachat: { label: "GigaChat", tone: "confirm" },
    openrouter: { label: "OpenRouter", tone: "pro" },
    custom: { label: "Другая", tone: "slate" }
  };

  function inferModelProviderInfo(modelOrId) {
    const rawProv = (modelOrId && typeof modelOrId === "object" ? modelOrId.provider : "") || "";
    const pLow = String(rawProv).trim().toLowerCase();
    const mid = String((modelOrId && typeof modelOrId === "object" ? modelOrId.id : modelOrId) || "").trim().toLowerCase();
    let key = "";
    if (["anthropic", "claude"].includes(pLow)) key = "anthropic";
    else if (["gemini", "google"].includes(pLow)) key = "gemini";
    else if (["openai", "gpt", "chatgpt"].includes(pLow)) key = "openai";
    else if (pLow === "deepseek") key = "deepseek";
    else if (["gigachat", "sber"].includes(pLow)) key = "gigachat";
    else if (pLow === "openrouter") key = "openrouter";
    else if (pLow === "custom") key = "custom";
    else if (mid.startsWith("anthropic/") || /claude|opus|sonnet|haiku|fable|\bsol\b/.test(mid)) key = "anthropic";
    else if (mid.startsWith("google/") || /gemini|gemma|orchestrator/.test(mid)) key = "gemini";
    else if (mid.startsWith("openai/") || /^(gpt|o1|o3|o4|chatgpt)/.test(mid) || /\bgpt-|\bo3-|\bo4-/.test(mid)) key = "openai";
    else if (mid.startsWith("deepseek/") || mid.includes("deepseek")) key = "deepseek";
    else if (mid.includes("gigachat")) key = "gigachat";
    else if (mid.includes("/")) key = "openrouter";
    else key = "custom";
    const meta = TA_PROVIDER_META[key] || TA_PROVIDER_META.custom;
    return {
      key,
      label: (modelOrId && typeof modelOrId === "object" && modelOrId.providerLabel) || meta.label,
      tone: meta.tone
    };
  }

  function formatModelLabel(modelId) {
    const clean = String(modelId || "").trim();
    if (!clean) return "";
    const list = getAvailableModels();
    const found = list.find((m) => m && m.id === clean);
    if (found && found.name) return String(found.name);
    let slug = clean.includes("/") ? clean.split("/").pop() : clean;
    slug = slug.replace(/:free$/i, "");
    return slug
      .split(/[-_]+/)
      .filter(Boolean)
      .map((w) => {
        const lw = w.toLowerCase();
        if (lw === "gpt") return "GPT";
        if (lw === "ai" || lw === "llm") return lw.toUpperCase();
        if (lw === "deepseek") return "DeepSeek";
        if (lw === "gigachat") return "GigaChat";
        return w.charAt(0).toUpperCase() + w.slice(1);
      })
      .join(" ") || clean;
  }

  function getAvailableModels() {
    const cfg = (state.data && state.data.config) || {};
    const srv = Array.isArray(cfg.availableModels) ? cfg.availableModels : [];
    if (cfg.modelsCatalogManaged === true) return srv;
    return srv.length ? srv : AI_MODELS;
  }

  function reconcileSelectedModel(opts) {
    const prev = String(state.selectedModel || "").trim();
    const cfg = (state.data && state.data.config) || {};
    const srv = Array.isArray(cfg.availableModels) ? cfg.availableModels : [];
    const list = getAvailableModels();
    if (!list.length) {
      state.selectedModel = "";
      if (state.effortFlyoutModelId) state.effortFlyoutModelId = "";
      if (state.effortFlyoutPinned) state.effortFlyoutPinned = false;
      if (state.modelFilterProvider && state.modelFilterProvider !== "all") state.modelFilterProvider = "all";
      return { changed: Boolean(prev), prev, next: "", emptyCatalog: true };
    }
    const cur = list.find((m) => m && m.id === prev) || null;
    let nextModel = cur;
    if (!cur || cur.locked) {
      const defId = cfg.defaultModelId;
      const unlockedDef = defId && list.find((m) => m && m.id === defId && !m.locked);
      const firstUnlocked = list.find((m) => m && !m.locked);
      nextModel = unlockedDef || firstUnlocked || list[0] || null;
    }
    const nextId = nextModel && nextModel.id ? String(nextModel.id) : "";
    if (nextId && nextId !== prev) {
      state.selectedModel = nextId;
      if (srv.length || cfg.modelsCatalogManaged === true) saveStoredModel(nextId);
      if (opts && opts.notifyOnFallback && prev && !cur) {
        notify(`Модель «${formatModelLabel(prev)}» больше недоступна — выбрана ${nextModel.name || nextId}`);
      }
    } else if (!nextId && prev) {
      state.selectedModel = "";
    }
    if (state.effortFlyoutModelId && !list.some((m) => m && m.id === state.effortFlyoutModelId && !m.locked && m.hasThinking)) {
      state.effortFlyoutModelId = "";
      state.effortFlyoutPinned = false;
    }
    if (state.modelFilterProvider && state.modelFilterProvider !== "all") {
      const hasProv = list.some((m) => inferModelProviderInfo(m).key === state.modelFilterProvider);
      if (!hasProv) state.modelFilterProvider = "all";
    }
    return { changed: nextId !== prev, prev, next: nextId, emptyCatalog: false };
  }

  Object.assign(TA, {
    root,
    EGE,
    esc,
    ruPlur,
    DEFAULT_DATA,
    SVFU_SDO_DEFAULT_PATHS,
    SVFU_SDO_TREE,
    PROJECT_COLORS,
    AI_MODELS,
    TA_PROVIDER_META,
    inferModelProviderInfo,
    formatModelLabel,
    getAvailableModels,
    reconcileSelectedModel,
    THINKING_LEVELS,
    PERM_MODES,
    MENTION_COMMANDS,
    QUICK_PROMPTS,
    MD_COLORS,
    MD_BGS,
    MD_ELIGIBLE_INPUTS,
    COURSE_SUBJECT_CHIPS,
    COURSE_TONES,
    COURSE_PRESETS,
    QUIZ_FORMATS,
    CODE_LANGS,
    CODE_LANG_TEMPLATES,
    DELIVERABLE_CHIPS,
    TRANSLIT_MAP,
    RAIL_WIDTH_LS: TA_RAIL_WIDTH_LS,
    RAIL_WIDTH_DEFAULT: TA_RAIL_WIDTH_DEFAULT,
    RAIL_WIDTH_MIN: TA_RAIL_WIDTH_MIN,
    RAIL_WIDTH_MAX: TA_RAIL_WIDTH_MAX,
    readRailWidth,
    readStoredModel,
    saveStoredModel,
    readLimitsNoticeDismissed,
    saveLimitsNoticeDismissed,
    readModelEfforts,
    saveModelEfforts,
    isProposalDismissed,
    markProposalDismissed,
    state,
    loadStoredTones,
    saveStoredTones,
    loadStoredPreviewDone,
    saveStoredPreviewDone,
    uiIcon,
    getCodeLangObj,
    defaultNewCourse,
    defaultNewStep,
    defaultNewMat,
    displayGroupName,
    rosterForGroup,
    getGroupsCatalog,
    configure,
    getCtx: () => _ctx,
    setStandalone: (flag) => { _isStandalone = !!flag; },
    isStandalone: () => _isStandalone,
    renderApp,
    notify,
    syncActiveDraftEdits,
    currentCtxUser,
    activeScope,
    scopeQuery,
    resetTransientStepUiState,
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
    clearSessionUnread,
    cacheSessionMessages,
    getCachedSessionMessages,
    isTeacherAgentMounted
  });
})();
